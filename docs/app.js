const REPO = "https://github.com/fdabench/FDABench2";
const LINKS = { paper: "https://arxiv.org/abs/2612.16865" };

const GROUPS = [
  { label: "Overall", keys: ["acc_exp", "usd_per_solve"] },
  { label: "Procedural reuse", keys: ["acc1", "acc3", "tool3"] },
  { label: "Understanding", keys: ["cold", "use", "lg", "gap"] },
  { label: "Data space changes", keys: ["new", "recur", "retain", "joint"] },
];
const METRICS = {
  acc1: { label: "Acc@1", up: true, text: "Accuracy on the first query of a reuse chain." },
  acc3: { label: "Acc@3", up: true, text: "Accuracy on the third query of a reuse chain, after two queries with the same procedure." },
  tool3: { label: "Tool@3", up: false, text: "Tool calls on the third query relative to the first; lower means more reuse." },
  cold: { label: "Cold", up: true, text: "Accuracy on the target query with no experience (C0)." },
  use: { label: "Use", up: true, text: "Accuracy on the target query with relevant experience (C2)." },
  lg: { label: "LG", up: true, text: "Learning gain: accuracy with relevant experience minus accuracy with unrelated experience (C2 − C1)." },
  gap: { label: "Gap", up: true, text: "Gap closure: the share of the oracle gain that experience recovers, (C2 − C1) / (C3 − C1)." },
  new: { label: "New", up: true, text: "Accuracy on the queries after the change point." },
  recur: { label: "Recur", up: false, text: "How often answers after the change still use the outdated knowledge." },
  retain: { label: "Retain", up: true, text: "Accuracy on the query before the change point, where the old knowledge still holds." },
  joint: { label: "Joint", up: true, text: "Share of change tests where the queries after the change and the one before it are all correct." },
  acc_exp: { label: "Acc. w/ exp.", up: true, text: "Accuracy with experience: the mean of Acc@3, Use and New." },
  usd_per_solve: { label: "$/solve", up: false, text: "Cost in USD at list price per solved query, including reading and retrieving experience." },
};
const SCENARIOS = {
  procedural_reuse: "Procedural reuse",
  data_space_understanding: "Understanding",
  data_space_changes: "Changes",
  background: "Background",
};
const PAGE = 60;

const state = { rows: [], sort: "acc_exp", dir: -1, harness: "", memory: "", search: "", pending: true,
  queries: [], space: "", scenario: "", qsearch: "", lite: false, hidden: false, shown: PAGE };

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function fmt(key, v) {
  if (v === null || v === undefined) return "–";
  if (key === "usd_per_solve") return v < 0.1 ? v.toFixed(3) : v.toFixed(2);
  return (v < 0 ? "−" : "") + Math.abs(v).toFixed(2);
}

function ranks(rows, key) {
  const up = METRICS[key].up;
  const vals = [...new Set(rows.map((r) => r.metrics?.[key]).filter((v) => typeof v === "number"))]
    .sort((a, b) => (up ? b - a : a - b));
  return (v) => (typeof v === "number" ? vals.indexOf(v) + 1 : 0);
}

function filtered() {
  const q = state.search.toLowerCase();
  return state.rows.filter((r) => (state.pending || r.status === "scored")
    && (!state.harness || r.harness === state.harness)
    && (!state.memory || r.memory === state.memory)
    && (!q || [r.model, r.team, r.harness, r.agent].join(" ").toLowerCase().includes(q)));
}

function renderHead() {
  const g = `<tr class="groups"><th class="blank" colspan="2"></th>${GROUPS.map((x) => `<th class="sep" colspan="${x.keys.length}">${x.label}</th>`).join("")}</tr>`;
  const cell = (key, label, cls = "") => {
    const m = METRICS[key];
    const arrow = state.sort === key ? (state.dir < 0 ? "▼" : "▲") : "";
    return `<th class="sortable ${cls} ${state.sort === key ? "sorted" : ""}" data-key="${key}" title="${esc(m.text)}">${label}<span class="dir">${m.up ? "↑" : "↓"}</span> ${arrow}</th>`;
  };
  const cols = GROUPS.map((x) => x.keys.map((k, i) => cell(k, METRICS[k].label, i === 0 ? "sep" : "")).join("")).join("");
  $("#lb-table thead").innerHTML = g + `<tr><th>Rank</th><th>Method</th>${cols}</tr>`;
  $("#lb-table thead").querySelectorAll("th.sortable").forEach((th) => th.addEventListener("click", () => {
    const k = th.dataset.key;
    if (state.sort === k) state.dir = -state.dir; else { state.sort = k; state.dir = METRICS[k].up ? -1 : 1; }
    render();
  }));
}

