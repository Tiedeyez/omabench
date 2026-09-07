A business analyst's workbench that runs on your own machine. Projects,
requirements, traceability, RAID, stakeholders, meetings and the documents that
fall out of them — one `git clone`, no dependencies, no build step, no account.

```sh
python3 -m omabench demo     # a fictional project to explore
python3 -m omabench serve    # http://127.0.0.1:7790
```

## What's in it

- **Projects** — charter, scope, sponsor, status roll-up
- **Requirements** — `REQ-` register with MoSCoW priority, type, a status
  workflow, rationale and acceptance criteria
- **Stories & test cases** — the backlog and the verification side
- **Traceability** — a coverage matrix that reads a link from *either* end, so a
  requirement finds its stories and tests however you drew them. A requirement
  counts as traced only when it has both a story **and** a test; everything else
  is listed as a gap
- **RAID log** — risks, assumptions, issues and decisions, own code sequences,
  sorted by impact
- **Stakeholders** — register plus the influence/interest quadrants and RACI
- **Meetings** — `ACTION: do the thing @owner due 2026-09-12` in your notes
  becomes a tracked action item, idempotently
- **Seven generated documents** — charter, requirements register, traceability
  matrix, RAID log, stakeholder register, status report, and a **BRD** that
  assembles them into the thing a sponsor signs

## Spaces — personal vs shared

Projects live in a *space*. `personal` is reserved and private; any other space
has a shareable digest. `GET /api/spaces/<key>/digest` returns **403 for
`personal` by name**, so a shared surface — a chat bot, a webhook — cannot reach
private work even if it asks. Containment is in the server, not in the caller's
discipline.

## Keyboard-native

The Omarchy shell's own bindings: `hjkl` and arrows to move, `Enter`/`Space` to
open, `Tab`/`Shift-Tab` and `1`–`9` across tabs, `n` to add, `/` for filters,
`Escape` to dismiss, `?` for the list. The keyboard cursor renders with the
shell's `hover-cursor` treatment — one state, two ways of reaching it.

## It wears your theme

On Omarchy it reads the live theme in place — palette from `colors.toml`,
control-state alphas and the type scale from `shell.toml`, corner radius from
the compositor — and repaints when you run `omarchy theme set`. Elsewhere it
falls back to its own palette. The chrome is the foreground colour composited at
low alpha rather than a fixed set of greys, which is what lets a strict
monochrome theme read correctly.

## Optional integrations

Neither is required; both no-op cleanly when absent.

- `omabench service install` — a systemd `--user` unit so it survives reboots
- `omabench tailscale serve` — reach it from your phone at
  `https://<your-host>/bench`, tailnet-only (never Funnel; there's no auth of
  its own, so the tailnet is the boundary)

## Requirements

Python 3.11+. That's the whole list.

---

MIT © Tiedeyez
