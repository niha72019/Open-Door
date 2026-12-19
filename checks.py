"""Finds accessibility problems with plain code. No AI, so no guessing.

Run:  python checks.py                (checks pages/broken.html)
      python checks.py some/page.html

It also checks parts of the page that start hidden, such as a form that only
opens after a click. It does not look inside iframes or shadow DOM, and it
skips a clickable area that has buttons, links or boxes inside it.
"""
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

CLICK_EVENTS = {"click", "mousedown", "mouseup", "pointerdown", "pointerup"}

# Runs inside the page. Remembers every element and its original HTML, then
# reveals hidden parts so Chrome can work out what each item would be called.
PREPARE = r"""() => {
  const BUTTONS = 'button, a[href], [role=button], [role=link], input[type=button], ' +
    'input[type=submit], input[type=reset], input[type=image]';
  const NOT_TEXT = ['hidden', 'button', 'submit', 'reset', 'image', 'checkbox', 'radio', 'file', 'range', 'color'];
  const FOCUSABLE = 'a[href], button, input, select, textarea, [tabindex]';
  const clean = text => (text || '').replace(/\s+/g, ' ').trim().replace(/[\s:*]+$/, '');
  const words = code => {
    const text = clean((code || '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[-_]+/g, ' ')).toLowerCase();
    return text && text[0].toUpperCase() + text.slice(1);
  };

  // The visible words just before an item, such as "Your name" before a box.
  const wordsBefore = (el, lookAtNeighbours) => {
    for (let node = el.previousSibling; node; node = node.previousSibling)
      if (node.nodeType === Node.TEXT_NODE && clean(node.data)) return clean(node.data).slice(0, 80);
    const before = el.previousElementSibling;
    if (lookAtNeighbours && before && !before.matches(FOCUSABLE) && !before.querySelector(FOCUSABLE))
      return clean(before.textContent).slice(0, 80);
    return '';
  };

  const skip = 'script, style, template, noscript, svg *';
  const elements = [...document.body.querySelectorAll('*')].filter(el => !el.matches(skip));
  const facts = elements.map(el => {
    const isButton = el.matches(BUTTONS);
    const isTextBox = el.matches('textarea, [role=textbox]') || (el.matches('input') && !NOT_TEXT.includes(el.type));
    const reachable = el.tabIndex >= 0 || el.matches('label') ||
      !!(el.parentElement && el.parentElement.closest('a[href], button, label, [tabindex="0"]')) ||
      !!el.querySelector(FOCUSABLE);
    return {
      isButton, isTextBox, reachable,
      isLink: el.matches('a[href], [role=link]'),
      text: clean(el.textContent).slice(0, 80),
      before: wordsBefore(el, isTextBox),
      hint: words(el.id || el.getAttribute('name')),
      html: el.outerHTML,
    };
  });
  for (const el of elements)
    if (getComputedStyle(el).display === 'none') el.style.setProperty('display', 'block', 'important');
  window.__checks = {elements, originals: facts.map(f => f.html)};
  return facts;
}"""

# Both of these start again from the original HTML, not the revealed version.
ADD_NAME = """([i, name]) => {
  const holder = document.createElement('template');
  holder.innerHTML = window.__checks.originals[i];
  const el = holder.content.firstElementChild;
  el.removeAttribute('aria-labelledby');
  el.setAttribute('aria-label', name);
  return el.outerHTML;
}"""

MAKE_REACHABLE = """([i, name]) => {
  const old = window.__checks.elements[i].cloneNode(true);
  const holder = document.createElement('template');
  holder.innerHTML = window.__checks.originals[i];
  const source = holder.content.firstElementChild || old;
  let fixed = source;
  if (['DIV', 'SPAN', 'P', 'A'].includes(source.tagName)) {
    // A real button works with Tab, Enter and Space without extra code.
    fixed = document.createElement('button');
    fixed.setAttribute('type', 'button');
    for (const {name, value} of source.attributes)
      if (!['role', 'tabindex', 'type'].includes(name)) fixed.setAttribute(name, value);
    fixed.innerHTML = source.innerHTML;
  } else {
    // Changing the tag of a list item, table cell or picture could break the page.
    fixed.setAttribute('role', 'button');
    fixed.setAttribute('tabindex', '0');
    fixed.setAttribute('onkeydown',
      "if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); this.click(); }");
  }
  if (name) fixed.setAttribute('aria-label', name);
  return fixed.outerHTML;
}"""


async def find_problems(page_path):
    """Return a list of problems, each with "problem", "html" and "fixed_html"."""
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page()
            await page.goto(Path(page_path).resolve().as_uri())
            chrome = await page.context.new_cdp_session(page)
            problems = []
            for i, item in enumerate(await page.evaluate(PREPARE)):
                found = await _check(page, chrome, i, item)
                if found:
                    sentence, fixed = found
                    problems.append({"problem": sentence, "html": item["html"], "fixed_html": fixed})
            return problems
        finally:
            await browser.close()


async def _check(page, chrome, i, item):
    """Check one element. Returns (sentence, fixed HTML), or None if it is fine."""
    handle = await chrome.send("Runtime.evaluate", {"expression": f"window.__checks.elements[{i}]"})
    target = {"objectId": handle["result"]["objectId"]}

    if item["isButton"] or item["isTextBox"]:
        tree = await chrome.send("Accessibility.getPartialAXTree", {**target, "fetchRelatives": False})
        node = tree["nodes"][0]
        if not node.get("ignored") and not node.get("name", {}).get("value", "").strip():
            if item["isTextBox"]:
                name = item["before"] or item["hint"] or "DESCRIBE WHAT TO TYPE HERE"
                where = f'The box next to "{item["before"]}"' if item["before"] else "A text box"
                sentence = (f'{where} has no label connected to it. A blind person hears only '
                            f'"text box" and cannot tell what to type.')
            else:
                kind = "link" if item["isLink"] else "button"
                name = item["hint"] or "DESCRIBE WHAT THIS DOES"
                sentence = (f'A {kind} has no name. A blind person hears only "{kind}" '
                            f'and cannot tell what it does.')
                if item["hint"]:
                    sentence += f' Its code suggests the name "{name}"; please check that this is right.'
            return sentence, await page.evaluate(ADD_NAME, [i, name])

    if not item["reachable"]:
        result = await chrome.send("DOMDebugger.getEventListeners", target)
        if CLICK_EVENTS & {listener["type"] for listener in result["listeners"]}:
            what = f'"{item["text"]}"' if item["text"] else "An item with no name"
            if item["before"]:
                what += f' (under "{item["before"]}")'
            name = "" if item["text"] else item["hint"] or "DESCRIBE WHAT THIS DOES"
            sentence = (f"{what} only works with a mouse. The Tab key skips it, so a person "
                        f"using a keyboard or screen reader cannot choose it.")
            return sentence, await page.evaluate(MAKE_REACHABLE, [i, name])
    return None


def print_problems(problems):
    for number, item in enumerate(problems, 1):
        print(f"\n{number}. {item['problem']}")
        print(f"   Now:   {item['html']}")
        print(f"   Fixed: {item['fixed_html']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # so emoji in the HTML can be printed
    found = asyncio.run(find_problems(sys.argv[1] if len(sys.argv) > 1 else "pages/broken.html"))
    print(f"{len(found)} problems found")
    print_problems(found)
