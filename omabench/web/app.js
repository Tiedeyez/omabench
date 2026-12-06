"use strict";
// Omabench SPA — vanilla, hash-routed, no build step.
//
// Most modules are the same shape: a filtered table of rows scoped to a
// project, with an add/edit sheet. MODULES declares that shape once per module
// and renderModule() draws all of them, so a new module is a data entry rather
// than another screen's worth of code. Traceability and the document viewer are
// the two that genuinely differ.

const $ = (s, r = document) => r.querySelector(s);
const app = $("#app");
const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };

// -- toast: a plain confirmation that an action landed. Never used for idle
// chatter — only after a save, delete, copy, export or import.
const toastHost = document.body.appendChild(h(`<div id="toasts"></div>`));
function toast(msg, kind = "") {
  const t = toastHost.appendChild(h(`<div class="toast ${kind}">${esc(msg)}</div>`));
  const kill = () => { t.classList.add("leaving"); setTimeout(() => t.remove(), 200); };
  const timer = setTimeout(kill, kind === "danger" ? 5000 : 2600);
  t.onclick = () => { clearTimeout(timer); kill(); };
}

// The browser can't write to disk on its own — hand a file to the viewer as a
// download they initiate. Used for exports and every generated document.
function downloadText(name, text, type = "text/markdown") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast("Copied to clipboard", "ok"); }
  catch { toast("Clipboard blocked — use Download instead", "warn"); }
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const titleize = (s) => String(s).replace(/_/g, " ").replace(/^./, c => c.toUpperCase());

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

// -- modal sheet --
function modal(title, fields, onSubmit, opts = {}) {
  const body = $("#modal-body");
  $("#modal-title").textContent = title;
  body.innerHTML = "";
  const form = h(`<form></form>`);
  for (const f of fields) {
    if (f.type === "static") { form.append(h(`<div style="margin-top:var(--xxl)">${f.html}</div>`)); continue; }
    form.append(h(`<label>${esc(f.label)}</label>`));
    let el;
    if (f.type === "links") {
      el = h(`<div class="chklist">${(f.options || []).map(o =>
        `<label class="chk"><input type="checkbox" name="${esc(f.name)}" value="${o.id}"${(f.value || []).includes(o.id) ? " checked" : ""}>` +
        `<span>${esc(o.label)}${o.done ? ` <span class="muted">· done</span>` : ""}</span></label>`).join("")
        || `<span class="muted">Nothing to choose from yet.</span>`}</div>`);
    } else if (f.type === "textarea") el = h(`<textarea name="${f.name}"${f.rows ? ` rows="${f.rows}"` : ""}></textarea>`);
    else if (f.type === "select") {
      const opts2 = f.options.map(o => (typeof o === "object" ? o : { value: o, label: titleize(o) }));
      el = h(`<select name="${f.name}">${opts2.map(o => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</select>`);
    }
    else {
      // Any date-shaped field gets the native picker — no more hand-typing
      // YYYY-MM-DD. Stored values are already in that format.
      const isDate = f.type === "date" || /(_date|_on)$/.test(f.name) || f.name === "last_run";
      const type = isDate ? "date" : (f.type || "text");
      el = h(`<input name="${f.name}" type="${type}"${f.placeholder ? ` placeholder="${esc(f.placeholder)}"` : ""}>`);
    }
    if (f.type !== "links" && f.value != null) el.value = f.value;
    form.append(el);
    if (f.hint) form.append(h(`<div class="muted caption" style="margin-top:var(--xxs)">${esc(f.hint)}</div>`));
  }
  const err = h(`<div class="err" hidden></div>`);
  const actions = h(`<div class="row between" style="margin-top:var(--huge)"><div class="row"><button class="primary" type="submit">Save</button><button type="button" class="ghost" id="modal-cancel">Cancel</button></div></div>`);
  if (opts.extra) {
    if (opts.onExtra) opts.extra.onclick = opts.onExtra;
    actions.append(opts.extra);
  }
  form.append(err, actions);
  form.addEventListener("input", () => { form.dataset.dirty = "1"; }, { once: true });
  form.onsubmit = async (e) => {
    e.preventDefault();
    const submitBtn = actions.querySelector('button[type="submit"]');
    if (submitBtn) submitBtn.disabled = true;
    const data = Object.fromEntries(new FormData(form).entries());
    for (const f of fields) if (f.type === "links")
      data[f.name] = [...form.querySelectorAll(`[name="${f.name}"]:checked`)].map(el2 => Number(el2.value));
    try { await onSubmit(data); closeModal(true); }
    catch (ex) {
      err.textContent = ex.message; err.hidden = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  };
  body.append(form);
  $("#modal").hidden = false;
  $("#modal-cancel").onclick = () => closeModal();
  setTimeout(() => body.querySelector("input,select,textarea")?.focus(), 30);
}
function closeModal(force) {
  const form = $("#modal-body form");
  if (!force && form?.dataset.dirty && !confirm("Discard unsaved changes?")) return;
  $("#modal").hidden = true;
}
$("#modal-x").onclick = () => closeModal();
$("#modal").onclick = (e) => { if (e.target.id === "modal") closeModal(); };
$("#home").onclick = () => { location.hash = "#/"; };

// -- keyboard ------------------------------------------------------------- //
// Omarchy is keyboard-native, so this is too, and it borrows the shell's own
// bindings (Ui/PanelKeyCatcher.qml): hjkl + arrows, Enter/Space to activate,
// Tab/Shift-Tab between sections, Escape to dismiss. The shell's `hover-cursor`
// token is documented as "mouse hover AND the panel keyboard cursor", so the
// keyboard cursor is drawn with exactly the hover treatment — one state, two
// ways of reaching it.
const kb = { items: [], i: -1, activate: null, tabs: [], onTab: null, onNew: null };

function setCursor(items, activate) {
  kb.items = items || [];
  kb.activate = activate || null;
  kb.i = kb.items.length ? Math.min(kb.i < 0 ? 0 : kb.i, kb.items.length - 1) : -1;
  paintCursor();
}
function paintCursor() {
  kb.items.forEach((el, n) => el.classList.toggle("kb", n === kb.i));
  const el = kb.items[kb.i];
  if (!el) return;
  el.scrollIntoView({ block: "nearest" });
  // where the cursor is a real link, focus follows it — a screen reader hears
  // where the cursor went, and Enter is the link's own activation
  if (el.matches("a[href]") && $("#modal").hidden) el.focus({ preventScroll: true });
}
function moveCursor(d) {
  if (!kb.items.length) return;
  kb.i = (kb.i + d + kb.items.length) % kb.items.length;
  paintCursor();
}

const HELP = [
  ["j / ↓", "next row"], ["k / ↑", "previous row"],
  ["g / G", "first / last row"],
  ["Enter · Space", "open the row"], ["n", "new item here"],
  ["l / → · Tab", "next tab"], ["h / ← · Shift-Tab", "previous tab"],
  ["1 – 9", "jump to a tab"], ["/", "search this list"],
  [": · Ctrl-K", "the menu: go anywhere, do anything"],
  ["i · o · p", "inbox · overview · projects"],
  ["1 – 9 (inbox)", "answer with that option"], ["a · x (inbox)", "type an answer · drop it"],
  ["Escape", "clear search · close · back to projects"], ["?", "this help"],
];
function toggleHelp() {
  if ($("#kbhelp")) { $("#kbhelp").remove(); return; }
  const box = h(`<div class="modal-wrap" id="kbhelp"><div class="modal" style="max-width:420px">
    <div class="modal-head"><span>Keyboard</span><button class="x">×</button></div>
    <div class="modal-body"><table class="list"><tbody>${HELP.map(([k, d]) =>
      `<tr><td class="mono" style="white-space:nowrap">${esc(k)}</td><td>${esc(d)}</td></tr>`).join("")}</tbody></table></div>
  </div></div>`);
  box.onclick = (e) => { if (e.target === box || e.target.classList.contains("x")) box.remove(); };
  document.body.append(box);
}

// Ctrl-K opens the menu from anywhere, even mid-typing in a field that keeps
// its keys to itself, so it listens in the capture phase, before they do.
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "k" || e.key === "K") && !$("#pal")) {
    e.preventDefault(); e.stopPropagation(); openPalette();
  }
}, true);

addEventListener("keydown", (e) => {
  if ($("#pal")) return;                     // the menu handles its own keys
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
  if (e.key === "Escape") {
    if ($("#kbhelp")) return $("#kbhelp").remove();
    if (!$("#modal").hidden) return closeModal();
    if (typing) return document.activeElement.blur();
    if (location.hash && location.hash !== "#/") location.hash = "#/";
    return;
  }
  if (typing || !$("#modal").hidden || e.ctrlKey || e.metaKey || e.altKey) return;

  const k = e.key;
  if (k === "?") { e.preventDefault(); return toggleHelp(); }
  if ($("#kbhelp")) return;
  if (k === "j" || k === "ArrowDown") { e.preventDefault(); return moveCursor(1); }
  if (k === "k" || k === "ArrowUp") { e.preventDefault(); return moveCursor(-1); }
  if (k === "g") { kb.i = 0; return paintCursor(); }
  if (k === "G") { kb.i = kb.items.length - 1; return paintCursor(); }
  if (k === "Enter" || k === " ") {
    if (kb.activate && kb.items[kb.i]) { e.preventDefault(); kb.activate(kb.i, kb.items[kb.i]); }
    return;
  }
  if (kb.onKey && kb.onKey(k, e)) { e.preventDefault(); return; }
  if (k === ":") { e.preventDefault(); return openPalette(); }
  if (k === "i") { e.preventDefault(); location.hash = "#/inbox"; return; }
  if (k === "o") { e.preventDefault(); location.hash = "#/overview"; return; }
  if (k === "p") { e.preventDefault(); location.hash = "#/"; return; }
  if (k === "n" && kb.onNew) { e.preventDefault(); return kb.onNew(); }
  if (k === "/" && kb.onSearch) { e.preventDefault(); return kb.onSearch(); }
  if (kb.onTab && (k === "l" || k === "ArrowRight" || (k === "Tab" && !e.shiftKey))) {
    e.preventDefault(); return kb.onTab(1);
  }
  if (kb.onTab && (k === "h" || k === "ArrowLeft" || (k === "Tab" && e.shiftKey))) {
    e.preventDefault(); return kb.onTab(-1);
  }
  if (kb.onTabIndex && /^[1-9]$/.test(k)) { e.preventDefault(); return kb.onTabIndex(+k - 1); }
}, false);

// -- vocabularies --------------------------------------------------------- //
const STATUSES = ["discovery", "active", "on_hold", "delivered", "closed"];
const MOSCOW = ["must", "should", "could", "wont"];
const REQ_KINDS = ["functional", "nonfunctional", "business", "transition", "constraint"];
const REQ_STATUS = ["proposed", "approved", "in_progress", "delivered", "verified", "rejected", "deferred"];
const STORY_STATUS = ["backlog", "ready", "in_progress", "review", "done"];
const TEST_STATUS = ["draft", "ready", "passed", "failed", "blocked"];
const RAID_KINDS = ["risk", "assumption", "issue", "decision"];
const RAID_STATUS = ["open", "mitigating", "closed", "accepted", "decided"];
const LEVELS = ["low", "medium", "high"];
const ACTION_STATUS = ["open", "done", "dropped"];
const MS_STATUS = ["planned", "at_risk", "hit", "missed"];
const TASK_STATUS = ["todo", "doing", "blocked", "done"];

const pill = (v) => `<span class="pill">${esc(titleize(v))}</span>`;

// -- ASCII ---------------------------------------------------------------- //
// Omarchy's graphics are block characters, so the small things are too: a
// status wears a density glyph (the same ramp the dashboard's dithers use:
// full = done, dense = moving, medium = stuck, light = not begun), and a
// proportion is a row of blocks. The glyphs are decoration: the word is always
// beside them, and they are hidden from screen readers.
const ST_GLYPH = {
  "\u2588": ["done", "passed", "verified", "delivered", "hit", "closed", "decided", "accepted"],
  "\u2593": ["doing", "in_progress", "active", "review", "mitigating", "approved", "ready"],
  "\u2592": ["blocked", "failed", "missed", "at_risk", "on_hold", "open"],
  "\u2591": ["todo", "backlog", "proposed", "draft", "planned", "discovery"],
  "\u00b7": ["rejected", "deferred", "dropped", "wont"],
};
const stGlyph = (v) => { for (const g in ST_GLYPH) if (ST_GLYPH[g].includes(v)) return g; return "\u2591"; };
const st = (v, tone) => `<span class="st${tone ? " st-" + tone : ""}"><span class="st-g" aria-hidden="true">${stGlyph(v)}</span>${esc(titleize(v || "no status"))}</span>`;
const asciiMeter = (pct, cells = 20) => {
  const n = Math.max(0, Math.min(cells, Math.round(cells * (pct || 0) / 100)));
  return `<span class="meter" aria-hidden="true"><span class="on">${"\u2588".repeat(n)}</span>${"\u2591".repeat(cells - n)}</span>`;
};

