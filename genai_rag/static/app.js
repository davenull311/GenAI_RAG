"use strict";
// A fragment never enters HTTP request logs. Keep the key only for this tab.
const el = id => document.getElementById(id);
if (location.hash) {
  sessionStorage.setItem("key", location.hash.slice(1));
  history.replaceState(null, "", "/");
}
const modes = document.querySelectorAll("[data-mode]");
let info, mode = "ask";

async function api(path, body) {
  const headers = { Authorization: "Bearer " + sessionStorage.getItem("key") };
  const options = { headers };
  if (body) {
    options.method = "POST";
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const res = await fetch("/api/" + path, options);
  const result = await res.json();
  if (!res.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Check your question and try again.");
  return result;
}

function message(text, error = false) {
  el("message").textContent = text;
  el("message").classList.toggle("error", error);
}

// Always render documents and answers as text. Never parse model HTML or
// Markdown images, which could otherwise run scripts or fetch third-party URLs.
function node(type, value) {
  const item = document.createElement(type);
  item.textContent = value;
  return item;
}

function clearResult() {
  el("response").hidden = true;
  el("sources").replaceChildren();
  el("body").textContent = "";
  el("consent").checked = false;
  message("");
}

function selectMode(next) {
  mode = next;
  clearResult();
  modes.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
  el("permission").hidden = !(mode === "ask" && info.remote);
  el("submit").textContent = { ask: "Ask ↗", search: "Search →", prompt: "Build prompt →" }[mode];
  el("hint").textContent = {
    ask: "Get an answer with numbered excerpts you can check.",
    search: "Find matching passages without calling an answer model.",
    prompt: "Review and copy a question with excerpts for ChatGPT, Claude or Gemini. Nothing is sent automatically."
  }[mode];
}

function busy(active) {
  for (const field of document.querySelectorAll("button, textarea, select, input")) {
    field.disabled = active;
  }
}

async function load(refresh = false) {
  busy(true);
  clearResult();
  if (refresh) message("Checking your folders for changes…");
  try {
    info = await api(refresh ? "refresh" : "status", refresh ? {} : null);
    el("privacy").textContent = info.remote ? "Remote answers enabled" : "Local index";
    el("roots").replaceChildren(...info.roots.map(r => node("li", r)));
    el("count").textContent = info.files + " files · " + info.chunks + " passages";
    el("when").textContent = "Updated " + new Date(info.synced).toLocaleString();
    el("warnings").hidden = !info.skipped;
    el("skipped").textContent = info.skipped + " skipped";
    el("notes").textContent = info.warnings.join("\n");
    el("embedding").textContent = info.model ? "Hybrid · " + info.model : "Keywords only";
    el("provider").textContent = info.provider === "search" ? "Search and chat prompts" : info.provider + " · " + info.chat;
    el("share").textContent = "Share this question and selected passages with " + info.provider + ".";
    el("samples").hidden = !info.roots.includes("examples");
    modes[0].hidden = info.provider === "search";
    selectMode(modes[0].hidden && mode === "ask" ? "search" : mode);
    if (!info.files) message("No readable documents found. Add supported files and refresh.", true);
    else if (refresh) message("Index updated.");
  } catch (e) { message(e.message, true); }
  finally { busy(!info); }
}

el("form").onsubmit = async event => {
  event.preventDefault();
  const question = el("question").value.trim();
  const consent = el("consent").checked;
  if (!question) return message("Enter a question first.", true);
  if (info.remote && mode === "ask" && !consent) return message("Confirm sharing before asking.", true);
  clearResult();
  busy(true);
  message(mode === "ask" ? "Reading passages and generating an answer…" : "Searching your index…");
  try {
    const data = await api("query", { question, mode, k: Number(el("k").value), consent });
    message("");
    if (data.answer || data.prompt) {
      el("response").hidden = false;
      el("title").textContent = data.prompt ? "Review before sharing" : "Answer";
      el("body").textContent = data.answer || data.prompt;
      el("copy").textContent = data.prompt ? "Copy prompt" : "Copy";
    }
    if (data.sources.length) el("sources").append(node("h2", "Sources"));
    for (const hit of data.sources) {
      const item = document.createElement("details");
      item.open = mode === "search";
      item.append(node("summary", "[" + hit.id + "] " + hit.source + " · " + hit.locator),
                  node("p", hit.body));
      el("sources").append(item);
    }
  } catch (e) { message(e.message, true); }
  finally { busy(false); }
};

el("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(el("body").textContent);
    el("copy").textContent = "Copied";
  } catch { message("Select the text above and copy it manually.", true); }
};
modes.forEach(b => b.onclick = () => selectMode(b.dataset.mode));
document.querySelectorAll("#samples button").forEach(b => b.onclick = () => {
  clearResult();
  el("question").value = b.textContent;
  el("question").focus();
});
el("refresh").onclick = () => load(true);
el("question").oninput = clearResult;
el("k").onchange = clearResult;
el("question").onkeydown = e => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") el("form").requestSubmit();
};
load();
