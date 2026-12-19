"""Finds accessibility problems with plain code. No AI, so no guessing.

Run:  python checks.py                (checks pages/broken.html)
      python checks.py some/page.html

Includes hidden parts of our own pages. On real sites it checks only what is
visible, because hidden leftovers would cause false alarms. Not covered:
iframes, shadow DOM, and clickable areas that contain other controls.
"""
import asyncio
import sys
from pathlib import Path

from safety import open_browser, open_page

CLICK_EVENTS = {"click", "mousedown", "mouseup", "pointerdown", "pointerup"}

# Hidden parts are revealed because Chrome gives hidden elements no name.
# Copies are made first so the reports do not show that change.
PREPARE = r"""realSite => {
  const BUTTONS = 'button, a[href], [role=button], [role=link], input[type=button], ' +
    'input[type=submit], input[type=reset], input[type=image]';
  const NOT_TEXT = ['hidden', 'button', 'submit', 'reset', 'image', 'checkbox', 'radio', 'file', 'range', 'color'];
  const FOCUSABLE = 'a[href], button, input, select, textarea, [tabindex]';
  const clean = text => (text || '').replace(/\s+/g, ' ').trim().replace(/[\s:*]+$/, '');
  const words = code => {
    const text = clean((code || '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[-_]+/g, ' ')).toLowerCase();
    return text && text[0].toUpperCase() + text.slice(1);
  };

  const wordsBefore = (el, lookAtNeighbours) => {
    for (let node = el.previousSibling; node; node = node.previousSibling)
      if (node.nodeType === Node.TEXT_NODE && clean(node.data)) return clean(node.data).slice(0, 80);
    const before = el.previousElementSibling;
    if (lookAtNeighbours && before && !before.matches(FOCUSABLE) && !before.querySelector(FOCUSABLE))
      return clean(before.textContent).slice(0, 80);
    return '';
  };

  const skip = 'script, style, template, noscript, svg *';
  const all = [...document.body.querySelectorAll('*')].filter(el => !el.matches(skip));
  const elements = [], facts = [];
  for (const el of all) {
    const isButton = el.matches(BUTTONS);
    const isTextBox = el.matches('textarea, [role=textbox]') || (el.matches('input') && !NOT_TEXT.includes(el.type));
    const reachable = el.tabIndex >= 0 || el.matches('label') ||
      !!(el.parentElement && el.parentElement.closest('a[href], button, label, [tabindex="0"]')) ||
      !!el.querySelector(FOCUSABLE);
    if (!isButton && !isTextBox && reachable) continue;
    if (realSite && !el.checkVisibility({visibilityProperty: true, opacityProperty: true})) continue;
    elements.push(el);
    facts.push({
      isButton, isTextBox, reachable,
      looksClickable: !realSite || getComputedStyle(el).cursor === 'pointer',
      isLink: el.matches('a[href], [role=link]'),
      text: clean(el.textContent).slice(0, 80),
      before: wordsBefore(el, isTextBox),
      hint: words(el.id || el.getAttribute('name')),
      html: el.outerHTML,
    });
  }
  window.__checks = {elements, copies: elements.map(el => el.cloneNode(true))};
  // An open pop-up, such as a cookie notice, hides the page behind it from screen readers.
  for (const popup of document.querySelectorAll('[aria-modal=true], dialog:modal')) {
    if (!popup.checkVisibility()) continue;
    popup.removeAttribute('aria-modal');
    if (popup.matches('dialog:modal')) popup.close();
    for (let el = popup; el.parentElement; el = el.parentElement)
      for (const sibling of el.parentElement.children) {
        if (sibling === el) continue;
        sibling.removeAttribute('aria-hidden');
        sibling.removeAttribute('inert');
      }
  }
  if (!realSite)
    for (const el of all)
      if (getComputedStyle(el).display === 'none') el.style.setProperty('display', 'block', 'important');
  return facts;
}"""

ADD_NAME = """([i, name]) => {
  const el = window.__checks.copies[i];
  el.removeAttribute('aria-labelledby');
  el.setAttribute('aria-label', name);
  return el.outerHTML;
}"""

MAKE_REACHABLE = """([i, name]) => {
  const source = window.__checks.copies[i];
  let fixed = source;
  if (['DIV', 'SPAN', 'P', 'A'].includes(source.tagName)) {
    fixed = document.createElement('button');
    fixed.setAttribute('type', 'button');
    for (const {name, value} of source.attributes)
      if (!['role', 'tabindex', 'type'].includes(name)) fixed.setAttribute(name, value);
    fixed.append(...source.childNodes);
  } else {
    // Changing the tag of an li, td or img could break the page.
    fixed.setAttribute('role', 'button');
    fixed.setAttribute('tabindex', '0');
    fixed.setAttribute('onkeydown',
      "if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); this.click(); }");
  }
  if (name) fixed.setAttribute('aria-label', name);
  return fixed.outerHTML;
}"""


