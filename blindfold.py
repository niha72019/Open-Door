"""A browser you can only hear.

It opens a page, presses keys, and reports roughly what a screen reader
would say. Screenshots are for people watching and are never given to the AI.
"""
from pathlib import Path

from safety import finish_first, open_browser, open_page

ALLOWED_KEYS = ["Tab", "Shift+Tab", "Enter", "Space", "ArrowDown", "ArrowUp"]
SUCCESS_TEXT = "Request received"
TEXT_BOXES = ("textbox", "searchbox", "combobox")
FORM_BLOCKED = "This form was not sent, because Open Door never sends forms on real websites."

# Chrome's internal names for things -> the words a person would hear
SPOKEN = {"textbox": "text box", "RootWebArea": "top of page", "generic": "item", "Iframe": "frame"}

FOCUSED = """(() => {
  let el = document.activeElement || document.body;
  while (el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
  return el;
})()"""

# The box is a share of the window, so it fits a screenshot of any size.
DESCRIBE = """function () {
  const visible = selector => [...document.querySelectorAll(selector)]
    .filter(el => el.checkVisibility()).map(el => el.innerText.trim()).filter(Boolean).join(' ').slice(0, 300);
  const r = this.getBoundingClientRect();
  const left = Math.max(0, r.left), top = Math.max(0, r.top);
  const right = Math.min(innerWidth, r.right), bottom = Math.min(innerHeight, r.bottom);
  const atTop = this === document.body || this === document.documentElement;
  const formBlocked = !!window.__formBlocked;
  window.__formBlocked = false;
  return {
    atTop, formBlocked,
    title: document.title,
    alert: visible('[role=alert]'),
    status: visible('[role=status]'),
    box: atTop || right <= left || bottom <= top ? null : {
      left: left / innerWidth, top: top / innerHeight,
      width: (right - left) / innerWidth, height: (bottom - top) / innerHeight,
    },
  };
}"""


class BlindfoldedBrowser:
    def __init__(self, page_path, show=False, on_step=None, real_site=False):
        self.address = page_path if real_site else Path(page_path).resolve().as_uri()
        self.real_site = real_site
        self.show = show
        self.on_step = on_step
        self.log = []
        self._last_messages = ""
        self._last_alert = ""
        self._new_tabs = []
        self._loading = False

    async def __aenter__(self):
        self._opened = open_browser(self.real_site, self.show)
        context = await self._opened.__aenter__()
        try:
            await self._use(await open_page(context, self.address))
            context.on("page", lambda page: self._new_tabs.append(page))
        except BaseException as error:
            await self._opened.__aexit__(type(error), error, error.__traceback__)
            raise
        return self

    async def __aexit__(self, *error):
        await self._opened.__aexit__(None, None, None)

    async def _use(self, page):
        self.page = page
        self._chrome = await page.context.new_cdp_session(page)

        def watch(request, loading):
            if request.is_navigation_request() and request.frame == page.main_frame:
                self._loading = loading

        page.on("request", lambda request: watch(request, True))
        page.on("requestfailed", lambda request: watch(request, False))
        page.on("domcontentloaded", lambda _: setattr(self, "_loading", False))

    async def press(self, key):
        if key not in ALLOWED_KEYS:
            return f"Not allowed. Use one of: {', '.join(ALLOWED_KEYS)}"
        return await finish_first(self._press(key))

    async def type(self, text):
        return await finish_first(self._type(text))

    async def _press(self, key):
        await self.page.keyboard.press(key)
        return await self._record(f"pressed {key}", may_navigate=key in ("Enter", "Space"))

    async def _type(self, text):
        await self.page.keyboard.type(text)
        return await self._record(f"typed '{text}'")

    async def succeeded(self):
        """Check the example page itself, so we never rely on the AI's word."""
        return SUCCESS_TEXT in await self.page.locator("#success").inner_text()

    async def screenshot(self):
        try:
            return await self.page.screenshot(type="jpeg", quality=70, timeout=5000)
        except Exception:
            return None  # a missing picture should not end the test

    async def _record(self, action, may_navigate=False):
        await self._settle(may_navigate)
        step = {"action": action, **await self._listen()}
        self.log.append(step)
        if self.on_step:
            self.on_step(step, await self.screenshot())
        return step["heard"]

    async def _settle(self, may_navigate):
        if not self.real_site:
            await self.page.wait_for_timeout(50)
            return
        await self.page.wait_for_timeout(700 if may_navigate else 150)
        if self._new_tabs:
            await self._use(self._new_tabs.pop())
            self._new_tabs.clear()
            self._loading = False
            try:
                await self.page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception:
                pass
        for _ in range(40):
            if not self._loading:
                break
            await self.page.wait_for_timeout(250)

    async def _listen(self):
        for _ in range(3):
            try:
                return await self._describe_focus()
            except Exception:  # the page changed while we were listening
                await self.page.wait_for_timeout(700)
        return {"heard": "The page is still loading.", "box": None, "alert": False, "landmark": "a loading page"}

    async def _describe_focus(self):
        # Ask Chrome for the accessibility info of the focused item.
        # This is the same information Chrome hands to real screen readers.
        focused = await self._chrome.send("Runtime.evaluate", {"expression": FOCUSED})
        target = {"objectId": focused["result"]["objectId"]}
        tree = await self._chrome.send("Accessibility.getPartialAXTree", {**target, "fetchRelatives": False})
        reply = await self._chrome.send(
            "Runtime.callFunctionOn", {**target, "functionDeclaration": DESCRIBE, "returnByValue": True}
        )
        page = reply["result"]["value"]
        node = tree["nodes"][0]
        role = node.get("role", {}).get("value", "item")
        name = " ".join(node.get("name", {}).get("value", "").split())[:160]
        value = str(node.get("value", {}).get("value", "")).strip()[:160]

        landmark = None  # a reason to stop and think when moving quickly
        if page["atTop"]:
            heard = f"Top of page. {page['title']}"
            landmark = "the top of the page"
        else:
            if role in TEXT_BOXES:
                landmark = "a text box"
            heard = f"{SPOKEN.get(role, role)}, {name or 'NO NAME'}"
            if value:
                heard += f", contains '{value}'"

        # Alerts and status messages are read aloud when they change.
        messages = " ".join(filter(None, [page["alert"], page["status"]]))
        if messages and messages != self._last_messages:
            heard += f". Message: {messages}"
            landmark = "a message"
        if page["formBlocked"]:
            heard += f". Message: {FORM_BLOCKED}"
            landmark = "a message"
        new_alert = bool(page["alert"]) and page["alert"] != self._last_alert
        self._last_messages, self._last_alert = messages, page["alert"]
        return {"heard": heard, "box": page["box"], "alert": new_alert, "landmark": landmark}
