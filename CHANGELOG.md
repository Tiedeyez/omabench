# Changelog

Every release here is a real `git log` you can read yourself.

## 0.3.2 — 2026-12-05

"It could not check" is no longer reported as "it is fine". The first item is
from the marketplace's second review; the rest were found by reading the same
two modules for the same mistake.

- **`omabench tailscale off` could report success without knowing.** A missing
  `tailscale` CLI or a failed `tailscale serve status` was read as "no routes",
  so `off` said the route was absent or removed when it had verified neither.
  An unreadable status is now its own state: `off` changes nothing and returns
  an error, both before the removal and when confirming it afterwards.
  `omabench tailscale status` exits non-zero when the status cannot be read.
- `omabench tailscale serve` reports success only when the Serve status shows
  the route serving the right target, not on the command's exit code alone.
- Every `tailscale` and `systemctl` call has a timeout; one that hangs is an
  error rather than a frozen CLI.
- `omabench service uninstall` printed "service removed" whatever happened. It
  now reports each failure (could not disable, still active, could not remove
  the file) and exits non-zero. `service install` reports a failed
  `daemon-reload` or `enable`. Neither touches an `omabench.service` unit file
  that Omabench did not write.

## 0.3.1 — 2026-12-05

Both found by the Omarchy marketplace's review of 0.3.0.

- **`omabench tailscale off` could remove unrelated Tailscale routes.** When
  removing the Omabench path failed, it fell back to `tailscale serve reset`,
  which clears every Serve route on the machine, and it reported success either
  way. It now touches only its own path, never resets, exits non-zero with the
  reason when the path cannot be removed, and reports success only once the
  mount is confirmed gone. Thanks to the marketplace reviewer who caught it.
- The manifest description was over the marketplace's 500-character limit. It
  is shorter, says that connecting agents is a step you run yourself, and a
  test now holds every manifest field to its limit.

## 0.3.0 — 2026-12-05

The first public release.

### The look: Omarchy's pixel grain

Omabench is now a personal project management suite that looks like it belongs
on Omarchy.

- **Pixel chrome.** Cards, controls, sheets and toasts get pixel frames (the
  corner pixel knocked out); progress bars fill as cells; the diagonal hatching
  is replaced by ordered dithers on a 2px grid; milestones are stepped pixel
  diamonds; the keyboard cursor is a solid block.
- **Omarchy's icon as the brand mark and favicon**, read at run time from the
  installed `icon.txt` and drawn in the accent colour (not shipped in this repo).
- **The theme follows live**: an open page repaints within seconds of
  `omarchy theme set`, not only when the window regains focus.

### Timeline: fixed, and rebuilt as a flight-deck display

- **Fixed: dependency arrows ran backwards.** They were drawn from the
  dependent task's end to its dependency's start, so they slashed diagonally
  through the bars. They now leave the dependency's end and enter the
  dependent's start, routed as right-angle circuit traces; a task that starts
  before its dependency is due gets a dashed warning trace that doubles back.
- A readout strip (span, T-minus to target, tracks, critical path, conflicts),
  a scanline field with bracketed corners, full-height grid, milestone gates,
  a labelled NOW beam, numbered rows with readable labels, bars built of cells
  with their duration beside them.
- The critical path is lit: it glows and a pulse runs along its traces. That
  is the one idle animation in the app; it stops under prefers-reduced-motion.

### ASCII

Block characters carry the small things, in the web UI and the CLI alike:

- **Meters** (`████░░░░`) on every project card, on the dashboard's done and
  traced tiles, and in `omabench project dashboard` and `omabench overview`.
- **A density glyph on every status** (`█` done, `▓` moving, `▒` stuck, `░`
  not begun), the same ramp the dithers use; decoration only, the word stays.
- **Box-drawing rules** run out from every heading; the breadcrumb, the active
  tab and empty states get block markers; inbox options show their key (`[1]`).
- **Omarchy's block wordmark** (`logo.txt`, read at run time) in the footer,
  and the brand mark is half as big again.

### Keyboard first

- **The menu** (`:` or `Ctrl-K`, which works even while typing): fuzzy-jump to
  any project, any project's tab, the inbox or the overview, or run "new item
  here". Walker's shape; arrows, `Ctrl-J`/`Ctrl-K` or `Tab` to move.
- **Go-keys:** `i` inbox, `o` overview, `p` projects.
- **The inbox by keys:** `1`–`9` answers with that option, `a` types an answer,
  `x` drops it.

### The asks inbox

