# Omabench 0.3.0

A personal project management suite for Omarchy. It runs on your own machine:
one `git clone` or `omarchy plugin add`, Python 3.11+, no dependencies, no build
step, no account, no network calls. This is the first public release.

```sh
omarchy plugin add https://github.com/Tiedeyez/omabench --enable
# or, anywhere Python runs:
git clone https://github.com/Tiedeyez/omabench && cd omabench
bin/omabench demo     # a fictional project to explore
bin/omabench serve    # http://127.0.0.1:7790
```

## New in 0.3.0

- **An inbox for the decisions your coding agents need from you.** An agent
  files a question with `omabench ask` instead of asking in a chat that ends;
  you answer in the Inbox (`i`), from the CLI, or from the bar widget's count;
  the agent collects the answer with `omabench answers` on its next run.
  `omabench skill install` teaches Claude Code, Codex and other agents the
  workflow. An ask is an ordinary RAID decision, so it shows in the RAID log,
  the dashboard and the BRD.
- **An Omarchy plugin.** A bar widget counts the decisions waiting on you and
  opens the inbox, starting the app if it is not running.
- **Omarchy's pixel grain.** Pixel frames, bars that fill as cells, ordered
  dithers, block-character meters and status glyphs, box-drawing rules, and
  Omarchy's own icon and wordmark (read from your system, not shipped). Every
  colour comes from your live theme, and an open page repaints within seconds
  of `omarchy theme set`.
- **Keyboard first.** `:` or `Ctrl-K` opens a menu that goes anywhere ("north
  raid", Enter). `i` `o` `p` for inbox, overview, projects. In the inbox,
  `1`-`9` answers with that option.
- **A dashboard** that answers "where does this stand?" on one screen, with
  every figure linked to the list it was counted from, and an all-projects
  overview.
- **A timeline rebuilt as an instrument:** dependencies as circuit traces, a
  lit critical path, milestone gates, a NOW beam, a readout strip.
- Task commands in the CLI, inline grid editing, an activity log, project
  export and import, a demo dated from the day you seed it.

## Fixed

- Dependency arrows on the timeline ran backwards.
- The RAID form could not set a decision to "decided".

## Security

Found in a review before this first release, and fixed:

- Any web page open in your browser could send writes to the local server, and
  a DNS-rebinding page could read it. The server now answers only to its own
  `Host`, refuses cross-site writes, accepts only JSON bodies, caps body size
  and sends a Content-Security-Policy.
- Several table columns drew stored text as HTML. Every cell is now escaped.
- Importing a crafted project file could inject SQL through its keys. Import
  now keeps only real column names.

## What it does to your computer

[DISCLOSURE.md](DISCLOSURE.md) lists every file it writes, every file it reads,
every program it runs and what it sends over the network (nothing).

## Upgrading

The database upgrades itself in place (schema v5, additive). Copy
`~/.local/share/omabench/omabench.db` first if you want a backup.

Full detail: [CHANGELOG.md](CHANGELOG.md).
