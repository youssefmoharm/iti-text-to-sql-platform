// Frontend for the multi-tenant Text-to-SQL platform.
// Plain ES module, no build step. All API data is rendered with textContent, never
// innerHTML, so content from the database or documents cannot inject markup.

const $ = (selector, root = document) => root.querySelector(selector);
const el = (tag, props = {}, children = []) => {
  const node = Object.assign(document.createElement(tag), props);
  for (const child of [].concat(children)) node.append(child);
  return node;
};

const STORAGE_KEY = "t2sql-session";
const MODE_LABELS = { database: "Database", document: "Documents", hybrid: "Database + documents", general: "General", clarification: "Needs clarification" };

const state = {
  session: null, // { access_token, refresh_token, conversation_id, database_connection_ids, knowledge_base_ids, demo }
  busy: false,
};

// ---------- API ----------
class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body, auth = true, retry = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && state.session) headers.Authorization = `Bearer ${state.session.access_token}`;
  const response = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  if (response.status === 401 && auth && retry && state.session) {
    if (await renewSession()) return api(path, { method, body, auth, retry: false });
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, data.detail || data.message || `Request failed (${response.status})`);
  return data;
}

async function renewSession() {
  try {
    const tokens = await api("/api/auth/refresh", { method: "POST", body: { refresh_token: state.session.refresh_token }, auth: false, retry: false });
    Object.assign(state.session, tokens);
    saveSession();
    return true;
  } catch {
    if (state.session?.demo) {
      try { await startDemo({ quiet: true }); return true; } catch { /* fall through */ }
    }
    signOut();
    return false;
  }
}

const saveSession = () => sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state.session));

// ---------- Session ----------
async function startDemo({ quiet = false } = {}) {
  const status = $("#demo-status");
  if (!quiet) status.textContent = "Preparing the demo workspace. The first visit can take a few seconds…";
  $("#start-demo").disabled = true;
  try {
    const data = await api("/api/demo/session", { method: "POST", auth: false });
    state.session = { ...data, demo: true };
    saveSession();
    await openWorkspace(data.suggestions, data.llm);
    status.textContent = "";
  } catch (error) {
    status.textContent = error.status === 404 ? "The public demo is not enabled on this server. Sign in instead." : `Could not start the demo: ${error.message}`;
    throw error;
  } finally {
    $("#start-demo").disabled = false;
  }
}

async function login(form) {
  const error = $("#login-error");
  error.textContent = "";
  const values = Object.fromEntries(new FormData(form));
  try {
    const tokens = await api("/api/auth/login", { method: "POST", body: values, auth: false });
    state.session = { ...tokens, demo: false };
    const [connections, kbs] = await Promise.all([api("/api/database-connections"), api("/api/knowledge-bases")]);
    state.session.database_connection_ids = connections.slice(0, 1).map((c) => c.id);
    state.session.knowledge_base_ids = kbs.map((k) => k.id);
    const conversation = await api("/api/conversations", { method: "POST", body: { title: "Web conversation", database_connection_ids: state.session.database_connection_ids, knowledge_base_ids: state.session.knowledge_base_ids } });
    state.session.conversation_id = conversation.id;
    saveSession();
    await openWorkspace([], null);
  } catch (e) {
    error.textContent = e.status === 401 ? "Those credentials were not accepted." : e.message;
  }
}

function signOut() {
  state.session = null;
  sessionStorage.removeItem(STORAGE_KEY);
  $("#workspace").hidden = true;
  $("#welcome").hidden = false;
  $("#sign-out").hidden = true;
}

// ---------- Workspace ----------
async function openWorkspace(suggestions, llm) {
  $("#welcome").hidden = true;
  $("#workspace").hidden = false;
  $("#sign-out").hidden = false;
  renderSuggestions(suggestions || []);
  $("#engine-note").textContent = llm === "configured"
    ? "SQL and answers are written by a hosted language model, then validated by the platform."
    : "This demo runs the built-in offline engine: deterministic SQL for counts, totals, averages, rankings and grouping. Connect any OpenAI-compatible model for free-form questions.";
  await Promise.all([loadTables(), loadDocuments()]);
  $("#question").focus();
}

