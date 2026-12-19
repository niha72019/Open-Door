"""The Open Door results page.

Run:  python app.py      then open http://127.0.0.1:5000
"""
import asyncio
import threading
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

from agent import run_test

ROOT = Path(__file__).parent
PAGES = {
    "broken": {"title": "Broken blanket page", "path": ROOT / "pages/broken.html"},
    "fixed": {"title": "Fixed blanket page", "path": ROOT / "pages/fixed.html"},
}
TIME_LIMIT = 300  # seconds, so a silent AI service cannot block later tests

load_dotenv(ROOT / ".env")
app = Flask(__name__)
one_at_a_time = threading.Lock()
current = {"id": 0, "running": False, "page": None, "steps": [], "report": None, "error": None}


def run_in_background(test):
    def on_step(action, heard):
        test["steps"].append({"action": action, "heard": heard})

    async def run():
        path = PAGES[test["page"]]["path"]
        return await asyncio.wait_for(run_test(path, on_step=on_step), TIME_LIMIT)

    try:
        report = asyncio.run(run())
        test["report"] = {key: report[key] for key in ("succeeded", "explanation", "problems")}
    except asyncio.TimeoutError:
        test["error"] = "The test took too long and was stopped. Please try again."
    except Exception as error:
        # Details stay in the terminal because they may contain account information.
        print("Test failed:", type(error).__name__, "-", error)
        test["error"] = "The test could not finish. The terminal window shows the reason."
    finally:
        test["running"] = False
        one_at_a_time.release()


@app.get("/")
def home():
    return render_template("index.html", pages=PAGES)


@app.post("/test")
def start_test():
    global current
    page = (request.get_json(silent=True) or {}).get("page")
    if page not in PAGES:
        return jsonify(message="Please choose a page to test."), 400
    if not one_at_a_time.acquire(blocking=False):
        return jsonify(message="A test is already running"), 409
    current = {"id": current["id"] + 1, "running": True, "page": page, "steps": [], "report": None, "error": None}
    threading.Thread(target=run_in_background, args=(current,), daemon=True).start()
    return jsonify(message="Test started"), 202


@app.get("/status")
def status():
    return jsonify(current)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