// -- module declarations -------------------------------------------------- //
// endpoint : REST collection
// columns  : what the table shows
// fields   : the add/edit sheet, given the row and a context of related rows
// filters  : optional chip groups
// needs    : other collections to load first (for pickers)
const MODULES = {
  requirements: {
    label: "Requirements", endpoint: "requirements", noun: "requirement",
    needs: ["stakeholders"],
    filters: [["priority", MOSCOW], ["status", ["proposed", "approved", "in_progress", "verified"]]],
    columns: [
      { k: "code", label: "ID", cls: "mono" },
      { k: "priority", label: "Priority", render: r => pill(r.priority), edit: MOSCOW },
      { k: "kind", label: "Type" },
      { k: "status", label: "Status", render: r => st(r.status), edit: REQ_STATUS },
      { k: "title", label: "Requirement" },
      { k: "source_id", label: "Raised by", cls: "muted", render: (r, c) => esc((c.stakeholders.find(s => s.id === r.source_id) || {}).name || "—") },
    ],
    fields: (r, c) => [
      { name: "title", label: "Requirement (one line)", value: r.title || "" },
      { name: "priority", label: "Priority (MoSCoW)", type: "select", options: MOSCOW, value: r.priority || "should" },
      { name: "kind", label: "Type", type: "select", options: REQ_KINDS, value: r.kind || "functional" },
      { name: "status", label: "Status", type: "select", options: REQ_STATUS, value: r.status || "proposed" },
      { name: "detail", label: "Detail", type: "textarea", value: r.detail || "" },
      { name: "rationale", label: "Rationale / why", type: "textarea", value: r.rationale || "" },
      { name: "acceptance", label: "Acceptance criteria", type: "textarea", rows: 4, value: r.acceptance || "", hint: "Given / When / Then, or a checklist." },
      { name: "source_id", label: "Raised by", type: "select", value: r.source_id != null ? String(r.source_id) : "",
        options: [{ value: "", label: "— none —" }, ...c.stakeholders.map(s => ({ value: String(s.id), label: s.name }))] },
    ],
    clean: d => { if (d.source_id === "") d.source_id = null; return d; },
  },

  stories: {
    label: "Stories", endpoint: "stories", noun: "story",
    filters: [["status", STORY_STATUS]],
    columns: [
      { k: "code", label: "ID", cls: "mono" },
      { k: "epic", label: "Epic", cls: "muted" },
      { k: "i_want", label: "Story", render: r => r.as_a ? `As ${esc(r.as_a)}, I want ${esc(r.i_want)}` : esc(r.i_want || "—") },
      { k: "points", label: "Pts", render: r => esc(r.points ?? "—") },
      { k: "status", label: "Status", render: r => st(r.status), edit: STORY_STATUS },
    ],
    fields: (r) => [
      { name: "as_a", label: "As a…", value: r.as_a || "", placeholder: "returning customer" },
      { name: "i_want", label: "I want…", value: r.i_want || "" },
      { name: "so_that", label: "So that…", type: "textarea", value: r.so_that || "" },
      { name: "epic", label: "Epic", value: r.epic || "" },
      { name: "points", label: "Points", type: "number", value: r.points ?? "" },
      { name: "status", label: "Status", type: "select", options: STORY_STATUS, value: r.status || "backlog" },
    ],
    clean: d => { d.points = d.points === "" ? null : Number(d.points); return d; },
  },

  test_cases: {
    label: "Tests", endpoint: "test_cases", noun: "test case",
    filters: [["status", TEST_STATUS]],
    columns: [
      { k: "code", label: "ID", cls: "mono" },
      { k: "title", label: "Test case" },
      { k: "status", label: "Status", render: r => st(r.status), edit: TEST_STATUS },
      { k: "last_run", label: "Last run", cls: "muted", render: r => esc(r.last_run || "—") },
    ],
    fields: (r) => [
      { name: "title", label: "Test case", value: r.title || "" },
      { name: "steps", label: "Steps", type: "textarea", rows: 4, value: r.steps || "" },
      { name: "expected", label: "Expected result", type: "textarea", value: r.expected || "" },
      { name: "status", label: "Status", type: "select", options: TEST_STATUS, value: r.status || "draft" },
      { name: "last_run", label: "Last run", value: r.last_run || "" },
    ],
  },

  raid: {
    label: "RAID", endpoint: "raid", noun: "RAID item",
    filters: [["kind", RAID_KINDS], ["status", RAID_STATUS], ["impact", LEVELS]],
    columns: [
      { k: "code", label: "ID", cls: "mono" },
      { k: "kind", label: "Kind", render: r => pill(r.kind) },
      { k: "summary", label: "Item" },
      { k: "impact", label: "Impact", render: r => esc(r.impact ? titleize(r.impact) : "—"), edit: ["", ...LEVELS] },
      { k: "status", label: "Status", render: r => st(r.status), edit: RAID_STATUS },
      { k: "owner", label: "Owner", cls: "muted", render: r => esc(r.owner || "—") },
    ],
    fields: (r) => [
      { name: "kind", label: "Kind", type: "select", options: RAID_KINDS, value: r.kind || "risk" },
      { name: "summary", label: "Summary (one line)", value: r.summary || "" },
      { name: "detail", label: "Detail", type: "textarea", value: r.detail || "" },
      { name: "probability", label: "Probability (risks)", type: "select", options: ["", ...LEVELS], value: r.probability || "" },
      { name: "impact", label: "Impact", type: "select", options: ["", ...LEVELS], value: r.impact || "" },
      { name: "status", label: "Status", type: "select", options: RAID_STATUS, value: r.status || "open" },
      { name: "response", label: "Mitigation / resolution / outcome", type: "textarea", value: r.response || "" },
      { name: "owner", label: "Owner", value: r.owner || "" },
      { name: "due_date", label: "Due", value: r.due_date || "" },
    ],
  },

  stakeholders: {
    label: "Stakeholders", endpoint: "stakeholders", noun: "stakeholder",
    filters: [["influence", LEVELS], ["interest", LEVELS]],
    columns: [
      { k: "name", label: "Name" },
      { k: "role", label: "Role", render: r => esc(r.role || "—") },
      { k: "org", label: "Org", cls: "muted", render: r => esc(r.org || "—") },
      { k: "influence", label: "Influence", render: r => pill(r.influence), edit: LEVELS },
      { k: "interest", label: "Interest", render: r => pill(r.interest), edit: LEVELS },
      { k: "raci", label: "RACI", cls: "mono", render: r => esc(r.raci || "—") },
    ],
    fields: (r) => [
      { name: "name", label: "Name", value: r.name || "" },
      { name: "role", label: "Role", value: r.role || "" },
      { name: "org", label: "Organisation", value: r.org || "" },
      { name: "influence", label: "Influence", type: "select", options: LEVELS, value: r.influence || "medium" },
      { name: "interest", label: "Interest", type: "select", options: LEVELS, value: r.interest || "medium" },
      { name: "raci", label: "RACI", value: r.raci || "", hint: "R responsible · A accountable · C consulted · I informed" },
      { name: "contact", label: "Contact", value: r.contact || "" },
      { name: "notes", label: "Notes", type: "textarea", value: r.notes || "" },
    ],
  },

  meetings: {
    label: "Meetings", endpoint: "meetings", noun: "meeting",
    columns: [
      { k: "met_on", label: "Date", cls: "mono" },
      { k: "title", label: "Meeting", render: r => esc(r.title || "—") },
      { k: "attendees", label: "Attendees", cls: "muted", render: r => esc(r.attendees || "—") },
    ],
    fields: (r) => [
      { name: "met_on", label: "Date", value: r.met_on || new Date().toISOString().slice(0, 10) },
      { name: "title", label: "Title", value: r.title || "" },
      { name: "attendees", label: "Attendees", value: r.attendees || "" },
      { name: "notes_md", label: "Notes", type: "textarea", rows: 8, value: r.notes_md || "",
        hint: "Lines beginning ACTION: become tracked action items when you save." },
    ],
  },

  milestones: {
    label: "Milestones", endpoint: "milestones", noun: "milestone",
    filters: [["status", MS_STATUS]],
    columns: [
      { k: "name", label: "Milestone" },
      { k: "due_date", label: "Due", cls: "mono", render: r => esc(r.due_date || "—") },
      { k: "status", label: "Status", render: r => r.status === "at_risk"
          ? st("at_risk", "warn") : st(r.status), edit: MS_STATUS },
    ],
    fields: (r) => [
      { name: "name", label: "Milestone", value: r.name || "" },
      { name: "due_date", label: "Due", value: r.due_date || "" },
      { name: "status", label: "Status", type: "select", options: MS_STATUS, value: r.status || "planned" },
    ],
  },

  tasks: {
    label: "Tasks", endpoint: "tasks", noun: "task",
    needs: ["milestones", "links"],
    filters: [["status", TASK_STATUS]],
    columns: [
      { k: "title", label: "Task" },
      { k: "assignee", label: "Assignee", cls: "muted", render: r => esc(r.assignee || "unassigned") },
      { k: "milestone_id", label: "Milestone", cls: "muted",
        render: (r, c) => esc((c.milestones.find(m => m.id === r.milestone_id) || {}).name || "—") },
      { k: "due_date", label: "Due", cls: "mono", render: r => esc(r.due_date || "—") },
      { k: "status", label: "Status", render: r => r.status === "blocked"
          ? st("blocked", "warn") : st(r.status), edit: TASK_STATUS },
    ],
    fields: (r, c) => {
      const deps = (c.links || []).filter(l => l.from_type === "task" && l.from_id === r.id
        && l.to_type === "task" && l.relation === "depends_on").map(l => l.to_id);
      return [
      { name: "title", label: "Task", value: r.title || "" },
      { name: "assignee", label: "Assignee", value: r.assignee || "" },
      { name: "milestone_id", label: "Milestone", type: "select",
        value: r.milestone_id != null ? String(r.milestone_id) : "",
        options: [{ value: "", label: "— none —" }, ...c.milestones.map(m => ({ value: String(m.id), label: m.name }))] },
      { name: "start_date", label: "Start", value: r.start_date || "",
        hint: "With a start and a due date the task draws as a bar on the timeline." },
      { name: "due_date", label: "Due", value: r.due_date || "" },
      { name: "status", label: "Status", type: "select", options: TASK_STATUS, value: r.status || "todo" },
      { name: "depends_on", type: "links", label: "Depends on", value: deps,
        options: (c.tasks || []).filter(t => t.id !== r.id).map(t => ({
          id: t.id, label: t.title || `task #${t.id}`, done: t.status === "done" })),
        hint: "This task can't start until each dependency finishes — they draw as arrows on the timeline, and the longest chain is the critical path." },
      ];
    },
    clean: d => { d.milestone_id = d.milestone_id === "" ? null : Number(d.milestone_id); return d; },
  },

  actions: {
    label: "Actions", endpoint: "action_items", noun: "action",
    filters: [["status", ACTION_STATUS]],
    columns: [
      { k: "description", label: "Action" },
      { k: "owner", label: "Owner", render: r => esc(r.owner || "unassigned") },
      { k: "due_date", label: "Due", cls: "mono", render: r => esc(r.due_date || "—") },
      { k: "status", label: "Status", render: r => st(r.status), edit: ACTION_STATUS },
    ],
    fields: (r) => [
      { name: "description", label: "Action", value: r.description || "" },
      { name: "owner", label: "Owner", value: r.owner || "" },
      { name: "due_date", label: "Due", value: r.due_date || "" },
      { name: "status", label: "Status", type: "select", options: ACTION_STATUS, value: r.status || "open" },
    ],
  },
};

const DOCS = [
  ["charter", "Charter"], ["register", "Requirements register"],
  ["traceability", "Traceability matrix"], ["raid_log", "RAID log"],
  ["stakeholder_register", "Stakeholder register"], ["status", "Status report"],
  ["brd", "BRD"],
];

const TABS = ["dashboard", "requirements", "stories", "test_cases", "trace",
              "raid", "plan", "stakeholders", "meetings", "actions", "activity", "docs"];
const TAB_LABEL = { test_cases: "Tests", trace: "Traceability", docs: "Docs", plan: "Plan", raid: "RAID" };

// -- projects list -------------------------------------------------------- //
let space = "";

async function viewProjects() {
  const [list, spaces] = await Promise.all([api("GET", "/api/projects"), api("GET", "/api/spaces")]);
  app.innerHTML = "";
  app.append(h(`<div class="row between"><h1>Projects</h1><div class="row"><button id="inb">Inbox</button><button id="ov">Overview</button><button id="imp">Import</button><button class="primary" id="np">New project</button></div></div>`));
  $("#ov").onclick = () => { location.hash = "#/overview"; };
  $("#inb").onclick = () => { location.hash = "#/inbox"; };
  api("GET", "/api/badge").then(b => { if (b.asks) $("#inb").textContent = `Inbox (${b.asks})`; }).catch(() => {});

  const impFile = h(`<input type="file" accept=".json,application/json" hidden>`);
  app.append(impFile);
  $("#imp").onclick = () => impFile.click();
  impFile.onchange = async () => {
    const file = impFile.files[0];
    if (!file) return;
    try {
      const bundle = JSON.parse(await file.text());
      const res = await api("POST", "/api/projects/import", bundle);
      toast(`Imported "${res.imported.name}"`, "ok");
      location.hash = `#/p/${res.imported.id}`;
    } catch (ex) {
      toast("Import failed: " + (ex.message || "not a valid export"), "danger");
    } finally { impFile.value = ""; }
  };

  if (spaces.length > 1 || (spaces[0] && !spaces[0].private)) {
    const bar = h(`<div class="row" style="margin:var(--xxl) 0 var(--lg)"></div>`);
    const chip = (key, label, sub) => {
      const on = space === key;
      const b = h(`<button class="pill"${on ? ' style="border-color:var(--accent);color:var(--text)"' : ""}>${esc(label)}${sub != null ? ` <span class="muted">${sub}</span>` : ""}</button>`);
      b.onclick = () => { space = key; viewProjects(); };
      return b;
    };
    bar.append(chip("", "all", list.length));
    for (const s of spaces) bar.append(chip(s.key, s.private ? `${s.key} · private` : s.key, s.projects));
    app.append(bar);
    const cur = spaces.find(s => s.key === space);
    if (cur && !cur.private) {
      app.append(h(`<div class="row between" style="margin-bottom:var(--xxl)"><span class="muted caption">shared space — the group can pull this digest</span><button class="ghost" id="dg">View shared digest</button></div>`));
      $("#dg").onclick = () => { location.hash = `#/s/${space}`; };
    }
  }

  $("#np").onclick = () => modal("New project", [
    { name: "name", label: "Name" },
    { name: "summary", label: "One-line summary" },
    { name: "space", label: "Space", type: "select",
      options: [...new Set(["personal", ...spaces.map(s => s.key)])], value: space || "personal",
      hint: "personal stays on this machine; any other space has a digest the group can read." },
  ], async (d) => { const p = await api("POST", "/api/projects", d); toast(`Project "${p.name}" created`, "ok"); location.hash = `#/p/${p.id}`; });

  const shown = space ? list.filter(p => p.space === space) : list;
  if (!shown.length) { app.append(h(`<div class="empty">No projects here yet.</div>`)); return; }
  const cards = h(`<div class="cards"></div>`);
  let prog = {};
  try { for (const r of (await api("GET", "/api/overview")).projects) prog[r.id] = r; } catch {}
  for (const p of shown) {
    const g = prog[p.id]?.progress;
    const meter = g && g.basis
      ? `<div class="card-meter">${asciiMeter(g.percent, 16)} <strong>${g.percent}%</strong> <span class="muted">${g.done}/${g.total} ${esc(g.basis)}</span></div>`
      : `<div class="card-meter">${asciiMeter(0, 16)} <span class="muted">nothing tracked</span></div>`;
    const badge = p.space && p.space !== "personal" ? `<span class="pill" style="border-color:var(--accent)">${esc(p.space)}</span>` : "";
    const c = h(`<div class="card"><h3>${esc(p.name)}</h3><div class="sub">${esc(p.summary || "—")}</div>${meter}<div class="row" style="margin-top:var(--xl)"><span class="pill ${esc(p.status)}"><span aria-hidden="true">${stGlyph(p.status)} </span>${esc(p.status)}</span>${badge}<span class="mono">${esc(p.key)}</span></div></div>`);
    c.onclick = () => { location.hash = `#/p/${p.id}`; };
    cards.append(c);
  }
  app.append(cards);
  setCursor([...cards.children], (i) => { location.hash = `#/p/${shown[i].id}`; });
  kb.onNew = () => $("#np").click();
}