Coding agents ask for decisions in their chat, and the question dies with the
chat. Now they have somewhere to put it.

- **`omabench ask <project> "<question>" --options "A|B" --why ... --by <agent>`**
  files a decision for you. It is an ordinary RAID decision (`DEC-00N`) with two
  new fields, who asked and the options offered, so it appears in the RAID log,
  dashboard and BRD like any other. Filing the same open question again returns
  the waiting one, so a retrying agent cannot flood you.
- **The Inbox** (web UI, `i`, and `omabench inbox`): every open decision across
  every project, longest-waiting first, with one-click option buttons, a box for
  anything else, and Drop. Late ones say so.
- **`omabench answers --by <agent> [--since ISO]`** is how the asker collects
  your answers. However a decision gets settled (inbox, RAID form, CLI), the
  time is stamped (`answered_at`) so it reaches the asker; reopening clears it.
- **`omabench skill install`** teaches Claude Code, Codex and other agents when
  to ask, how to collect answers, and the task commands below. It never
  overwrites a skill it did not write.
- **Task commands:** `omabench task add|done|set`, `omabench tasks [project]
  [--open] [--json]`, so agents can keep tasks current without the web UI.
- **`omabench badge`** and **`omabench open --start --to inbox`**.
- Schema v5 (additive): `raid.options`, `raid.asked_by`, `raid.answered_at`.
- The RAID form can now set a decision to **decided**, which the dashboard
  already counted as settled but the form could not choose.

### Omarchy plugin

The repository is now an Omarchy plugin (`tiedeyez.omabench`): `manifest.json`
at the root and a bar widget that shows how many decisions are waiting on you,
opens the inbox on click (starting the app if needed) and lists what is waiting
on right-click. `bin/omabench` runs the app from wherever the checkout lives.

### Security

Found in a review before the first public release:

- **Cross-site requests to the loopback server.** Any web page you had open
  could send writes to `127.0.0.1:7790`, and a DNS-rebinding page could read it.
  The server now answers only to its own `Host`, refuses writes whose `Origin`
  or `Sec-Fetch-Site` says another site, requires `application/json` bodies, and
  sends a Content-Security-Policy (own scripts only, hash-pinned boot script,
  no framing), `nosniff` and `no-referrer`.
- **Unbounded request bodies.** Bodies over 8 MiB are refused unread; a
  malformed `Content-Length`, non-JSON or non-object body is a clean 4xx.
- **Stored text drawn as markup.** Sixteen table columns (owner, assignee,
  role, org, attendees, meeting title and others) put what was typed into the
  page unescaped, so a field containing HTML became live HTML. The
  Content-Security-Policy stopped it running, but it is fixed at the source:
  every cell is escaped, a test fails if one is not, and a sweep with a payload
  in every field of every module found nothing left.
- **Import trusted the file's keys as column names.** A crafted export could
  put SQL into the `INSERT`'s column list. Import now keeps only the table's
  real columns and rejects rows that are not objects.

### Dashboard

The first tab of a project used to be eight counts. It is now the answer to
"where does this stand?" — on one screen, from rows the app already holds.
Nothing new is stored and nothing new is asked of you.

- **Progress.** Tasks, requirements and stories as one bar each: done, in
  progress, blocked, not started. Rejected and deferred requirements are *set
  aside* — shown, but not counted as unfinished work, so the percentage is of
  what is still wanted.
- **Milestones on a timeline.** A row each, so every one has its name and its
  date in words, with a track that places them in time against a rule for
  today. Hit, missed, at risk, due soon, planned — and **overdue**, which is a
  milestone whose date has passed and which nobody has marked hit or missed.
- **Overdue, and due in the next 14 days.** Open tasks, milestones, action
  items and RAID items in one list each, oldest first, with who owns it.
- **Test cases by status** and **requirement coverage**. Coverage is the
  traceability matrix's own rule — a story *and* a test — plus which half is
  missing where it is not met. One definition of "traced", now three
  renderings.
- **Risks and issues by impact**, the highest first, and **decisions waiting**
  with who they are waiting on and for how long.
- **Workload by assignee** — open tasks on one scale for everyone, overdue
  count, open actions. Names are grouped exactly as they were typed.
- **All projects on one line** (`Overview` on the projects page): progress,
  next milestone, overdue, open risks and issues.

Three decisions shaped it:

- **Every figure is a link to the list it was counted from**, and is counted by
  the *stored* status, so the number and the list cannot disagree. That needed
  links into a filtered list — `#/p/3/plan?tasks.status=blocked` — which the
  router now understands for every module table. A status the app does not
  know (the API has never policed them) is counted and shown rather than
  dropped: the totals always add up to the number of rows.
