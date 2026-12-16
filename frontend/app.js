// ProcureIQ: chat workspace for the Procurement Assistant API.
//
// SECURITY: every piece of text from the API (answers, reasoning, pipelines, error details) is
// written with textContent, never innerHTML. LLM output is untrusted: with innerHTML, an answer
// containing <img src=x onerror=...> would run code in the user's browser. Icons are built from
// the fixed path strings below with createElementNS, never from API data.

const API_BASE = "http://127.0.0.1:8000";
const MAX_LENGTH = 500;          // same limit as ChatRequest in backend/app/schemas.py

// ---------------------------------------------------------------------------------------
// Content
// ---------------------------------------------------------------------------------------

const TOPICS = {
  spend: {
    title: "Spend analysis", icon: "spend",
    questions: [
      "What was the total spending in fiscal year 2013-2014?",
      "Which acquisition type had the highest total spending?",
      "How much was spent with CalCard purchases?",
    ],
  },
  suppliers: {
    title: "Supplier insights", icon: "suppliers",
    questions: [
      "Top 5 suppliers for Caltrans by total spending",
      "Which 5 suppliers received the most orders?",
    ],
  },
  agencies: {
    title: "Agency activity", icon: "agencies",
    questions: [
      "Which 5 departments created the most orders?",
      "How many orders were created in January 2014?",
    ],
  },
  trends: {
    title: "Time trends", icon: "trends",
    questions: [
      "Which quarter had the highest spending?",
      "What was the total spending in 2015?",
    ],
  },
};

// 24×24 stroke icons (fixed strings; never derived from API data).
const ICONS = {
  menu: "M4 6h16M4 12h16M4 18h16",
  close: "M6 6l12 12M18 6 6 18",
  sun: "M12 3v1.5M12 19.5V21M4.6 4.6l1.1 1.1M18.3 18.3l1.1 1.1M3 12h1.5M19.5 12H21M4.6 19.4l1.1-1.1M18.3 5.7l1.1-1.1M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
  plus: "M12 5v14M5 12h14",
  send: "M12 19V5M5.5 11.5 12 5l6.5 6.5",
  chat: "M20 12a8 8 0 0 1-11.7 7.1L4 20l.9-4.3A8 8 0 1 1 20 12z",
  suppliers: "M21 8 12 3 3 8v8l9 5 9-5V8zM3 8l9 5 9-5M12 13v8",
  agencies: "M3 21h18M5 21v-9M9.7 21v-9M14.3 21v-9M19 21v-9M2.5 9.5 12 4l9.5 5.5h-19z",
  trends: "M3 17l6-6 4 4 8-8M15 7h6v6",
  spend: "M12 3v18M16.5 7H10a3 3 0 0 0 0 6h4a3 3 0 0 1 0 6H7",
  database: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  check: "M5 12.5l4.5 4.5L19 7.5",
  chevron: "M6 9l6 6 6-6",
  inspect: "M10.5 18a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15zM21 21l-5.2-5.2",
  alert: "M12 9v4M12 16.5v.5M10.3 3.9 1.9 18a2 2 0 0 0 1.7 3h16.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  retry: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
  arrow: "M5 12h14M13 6l6 6-6 6",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
};

const SVG_NS = "http://www.w3.org/2000/svg";

function icon(name) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.75");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

// ---------------------------------------------------------------------------------------
// Elements and state
// ---------------------------------------------------------------------------------------

const $ = (id) => document.getElementById(id);
const app = $("app");
const messagesEl = $("chatMessages");
const scrollEl = $("scroll");
const form = $("chatForm");
const input = $("question");
const sendButton = $("send");
const clearButton = $("clear");
const themeButton = $("theme");
const statusEl = $("status");
const insightStatusEl = $("insightStatus");
const recordCountEl = $("recordCount");
const charCountEl = $("charCount");
const groupsEl = $("suggestionGroups");
const quickEl = $("quickSuggestions");
const sidebar = $("sidebar");
const scrim = $("scrim");
const navOpen = $("navOpen");
const navClose = $("navClose");
const newChatButton = $("newChat");
const chatListEl = $("chatList");
const chatEmptyEl = $("chatEmpty");
const titleEl = $("workspaceTitle");