async function viewSpaceDigest(key) {
  const d = await api("GET", `/api/spaces/${key}/digest`);
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / ${esc(key)} digest</div>`));
  app.append(h(`<div class="row between" style="margin-bottom:var(--xxl)"><h1>${esc(key)} — shared digest</h1><div class="row"><button class="ghost" id="copy">Copy Markdown</button><button class="ghost" id="dl">Download .md</button></div></div>`));
  app.append(h(`<div class="muted caption" style="margin-bottom:var(--xxl)">This is exactly what the group sees. Personal projects are never included.</div>`));
  const box = h(`<div class="doc"></div>`); box.innerHTML = md(d.body_md);
  app.append(box);
  $("#copy").onclick = () => copyText(d.body_md);
  $("#dl").onclick = () => downloadText(`${key}-digest.md`, d.body_md);
}

// -- one project ---------------------------------------------------------- //
async function viewProject(id, tab, arg) {
  tab = TABS.includes(tab) ? tab : "dashboard";   // "overview" was this tab's old name
  const s = await api("GET", `/api/projects/${id}/summary`);
  const p = s.project, c = s.counts;
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / ${esc(p.name)}</div>`));
  app.append(h(`<div class="row between"><h1>${esc(p.name)} <span class="pill ${esc(p.status)}"><span aria-hidden="true">${stGlyph(p.status)} </span>${esc(p.status)}</span></h1><div class="row"><button id="export">Export</button><button id="edit">Edit charter</button></div></div>`));
  if (p.summary) app.append(h(`<div class="muted">${esc(p.summary)}</div>`));

  const tabs = h(`<div class="tabs">${TABS.map(t => `<button data-t="${t}" class="${t === tab ? "on" : ""}">${TAB_LABEL[t] || titleize(t)}</button>`).join("")}</div>`);
  tabs.querySelectorAll("button").forEach(b => b.onclick = () => { location.hash = `#/p/${id}/${b.dataset.t}`; });
  app.append(tabs);
  const go = (n) => { location.hash = `#/p/${id}/${TABS[(n + TABS.length) % TABS.length]}`; };
  kb.onTab = (d) => go(TABS.indexOf(tab) + d);
  kb.onTabIndex = (n) => { if (n < TABS.length) go(n); };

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
    { name: "start_date", label: "Start date", type: "date", value: p.start_date || "" },
    { name: "target_date", label: "Target date", type: "date", value: p.target_date || "" },
  ], async (d) => { await api("PATCH", `/api/projects/${id}`, d); toast("Charter saved", "ok"); route(); }, {
    extra: h(`<button type="button" class="danger">Delete project</button>`),
    onExtra: async () => {
      const typed = prompt(`This deletes "${p.name}" and everything in it — requirements, tasks, RAID, the lot. This cannot be undone.\n\nType the project name to confirm:`);
      if (typed == null) return;
      if (typed.trim() !== p.name) { toast("Name didn't match — not deleted", "warn"); return; }
      await api("DELETE", `/api/projects/${id}`);
      closeModal(true); toast(`Deleted "${p.name}"`); location.hash = "#/";
    },
  });

  // A tool that holds your data owes you a door out.
  $("#export").onclick = async () => {
    const bundle = await api("GET", `/api/projects/${id}/export`);
    downloadText(`${p.key}.omabench.json`, JSON.stringify(bundle, null, 2), "application/json");
    toast("Exported " + p.key + ".omabench.json", "ok");
  };

  const panel = h(`<div></div>`);
  app.append(panel);

  if (tab === "dashboard") return renderDashboard(panel, id, c);
  if (tab === "trace") return renderTrace(panel, id);
  if (tab === "plan") return renderPlan(panel, id);
  if (tab === "activity") return renderActivity(panel, id);
  if (tab === "docs") return renderDocs(panel, id, arg);
  return renderModule(panel, id, tab);
}

// The counts the summary endpoint has always returned. The dashboard replaced
// this as the first tab; it remains as what is drawn when the page is newer
// than the server behind it (static files are read fresh on every request, the
// Python is not — so an upgrade leaves that gap until the server restarts).
function renderCounts(panel, id, c) {
  const keys = [["requirements", "requirements"], ["requirements_open", "open reqs"],
    ["stories", "stories"], ["risks_open", "open risks"], ["issues_open", "open issues"],
    ["stakeholders", "stakeholders"], ["actions_open", "open actions"], ["milestones", "milestones"]];
  const stats = h(`<div class="stats">${keys.map(([k, lbl]) => `<div class="stat" data-go="${k}"><div class="n">${c[k] ?? 0}</div><div class="k">${lbl}</div></div>`).join("")}</div>`);
  const go = { requirements: "requirements", requirements_open: "requirements", stories: "stories",
    risks_open: "raid", issues_open: "raid", stakeholders: "stakeholders", actions_open: "actions",
    milestones: "plan" };
  stats.querySelectorAll(".stat").forEach(el => {
    const t = go[el.dataset.go];
    if (t) { el.style.cursor = "pointer"; el.onclick = () => { location.hash = `#/p/${id}/${t}`; }; }
  });
  panel.append(stats);
  panel.append(h(`<p class="muted caption" style="margin-top:var(--huge)">Everything generated — charter, register, traceability matrix, RAID log, BRD — is under Docs, built from these rows.</p>`));
}

// -- dashboard ------------------------------------------------------------- //
// Where the project stands, on one screen. Every figure is a count of rows the
// other tabs own, counted by the stored status, and every figure is a link to
// the list it was counted from — so the dashboard can be checked, not trusted.
//
// Nothing here means something by colour alone. A status is drawn as a *tone*:
// a colour AND a texture, always beside its name and its count. The textures
// are SVG patterns rather than CSS backgrounds because browsers drop
// backgrounds when printing, and a printed dashboard has to keep its charts.
const DX_TONES = {
  good:    "solid",      // done · passed · hit · traced
  active:  "hatch",      // in progress
  warn:    "dots",       // at risk · partly · medium impact
  soon:    "hatch",      // due soon
  blocked: "cross",      // blocked
  bad:     "solid",      // failed · missed · high impact
  late:    "hatch",      // overdue
  idle:    "none",       // not started · not run · planned (an outline, no fill)
  aside:   "solid",      // set aside · low impact
  other:   "lines",      // a status this version does not know
};
// Ordered dithers on a 2px pixel grid: no rotation, no curves, so they stay
// crisp at any zoom and read as pixel art. Density tells the states apart even
// when a monochrome theme gives every state the same ink.
const DX_DEFS = `<svg class="dx-defs" width="0" height="0" aria-hidden="true" focusable="false"><defs>
  <pattern id="dx-pat-active" width="8" height="8" patternUnits="userSpaceOnUse" shape-rendering="crispEdges"><g class="dx-ink-active"><rect x="0" y="6" width="2" height="2"/><rect x="2" y="4" width="2" height="2"/><rect x="4" y="2" width="2" height="2"/><rect x="6" y="0" width="2" height="2"/></g></pattern>
  <pattern id="dx-pat-warn" width="4" height="4" patternUnits="userSpaceOnUse" shape-rendering="crispEdges"><rect class="dx-ink-warn" width="2" height="2"/></pattern>
  <pattern id="dx-pat-soon" width="8" height="8" patternUnits="userSpaceOnUse" shape-rendering="crispEdges"><g class="dx-ink-soon"><rect x="0" y="0" width="2" height="2"/><rect x="2" y="2" width="2" height="2"/><rect x="4" y="4" width="2" height="2"/><rect x="6" y="6" width="2" height="2"/></g></pattern>
  <pattern id="dx-pat-late" width="4" height="4" patternUnits="userSpaceOnUse" shape-rendering="crispEdges"><g class="dx-ink-late"><rect width="2" height="2"/><rect x="2" y="2" width="2" height="2"/></g></pattern>
  <pattern id="dx-pat-blocked" width="4" height="4" patternUnits="userSpaceOnUse" shape-rendering="crispEdges"><g class="dx-ink-blocked"><rect width="4" height="2"/><rect width="2" height="4"/></g></pattern>
  <pattern id="dx-pat-other" width="2" height="6" patternUnits="userSpaceOnUse" shape-rendering="crispEdges"><rect class="dx-ink-other" width="2" height="2"/></pattern>
</defs></svg>`;
const dxFill = (tone) => {
  const kind = DX_TONES[tone] || "lines";
  if (kind === "none") return "";
  return kind === "solid"
    ? `<svg aria-hidden="true" focusable="false"><rect class="dx-ink-${tone}" width="100%" height="100%"/></svg>`
    : `<svg aria-hidden="true" focusable="false"><rect width="100%" height="100%" fill="url(#dx-pat-${DX_TONES[tone] ? tone : "other"})"/></svg>`;
};
const dxSwatch = (tone) => `<span class="dx-sw t-${tone}">${dxFill(tone)}</span>`;

const BUCKET_TONE = { done: "good", in_progress: "active", blocked: "blocked", not_started: "idle", set_aside: "aside", other: "other" };
const BUCKET_LABEL = { done: "Done", in_progress: "In progress", blocked: "Blocked", not_started: "Not started", set_aside: "Set aside", other: "Other" };
const OUTCOME_TONE = { pass: "good", partial: "warn", fail: "bad", blocked: "blocked", not_run: "idle", other: "other" };
const OUTCOME_LABEL = { pass: "Passed", partial: "Partly passed", fail: "Failed", blocked: "Blocked", not_run: "Not run", other: "Other" };
const IMPACT_TONE = { high: "bad", medium: "warn", low: "aside", "": "idle" };
const MS_TONE = { hit: "good", missed: "bad", overdue: "late", at_risk: "warn", due_soon: "soon", planned: "idle" };
const MS_LABEL = { hit: "Hit", missed: "Missed", overdue: "Overdue", at_risk: "At risk", due_soon: "Due soon", planned: "Planned" };

const dxName = (s) => (s === "" || s == null ? "No status" : titleize(s));
const dxWhen = (days) => {
  if (days == null) return "no date";
  if (days === 0) return "today";
  const n = Math.abs(days), unit = n === 1 ? "day" : "days";
  return days > 0 ? `in ${n} ${unit}` : `${n} ${unit} late`;
};
const dxPlural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + "s")}`;
// a link into a tab, optionally with that tab's list already filtered
const dxHref = (pid, tab, filters) => {
  const qs = Object.entries(filters || {}).filter(([, v]) => v !== "" && v != null)
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  return `#/p/${pid}/${tab}${qs ? "?" + qs : ""}`;
};
const dxLink = (...a) => esc(dxHref(...a));        // the same, ready for an attribute

// One whole split into parts. `parts`: [{ tone, count, label, href }].
// `of` is the scale the bar is drawn against (default: its own total), so
// several bars can share one scale and be compared by length.
function dxBar(parts, label, of) {
  const live = parts.filter(p => p.count > 0);
  const total = live.reduce((n, p) => n + p.count, 0);
  if (!total) return `<div class="dx-bar dx-bar-empty" role="img" aria-label="${esc(label)}: nothing yet"></div>`;
  const said = live.map(p => `${p.label} ${p.count}`).join(", ");
  const segs = live.map(p => {
    const tip = `${p.label}: ${p.count} of ${total} (${Math.round(100 * p.count / total)}%)`;
    const body = `<span class="dx-seg t-${p.tone}" title="${esc(tip)}">${dxFill(p.tone)}</span>`;
    return p.href
      ? `<a class="dx-segwrap" style="flex-grow:${p.count}" href="${esc(p.href)}" tabindex="-1" aria-hidden="true">${body}</a>`
      : `<span class="dx-segwrap" style="flex-grow:${p.count}">${body}</span>`;
  }).join("");
  const width = of && of > total ? ` style="width:${(100 * total / of).toFixed(2)}%"` : "";
  return `<div class="dx-bar" role="img" aria-label="${esc(label)}: ${esc(said)}"${width}>${segs}</div>`;
}
// The legend is the chart's table view: every part, named, counted, and linked.
function dxLegend(parts) {
  const live = parts.filter(p => p.count > 0);
  if (!live.length) return "";
  return `<ul class="dx-legend">${live.map(p => {
    const inner = `${dxSwatch(p.tone)}<span class="dx-lname">${esc(p.label)}</span> <span class="dx-n">${p.count}</span>`;
    return `<li>${p.href ? `<a href="${esc(p.href)}">${inner}</a>` : `<span>${inner}</span>`}</li>`;
  }).join("")}</ul>`;
}
// Long lists start short. Screen only — print shows every row.
function dxCap(list, limit, onChange) {
  const kids = [...list.children];
  if (kids.length <= limit) return null;
  const extra = kids.length - limit;
  kids.slice(limit).forEach(k => k.classList.add("dx-extra"));
  list.classList.add("dx-capped");
  const b = h(`<button type="button" class="dx-more" aria-expanded="false">Show ${extra} more</button>`);
  b.onclick = () => {
    const open = list.classList.toggle("dx-open");
    b.setAttribute("aria-expanded", String(open));
    b.textContent = open ? "Show fewer" : `Show ${extra} more`;
    onChange();
  };
  return b;
}

