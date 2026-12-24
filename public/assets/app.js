// Workbench UI for the text-to-SQL API. No framework, no build step.
// Everything that comes back from the API is rendered with textContent.

const $ = (sel, root = document) => root.querySelector(sel);
const h = (tag, props = {}, kids = []) => {
  const node = Object.assign(document.createElement(tag), props);
  for (const kid of [].concat(kids)) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
};

const KEY = "t2sql-session";
let session = null; // tokens + conversation and source ids
let busy = false;

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body, auth = true, retry = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && session) headers.Authorization = `Bearer ${session.access_token}`;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  if (res.status === 401 && auth && retry && session && (await refresh())) {
    return api(path, { method, body, auth, retry: false });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, data.detail || data.message || `HTTP ${res.status}`);
  return data;
}

async function refresh() {
  try {
    Object.assign(session, await api("/api/auth/refresh", { method: "POST", body: { refresh_token: session.refresh_token }, auth: false, retry: false }));
    save();
    return true;
  } catch {
    if (session?.demo) { try { await startDemo(); return true; } catch { /* ignore */ } }
    signOut();
    return false;
  }
}

const save = () => sessionStorage.setItem(KEY, JSON.stringify(session));

// ---- session ----
async function startDemo() {
  setStatus("connecting…");
  const data = await api("/api/demo/session", { method: "POST", auth: false });
  session = { ...data, demo: true, label: "demo · viewer (read-only)" };
  save();
  await load(data.suggestions, data);
}

async function login(form) {
  $("#login-error").textContent = "";
  try {
    const values = Object.fromEntries(new FormData(form));
    session = { ...(await api("/api/auth/login", { method: "POST", body: values, auth: false })), demo: false };
    const [conns, kbs] = await Promise.all([api("/api/database-connections"), api("/api/knowledge-bases")]);
    session.database_connection_ids = conns.slice(0, 1).map((c) => c.id);
    session.knowledge_base_ids = kbs.map((k) => k.id);
    session.conversation_id = (await api("/api/conversations", { method: "POST", body: { title: "workbench", database_connection_ids: session.database_connection_ids, knowledge_base_ids: session.knowledge_base_ids } })).id;
    session.label = `${values.tenant_code} · ${values.email}`;
    save();
    form.hidden = true;
    $("#log").replaceChildren();
    await load([], null);
  } catch (e) {
    $("#login-error").textContent = e.status === 401 ? "Invalid credentials." : e.message;
  }
}

function signOut() {
  session = null;
  sessionStorage.removeItem(KEY);
  location.reload();
}

function setStatus(text) { const s = $("#status"); if (s) s.textContent = text; }

async function load(examples, engine) {
  engine = engine || {};
  $("#session-label").textContent = session.label || "signed in";
  $("#sign-out").hidden = session.demo;
  $("#show-login").hidden = !session.demo;
  $("#engine-note").textContent = engine.llm === "configured"
    ? `SQL is written by ${engine.llm_model || "the configured model"} and validated server-side. If the model call fails, the rule-based generator answers instead; each answer shows which one ran.`
    : "No LLM key on this deployment: SQL comes from the rule-based generator (aggregates, group by, top N, status filters).";
  renderExamples(examples);
  setStatus("");
  await Promise.all([loadTables(), loadDocs()]);
}

async function loadTables() {
  const box = $("#tables");
  box.replaceChildren();
  for (const id of session.database_connection_ids || []) {
    try {
      for (const t of await api(`/api/database-connections/${id}/tables`)) {
        const cols = t.columns.map((c) => h("li", {}, [
          h("span", { textContent: c.name }),
          c.primary_key ? h("span", { className: "key", textContent: "pk", title: "primary key" }) : null,
          c.references ? h("span", { className: "key", textContent: "fk", title: `→ ${c.references}` }) : null,
          h("span", { className: "type", textContent: c.type.replace("character varying", "varchar").replace("timestamp with time zone", "timestamptz") }),
        ]));
        box.append(h("details", {}, [h("summary", { textContent: t.name }), h("ul", {}, cols)]));
      }
    } catch (e) {
      box.append(h("p", { className: "err small", textContent: e.message }));
    }
  }
  if (!box.children.length) box.append(h("p", { className: "muted", textContent: "no connection" }));
  box.querySelector("details")?.setAttribute("open", "");
}

async function loadDocs() {
  const list = $("#documents");
  list.replaceChildren();
  try {
    const wanted = new Set(session.knowledge_base_ids || []);
    for (const f of (await api("/api/files")).filter((f) => wanted.has(f.knowledge_base_id))) {
      list.append(h("li", { textContent: f.original_name, title: f.processing_status }));
    }
  } catch (e) { list.append(h("li", { className: "err", textContent: e.message })); }
  if (!list.children.length) list.append(h("li", { className: "muted", textContent: "none" }));
}

function renderExamples(examples) {
  const list = $("#examples");
  list.replaceChildren(...examples.map((ex) => {
    const b = h("button", { type: "button", textContent: ex.text });
    b.addEventListener("click", () => run(ex.text));
    return h("li", {}, b);
  }));
  list.closest(".side-section").hidden = !examples.length;
}

// ---- results ----
const fmt = (v) => {
  if (v === null || v === undefined) return "NULL";
  if (typeof v === "number") return Number.isInteger(v) ? v.toLocaleString("en-US") : v.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return String(v);
};

function prettySql(sql) {
  return sql
    .replace(/\s+(FROM|WHERE|GROUP BY|ORDER BY|LIMIT|JOIN|LEFT JOIN|UNION)\s+/g, "\n$1 ")
    .replace(/\s+AND\s+(?=\w+\.tenant_code)/g, "\n  AND ");
}

