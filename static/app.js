const $ = id => document.getElementById(id);
const speech = window.speechSynthesis;
const CODE_LIMIT = 8;

let steps = [];
let testRunning = false;
let watching = false;

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  return el;
}

function bringIntoView(el) {
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({behavior: still ? "auto" : "smooth", block: "start"});
}

// ---- Choosing a website and a task ----

let site = "link";

function chooseSite(choice) {
  site = choice;
  $("try-broken").setAttribute("aria-pressed", choice === "broken");
  $("try-fixed").setAttribute("aria-pressed", choice === "fixed");
  $("example-tasks").hidden = choice === "link";
  $("site-tasks").hidden = choice !== "link";
  if (choice !== "link") $("link").value = "";
  showAlert("");
}

function showAlert(message, field) {
  $("alert").textContent = message;
  for (const id of ["link", "own-task"]) $(id).removeAttribute("aria-invalid");
  if (!field) return;
  $(field).setAttribute("aria-invalid", "true");
  $(field).focus();
}

$("try-broken").onclick = () => chooseSite("broken");
$("try-fixed").onclick = () => chooseSite("fixed");
$("link").oninput = () => { if (site !== "link") chooseSite("link"); };
$("own-task").oninput = () => { $("task-own").checked = true; };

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
  if (nextLine >= steps.length) {
    if (!testRunning) stopListening();
    return;
  }
  const row = $("steps").children[nextLine];
  const current = new SpeechSynthesisUtterance(steps[nextLine].heard.replaceAll("NO NAME", "no name"));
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

// ---- Live view ----

function showPicture(image, outline, folder, number) {
  const {box, picture} = steps[number - 1];
  if (!picture) return false;
  image.onload = () => {
    outline.hidden = !box;
    if (!box) return;
    for (const side of ["left", "top", "width", "height"]) outline.style[side] = `${box[side] * 100}%`;
  };
  image.src = `${folder}/${number}.jpg`;
  image.alt = `The page after step ${number}`;
  image.hidden = false;
  return true;
}

// scrollIntoView would also move the whole page.
function showInLog(row) {
  const log = $("log");
  log.scrollTop = row.offsetTop - log.offsetTop - log.clientHeight + row.offsetHeight + 8;
}

function addSteps(test) {
  const fresh = test.steps.slice(steps.length);
  for (const step of fresh) {
    steps.push(step);
    const row = make("li");
    row.append(make("b", "", `Step ${steps.length}:`), ` ${step.action}, heard “${step.heard}”`);
    $("steps").append(row);
    if (!listening) showInLog(row);
  }
  if (fresh.length && showPicture($("screen"), $("outline"), test.pictures, steps.length))
    $("screen-wait").hidden = true;
  $("counter").textContent = steps.length
    ? `Step ${steps.length} of ${test.total || `up to ${$("counter").dataset.max}`}` : "Waiting for the first step…";
  speakNext();
}

function reset(test) {
  stopListening();
  steps = [];
  $("steps").replaceChildren();
  $("problem-list").replaceChildren();
  const recorded = Boolean(test.recorded_on);
  document.body.classList.toggle("replay", recorded);
  $("playback").hidden = !recorded;
  $("run-title").textContent = recorded ? test.title : `Testing: ${test.title}`;
  $("run-task").textContent = `Task: ${test.task}` +
    (recorded ? `. Recorded on ${test.recorded_on}, and no AI is running now.` : "");
  $("screen").hidden = $("outline").hidden = true;
  $("screen-wait").hidden = false;
  $("screen-wait").textContent = "Opening the website…";
  $("results").hidden = true;
  $("run").hidden = false;
  const mine = !recorded && test.running && Boolean(stopKey(test));
  $("stop").hidden = !mine;
  $("stop").textContent = "Stop test";
  $("stop").removeAttribute("aria-disabled");
  $("status").textContent = `${recorded ? "Recorded test" : "Test"} started. ${$("run-title").textContent}` +
    (mine ? ". To end it early, use the Stop test button." : "");
  bringIntoView($("run"));
}

// ---- Results ----

function shorten(text) {
  return text.length > 900 ? text.slice(0, 900) + " … (shortened)" : text;
}