let busy = false;

// ---------------------------------------------------------------------------------------
// Small DOM helpers (createElement + textContent only)
// ---------------------------------------------------------------------------------------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(className, label, iconName) {
  const b = el("button", className);
  b.type = "button";
  if (iconName) b.append(icon(iconName));
  if (label) b.append(el("span", null, label));
  return b;
}

// Today: "03:44 PM". Older (a reopened chat): "Dec 14, 03:44 PM".
function formatTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (date.toDateString() === new Date().toDateString()) return time;
  return `${date.toLocaleDateString([], { month: "short", day: "numeric" })}, ${time}`;
}

function scrollToBottom() {
  scrollEl.scrollTop = scrollEl.scrollHeight;
}

// Replace the static <span data-icon="…"> placeholders in index.html with SVGs.
document.querySelectorAll("[data-icon]").forEach((slot) => {
  const svg = icon(slot.dataset.icon);
  slot.classList.forEach((c) => svg.classList.add(c));
  slot.replaceWith(svg);
});

// ---------------------------------------------------------------------------------------
// Theme
// ---------------------------------------------------------------------------------------
// The <head> script already applied the saved (or system) theme before the first paint.

function updateThemeButton() {
  const dark = document.documentElement.dataset.theme === "dark";
  themeButton.setAttribute("aria-pressed", String(dark));
  themeButton.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
  themeButton.title = dark ? "Light theme" : "Dark theme";
}

themeButton.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("theme", next);
  updateThemeButton();
});

// ---------------------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------------------

class ChatError extends Error {
  constructor(kind, message) {
    super(message);
    this.kind = kind;   // "network" | "invalid" | "query" | "unavailable" | "server"
  }
}

// FastAPI's detail is a string for our own errors (400/503/500), but a LIST of
// validation problems for a 422 (e.g. an empty question). Turn both into one sentence.
function errorText(detail, status) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return `Please enter a question of 1 to ${MAX_LENGTH} characters.`;
  return `The request could not be completed (HTTP ${status}).`;
}

function errorKind(status) {
  if (status === 422) return "invalid";
  if (status === 400) return "query";
  if (status === 503) return "unavailable";
  return "server";
}

async function askQuestion(question) {
  let response;
  try {
    response = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch {
    // fetch only throws when there is no HTTP response at all: server down, wrong port, CORS.
    throw new ChatError("network", "Unable to reach the server.");
  }

  // fetch does NOT throw on 400/503: check response.ok ourselves.
  // The body may not be JSON (e.g. a proxy's HTML error page), so parse carefully.
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ChatError(errorKind(response.status), errorText(data?.detail, response.status));
  }
  return data;   // { answer, reasoning, pipeline }
}

// Connection status from GET /api/health, shown in the header pill and the insight panel.
async function refreshStatus() {
  let state = "offline";
  let pill = "Offline";
  let detail = "Server unreachable";
  let count = null;
  try {
    const response = await fetch(`${API_BASE}/api/health`);
    const data = await response.json().catch(() => null);
    if (response.ok && data) {
      state = "online";
      pill = "Connected";
      detail = "Connected · live";
      count = Number(data.documents);
    } else {
      pill = "Database unavailable";
      detail = "Database unavailable";
    }
  } catch { /* keep the offline values */ }

  statusEl.textContent = pill;
  statusEl.className = `status-pill status-pill--${state}`;
  statusEl.title = count !== null ? `${count.toLocaleString("en-US")} purchase records` : detail;
  insightStatusEl.textContent = detail;
  insightStatusEl.className = `insight-status insight-status--${state}`;
  recordCountEl.textContent = count !== null ? count.toLocaleString("en-US") : "—";
}

