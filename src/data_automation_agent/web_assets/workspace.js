"use strict";

const storageKey = "data-agent.datasets.v1";
const maxDatasets = 8;
const form = document.querySelector("#request-form");
const prompt = document.querySelector("#prompt");
const demoPrompt = prompt.value;
const keyField = document.querySelector("#key-field");
const apiKey = document.querySelector("#key");
const modeNote = document.querySelector("#mode-note");
const modeButtons = document.querySelectorAll("[data-mode]");
const runButton = document.querySelector("#run-button");
const runLabel = document.querySelector("#run-label");
const runState = document.querySelector("#run-state");
const response = document.querySelector("#response");
const notice = document.querySelector("#notice");
const emptyResult = document.querySelector("#empty-result");
const toolList = document.querySelector("#tool-list");
const dataset = document.querySelector("#dataset");
const records = document.querySelector("#records");
const download = document.querySelector("#download");
const tableView = document.querySelector("#table-view");
const tableHead = document.querySelector("#table-head");
const tableBody = document.querySelector("#table-body");
const tableNote = document.querySelector("#table-note");
const datasetSummary = document.querySelector("#dataset-summary");
const viewButtons = document.querySelectorAll("[data-view]");

let mode = "demo";
let view = "table";
let livePrompt = "";
let datasets = Object.create(null);
let persistent = true;

function readDatasets() {
  const saved = JSON.parse(localStorage.getItem(storageKey) ?? "{}");
  return Object.assign(Object.create(null), saved);
}

function showNotice(message) {
  notice.textContent = message;
  notice.hidden = !message;
}

function setState(label, state) {
  runState.textContent = label;
  runState.dataset.state = state;
}

function renderDatasets(preferred = dataset.value) {
  const names = Object.keys(datasets).sort();
  const count = document.querySelector("#data-count");
  count.textContent = names.length;
  count.setAttribute("aria-label", names.length + (names.length === 1 ? " dataset" : " datasets"));
  document.querySelector("#empty-data").hidden = names.length > 0;
  document.querySelector("#dataset-view").hidden = names.length === 0;
  download.hidden = names.length === 0;
  dataset.replaceChildren(...names.map((name) => new Option(name, name)));
  if (names.includes(preferred)) dataset.value = preferred;
  renderRecords();
}

function renderRecords() {
  const rows = Object.hasOwn(datasets, dataset.value) ? datasets[dataset.value] : [];
  const fields = [...new Set(rows.flatMap(Object.keys))];
  const shownFields = fields.slice(0, 12);
  records.textContent = JSON.stringify(rows, null, 2);
  datasetSummary.textContent = rows.length + (rows.length === 1 ? " record" : " records") +
    " · " + fields.length + (fields.length === 1 ? " field" : " fields");

  const header = document.createElement("tr");
  for (const field of shownFields) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = field || "(empty field name)";
    header.appendChild(cell);
  }
  tableHead.replaceChildren(header);

  const body = document.createDocumentFragment();
  for (const row of rows) {
    const rendered = document.createElement("tr");
    for (const field of shownFields) {
      const cell = document.createElement("td");
      if (Object.hasOwn(row, field)) {
        const value = row[field];
        cell.textContent = typeof value === "string" ? value : JSON.stringify(value);
        cell.dataset.number = String(typeof value === "number");
        cell.title = cell.textContent;
      } else {
        cell.textContent = "—";
      }
      rendered.appendChild(cell);
    }
    body.appendChild(rendered);
  }
  tableBody.replaceChildren(body);
  tableNote.textContent = fields.length === 0
    ? "These records contain empty objects. Open JSON to inspect them."
    : "The table shows the first 12 fields. Open JSON to see every field.";
  tableNote.hidden = view !== "table" || (fields.length > 0 && fields.length <= 12);
}

