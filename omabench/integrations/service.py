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


MARK = "Description=Omabench"      # how a unit file is recognised as ours
TIMEOUT = 30


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["systemctl", "--user", *args],
                              capture_output=True, text=True, timeout=TIMEOUT)
    except (subprocess.TimeoutExpired, OSError) as e:
        return subprocess.CompletedProcess(args, 124, "", f"systemctl --user {' '.join(args)}: {e}")


def _ours(unit: Path) -> bool:
    try:
        return MARK in unit.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _why(r: subprocess.CompletedProcess) -> str:
    return (r.stderr or r.stdout or "").strip() or f"exit {r.returncode}"


def install(port: int = 7790) -> dict:
    """Write the unit, enable and start it. Reports ok only if the unit is
    active afterwards; never overwrites a unit file this did not write."""
    if not available():
        return {"ok": False, "reason": "systemd --user is not available here"}
    repo = Path(__file__).resolve().parents[2]
    text = (_TEMPLATE.read_text()
            .replace("@PYTHON@", sys.executable)
            .replace("@PORT@", str(port))
            .replace("@WORKDIR@", str(repo)))
    dest = _unit_dir()
    unit = dest / UNIT_NAME
    if unit.exists() and not _ours(unit):
        return {"ok": False, "unit": str(unit),
                "reason": f"{unit} exists and was not written by Omabench; left alone"}
    dest.mkdir(parents=True, exist_ok=True)
    unit.write_text(text)
    for step in (("daemon-reload",), ("enable", "--now", UNIT_NAME)):
        r = _systemctl(*step)
        if r.returncode != 0:
            return {"ok": False, "unit": str(unit),
                    "reason": f"`systemctl --user {' '.join(step)}` failed: {_why(r)}"}
    r = _systemctl("is-active", UNIT_NAME)
    state = r.stdout.strip() or "unknown"
    out = {"ok": state == "active", "unit": str(unit), "state": state}
    if not out["ok"]:
        out["reason"] = f"the unit was installed but is {state}, not active"
    return out


def uninstall() -> dict:
    """Stop, disable and remove the unit. Reports ok only once the unit file is
    gone and systemd no longer reports the service active; a step that fails is
    an error, not a shrug. Never removes a unit file this did not write."""
    if not available():
        return {"ok": False, "reason": "systemd --user is not available here"}
    unit = _unit_dir() / UNIT_NAME
    if not unit.exists():
        return {"ok": True, "note": "not installed"}
    if not _ours(unit):
        return {"ok": False, "reason": f"{unit} was not written by Omabench; left alone"}
    r = _systemctl("disable", "--now", UNIT_NAME)
    if r.returncode != 0:
        return {"ok": False, "reason": f"could not stop and disable the service: {_why(r)}. "
                                       f"The unit file is still at {unit}."}
    state = _systemctl("is-active", UNIT_NAME).stdout.strip()
    if state in ("active", "activating", "reloading"):
        return {"ok": False, "reason": f"the service is still {state} after disable; "
                                       f"the unit file is still at {unit}"}
    try:
        unit.unlink()
    except OSError as e:
        return {"ok": False, "reason": f"stopped the service but could not remove {unit}: {e}"}
    r = _systemctl("daemon-reload")
    if r.returncode != 0:
        return {"ok": True, "note": f"removed; `systemctl --user daemon-reload` failed: {_why(r)}"}
    return {"ok": True}