// ---------------------------------------------------------------------------------------
// Suggestions
// ---------------------------------------------------------------------------------------

function renderSuggestionGroups() {
  for (const [key, topic] of Object.entries(TOPICS)) {
    const group = el("section", "suggestion-group");
    group.dataset.topic = key;
    const header = el("div", "suggestion-group__header");
    const tile = el("span", "suggestion-group__icon");
    tile.append(icon(topic.icon));
    const title = el("h3", "suggestion-group__title", topic.title);
    title.id = `group-${key}`;
    group.setAttribute("aria-labelledby", title.id);
    header.append(tile, title);
    group.append(header);
    for (const q of topic.questions) {
      const b = button("suggestion js-ask");
      b.append(el("span", null, q), icon("arrow"));
      b.dataset.question = q;
      group.append(b);
    }
    groupsEl.append(group);
  }
}

// Under an open conversation: the first question of each group, as compact chips.
function renderQuickSuggestions() {
  quickEl.replaceChildren();
  for (const topic of Object.values(TOPICS)) {
    const q = topic.questions[0];
    const b = button("quick-suggestion js-ask", q);
    b.dataset.question = q;
    b.disabled = busy;
    quickEl.append(b);
  }
}

// One delegated handler for every suggestion button (hero cards and quick chips).
document.addEventListener("click", (event) => {
  const target = event.target.closest(".js-ask");
  if (target && !target.disabled) send(target.dataset.question);
});

// ---------------------------------------------------------------------------------------
// Chat history (saved in this browser's localStorage; nothing is sent to the server)
// ---------------------------------------------------------------------------------------
// A chat: { id, title, updatedAt, messages: [...] }. A message is either
//   { role: "user", text, time } or { role: "assistant", answer, reasoning, pipeline, time }.
// Errors are not saved: they describe a moment (server down), not the conversation.

const STORE_KEY = "procureiq.chats";
const MAX_CHATS = 50;        // oldest chats beyond this are dropped
const TITLE_LENGTH = 60;

let chats = loadChats();
let currentChatId = null;    // null = a new chat that has no messages yet

function isValidChat(c) {
  return c && typeof c.id === "string" && typeof c.title === "string" && Array.isArray(c.messages);
}

// localStorage is user-editable and may hold anything: parse defensively, keep only valid chats.
function loadChats() {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORE_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter(isValidChat) : [];
  } catch {
    return [];
  }
}

function saveChats() {
  chats = chats.slice(0, MAX_CHATS);
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(chats));
  } catch (err) {
    // Storage full or disabled (e.g. some private modes): the chat still works, it just isn't kept.
    console.warn("Could not save chat history:", err);
  }
}

function findChat(id) {
  return chats.find((c) => c.id === id);
}

