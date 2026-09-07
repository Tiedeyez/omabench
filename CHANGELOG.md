# Changelog

Every release here is a real `git log` you can read yourself.

## Unreleased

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