function tabs(entry, panes) {
  const bar = $(".tabs", entry);
  const box = $(".panes", entry);
  panes.forEach(([label, node], i) => {
    const btn = h("button", { type: "button", role: "tab", textContent: label });
    node.className = "pane";
    node.setAttribute("role", "tabpanel");
    btn.addEventListener("click", () => {
      bar.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
      box.querySelectorAll(".pane").forEach((p) => { p.hidden = p !== node; });
    });
    btn.setAttribute("aria-selected", String(i === 0));
    node.hidden = i !== 0;
    bar.append(btn);
    box.append(node);
  });
  if (!panes.length) bar.remove();
}

function resultTable(sql) {
  const head = h("tr", {}, sql.columns.map((c) => h("th", { scope: "col", textContent: c })));
  const body = sql.rows.map((r) => h("tr", {}, sql.columns.map((c) => h("td", { className: typeof r[c] === "number" ? "n" : "", textContent: fmt(r[c]) }))));
  return h("div", {}, h("div", { className: "grid-wrap" }, h("table", {}, [h("thead", {}, head), h("tbody", {}, body)])));
}

function sqlPane(sql) {
  const filters = Object.entries(sql.row_filters || {}).flatMap(([t, rules]) => Object.entries(rules).map(([c, v]) => `${t}.${c} = '${v}'`));
  const copy = h("button", { type: "button", className: "linkish small", textContent: "copy" });
  copy.addEventListener("click", () => navigator.clipboard?.writeText(sql.query).then(() => { copy.textContent = "copied"; }));
  const note = h("p", { className: "note" });
  if (filters.length) {
    note.append("Row filters added by the server, not the model: ");
    filters.forEach((f, i) => note.append(i ? ", " : "", h("code", { textContent: f })));
    note.append(". ");
  }
  note.append(copy);
  return h("div", {}, [h("pre", {}, h("code", { textContent: prettySql(sql.query) })), note]);
}

function sourcesPane(citations) {
  return h("div", {}, h("ul", { className: "sources" }, citations.map((c) => h("li", {}, c.type === "database"
    ? [h("span", { className: "src", textContent: "query  " }), `tables: ${c.title}`]
    : [h("span", { className: "src", textContent: "doc    " }), `${c.title}${c.page ? ` p.${c.page}` : ""}`, c.score != null ? h("span", { className: "src", textContent: `  score ${c.score}` }) : null]))));
}

function entry(question) {
  const node = $("#entry-tpl").content.firstElementChild.cloneNode(true);
  $(".q-text", node).textContent = question;
  $("#intro")?.remove();
  $("#log").append(node);
  return node;
}

function fill(node, r) {
  const meta = [r.intent, r.sql ? `${r.sql.row_count} row${r.sql.row_count === 1 ? "" : "s"}` : null, r.latency_ms != null ? `${r.latency_ms} ms` : null, r.model];
  $(".entry-meta", node).textContent = meta.filter(Boolean).join(" · ");
  $(".answer", node).textContent = r.answer;
  const panes = [];
  if (r.sql?.columns?.length) panes.push(["Result", resultTable(r.sql)]);
  if (r.sql) panes.push(["SQL", sqlPane(r.sql)]);
  if (r.citations?.length) panes.push([`Sources (${r.citations.length})`, sourcesPane(r.citations)]);
  tabs(node, panes);
}

async function run(text) {
  const question = text.trim();
  if (!question || busy || !session) return;
  busy = true;
  $("#run").disabled = true;
  const node = entry(question);
  const wait = h("div", { className: "pending", textContent: "running…" });
  node.append(wait);
  $("#log").scrollTop = $("#log").scrollHeight;
  try {
    const r = await api("/api/chat", { method: "POST", body: { conversation_id: session.conversation_id, message: question } });
    wait.remove();
    fill(node, r);
  } catch (e) {
    wait.remove();
    node.classList.add("failed");
    $(".entry-meta", node).textContent = `error ${e.status || ""}`.trim();
    $(".answer", node).textContent = e.status === 400 ? `${e.message}. Try something like "total invoice value by country".` : e.message;
    $(".tabs", node).remove();
  } finally {
    busy = false;
    $("#run").disabled = false;
    node.scrollIntoView({ block: "start", behavior: "smooth" });
  }
}

// ---- wiring ----
document.addEventListener("DOMContentLoaded", async () => {
  const q = $("#q");
  const grow = () => { q.style.height = "auto"; q.style.height = `${Math.min(q.scrollHeight, 160)}px`; };
  q.addEventListener("input", grow);
  q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#ask").requestSubmit(); } });
  $("#ask").addEventListener("submit", (e) => { e.preventDefault(); const v = q.value; q.value = ""; grow(); run(v); });
  $("#show-login").addEventListener("click", () => { const f = $("#login-form"); f.hidden = !f.hidden; if (!f.hidden) $("input", f).focus(); });
  $("#login-form").addEventListener("submit", (e) => { e.preventDefault(); login(e.target); });
  $("#sign-out").addEventListener("click", signOut);

  const saved = sessionStorage.getItem(KEY);
  if (saved) {
    try {
      session = JSON.parse(saved);
      const info = session.demo ? await api("/api/demo/info", { auth: false }) : { suggestions: [] };
      await load(info.suggestions, session.demo ? info : session);
      return;
    } catch { session = null; sessionStorage.removeItem(KEY); }
  }
  try {
    const info = await api("/api/demo/info", { auth: false });
    if (info.demo_mode) { await startDemo(); return; }
  } catch { /* fall through */ }
  setStatus("No public demo on this server. Sign in with a tenant account (sidebar).");
  $("#login-form").hidden = false;
});