function newId() {
  return crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function chatTitle(question) {
  return question.length > TITLE_LENGTH ? `${question.slice(0, TITLE_LENGTH - 1).trimEnd()}…` : question;
}

// Add a message to a chat and move that chat to the top of the list.
function recordMessage(chatId, message) {
  const chat = findChat(chatId);
  if (!chat) return;            // deleted meanwhile
  chat.messages.push(message);
  chat.updatedAt = message.time;
  chats = [chat, ...chats.filter((c) => c !== chat)];
  saveChats();
  renderChatList();
}

function renderChatList() {
  chatListEl.replaceChildren();
  chatEmptyEl.hidden = chats.length > 0;
  for (const chat of chats) {
    const active = chat.id === currentChatId;
    const item = el("li", active ? "chat-item is-active" : "chat-item");

    const open = button("chat-item__open js-chat");
    open.append(icon("chat"), el("span", "chat-item__title", chat.title));
    open.title = chat.title;
    if (active) open.setAttribute("aria-current", "page");
    open.addEventListener("click", () => openChat(chat.id));

    const del = button("chat-item__delete js-chat", null, "trash");
    del.setAttribute("aria-label", `Delete chat: ${chat.title}`);
    del.title = "Delete chat";
    del.addEventListener("click", () => deleteChat(chat.id));

    open.disabled = busy;
    del.disabled = busy;
    item.append(open, del);
    chatListEl.append(item);
  }
}

function showChat(chat) {
  messagesEl.replaceChildren();
  for (const m of chat.messages) {
    if (m.role === "user") addUserMessage(m.text, m.time);
    else if (m.role === "assistant") addAnswer(m, m.time);
  }
  titleEl.textContent = chat.title;
  setChatting(true);
  scrollEl.scrollTop = scrollEl.scrollHeight;
}

function openChat(id) {
  const chat = findChat(id);
  if (busy || !chat) return;
  currentChatId = id;
  showChat(chat);
  renderChatList();
  closeNav();
  input.focus();
}

// Back to the welcome screen; the chat itself is created when the first question is sent.
function showWelcome() {
  currentChatId = null;
  messagesEl.replaceChildren();
  titleEl.textContent = "New chat";
  setChatting(false);
  scrollEl.scrollTop = 0;
  renderChatList();
}

function startNewChat() {
  if (busy) return;
  showWelcome();
  closeNav();
  input.focus();
}

function deleteChat(id) {
  const chat = findChat(id);
  if (busy || !chat) return;
  if (!confirm(`Delete the chat "${chat.title}"? This cannot be undone.`)) return;
  const index = chats.indexOf(chat);
  chats = chats.filter((c) => c !== chat);
  saveChats();
  if (id === currentChatId) showWelcome();
  else renderChatList();
  // Keep keyboard focus in the list: the chat that moved into its place, else the one above,
  // else the New chat button.
  const items = chatListEl.querySelectorAll(".chat-item__open");
  (items[Math.min(index, items.length - 1)] ?? newChatButton).focus();
}

newChatButton.addEventListener("click", startNewChat);

// ---------------------------------------------------------------------------------------
// Messages
// ---------------------------------------------------------------------------------------

function setChatting(chatting) {
  app.classList.toggle("app--chatting", chatting);
  quickEl.hidden = !chatting;
}

function addUserMessage(text, time) {
  const message = el("div", "message message--sent");
  message.append(el("p", "message__text", text));
  const meta = el("div", "message__meta");
  meta.append(el("span", null, "You"), el("span", null, "·"), el("span", null, formatTime(time)));
  message.append(meta);
  messagesEl.append(message);
  scrollToBottom();
}

function prettyPipeline(pipeline) {
  try {
    return JSON.stringify(JSON.parse(pipeline), null, 2);
  } catch {
    return pipeline;   // show it as-is rather than hide it
  }
}

function copyButton(text, label, ariaLabel) {
  const b = button("button button--ghost", label, "copy");
  b.setAttribute("aria-label", ariaLabel);
  const labelSpan = b.querySelector("span");
  b.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      b.replaceChildren(icon("check"), el("span", null, "Copied"));
    } catch {
      b.replaceChildren(icon("alert"), el("span", null, "Copy failed"));
    }
    setTimeout(() => b.replaceChildren(icon("copy"), labelSpan), 1600);
  });
  return b;
}