async function renderDashboard(panel, id, counts) {
  let d;
  try { d = await api("GET", `/api/projects/${id}/dashboard`); }
  catch (ex) {
    panel.append(h(`<div class="dx-note">The dashboard could not be loaded (${esc(ex.message)}). If Omabench was just updated, restart the server to pick it up. The counts below are still current.</div>`));
    return renderCounts(panel, id, counts);
  }
  const root = h(`<div class="dash"></div>`);
  root.innerHTML = DX_DEFS;
  panel.append(root);
  // j/k walks every link on the page in reading order; Print goes last so the
  // cursor starts on the first figure rather than on a button
  const recursor = () => {
    const stops = [...root.querySelectorAll("a[href]:not([aria-hidden]), button")].filter(el => el.offsetParent !== null);
    setCursor([...stops.filter(el => !el.matches(".dx-print")), ...stops.filter(el => el.matches(".dx-print"))],
      (i, el) => el.click());
  };

  const p = d.project, head = d.progress.headline, ms = d.milestones, due = d.due;
  const cov = d.coverage, raid = d.raid, tests = d.tests;
  const TAB_OF = { tasks: "plan", requirements: "requirements", stories: "stories" };
  // "open" on this page is every status that is not closed — the link has to
  // ask the list for exactly those statuses, or its count would not match
  const live = (block) => block.by_status.map(e => e.status || "none").join("|");

  // -- as of ---------------------------------------------------------------- //
  const dates = [`As of ${esc(d.today)}`];
  if (p.start_date) dates.push(`started ${esc(p.start_date)}`);
  if (p.target_date) {
    const days = Math.round((parseD(p.target_date) - parseD(d.today)) / DAY);
    dates.push(`target ${esc(p.target_date)}${isNaN(days) ? "" : ` (${dxWhen(days)})`}`);
  }
  const top = h(`<div class="row between dx-top"><div class="dx-asof">${dates.join(" · ")}</div><button type="button" class="ghost dx-print">Print</button></div>`);
  top.querySelector("button").onclick = () => window.print();
  root.append(top);

  // -- headline tiles -------------------------------------------------------- //
  const oldest = due.overdue.length ? -due.overdue[0].days : 0;
  const high = (raid.risks.by_impact.find(e => e.impact === "high") || {}).count || 0;
  const tiles = [
    { n: head.basis ? `${head.percent}%` : "—", pct: head.basis ? head.percent : null, k: "done",
      s: head.basis ? `${head.done} of ${head.total} ${head.basis}` : "nothing tracked yet",
      href: dxHref(id, TAB_OF[head.basis] || "plan") },
    { n: ms.total ? `${ms.counts.hit}/${ms.total}` : "—", k: "milestones hit",
      s: ms.next ? (ms.next.days < 0 ? `next is ${dxWhen(ms.next.days)}` : `next ${dxWhen(ms.next.days)}`)
        : (ms.total ? "none upcoming" : "none set"),
      href: dxHref(id, "plan") },
    { n: due.overdue.length, k: "overdue",
      s: due.overdue.length ? `oldest ${dxPlural(oldest, "day")} late` : "nothing late", jump: "dx-overdue" },
    { n: due.upcoming.length, k: `due in ${due.horizon_days} days`, s: `to ${due.until}`, jump: "dx-upcoming" },
    { n: raid.risks.open, k: "open risks", s: raid.risks.open ? `${high} high impact` : "none open",
      href: dxHref(id, "raid", { "raid.kind": "risk", "raid.status": live(raid.risks) }) },
    { n: raid.issues.open, k: "open issues", s: raid.issues.open ? "not yet closed" : "none open",
      href: dxHref(id, "raid", { "raid.kind": "issue", "raid.status": live(raid.issues) }) },
    { n: cov.total ? `${cov.covered}/${cov.total}` : "—", pct: cov.total ? 100 * cov.covered / cov.total : null, k: "requirements traced",
      s: cov.total ? dxPlural(cov.gaps, "gap") : "none logged", href: dxHref(id, "trace") },
    { n: raid.decisions_pending.length, k: "decisions waiting",
      s: raid.decisions_pending.length ? "not yet decided" : "none waiting", jump: "dx-decisions" },
  ];
  const tileRow = h(`<div class="stats dx-tiles">${tiles.map(t =>
    `<a class="stat dx-tile" href="${esc(t.href || dxHref(id, "dashboard"))}"${t.jump ? ` data-jump="${t.jump}"` : ""}>` +
    `<div class="n">${esc(t.n)}</div>${t.pct == null ? "" : asciiMeter(t.pct, 12)}<div class="k">${esc(t.k)}</div><div class="s">${esc(t.s)}</div></a>`).join("")}</div>`);
  // a tile whose list is further down this page scrolls to it — an in-page
  // anchor would be read by the router as a route
  tileRow.querySelectorAll("[data-jump]").forEach(a => a.onclick = (e) => {
    e.preventDefault();
    const card = root.querySelector("#" + a.dataset.jump);
    card.scrollIntoView({ block: "start", behavior: "auto" });
    card.querySelector("h2").focus({ preventScroll: true });
  });
  root.append(tileRow);

  const grid = h(`<div class="dx-grid"></div>`);
  root.append(grid);
  const card = (title, opts = {}) => {
    const c = h(`<section class="dx-card${opts.wide ? " wide" : ""}"${opts.id ? ` id="${opts.id}"` : ""}>` +
      `<h2 tabindex="-1">${opts.href ? `<a href="${esc(opts.href)}">${esc(title)}</a>` : esc(title)}` +
      `${opts.count != null ? ` <span class="dx-count">${esc(opts.count)}</span>` : ""}</h2></section>`);
    grid.append(c);
    return c;
  };
  const empty = (c, text) => c.append(h(`<p class="dx-empty">${esc(text)}</p>`));

  // -- progress ------------------------------------------------------------- //
  {
    const c = card("Progress", { wide: true });
    const rows = [["tasks", "Tasks"], ["requirements", "Requirements"], ["stories", "Stories"]]
      .filter(([k]) => d.progress[k].total);
    if (!rows.length) empty(c, "No tasks, requirements or stories yet — nothing to measure progress against.");
    for (const [k, label] of rows) {
      const f = d.progress[k], tab = TAB_OF[k];
      const byStatus = f.by_status.filter(e => e.count);
      const parts = Object.keys(BUCKET_TONE).map(b => {
        const mine = byStatus.filter(e => e.bucket === b);
        return { tone: BUCKET_TONE[b], count: f.buckets[b], label: BUCKET_LABEL[b],
          // one status behind the segment: link to exactly that list
          href: dxHref(id, tab, mine.length === 1 ? { [`${k}.status`]: mine[0].status } : {}) };
      });
      const legend = byStatus.map(e => ({ tone: BUCKET_TONE[e.bucket], count: e.count, label: dxName(e.status),
        href: dxHref(id, tab, { [`${k}.status`]: e.status }) }));
      const aside = f.buckets.set_aside ? `, ${f.buckets.set_aside} set aside` : "";
      c.append(h(`<div class="dx-prow">
        <div class="dx-plabel"><a href="${dxLink(id, tab)}">${label}</a></div>
        <div class="dx-pmain">${dxBar(parts, label)}${dxLegend(legend)}</div>
        <div class="dx-pnum"><strong>${f.percent_done}%</strong> done<br><span class="dx-sub">${f.buckets.done} of ${f.active}${aside}</span></div>
      </div>`));
    }
  }

  // -- milestones ------------------------------------------------------------ //
  {
    const c = card("Milestones", { wide: true, href: dxHref(id, "plan"), count: ms.total || null });
    if (!ms.total) empty(c, "No milestones yet. Add them on the Plan tab.");
    else {
      const said = Object.entries(ms.counts).filter(([, n]) => n)
        .map(([s, n]) => ({ tone: MS_TONE[s], count: n, label: MS_LABEL[s],
          href: ["hit", "missed", "at_risk"].includes(s) ? dxHref(id, "plan", { "milestones.status": s }) : dxHref(id, "plan") }));
      c.append(h(dxLegend(said)));

      const dated = ms.items.filter(m => m.due_date);
      const stamps = [...dated.map(m => parseD(m.due_date)), parseD(d.today),
        parseD(p.start_date), parseD(p.target_date)].filter(Boolean);
      let lo = Math.min(...stamps), hi = Math.max(...stamps);
      if (hi - lo < 14 * DAY) hi = lo + 14 * DAY;
      const pad = (hi - lo) * 0.05; lo -= pad; hi += pad;
      const pct = (ms2) => (((ms2 - lo) / (hi - lo)) * 100).toFixed(2);

      const list = h(`<ol class="dx-ms"></ol>`);
      if (dated.length) {
        // month ticks, thinned so the labels never touch
        const ticks = [];
        const d0 = new Date(lo); d0.setUTCDate(1); d0.setUTCHours(0, 0, 0, 0);
        for (let t = d0.getTime(); t <= hi; t = Date.UTC(new Date(t).getUTCFullYear(), new Date(t).getUTCMonth() + 1, 1))
          if (t >= lo) ticks.push(t);
        const step = Math.max(1, Math.ceil(ticks.length / 5));
        const axis = ticks.filter((t, n) => n % step === 0 && pct(t) > 7 && pct(t) < 93).map(t =>
          `<span class="dx-tick" style="left:${pct(t)}%">${new Date(t).toLocaleDateString("en", { month: "short", timeZone: "UTC" })} ${new Date(t).getUTCFullYear()}</span>`).join("");
        list.append(h(`<li class="dx-ms-row dx-axis" aria-hidden="true"><span></span><span></span><span></span><span class="dx-track">${axis}</span></li>`));
      }
      for (const m of ms.items) {
        const tone = MS_TONE[m.state] || "idle";
        const when = !m.due_date ? "no date" : (m.state === "hit" || m.state === "missed") ? m.due_date : `${m.due_date} · ${dxWhen(m.days)}`;
        const work = m.tasks_total ? ` <span class="dx-sub">${m.tasks_done}/${m.tasks_total} tasks done</span>` : "";
        const mark = m.due_date ? `<span class="dx-mark" style="left:${pct(parseD(m.due_date))}%">${dxSwatch(tone)}</span>` : "";
        list.append(h(`<li class="dx-ms-row">
          <span class="dx-state">${dxSwatch(tone)}${MS_LABEL[m.state] || esc(titleize(m.state))}</span>
          <a class="dx-ms-name" href="${dxLink(id, "plan", { "milestones.q": m.name })}">${esc(m.name)}</a>
          <span class="dx-ms-when">${esc(when)}${work}</span>
          <span class="dx-track" aria-hidden="true">${mark}</span>
        </li>`));
      }
      const wrap = h(`<div class="dx-ms-wrap"></div>`);
      wrap.append(list);
      if (dated.length)
        wrap.append(h(`<div class="dx-overlay" aria-hidden="true"><div class="dx-today" style="left:${pct(parseD(d.today))}%"></div></div>`));
      c.append(wrap);
      const more = dxCap(list, 13, recursor);
      if (more) c.append(more);
      if (dated.length) c.append(h(`<p class="dx-foot">The vertical rule is today, ${esc(d.today)}. A milestone is overdue when its date has passed and it is marked neither hit nor missed.</p>`));
    }
  }

  // -- overdue, and due soon ------------------------------------------------- //
  const dueCard = (key, title, idAttr, none) => {
    const items = due[key];
    const c = card(title, { id: idAttr, count: items.length });
    if (!items.length) return empty(c, none);
    const list = h(`<ul class="dx-list"></ul>`);
    for (const i of items) {
      const find = i.code || i.label;
      list.append(h(`<li>
        <span class="dx-date">${esc(i.due_date)}</span>
        <span class="dx-kind">${esc(titleize(i.type))}</span>
        <a class="dx-what" href="${dxLink(id, i.tab, { [`${i.module}.q`]: find })}">${i.code ? `<span class="dx-code">${esc(i.code)}</span> ` : ""}${esc(i.label)}</a>
        <span class="dx-who">${esc(i.type === "milestone" ? "" : (i.owner || "Unassigned"))}</span>
        <span class="dx-late">${esc(dxWhen(i.days))}</span>
      </li>`));
    }
    c.append(list);
    const more = dxCap(list, 8, recursor);
    if (more) c.append(more);
  };
  dueCard("overdue", "Overdue", "dx-overdue", "Nothing is past its date.");
  dueCard("upcoming", `Due in the next ${due.horizon_days} days`, "dx-upcoming", `Nothing falls due before ${due.until}.`);

  // -- tests ------------------------------------------------------------------ //
  {
    const c = card("Test cases", { href: dxHref(id, "test_cases"), count: tests.total || null });
    if (!tests.total) empty(c, "No test cases yet.");
    else {
      const seen = tests.by_status.filter(e => e.count);
      const parts = Object.keys(OUTCOME_TONE).map(o => {
        const mine = seen.filter(e => e.outcome === o);
        return { tone: OUTCOME_TONE[o], count: tests.outcomes[o], label: OUTCOME_LABEL[o],
          href: dxHref(id, "test_cases", mine.length === 1 ? { "test_cases.status": mine[0].status } : {}) };
      });
      const rank = Object.keys(OUTCOME_TONE);           // legend in the bar's order
      const legend = [...seen].sort((a, b) => rank.indexOf(a.outcome) - rank.indexOf(b.outcome)).map(e => ({ tone: OUTCOME_TONE[e.outcome], count: e.count, label: dxName(e.status),
        href: dxHref(id, "test_cases", { "test_cases.status": e.status }) }));
      c.append(h(`<p class="dx-lead"><strong>${tests.outcomes.pass} of ${tests.total}</strong> passed${tests.outcomes.fail ? ` · <strong>${tests.outcomes.fail}</strong> failed` : ""}${tests.outcomes.not_run ? ` · ${tests.outcomes.not_run} not run` : ""}</p>`));
      c.append(h(`<div>${dxBar(parts, "Test cases by status")}${dxLegend(legend)}</div>`));
    }
  }

  // -- coverage --------------------------------------------------------------- //
  {
    const c = card("Requirement coverage", { href: dxHref(id, "trace"), count: cov.total || null });
    if (!cov.total) empty(c, "No requirements to trace yet.");
    else {
      const b = cov.breakdown, href = dxHref(id, "trace");
      const parts = [
        { tone: "good", count: b.traced, label: "Story and test (traced)", href },
        { tone: "active", count: b.tests_only, label: "Test only", href },
        { tone: "warn", count: b.stories_only, label: "Story only", href },
        { tone: "idle", count: b.untraced, label: "Neither", href },
      ];
      c.append(h(`<p class="dx-lead"><strong>${cov.covered} of ${cov.total}</strong> traced · must-haves <strong>${cov.must_covered} of ${cov.must_total}</strong></p>`));
      c.append(h(`<div>${dxBar(parts, "Requirements by coverage")}${dxLegend(parts)}</div>`));
      const gaps = cov.uncovered.slice(0, 12).map(g => `<span class="dx-code">${esc(g)}</span>`).join(", ");
      c.append(h(`<p class="dx-foot">A requirement is traced when it has at least one story and one test case.${cov.gaps ? ` Gaps: ${gaps}${cov.gaps > 12 ? ` and ${cov.gaps - 12} more` : ""}.` : ""}</p>`));
    }
  }

  // -- risks and issues -------------------------------------------------------- //
  {
    const c = card("Risks and issues", { href: dxHref(id, "raid") });
    const kinds = raid.kinds.filter(k => k.total);
    if (!kinds.length) empty(c, "Nothing in the RAID log yet.");
    else {
      const scale = Math.max(raid.risks.open, raid.issues.open);
      for (const [kind, label, block] of [["risk", "Risks", raid.risks], ["issue", "Issues", raid.issues]]) {
        const parts = block.by_impact.map(e => ({ tone: IMPACT_TONE[e.impact], count: e.count,
          label: e.impact ? `${titleize(e.impact)} impact` : "Unrated",
          href: dxHref(id, "raid", { "raid.kind": kind, "raid.impact": e.impact || "none", "raid.status": live(block) }) }));
        c.append(h(`<div class="dx-rrow">
          <div class="dx-rlabel"><a href="${dxLink(id, "raid", { "raid.kind": kind, "raid.status": live(block) })}">${label}</a> <span class="dx-sub">${block.open} open</span></div>
          <div>${block.open ? dxBar(parts, `Open ${label.toLowerCase()} by impact`, scale) + dxLegend(parts) : `<span class="dx-sub">None open.</span>`}</div>
        </div>`));
      }
      c.append(h(`<ul class="dx-kinds">${kinds.map(k =>
        `<li><a href="${dxLink(id, "raid", { "raid.kind": k.kind })}">${esc(titleize(k.kind))}s <span class="dx-n">${k.open}</span> open of ${k.total}</a></li>`).join("")}</ul>`));
      if (raid.top.length) {
        const list = h(`<ul class="dx-list dx-nodate"></ul>`);
        for (const r of raid.top) list.append(h(`<li>
          <span class="dx-kind">${dxSwatch(IMPACT_TONE[r.impact] || "idle")}${esc(r.impact ? titleize(r.impact) : "Unrated")}</span>
          <a class="dx-what" href="${dxLink(id, "raid", { "raid.q": r.code })}"><span class="dx-code">${esc(r.code)}</span> ${esc(r.summary)}</a>
          <span class="dx-who">${esc(r.owner || "No owner")}</span>
          <span class="dx-late">${esc(r.status === "open" ? "" : titleize(r.status))}</span>
        </li>`));
        c.append(h(`<h3>Highest impact first${raid.top_total > raid.top.length ? ` — ${raid.top.length} of ${raid.top_total}` : ""}</h3>`));
        c.append(list);
        const more = dxCap(list, 5, recursor);
        if (more) c.append(more);
      }
    }
  }

  // -- decisions waiting ------------------------------------------------------- //
  {
    const waiting = raid.decisions_pending;
    const c = card("Decisions waiting", { id: "dx-decisions", count: waiting.length });
    if (!waiting.length) empty(c, "No decision is waiting on anyone.");
    else {
      const list = h(`<ul class="dx-list dx-pair"></ul>`);
      for (const r of waiting) {
        const when = r.due_date ? `due ${r.due_date} · ${dxWhen(r.days)}`
          : r.age_days != null ? `open ${dxPlural(r.age_days, "day")}` : "";
        list.append(h(`<li>
          <a class="dx-what" href="${dxLink(id, "raid", { "raid.q": r.code })}"><span class="dx-code">${esc(r.code)}</span> ${esc(r.summary)}</a>
          <span class="dx-who">${r.owner ? `Waiting on ${esc(r.owner)}` : "Waiting — no owner"}</span>
          <span class="dx-late">${esc(when)}</span>
        </li>`));
      }
      c.append(list);
      const more = dxCap(list, 8, recursor);
      if (more) c.append(more);
    }
  }

  // -- workload ---------------------------------------------------------------- //
  {
    const c = card("Workload", { wide: true, href: dxHref(id, "plan") });
    const people = d.workload;
    if (!people.length) empty(c, "No tasks or actions are assigned to anyone yet.");
    else {
      const scale = Math.max(1, ...people.map(w => w.open_tasks));
      const list = h(`<ul class="dx-work"></ul>`);
      for (const w of people) {
        const who = w.assignee || "Unassigned";
        const find = { "tasks.q": w.assignee || "unassigned" };
        const parts = [
          { tone: "active", count: w.tasks.doing, label: "Doing", href: dxHref(id, "plan", { ...find, "tasks.status": "doing" }) },
          { tone: "blocked", count: w.tasks.blocked, label: "Blocked", href: dxHref(id, "plan", { ...find, "tasks.status": "blocked" }) },
          { tone: "idle", count: w.tasks.todo, label: "Todo", href: dxHref(id, "plan", { ...find, "tasks.status": "todo" }) },
          { tone: "other", count: w.tasks.other, label: "Other status", href: dxHref(id, "plan", find) },
        ];
        const said = [`<strong>${w.open_tasks}</strong> open`];
        for (const part of parts) if (part.count) said.push(`${part.count} ${part.label.toLowerCase()}`);
        if (w.overdue_tasks) said.push(`<strong>${w.overdue_tasks}</strong> overdue`);
        if (w.open_actions) said.push(dxPlural(w.open_actions, "open action"));
        if (w.tasks.done) said.push(`${w.tasks.done} done`);
        list.append(h(`<li>
          <a class="dx-wname" href="${dxLink(id, "plan", find)}">${esc(who)}</a>
          <span class="dx-wbar">${w.open_tasks ? dxBar(parts, `${who}, open tasks`, scale) : ""}</span>
          <span class="dx-wsaid">${said.join(" · ")}</span>
        </li>`));
      }
      const key = [["active", "Doing"], ["blocked", "Blocked"], ["idle", "Todo"]];
      if (people.some(w => w.tasks.other)) key.push(["other", "Other status"]);
      c.append(h(`<ul class="dx-legend dx-key" aria-hidden="true">${key.map(([tone, name]) => `<li><span>${dxSwatch(tone)}${name}</span></li>`).join("")}</ul>`));
      c.append(list);
      const more = dxCap(list, 10, recursor);
      if (more) c.append(more);
      c.append(h(`<p class="dx-foot">Bar length is open tasks, on one scale for everyone. Names are grouped exactly as they were typed.</p>`));
    }
  }

  recursor();
}