function setView(nextView) {
  view = nextView;
  records.hidden = view !== "json";
  tableView.hidden = view !== "table";
  for (const button of viewButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  renderRecords();
}

function syncStorage() {
  if (!persistent) return;
  try {
    datasets = readDatasets();
  } catch {
    useMemoryStorage();
  }
  renderDatasets();
}

function useMemoryStorage() {
  persistent = false;
  document.querySelector("#data-note").textContent =
    "Browser storage is unavailable. Download JSON to keep your datasets.";
}

function setMode(nextMode) {
  if (nextMode === mode) return;
  if (mode === "live") livePrompt = prompt.value;
  mode = nextMode;
  const live = mode === "live";
  prompt.readOnly = !live;
  prompt.required = live;
  apiKey.required = live;
  keyField.hidden = !live;
  prompt.value = live ? livePrompt : demoPrompt;
  prompt.placeholder = live ? "Generate six fictional inventory items and save them as inventory." : "";
  modeNote.textContent = live
    ? "Dataset names can be reused in later requests from this browser."
    : "The preset uses real tools and requires no API key.";
  runLabel.textContent = live ? "Run agent" : "Run demo";
  for (const button of modeButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  }
}

function saveCreated(created) {
  const newNames = Object.keys(created);
  if (newNames.length === 0) return "";
  if (persistent) {
    try {
      datasets = readDatasets();
    } catch {
      useMemoryStorage();
    }
  }
  const collisions = newNames.filter((name) => Object.hasOwn(datasets, name));
  const additions = newNames.filter((name) => !Object.hasOwn(datasets, name));
  if (Object.keys(datasets).length + additions.length > maxDatasets) {
    return "The browser workspace can hold up to eight datasets. The new results were not added.";
  }
  for (const name of additions) datasets[name] = created[name];
  if (persistent) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(datasets));
    } catch {
      useMemoryStorage();
    }
  }
  renderDatasets(additions[0] ?? newNames[0]);
  if (!persistent) return "Browser storage is unavailable. Download JSON to keep the dataset.";
  if (collisions.length && mode === "live") {
    return "A dataset with the same name already exists in this browser. Its data was kept.";
  }
  return "";
}

async function runRequest(event) {
  event.preventDefault();
  if (runButton.disabled) return;
  const live = mode === "live";
  const instruction = prompt.value.trim();
  const secret = live ? apiKey.value.trim() : "";
  if (live && (!instruction || !secret)) {
    emptyResult.hidden = true;
    showNotice("Enter your OpenAI API key and a prompt.");
    return;
  }

  runButton.disabled = true;
  for (const button of modeButtons) button.disabled = true;
  emptyResult.hidden = true;
  response.hidden = false;
  response.textContent = "Running the workflow…";
  showNotice("");
  toolList.hidden = true;
  toolList.replaceChildren();
  setState("Running", "running");

  try {
    const options = { method: "POST", cache: "no-store" };
    if (live) {
      options.headers = { "Content-Type": "application/json", Authorization: "Bearer " + secret };
      options.body = JSON.stringify({ prompt: instruction, datasets });
    }
    const result = await fetch(live ? "/api/run" : "/api/demo", options);
    const contentType = result.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      throw new Error("The agent service could not complete the request. Try again.");
    }
    const payload = await result.json();
    if (!result.ok) throw new Error(payload.detail ?? "The request failed.");
    response.textContent = payload.response;
    const persist = () => saveCreated(payload.created);
    showNotice(navigator.locks ? await navigator.locks.request(storageKey, persist) : persist());
    for (const tool of payload.tools) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      const status = document.createElement("span");
      name.textContent = tool.name;
      status.textContent = tool.status === "error" ? "Error" : "Complete";
      status.className = "tool-status";
      item.dataset.status = tool.status;
      item.append(name, status);
      toolList.appendChild(item);
    }
    toolList.hidden = payload.tools.length === 0;
    const hasErrors = payload.tools.some((tool) => tool.status === "error") || !notice.hidden;
    setState(hasErrors ? "Review" : "Complete", hasErrors ? "error" : "ready");
  } catch (error) {
    setState("Error", "error");
    response.textContent = error instanceof Error ? error.message : "The request failed.";
  } finally {
    runButton.disabled = false;
    for (const button of modeButtons) button.disabled = false;
  }
}

for (const button of modeButtons) {
  button.addEventListener("click", () => setMode(button.dataset.mode));
}
for (const button of viewButtons) {
  button.addEventListener("click", () => setView(button.dataset.view));
}
form.addEventListener("submit", runRequest);
dataset.addEventListener("change", renderRecords);
window.addEventListener("storage", (event) => {
  if (event.key === storageKey || event.key === null) syncStorage();
});
download.addEventListener("click", () => {
  const name = dataset.value;
  if (!Object.hasOwn(datasets, name)) return;
  const file = new Blob([records.textContent + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = name + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
syncStorage();