function methodologyPanel(data) {
  const details = el("details", "inspect");
  const summary = el("summary", "inspect__summary");
  const tile = el("span", "inspect__icon");
  tile.append(icon("inspect"));
  const heading = el("span", "inspect__heading");
  heading.append(
    el("span", "inspect__title", "Methodology"),
    el("span", "inspect__subtitle", "How this answer was produced"),
  );
  const chevron = icon("chevron");
  chevron.classList.add("inspect__chevron");
  summary.append(tile, heading, chevron);
  details.append(summary);

  const body = el("div", "inspect__body");
  if (data.reasoning) {
    const section = el("section");
    section.append(el("h4", "inspect__section-title", "Interpretation"), el("p", "inspect__text", data.reasoning));
    body.append(section);
  }
  if (data.pipeline) {
    const pretty = prettyPipeline(data.pipeline);
    const section = el("section");
    const title = el("h4", "inspect__section-title");
    title.append(el("span", null, "Database query (MongoDB)"), copyButton(pretty, "Copy query", "Copy database query"));
    const pre = el("pre", "inspect__code");
    pre.append(el("code", null, pretty));
    section.append(title, pre);
    body.append(section);
  }
  details.append(body);
  details.addEventListener("toggle", () => {
    if (details.open) details.scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
  return details;
}

function addAnswer(data, time) {
  const message = el("article", "message message--received response-card");
  message.setAttribute("aria-label", "Answer");

  const header = el("header", "response-card__header");
  header.append(el("span", "response-card__label", "Answer"), el("span", "message__meta", formatTime(time)));

  const body = el("div", "response-card__body");
  body.append(el("p", "message__text", data.answer));

  const actions = el("div", "response-card__actions");
  actions.append(copyButton(data.answer, "Copy answer", "Copy answer"));

  message.append(header, body, actions);
  if (data.reasoning || data.pipeline) message.append(methodologyPanel(data));
  messagesEl.append(message);
  scrollToBottom();
}

const ERROR_COPY = {
  network: { title: "Can't reach the server", hint: "Check that the API is running on port 8000, then retry." },
  unavailable: { title: "Service temporarily unavailable", hint: "The database or AI service did not respond. Please retry in a moment." },
  query: { title: "Couldn't answer that question", hint: "Try rephrasing: name a department, supplier, item or time period." },
  invalid: { title: "Check your question", hint: null },
  server: { title: "Something went wrong", hint: "Please retry. If it keeps happening, check the server logs." },
};

function addError(err, question) {
  const kind = err instanceof ChatError ? err.kind : "server";
  const copy = ERROR_COPY[kind];
  const message = el("div", "message message--error error-card");
  message.setAttribute("role", "alert");

  const iconWrap = el("span", "error-card__icon");
  iconWrap.append(icon("alert"));
  const body = el("div", "error-card__body");
  body.append(el("p", "error-card__title", copy.title));
  // For network errors the title says it all; otherwise show the server's own detail.
  if (kind !== "network") {
    body.append(el("p", "error-card__text", err instanceof ChatError ? err.message : "An unexpected error occurred."));
  }
  if (copy.hint) body.append(el("p", "error-card__hint", copy.hint));

  if (kind !== "invalid") {
    const actions = el("div", "error-card__actions");
    const retry = button("button button--secondary js-retry", "Retry", "retry");
    retry.addEventListener("click", () => {
      if (busy) return;
      message.remove();
      run(question);
    });
    actions.append(retry);
    body.append(actions);
  }
  message.append(iconWrap, body);
  messagesEl.append(message);
  scrollToBottom();
}

// Loading card. The API returns nothing until the answer is ready, so it shows no fake
// "steps": only an honest label and the real elapsed time.
function addProgress() {
  const message = el("div", "message message--typing progress-card");
  const spinner = el("span", "progress-card__spinner");
  spinner.setAttribute("aria-hidden", "true");
  const text = el("div", "progress-card__text");
  const step = el("span", "progress-card__step", "Working on your answer");
  const sub = el("span", "progress-card__sub", "This usually takes a few seconds.");
  const elapsed = el("span", "progress-card__elapsed");
  elapsed.setAttribute("aria-hidden", "true");   // screen readers: no announcement every second
  sub.append(" ", elapsed);
  text.append(step, sub);
  message.append(spinner, text);
  messagesEl.append(message);
  scrollToBottom();

  const started = Date.now();
  const timer = setInterval(() => {
    elapsed.textContent = `${Math.round((Date.now() - started) / 1000)} s`;
  }, 1000);

  return () => { clearInterval(timer); message.remove(); };
}

// ---------------------------------------------------------------------------------------
// Sending
// ---------------------------------------------------------------------------------------

// While a question is running, nothing else can be sent: otherwise three quick questions
// would run three agent graphs at once, cost three times as much, and their answers could
// arrive out of order under the wrong question.
function setBusy(value) {
  busy = value;
  input.disabled = value;
  sendButton.disabled = value;
  clearButton.disabled = value;
  newChatButton.disabled = value;
  // Switching or deleting chats mid-request is blocked too, so an answer always lands
  // in the chat that asked for it.
  document.querySelectorAll(".js-ask, .js-retry, .js-chat").forEach((b) => { b.disabled = value; });
}

// Ask the API and render the result. Shared by new questions and Retry.
async function run(question) {
  const chatId = currentChatId;
  setBusy(true);
  const stopProgress = addProgress();
  try {
    const data = await askQuestion(question);
    const time = new Date().toISOString();
    recordMessage(chatId, {
      role: "assistant", answer: data.answer, reasoning: data.reasoning ?? null,
      pipeline: data.pipeline ?? null, time,
    });
    addAnswer(data, time);
  } catch (err) {
    if (!(err instanceof ChatError)) console.error(err);
    addError(err, question);
    refreshStatus();   // the error may mean the server or database went down
  } finally {
    stopProgress();
    setBusy(false);
    input.focus();
  }
}

function send(question) {
  question = question.trim();
  if (busy || question === "") return;   // the UI never sends an empty question
  const time = new Date().toISOString();
  if (!findChat(currentChatId)) {
    // First question of a new chat: create it, titled after the question.
    currentChatId = newId();
    chats.unshift({ id: currentChatId, title: chatTitle(question), updatedAt: time, messages: [] });
    titleEl.textContent = chatTitle(question);
  }
  recordMessage(currentChatId, { role: "user", text: question, time });
  setChatting(true);
  addUserMessage(question, time);
  input.value = "";
  onInput();
  run(question);
}

// ---------------------------------------------------------------------------------------
// Composer
// ---------------------------------------------------------------------------------------

// Grow the textarea with its content, up to the CSS max-height; update the counter.
function onInput() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  const n = input.value.length;
  charCountEl.textContent = `${n} / ${MAX_LENGTH}`;
  charCountEl.classList.toggle("composer__count--near", n >= MAX_LENGTH - 50);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();   // a form submit would reload the page
  send(input.value);
});