// -- all projects, one line each ------------------------------------------- //
async function viewOverview() {
  const o = await api("GET", "/api/overview" + (space ? `?space=${encodeURIComponent(space)}` : ""));
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / overview</div>`));
  const root = h(`<div class="dash"></div>`);
  root.innerHTML = DX_DEFS;
  app.append(root);
  const top = h(`<div class="row between dx-top"><h1>All projects${space ? ` in ${esc(space)}` : ""}</h1><button type="button" class="ghost dx-print">Print</button></div>`);
  top.querySelector("button").onclick = () => window.print();
  root.append(top);
  root.append(h(`<div class="dx-asof">As of ${esc(o.today)} · ${dxPlural(o.projects.length, "project")}${space ? ` · filtered to the ${esc(space)} space (change it on the Projects page)` : ""}</div>`));
  if (!o.projects.length) { root.append(h(`<p class="dx-empty">No projects here yet.</p>`)); return; }

  const tbl = h(`<table class="list dx-table"><thead><tr><th>Project</th><th>Status</th><th>Progress</th><th>Next milestone</th><th class="num">Overdue</th><th class="num">Risks</th><th class="num">Issues</th></tr></thead><tbody></tbody></table>`);
  const tb = tbl.querySelector("tbody");
  for (const r of o.projects) {
    const g = r.progress, b = g.buckets || {};
    const parts = Object.keys(BUCKET_TONE).filter(k => k !== "set_aside")
      .map(k => ({ tone: BUCKET_TONE[k], count: b[k] || 0, label: BUCKET_LABEL[k] }));
    const prog = g.basis
      ? `${dxBar(parts, `${r.name} progress`)}<div class="dx-sub"><strong>${g.percent}%</strong> · ${g.done} of ${g.total} ${esc(g.basis)}</div>`
      : `<span class="dx-sub">Nothing tracked yet</span>`;
    const nx = r.next_milestone;
    const next = nx
      ? `${dxSwatch(MS_TONE[nx.state] || "idle")}${esc(nx.name)}<div class="dx-sub">${esc(nx.due_date)} · ${esc(dxWhen(nx.days))}</div>`
      : `<span class="dx-sub">${r.milestones.total ? "None upcoming" : "None set"}</span>`;
    const tr = h(`<tr style="cursor:pointer">
      <td><a href="#/p/${r.id}">${esc(r.name)}</a>${r.space && r.space !== "personal" ? ` <span class="dx-sub">${esc(r.space)}</span>` : ""}</td>
      <td>${esc(titleize(r.status))}</td>
      <td class="dx-tprog">${prog}</td>
      <td class="dx-tnext">${next}</td>
      <td class="num">${r.overdue}</td><td class="num">${r.risks_open}</td><td class="num">${r.issues_open}</td>
    </tr>`);
    tr.onclick = () => { location.hash = `#/p/${r.id}`; };
    tb.append(tr);
  }
  const wrap = h(`<div class="scroll-x"></div>`); wrap.append(tbl); root.append(wrap);
  root.append(h(`<ul class="dx-legend dx-key" aria-hidden="true">${["done", "in_progress", "blocked", "not_started", "other"].map(k =>
    `<li><span>${dxSwatch(BUCKET_TONE[k])}${BUCKET_LABEL[k]}</span></li>`).join("")}</ul>`));
  root.append(h(`<p class="dx-foot">Progress is tasks done where a project has tasks, otherwise requirements delivered, otherwise stories done. Overdue counts open tasks, milestones, actions and RAID items past their date.</p>`));
  setCursor([...tb.children], (i) => { location.hash = `#/p/${o.projects[i].id}`; });
}

// -- the asks inbox ------------------------------------------------------- //
// Every open decision in every project, oldest first: the ones that have waited
// longest lead. Agents file these with `omabench ask`; answering here is what
// they collect with `omabench answers`. A choice button answers with that
// option's words; the box takes anything else.
function ageWords(iso) {
  const d = Math.floor((Date.now() - Date.parse(iso)) / 86400000);
  return !isFinite(d) ? "" : d <= 0 ? "today" : d === 1 ? "1 day" : `${d} days`;
}

