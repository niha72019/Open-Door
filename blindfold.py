"""A browser you can only hear.

It opens a page, presses keys, and reports roughly what a screen reader
would say. It never returns a picture or the page's code.
"""
from pathlib import Path

from playwright.async_api import async_playwright

ALLOWED_KEYS = ["Tab", "Shift+Tab", "Enter", "Space", "ArrowDown", "ArrowUp"]
SUCCESS_TEXT = "Request received"

# Chrome's internal names for things -> the words a person would hear
SPOKEN = {"textbox": "text box", "RootWebArea": "top of page", "generic": "item"}


class BlindfoldedBrowser:
    def __init__(self, page_path, show=False):
        self.url = Path(page_path).resolve().as_uri()
        self.show = show          # True opens a real window so you can watch
        self.log = []             # every step: what was pressed, what was heard
        self._last_messages = ""

    async def __aenter__(self):
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=not self.show, slow_mo=300 if self.show else 0
        )
        self.page = await self._browser.new_page()
        await self.page.goto(self.url)
        self._chrome = await self.page.context.new_cdp_session(self.page)
        return self

    async def __aexit__(self, *error):
        await self._browser.close()
        await self._playwright.stop()

    async def press(self, key):
        if key not in ALLOWED_KEYS:
            return f"Not allowed. Use one of: {', '.join(ALLOWED_KEYS)}"
        await self.page.keyboard.press(key)
        return await self._record(f"pressed {key}")

    async def type(self, text):
        await self.page.keyboard.type(text)
        return await self._record(f"typed '{text}'")

    async def succeeded(self):
        """Check the page itself, so we never rely on the AI's word."""
        return SUCCESS_TEXT in await self.page.locator("#success").inner_text()

    async def _record(self, action):
        await self.page.wait_for_timeout(50)
        heard = await self._listen()
        self.log.append({"action": action, "heard": heard})
        return heard

    async def _listen(self):
        # Ask Chrome for the accessibility info of the focused item.
        # This is the same information Chrome hands to real screen readers.
        focused = await self._chrome.send(
            "Runtime.evaluate", {"expression": "document.activeElement"}
        )
        tree = await self._chrome.send(
            "Accessibility.getPartialAXTree",
            {"objectId": focused["result"]["objectId"], "fetchRelatives": False},
        )
        node = tree["nodes"][0]
        role = node.get("role", {}).get("value", "item")
        name = node.get("name", {}).get("value", "").strip()
        value = str(node.get("value", {}).get("value", "")).strip()

        if await self.page.evaluate("document.activeElement === document.body"):
            heard = f"Top of page. {await self.page.title()}"
        else:
            heard = f"{SPOKEN.get(role, role)}, {name or 'NO NAME'}"
            if value:
                heard += f", contains '{value}'"

        # Alerts and status messages are read aloud when they change.
        messages = " ".join(
            text.strip()
            for text in await self.page.locator("[role=alert], [role=status]").all_inner_texts()
            if text.strip()
        )
        if messages and messages != self._last_messages:
            heard += f". Message: {messages}"
        self._last_messages = messages
        return heard
