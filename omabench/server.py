"""HTTP server: static UI + JSON API. Stdlib only.

    python3 -m omabench serve [--port 7790] [--host 127.0.0.1]

Binds loopback by default. `--host 0.0.0.0` (or a tailnet address) exposes it;
there is no auth, so only do that behind `tailscale serve` or a trusted LAN.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from . import api, db

WEB = Path(__file__).parent / "web"
_CT = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
       ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
       ".json": "application/json"}

_conn = None
_lock = threading.Lock()

# Tailscale's `--set-path /bench` strips the prefix before proxying, but a
# different reverse proxy might not — tolerate a leading mount segment so the
# app works however it's fronted.
_MOUNTS = ("/bench",)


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

    def do_GET(self):
        u = self._path()
        if u.path.startswith("/api/") or u.path == "/api":
            return self._api("GET", u, None)
        self._static(u.path)

    def do_POST(self):
        self._api("POST", self._path(), self._read_body())

    def do_PATCH(self):
        self._api("PATCH", self._path(), self._read_body())

    do_PUT = do_PATCH

    def do_DELETE(self):
        self._api("DELETE", self._path(), None)

    def _read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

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
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def serve(host: str = "127.0.0.1", port: int = 7790, db_path=None):
    global _conn
    _conn = db.connect(db_path)
    path = db_path or db.default_db_path()
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"omabench serving on http://{host}:{port}   db: {path}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        _conn.close()