function render() {
  renderHead();
  const rows = filtered();
  const scored = rows.filter((r) => r.metrics);
  const rk = Object.fromEntries(Object.keys(METRICS).map((k) => [k, ranks(scored, k)]));
  const key = state.sort;
  rows.sort((a, b) => {
    const x = a.metrics?.[key], y = b.metrics?.[key];
    if (x == null && y == null) return a.id.localeCompare(b.id);
    if (x == null) return 1;
    if (y == null) return -1;
    return (x - y) * state.dir || a.id.localeCompare(b.id);
  });
  let n = 0;
  const body = rows.map((r) => {
    const badge = r.status !== "scored" ? '<span class="badge pending">pending</span>'
      : r.source === "paper" ? "" : '<span class="badge verified">verified</span>';
    const team = r.team_url ? `<a class="team" href="${esc(r.team_url)}">${esc(r.team)}</a>` : `<span class="team">${esc(r.team)}</span>`;
    const cells = GROUPS.map((g) => g.keys.map((k, i) => {
      const v = r.metrics?.[k];
      const p = r.metrics ? rk[k](v) : 0;
      const cls = ["num", i === 0 ? "sep" : "", p >= 1 && p <= 3 ? `top${p}` : "", typeof v === "number" && v < 0 ? "negative" : "", k === "acc_exp" ? "acc-exp" : ""].join(" ");
      return `<td class="${cls}">${fmt(k, v)}</td>`;
    }).join("")).join("");
    const pr = r.pr ? ` · <a href="${esc(r.pr)}">PR #${esc(r.pr.split("/").pop())}</a>` : "";
    const sub = [esc(r.agent || r.harness), esc(r.memory), r.changes && !r.changes.startsWith("none") ? esc(r.changes) : ""].filter(Boolean).join(" · ");
    return `<tr><td class="rank"><b>${r.metrics ? ++n : "–"}</b><span class="date">${esc(r.date)}</span></td>
      <td class="agent"><div><span class="model">${esc(r.model)}</span>${badge}</div>${r.source === "paper" ? "" : `<div>${team}</div>`}<div class="sub">${sub}${pr}</div></td>${cells}</tr>`;
  }).join("");
  $("#lb-table tbody").innerHTML = body || `<tr><td colspan="15" class="empty">No submission matches the filters.</td></tr>`;
  $("#lb-count").textContent = `${rows.length} of ${state.rows.length} entries`;
}

function renderGlossary() {
  $("#glossary").innerHTML = Object.values(METRICS).map((m) => `<div><dt>${esc(m.label)} ${m.up ? "↑" : "↓"}</dt><dd>${esc(m.text)}</dd></div>`).join("");
}

function fillSelect(sel, values) {
  [...new Set(values.filter(Boolean))].sort().forEach((v) => sel.insertAdjacentHTML("beforeend", `<option>${esc(v)}</option>`));
}

function qFiltered() {
  const q = state.qsearch.toLowerCase();
  return state.queries.filter((x) => (!state.space || x.space === state.space)
    && (!state.scenario || x.scenario === state.scenario)
    && (!state.lite || x.lite) && (!state.hidden || x.hidden)
    && (!q || `${x.id} ${x.title} ${x.question}`.toLowerCase().includes(q)));
}

