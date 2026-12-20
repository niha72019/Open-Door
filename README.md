# Open Door

**Checks whether a blind person can actually use a website, starting with winter help pages.**

- **Try it live:** [http://3.110.168.75](http://3.110.168.75)
- **Watch the demo video:** [https://youtu.be/Zg2INYJZL5s](https://youtu.be/Zg2INYJZL5s)

## The problem

In winter, people go online to ask for blankets, shelter and other help. If a page has buttons with no names or choices that only work with a mouse, a blind person may not be able to ask at all. The same mistakes exist across the web, and the people who run these pages often don't know.

## The idea

Open Door is like a crash-test dummy for websites. An AI uses the page the way a blind person does, with only a keyboard and the words a screen reader would say, and shows where they would get stuck.

## How it works

1. **Choose a website and a task.** Use our example blanket charity or paste a link to a public website.
2. **The AI tries to finish the task without seeing the page.** You watch the page on one side and follow what a blind visitor hears on the other.
3. **You see the result and what to fix.** Separate code checks, not the AI, find the problems and suggest repaired HTML.

![Diagram of one Open Door test. The visitor's browser connects to an Amazon EC2 server in Mumbai, where Nginx and Gunicorn run the Flask app. The app starts an AI agent built with Strands Agents. The agent asks Google Gemini which key to press next, then presses it in a hidden Chrome browser controlled by Playwright. Chrome opens the website being tested and reports what a screen reader would say. Separate code checks find unnamed buttons, unlabelled boxes and mouse-only controls, and suggest fixes.](docs/architecture.png)

## What it finds and fixes

| Problem | Suggested fix |
| --- | --- |
| Buttons and links with no name | Add a name that a screen reader can say |
| Text boxes with no label | Connect a label to the box |
| Controls that only work with a mouse | Make them work with a keyboard too |

**Result on our example page:** the code check found **8 problems**: 3 unnamed buttons, 2 unlabelled text boxes and 3 mouse-only choices. The AI could not request a blanket. On the fixed page, the check found **0 problems** and the AI sent the request.

Open Door is a quick first check for these problems, not a full accessibility audit. Testing with blind people is still the best way to be sure.

## Built on AWS

- **Strands Agents**, an AWS open-source project, runs the agent loop: listen, choose a key, press it, repeat.
- **Amazon EC2** hosts the live app on a t3.small server with Ubuntu 24.04, Nginx, Gunicorn and systemd.

**About the AI model:** I planned to use Amazon Bedrock, but access was blocked on my new AWS account. The model is Google Gemini, used through Strands.

## Safety

- It never submits forms on real websites.
- It refuses private and internal network addresses, including after a redirect.
- It runs one test at a time, with up to 40 steps or 3 minutes for each.
- It allows 15 live tests a day in total, and each visitor waits 2 minutes between tests. Recorded tests don't use the AI, so they don't count.

## Run it locally

You need Python 3.12 or newer and a [Gemini API key](https://aistudio.google.com/apikey).

1. Get the code and create a virtual environment:

   ```
   git clone https://github.com/niha72019/Open-Door.git
   cd Open-Door
   python -m venv .venv
   ```

2. Activate it. On Windows, run `.venv\Scripts\activate`. On Mac or Linux, run `source .venv/bin/activate`.

3. Install what it needs:

   ```
   pip install -r requirements.txt
   playwright install chromium
   ```

4. Create a file called `.env` in the project folder, and never share or commit it:

   ```
   GEMINI_API_KEY=your-key-here
   GEMINI_MODEL=gemini-3.1-flash-lite
   ```

5. Run `python app.py` and open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## What's next

- Open pull requests with the suggested fixes
- A browser extension to check the page you are on

## Tools used

Strands Agents, Amazon EC2, Google Gemini, Playwright, Flask, Nginx and Gunicorn. Claude was used as an AI coding assistant.

The blanket charity in the example is made up.

Made by **Niharika Chauhan** for **Winter Hacks 2026**.