async def find_problems(page_path, real_site=False):
    """Check a file or web address. Returns one dict for each problem."""
    is_web = str(page_path).startswith(("http://", "https://"))
    address = page_path if is_web else Path(page_path).resolve().as_uri()
    # Some sites' security rules would stop us building the fixed HTML.
    async with open_browser(real_site, bypass_csp=real_site) as context:
        page = await open_page(context, address)
        chrome = await context.new_cdp_session(page)
        problems = []
        for i, item in enumerate(await page.evaluate(PREPARE, real_site)):
            found = await _check(page, chrome, i, item)
            if found:
                kind, name, sentence, fixed = found
                problems.append({"kind": kind, "name": name, "problem": sentence,
                                 "html": item["html"], "fixed_html": fixed})
        return problems


async def _check(page, chrome, i, item):
    """Returns (kind, name, sentence, fixed HTML), or None if the element is fine."""
    handle = await chrome.send("Runtime.evaluate", {"expression": f"window.__checks.elements[{i}]"})
    target = {"objectId": handle["result"]["objectId"]}

    if item["isButton"] or item["isTextBox"]:
        tree = await chrome.send("Accessibility.getPartialAXTree", {**target, "fetchRelatives": False})
        node = tree["nodes"][0]
        if not node.get("ignored") and not node.get("name", {}).get("value", "").strip():
            if item["isTextBox"]:
                label = "box-label"
                name = item["before"] or item["hint"] or "DESCRIBE WHAT TO TYPE HERE"
                where = f'The box next to "{item["before"]}"' if item["before"] else "A text box"
                sentence = (f'{where} has no label connected to it. A blind person hears only '
                            f'"text box" and cannot tell what to type.')
            else:
                kind = "link" if item["isLink"] else "button"
                label = f"{kind}-name"
                name = item["hint"] or "DESCRIBE WHAT THIS DOES"
                sentence = (f'A {kind} has no name. A blind person hears only "{kind}" '
                            f'and cannot tell what it does.')
                if item["hint"]:
                    sentence += f' Its code suggests the name "{name}"; please check that this is right.'
            return label, name, sentence, await page.evaluate(ADD_NAME, [i, name])

    if not item["reachable"] and item["looksClickable"]:
        result = await chrome.send("DOMDebugger.getEventListeners", target)
        if CLICK_EVENTS & {listener["type"] for listener in result["listeners"]}:
            what = f'"{item["text"]}"' if item["text"] else "An item with no name"
            if item["before"]:
                what += f' (under "{item["before"]}")'
            name = "" if item["text"] else item["hint"] or "DESCRIBE WHAT THIS DOES"
            sentence = (f"{what} only works with a mouse. The Tab key skips it, so a person "
                        f"using a keyboard or screen reader cannot choose it.")
            return "mouse-only", item["text"] or name, sentence, await page.evaluate(MAKE_REACHABLE, [i, name])
    return None


GROUPS = {
    "button-name": {
        "title": ("1 button has no name", "{n} buttons have no name"),
        "why": "A screen reader just says “button”. A blind visitor has to press it and hope.",
        "how": "Give each button a short name that says what it does.",
    },
    "link-name": {
        "title": ("1 link has no name", "{n} links have no name"),
        "why": "A screen reader just says “link”. A blind visitor can’t tell where it leads.",
        "how": "Give each link a short name that says where it goes.",
    },
    "box-label": {
        "title": ("1 text box has no label", "{n} text boxes have no label"),
        "why": "A screen reader just says “text box”. A blind visitor can’t tell what to type, "
               "so their details may end up in the wrong place.",
        "how": "Connect a label to each box so its name is read aloud.",
    },
    "mouse-only": {
        "title": ("1 item only works with a mouse", "{n} items only work with a mouse"),
        "why": "The Tab key skips over them. Anyone using a keyboard or screen reader can’t choose them at all.",
        "how": "Turn them into real buttons, which work with a mouse, a keyboard and a screen reader.",
    },
}


def group_problems(problems):
    """Gather repeated problems under one plain-English heading."""
    groups = []
    for kind, words in GROUPS.items():
        items = [item for item in problems if item["kind"] == kind]
        if items:
            one, many = words["title"]
            title = one if len(items) == 1 else many.format(n=len(items))
            groups.append({"kind": kind, "title": title, "why": words["why"], "how": words["how"], "items": items})
    return groups


def print_problems(problems):
    for number, item in enumerate(problems, 1):
        print(f"\n{number}. {item['problem']}")
        print(f"   Now:   {item['html']}")
        print(f"   Fixed: {item['fixed_html']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the HTML contains emoji
    found = asyncio.run(find_problems(sys.argv[1] if len(sys.argv) > 1 else "pages/broken.html"))
    print(f"{len(found)} problems found")
    print_problems(found)
