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


TIMEOUT = 20      # seconds; a tailscale that does not answer is treated as unavailable


def _ts(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    exe = shutil.which("tailscale")
    if not exe:
        raise TailscaleUnavailable("the `tailscale` CLI is not installed")
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, check=check,
                              timeout=TIMEOUT)
    except subprocess.TimeoutExpired as e:
        raise TailscaleUnavailable(f"tailscale did not answer within {TIMEOUT} seconds") from e


def available() -> bool:
    try:
        _ts("version")
        return True
    except (TailscaleUnavailable, subprocess.CalledProcessError, OSError):
        return False


def magic_dns() -> str | None:
    try:
        out = _ts("status", "--json").stdout
        name = json.loads(out).get("Self", {}).get("DNSName", "").rstrip(".")
        return name or None
    except (TailscaleUnavailable, subprocess.CalledProcessError, json.JSONDecodeError,
            AttributeError, OSError):
        return None


class ServeStatusUnknown(Exception):
    """`tailscale serve status` could not be read, so which routes exist is unknown."""


def _parse_mounts(txt: str) -> dict:
    mounts: dict = {}
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("|--") and "proxy" in line:
            # "|-- /bench   proxy http://127.0.0.1:7790"
            parts = line[3:].split()
            if len(parts) >= 3:
                mounts[parts[0]] = parts[2]
    return mounts


def mounts() -> dict:
    """Which paths proxy where, or ServeStatusUnknown.

    An empty dict means the status command ran and reported no routes. A missing
    CLI or a failed status command is NOT an empty result: the state is unknown,
    and callers that act on it (see `off`) must not guess.
    """
    try:
        # --json is unstable across versions; parse the text tree, it's simple.
        r = _ts("serve", "status", check=False)
    except TailscaleUnavailable as e:
        raise ServeStatusUnknown(str(e)) from e
    except OSError as e:
        raise ServeStatusUnknown(f"could not run tailscale: {e}") from e
    if r.returncode != 0:
        why = (r.stderr or r.stdout or "").strip() or f"exited {r.returncode}"
        raise ServeStatusUnknown(f"`tailscale serve status` failed: {why}")
    return _parse_mounts(r.stdout)


def status() -> dict:
    """For display: `mounts` plus `known`, False when the status could not be read."""
    info: dict = {"available": available(), "dns": magic_dns(), "mounts": {}, "known": False}
    if not info["available"]:
        return info
    try:
        info["mounts"] = mounts()
        info["known"] = True
    except ServeStatusUnknown as e:
        info["error"] = str(e)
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
    # Success is what the Serve status says, not what the command's exit code says.
    try:
        now = mounts()
    except ServeStatusUnknown as e:
        return {"ok": False, "reason": f"asked tailscale to share {path} but could not confirm it: {e}"}
    if now.get(path) != target:
        return {"ok": False, "reason": f"tailscale accepted the command but {path} is not "
                                       f"serving {target} (it shows {now.get(path) or 'nothing'})"}
    dns = magic_dns()
    url = f"https://{dns}{path}" if dns else f"https://<your-tailnet-host>{path}"
    return {"ok": True, "path": path, "target": target, "url": url}


def off(path: str = DEFAULT_PATH) -> dict:
    """Remove the Omabench mount, and only that mount.

    It never falls back to `tailscale serve reset`: that clears every Serve
    route on the machine, including ones that have nothing to do with Omabench.
    It reports success only when it has *read* the Serve status and the mount is
    not in it. If the status cannot be read (before or after), or the removal
    fails, it returns an error: "unknown" is never reported as "gone".
    """
    if not path.startswith("/"):
        path = "/" + path
    manual = f"Check with `tailscale serve status`; remove it with `tailscale serve --set-path {path} off`."
    try:
        before = mounts()
    except ServeStatusUnknown as e:
        return {"ok": False, "path": path, "reason":
                f"cannot tell whether {path} is shared: {e}. Nothing was changed. {manual}"}
    if path not in before:
        return {"ok": True, "path": path, "note": "no such mount"}
    try:
        r = _ts("serve", "--set-path", path, "off", check=False)
    except (TailscaleUnavailable, OSError) as e:
        return {"ok": False, "path": path, "reason": f"could not run tailscale: {e}. {path} is still shared."}
    if r.returncode != 0:
        why = (r.stderr or r.stdout or "").strip() or f"tailscale exited {r.returncode}"
        return {"ok": False, "path": path, "reason":
                f"could not remove {path}: {why}. Nothing else was changed. {manual}"}
    try:
        after = mounts()
    except ServeStatusUnknown as e:
        return {"ok": False, "path": path, "reason":
                f"asked tailscale to remove {path} but could not confirm it is gone: {e}. {manual}"}
    if path in after:
        return {"ok": False, "path": path,
                "reason": f"{path} is still shared after `off`; nothing else was changed. {manual}"}
    return {"ok": True, "path": path}
