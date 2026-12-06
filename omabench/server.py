"""HTTP server: static UI + JSON API. Stdlib only.

    python3 -m omabench serve [--port 7790] [--host 127.0.0.1]

Binds loopback by default. `--host 0.0.0.0` (or a tailnet address) exposes it;
there is no auth, so only do that behind `tailscale serve` or a trusted LAN.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import api, db

WEB = Path(__file__).parent / "web"
_CT = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
       ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
       ".json": "application/json"}



def _csp() -> str:
    """Content-Security-Policy: scripts only from this server, plus the one
    inline boot script in index.html, pinned by hash (it has to be inline: it
    fixes <base> under a mount path before any other URL resolves). No frames,
    so another site cannot overlay the UI and click through it."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(m.encode()).digest()).decode() + "'"
        for m in re.findall(r"<script>(.*?)</script>", html, re.S))
    return ("default-src 'self'; script-src 'self' " + hashes + "; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
            "form-action 'self'; object-src 'none'")


CSP = _csp()

_conn = None
_lock = threading.Lock()

# Tailscale's `--set-path /bench` strips the prefix before proxying, but a
# different reverse proxy might not — tolerate a leading mount segment so the
# app works however it's fronted.
_MOUNTS = ("/bench",)

# A request body larger than this is refused unread. A full project export of
# a big project is a few hundred KiB; 8 MiB leaves room without letting one
# request hold the whole machine's memory.
MAX_BODY = 8 * 1024 * 1024

# Which Host headers are this server. Anything else is refused: a page on some
# other site that re-points its own DNS name at 127.0.0.1 (DNS rebinding) still
# sends its own name as Host, so it gets a 421 and never reaches the API.
# `serve()` adds the address it was bound to; tailnet names (*.ts.net) are let
# through for `tailscale serve`; OMABENCH_ALLOWED_HOSTS adds more (comma list).
_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


def _host_only(value: str) -> str:
    v = (value or "").strip().lower()
    if v.startswith("["):                      # [::1]:7790
        return v.split("]", 1)[0] + "]"
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


def host_allowed(host_header: str) -> bool:
    h = _host_only(host_header)
    if not h:
        return False
    return h in _ALLOWED_HOSTS or h.endswith(".ts.net")


def origin_allowed(origin: str) -> bool:
    """A write may come from no Origin (curl, the CLI) or from this server's own."""
    if not origin:
        return True
    if origin == "null":
        return False
    return host_allowed(urlparse(origin).netloc)


def _strip_mount(path: str) -> str:
    for m in _MOUNTS:
        if path == m or path.startswith(m + "/"):
            return path[len(m):] or "/"
    return path


class Handler(BaseHTTPRequestHandler):
    server_version = "omabench"

    def log_message(self, fmt, *args):
        pass

    def _path(self):
        u = urlparse(self.path)
        return u._replace(path=_strip_mount(u.path))

    def _refuse(self, status, message):
        self._send(status, json.dumps({"error": message}).encode(), "application/json")

    def _guard(self, write: bool) -> bool:
        """True when the request may proceed; otherwise the refusal is sent."""
        if not host_allowed(self.headers.get("Host", "")):
            self._refuse(421, "unknown Host; Omabench answers only to its own address")
            return False
        if not write:
            return True
        if self.headers.get("Sec-Fetch-Site", "") == "cross-site" or \
                not origin_allowed(self.headers.get("Origin", "")):
            self._refuse(403, "cross-site writes are refused")
            return False
        return True

    def do_GET(self):
        if not self._guard(write=False):
            return
        u = self._path()
        if u.path.startswith("/api/") or u.path == "/api":
            return self._api("GET", u, None)
        self._static(u.path)

    def _write(self, method):
        if not self._guard(write=True):
            return
        body = self._read_body()
        if body is None:
            return
        self._api(method, self._path(), body)

    def do_POST(self):
        self._write("POST")

    def do_PATCH(self):
        self._write("PATCH")

    do_PUT = do_PATCH

    def do_DELETE(self):
        if not self._guard(write=True):
            return
        self._api("DELETE", self._path(), None)

    def _read_body(self):
        """The JSON body, `{}` when empty, or None after a refusal was sent.

        A body must be declared `application/json`. A plain HTML form on another
        site can only send the "simple" types (text/plain, form-encoded), so this
        alone closes the classic cross-site form post even in a browser that
        sends no Origin header."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._refuse(400, "bad Content-Length")
            return None
        if n < 0 or n > MAX_BODY:
            self._refuse(413, f"body larger than {MAX_BODY} bytes")
            self.close_connection = True
            return None
        if not n:
            return {}
        ctype = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            self._refuse(415, "send JSON with Content-Type: application/json")
            self.close_connection = True
            return None
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._refuse(400, "body is not valid JSON")
            return None
        if not isinstance(body, dict):
            self._refuse(400, "body must be a JSON object")
            return None
        return body

    def _api(self, method, u, body):
        query = {k: v[0] for k, v in parse_qs(u.query).items()}
        with _lock:
            status, payload = api.handle(method, u.path, query, body, _conn)
        self._send(status, json.dumps(payload, default=str).encode(),
                   "application/json")

    def _static(self, path):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB / rel).resolve()
        if not str(target).startswith(str(WEB.resolve())) or not target.is_file():
            target = WEB / "index.html"  # SPA fallback
        self._send(200, target.read_bytes(),
                   _CT.get(target.suffix, "application/octet-stream"),
                   cache=False)

    def _send(self, status, data: bytes, ctype: str, cache=True):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if not cache:
            self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def serve(host: str = "127.0.0.1", port: int = 7790, db_path=None):
    global _conn
    _conn = db.connect(db_path)
    if host not in ("0.0.0.0", "::", ""):
        _ALLOWED_HOSTS.add(_host_only(host))
    for extra in os.environ.get("OMABENCH_ALLOWED_HOSTS", "").split(","):
        if extra.strip():
            _ALLOWED_HOSTS.add(_host_only(extra))
    path = db_path or db.default_db_path()
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"omabench serving on http://{host}:{port}   db: {path}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        _conn.close()
