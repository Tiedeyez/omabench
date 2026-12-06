"""Expose the local Omabench server on your tailnet.

`tailscale serve --set-path /bench http://127.0.0.1:<port>` reverse-proxies the
mount to the loopback server; Tailscale strips the `/bench` prefix before
forwarding, and the SPA derives its base from `location.pathname` so it works
both locally (`/`) and mounted (`/bench`). Tailnet-only — never Funnel — because
Omabench has no auth of its own; the tailnet is the auth boundary.

Requires the `tailscale` CLI and a running tailnet. Absent either, every call
here returns a message and changes nothing.
"""
from __future__ import annotations

import json
import shutil
import subprocess

DEFAULT_PATH = "/bench"


class TailscaleUnavailable(RuntimeError):
    pass


def _ts(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    exe = shutil.which("tailscale")
    if not exe:
        raise TailscaleUnavailable("the `tailscale` CLI is not installed")
    return subprocess.run([exe, *args], capture_output=True, text=True, check=check)


def available() -> bool:
    try:
        _ts("version")
        return True
    except (TailscaleUnavailable, subprocess.CalledProcessError):
        return False


def magic_dns() -> str | None:
    try:
        out = _ts("status", "--json").stdout
        name = json.loads(out).get("Self", {}).get("DNSName", "").rstrip(".")
        return name or None
    except (TailscaleUnavailable, subprocess.CalledProcessError, json.JSONDecodeError):
        return None


def status() -> dict:
    """Parsed `tailscale serve status` — which paths proxy where."""
    info: dict = {"available": available(), "dns": magic_dns(), "mounts": {}}
    if not info["available"]:
        return info
    try:
        # --json is unstable across versions; parse the text tree, it's simple.
        txt = _ts("serve", "status", check=False).stdout
    except TailscaleUnavailable:
        return info
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("|--") and "proxy" in line:
            # "|-- /bench   proxy http://127.0.0.1:7790"
            parts = line[3:].split()
            if len(parts) >= 3:
                info["mounts"][parts[0]] = parts[2]
    return info


def serve(port: int = 7790, path: str = DEFAULT_PATH) -> dict:
    if not path.startswith("/"):
        path = "/" + path
    target = f"http://127.0.0.1:{port}"
    try:
        _ts("serve", "--bg", "--set-path", path, target)
    except TailscaleUnavailable as e:
        return {"ok": False, "reason": str(e)}
    except subprocess.CalledProcessError as e:
        return {"ok": False, "reason": (e.stderr or e.stdout or "tailscale serve failed").strip()}
    dns = magic_dns()
    url = f"https://{dns}{path}" if dns else f"https://<your-tailnet-host>{path}"
    return {"ok": True, "path": path, "target": target, "url": url}


def off(path: str = DEFAULT_PATH) -> dict:
    """Remove the Omabench mount, and only that mount.

    It never falls back to `tailscale serve reset`: that clears every Serve
    route on the machine, including ones that have nothing to do with Omabench.
    If this path cannot be removed (an old tailscale without per-path `off`, a
    permission error), it says so and leaves everything as it was. Success is
    reported only once the mount is confirmed gone from `serve status`.
    """
    if not path.startswith("/"):
        path = "/" + path
    try:
        if path not in status().get("mounts", {}):
            return {"ok": True, "path": path, "note": "no such mount"}
        r = _ts("serve", "--set-path", path, "off", check=False)
    except TailscaleUnavailable as e:
        return {"ok": False, "reason": str(e)}
    if r.returncode != 0:
        why = (r.stderr or r.stdout or "").strip() or f"tailscale exited {r.returncode}"
        return {"ok": False, "path": path, "reason":
                f"could not remove {path}: {why}. Nothing else was changed; "
                f"remove it yourself with `tailscale serve --set-path {path} off`."}
    if path in status().get("mounts", {}):
        return {"ok": False, "path": path,
                "reason": f"{path} is still mounted after `off`; nothing else was changed"}
    return {"ok": True, "path": path}