async function viewInbox() {
  const [rows, done] = await Promise.all([api("GET", "/api/inbox"), api("GET", "/api/inbox/answered")]);
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / inbox</div>`));
  app.append(h(`<div class="row between"><h1>Inbox</h1></div>`));
  app.append(h(`<p class="muted">${rows.length ? `${rows.length} decision${rows.length === 1 ? "" : "s"} waiting on you, longest-waiting first.` : "Nothing is waiting on you."} Agents file these with <span class="mono">omabench ask</span> and collect your answers on their next run.</p>`));
  const list = h(`<div class="inbox"></div>`);
  app.append(list);
  for (const r of rows) {
    const card = h(`<section class="ask" tabindex="-1">
      <div class="ask-meta"><a href="#/p/${r.project_id}/raid">${esc(r.project_name)}</a> · ${esc(r.code)} · waiting ${esc(ageWords(r.created_at))}${r.asked_by ? ` · asked by <strong>${esc(r.asked_by)}</strong>` : ""}${r.due_date ? (r.due_date < new Date().toISOString().slice(0, 10) ? ` · <span class="ask-late">overdue, needed by ${esc(r.due_date)}</span>` : ` · needed by ${esc(r.due_date)}`) : ""}</div>
      <h2 class="ask-q">${esc(r.summary)}</h2>
      ${r.detail ? `<p class="ask-why">${esc(r.detail)}</p>` : ""}
      <div class="row ask-opts">${r.options.map((o, i) => `<button type="button" data-o="${i}"${i === 0 ? ' class="primary"' : ""}><span class="optk" aria-hidden="true">${i < 9 ? `[${i + 1}] ` : ""}</span>${esc(o)}</button>`).join("")}</div>
      <form class="ask-free row"><input name="r" placeholder="${r.options.length ? "Or answer in your own words" : "Your answer"}" aria-label="Answer to ${esc(r.code)}"><button type="submit">Answer</button><button type="button" class="ghost ask-drop">Drop</button></form>
    </section>`);
    const send = async (response, status = "decided") => {
      card.querySelectorAll("button,input").forEach(x => x.disabled = true);
      try {
        await api("POST", `/api/inbox/${r.id}/answer`, { response, status });
        toast(status === "decided" ? `${r.code} answered` : `${r.code} dropped`, "ok");
        viewInbox().catch(showErr);
      } catch (e) { card.querySelectorAll("button,input").forEach(x => x.disabled = false); toast(e.message, "danger"); }
    };
    card.querySelectorAll("[data-o]").forEach(b => b.onclick = () => send(r.options[+b.dataset.o]));
    card.querySelector("form").onsubmit = (e) => { e.preventDefault(); const v = e.target.r.value.trim(); if (v) send(v); else e.target.r.focus(); };
    card.querySelector(".ask-drop").onclick = () => send("", "closed");
    list.append(card);
  }
  if (done.length) {
    app.append(h(`<h2 class="ask-done-h">Recently answered</h2>`));
    const tbl = h(`<table class="list"><thead><tr><th>Project</th><th>Question</th><th>Answer</th><th>Asked by</th><th>When</th></tr></thead><tbody></tbody></table>`);
    for (const r of done.slice(0, 15)) tbl.querySelector("tbody").append(h(`<tr><td>${esc(r.project_name)}</td><td>${esc(r.summary)}</td><td>${r.status === "closed" ? '<span class="muted">dropped</span>' : esc(r.response)}</td><td>${esc(r.asked_by || "—")}</td><td class="mono">${esc(new Date(r.answered_at).toLocaleDateString("en-CA"))}</td></tr>`));
    const wrap = h(`<div class="scroll-x"></div>`); wrap.append(tbl); app.append(wrap);
  }
  setCursor([...list.children], (i, el) => { (el.querySelector("[data-o]") || el.querySelector("input")).focus(); });
  kb.onKey = (k) => {
    const el = kb.items[kb.i];
    if (!el) return false;
    if (/^[1-9]$/.test(k)) { const b = el.querySelector(`[data-o="${+k - 1}"]`); if (b) { b.click(); return true; } return false; }
    if (k === "a") { el.querySelector("input").focus(); return true; }
    if (k === "x") { el.querySelector(".ask-drop").click(); return true; }
    return false;
  };
}

// -- inline cell editing --------------------------------------------------- //
// Smartsheet's central idea is that the grid IS the editor. A modal per row is
// fine for authoring a requirement and punishing for walking fifty of them and
// flipping a status. Columns that declare `edit` become editable in place.
function makeEditable(td, row, col, M) {
  td.classList.add("cell-edit");
  td.onclick = (e) => {
    e.stopPropagation();                       // don't also open the row sheet
    if (td.querySelector("select")) return;
    const cur = row[col.k] ?? "";
    const sel = h(`<select class="inline">${col.edit.map(o =>
      `<option value="${esc(o)}"${String(o) === String(cur) ? " selected" : ""}>${esc(titleize(o))}</option>`).join("")}</select>`);
    td.innerHTML = ""; td.append(sel); sel.focus();
    let done = false;
    const finish = async (save) => {
      if (done) return; done = true;
      if (save && sel.value !== String(cur)) {
        await api("PATCH", `/api/${M.endpoint}/${row.id}`, { [col.k]: sel.value });
        toast(`${titleize(col.label)} → ${titleize(sel.value)}`, "ok");
      }
      route();
    };
    sel.onchange = () => finish(true);
    sel.onblur = () => finish(false);
    sel.onkeydown = (ev) => {
      ev.stopPropagation();
      if (ev.key === "Escape") finish(false);
      if (ev.key === "Enter") finish(true);
    };
  };
}

// -- the generic module table --------------------------------------------- //
const filterState = {};

async function renderModule(panel, pid, key, opts = {}) {
  const M = MODULES[key];
  const ctx = { stakeholders: [] };
  const [rows] = await Promise.all([
    api("GET", `/api/${M.endpoint}?project_id=${pid}`),
    ...(M.needs || []).map(n => api("GET", `/api/${n}?project_id=${pid}`).then(r => ctx[n] = r)),
  ]);
  ctx[key] = rows;   // a module can reference its own rows (e.g. task dependencies)

  const fs = filterState[key] = filterState[key] || {};
  if (opts.heading) panel.append(h(`<h2 style="margin-top:0">${esc(opts.heading)}</h2>`));
  const bar = h(`<div class="row between"><div class="row" data-filters></div><button class="primary" data-add>Add ${esc(M.noun)}</button></div>`);
  panel.append(bar);
  const filters = bar.querySelector("[data-filters]");

  const search = h(`<input class="tbl-search" type="search" placeholder="Filter ${esc(M.noun)}s…" aria-label="Filter ${esc(M.noun)}s">`);
  search.value = fs.q || "";
  filters.append(search);

  const anyChip = () => (M.filters || []).some(([g]) => fs[g]);
  for (const [group, values] of (M.filters || [])) {
    filters.append(h(`<span class="muted caption">${esc(group)}</span>`));
    // a link from the dashboard can filter on a value that has no chip of its
    // own (a delivered requirement, a decided decision) — show it, so the
    // filter in force is always visible and can be clicked off
    const shown = fs[group] && !values.includes(fs[group]) ? [...values, fs[group]] : values;
    for (const v of shown) {
      const on = fs[group] === v;
      const b = h(`<button class="pill"${on ? ' style="border-color:var(--accent);color:var(--text)"' : ""}>${esc(titleize(v.replace(/\|/g, " or ")))}</button>`);
      b.onclick = () => { fs[group] = on ? "" : v; route(); };
      filters.append(b);
    }
  }
  const clearBtn = h(`<button class="clear-filters" hidden>clear</button>`);
  clearBtn.onclick = () => { for (const [g] of (M.filters || [])) fs[g] = ""; fs.q = ""; route(); };
  filters.append(clearBtn);
  clearBtn.hidden = !(anyChip() || fs.q);

  const save = (row) => async (d) => {
    const body = (M.clean ? M.clean({ ...d }) : d);
    let saved = row;
    if (saved) await api("PATCH", `/api/${M.endpoint}/${saved.id}`, body);
    else saved = await api("POST", `/api/${M.endpoint}`, { ...body, project_id: pid });
    await reconcileLinks(pid, saved, M, ctx, d);
    toast(row ? `${titleize(M.noun)} saved` : `${titleize(M.noun)} added`, "ok");
    route();
  };
  const sheet = (row) => modal(row ? `${row.code || row.name || M.noun} — edit` : `New ${M.noun}`,
    M.fields(row || {}, ctx), save(row),
    row ? {
      extra: h(`<button type="button" class="danger">Delete</button>`),
      onExtra: async () => {
        if (!confirm(`Delete this ${M.noun}?`)) return;
        await api("DELETE", `/api/${M.endpoint}/${row.id}`); closeModal(true);
        toast(`${titleize(M.noun)} deleted`); route();
      },
    } : {});
  bar.querySelector("[data-add]").onclick = () => sheet(null);

  // A chip sets one value. A link from the dashboard can ask for alternatives
  // ("open|mitigating" — everything still live) and for the empty value
  // ("none" — a risk nobody has rated), because that is what it counted.
  let chipped = rows;
  for (const [group] of (M.filters || [])) if (fs[group]) {
    const want = fs[group].split("|");
    chipped = chipped.filter(r => want.includes(String(r[group] ?? "") || "none"));
  }

  if (!rows.length) {
    panel.append(h(`<div class="empty">No ${esc(M.noun)}s yet. Press <span class="mono">n</span> to add one.</div>`));
    if (opts.ownCursor !== false) kb.onNew = () => sheet(null);
    return { rowEls: [], shown: [], sheet };
  }
  const tbl = h(`<table class="list"><thead><tr>${M.columns.map(col => `<th>${esc(col.label)}</th>`).join("")}</tr></thead><tbody></tbody></table>`);
  const tb = tbl.querySelector("tbody");
  const built = chipped.map(r => {
    const tr = h(`<tr style="cursor:pointer">${M.columns.map(col =>
      `<td${col.cls ? ` class="${col.cls}"` : ""}>${col.render ? col.render(r, ctx) : esc(r[col.k] ?? "—")}</td>`).join("")}</tr>`);
    tr.onclick = () => sheet(r);
    M.columns.forEach((col, n) => { if (col.edit) makeEditable(tr.children[n], r, col, M); });
    tb.append(tr);
    return { r, tr, text: tr.textContent.toLowerCase() };
  });
  const wrap = h(`<div class="scroll-x"></div>`); wrap.append(tbl); panel.append(wrap);
  const count = h(`<div class="muted caption" style="margin-top:var(--xl)"></div>`);
  panel.append(count);

  // Live text filter — narrows the rows already on screen, so it stays fast
  // and keeps the input focused while you type. `n` still adds; `?` still helps.
  let visible = built.map(b => b.r);
  const applySearch = () => {
    const q = (fs.q || "").trim().toLowerCase();
    visible = [];
    for (const b of built) {
      const hit = !q || b.text.includes(q);
      b.tr.hidden = !hit;
      if (hit) visible.push(b.r);
    }
    const filtered = q || anyChip();
    count.innerHTML = `${visible.length} of ${rows.length}`
      + (filtered ? " (filtered)" : "")
      + (opts.ownCursor === false ? "" : ` · <span class="mono">?</span> for keys`);
    clearBtn.hidden = !filtered;
    if (opts.ownCursor !== false) {
      setCursor(built.filter(b => !b.tr.hidden).map(b => b.tr), (i) => sheet(visible[i]));
    }
  };
  let deb;
  search.oninput = () => { fs.q = search.value; clearTimeout(deb); deb = setTimeout(applySearch, 90); };
  search.onkeydown = (ev) => {
    ev.stopPropagation();
    if (ev.key === "Escape") { search.value = ""; fs.q = ""; applySearch(); search.blur(); }
    if (ev.key === "Enter") { ev.preventDefault(); const first = built.find(b => !b.tr.hidden); if (first) sheet(first.r); }
  };
  applySearch();

  if (opts.ownCursor !== false) {
    kb.onNew = () => sheet(null);
    kb.onSearch = () => search.focus();
  }
  return { rowEls: built.filter(b => !b.tr.hidden).map(b => b.tr), get shown() { return visible; }, sheet };
}

// A module field of `type: "links"` is reconciled as typed edges: check what
// the sheet wants, delete the stored ones that were unchecked, add the ones
// that are new. Idempotent — re-saving with the same set changes nothing.
async function reconcileLinks(pid, row, M, ctx, d) {
  const f = M.fields(row, ctx).find(f2 => f2.type === "links");
  if (!f) return;
  const want = new Set((d[f.name] || []).map(Number));
  const existing = await api("GET", `/api/links?project_id=${pid}`);
  const match = (l) => l.from_type === f.from_type && l.from_id === row.id &&
                        l.to_type === f.to_type && l.relation === f.relation;
  for (const l of existing)
    if (match(l) && !want.has(l.to_id)) await api("DELETE", `/api/links/${l.id}`).catch(() => {});
  const have = new Set(existing.filter(match).map(l => l.to_id));
  for (const id of want) if (!have.has(id))
    await api("POST", "/api/links", {
      project_id: pid, from_type: f.from_type, from_id: row.id,
      to_type: f.to_type, to_id: id, relation: f.relation }).catch(() => {});
}

// -- plan: milestones, and the tasks that hang off them -------------------
// One screen rather than two tabs, because a task without its milestone is
// half a thought — and because the tab strip stops being scannable past nine.
async function renderPlan(panel, pid) {
  const [proj, msRows, tkRows, links] = await Promise.all([
    api("GET", `/api/projects/${pid}`),
    api("GET", `/api/milestones?project_id=${pid}`),
    api("GET", `/api/tasks?project_id=${pid}`),
    api("GET", `/api/links?project_id=${pid}`),
  ]);
  if (msRows.length || tkRows.length) renderTimeline(panel, proj, msRows, tkRows, links || []);

  const ms = h(`<div></div>`), ts = h(`<div style="margin-top:var(--huge)"></div>`);
  panel.append(ms, ts);
  const a = await renderModule(ms, pid, "milestones", { heading: "Milestones", ownCursor: false });
  const b = await renderModule(ts, pid, "tasks", { heading: "Tasks", ownCursor: false });

  // one cursor over both tables, so j/k walks the whole plan
  const all = [...(a?.rowEls || []), ...(b?.rowEls || [])];
  const nA = (a?.rowEls || []).length;
  setCursor(all, (i) => (i < nA ? a.sheet(a.shown[i]) : b.sheet(b.shown[i - nA])));
  kb.onNew = () => (b || a).sheet(null);   // n adds a task on the plan screen
  kb.onSearch = () => panel.querySelector(".tbl-search")?.focus();
}

// -- timeline -------------------------------------------------------------- //
// Milestones are moments, tasks are spans. A task with a start and a due date
// draws as a bar; one with only a due date draws as the point it actually is,
// rather than inventing a duration nobody entered.
const DAY = 86400000;
const parseD = (s) => { const d = Date.parse((s || "") + "T00:00:00Z"); return isNaN(d) ? null : d; };
const fmtD = (ms) => new Date(ms).toISOString().slice(0, 10);

function renderTimeline(panel, p, milestones, tasks, links = []) {
  const dated = [
    ...milestones.map(m => parseD(m.due_date)),
    ...tasks.flatMap(t => [parseD(t.start_date), parseD(t.due_date)]),
    parseD(p.start_date), parseD(p.target_date),
  ].filter(Boolean);
  if (dated.length < 1) return;

  const now = Date.now();
  let lo = Math.min(...dated, now), hi = Math.max(...dated, now);
  if (hi - lo < 14 * DAY) hi = lo + 14 * DAY;
  const pad = (hi - lo) * 0.04; lo -= pad; hi += pad;
  const pct = (ms) => ((ms - lo) / (hi - lo)) * 100;

  const box = h(`<div class="tl"><i class="tl-c nw"></i><i class="tl-c ne"></i><i class="tl-c sw"></i><i class="tl-c se"></i></div>`);

  // Tick granularity follows the span. A fortnight-long plan crosses no month
  // boundary, so month ticks would leave the axis blank.
  const span = hi - lo;
  const ticks = h(`<div class="tl-axis"></div>`);
  const addTick = (d, lbl) => ticks.append(
    h(`<div class="tl-tick" style="left:${pct(d).toFixed(2)}%"><span>${esc(lbl)}</span></div>`));
  if (span <= 24 * DAY) {                       // days
    for (let d = Math.ceil(lo / DAY) * DAY; d <= hi; d += DAY * (span > 12 * DAY ? 2 : 1)) {
      addTick(d, new Date(d).toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" }));
    }
  } else if (span <= 130 * DAY) {               // weeks, from a Monday
    let d = Math.ceil(lo / DAY) * DAY;
    while (new Date(d).getUTCDay() !== 1) d += DAY;
    for (; d <= hi; d += 7 * DAY) {
      addTick(d, new Date(d).toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" }));
    }
  } else {                                      // months
    const d0 = new Date(lo); d0.setUTCDate(1); d0.setUTCHours(0, 0, 0, 0);
    for (let d = d0.getTime(); d <= hi; d = Date.UTC(new Date(d).getUTCFullYear(), new Date(d).getUTCMonth() + 1, 1)) {
      if (d < lo) continue;
      addTick(d, new Date(d).toLocaleDateString("en", { month: "short", timeZone: "UTC" }) + " \u2019" + String(new Date(d).getUTCFullYear()).slice(2));
    }
  }
  box.append(ticks);
  // The today rule lives in an overlay that spans exactly the track area, so
  // its percentage is measured against the same box the bars are.
  const overlay = h(`<div class="tl-overlay"></div>`);
  ticks.querySelectorAll(".tl-tick").forEach(t => overlay.append(h(`<div class="tl-grid" style="left:${t.style.left}"></div>`)));
  for (const m of milestones) {            // a milestone is a gate the whole plan passes through
    const d = parseD(m.due_date); if (!d) continue;
    const cls = m.status === "hit" ? "hit" : m.status === "at_risk" ? "risk" : m.status === "missed" ? "missed" : "";
    overlay.append(h(`<div class="tl-gate ${cls}" style="left:${pct(d).toFixed(2)}%"></div>`));
  }
  const nowTag = new Date(now).toLocaleDateString("en", { month: "short", day: "2-digit" }).toUpperCase();
  overlay.append(h(`<div class="tl-today" style="left:${pct(now).toFixed(2)}%" title="today"><span>NOW \u00b7 ${esc(nowTag)}</span></div>`));
  box.append(overlay);

  let laneNo = 0;
  const lane = (label, inner, kind = "") => {
    const no = String(++laneNo).padStart(2, "0");
    const row = h(`<div class="tl-row ${kind}"><div class="tl-label" title="${esc(label)}"><span class="tl-no" aria-hidden="true">${no}</span>${esc(label)}</div><div class="tl-track"></div></div>`);
    row.querySelector(".tl-track").append(inner);
    return row;
  };
  const days = (a, b) => Math.max(1, Math.round((b - a) / DAY));
  for (const m of milestones) {
    const d = parseD(m.due_date); if (!d) continue;
    const cls = m.status === "hit" ? "hit" : m.status === "at_risk" ? "risk" : m.status === "missed" ? "missed" : "";
    box.append(lane(m.name, h(`<div class="tl-ms ${cls}" style="left:${pct(d).toFixed(2)}%" title="${esc(m.name)} — ${esc(m.due_date)}"><span class="tl-dur">${esc(m.due_date.slice(5))}</span></div>`), "ms " + cls));
  }

  // -- dependencies -------------------------------------------------------- //
  // A `depends_on` link means "from can't start until to finishes": the edge
  // runs dependency → dependent. The critical path is the longest chain of
  // those edges by task duration — the tasks that actually gate the finish.
  const edges = (links || []).filter(l => l.from_type === "task" && l.to_type === "task"
    && l.relation === "depends_on" && l.from_id !== l.to_id);
  const byId = new Map(tasks.map(t => [t.id, t]));
  const depsOf = new Map();
  for (const l of edges) {
    if (!byId.has(l.from_id) || !byId.has(l.to_id)) continue;
    if (!depsOf.has(l.from_id)) depsOf.set(l.from_id, new Set());
    depsOf.get(l.from_id).add(l.to_id);
  }
  const durOf = (t) => { const s = parseD(t.start_date), e = parseD(t.due_date);
    return (s && e && e > s) ? (e - s) / DAY : 0; };
  const critical = edges.length ? criticalSet(tasks, depsOf, durOf) : new Set();
  const conflicts = edges.filter(l => {
    const dep = byId.get(l.to_id), kid = byId.get(l.from_id);
    const de = parseD(dep.due_date) || parseD(dep.start_date);
    const ks = parseD(kid.start_date) || parseD(kid.due_date);
    return ks && de && ks < de;
  });

  const taskRows = [];
  for (const tk of tasks) {
    const s = parseD(tk.start_date), e = parseD(tk.due_date);
    if (!s && !e) continue;
    const crit = critical.has(tk.id) ? " crit" : "";
    const cls = tk.status === "done" ? "done" : tk.status === "blocked" ? "blocked" : "";
    const el = (s && e && e > s)
      ? h(`<div class="tl-bar ${cls}${crit}" style="left:${pct(s).toFixed(2)}%;width:${(pct(e) - pct(s)).toFixed(2)}%" title="${esc(tk.title)} — ${esc(tk.start_date)} to ${esc(tk.due_date)}${critical.has(tk.id) ? " — critical path" : ""}"><span class="tl-dur">${days(s, e)}D</span></div>`)
      : h(`<div class="tl-pt ${cls}${crit}" style="left:${pct(s || e).toFixed(2)}%" title="${esc(tk.title)} — ${esc(tk.due_date || tk.start_date)}${critical.has(tk.id) ? " — critical path" : ""}"></div>`);
    const row = lane(tk.title, el, (cls + crit).trim());
    box.append(row);
    taskRows.push({ id: tk.id, row, xStart: s || e, xEnd: e || s });
  }

  panel.append(h(`<h2 style="margin-top:0">Timeline</h2>`));
  // the readout strip: the plan in five numbers
  const target = parseD(p.target_date);
  const critTasks = tasks.filter(t => critical.has(t.id));
  const critDays = Math.round(critTasks.reduce((n, t) => n + durOf(t), 0));
  const first = Math.min(...dated), last = Math.max(...dated);
  const stat = (k, v, tone = "") => `<span class="tl-stat ${tone}"><span class="k">${k}</span><span class="v">${esc(v)}</span></span>`;
  panel.append(h(`<div class="tl-hud">${[
    stat("SPAN", `${days(first, last)}D`),
    target ? stat(target >= now ? "T-MINUS" : "T-PLUS", `${days(Math.min(now, target), Math.max(now, target))}D`, target >= now ? "" : "warn") : "",
    stat("TRACKS", String(laneNo)),
    critTasks.length ? stat("CRITICAL PATH", `${critTasks.length} TASKS \u00b7 ${critDays}D`, "crit") : "",
    stat("CONFLICTS", String(conflicts.length), conflicts.length ? "warn" : ""),
  ].join("")}</div>`));
  panel.append(box);
  if (conflicts.length) {
    panel.append(h(`<div class="tl-conflict">${conflicts.length === 1
      ? `${esc(byId.get(conflicts[0].from_id).title)} starts before its dependency is due`
      : `${conflicts.length} tasks start before a dependency is due`}</div>`));
  }
  drawTimelineArrows(box, edges, byId, taskRows, critical, pct);
  panel.append(h(`<div class="tl-legend"><span><i class="tl-ms"></i>milestone and its gate</span><span><i class="lg-bar"></i>task, start to due</span><span><i class="lg-pt"></i>due date only</span><span><i class="lg-trace"></i>must finish first</span><span><i class="lg-trace crit"></i>critical path</span><span><i class="lg-trace bad"></i>starts too early</span><span><i class="lg-now"></i>now</span></div>`));
}

// Longest chain by duration, classic critical-path test: a task is on the
// critical path when the longest chain ending at it plus the longest chain
// starting from it (minus its own duration) equals the global longest.
function criticalSet(tasks, depsOf, durOf) {
  const byId = new Map(tasks.map(t => [t.id, t]));
  const succ = new Map();
  for (const [id, deps] of depsOf) for (const d of deps) {
    if (!succ.has(d)) succ.set(d, []);
    succ.get(d).push(id);
  }
  const memoUp = new Map(), memoDn = new Map();
  const seen = new Set();   // a dependency cycle would otherwise recurse forever
  const up = (id) => {
    if (memoUp.has(id)) return memoUp.get(id);
    if (seen.has(id)) return 0;
    seen.add(id);
    let best = 0;
    for (const dep of (depsOf.get(id) || [])) { const v = up(dep); if (v > best) best = v; }
    const r = best + durOf(byId.get(id) || {});
    seen.delete(id); memoUp.set(id, r); return r;
  };
  const dn = (id) => {
    if (memoDn.has(id)) return memoDn.get(id);
    if (seen.has(id)) return 0;
    seen.add(id);
    let best = 0;
    for (const s of (succ.get(id) || [])) { const v = dn(s); if (v > best) best = v; }
    const r = best + durOf(byId.get(id) || {});
    seen.delete(id); memoDn.set(id, r); return r;
  };
  let total = 0;
  for (const t of tasks) { const v = up(t.id); if (v > total) total = v; }
  if (total <= 0) return new Set();
  const crit = new Set();
  for (const t of tasks)
    if (up(t.id) + dn(t.id) - durOf(t) >= total - 1e-9) crit.add(t.id);
  return crit;
}

// Dependency arrows, drawn as an SVG that covers the track area. Positions
// are measured off the live DOM after the box is laid out, so they can't
// drift from where the bars actually are.
function drawTimelineArrows(box, edges, byId, taskRows, critical, pct) {
  if (!edges.length || !taskRows.length) return;
  const svg = h(`<svg class="tl-arrows" xmlns="http://www.w3.org/2000/svg" shape-rendering="crispEdges"></svg>`);
  box.append(svg);
  const rows = new Map(taskRows.map(t => [t.id, t]));
  const sb = svg.getBoundingClientRect();
  const track = taskRows[0].row.querySelector(".tl-track").getBoundingClientRect();
  const rowH = taskRows[0].row.getBoundingClientRect().height;
  const xPx = (ms) => {
    const px = track.left - sb.left + (pct(ms) / 100) * track.width;
    return Math.round(Math.min(Math.max(px, 3), sb.width - 3));
  };
  const yOf = (id) => {
    const t = rows.get(id); if (!t) return null;
    const bb = t.row.getBoundingClientRect();
    return Math.round(bb.top - sb.top + bb.height / 2);
  };
  svg.setAttribute("viewBox", `0 0 ${sb.width} ${sb.height}`);
  // A `depends_on` link is dependent -> dependency (from_id needs to_id done
  // first). The trace runs the way the work flows: out of the dependency's
  // END, along right-angle runs like a circuit trace, into the dependent's
  // START. When the dependent starts too early there is no room to run
  // forwards, so the trace doubles back through the gap between two rows.
  let out = "";
  for (const l of edges) {
    const dep = rows.get(l.to_id), kid = rows.get(l.from_id);
    if (!dep || !kid) continue;                      // an end with no dates: nothing to hang the trace from
    const x1 = xPx(dep.xEnd), y1 = yOf(dep.id);
    const x2 = xPx(kid.xStart), y2 = yOf(kid.id);
    const crit = critical.has(l.to_id) && critical.has(l.from_id);
    const early = kid.xStart < dep.xEnd;
    const down = y2 >= y1 ? 1 : -1;
    let d;
    if (x2 - x1 >= 14) d = `M${x1} ${y1}H${x1 + 6}V${y2}H${x2 - 3}`;
    else {
      const gap = y2 - down * Math.round(rowH / 2);
      d = `M${x1} ${y1}H${x1 + 6}V${gap}H${x2 - 10}V${y2}H${x2 - 3}`;
    }
    const cls = `tl-edge${crit ? " crit" : ""}${early ? " bad" : ""}`;
    out += `<g class="${cls}"><path d="${d}"/>` +
      (crit && !early ? `<path class="tl-pulse" d="${d}"/>` : "") +
      `<rect x="${x1 - 2}" y="${y1 - 2}" width="4" height="4"/>` +
      `<polygon points="${x2},${y2} ${x2 - 6},${y2 - 4} ${x2 - 6},${y2 + 4}"/></g>`;
  }
  svg.innerHTML = out;
}

// -- activity -------------------------------------------------------------- //
async function renderActivity(panel, pid) {
  const { activity } = await api("GET", `/api/projects/${pid}/activity`);
  if (!activity.length) { panel.append(h(`<div class="empty">Nothing has changed yet.</div>`)); return; }
  panel.append(h(`<div class="muted caption" style="margin-bottom:var(--xxl)">Every state change, newest first. Prose edits — detail, notes, acceptance criteria — are not logged; only the fields people go looking for.</div>`));
  const tbl = h(`<table class="list"><thead><tr><th>When</th><th>Item</th><th>Change</th></tr></thead><tbody></tbody></table>`);
  const tb = tbl.querySelector("tbody");
  for (const a of activity) {
    const what = a.action === "created" ? `<span class="muted">created</span>`
      : a.action === "deleted" ? `<span style="color:var(--warn)">deleted</span>`
      : `${esc(titleize(a.field))}: <span class="muted">${esc(a.old_value || "—")}</span> → ${esc(a.new_value || "—")}`;
    tb.append(h(`<tr>
      <td class="mono">${esc(a.at.replace("T", " ").replace("+00:00", ""))}</td>
      <td><span class="mono">${esc(a.entity_type)}</span> ${esc(a.entity_code)}</td>
      <td>${what}</td></tr>`));
  }
  const wrap = h(`<div class="scroll-x"></div>`); wrap.append(tbl); panel.append(wrap);
}

// -- traceability --------------------------------------------------------- //
async function renderTrace(panel, pid) {
  const m = await api("GET", `/api/projects/${pid}/matrix`);
  const c = m.coverage;
  if (!c.total) { panel.append(h(`<div class="empty">No requirements to trace yet.</div>`)); return; }

  panel.append(h(`<div class="stats">
    <div class="stat"><div class="n">${c.covered}/${c.total}</div><div class="k">fully traced</div></div>
    <div class="stat"><div class="n">${c.must_covered}/${c.must_total}</div><div class="k">must-haves traced</div></div>
    <div class="stat"><div class="n">${c.uncovered.length}</div><div class="k">gaps</div></div>
  </div>`));
  panel.append(h(`<div class="muted caption" style="margin:var(--xl) 0">A requirement is traced when it has at least one story <em>and</em> one test case. Click a row to link or unlink.</div>`));

  const tbl = h(`<table class="list"><thead><tr><th>ID</th><th>Requirement</th><th>Priority</th><th>Stories</th><th>Tests</th><th>Traced</th></tr></thead><tbody></tbody></table>`);
  const tb = tbl.querySelector("tbody");
  for (const r of m.requirements) {
    const tr = h(`<tr style="cursor:pointer">
      <td class="mono">${esc(r.code)}</td>
      <td>${esc(r.title)}</td>
      <td>${pill(r.priority)}</td>
      <td class="mono">${r.stories.map(s => esc(s.code)).join(", ") || "—"}</td>
      <td class="mono">${r.tests.map(t => esc(t.code)).join(", ") || "—"}</td>
      <td>${r.covered ? "yes" : `<span style="color:var(--warn)">gap</span>`}</td>
    </tr>`);
    tr.onclick = () => linkSheet(pid, r, m);
    tb.append(tr);
  }
  const wrap = h(`<div class="scroll-x"></div>`); wrap.append(tbl); panel.append(wrap);
  setCursor([...tb.children], (i) => linkSheet(pid, m.requirements[i], m));
}

function linkSheet(pid, req, m) {
  const linked = new Set([...req.stories.map(s => `story:${s.id}`), ...req.tests.map(t => `test_case:${t.id}`)]);
  const opts = [
    ...m.all_stories.map(s => ({ type: "story", id: s.id, code: s.code, label: s.i_want || s.code })),
    ...m.all_tests.map(t => ({ type: "test_case", id: t.id, code: t.code, label: t.title })),
  ];
  const rowsHtml = opts.length ? opts.map(o => {
    const key = `${o.type}:${o.id}`;
    return `<label style="display:flex;gap:var(--lg);align-items:flex-start;text-transform:none;letter-spacing:0;color:var(--text);margin:var(--md) 0;cursor:pointer">
      <input type="checkbox" data-k="${key}" ${linked.has(key) ? "checked" : ""} style="width:auto;margin-top:3px">
      <span><span class="mono">${esc(o.code)}</span> ${esc(o.label)}</span></label>`;
  }).join("") : `<div class="muted">No stories or test cases yet — add some first.</div>`;

  modal(`${req.code} — trace`, [
    { type: "static", html: `<div class="muted caption">${esc(req.title)}</div>` },
    { type: "static", html: `<label>Covered by</label>${rowsHtml}` },
  ], async () => {
    const boxes = [...$("#modal-body").querySelectorAll("input[type=checkbox]")];
    const want = new Set(boxes.filter(b => b.checked).map(b => b.dataset.k));
    const links = await api("GET", `/api/links?project_id=${pid}`);
    // remove links this requirement no longer claims
    for (const l of links) {
      for (const [nearId, farT, farI] of [[l.from_id, l.to_type, l.to_id], [l.to_id, l.from_type, l.from_id]]) {
        if (nearId !== req.id) continue;
        if (!["requirement"].includes(l.from_type) && !["requirement"].includes(l.to_type)) continue;
        const key = `${farT}:${farI}`;
        if ((farT === "story" || farT === "test_case") && !want.has(key)) {
          await api("DELETE", `/api/links/${l.id}`).catch(() => {});
        }
      }
    }
    for (const key of want) {
      if (linked.has(key)) continue;
      const [type, id] = key.split(":");
      await api("POST", "/api/links", {
        project_id: pid, from_type: "requirement", from_id: req.id,
        to_type: type, to_id: Number(id),
        relation: type === "test_case" ? "verifies" : "traces_to",
      }).catch(() => {});
    }
    toast(`${req.code} coverage updated`, "ok");
    route();
  });
}

// -- generated documents -------------------------------------------------- //
async function renderDocs(panel, pid, which) {
  which = DOCS.some(([k]) => k === which) ? which : "charter";
  const bar = h(`<div class="row" style="margin-bottom:var(--xxl)"></div>`);
  for (const [k, label] of DOCS) {
    const on = k === which;
    const b = h(`<button class="pill"${on ? ' style="border-color:var(--accent);color:var(--text)"' : ""}>${esc(label)}</button>`);
    b.onclick = () => { location.hash = `#/p/${pid}/docs/${k}`; };
    bar.append(b);
  }
  panel.append(bar);
  setCursor([...bar.children], (i) => { location.hash = `#/p/${pid}/docs/${DOCS[i][0]}`; });
  kb.i = DOCS.findIndex(([k]) => k === which); paintCursor();
  const doc = await api("GET", `/api/projects/${pid}/${which}`);
  const actions = h(`<div class="row between" style="margin-bottom:var(--xl)"><span class="muted caption">generated from tracked data</span><div class="row"><button class="ghost" id="copy">Copy Markdown</button><button class="ghost" id="dl">Download .md</button></div></div>`);
  panel.append(actions);
  const box = h(`<div class="doc"></div>`); box.innerHTML = md(doc.body_md);
  panel.append(box);
  $("#copy", panel).onclick = () => copyText(doc.body_md);
  $("#dl", panel).onclick = () => downloadText(`${which}.md`, doc.body_md);
}

