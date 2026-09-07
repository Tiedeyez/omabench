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

The database lives at `$XDG_DATA_HOME/omabench/omabench.db`
(`~/.local/share/omabench/omabench.db`), or set `OMABENCH_DB` / `--db`.

## Status

Early. **Projects + charter + status report** work end to end (UI, CLI, API).
Requirements, traceability, RAID, stakeholders, meetings, and the Substrate
integration layer are on the way — see [CHANGELOG.md](CHANGELOG.md).

## Modules

| Module | State |
|---|---|
| Projects — charter, scope, milestones, status rollup | ✅ v0.1 |
| Requirements — REQ register, MoSCoW, acceptance criteria | schema in, UI next |
| Traceability — requirements ↔ stories ↔ tests + matrix | schema in |
| RAID log — risks / assumptions / issues / decisions | schema in |
| Stakeholders — register, influence/interest, RACI | schema in |
| Meetings — notes → action items | schema in |
| Reports — charter, status, BRD, traceability export | charter + status ✅ |
| Substrate integration — OKE, 7777, bar widget | planned |

## License

MIT © Tiedeyez
