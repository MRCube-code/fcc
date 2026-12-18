// Chat page for the local gateway. Runs in the browser; no libraries, no network
// access except POST /fcc/chat/send on the same origin.
"use strict";

const STORE_KEY = "fcc-chat-v1";
const MAX_STORED = 60;

// Split streaming text into plain and ``` fenced parts. An unclosed fence counts as code.
function splitFences(text) {
  const parts = [];
  const pieces = text.split("```");
  pieces.forEach((piece, i) => {
    if (i % 2 === 0) {
      if (piece) parts.push({ code: false, text: piece });
    } else {
      const nl = piece.indexOf("\n");
      const body = nl === -1 ? "" : piece.slice(nl + 1);
      parts.push({ code: true, text: nl === -1 ? piece : body });
    }
  });
  return parts;
}

// Server-sent events: returns the parsed `data:` objects and the unfinished rest.
function parseSSE(buffer) {
  const events = [];
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop();
  for (const block of blocks) {
    for (const line of block.split("\n")) {
      if (!line.startsWith("data:")) continue;
      try {
        events.push(JSON.parse(line.slice(5).trim()));
      } catch (e) {
        /* ignore a malformed line */
      }
    }
  }
  return { events, rest };
}

function errorText(status, body) {
  try {
    const data = JSON.parse(body);
    const message =
      (data.error && data.error.message) ||
      (typeof data.detail === "string" ? data.detail : "") ||
      data.message;
    if (message) return message;
  } catch (e) {
    /* not JSON */
  }
  return "Request failed (" + status + ")" + (body ? ": " + body.slice(0, 200) : "");
}

function toMarkdown(messages) {
  return messages
    .map((m) => (m.role === "user" ? "**You:**\n\n" : "**Assistant:**\n\n") + m.content)
    .join("\n\n---\n\n");
}

if (typeof module !== "undefined") {
  module.exports = { splitFences, parseSSE, errorText, toMarkdown };
}

function start() {
  const $ = (id) => document.getElementById(id);
  const log = $("log");
  const input = $("input");
  const send = $("send");
  const stop = $("stop");
  const picker = $("model");
  const token = document.querySelector('meta[name="fcc-token"]').content;
  let messages = [];
  let controller = null;

  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
    if (Array.isArray(saved.messages)) messages = saved.messages.slice(-MAX_STORED);
    if (saved.model && [...picker.options].some((o) => o.value === saved.model)) {
      picker.value = saved.model;
    }
  } catch (e) {
    /* storage unavailable */
  }

  function save() {
    try {
      localStorage.setItem(
        STORE_KEY,
        JSON.stringify({ messages: messages.slice(-MAX_STORED), model: picker.value })
      );
    } catch (e) {
      /* storage unavailable */
    }
  }

  function renderInto(node, text) {
    node.textContent = "";
    for (const part of splitFences(text)) {
      if (part.code) {
        const box = document.createElement("div");
        box.className = "code";
        const copy = document.createElement("button");
        copy.type = "button";
        copy.className = "copy";
        copy.textContent = "Copy";
        copy.addEventListener("click", () => {
          if (navigator.clipboard) navigator.clipboard.writeText(part.text);
          copy.textContent = "Copied";
          setTimeout(() => (copy.textContent = "Copy"), 1200);
        });
        const pre = document.createElement("pre");
        pre.textContent = part.text;
        box.append(copy, pre);
        node.append(box);
      } else {
        const p = document.createElement("div");
        p.className = "text";
        p.textContent = part.text.replace(/^\n+|\n+$/g, "");
        node.append(p);
      }
    }
  }

  function addBubble(role, text) {
    const bubble = document.createElement("div");
    bubble.className = "msg " + role;
    const body = document.createElement("div");
    renderInto(body, text);
    bubble.append(body);
    log.append(bubble);
    log.scrollTop = log.scrollHeight;
    return { bubble, body };
  }

  function redraw() {
    log.textContent = "";
    if (!messages.length) {
      const hint = document.createElement("div");
      hint.className = "hint";
      hint.textContent =
        "Say hello. Pick a model above, or leave it on Automatic. Ctrl+Enter sends.";
      log.append(hint);
    }
    for (const m of messages) addBubble(m.role, m.content);
  }

  function setBusy(busy) {
    send.disabled = busy;
    stop.hidden = !busy;
    picker.disabled = busy;
  }

  async function ask() {
    const text = input.value.trim();
    if (!text || controller) return;
    input.value = "";
    messages.push({ role: "user", content: text });
    redraw();
    const answer = addBubble("assistant", "");
    answer.bubble.classList.add("busy");
    let reply = "";
    let failed = "";
    controller = new AbortController();
    setBusy(true);
    try {
      const response = await fetch("/fcc/chat/send", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-FCC-Chat": token },
        body: JSON.stringify({ model: picker.value, messages }),
        signal: controller.signal,
      });
      if (!response.ok) {
        failed = errorText(response.status, await response.text());
      } else {
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
          const parsed = parseSSE(buffer);
          buffer = parsed.rest;
          for (const event of parsed.events) {
            if (event.type === "content_block_delta" && event.delta && event.delta.type === "text_delta") {
              reply += event.delta.text;
              renderInto(answer.body, reply);
              log.scrollTop = log.scrollHeight;
            } else if (event.type === "error") {
              failed = (event.error && event.error.message) || "The model returned an error";
            }
          }
        }
      }
    } catch (e) {
      if (e.name !== "AbortError") failed = String(e.message || e);
    }
    controller = null;
    setBusy(false);
    answer.bubble.classList.remove("busy");
    if (reply) {
      messages.push({ role: "assistant", content: reply });
    } else {
      messages.pop(); // nothing came back: let the question be asked again
      input.value = text;
    }
    if (failed) {
      const note = document.createElement("div");
      note.className = "err";
      note.textContent = failed;
      answer.bubble.append(note);
    } else if (!reply) {
      answer.bubble.remove();
    }
    save();
  }

  $("form").addEventListener("submit", (e) => {
    e.preventDefault();
    ask();
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      ask();
    }
  });
  stop.addEventListener("click", () => controller && controller.abort());
  picker.addEventListener("change", save);
  $("clear").addEventListener("click", () => {
    if (controller) controller.abort();
    messages = [];
    redraw();
    save();
  });
  $("download").addEventListener("click", () => {
    const blob = new Blob([toMarkdown(messages)], { type: "text/markdown" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "chat.md";
    link.click();
    URL.revokeObjectURL(link.href);
  });

  redraw();
}

if (typeof document !== "undefined") start();