async function loadTables() {
  const container = $("#tables");
  container.replaceChildren();
  for (const id of state.session.database_connection_ids || []) {
    try {
      const tables = await api(`/api/database-connections/${id}/tables`);
      for (const table of tables) {
        const columns = el("ul", { className: "columns" }, table.columns.map((c) => {
          const item = el("li", {}, [el("span", { className: "col-name", textContent: c.name }), el("span", { className: "col-type", textContent: c.type })]);
          if (c.primary_key) item.append(el("span", { className: "tag", textContent: "PK", title: "Primary key" }));
          if (c.references) item.append(el("span", { className: "tag", textContent: "FK", title: `References ${c.references}` }));
          return item;
        }));
        container.append(el("details", {}, [el("summary", { textContent: table.name }), columns]));
      }
    } catch (error) {
      container.append(el("p", { className: "error", textContent: `Could not load tables: ${error.message}` }));
    }
  }
  if (!container.children.length) container.append(el("p", { className: "hint", textContent: "No database connected." }));
}

async function loadDocuments() {
  const list = $("#documents");
  list.replaceChildren();
  try {
    const files = await api("/api/files");
    const wanted = new Set(state.session.knowledge_base_ids || []);
    for (const file of files.filter((f) => wanted.has(f.knowledge_base_id))) {
      list.append(el("li", {}, [el("span", { textContent: file.original_name }), el("span", { className: "col-type", textContent: file.processing_status })]));
    }
  } catch (error) {
    list.append(el("li", { className: "error", textContent: error.message }));
  }
  if (!list.children.length) list.append(el("li", { className: "hint", textContent: "No documents indexed." }));
}

function renderSuggestions(suggestions) {
  const box = $("#suggestions");
  box.replaceChildren();
  for (const s of suggestions) {
    const button = el("button", { type: "button", className: `chip ${s.mode}` }, [el("span", { className: "chip-mode", textContent: MODE_LABELS[s.mode] || s.mode }), el("span", { textContent: s.text })]);
    button.addEventListener("click", () => ask(s.text));
    box.append(button);
  }
  if (!suggestions.length) box.append(el("p", { className: "hint", textContent: "Ask anything about the connected database or documents." }));
}

// ---------- Chat ----------
const formatCell = (value) => {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return String(value);
};

function renderAssistant(result) {
  const node = $("#assistant-template").content.firstElementChild.cloneNode(true);
  const intent = $(".intent", node);
  intent.textContent = MODE_LABELS[result.intent] || result.intent;
  intent.classList.add(result.intent);
  $(".meta", node).textContent = [result.latency_ms != null ? `${result.latency_ms} ms` : null, result.model].filter(Boolean).join(" · ");
  $(".answer", node).textContent = result.answer;

  if (result.sql) {
    const block = $(".sql-block", node);
    block.hidden = false;
    $("code", block).textContent = result.sql.query;
    const filters = Object.entries(result.sql.row_filters || {}).flatMap(([table, rules]) => Object.entries(rules).map(([col, val]) => `${table}.${col} = '${val}'`));
    if (filters.length) {
      $(".filters", block).append(el("span", { className: "shield", textContent: "Row filters added by the platform:" }), ...filters.map((f) => el("code", { className: "filter", textContent: f })));
    }
    $(".copy", block).addEventListener("click", async (event) => {
      await navigator.clipboard.writeText(result.sql.query).catch(() => {});
      event.target.textContent = "Copied";
      setTimeout(() => { event.target.textContent = "Copy SQL"; }, 1500);
    });
    if (result.sql.columns?.length) {
      const table = $(".result-block", node);
      table.hidden = false;
      $("summary", table).textContent = `Result · ${result.sql.row_count} row${result.sql.row_count === 1 ? "" : "s"}`;
      $("thead", table).append(el("tr", {}, result.sql.columns.map((c) => el("th", { scope: "col", textContent: c }))));
      $("tbody", table).append(...result.sql.rows.map((row) => el("tr", {}, result.sql.columns.map((c) => {
        const cell = el("td", { textContent: formatCell(row[c]) });
        if (typeof row[c] === "number") cell.className = "num";
        return cell;
      }))));
    }
  }
  const docs = (result.citations || []).filter((c) => c.type === "document");
  if (result.citations?.length) {
    const block = $(".sources-block", node);
    block.hidden = false;
    $("summary", block).textContent = `Sources · ${result.citations.length}`;
    $(".sources", block).append(...result.citations.map((c) => el("li", {}, [
      el("span", { className: `badge ${c.type === "database" ? "database" : "document"}`, textContent: c.type === "database" ? "Query" : "Document" }),
      el("span", { textContent: c.type === "database" ? `Tables: ${c.title}` : `${c.title}${c.page ? `, page ${c.page}` : ""}` }),
      c.type === "document" && c.score != null ? el("span", { className: "col-type", textContent: `relevance ${c.score}` }) : "",
    ])));
    if (docs.length && !result.sql) block.open = true;
  }
  return node;
}

