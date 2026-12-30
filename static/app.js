import { showChart } from "./charts.js";
import { startHills } from "./hills.js";
import { EASE, add, animate, fadeUp, still } from "./motion.js";

const form = document.getElementById("form");
const drop = document.getElementById("drop");
const fileInput = document.getElementById("file");
const fileName = document.getElementById("file-name");
const fileHint = document.getElementById("file-hint");
const questionInput = document.getElementById("question");
const askButton = document.getElementById("ask");
const errorText = document.getElementById("error");
const about = document.getElementById("about");
const empty = document.getElementById("empty");
const cards = document.getElementById("cards");
const formPlace = document.getElementById("form-place");
const setHillsBusy = startHills(
  document.getElementById("hills"), document.querySelector(".panel"), still,
);

// Once the top panel is scrolled away, the same form becomes a slim bar at the bottom.
new IntersectionObserver(([entry]) => {
  const away = !entry.isIntersecting && entry.boundingClientRect.top < 0;
  if (away === form.classList.contains("docked")) return;
  formPlace.style.height = away ? `${formPlace.offsetHeight}px` : "";
  form.classList.toggle("docked", away);
  if (away) fadeUp(form);
}).observe(formPlace);

// The file

const MAX_FILE_SIZE = 100 * 1024 * 1024;

function isCsv(file) {
  return file.name.toLowerCase().endsWith(".csv");
}

// Notes are saved a moment after typing stops, and before a question is sent.
const MAX_NOTES = 1000;
let saveNotesNow = async () => {};

function addNotes(file, saved) {
  const box = add(about, "div", "", "notes");
  const title = add(box, "h3", "Notes about this data");
  title.id = "notes-title";
  const hint = saved
    ? "You saved these for a file with this name. They are sent to the AI with each question."
    : "Write what the file itself does not say. Notes are sent to the AI with each question.";
  add(box, "p", hint, "muted small");
  const input = add(box, "textarea");
  input.value = saved;
  input.rows = 3;
  input.maxLength = MAX_NOTES;
  input.placeholder = "Invoices starting with C are cancelled. Prices are in pounds.";
  input.setAttribute("aria-labelledby", title.id);
  const row = add(box, "p", "", "notes-state muted small");
  const state = add(row, "span");
  state.setAttribute("role", "status");
  const count = add(row, "span");

  let timer;
  let last = saved;
  let saving = Promise.resolve();
  async function send() {
    const notes = input.value;
    if (notes === last) return;
    try {
      const response = await fetch("/notes", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_name: file.name, notes }),
        keepalive: true,
      });
      if (!response.ok) throw new Error();
      last = notes;
      if (input.value === notes) state.textContent = "Saved";
    } catch {
      state.textContent = "Could not save. Check that the server is still running.";
    }
  }
  const save = () => {
    clearTimeout(timer);
    saving = saving.then(send); // one at a time, so an older note never replaces a newer one
    return saving;
  };
  const showCount = () => {
    const near = input.value.length > MAX_NOTES * 0.9;
    count.textContent = near ? `${input.value.length} of ${MAX_NOTES} characters` : "";
  };
  input.addEventListener("input", () => {
    state.textContent = "";
    showCount();
    clearTimeout(timer);
    timer = setTimeout(save, 700);
  });
  input.addEventListener("blur", save);
  showCount();
  saveNotesNow = save;
}
addEventListener("pagehide", () => saveNotesNow());

async function showFile() {
  saveNotesNow();
  saveNotesNow = async () => {};
  const file = fileInput.files[0];
  errorText.textContent = "";
  about.hidden = true;
  about.replaceChildren();
  updateCleaningLinks("");
  drop.classList.toggle("chosen", Boolean(file));
  fileName.textContent = file ? file.name : "Choose a CSV file";
  fileHint.textContent = file ? "Choose or drop another" : "or drop it here, up to 100 MB";
  if (!file) return;
  if (!isCsv(file)) {
    errorText.textContent = "Only CSV files are supported.";
    return;
  }
  if (file.size > MAX_FILE_SIZE) {
    errorText.textContent = "The file is larger than 100 MB.";
    return;
  }

  const showStatus = (text) => {
    if (fileInput.files[0] === file) fileHint.textContent = text;
  };
  showStatus("Reading the file...");
  const data = new FormData();
  data.append("file", file);
  try {
    const response = await fetch("/about", { method: "POST", body: data });
    const last = response.ok
      ? await readLines(response, showStatus)
      : { error: String((await response.json()).detail) };
    if (fileInput.files[0] !== file) return; // another file was chosen meanwhile
    if (last.result) showAbout(file, last.result);
    else errorText.textContent = last.error;
  } catch {
    if (fileInput.files[0] !== file) return;
    errorText.textContent = "Could not reach the server. Check that it is still running.";
  }
  showStatus("Choose or drop another");
}

