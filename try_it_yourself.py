"""Be the blind visitor. No AI and no AWS needed.

Run:  python try_it_yourself.py
Goal: request a blanket using only what you hear.
"""
import asyncio

from blindfold import BlindfoldedBrowser

KEYS = {"": "Tab", "b": "Shift+Tab", "e": "Enter", "s": "Space"}


async def main():
    print("Goal: request a blanket.")
    print("Enter = next item | b = back | e = activate | s = space")
    print("t some words = type | q = quit\n")
    async with BlindfoldedBrowser("pages/broken.html") as browser:
        while not await browser.succeeded():
            command = input("> ").strip()
            if command == "q":
                break
            if command.startswith("t "):
                print("  You hear:", await browser.type(command[2:]))
            elif command in KEYS:
                print("  You hear:", await browser.press(KEYS[command]))
            else:
                print("  Unknown command")
        print("\nYou did it!" if await browser.succeeded() else "\nNo blanket requested.")


asyncio.run(main())
