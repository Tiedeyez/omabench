"""`omabench skill install` writes SKILL.md for coding agents.

Installed into ~/.agents/skills/omabench/ (the shared, harness-neutral place)
and ~/.claude/skills/omabench/, with the absolute path of this checkout's
`bin/omabench` written in, so the agent runs exactly this copy. Uninstall
removes only a SKILL.md this command wrote (it carries a marker line), never a
folder someone else put there.
"""
from __future__ import annotations

from pathlib import Path

_HERE = Path(__file__).parent
_MARK = "<!-- written by `omabench skill install`; `omabench skill uninstall` removes it -->"
TARGETS = (Path.home() / ".agents" / "skills" / "omabench",
           Path.home() / ".claude" / "skills" / "omabench")


def command() -> str:
    launcher = _HERE.parent.parent / "bin" / "omabench"
    return str(launcher) if launcher.is_file() else "python3 -m omabench"


def text() -> str:
    return (_HERE / "SKILL.md").read_text(encoding="utf-8").replace("OMABENCH", command())


def install() -> list[Path]:
    body = text().rstrip("\n") + "\n\n" + _MARK + "\n"
    done = []
    for d in TARGETS:
        f = d / "SKILL.md"
        if f.exists() and _MARK not in f.read_text(encoding="utf-8", errors="replace"):
            raise SystemExit(f"{f} exists and was not written by Omabench; left alone")
        d.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
        done.append(f)
    return done


def uninstall() -> list[Path]:
    done = []
    for d in TARGETS:
        f = d / "SKILL.md"
        if f.is_file() and _MARK in f.read_text(encoding="utf-8", errors="replace"):
            f.unlink()
            try:
                d.rmdir()
            except OSError:
                pass
            done.append(f)
    return done