input.addEventListener("keydown", (event) => {
  // Enter sends, Shift+Enter makes a new line. isComposing: don't send while an
  // input method (e.g. Arabic or Japanese keyboards) is still composing a word.
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send(input.value);
  }
});
input.addEventListener("input", onInput);

clearButton.addEventListener("click", startNewChat);

// ---------------------------------------------------------------------------------------
// Navigation drawer (tablets and phones)
// ---------------------------------------------------------------------------------------

const drawerQuery = matchMedia("(max-width: 1023px)");

function openNav() {
  app.classList.add("app--nav-open");
  scrim.hidden = false;
  navOpen.setAttribute("aria-expanded", "true");
  (sidebar.querySelector(".chat-item__open[aria-current='page']") ?? newChatButton).focus();
}

function closeNav() {
  if (!app.classList.contains("app--nav-open")) return;
  app.classList.remove("app--nav-open");
  scrim.hidden = true;
  navOpen.setAttribute("aria-expanded", "false");
  navOpen.focus();
}

navOpen.addEventListener("click", openNav);
navClose.addEventListener("click", closeNav);
scrim.addEventListener("click", closeNav);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeNav();
});
// Leaving drawer mode (e.g. rotating a tablet) must not leave the scrim behind.
drawerQuery.addEventListener("change", () => {
  if (!drawerQuery.matches) {
    app.classList.remove("app--nav-open");
    scrim.hidden = true;
    navOpen.setAttribute("aria-expanded", "false");
  }
});

// ---------------------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------------------

renderSuggestionGroups();
renderQuickSuggestions();
showWelcome();
updateThemeButton();
onInput();
refreshStatus();
input.focus();
