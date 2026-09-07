# Changelog

Every release here is a real `git log` you can read yourself.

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
