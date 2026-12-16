const WORKER_URL = "https://private-chat-proxy.rbx-factory-522f7c09.workers.dev";

const SESSION_KEY = "chat.sessionId";
const HISTORY_KEY = "chat.history";
const STRICT_KEY = "chat.strict";
const HISTORY_CAP = 40;

const listEl = document.getElementById("messages");
const formEl = document.getElementById("composer");
const inputEl = document.getElementById("input");
const sendEl = document.getElementById("send");
const strictEl = document.getElementById("strict");
const newChatEl = document.getElementById("new-chat");

let sessionId = loadSessionId();
let history = loadHistory();
let busy = false;

function loadSessionId() {
  let id = localStorage.getItem(SESSION_KEY);
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem(SESSION_KEY, id);
  }
  return id;
}

function loadHistory() {
  try {
    const parsed = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveHistory() {
  history = history.slice(-HISTORY_CAP);
  localStorage.setItem(HISTORY_KEY, JSON.stringify(history));
}

function scrollToEnd() {
  listEl.scrollTop = listEl.scrollHeight;
}

function renderMessage(role, content) {
  const wrap = document.createElement("div");
  wrap.className = `msg ${role}`;
  const body = document.createElement("div");
  body.className = "body";
  body.textContent = content;
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "copy";
  copy.textContent = "Copy";
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(body.textContent);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Copy failed";
    }
    setTimeout(() => {
      copy.textContent = "Copy";
    }, 1200);
  });
  wrap.append(body, copy);
  listEl.append(wrap);
  scrollToEnd();
  return body;
}

function autosize() {
  inputEl.style.height = "auto";
  inputEl.style.height = `${Math.min(inputEl.scrollHeight, 240)}px`;
}

async function streamReply(res, target) {
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let reply = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let idx;
    while ((idx = buffer.indexOf("\n")) !== -1) {
      const line = buffer.slice(0, idx).trim();
      buffer = buffer.slice(idx + 1);
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (data === "[DONE]") continue;
      let parsed;
      try {
        parsed = JSON.parse(data);
      } catch {
        continue;
      }
      if (parsed.error) throw Object.assign(new Error(parsed.error.message || "Upstream error"), { partial: reply });
      const delta = parsed.choices?.[0]?.delta?.content;
      if (typeof delta === "string") {
        reply += delta;
        target.textContent = reply;
        scrollToEnd();
      }
    }
  }
  return reply;
}

async function send() {
  const text = inputEl.value.trim();
  if (!text || busy) return;
  busy = true;
  sendEl.disabled = true;
  inputEl.value = "";
  autosize();

  history.push({ role: "user", content: text });
  saveHistory();
  renderMessage("user", text);
  const target = renderMessage("assistant", "");
  const wrap = target.parentElement;
  wrap.classList.add("pending");

  let reply = "";
  try {
    const headers = { "content-type": "application/json" };
    if (strictEl.checked) headers["x-strict"] = "1";
    const res = await fetch(`${WORKER_URL}/chat`, {
      method: "POST",
      headers,
      body: JSON.stringify({ sessionId, messages: history }),
    });
    if (!res.ok || !res.body) {
      let message = `HTTP ${res.status}`;
      try {
        const data = await res.json();
        if (data.error) message = data.error;
      } catch {
        message = `HTTP ${res.status}`;
      }
      throw new Error(message);
    }
    reply = await streamReply(res, target);
    if (!reply) throw new Error("Empty response");
    history.push({ role: "assistant", content: reply });
    saveHistory();
  } catch (err) {
    const partial = reply || err.partial || "";
    wrap.classList.add("error");
    if (partial) {
      target.textContent = `${partial}\n\n[stream interrupted: ${err.message}]`;
      history.push({ role: "assistant", content: partial });
    } else {
      target.textContent = `Error: ${err.message}`;
      history.pop();
      inputEl.value = text;
      autosize();
    }
    saveHistory();
  } finally {
    wrap.classList.remove("pending");
    busy = false;
    sendEl.disabled = false;
    inputEl.focus();
  }
}

function newChat() {
  if (busy) return;
  history = [];
  saveHistory();
  sessionId = crypto.randomUUID();
  localStorage.setItem(SESSION_KEY, sessionId);
  listEl.replaceChildren();
  inputEl.focus();
}

strictEl.checked = localStorage.getItem(STRICT_KEY) === "1";
strictEl.addEventListener("change", () => {
  localStorage.setItem(STRICT_KEY, strictEl.checked ? "1" : "0");
});

formEl.addEventListener("submit", (event) => {
  event.preventDefault();
  send();
});

inputEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send();
  }
});

inputEl.addEventListener("input", autosize);
newChatEl.addEventListener("click", newChat);

for (const message of history) renderMessage(message.role, message.content);
inputEl.focus();
