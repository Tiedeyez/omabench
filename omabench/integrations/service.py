"""Install Omabench as a systemd --user service so it keeps running.

Optional and Linux-only; the app runs fine started by hand. `install` writes a
unit to ~/.config/systemd/user/ pointed at the current interpreter and repo,
then enables + starts it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

UNIT_NAME = "omabench.service"
_TEMPLATE = Path(__file__).with_name("omabench.service.in")


def _unit_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user"


def available() -> bool:
    return sys.platform.startswith("linux") and shutil.which("systemctl") is not None


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args],
                          capture_output=True, text=True)


def install(port: int = 7790) -> dict:
    if not available():
        return {"ok": False, "reason": "systemd --user is not available here"}
    repo = Path(__file__).resolve().parents[2]
    text = (_TEMPLATE.read_text()
            .replace("@PYTHON@", sys.executable)
            .replace("@PORT@", str(port))
            .replace("@WORKDIR@", str(repo)))
    dest = _unit_dir()
    dest.mkdir(parents=True, exist_ok=True)
    (dest / UNIT_NAME).write_text(text)
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", UNIT_NAME)
    r = _systemctl("is-active", UNIT_NAME)
    return {"ok": r.stdout.strip() == "active", "unit": str(dest / UNIT_NAME),
            "state": r.stdout.strip()}


def uninstall() -> dict:
    if not available():
        return {"ok": False, "reason": "systemd --user is not available here"}
    _systemctl("disable", "--now", UNIT_NAME)
    unit = _unit_dir() / UNIT_NAME
    if unit.exists():
        unit.unlink()
    _systemctl("daemon-reload")
    return {"ok": True}