// -- live Omarchy theme --------------------------------------------------- //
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
  drawMark();
}

// Follow the theme live: `omarchy theme set` repaints an open page within a
// few seconds, the way the bar and the terminal follow it. Only while visible.
setInterval(() => { if (!document.hidden) applyTheme(); }, 3000);

// Omarchy's own block icon (icon.txt, read from the installed system), drawn
// one pixel per block in the accent colour: the brand mark and the favicon.
let markRows = null, markLogo = [];
async function drawMark() {
  if (markRows === null) {
    try { const b = await api("GET", "/api/brand"); markRows = b.available ? b.rows : []; markLogo = b.logo || []; }
    catch { markRows = []; }
  }
  const c = $("#mark");
  const wm = $("#wordmark");
  if (wm && !wm.textContent && markLogo.length) { wm.textContent = markLogo.join("\n"); wm.hidden = false; }
  if (!c || !markRows.length) return;
  // A block character is half as wide as it is tall, so two columns make one
  // square pixel.
  const w = Math.ceil(Math.max(...markRows.map(r => r.length)) / 2), hgt = markRows.length;
  c.width = w; c.height = hgt;
  const g = c.getContext("2d");
  g.clearRect(0, 0, w, hgt);
  g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#fff";
  markRows.forEach((row, y) => {
    for (let x = 0; x < w; x++) if ((row[2 * x] || " ") !== " ") g.fillRect(x, y, 1, 1);
  });
  c.hidden = false;
  let link = document.querySelector("link[rel=icon]");
  if (!link) { link = document.createElement("link"); link.rel = "icon"; document.head.append(link); }
  const fav = document.createElement("canvas"); fav.width = fav.height = 32;
  const fg = fav.getContext("2d"); fg.imageSmoothingEnabled = false;
  fg.drawImage(c, 0, Math.floor((32 - 32 * hgt / w) / 2), 32, Math.round(32 * hgt / w));
  link.href = fav.toDataURL("image/png");
}