function showAbout(file, details) {
  about.hidden = false;
  add(about, "p", "About this file", "muted small");
  add(about, "h2", file.name);
  const facts = add(about, "dl", "", "facts");
  const fact = (name, value) => {
    const pair = add(facts, "div");
    add(pair, "dt", name);
    add(pair, "dd", value);
  };
  fact("Rows", details.rows.toLocaleString("en-US"));
  fact("Columns", String(details.columns.length));
  for (const dates of details.dates.slice(0, 2)) {
    fact(dates.column, dates.first === dates.last ? dates.first : `${dates.first} to ${dates.last}`);
  }

  addNotes(file, details.user_notes);

  if (details.counted.length || details.notes.length) {
    const cleaning = add(about, "div", "", "cleaning");
    add(cleaning, "h3", "What was cleaned");
    add(cleaning, "p", "This was done in a copy. Your file is not changed.", "muted small");
    const counts = add(cleaning, "div", "", "counts");
    for (const { count, label } of details.counted) {
      const item = add(counts, "p");
      add(item, "strong", count.toLocaleString("en-US"));
      add(item, "span", label);
    }
    for (const note of details.notes) add(cleaning, "p", note, "muted small");
    updateCleaningLinks(file.name);
  }
  const rows = addFold(about, "First rows after cleaning");
  const table = add(addScroll(rows, "First rows"), "table", "", "wide");
  const head = table.createTHead().insertRow();
  for (const name of details.columns) add(head, "th", name).scope = "col";
  const body = table.createTBody();
  for (const values of details.preview) {
    const row = body.insertRow();
    for (const value of values) add(row, "td", value);
  }
  fadeUp(about);
}

// An answer links to the cleaning notes only while they are about the same file.
function updateCleaningLinks(name) {
  for (const link of document.querySelectorAll(".cleaning-link")) {
    link.hidden = link.dataset.file !== name;
  }
}

// Dragging moves over the parts inside, so count how many the file is over.
let dragDepth = 0;
form.addEventListener("dragenter", () => { dragDepth += 1; drop.classList.add("over"); });
form.addEventListener("dragleave", () => {
  dragDepth -= 1;
  if (!dragDepth) drop.classList.remove("over");
});
document.addEventListener("dragover", (event) => event.preventDefault());
document.addEventListener("drop", (event) => {
  event.preventDefault();
  dragDepth = 0;
  drop.classList.remove("over");
  if (!form.contains(event.target) || !event.dataTransfer.files.length) return;
  fileInput.files = event.dataTransfer.files;
  showFile();
});
fileInput.addEventListener("change", showFile);

// Small parts used in several places

function addScroll(parent, name) {
  const box = add(parent, "div", "", "scroll");
  box.tabIndex = 0;
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", name);
  return box;
}

function addFold(parent, title) {
  const fold = add(parent, "div", "", "fold");
  const button = add(fold, "button", title, "small");
  button.type = "button";
  button.setAttribute("aria-expanded", "false");
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") === "true";
    button.setAttribute("aria-expanded", String(!open));
  });
  return add(add(fold, "div", "", "fold-space"), "div");
}

// Cards