function codeBox(className, text, other) {
  const shortest = Math.min(text.length, other.length);
  let start = 0;
  while (start < shortest && text[start] === other[start]) start++;
  let end = 0;
  while (end < shortest - start && text.at(-1 - end) === other.at(-1 - end)) end++;
  const changed = text.slice(start, text.length - end);
  const box = make("pre", className);
  const code = make("code");
  code.append(text.slice(0, start), changed ? make("mark", "", changed) : "", text.slice(text.length - end));
  box.append(code);
  return box;
}

function codeSection(group) {
  const section = make("div", "code");
  const button = make("button", "secondary", "Show code");
  const panel = make("div");
  button.type = "button";
  panel.id = `code-${group.kind}`;
  panel.hidden = true;
  button.setAttribute("aria-controls", panel.id);
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-label", `Show code: ${group.title}`);
  button.onclick = () => {
    panel.hidden = !panel.hidden;
    button.textContent = panel.hidden ? "Show code" : "Hide code";
    button.setAttribute("aria-label", `${button.textContent}: ${group.title}`);
    button.setAttribute("aria-expanded", String(!panel.hidden));
  };
  panel.append(make("h4", "", "Before"), make("h4", "", "After"));
  for (const {html, fixed_html} of group.items.slice(0, CODE_LIMIT)) {
    const before = shorten(html), after = shorten(fixed_html);
    panel.append(codeBox("before", before, after), codeBox("after", after, before));
  }
  const more = group.items.length - CODE_LIMIT;
  if (more > 0) panel.append(make("p", "quiet", `And ${more} more like these.`));
  if (group.kind.endsWith("-name"))
    panel.append(make("p", "quiet", "Names are suggested from the page’s code, so check that each one is right."));
  section.append(button, panel);
  return section;
}

function advice(title, text) {
  const part = make("div");
  part.append(make("h4", "", title), make("p", "", text));
  return part;
}

function showProblems(groups, realSite) {
  const where = realSite ? "on the first page" : "on this page";
  if (!groups) {
    $("problems-title").textContent = "We couldn’t check this page’s code";
    $("problems-note").textContent = "The page took too long to check, so there is no problem list this time.";
    return;
  }
  $("problems-title").textContent = groups.length ? "What to fix" : "No problems found by the code check";
  $("problems-note").textContent = groups.length
    ? `Found ${where} by code, not by the AI.`
    : `We found no unnamed buttons, links or text boxes ${where}, and nothing that needs a mouse. ` +
      "Other kinds of problems are still possible.";
  for (const group of groups) {
    const item = make("li", "card");
    const parts = make("div", "advice");
    parts.append(advice("Why this matters", group.why), advice("How to fix it", group.how));
    item.append(make("h3", "", group.title), parts, codeSection(group));
    $("problem-list").append(item);
  }
}

function showStopped(test) {
  const count = `${steps.length} step${steps.length === 1 ? "" : "s"}`;
  $("run-title").textContent = "Test stopped";
  $("run-task").textContent = `${test.title}. Task: ${test.task}`;
  $("screen-wait").textContent = "The test was stopped before the first step.";
  $("counter").textContent = `Stopped after ${count}`;
  $("status").textContent = `Test stopped after ${count}.`;
  bringIntoView($("run"));
}

function showEnd(test) {
  // Hiding the button would drop the keyboard back to the top of the page.
  if (document.activeElement === $("stop")) $("run-title").focus({preventScroll: true});
  $("stop").hidden = true;
  if (test.stopped) return showStopped(test);
  if (test.error) {
    $("screen-wait").textContent = "The test stopped.";
    $("run").hidden = !steps.length;
    showAlert(test.error);
    bringIntoView($("start"));
    return;
  }
  showAlert("");
  const {done, ended, story, key_step, key_step_is_alert, groups} = test.report;
  const result = `blind visitor ${done ? "could" : "could not"} finish this task`;
  const verdict = test.real_site ? `The AI reports that a ${result}` : `A ${result}`;
  const limits = {steps: "our step limit", time: "our 3-minute limit"};
  const limit = !done && limits[ended]
    ? `It stopped at ${limits[ended]}, so more time might have helped. ` : "";
  const source = test.real_site
    ? "On a real website we can’t confirm the result with code, so treat it as the AI’s opinion."
    : "Confirmed by code: we checked whether the example page received the request.";
  $("verdict").textContent = verdict;
  $("verdict-card").classList.toggle("done", done);
  $("story").textContent = story;
  $("checked-by").textContent = limit + source;
  $("counter").textContent = `${steps.length} steps in total`;
  const pictured = steps.length > 0 && showPicture($("key-screen"), $("key-outline"), test.pictures, key_step);
  $("key-figure").hidden = !pictured;
  if (pictured) {
    const label = done ? "Where it finished" : key_step_is_alert ? "Where it got stuck" : "Where it stopped";
    $("key-caption").textContent = `${label}, step ${key_step}: heard “${steps[key_step - 1].heard}”`;
  }
  showProblems(groups, test.real_site);
  $("results").hidden = false;
  $("status").textContent = `${test.recorded_on ? "Recorded test" : "Test"} finished. ${verdict}. The results are below.`;
  $("playback").hidden = true;
  if (test.recorded && test.site !== "link") {
    $(`watch-${test.site}`).hidden = $("watch-note").hidden = false;
    $("watch-none").hidden = true;
  }
  bringIntoView($("results"));
}