function addUserMessage(text) {
  $("#messages").append(el("article", { className: "message user" }, [el("p", { textContent: text })]));
}

function addPending() {
  const steps = ["Routing the question", "Generating SQL", "Validating against permissions", "Running read-only query", "Searching documents"];
  const label = el("span", { textContent: steps[0] });
  const node = el("article", { className: "message assistant pending", ariaBusy: "true" }, [el("span", { className: "spinner", ariaHidden: "true" }), label]);
  let i = 0;
  const timer = setInterval(() => { i = (i + 1) % steps.length; label.textContent = steps[i]; }, 900);
  $("#messages").append(node);
  return () => { clearInterval(timer); node.remove(); };
}

function scrollToEnd() {
  const box = $("#messages");
  box.scrollTop = box.scrollHeight;
}

async function ask(text) {
  const question = text.trim();
  if (!question || state.busy) return;
  state.busy = true;
  $("#ask-button").disabled = true;
  $("#empty-state").hidden = true;
  addUserMessage(question);
  const done = addPending();
  scrollToEnd();
  try {
    const result = await api("/api/chat", { method: "POST", body: { conversation_id: state.session.conversation_id, message: question } });
    done();
    $("#messages").append(renderAssistant(result));
  } catch (error) {
    done();
    const reason = error.status === 400 ? `The platform refused to run this: ${error.message}. Try rephrasing, for example "Total invoice value by country".`
      : error.status === 429 ? error.message : `Something went wrong: ${error.message}`;
    $("#messages").append(el("article", { className: "message assistant error-message", role: "alert" }, [el("p", { textContent: reason })]));
  } finally {
    state.busy = false;
    $("#ask-button").disabled = false;
    scrollToEnd();
  }
}

// ---------- Wiring ----------
function autoGrow(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = `${Math.min(textarea.scrollHeight, 180)}px`;
}

document.addEventListener("DOMContentLoaded", async () => {
  $("#start-demo").addEventListener("click", () => startDemo().catch(() => {}));
  $("#show-login").addEventListener("click", () => { const f = $("#login-form"); f.hidden = !f.hidden; if (!f.hidden) $("input", f).focus(); });
  $("#login-form").addEventListener("submit", (e) => { e.preventDefault(); login(e.target); });
  $("#sign-out").addEventListener("click", signOut);
  const question = $("#question");
  question.addEventListener("input", () => autoGrow(question));
  question.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#ask-form").requestSubmit(); }
  });
  $("#ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const value = question.value;
    question.value = "";
    autoGrow(question);
    ask(value);
  });

  const saved = sessionStorage.getItem(STORAGE_KEY);
  if (saved) {
    try {
      state.session = JSON.parse(saved);
      const info = state.session.demo ? await api("/api/demo/info", { auth: false }) : { suggestions: [] };
      await openWorkspace(info.suggestions, state.session.llm);
      return;
    } catch { signOut(); }
  }
  // Hide the demo button on self-hosted servers that do not offer the public demo.
  try {
    const info = await api("/api/demo/info", { auth: false });
    if (!info.demo_mode) { $("#start-demo").hidden = true; $("#login-form").hidden = false; }
  } catch { /* keep both options visible */ }
});