// Change the cards, then slide the ones that moved from their old place to the new one.
function rearrange(change) {
  const before = new Map([...cards.children].map((card) => [card, card.getBoundingClientRect()]));
  change();
  empty.hidden = cards.children.length > 0;
  for (const [card, old] of before) {
    if (!card.isConnected) continue;
    const now = card.getBoundingClientRect();
    const [x, y] = [old.left - now.left, old.top - now.top];
    if (x || y) {
      animate(card, [{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], 500);
    }
  }
}

function addCard(file, question) {
  const card = document.createElement("article");
  card.className = "card open";
  const lead = add(card, "div", "", "lead");
  const top = add(lead, "div", "", "top");
  const asked = add(top, "p", "", "asked");
  add(asked, "span", question).hidden = true;
  add(asked, "span", file.name);
  const toggle = add(top, "button", "", "icon toggle");
  toggle.type = "button";
  toggle.setAttribute("aria-label", `Details: ${question}`);
  const remove = add(top, "button", "\u00d7", "icon");
  remove.type = "button";
  remove.setAttribute("aria-label", `Remove: ${question}`);
  const words = add(lead, "div", "", "words");
  words.setAttribute("aria-live", "polite");
  const heading = add(words, "h2", question, "point");
  const body = add(add(card, "div", "", "fold-space"), "div", "", "body");

  // A folded card opens with a click anywhere on it.
  lead.addEventListener("click", (event) => {
    if (remove.contains(event.target)) return;
    if (toggle.contains(event.target)) setOpen(card, !card.classList.contains("open"));
    else if (!card.classList.contains("open")) setOpen(card, true);
  });
  remove.addEventListener("click", async () => {
    remove.disabled = true;
    await animate(card, [{ opacity: 1 }, { opacity: 0, transform: "scale(0.98)" }], 180);
    rearrange(() => card.remove());
    questionInput.focus({ preventScroll: true });
  });
  setOpen(card, true);
  rearrange(() => {
    for (const older of cards.children) setOpen(older, false);
    cards.prepend(card);
  });
  scrollTo(card);
  fadeUp(card);
  moveQuestion(question, heading);
  return { card, asked, words, body };
}

function setOpen(card, open) {
  card.classList.toggle("open", open);
  card.querySelector(".toggle").setAttribute("aria-expanded", String(open));
}

function scrollTo(card) {
  card.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
}

// Show the question travelling from the box to its card.
function moveQuestion(question, heading) {
  if (still.matches || document.hidden) return;
  const from = questionInput.getBoundingClientRect();
  const to = heading.getBoundingClientRect();
  const ghost = add(document.body, "p", question, "ghost");
  ghost.style.left = `${to.left}px`;
  ghost.style.top = `${to.top}px`;
  ghost.style.maxWidth = `${to.width}px`;
  const start = `translate(${from.left + 20 - to.left}px, ${from.top + 12 - to.top}px) scale(0.7)`;
  ghost.animate(
    [{ transform: start, opacity: 1 }, { transform: "none", opacity: 1, offset: 0.85 }, { opacity: 0 }],
    { duration: 520, easing: EASE },
  ).finished.finally(() => ghost.remove());
  animate(heading, [{ opacity: 0 }, { opacity: 0, offset: 0.8 }, { opacity: 1 }], 520);
}

// Fill a card, and let it grow or shrink to its new height.
function fill(body, build) {
  const old = body.offsetHeight;
  body.replaceChildren();
  build();
  return grow(body, old);
}

function grow(element, old) {
  const height = element.offsetHeight;
  if (old === height) return Promise.resolve();
  const clip = { overflow: "hidden" };
  const frames = [{ height: `${old}px`, ...clip }, { height: `${height}px`, ...clip }];
  return animate(element, frames, 450);
}

// Asking

// The server sends one line of JSON for each step. The last one has the result.
async function readLines(response, showStatus) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let text = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) throw new Error("The server stopped before sending a result.");
    text += decoder.decode(value, { stream: true });
    const lines = text.split("\n");
    text = lines.pop();
    for (const line of lines) {
      const message = JSON.parse(line);
      if (!message.status) return message;
      showStatus(message.status);
    }
  }
}

function addStages(body) {
  const list = add(body, "ul", "", "stages");
  let current = add(list, "li", "Sending the file...");
  return (text) => {
    if (text.startsWith("Cleaning") && current.textContent.startsWith("Cleaning")) {
      current.textContent = text;
      return;
    }
    current.className = text.startsWith("That did not work") ? "failed" : "done";
    current = add(list, "li", text);
    fadeUp(current);
  };
}

function setBusy(busy) {
  askButton.disabled = busy;
  askButton.classList.toggle("busy", busy);
  if (busy) askButton.setAttribute("aria-label", "Working on it");
  else askButton.removeAttribute("aria-label");
  setHillsBusy(busy);
}

async function ask(parts, file, question, choice) {
  const { card, body } = parts;
  let showStatus;
  fill(body, () => { showStatus = addStages(body); });
  const data = new FormData();
  data.append("file", file);
  data.append("question", question);
  data.append("choice", choice);

  setBusy(true);
  let last;
  try {
    await saveNotesNow();
    const response = await fetch("/ask", { method: "POST", body: data });
    if (response.ok) last = await readLines(response, showStatus);
    else last = { error: String((await response.json()).detail) };
  } catch {
    last = { error: "Could not reach the server. Check that it is still running." };
  } finally {
    setBusy(false);
  }
  const filled = fill(body, () => {
    if (last.result) showResult(parts, last.result, file, question, choice);
    else showLead(parts, { main: "No answer", detail: last.error, kind: "problem" });
  });
  body.classList.toggle("empty", !body.children.length);
  [...parts.words.children, ...body.children].forEach((part, i) => fadeUp(part, i * 70));

  await filled;
  const { top } = card.getBoundingClientRect();
  if (card.isConnected && top >= 0 && top < innerHeight) scrollTo(card);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const file = fileInput.files[0];
  const question = questionInput.value.trim();
  errorText.textContent = "";
  if (askButton.disabled) return;
  if (!file) errorText.textContent = "Choose a data file first.";
  else if (!isCsv(file)) errorText.textContent = "Only CSV files are supported.";
  else if (!question) errorText.textContent = "Type a question first.";
  else {
    const parts = addCard(file, question);
    questionInput.value = "";
    ask(parts, file, question, "");
  }
});

