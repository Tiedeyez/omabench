# Omabench

A business analyst's workbench — projects, requirements, traceability, RAID,
stakeholders, meetings, and generated reports, in one local tool.

- **Standalone.** Stdlib-only Python (3.11+), SQLite, no build step, no
  dependencies. `python3 -m omabench serve` and open a browser.
- **Yours.** The database is a single file on your machine. Nothing phones home.
- **Scriptable.** Every UI action is also a CLI command and a JSON API call.

On a machine running [the Substrate](https://github.com/Tiedeyez) it grows
optional whole-system wiring — see `omabench/integrations/` (not yet built).

## Quick start

```sh
git clone https://github.com/Tiedeyez/omabench
cd omabench
python3 -m omabench init          # create the database
python3 -m omabench serve         # http://127.0.0.1:7790
```

CLI:

```sh
python3 -m omabench project add "ACME Portal" --summary "Customer self-service portal"
python3 -m omabench req add acme-portal "User can reset their password" --priority must
python3 -m omabench reqs acme-portal
python3 -m omabench project charter acme-portal    # Markdown to stdout
python3 -m omabench project status  acme-portal
```

Your data is yours, and there is a door out:

```sh
python3 -m omabench export <project> -o project.json   # complete, re-importable
python3 -m omabench import project.json                # restores it, links intact
```

The export is the whole project, not a report — requirements, stories, tests,
RAID, stakeholders, meetings, actions, milestones, tasks and the traceability
links between them. Import remaps every id, so a restore can sit alongside the
original without colliding with it.

The database lives at `$XDG_DATA_HOME/omabench/omabench.db`
(`~/.local/share/omabench/omabench.db`), or set `OMABENCH_DB` / `--db`.

## What it does to your computer

**[DISCLOSURE.md](DISCLOSURE.md)** — every file it writes, every file it reads,
every other program it runs, and what it sends over the network (nothing).

The short version: one SQLite file in `~/.local/share/omabench/`, read-only
access to your Omarchy theme colours, loopback-only networking, zero outbound
connections, no telemetry, no auto-update. It runs with your user account's
access, like any script you run — there is no sandbox, and that is worth saying
plainly rather than leaving you to infer it from a screenshot.

## Try it in ten seconds

```sh
python3 -m omabench demo          # seeds a fictional project, gaps and all
python3 -m omabench serve
```

The demo project is deliberately unfinished — some requirements have no test
case, a risk is open, the mobile test is red. A tidy demo teaches nothing; the
point of a traceability matrix is that it shows you the gaps.

## Keyboard

Omabench is keyboard-native, using the same bindings as the Omarchy shell:

| | |
|---|---|
| `j` `k` · `↓` `↑` | move the cursor |
| `g` `G` | first / last row |
| `Enter` `Space` | open the row |
| `n` | new item in this view |
| `h` `l` · `←` `→` · `Tab` | previous / next tab |
| `1`–`9` | jump straight to a tab |
| `/` | filters |
| `Escape` | close · back to projects |
| `?` | show this list |

The keyboard cursor is drawn with the shell's `hover-cursor` treatment, because
that token covers exactly this: "mouse hover **and** the panel keyboard cursor".
One state, two ways of reaching it.

## Keep it running / reach it from elsewhere

```sh
python3 -m omabench service install         # systemd --user unit, survives reboot (Linux)
python3 -m omabench tailscale serve         # expose on your tailnet at https://<host>/bench
python3 -m omabench tailscale status        # what's mounted where
python3 -m omabench tailscale off           # remove the mount
```

`tailscale serve` is **tailnet-only** (never Funnel) — Omabench has no auth of
its own, so the tailnet is the boundary. The server still binds loopback;
Tailscale reverse-proxies to it. The SPA works both at `/` (local) and `/bench`
(mounted) — it derives its base path at load. Neither integration is required.

## Status

**Feature complete for v0.2.** Every module below works end to end across the
web UI, the CLI and the JSON API. See [CHANGELOG.md](CHANGELOG.md).

### Spaces — personal vs shared

Projects live in a *space*. `personal` is reserved and private; any other space
has a shareable digest:

```sh
python3 -m omabench spaces
python3 -m omabench digest <space>     # refuses 'personal' outright
```

`GET /api/spaces/<key>/digest` returns **403 for `personal`** by name, so a
shared surface — a chat bot, a webhook — cannot reach private work even if it
asks. Containment is in the server, not in the caller's discipline.

## Modules

| Module | State |
|---|---|
| Projects — charter, scope, status rollup, **spaces** | ✅ |
| Requirements — REQ register, MoSCoW, type, status, acceptance criteria | ✅ |
| Stories & test cases — backlog and verification | ✅ |
| Traceability — requirements ↔ stories ↔ tests, coverage matrix, gaps | ✅ |
| RAID log — risks / assumptions / issues / decisions | ✅ |
| Stakeholders — register, influence/interest grid, RACI | ✅ |
| Meetings — notes with `ACTION:` lines harvested into tracked actions | ✅ |
| Plan — milestones, tasks, and a **timeline** drawn from their dates | ✅ |
| Inline grid editing — change status/priority in the table, not a dialog | ✅ |
| Activity log — every state change, with what it was before | ✅ |
| Export / import — complete, re-importable, links intact | ✅ |
| Reports — charter, register, traceability, RAID, stakeholders, status, **BRD** | ✅ |
| Omarchy theme + tailnet + systemd integrations | ✅ |
| Substrate integration — inherit to the OKE | planned |

## License

MIT © Tiedeyez