// -- the menu: one box that goes anywhere and does anything -------------- //
// `:` (or Ctrl-K, even while typing) opens it. Type a few letters of where you
// want to be — "north raid", "inbox", "new task" — and Enter. The shape is
// Walker's (Omarchy's launcher): a box near the top, a filter, a list.
async function paletteItems() {
  const items = [
    { label: "Projects", hint: "p", go: "#/" },
    { label: "Inbox", hint: "i", go: "#/inbox" },
    { label: "Overview: every project on one line", hint: "o", go: "#/overview" },
  ];
  if (kb.onNew) items.push({ label: "New item here", hint: "n", run: () => kb.onNew() });
  items.push({ label: "Keyboard help", hint: "?", run: () => toggleHelp() });
  try {
    for (const p of await api("GET", "/api/projects")) {
      items.push({ label: p.name, hint: p.key, go: `#/p/${p.id}` });
      for (const t of TABS.slice(1)) items.push({ label: `${p.name} › ${tabTitle(t)}`, hint: p.key, go: `#/p/${p.id}/${t}` });
    }
  } catch {}
  return items;
}
function tabTitle(t) { return ({ test_cases: "Tests", trace: "Traceability", raid: "RAID", action_items: "Actions" })[t] || titleize(t); }

// subsequence match, scored: earlier, contiguous and word-start hits rank first
function fuzzy(q, s) {
  if (!q) return { score: 0, hits: [] };
  const lq = q.toLowerCase(), ls = s.toLowerCase(), hits = [];
  let score = 0, j = 0, last = -2, scattered = false;
  for (const word of lq.split(/\s+/).filter(Boolean)) {
    let found = false;
    for (let i = j; i < ls.length; i++) {
      if (ls.startsWith(word, i)) {
        for (let n = 0; n < word.length; n++) hits.push(i + n);
        score += (i === 0 || /[\s›·:-]/.test(ls[i - 1]) ? 10 : 3) - Math.min(i - last, 20) / 10;
        last = i + word.length; j = last; found = true; break;
      }
    }
    if (!found) {
      scattered = true;
      for (const ch of word) {                       // fall back to a scattered match
        const i = ls.indexOf(ch, j);
        if (i < 0) return null;
        hits.push(i); score += i === last + 1 ? 2 : 0.5; last = i; j = i + 1;
      }
    }
  }
  return { score: score - s.length / 100, hits, scattered };
}

async function openPalette() {
  if ($("#pal")) return;
  const items = await paletteItems();
  const box = h(`<div id="pal" role="dialog" aria-label="Menu"><div class="pal-box">
    <input type="text" placeholder="Go to or do…" aria-label="Go to or do" autocomplete="off" spellcheck="false">
    <ul role="listbox"></ul></div></div>`);
  const input = box.querySelector("input"), ul = box.querySelector("ul");
  let shown = [], sel = 0;
  const close = () => { box.remove(); };
  const pick = (it) => { close(); if (!it) return; if (it.go) location.hash = it.go; else it.run(); };
  const mark = (s, hits) => { const set = new Set(hits); return [...s].map((c, i) => set.has(i) ? `<mark>${esc(c)}</mark>` : esc(c)).join(""); };
  const render = () => {
    const q = input.value.trim();
    shown = items.map(it => ({ it, m: fuzzy(q, it.label + " " + it.hint) }))
      .filter(x => x.m).sort((a, b) => b.m.score - a.m.score);
    // when some items match every word as written, letters scattered across
    // other items are noise: show those only if nothing matches properly
    if (shown.some(x => !x.m.scattered)) shown = shown.filter(x => !x.m.scattered);
    shown = shown.slice(0, 60);
    sel = Math.min(sel, Math.max(0, shown.length - 1));
    ul.innerHTML = shown.length ? "" : `<li class="pal-empty">Nothing matches.</li>`;
    shown.forEach((x, n) => {
      const li = h(`<li role="option"${n === sel ? ' class="on" aria-selected="true"' : ""}><span>${mark(x.it.label, x.m.hits.filter(i => i < x.it.label.length))}</span><span class="pal-k">${esc(x.it.hint)}</span></li>`);
      li.onclick = () => pick(x.it);
      ul.append(li);
    });
    ul.children[sel]?.scrollIntoView({ block: "nearest" });
  };
  input.oninput = () => { sel = 0; render(); };
  input.onkeydown = (e) => {
    e.stopPropagation();                     // nothing typed here reaches the page behind
    const down = e.key === "ArrowDown" || (e.ctrlKey && (e.key === "j" || e.key === "n")) || (e.key === "Tab" && !e.shiftKey);
    const up = e.key === "ArrowUp" || (e.ctrlKey && (e.key === "k" || e.key === "p")) || (e.key === "Tab" && e.shiftKey);
    if (down || up) { e.preventDefault(); e.stopPropagation(); sel = (sel + (down ? 1 : -1) + shown.length) % Math.max(1, shown.length); render(); }
    else if (e.key === "Enter") { e.preventDefault(); pick(shown[sel]?.it); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  };
  box.onclick = (e) => { if (e.target === box) close(); };
  document.body.append(box);
  render();
  input.focus();
}

// Omatree's commit pop — tactile feedback on press, never an idle flourish.
function splash(el) {
  if (!el) return;
  el.classList.remove("splash"); void el.offsetWidth; el.classList.add("splash");
}
document.addEventListener("pointerdown", (e) => {
  const t = e.target.closest("button.primary, .brand");
  if (t) splash(t);
}, { passive: true });

// -- router --------------------------------------------------------------- //
function resetKb() {
  kb.items = []; kb.i = -1; kb.activate = null;
  kb.onTab = null; kb.onTabIndex = null; kb.onNew = null; kb.onSearch = null; kb.onKey = null;
}

// A link into a filtered list: `#/p/3/plan?tasks.status=blocked&tasks.q=Dana`.
// Each `module.group=value` is loaded into that module's filter state — the
// same state the chips and the search box write — and then the query is taken
// off the address, so the chips stay free to change it afterwards.
function takeHashFilters() {
  const raw = location.hash || "";
  const at = raw.indexOf("?");
  if (at < 0) return;
  const fresh = new Set();
  for (const [k, v] of new URLSearchParams(raw.slice(at + 1))) {
    const dot = k.indexOf(".");
    const mod = k.slice(0, dot), group = k.slice(dot + 1);
    if (dot < 1 || !group || !MODULES[mod]) continue;
    if (!fresh.has(mod)) { filterState[mod] = {}; fresh.add(mod); }
    filterState[mod][group] = v;
  }
  history.replaceState(null, "", raw.slice(0, at));
}

function route() {
  resetKb();
  takeHashFilters();
  const m = (location.hash || "#/").slice(1).split("/").filter(Boolean);
  if (m[0] === "overview") return viewOverview().catch(showErr);
  if (m[0] === "inbox") return viewInbox().catch(showErr);
  if (m[0] === "p" && m[1]) return viewProject(m[1], m[2], m[3]).catch(showErr);
  if (m[0] === "s" && m[1]) return viewSpaceDigest(m[1]).catch(showErr);
  return viewProjects().catch(showErr);
}
function showErr(e) {
  app.innerHTML = "";
  app.append(h(`<div class="crumbs"><a href="#/">Projects</a> / error</div>`));
  const box = h(`<div class="errpage">
    <div class="err">${esc(e.message || "Something went wrong.")}</div>
    <div class="row"><button class="primary" id="err-retry">Retry</button><a href="#/">Back to projects</a></div>
  </div>`);
  app.append(box);
  $("#err-retry").onclick = () => route();
  resetKb();
}

addEventListener("hashchange", route);
addEventListener("focus", applyTheme);
document.addEventListener("visibilitychange", () => { if (!document.hidden) applyTheme(); });
(async () => {
  await applyTheme();
  drawMark();          // also without a theme to follow: the icon has its own source
  try { const meta = await api("GET", "/api/meta"); $("#ver").textContent = "v" + meta.version; $("#foot-ver").textContent = `omabench v${meta.version}`; } catch {}
  route();
})();