askButton.addEventListener("pointermove", (event) => {
  const area = askButton.getBoundingClientRect();
  askButton.style.setProperty("--x", `${event.clientX - area.left}px`);
  askButton.style.setProperty("--y", `${event.clientY - area.top}px`);
});

// Results

// The main point goes at the top of the card, with the question small above it.
function showLead(parts, { main, detail = "", kind = "sentence", labels = [] }) {
  parts.asked.firstChild.hidden = false;
  parts.words.replaceChildren();
  const long = main.length > 90 ? " long" : "";
  const point = add(parts.words, "h2", "", `point ${kind}${long}`);
  if (kind === "figure") countUp(point, main);
  else point.textContent = main;
  if (detail) add(parts.words, "p", detail, "detail");
  if (!labels.length) return;
  const row = add(parts.words, "div", "", "labels");
  for (const text of labels) add(row, "p", text);
}

function showResult(parts, result, file, question, choice) {
  if (result.options.length) {
    showLead(parts, { main: result.question });
    showOptions(parts, result, file, question);
    return;
  }
  const labels = [];
  if (choice) labels.push(`Read as: ${choice}`);
  else if (result.ok && result.assumption) labels.push(`Read as: ${result.assumption}`);
  if (result.counted) labels.push(result.counted);
  if (result.part_months) labels.push(result.part_months);
  if (result.cut) labels.push(result.cut);
  if (result.user_notes) labels.push("Used your notes");

  if (result.cannot_answer) {
    showLead(parts, { main: "The data can't answer this", detail: result.cannot_answer, labels });
  } else if (result.ok) {
    showLead(parts, { ...result.summary, labels });
  } else {
    const limit = result.error.includes("Groq's");
    const main = limit ? "Groq's limit is used up" : "No answer";
    showLead(parts, { main, detail: result.error, kind: "problem", labels });
  }
  showViews(parts.body, result, file);
}

function showOptions(parts, result, file, question) {
  // Only one question can run at a time.
  const choose = (choice) => { if (!askButton.disabled) ask(parts, file, question, choice); };
  const options = add(parts.body, "div", "", "options");
  for (const option of result.options) {
    const button = add(options, "button", option);
    button.type = "button";
    button.addEventListener("click", () => choose(option));
  }
  const own = add(parts.body, "form", "", "own");
  const typed = add(own, "input");
  typed.type = "text";
  typed.maxLength = 200;
  typed.placeholder = "Or in your own words";
  typed.setAttribute("aria-label", "Or in your own words");
  add(own, "button", "Use this");
  own.addEventListener("submit", (event) => {
    event.preventDefault();
    if (typed.value.trim()) choose(typed.value.trim());
  });
}

let viewCount = 0; // gives each view its own id

// Show the chart, the table or the working, one at a time.
function showViews(body, result, file) {
  const views = [];
  if (result.chart) views.push(["Chart", (view) => buildChart(view, result.chart)]);
  if (result.table.length) views.push(["Table", (view) => buildTable(view, result)]);
  if (result.chart_note) add(body, "p", result.chart_note, "muted small");
  if (!views.length) {
    if (result.attempts.length || result.user_notes) buildWorking(addFold(body, "How it was worked out"), result, file);
    return;
  }
  views.push(["How it was worked out", (view) => buildWorking(view, result, file)]);

  const bar = add(body, "div", "", "view-bar");
  const switcher = add(bar, "div", "", "switch");
  switcher.setAttribute("role", "tablist");
  const download = result.chart && addDownload(bar, result.chart);
  const stage = add(body, "div", "", "stage");
  const tabs = [];
  const panels = [];

  function choose(number) {
    const old = stage.offsetHeight;
    tabs.forEach((tab, i) => {
      tab.setAttribute("aria-selected", String(i === number));
      tab.tabIndex = i === number ? 0 : -1;
      panels[i].hidden = i !== number;
    });
    if (download) download.hidden = number !== 0;
    if (!old) return;
    grow(stage, old);
    animate(panels[number], [{ opacity: 0 }, { opacity: 1 }], 300);
  }

  for (const [number, [name, build]] of views.entries()) {
    viewCount += 1;
    const tab = add(switcher, "button", name);
    tab.type = "button";
    tab.id = `tab-${viewCount}`;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", `view-${viewCount}`);
    tab.addEventListener("click", () => choose(number));
    tabs.push(tab);
    const panel = add(stage, "div", "", "view");
    panel.id = `view-${viewCount}`;
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", tab.id);
    panels.push(panel);
    build(panel);
  }
  switcher.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (tabs.indexOf(event.target) + step + tabs.length) % tabs.length;
    choose(next);
    tabs[next].focus();
  });
  stage.style.height = "0";
  choose(0);
  stage.style.height = "";
}