- **Colour never carries a meaning alone.** Each state is a colour *and* a
  texture, with its name and its count beside it. Marks are SVG rather than CSS
  backgrounds because browsers drop backgrounds on paper — and there is a print
  layout now, black on white whatever theme the screen is wearing.
- **Text is held to WCAG AAA (7:1).** Inside the dashboard nothing uses the
  palette's muted ink; hierarchy comes from size and weight instead. That is
  measured on the built-in palette; under a live Omarchy theme the dashboard is
  as legible as that theme's own text colour on its own background.

Also:

- `GET /api/projects/<id>/dashboard` and `GET /api/overview[?space=<key>]`
  return what the screens draw. `omabench project dashboard <project>` and
  `omabench overview` print it; `--json` on either gives the same payload.
- **Spaces.** The overview serves exactly the projects `GET /api/projects`
  already serves, with the same `space` filter. Nothing was added under
  `/api/spaces/`, where the private space is refused by name — the shared
  digest is still the only thing a shared surface is given.
- On the dashboard `j`/`k` walk the links in reading order and focus follows
  the cursor, so a screen reader hears where it went and `Enter` opens it.
- The RAID list can filter by impact. A filter that has no chip of its own (a
  link asking for *delivered* requirements) gets one while it is in force.
- The tab strip scrolls in a narrow window instead of pushing the page
  sideways.
- The demo project gained a decision that is still waiting on its sponsor.
- `#/p/<id>/overview` still opens the first tab.

### Usability & navigation pass

Every button and action taken through the UI now confirms itself, and walking a
long list no longer means a modal per row.

- **Live text filter** on every module table. Type to narrow the rows already on
  screen — instant, keeps focus, combines with the chip filters. `/` focuses it,
  `Escape` clears it, `Enter` opens the first match. The row count shows
  `N of M (filtered)` with a **clear** affordance.
- **Toasts.** A save, delete, inline edit, copy, export or import now says so —
  bottom-right on desktop, top on mobile, click or wait to dismiss. No idle
  chatter; only after an action lands.
- **Native date pickers.** Every `YYYY-MM-DD` field is a real date input now.
- **Delete a project** from the charter sheet (type the name to confirm — it
  cascades). **Import a project** from the projects list (the file picker the
  export always implied).
- **Unsaved-changes guard** — editing a sheet then dismissing it asks first.
- **Milestones** stat on the overview now links to the Plan tab like the others.
- **Download .md** beside every *Copy Markdown*, for the generated docs and the
  shared digest.
- **Errors keep a way back** — a failed route shows Retry + Back instead of
  replacing the page with red text.

### Smartsheet study

Studied against Smartsheet, Jira and Azure DevOps, then took the three things
that were actually missing rather than the ones that demo well.

- **Inline cell editing.** Smartsheet's central idea is that the grid *is* the
  editor. A modal per row is fine for authoring one requirement and punishing
  for walking fifty and flipping a status. Priority, status, impact, influence
  and interest now edit in place — click the cell, or land on it with the
  keyboard. `Enter` commits, `Escape` abandons. The row sheet still exists for
  the prose.
- **Timeline** on the Plan tab. Milestones draw as diamonds, tasks with a start
  *and* a due date draw as bars, and a task with only a due date draws as the
  point it actually is rather than inventing a duration nobody entered. Tick
  granularity follows the span — days, weeks or months — because a fortnight-long
  plan crosses no month boundary and a month-ticked axis would be blank. Tasks
  gained `start_date` (migration 4) to make this honest.
- **Activity log** (migration 3). Smartsheet keeps cell history and Jira keeps
  an issue history for the same reason a BA needs one: *"when did REQ-003 become
  in-progress, and what was it before?"* was unanswerable. One row per changed
  field, so the log reads as a sentence. Prose bodies — detail, notes,
  acceptance criteria — are deliberately **not** logged: recording every
  keystroke of a textarea buries the state changes people actually look for.


- **Milestones and tasks** have a screen at last — they had schema and showed up
  in the charter and status report, but there was no way to add one. Both live
  on one **Plan** tab, because a task without its milestone is half a thought.
- **Export and import.** `omabench export <project> -o file.json` writes a
  complete, re-importable copy — every row and every traceability link, not a
  report. `omabench import file.json` restores it, remapping every id so a
  restore can sit beside the original without colliding. A tool that holds your
  data owes you a way to take it out.
  - `DISCLOSURE.md` updated in the same commit: export writes to a path you
    name, which is a new write path and belongs in the list.

