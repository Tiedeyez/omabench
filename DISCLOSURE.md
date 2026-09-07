# What Omabench does to your computer

A screenshot tells you what something looks like, not what it can reach. This
file tells you what Omabench actually is, what it runs, and everything it
touches — so you can decide before you install it, and check the claims against
the source afterwards.

Every path and command below is greppable in this repository. If you find
something here that the code contradicts, that is a bug — please open an issue.

## What it is

A **local application**, not an Omarchy shell plugin. You start it yourself and
it stops when you stop it. It is a Python program that serves a web page to your
own browser.

It runs **with your user account's access**, the same as any script you run.
There is no sandbox. That is true of most software you install, but it is worth
saying plainly rather than leaving you to assume it from a small screenshot.

## What it needs

Python 3.11 or newer. Nothing else. No pip install, no npm, no build step, no
account, no API key.

## What it writes

| Path | When | What |
|---|---|---|
| `$XDG_DATA_HOME/omabench/omabench.db` (default `~/.local/share/omabench/omabench.db`) | always | your projects, requirements, RAID, everything. One SQLite file. Plus `-wal`/`-shm` alongside it while running |
| `~/.config/systemd/user/omabench.service` | only if you run `omabench service install` | a user service so it restarts with your session. `omabench service uninstall` removes it |
| a path you name | only when you run `omabench export -o <path>` | a JSON copy of one project, written exactly where you asked |

That is the complete list. It writes nowhere else — not to `/etc`, not to
`/usr`, not outside your home directory, and never with `sudo`.

Override the database location with `--db <path>` or `OMABENCH_DB`.

## What it reads

Only its own database, its own files in this repository, and — on Omarchy — the
active theme, so the interface matches the rest of your desktop:

- `~/.local/state/omarchy/current/theme/colors.toml`
- `~/.local/state/omarchy/current/theme/shell.toml`
- `~/.local/state/omarchy/current/theme/hyprland.lua`
- `~/.local/state/omarchy/current/theme.name`

Read-only, colours and sizes only. If those files are absent, Omabench uses its
own palette and nothing changes. It does not read your documents, your other
projects, your shell history, or anything else on the machine.

## What other programs it runs

Two, both only when you explicitly ask, and neither on startup:

| Command | Triggered by |
|---|---|
| `systemctl --user …` | `omabench service install` / `uninstall` |
| `tailscale …` | `omabench tailscale serve` / `status` / `off` |

It never invokes a shell, never runs anything it downloads, and never executes
anything from the database.

## Network

By default it **binds to `127.0.0.1` only** — loopback, reachable from your
machine and nothing else. The web page talks to that local server and to
nothing else: no CDN, no fonts from the internet, no analytics, no telemetry, no
crash reporting, no update check. Omabench makes **zero outbound connections**.

If you run `omabench tailscale serve`, your own Tailscale reverse-proxies the
loopback server onto **your tailnet** — your devices only. It is never exposed
with Funnel (the public option), because Omabench has no login of its own. If
you point `--host` at a non-loopback address you are publishing an
unauthenticated app on that network; do it only behind something that
authenticates.

## Your data

Stays in that one SQLite file on your disk. Nothing is uploaded, synced,
shared, or phoned home. There is no account and no server of ours to reach.
To take a backup, copy the file. To delete everything, delete the file.

**One sharing feature, and how it is bounded.** Projects live in a *space*.
`personal` is private; other spaces have a digest a shared surface (a chat bot,
say) can read. The digest endpoint **refuses the `personal` space by name with a
403** — the server enforces it, so a caller cannot reach private projects even
by asking for them. See `_spaces` and `space_digest` in the source.

## What it does not do

No auto-update. No background daemon unless you install the service yourself. No
password, keyring, or credential access. No camera, microphone, location, or
clipboard reading. No file access outside the paths listed above. No code
execution from data.

## Who maintains it

Tiedeyez. MIT licensed. The whole thing is about 2,000 lines of dependency-free
Python plus one HTML page — small enough that you can read it before trusting
it, which is the point.

## Check it yourself

```sh
grep -rn "subprocess\|urlopen\|socket\|open(" omabench/   # every process, network and file call
python3 -m omabench serve                                 # then: ss -tlnp | grep 7790
```