function addDownload(parent, chart) {
  const download = add(parent, "a", "Download chart", "button small");
  download.href = "data:image/png;base64," + chart.image;
  const name = chart.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 50);
  download.download = `${name || "chart"}.png`;
  return download;
}

function buildChart(view, chart) {
  if (chart.title) add(view, "h3", chart.title);
  showChart(view, chart);
}

function buildTable(view, result) {
  const rows = result.table;
  const value = (text) => Number(text.replace(/[^\d.-]/g, ""));
  const highest = result.chart ? Math.max(...rows.map((row) => value(row[1]))) : NaN;
  // A list that is long, but not too long, is easier to read in two columns.
  const split = rows.length > 8 && rows.length <= 40 ? Math.ceil(rows.length / 2) : rows.length;
  const box = add(addScroll(view, "Values"), "div", "", "columns");
  for (let start = 0; start < rows.length; start += split) {
    const table = add(box, "table");
    for (const [name, text] of rows.slice(start, start + split)) {
      const row = table.insertRow();
      row.classList.toggle("highest", value(text) === highest);
      add(row, "th", name).scope = "row";
      add(row, "td", text, "number");
    }
  }
}

function buildWorking(view, result, file) {
  // The top of the card may show numbers instead of the sentence, so it is kept here.
  const lines = result.output.split("\n");
  const sentence = lines.slice(0, lines.length - result.table.length).join("\n");
  const { main, detail } = result.summary || {};
  const shown = [main, detail].includes(sentence) || sentence.endsWith(":");
  if (result.ok && sentence && !shown) {
    const part = add(view, "section");
    add(part, "h3", "In the AI's words");
    add(part, "p", sentence);
  }
  if (result.user_notes) {
    const part = add(view, "section");
    add(part, "h3", "Your notes");
    add(part, "p", "These were sent to the AI with this question.", "muted small");
    add(part, "p", result.user_notes, "sent-notes");
  }
  if (result.notes.length) {
    const link = add(view, "a", "The file was cleaned first. See what was changed.", "cleaning-link");
    link.href = "#about";
    link.dataset.file = file.name;
    link.hidden = about.hidden || fileInput.files[0]?.name !== file.name;
  }
  result.attempts.forEach((attempt, index) => {
    const status = attempt.ok ? "Ran without errors"
      : attempt.error.startsWith("Refused") ? "Refused by the safety check" : "Failed";
    const part = add(view, "section");
    add(part, "h3", `Attempt ${index + 1}`);
    add(part, "p", status, "muted small");
    if (attempt.code) add(part, "pre", attempt.code);
    if (attempt.error) add(part, "pre", attempt.error, "problem");
  });
}

// Count up to a number such as "₹1,589.5" or "52%". It always ends on the exact text.
function countUp(element, text) {
  const digits = text.match(/\d[\d,]*(\.\d+)?/)[0];
  const goal = Number(digits.replaceAll(",", ""));
  const places = (digits.split(".")[1] || "").length;
  if (still.matches || document.hidden) {
    element.textContent = text;
    return;
  }
  // Screen readers get the exact number at once.
  add(element, "span", text, "hidden-label");
  const shown = add(element, "span");
  shown.setAttribute("aria-hidden", "true");
  const start = performance.now();
  const step = (now) => {
    const part = Math.min(Math.max((now - start) / 600, 0), 1);
    const value = goal * (1 - (1 - part) ** 3);
    const number = value.toLocaleString("en-US", {
      minimumFractionDigits: places, maximumFractionDigits: places,
      useGrouping: digits.includes(","),
    });
    shown.textContent = part < 1 ? text.replace(digits, () => number) : text;
    if (part < 1) requestAnimationFrame(step);
  };
  step(start);
}