## 0.2.0 — 2026-09-07

Feature complete: every planned module now works across the UI, the CLI and the
API, and the generated documents are built from the same rows.

- **Stories and test cases** — the backlog and the verification side.
- **Traceability** — a typed `link` between any two records is the spine. The
  coverage matrix reads a link from *either* end, so a requirement finds its
  stories and tests however the analyst happened to draw them. A requirement
  counts as traced only when it has both a story and a test; everything else is
  listed as a gap. Link and unlink from the matrix itself.
- **RAID log** — risks, assumptions, issues and decisions, each with its own
  code sequence (RSK-/ASM-/ISS-/DEC-), sorted by impact.
- **Stakeholder register** — influence/interest with the four-quadrant grid
  (manage closely / keep satisfied / keep informed / monitor) and RACI.
- **Meetings** — `ACTION:` lines in the notes become tracked action items, with
  `@owner` and `due YYYY-MM-DD` parsed out. Re-saving notes never duplicates or
  resurrects an action you have since closed.
- **BRD** — the charter, stakeholders, requirements, traceability and RAID
  assembled into the document a sponsor signs. Seven generated documents in all.
- The UI is one generic module renderer driven by a declaration per module, so a
  new module is a data entry rather than another screen's worth of code.
- **Keyboard-native**, using the Omarchy shell's own bindings (`Ui/PanelKeyCatcher.qml`):
  `hjkl` and arrows to move, `Enter`/`Space` to open, `Tab`/`Shift-Tab` and `1`–`9`
  between tabs, `n` to add, `/` for filters, `Escape` to dismiss, `?` for the list.
  The keyboard cursor renders with the shell's `hover-cursor` treatment — that
  token covers "mouse hover AND the panel keyboard cursor", so it is one state
  reached two ways rather than a second thing to style.
- **`omabench demo`** seeds a fictional project (Northwind Returns Portal) so a
  fresh install has something real to explore. It is deliberately unfinished —
  untested requirements, an open risk, a red mobile test — because a tidy demo
  hides the one thing a traceability matrix is for.

Also in this release:

- **Requirements module.** A per-project register — capture requirements with a
  MoSCoW priority, type (functional / nonfunctional / business / transition /
  constraint), status workflow (proposed → approved → in_progress → delivered →
  verified, plus rejected / deferred), rationale, acceptance criteria, and the
  stakeholder who raised it. Filterable table in the project view; add / edit /
  delete inline.
- **Requirements Register** generated document (`project register` on the CLI,
  the Register tab in the UI) — a MoSCoW-ordered table plus the detail and
  acceptance criteria for every requirement that has them.
- List endpoints now take any column as an `=` filter
  (`/api/requirements?project_id=1&priority=must&status=approved`).
- **Tailscale integration** (`omabench tailscale serve|status|off`). Mounts the
  loopback server on the tailnet at `https://<host>/bench` via
  `tailscale serve --set-path` — tailnet-only, never Funnel. No-ops with a clear
  message when the `tailscale` CLI isn't present.
- **SPA is mount-path-safe.** It sets `<base href>` from `location.pathname` and
  uses relative URLs, so it works at `/` and at `/bench`. The server also strips
  a known mount prefix defensively for proxies that don't.
- **systemd --user service** (`omabench service install|uninstall`, Linux) so the
  server keeps running across reboots. Optional; the app runs fine started by hand.
- `omabench/integrations/` holds all of the above — none of it is required to
  run the core.

## 0.1.0 — 2026-09-07

First cut. The foundation and the Projects module, working end to end across
the web UI, the CLI, and the JSON API.

- **Data core.** SQLite store with a linear migration list; the full v1 schema
  for every planned module (projects, stakeholders, requirements, stories, test
  cases, RAID, milestones, tasks, meetings, action items, a typed `link` table
  for traceability, generated documents). Stdlib only.
- **Projects.** Create, edit charter fields (problem / objectives / scope /
  sponsor / dates), status, an overview with live counts.
- **Generated reports.** Project charter and status report, built deterministically
  from the tracked rows, as Markdown — viewable in the UI, `project charter` /
  `project status` on the CLI.
- **Server.** Stdlib `http.server`, loopback by default, serves the SPA and a
  JSON API under `/api/`. One SQLite connection, serialised.
- **CLI.** `serve`, `init`, `projects`, `project add|show|charter|status`,
  `req add`, `reqs` — all routed through the same API layer as the UI.
