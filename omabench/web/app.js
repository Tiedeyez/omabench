"use strict";
// Omabench SPA — vanilla, hash-routed. No build step.

const $ = (s, r = document) => r.querySelector(s);
const app = $("#app");
const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function api(method, path, body) {
  // relative so it resolves against <base> ("/" locally, "/bench/" when mounted)
  const url = path.replace(/^\//, "");
  const r = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `${r.status}`);
  return data;
}

// -- tiny markdown (headings, bold, italic, hr, ul, tables, para) --
function md(src) {
  const lines = String(src).split("\n");
  let out = [], i = 0;
  const inline = (t) => esc(t)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*(?!\s)(.+?)\*/g, "$1<em>$2</em>")
    .replace(/`(.+?)`/g, "<code>$1</code>");
  while (i < lines.length) {
    let l = lines[i];
    if (/^#{1,6}\s/.test(l)) { const n = l.match(/^#+/)[0].length; out.push(`<h${n}>${inline(l.replace(/^#+\s/, ""))}</h${n}>`); i++; continue; }
    if (/^---+\s*$/.test(l)) { out.push("<hr>"); i++; continue; }
    if (/^\|.*\|/.test(l) && /^\|[\s:|-]+\|/.test(lines[i + 1] || "")) {
      const cell = (r) => r.replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const head = cell(l); i += 2; const rows = [];
      while (i < lines.length && /^\|.*\|/.test(lines[i])) rows.push(cell(lines[i++]));
      out.push(`<table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    if (/^[-*]\s/.test(l)) { const items = []; while (i < lines.length && /^[-*]\s/.test(lines[i])) items.push(`<li>${inline(lines[i++].replace(/^[-*]\s/, ""))}</li>`); out.push(`<ul>${items.join("")}</ul>`); continue; }
    if (l.trim() === "") { i++; continue; }
    out.push(`<p>${inline(l)}</p>`); i++;
  }
  return out.join("\n");
}

// -- modal form --
function modal(title, fields, onSubmit, opts = {}) {
  const body = $("#modal-body");
  $("#modal-title").textContent = title;
  body.innerHTML = "";
  const form = h(`<form></form>`);
  for (const f of fields) {
    form.append(h(`<label>${esc(f.label)}</label>`));
    let el;
    if (f.type === "textarea") el = h(`<textarea name="${f.name}"${f.rows ? ` rows="${f.rows}"` : ""}></textarea>`);
    else if (f.type === "select") {
      const opts = f.options.map(o => (typeof o === "object" ? o : { value: o, label: o }));
      el = h(`<select name="${f.name}">${opts.map(o => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</select>`);
    }
    else el = h(`<input name="${f.name}" type="${f.type || "text"}"${f.placeholder ? ` placeholder="${esc(f.placeholder)}"` : ""}>`);
    if (f.value != null) el.value = f.value;
    form.append(el);
    if (f.hint) form.append(h(`<div class="muted" style="font-size:11px;margin-top:2px">${esc(f.hint)}</div>`));
  }
  const err = h(`<div class="err" hidden></div>`);
  const actions = h(`<div class="row between" style="margin-top:16px"><div class="row"><button class="primary" type="submit">Save</button><button type="button" class="ghost" id="modal-cancel">Cancel</button></div></div>`);
  if (opts.extra) {
    if (opts.onExtra) opts.extra.onclick = opts.onExtra;
    actions.append(opts.extra);
  }
  form.append(err, actions);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form).entries());
    try { await onSubmit(data); closeModal(); }
    catch (ex) { err.textContent = ex.message; err.hidden = false; }
  };
  body.append(form);
  $("#modal").hidden = false;
  $("#modal-cancel").onclick = closeModal;
}
const closeModal = () => { $("#modal").hidden = true; };
$("#modal-x").onclick = closeModal;
$("#modal").onclick = (e) => { if (e.target.id === "modal") closeModal(); };
$("#home").onclick = () => { location.hash = "#/"; };

// -- views --
let space = "";   // "" = every space

async function viewProjects() {
  const [list, spaces] = await Promise.all([
    api("GET", "/api/projects"),
    api("GET", "/api/spaces"),
  ]);
  app.innerHTML = "";
  app.append(h(`<div class="row between"><h1>Projects</h1><button class="primary" id="np">New project</button></div>`));

  // Space switcher. `personal` never leaves this machine; the others each have
  // a shareable digest the group can pull.
  if (spaces.length > 1 || (spaces[0] && !spaces[0].private)) {
    const bar = h(`<div class="row" style="margin:var(--xxl) 0 var(--lg)"></div>`);
    const chip = (key, label, sub) => {
      const on = space === key;
      const b = h(`<button class="pill"${on ? ' style="border-color:var(--accent);color:var(--text)"' : ""}>${esc(label)}${sub ? ` <span class="muted">${sub}</span>` : ""}</button>`);
      b.onclick = () => { space = key; viewProjects(); };
      return b;
    };
    bar.append(chip("", "all", list.length));
    for (const s of spaces) {
      bar.append(chip(s.key, s.private ? `${s.key} · private` : s.key, s.projects));
    }
    app.append(bar);
    const cur = spaces.find(s => s.key === space);
    if (cur && !cur.private) {
      const row = h(`<div class="row between" style="margin-bottom:var(--xxl)"><span class="muted caption">shared space — the group can pull this digest</span><button class="ghost" id="dg">View shared digest</button></div>`);
      app.append(row);
      $("#dg").onclick = () => { location.hash = `#/s/${space}`; };
    }
  }

  $("#np").onclick = () => modal("New project", [
    { name: "name", label: "Name" },
    { name: "summary", label: "One-line summary" },
    { name: "space", label: "Space", type: "select",
      options: [...new Set(["personal", ...spaces.map(s => s.key)])],
      value: space || "personal",
      hint: "personal stays on this machine; any other space has a digest the group can read." },
  ], async (d) => { const p = await api("POST", "/api/projects", d); location.hash = `#/p/${p.id}`; });

  const shown = space ? list.filter(p => p.space === space) : list;
  if (!shown.length) { app.append(h(`<div class="empty">No projects here yet.</div>`)); return; }
  const cards = h(`<div class="cards"></div>`);
  for (const p of shown) {
    const badge = p.space && p.space !== "personal"
      ? `<span class="pill" style="border-color:var(--accent)">${esc(p.space)}</span>` : "";
    const c = h(`<div class="card"><h3>${esc(p.name)}</h3><div class="sub">${esc(p.summary || "—")}</div><div class="row" style="margin-top:10px"><span class="pill ${esc(p.status)}">${esc(p.status)}</span>${badge}<span class="mono">${esc(p.key)}</span></div></div>`);
    c.onclick = () => { location.hash = `#/p/${p.id}`; };
    cards.append(c);
  }
  app.append(cards);
}

async function viewSpaceDigest(key) {
  const d = await api("GET", `/api/spaces/${key}/digest`);
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / ${esc(key)} digest</div>`));
  app.append(h(`<div class="row between" style="margin-bottom:var(--xxl)"><h1>${esc(key)} — shared digest</h1><button class="ghost" id="copy">Copy Markdown</button></div>`));
  app.append(h(`<div class="muted caption" style="margin-bottom:var(--xxl)">This is exactly what the group sees. Personal projects are never included.</div>`));
  const box = h(`<div class="doc"></div>`);
  box.innerHTML = md(d.body_md);
  app.append(box);
  $("#copy").onclick = () => navigator.clipboard?.writeText(d.body_md);
}

const STATUSES = ["discovery", "active", "on_hold", "delivered", "closed"];
const MOSCOW = ["must", "should", "could", "wont"];
const REQ_KINDS = ["functional", "nonfunctional", "business", "transition", "constraint"];
const REQ_STATUS = ["proposed", "approved", "in_progress", "delivered", "verified", "rejected", "deferred"];
const TABS = ["overview", "requirements", "charter", "status", "register"];
const TAB_LABEL = { register: "Register", requirements: "Requirements" };

async function viewProject(id, tab) {
  tab = TABS.includes(tab) ? tab : "overview";
  const s = await api("GET", `/api/projects/${id}/summary`);
  const p = s.project, c = s.counts;
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / ${esc(p.name)}</div>`));
  app.append(h(`<div class="row between"><h1>${esc(p.name)} <span class="pill ${esc(p.status)}">${esc(p.status)}</span></h1><button id="edit">Edit charter</button></div>`));
  app.append(h(`<div class="muted" style="margin-bottom:4px">${esc(p.summary || "")}</div>`));

  const tabs = h(`<div class="tabs">
    ${TABS.map(t => `<button data-t="${t}" class="${t === tab ? "on" : ""}">${TAB_LABEL[t] || t[0].toUpperCase() + t.slice(1)}</button>`).join("")}
  </div>`);
  tabs.querySelectorAll("button").forEach(b => b.onclick = () => { location.hash = `#/p/${id}/${b.dataset.t}`; });
  app.append(tabs);

  $("#edit").onclick = () => modal("Edit charter", [
    { name: "name", label: "Name", value: p.name },
    { name: "summary", label: "Summary", value: p.summary },
    { name: "status", label: "Status", type: "select", options: STATUSES, value: p.status },
    { name: "space", label: "Space", value: p.space || "personal",
      hint: "personal stays on this machine; any other name becomes a shared space with its own digest." },
    { name: "sponsor", label: "Sponsor", value: p.sponsor },
    { name: "problem", label: "Problem statement", type: "textarea", value: p.problem },
    { name: "objectives", label: "Objectives & success measures", type: "textarea", value: p.objectives },
    { name: "scope_in", label: "In scope", type: "textarea", value: p.scope_in },
    { name: "scope_out", label: "Out of scope", type: "textarea", value: p.scope_out },
    { name: "start_date", label: "Start date (YYYY-MM-DD)", value: p.start_date || "" },
    { name: "target_date", label: "Target date (YYYY-MM-DD)", value: p.target_date || "" },
  ], async (d) => { await api("PATCH", `/api/projects/${id}`, d); route(); });

  const panel = h(`<div></div>`);
  app.append(panel);

  if (tab === "overview") {
    const keys = [["requirements", "requirements"], ["requirements_open", "open reqs"],
      ["stories", "stories"], ["risks_open", "open risks"], ["issues_open", "open issues"],
      ["stakeholders", "stakeholders"], ["actions_open", "open actions"], ["milestones", "milestones"]];
    panel.append(h(`<div class="stats">${keys.map(([k, lbl]) => `<div class="stat"><div class="n">${c[k] ?? 0}</div><div class="k">${lbl}</div></div>`).join("")}</div>`));
    panel.append(h(`<p class="muted" style="margin-top:20px">Fill the charter, capture requirements, and the generated docs stay in sync.</p>`));
  } else if (tab === "requirements") {
    await renderRequirements(panel, id);
  } else {
    const doc = await api("GET", `/api/projects/${id}/${tab}`);
    const box = h(`<div class="doc"></div>`);
    box.innerHTML = md(doc.body_md);
    panel.append(h(`<div class="row between" style="margin-bottom:10px"><span class="muted">generated from tracked data</span><button class="ghost" id="copy">Copy Markdown</button></div>`));
    panel.append(box);
    $("#copy").onclick = () => navigator.clipboard?.writeText(doc.body_md);
  }
}

// -- requirements module --
const reqFilter = { priority: "", status: "" };

async function renderRequirements(panel, pid) {
  const [rows, sh] = await Promise.all([
    api("GET", `/api/requirements?project_id=${pid}`),
    api("GET", `/api/stakeholders?project_id=${pid}`),
  ]);
  const sourceOpts = [{ value: "", label: "— none —" }, ...sh.map(s => ({ value: String(s.id), label: s.name }))];
  const sourceName = (rid) => sh.find(s => String(s.id) === String(rid))?.name || "—";

  const fields = (r = {}) => [
    { name: "title", label: "Requirement (one line)", value: r.title || "" },
    { name: "priority", label: "Priority (MoSCoW)", type: "select", options: MOSCOW, value: r.priority || "should" },
    { name: "kind", label: "Type", type: "select", options: REQ_KINDS, value: r.kind || "functional" },
    { name: "status", label: "Status", type: "select", options: REQ_STATUS, value: r.status || "proposed" },
    { name: "detail", label: "Detail", type: "textarea", value: r.detail || "" },
    { name: "rationale", label: "Rationale / why", type: "textarea", value: r.rationale || "" },
    { name: "acceptance", label: "Acceptance criteria", type: "textarea", rows: 4, value: r.acceptance || "", hint: "Given / When / Then, or a checklist." },
    { name: "source_id", label: "Raised by", type: "select", options: sourceOpts, value: r.source_id != null ? String(r.source_id) : "" },
  ];
  const clean = (d) => { if (d.source_id === "") d.source_id = null; return d; };

  panel.append(h(`<div class="row between">
    <div class="row" id="filters"></div>
    <button class="primary" id="add-req">Add requirement</button>
  </div>`));
  const filters = $("#filters", panel);
  const chip = (group, val, label) => {
    const on = reqFilter[group] === val;
    const b = h(`<button class="pill" style="${on ? "border-color:var(--accent);color:var(--text)" : ""}">${esc(label)}</button>`);
    b.onclick = () => { reqFilter[group] = on ? "" : val; route(); };
    return b;
  };
  filters.append(h(`<span class="muted" style="font-size:11px">priority</span>`));
  MOSCOW.forEach(v => filters.append(chip("priority", v, v)));
  filters.append(h(`<span class="muted" style="font-size:11px;margin-left:8px">status</span>`));
  ["proposed", "approved", "in_progress", "verified"].forEach(v => filters.append(chip("status", v, v.replace("_", " "))));

  let shown = rows;
  if (reqFilter.priority) shown = shown.filter(r => r.priority === reqFilter.priority);
  if (reqFilter.status) shown = shown.filter(r => r.status === reqFilter.status);

  const add = $("#add-req", panel);
  add.onclick = () => modal("New requirement", fields(), async (d) => {
    await api("POST", "/api/requirements", clean({ ...d, project_id: pid })); route();
  });

  if (!rows.length) { panel.append(h(`<div class="empty">No requirements yet. Add the first.</div>`)); return; }

  const tbl = h(`<table class="list"><thead><tr>
    <th>ID</th><th>Priority</th><th>Type</th><th>Status</th><th>Requirement</th><th>Raised by</th>
  </tr></thead><tbody></tbody></table>`);
  const tb = tbl.querySelector("tbody");
  for (const r of shown) {
    const tr = h(`<tr style="cursor:pointer">
      <td class="mono">${esc(r.code)}</td>
      <td><span class="pill">${esc(r.priority)}</span></td>
      <td>${esc(r.kind)}</td>
      <td>${esc(r.status.replace("_", " "))}</td>
      <td>${esc(r.title)}</td>
      <td class="muted">${esc(sourceName(r.source_id))}</td>
    </tr>`);
    tr.onclick = () => modal(`${r.code} — edit`, fields(r), async (d) => {
      await api("PATCH", `/api/requirements/${r.id}`, clean(d)); route();
    }, {
      extra: h(`<button type="button" class="danger" id="del-req">Delete</button>`),
      onExtra: async () => { if (confirm(`Delete ${r.code}?`)) { await api("DELETE", `/api/requirements/${r.id}`); closeModal(); route(); } },
    });
    tb.append(tr);
  }
  const wrap = h(`<div class="scroll-x"></div>`);
  wrap.append(tbl);
  panel.append(wrap);
  panel.append(h(`<div class="muted" style="margin-top:10px;font-size:12px">${shown.length} of ${rows.length} shown · <a href="#/p/${pid}/register">view register</a></div>`));
}

// -- router --
function route() {
  const m = (location.hash || "#/").slice(1).split("/").filter(Boolean);
  if (m[0] === "p" && m[1]) return viewProject(m[1], m[2]).catch(showErr);
  if (m[0] === "s" && m[1]) return viewSpaceDigest(m[1]).catch(showErr);
  return viewProjects().catch(showErr);
}
function showErr(e) { app.innerHTML = `<div class="err">${esc(e.message)}</div>`; }

// -- live Omarchy theme --
// The palette, the control-state alphas, the corner radius and the type scale
// all come from the active theme; `omarchy theme set` swaps the files in place,
// so re-read whenever the tab regains focus and the app repaints with the rest
// of the desktop. Without Omarchy the endpoint reports unavailable and the
// stylesheet's own defaults stand.
let themeSig = "";
async function applyTheme() {
  let t;
  try { t = await api("GET", "/api/theme"); } catch { return; }
  if (!t.available || !t.css) return;
  const sig = JSON.stringify(t.css);
  if (sig === themeSig) return;
  themeSig = sig;
  const root = document.documentElement;
  for (const [k, v] of Object.entries(t.css)) root.style.setProperty(k, v);
  if (t.mode) root.setAttribute("data-theme", t.mode);
  const tag = $(".tag");
  if (tag && t.name) tag.title = `Omarchy theme: ${t.name}`;
}

// Omatree's commit pop — the bar mark does this when you water the tree.
// Fired on press, so it reads as tactile feedback rather than a late flourish.
function splash(el) {
  if (!el) return;
  el.classList.remove("splash");
  void el.offsetWidth;
  el.classList.add("splash");
}
document.addEventListener("pointerdown", (e) => {
  const t = e.target.closest("button.primary, .brand");
  if (t) splash(t);
}, { passive: true });

addEventListener("hashchange", route);
addEventListener("focus", applyTheme);
document.addEventListener("visibilitychange", () => { if (!document.hidden) applyTheme(); });
(async () => {
  await applyTheme();
  try { const meta = await api("GET", "/api/meta"); $("#ver").textContent = "v" + meta.version; } catch {}
  route();
})();