function renderSpaces() {
  const base = state.queries.filter((x) => (!state.scenario || x.scenario === state.scenario) && (!state.lite || x.lite) && (!state.hidden || x.hidden));
  const counts = {};
  base.forEach((x) => { counts[x.space] = (counts[x.space] || 0) + 1; });
  const spaces = [...new Set(state.queries.map((x) => x.space))].sort();
  $("#space-list").innerHTML = [["", "All data spaces", base.length], ...spaces.map((s) => [s, s.replace(/_/g, " "), counts[s] || 0])]
    .map(([v, label, c]) => `<button class="space-btn ${state.space === v ? "active" : ""}" data-space="${v}"><span>${esc(label)}</span><span class="count">${c}</span></button>`).join("");
  $("#space-list").querySelectorAll(".space-btn").forEach((b) => b.addEventListener("click", () => { state.space = b.dataset.space; state.shown = PAGE; renderQueries(); }));
}

function renderQueries() {
  renderSpaces();
  const rows = qFiltered();
  $("#q-count").textContent = `${rows.length} queries`;
  $("#q-list").innerHTML = rows.slice(0, state.shown).map((x) => {
    const text = x.question.length > 420 ? x.question.slice(0, 420) + "…" : x.question;
    return `<div class="query"><div class="query-head"><span class="query-title">${esc(x.title || x.id)}</span>
      <span class="pill">${esc(SCENARIOS[x.scenario] || x.scenario)}</span>${x.lite ? '<span class="pill lite">Lite</span>' : ""}${x.hidden ? '<span class="pill hidden">hidden test</span>' : ""}</div>
      <p>${esc(text)}</p>
      <div class="query-head"><span class="query-id">${esc(x.id)}</span><a class="more" href="${REPO}/tree/main/tasks/${esc(x.space)}/${esc(x.id)}">files →</a></div></div>`;
  }).join("") || '<div class="empty">No query matches the filters.</div>';
  $("#q-more").hidden = rows.length <= state.shown;
}

function renderChips() {
  const opts = [["", "All scenarios"], ...Object.entries(SCENARIOS)];
  $("#scenario-chips").innerHTML = opts.map(([k, l]) => `<button class="chip ${state.scenario === k ? "active" : ""}" data-sc="${k}">${esc(l)}</button>`).join("");
  $("#scenario-chips").querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => { state.scenario = c.dataset.sc; state.shown = PAGE; renderChips(); renderQueries(); }));
}

function theme() {
  $("#theme-toggle").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("fdab2-theme", next); } catch (e) {}
  });
}

function statics() {
  if (LINKS.paper) { $("#link-paper").href = LINKS.paper; $("#link-paper").hidden = false; }
  $("#submission-example").textContent = JSON.stringify({
    model: "GPT-5.6-Sol", harness: "custom", memory: "structured memory",
    team: "My Lab", date: "2026-12-01", tier: "lite",
    label: "gpt-5.6-sol__custom", changes: "none",
  }, null, 1);
}

async function init() {
  theme(); statics(); renderGlossary(); renderChips();
  const [lb, qs] = await Promise.all([fetch("./data/leaderboard.json").then((r) => r.json()), fetch("./data/queries.json").then((r) => r.json())]);
  state.rows = lb.rows; state.queries = qs;
  $("#updated-at").textContent = lb.updated ? `Last updated: ${lb.updated}` : "";
  fillSelect($("#harness-filter"), lb.rows.map((r) => r.harness));
  fillSelect($("#memory-filter"), lb.rows.map((r) => r.memory));
  $("#harness-filter").addEventListener("change", (e) => { state.harness = e.target.value; render(); });
  $("#memory-filter").addEventListener("change", (e) => { state.memory = e.target.value; render(); });
  $("#lb-search").addEventListener("input", (e) => { state.search = e.target.value; render(); });
  $("#show-pending").addEventListener("change", (e) => { state.pending = e.target.checked; render(); });
  $("#q-search").addEventListener("input", (e) => { state.qsearch = e.target.value; state.shown = PAGE; renderQueries(); });
  $("#q-lite").addEventListener("change", (e) => { state.lite = e.target.checked; state.shown = PAGE; renderQueries(); });
  $("#q-hidden").addEventListener("change", (e) => { state.hidden = e.target.checked; state.shown = PAGE; renderQueries(); });
  $("#q-more").addEventListener("click", () => { state.shown += PAGE; renderQueries(); });
  render(); renderQueries();
}

document.addEventListener("DOMContentLoaded", init);