// ---- Running a test ----

// Kept for this tab, so the Stop button survives a reload.
function stopKey(test) {
  const saved = JSON.parse(sessionStorage.getItem("stop") || "{}");
  return saved.id === test.id ? saved.key : null;
}

$("stop").onclick = async () => {
  if ($("stop").getAttribute("aria-disabled")) return;
  // aria-disabled, unlike disabled, keeps the keyboard on the button.
  $("stop").setAttribute("aria-disabled", "true");
  $("stop").textContent = "Stopping…";
  $("status").textContent = "Stopping after the current step.";
  const {key} = JSON.parse(sessionStorage.getItem("stop"));
  let problem = "Open Door is not answering, so the test was not stopped.";
  try {
    const reply = await fetch("/stop", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({stop_key: key}),
    });
    if (reply.ok) return;
    problem = (await reply.json()).message;
  } catch {}
  $("stop").removeAttribute("aria-disabled");
  $("stop").textContent = "Stop test";
  $("status").textContent = "";
  showAlert(problem);
};

async function watch() {
  if (watching) return;
  watching = true;
  playback++;
  testRunning = true;
  let shown = null;
  let failures = 0;
  while (testRunning) {
    try {
      const test = await (await fetch("/status")).json();
      failures = 0;
      if (test.id !== shown) {
        reset(test);
        shown = test.id;
      }
      addSteps(test);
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
  showAlert("");
  const chosen = document.querySelector("[name=task]:checked");
  const task = chosen.id === "task-own" ? $("own-task").value : chosen.value;
  try {
    const reply = await fetch("/test", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({site, link: $("link").value, task}),
    });
    const {message, field, id, stop_key} = await reply.json();
    if (reply.ok) {
      sessionStorage.setItem("stop", JSON.stringify({id, key: stop_key}));
      return watch();
    }
    showAlert(message, field);
  } catch {
    showAlert("Open Door is not answering. Check that app.py is still running.");
  }
};

// ---- Watching a recorded test ----

let playback = 0;  // changes when a replay should give way to something newer
let paused = false;
let skipping = false;

const wait = time => new Promise(done => setTimeout(done, time));

function setPaused(value) {
  paused = value;
  $("pause").textContent = paused ? "Play" : "Pause";
}

async function replay(example) {
  if (watching) return showAlert("A test is already running");
  showAlert("");
  const mine = ++playback;
  let test;
  try {
    const reply = await fetch(`/recording/${example}`);
    test = await reply.json();
    if (!reply.ok) return showAlert(test.message);
  } catch {
    return showAlert("Open Door is not answering. Check that app.py is still running.");
  }
  if (mine !== playback) return;
  testRunning = true;
  skipping = false;
  setPaused(false);
  reset(test);
  const total = test.steps.length;
  await wait(1200);
  for (let count = 1; count <= total && mine === playback && !skipping; count++) {
    addSteps({...test, total, steps: test.steps.slice(0, count)});
    const until = Date.now() + 900 + 22 * test.steps[count - 1].heard.length;
    // With Listen on, each step waits for the voice to catch up.
    while (mine === playback && !skipping && (paused || utterance || Date.now() < until)) await wait(100);
  }
  if (mine !== playback) return;
  addSteps({...test, total});
  testRunning = false;
  showEnd(test);
  speakNext();
}

$("watch-broken").onclick = () => replay("broken");
$("watch-fixed").onclick = () => replay("fixed");
$("pause").onclick = () => setPaused(!paused);
$("skip").onclick = () => { skipping = true; };

// Reloading the page, or opening a second tab, rejoins a test in progress.
fetch("/status").then(reply => reply.json()).then(test => { if (test.running) watch(); }).catch(() => {});
