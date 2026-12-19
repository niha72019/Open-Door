const $ = id => document.getElementById(id);
const speech = window.speechSynthesis;

let lines = [];
let testRunning = false;
let watching = false;

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
}

// ---- Listen button ----

let listening = false;
let nextLine = 0;
let utterance = null;  // Chrome can drop an utterance that nothing refers to

function stopListening() {
  listening = false;
  utterance = null;
  speech?.cancel();
  $("listen").textContent = "Listen";
  document.querySelector(".speaking")?.classList.remove("speaking");
}

function speakNext() {
  if (!listening || utterance) return;
  if (nextLine >= lines.length) {
    if (!testRunning) stopListening();
    return;
  }
  const row = $("steps").children[nextLine];
  const current = new SpeechSynthesisUtterance(lines[nextLine].replaceAll("NO NAME", "no name"));
  current.lang = "en";
  utterance = current;
  nextLine += 1;
  row.classList.add("speaking");
  showInLog(row);
  current.onend = current.onerror = () => {
    row.classList.remove("speaking");
    if (utterance !== current) return;
    utterance = null;
    speakNext();
  };
  speech.speak(current);
}

$("listen").hidden = !speech;
$("listen").onclick = () => {
  if (listening) return stopListening();
  speech.cancel();
  listening = true;
  nextLine = 0;
  $("listen").textContent = "Stop listening";
  speakNext();
};

// ---- Live steps ----

// scrollIntoView would also move the whole page.
function showInLog(row) {
  const log = $("log");
  log.scrollTop = row.offsetTop - log.offsetTop - log.clientHeight + row.offsetHeight + 8;
}

function addSteps(steps) {
  for (const {action, heard} of steps.slice(lines.length)) {
    const row = make("li");
    row.append(make("span", "action", action[0].toUpperCase() + action.slice(1)), make("span", "heard", heard));
    $("steps").append(row);
    lines.push(heard);
    if (!listening) showInLog(row);
  }
  $("counter").textContent = `${lines.length} ${lines.length === 1 ? "step" : "steps"} so far`;
  speakNext();
}

// ---- Results ----

function reset() {
  stopListening();
  lines = [];
  $("steps").replaceChildren();
  $("problem-list").replaceChildren();
  $("live").hidden = false;
  $("problems").hidden = true;
  $("result").className = "card result";
  $("result-title").textContent = "Testing…";
  $("story-title").hidden = true;
  $("story").textContent = "The AI is finding its way around the page. This usually takes a minute or two.";
}

function highlighted(text, other) {
  let start = 0;
  while (start < Math.min(text.length, other.length) && text[start] === other[start]) start++;
  let end = 0;
  while (end < Math.min(text.length, other.length) - start && text.at(-1 - end) === other.at(-1 - end)) end++;
  const code = make("code");
  const changed = text.slice(start, text.length - end);
  code.append(text.slice(0, start), changed ? make("mark", "", changed) : "", text.slice(text.length - end));
  return code;
}

function codeBox(className, title, text, other) {
  const box = make("div", className);
  const pre = make("pre");
  pre.append(highlighted(text, other));
  box.append(make("h3", "", title), pre);
  return box;
}

function showProblems(problems) {
  const count = problems.length;
  $("problems-title").textContent =
    count ? `${count} ${count === 1 ? "problem" : "problems"} to fix` : "No problems found";
  $("problems-note").textContent = count
    ? "Found by checking the page’s code, not by the AI. Someone should confirm any suggested names."
    : "Every button, link and text box has a name, and everything clickable works with a keyboard.";
  for (const {problem, html, fixed_html} of problems) {
    const item = make("li", "card");
    const compare = make("div", "compare");
    compare.append(codeBox("before", "Before", html, fixed_html), codeBox("after", "After", fixed_html, html));
    item.append(make("p", "problem-text", problem), compare);
    $("problem-list").append(item);
  }
  $("problems").hidden = false;
}

function showEnd({report, error}) {
  $("alert").textContent = "";
  $("counter").textContent = `${lines.length} steps in total`;
  if (error) {
    $("result-title").textContent = "The test stopped";
    $("story").textContent = error;
    $("status").textContent = error;
    return;
  }
  const title = report.succeeded ? "Request sent" : "Couldn’t request a blanket";
  $("result").classList.add(report.succeeded ? "sent" : "blocked");
  $("result-title").textContent = title;
  $("story-title").hidden = false;
  $("story").textContent = report.explanation;
  showProblems(report.problems);
  $("status").textContent = `Test finished: ${title}. The details are below.`;
}

// ---- Running a test ----

async function watch() {
  if (watching) return;
  watching = true;
  testRunning = true;
  let shown = null;
  let failures = 0;
  while (testRunning) {
    try {
      const test = await (await fetch("/status")).json();
      failures = 0;
      if (test.id !== shown) {
        reset();
        shown = test.id;
      }
      $("status").textContent = `Testing the ${test.page} blanket page…`;
      addSteps(test.steps);
      if (!test.running) {
        testRunning = false;
        showEnd(test);
      }
    } catch (error) {
      console.error(error);
      if (++failures === 5) {
        testRunning = false;
        showEnd({error: "Lost contact with Open Door. Check that app.py is still running."});
      }
    }
    if (testRunning) await new Promise(done => setTimeout(done, 500));
  }
  speakNext();
  watching = false;
}

$("start").onsubmit = async event => {
  event.preventDefault();
  $("alert").textContent = "";
  const page = new FormData($("start")).get("page");
  try {
    const reply = await fetch("/test", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({page}),
    });
    if (reply.ok) return watch();
    $("alert").textContent = (await reply.json()).message;
  } catch {
    $("alert").textContent = "Open Door is not answering. Check that app.py is still running.";
  }
};

// Reloading the page, or opening a second tab, rejoins a test in progress.
fetch("/status").then(reply => reply.json()).then(test => {
  if (!test.running) return;
  $(`page-${test.page}`).checked = true;
  watch();
}).catch(() => {});
