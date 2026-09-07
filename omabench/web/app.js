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
function modal(title, fields, onSubmit) {
  const body = $("#modal-body");
  $("#modal-title").textContent = title;
  body.innerHTML = "";
  const form = h(`<form></form>`);
  for (const f of fields) {
    form.append(h(`<label>${esc(f.label)}</label>`));
    let el;
    if (f.type === "textarea") el = h(`<textarea name="${f.name}"></textarea>`);
    else if (f.type === "select") el = h(`<select name="${f.name}">${f.options.map(o => `<option value="${esc(o)}">${esc(o)}</option>`).join("")}</select>`);
    else el = h(`<input name="${f.name}" type="${f.type || "text"}">`);
    if (f.value != null) el.value = f.value;
    form.append(el);
  }
  const err = h(`<div class="err" hidden></div>`);
  const actions = h(`<div class="row" style="margin-top:16px"><button class="primary" type="submit">Save</button><button type="button" class="ghost" id="modal-cancel">Cancel</button></div>`);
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
async function viewProjects() {
  const list = await api("GET", "/api/projects");
  app.innerHTML = "";
  app.append(h(`<div class="row between"><h1>Projects</h1><button class="primary" id="np">New project</button></div>`));
  $("#np").onclick = () => modal("New project", [
    { name: "name", label: "Name" },
    { name: "summary", label: "One-line summary" },
  ], async (d) => { const p = await api("POST", "/api/projects", d); location.hash = `#/p/${p.id}`; });

  if (!list.length) { app.append(h(`<div class="empty">No projects yet. Create one to begin.</div>`)); return; }
  const cards = h(`<div class="cards"></div>`);
  for (const p of list) {
    const c = h(`<div class="card"><h3>${esc(p.name)}</h3><div class="sub">${esc(p.summary || "—")}</div><div class="row" style="margin-top:10px"><span class="pill ${esc(p.status)}">${esc(p.status)}</span><span class="mono">${esc(p.key)}</span></div></div>`);
    c.onclick = () => { location.hash = `#/p/${p.id}`; };
    cards.append(c);
  }
  app.append(cards);
}

const STATUSES = ["discovery", "active", "on_hold", "delivered", "closed"];

async function viewProject(id, tab) {
  tab = tab || "overview";
  const s = await api("GET", `/api/projects/${id}/summary`);
  const p = s.project, c = s.counts;
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / ${esc(p.name)}</div>`));
  app.append(h(`<div class="row between"><h1>${esc(p.name)} <span class="pill ${esc(p.status)}">${esc(p.status)}</span></h1><button id="edit">Edit charter</button></div>`));
  app.append(h(`<div class="muted" style="margin-bottom:4px">${esc(p.summary || "")}</div>`));

  const tabs = h(`<div class="tabs">
    ${["overview", "charter", "status"].map(t => `<button data-t="${t}" class="${t === tab ? "on" : ""}">${t[0].toUpperCase() + t.slice(1)}</button>`).join("")}
  </div>`);
  tabs.querySelectorAll("button").forEach(b => b.onclick = () => { location.hash = `#/p/${id}/${b.dataset.t}`; });
  app.append(tabs);

  $("#edit").onclick = () => modal("Edit charter", [
    { name: "name", label: "Name", value: p.name },
    { name: "summary", label: "Summary", value: p.summary },
    { name: "status", label: "Status", type: "select", options: STATUSES, value: p.status },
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
    panel.append(h(`<p class="muted" style="margin-top:20px">Modules land here as they ship — Requirements next. For now, fill the charter and check the generated docs.</p>`));
  } else {
    const doc = await api("GET", `/api/projects/${id}/${tab}`);
    const box = h(`<div class="doc"></div>`);
    box.innerHTML = md(doc.body_md);
    panel.append(h(`<div class="row between" style="margin-bottom:10px"><span class="muted">generated from tracked data</span><button class="ghost" id="copy">Copy Markdown</button></div>`));
    panel.append(box);
    $("#copy").onclick = () => navigator.clipboard?.writeText(doc.body_md);
  }
}

// -- router --
function route() {
  const m = (location.hash || "#/").slice(1).split("/").filter(Boolean);
  if (m[0] === "p" && m[1]) return viewProject(m[1], m[2]).catch(showErr);
  return viewProjects().catch(showErr);
}
function showErr(e) { app.innerHTML = `<div class="err">${esc(e.message)}</div>`; }

addEventListener("hashchange", route);
(async () => {
  try { const meta = await api("GET", "/api/meta"); $("#ver").textContent = "v" + meta.version; } catch {}
  route();
})();
