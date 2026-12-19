"""The Open Door website.

Run:  python app.py      then open http://127.0.0.1:5000
"""
import asyncio
import json
import threading
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, render_template, request, send_from_directory

from agent import GOAL, MAX_STEPS, AIUnavailable, run_test
from checks import group_problems
from safety import SiteError, check_link

ROOT = Path(__file__).parent
EXAMPLES = {
    "broken": {"title": "Our example: a blanket charity with hidden problems", "path": ROOT / "pages/broken.html"},
    "fixed": {"title": "Our example, fixed: the same charity after repairs", "path": ROOT / "pages/fixed.html"},
}
TASKS = ["Find how to donate", "Find the contact page", "Find how to ask for help"]
RECORDINGS = ROOT / "recordings"
TIME_LIMIT = 300  # seconds, so a silent AI service cannot block later tests

load_dotenv(ROOT / ".env")
app = Flask(__name__)
one_at_a_time = threading.Lock()
current = {"id": 0, "running": False}
screenshots = {}


def run_in_background(test, pictures, page, goal):
    def on_step(step, picture):
        if picture:
            pictures[len(test["steps"]) + 1] = picture
        test["steps"].append({**step, "picture": bool(picture)})

    def on_loop_error(loop, context):
        # Dropped website connections and leftover Gemini ones are harmless.
        error = context.get("exception")
        if not isinstance(error, ConnectionError) and str(error) != "Event loop is closed":
            loop.default_exception_handler(context)

    async def run():
        asyncio.get_running_loop().set_exception_handler(on_loop_error)
        return await asyncio.wait_for(
            run_test(page, goal=goal, real_site=test["real_site"], on_step=on_step), TIME_LIMIT
        )

    try:
        test["report"] = describe(asyncio.run(run()))
        test["recorded"] = save_recording(test, pictures, goal)
    except SiteError as error:
        test["error"] = str(error)
    except AIUnavailable as error:
        print("AI service failed:", type(error.__cause__).__name__, "-", error.__cause__)
        test["error"] = str(error)
    except asyncio.TimeoutError:
        test["error"] = "The test took too long and was stopped. Please try again."
    except Exception as error:
        # Details stay in the terminal because they may contain account information.
        print("Test failed:", type(error).__name__, "-", error)
        test["error"] = "The test could not finish. Please try again in a minute."
    finally:
        test["running"] = False
        one_at_a_time.release()


def describe(report):
    alerts = [number for number, step in enumerate(report["steps"], 1) if step["alert"]]
    key_step = alerts[-1] if alerts and not report["done"] else len(report["steps"])
    return {
        "done": bool(report["done"]),
        "ended": report["ended"],
        "story": report["explanation"],
        "key_step": key_step,
        "key_step_is_alert": key_step in alerts,
        "groups": None if report["problems"] is None else group_problems(report["problems"]),
    }


def save_recording(test, pictures, goal):
    now = datetime.now()
    folder = RECORDINGS / f"{now:%Y%m%d-%H%M%S}-{test['site']}"
    kept = ("site", "title", "task", "real_site", "steps", "report")
    details = {**{key: test[key] for key in kept}, "goal": goal, "recorded_on": f"{now.day} {now:%B %Y}"}
    try:
        folder.mkdir(parents=True)
        for number, picture in pictures.items():
            (folder / f"{number}.jpg").write_bytes(picture)
        # Written last, so a folder with test.json is always complete.
        (folder / "test.json").write_text(json.dumps(details, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except OSError as error:
        print("Recording not saved:", error)
        return False


def find_recording(site):
    """The chosen recording of an example, or else the newest one."""
    chosen = RECORDINGS / f"example-{site}"
    newest = sorted(RECORDINGS.glob(f"[0-9]*-{site}"), reverse=True)
    return next((folder for folder in [chosen, *newest] if (folder / "test.json").exists()), None)


@app.get("/")
def home():
    recorded = {site: find_recording(site) is not None for site in EXAMPLES}
    return render_template("index.html", tasks=TASKS, max_steps=MAX_STEPS, recorded=recorded)


@app.post("/test")
def start_test():
    global current, screenshots
    choice = request.get_json(silent=True) or {}
    site = choice.get("site")
    if site in EXAMPLES:
        page, title, task, goal = EXAMPLES[site]["path"], EXAMPLES[site]["title"], "Request 2 blankets", GOAL
    elif site == "link":
        task = goal = " ".join(str(choice.get("task") or "").split())[:200]
        link = str(choice.get("link") or "").strip()
        if not link:
            return jsonify(message="Paste a website link, or choose one of our examples.", field="link"), 400
        if not task:
            return jsonify(message="Choose a task, or type your own.", field="own-task"), 400
        try:
            page = title = check_link(link)
        except SiteError as error:
            return jsonify(message=str(error), field="link"), 400
    else:
        return jsonify(message="Choose a website to test."), 400

    if not one_at_a_time.acquire(blocking=False):
        return jsonify(message="A test is already running"), 409
    screenshots = {}
    number = current["id"] + 1
    current = {
        "id": number, "running": True, "site": site, "title": title, "task": task,
        "real_site": site == "link", "steps": [], "report": None, "error": None,
        "pictures": f"/picture/{number}", "recorded": False,
    }
    threading.Thread(target=run_in_background, args=(current, screenshots, page, goal), daemon=True).start()
    return jsonify(message="Test started"), 202


@app.get("/status")
def status():
    return jsonify(current)


@app.get("/picture/<int:test_id>/<int:step>.jpg")
def picture(test_id, step):
    if test_id != current["id"] or step not in screenshots:
        abort(404)
    return Response(screenshots[step], mimetype="image/jpeg")


@app.get("/recording/<site>")
def recording(site):
    folder = find_recording(site) if site in EXAMPLES else None
    if not folder:
        return jsonify(message="There is no recording of this example yet."), 404
    details = json.loads((folder / "test.json").read_text(encoding="utf-8"))
    return jsonify({**details, "pictures": f"/recorded/{folder.name}"})


@app.get("/recorded/<folder>/<int:step>.jpg")
def recorded_picture(folder, step):
    return send_from_directory(RECORDINGS, f"{folder}/{step}.jpg")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
