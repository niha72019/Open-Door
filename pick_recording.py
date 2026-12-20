"""Choose which recorded tests visitors see.

Run:  python3 pick_recording.py
"""
import json
import shutil
from datetime import datetime
from pathlib import Path

RECORDINGS = Path(__file__).parent / "recordings"
LIMITS = {"steps": ", hit the step limit", "time": ", hit the time limit"}


def load_recordings():
    """Finished tests of our two examples, newest first."""
    found = []
    for folder in sorted(RECORDINGS.glob("[0-9]*-*"), reverse=True):
        try:
            test = json.loads((folder / "test.json").read_text(encoding="utf-8"))
            if test["site"] not in ("broken", "fixed"):
                continue
            date = datetime.strptime(folder.name[:15], "%Y%m%d-%H%M%S")
            report = test["report"]
            result = "finished" if report["done"] else "could not finish" + LIMITS.get(report["ended"], "")
            found.append((folder, test["site"], f"{date:%d %b %Y, %H:%M}", f"{result} ({len(test['steps'])} steps)"))
        except (OSError, ValueError, KeyError, TypeError):
            print(f"Skipped {folder.name}: it is incomplete or cannot be read.")
    return found


def copy_to_example(folder, site):
    target = RECORDINGS / f"example-{site}"
    new = RECORDINGS / f"example-{site}.new"
    # Copy first, so a failed copy leaves the old choice in place.
    if new.exists():
        shutil.rmtree(new)
    shutil.copytree(folder, new)
    if target.exists():
        shutil.rmtree(target)
    new.rename(target)


def main():
    found = load_recordings()
    if not found:
        print("No recordings of the broken or fixed example were found.")
        return
    print("Recordings of our examples, newest first:\n")
    for number, (_, site, date, result) in enumerate(found, 1):
        print(f"{number:>3}.  {date}  {site:<6}  {result}")
    choice = input("\nType a number to choose one, or press Enter to leave: ").strip()
    if not choice:
        return
    if not choice.isdecimal() or not 1 <= int(choice) <= len(found):
        print("That number is not in the list. Nothing was changed.")
        return
    folder, site, date, _ = found[int(choice) - 1]
    if (RECORDINGS / f"example-{site}").exists():
        if input(f"Replace the current {site} example? (y/n): ").strip().lower() != "y":
            print("Nothing was changed.")
            return
    try:
        copy_to_example(folder, site)
    except PermissionError:
        print("You do not have permission to write there. Try again with sudo in front of the command.")
        return
    print(f"Done. Visitors will now see the {site} example from {date}.")


if __name__ == "__main__":
    main()
