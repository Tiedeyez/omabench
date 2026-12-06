"""The asks inbox, the import column whitelist, the server's guards, the CLI
and the agent skill. Run: python3 tests/test_inbox.py"""
import http.client
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from omabench import cli, db, server  # noqa: E402
from omabench.api import handle  # noqa: E402


def fresh():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return db.connect(path), path


def call(conn, method, path, body=None, query=None):
    return handle(method, path, query or {}, body, conn)


def project(conn, name="Inbox Test"):
    s, p = call(conn, "POST", "/api/projects", {"name": name})
    assert s == 201, p
    return p


def asks_round_trip():
    conn, _ = fresh()
    p = project(conn)
    body = {"project": p["key"], "question": "SQLite or Postgres?",
            "options": "SQLite|Postgres", "why": "blocks the schema", "asked_by": "claude-code"}
    s, a = call(conn, "POST", "/api/inbox", body)
    assert s == 201 and a["created"] and a["code"] == "DEC-001", a
    assert a["options"] == ["SQLite", "Postgres"], a["options"]

    # the same question from the same asker is not filed twice
    s, again = call(conn, "POST", "/api/inbox", body)
    assert s == 200 and not again["created"] and again["id"] == a["id"]
    # the same wording from someone else is a separate ask
    s, other = call(conn, "POST", "/api/inbox", {**body, "asked_by": "codex"})
    assert s == 201 and other["id"] != a["id"]

    s, w = call(conn, "GET", "/api/inbox", query={"asked_by": "claude-code"})
    assert [r["id"] for r in w] == [a["id"]]
    s, b = call(conn, "GET", "/api/badge")
    assert b["asks"] == 2, b

    # an ask is an ordinary RAID decision
    s, raid = call(conn, "GET", "/api/raid", query={"project_id": str(p["id"])})
    assert {r["code"] for r in raid} == {"DEC-001", "DEC-002"}

    s, ans = call(conn, "POST", f"/api/inbox/{a['id']}/answer", {"response": "SQLite"})
    assert s == 200 and ans["status"] == "decided" and ans["answered_at"], ans
    s, got = call(conn, "GET", "/api/inbox/answered", query={"asked_by": "claude-code"})
    assert len(got) == 1 and got[0]["response"] == "SQLite"
    s, none = call(conn, "GET", "/api/inbox/answered",
                   query={"asked_by": "claude-code", "since": "2999-01-01"})
    assert none == []

    # settling through the plain RAID form stamps answered_at too; reopening clears it
    s, _ = call(conn, "PATCH", f"/api/raid/{other['id']}", {"status": "decided", "response": "Postgres"})
    s, row = call(conn, "GET", f"/api/raid/{other['id']}")
    assert row["answered_at"], row
    call(conn, "PATCH", f"/api/raid/{other['id']}", {"status": "open"})
    s, row = call(conn, "GET", f"/api/raid/{other['id']}")
    assert row["answered_at"] is None, row

    # validation
    s, e = call(conn, "POST", "/api/inbox", {"project": p["key"]})
    assert s == 422, e
    s, e = call(conn, "POST", "/api/inbox", {"project": "nope", "question": "x"})
    assert s == 404, e
    s, e = call(conn, "POST", "/api/inbox", {"project": p["key"], "question": "x" * 5000})
    assert s == 422, e
    s, e = call(conn, "POST", "/api/inbox", {"project": p["key"], "question": "x", "due": "soon"})
    assert s == 422, e
    s, e = call(conn, "POST", f"/api/inbox/{a['id']}/answer", {"response": ""})
    assert s == 422, e
    s, r = call(conn, "POST", f"/api/inbox/{other['id']}/answer", {"status": "closed"})
    assert s == 200 and r["status"] == "closed"
    s, risk = call(conn, "POST", "/api/raid", {"project_id": p["id"], "kind": "risk", "summary": "r"})
    s, e = call(conn, "POST", f"/api/inbox/{risk['id']}/answer", {"response": "x"})
    assert s == 404, e


def brand_icon():
    conn, _ = fresh()
    s, b = call(conn, "GET", "/api/brand")
    assert s == 200 and "available" in b
    with tempfile.TemporaryDirectory() as d:
        pathlib.Path(d, "icon.txt").write_text("\u2588\u2588  \n\u2588\u2588\u2588\u2588\n\n")
        with mock.patch.dict(os.environ, {"OMARCHY_PATH": d}):
            s, b = call(conn, "GET", "/api/brand")
        assert b == {"available": True, "rows": ["\u2588\u2588", "\u2588\u2588\u2588\u2588"]}, b
        pathlib.Path(d, "icon.txt").write_text("x" * 20000)
        with mock.patch.dict(os.environ, {"OMARCHY_PATH": d}):
            s, b = call(conn, "GET", "/api/brand")
        assert b == {"available": False}, "oversized icon refused"


def table_cells_are_escaped():
    """Every table column that draws its own cell must escape what it draws:
    a `render:` returns HTML, so one that hands back a stored string as-is puts
    whatever someone typed (or an agent filed) into the page as markup."""
    import re
    js = (ROOT / "omabench" / "web" / "app.js").read_text(encoding="utf-8")
    # a render may wrap onto continuation lines, which are indented further
    renders = re.findall(r"render: (?:r|\(r, c\)) =>\s*([^\n]+(?:\n {10,}[^\n]+)*)", js)
    assert len(renders) > 20, len(renders)
    for body in renders:
        assert re.search(r"\b(esc|st|pill)\(", body), body
        assert not re.match(r"r\.\w+ (\|\||\?\?) ", body), body      # a bare stored value


def tailscale_off_touches_only_its_own_mount():
    """`tailscale off` removes the Omabench path or fails. It never resets
    Serve, and it never reports a route gone that it could not check."""
    import subprocess
    from omabench.integrations import tailscale as ts
    calls = []
    st = {"mounts": {"/": "http://127.0.0.1:1", "/bench": "http://127.0.0.1:7790"},
          "off_rc": 0, "sticks": False, "status_rc": [0], "missing": False, "hang": False}

    def fake_ts(*args, check=True):
        calls.append(args)
        if st["missing"]:
            raise ts.TailscaleUnavailable("the `tailscale` CLI is not installed")
        if st["hang"]:
            raise ts.TailscaleUnavailable("tailscale did not answer within 20 seconds")
        if args[:2] == ("serve", "status"):
            rc = st["status_rc"].pop(0) if len(st["status_rc"]) > 1 else st["status_rc"][0]
            out = "\n".join(f"|-- {p}  proxy {t}" for p, t in st["mounts"].items())
            return subprocess.CompletedProcess(args, rc, out if rc == 0 else "", "status boom" if rc else "")
        if args[:1] == ("serve",) and args[-1] == "off":
            if st["off_rc"] == 0 and not st["sticks"]:
                st["mounts"].pop(args[2], None)
            return subprocess.CompletedProcess(args, st["off_rc"], "", "boom" if st["off_rc"] else "")
        if args[:2] == ("serve", "--bg"):
            if not st["sticks"]:
                st["mounts"][args[3]] = args[4]
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.CompletedProcess(args, 0, "{}", "")

    both = {"/": "http://127.0.0.1:1", "/bench": "http://127.0.0.1:7790"}
    with mock.patch.object(ts, "_ts", fake_ts), mock.patch.object(ts, "magic_dns", lambda: "h.ts.net"):
        # the status cannot be read: unknown is an error, not "absent"
        st["status_rc"] = [1]
        r = ts.off("/bench")
        assert not r["ok"] and "cannot tell" in r["reason"] and "status boom" in r["reason"], r
        assert not any(c[-1] == "off" for c in calls), "must not act on an unknown state"
        assert ts.status()["known"] is False and ts.status()["mounts"] == {}
        st["status_rc"] = [0]
        st["missing"] = True
        assert not ts.off("/bench")["ok"], "missing CLI is not success"
        st["missing"], st["hang"] = False, True
        assert not ts.off("/bench")["ok"], "a tailscale that hangs is not success"
        st["hang"] = False
        # removal refused
        st["off_rc"] = 1
        r = ts.off("/bench")
        assert not r["ok"] and "boom" in r["reason"], r
        assert st["mounts"] == both
        # says ok, but the mount is still there
        st["off_rc"], st["sticks"] = 0, True
        assert not ts.off("/bench")["ok"]
        st["sticks"] = False
        # removal worked but the confirming status read fails: not success
        st["status_rc"] = [0, 1]
        r = ts.off("/bench")
        assert not r["ok"] and "could not confirm" in r["reason"], r
        st["status_rc"] = [0]
        st["mounts"] = dict(both)
        assert ts.off("/bench") == {"ok": True, "path": "/bench"}
        assert st["mounts"] == {"/": "http://127.0.0.1:1"}, "other routes untouched"
        assert ts.off("/bench").get("note") == "no such mount"
        # serve: success is what the status shows
        st["sticks"] = True
        assert not ts.serve(7790, "/bench")["ok"], "accepted but not serving is not success"
        st["sticks"] = False
        st["status_rc"] = [1]
        r = ts.serve(7790, "/bench")
        assert not r["ok"] and "could not confirm" in r["reason"], r
        st["status_rc"] = [0]
        assert ts.serve(7790, "/bench")["ok"] and st["mounts"]["/bench"] == "http://127.0.0.1:7790"
    assert not any("reset" in c for c in calls), calls


def service_reports_what_happened():
    """install/uninstall report success only when it is true, and leave a unit
    file they did not write alone."""
    import subprocess
    from omabench.integrations import service as sv
    with tempfile.TemporaryDirectory() as d:
        unit = pathlib.Path(d) / sv.UNIT_NAME
        st = {"fail": None, "active": "inactive"}
        calls = []

        def fake(*args):
            calls.append(args)
            if st["fail"] and args[0] == st["fail"]:
                return subprocess.CompletedProcess(args, 1, "", "nope")
            if args[0] == "enable":
                st["active"] = "active"
            if args[0] == "disable" and st["active"] != "stuck":
                st["active"] = "inactive"
            if args[0] == "is-active":
                return subprocess.CompletedProcess(args, 0, ("active" if st["active"] == "stuck" else st["active"]) + "\n", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        with mock.patch.object(sv, "_systemctl", fake), mock.patch.object(sv, "_unit_dir", lambda: pathlib.Path(d)), \
                mock.patch.object(sv, "available", lambda: True):
            assert sv.uninstall() == {"ok": True, "note": "not installed"}
            unit.write_text("[Unit]\nDescription=Someone else's\n")
            assert not sv.install()["ok"] and "Someone else" in unit.read_text(), "foreign unit kept"
            assert not sv.uninstall()["ok"] and unit.exists()
            unit.unlink()
            st["fail"] = "enable"
            r = sv.install()
            assert not r["ok"] and "nope" in r["reason"], r
            st["fail"] = None
            r = sv.install()
            assert r["ok"] and r["state"] == "active" and sv.MARK in unit.read_text(), r
            st["fail"] = "disable"
            r = sv.uninstall()
            assert not r["ok"] and unit.exists() and "nope" in r["reason"], r
            st["fail"], st["active"] = None, "stuck"
            r = sv.uninstall()
            assert not r["ok"] and unit.exists() and "still active" in r["reason"], r
            st["active"] = "active"
            assert sv.uninstall() == {"ok": True} and not unit.exists()


def manifest_fits_the_marketplace():
    """The marketplace's own limits (its build-catalog.mjs), so a long
    description fails here rather than at submission."""
    import re
    from omabench import __version__
    m = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    limits = {"id": 128, "name": 120, "version": 64, "author": 120, "description": 500, "license": 120}
    for field, most in limits.items():
        v = m[field]
        assert isinstance(v, str) and v.strip() == v and 0 < len(v) <= most, (field, len(v))
        assert not re.search(r"[\x00-\x1f\x7f-\x9f]", v), field
    assert m["schemaVersion"] == 1 and m["version"] == __version__
    assert m["id"] == m["id"].lower() and not m["id"].startswith("omarchy.")
    assert m["barWidget"]["defaultSection"] in ("left", "centerBegin", "center", "centerEnd", "tray", "right")
    for kind in m["kinds"]:
        entry = m["entryPoints"]["barWidget" if kind == "bar-widget" else kind]
        assert (ROOT / entry).is_file() and not entry.startswith("/") and ".." not in entry
    assert not any(p.is_symlink() for p in ROOT.rglob("*") if ".git" not in p.parts)


def import_ignores_unknown_columns():
    conn, _ = fresh()
    p = project(conn, "Source")
    call(conn, "POST", "/api/tasks", {"project_id": p["id"], "title": "t"})
    s, bundle = call(conn, "GET", f"/api/projects/{p['id']}/export")
    bundle["rows"]["task"][0]["title) VALUES (1); --"] = "x"
    bundle["rows"]["task"][0]["not_a_column"] = "x"
    s, r = call(conn, "POST", "/api/projects/import", bundle)
    assert s == 201 and r["counts"]["task"] == 1, r
    bundle["rows"]["task"] = ["not an object"]
    s, r = call(conn, "POST", "/api/projects/import", bundle)
    assert s == 422, r


def server_guards():
    conn, path = fresh()
    server._conn = conn
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    def req(method, url, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request(method, url, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    js = {"Content-Type": "application/json"}
    try:
        s, h, _ = req("GET", "/")
        assert s == 200 and "frame-ancestors 'none'" in h.get("Content-Security-Policy", ""), h
        assert h.get("X-Content-Type-Options") == "nosniff"
        s, _, _ = req("GET", "/api/meta", headers={"Host": "attacker.example:%d" % port})
        assert s == 421, s
        s, _, _ = req("GET", "/api/meta", headers={"Host": "desktop.tail0000.ts.net"})
        assert s == 200, s
        s, _, _ = req("POST", "/api/projects", json.dumps({"name": "x"}),
                      {**js, "Origin": "https://attacker.example"})
        assert s == 403, s
        s, _, _ = req("POST", "/api/projects", json.dumps({"name": "x"}),
                      {**js, "Sec-Fetch-Site": "cross-site"})
        assert s == 403, s
        s, _, _ = req("POST", "/api/projects", json.dumps({"name": "x"}),
                      {"Content-Type": "text/plain"})
        assert s == 415, s
        s, _, _ = req("POST", "/api/projects", "[1]", js)
        assert s == 400, s
        s, _, _ = req("POST", "/api/projects", "",
                      {**js, "Content-Length": str(server.MAX_BODY + 1)})
        assert s == 413, s
        s, _, _ = req("POST", "/api/projects", json.dumps({"name": "Local"}),
                      {**js, "Origin": "http://127.0.0.1:%d" % port})
        assert s == 201, s
        s, _, _ = req("DELETE", "/api/projects/1", headers={"Origin": "https://attacker.example"})
        assert s == 403, s
    finally:
        httpd.shutdown()
        httpd.server_close()


def run_cli(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        cli.main(list(argv))
    return out.getvalue()


def cli_round_trip():
    _, path = fresh()
    run_cli("--db", path, "project", "add", "Cli Proj", "--key", "cli")
    out = run_cli("--db", path, "ask", "cli", "Which?", "--options", "A|B", "--by", "agent")
    assert out.startswith("filed: "), out
    assert run_cli("--db", path, "ask", "cli", "Which?", "--options", "A|B",
                   "--by", "agent").startswith("already waiting"), "dedupe"
    rows = json.loads(run_cli("--db", path, "inbox", "--json"))
    assert len(rows) == 1
    out = run_cli("--db", path, "answer", str(rows[0]["id"]), "2")
    assert "decided: B" in out, out
    got = json.loads(run_cli("--db", path, "answers", "--by", "agent", "--json"))
    assert got[0]["response"] == "B"
    assert "nothing is waiting" in run_cli("--db", path, "inbox")

    run_cli("--db", path, "task", "add", "cli", "Do it", "--due", "2000-01-01")
    b = json.loads(run_cli("--db", path, "badge", "--json"))
    assert b == {**b, "asks": 0, "overdue_tasks": 1}, b
    tid = json.loads(run_cli("--db", path, "tasks", "cli", "--json"))[0]["id"]
    run_cli("--db", path, "task", "done", str(tid))
    assert json.loads(run_cli("--db", path, "tasks", "cli", "--open", "--json")) == []
    assert json.loads(run_cli("--db", path, "badge", "--json"))["overdue_tasks"] == 0


def skill_install():
    from omabench import skill
    with tempfile.TemporaryDirectory() as home:
        targets = (pathlib.Path(home) / "a" / "omabench", pathlib.Path(home) / "c" / "omabench")
        with mock.patch.object(skill, "TARGETS", targets):
            text = skill.text()
            assert "OMABENCH" not in text and "bin/omabench" in text, text[:300]
            assert len(skill.install()) == 2
            assert all((d / "SKILL.md").is_file() for d in targets)
            assert len(skill.uninstall()) == 2
            assert not any(d.exists() for d in targets)
            # a SKILL.md someone else wrote is left alone
            targets[0].mkdir(parents=True)
            (targets[0] / "SKILL.md").write_text("mine")
            try:
                skill.install()
                raise AssertionError("overwrote a foreign SKILL.md")
            except SystemExit:
                pass
            assert skill.uninstall() == []
            assert (targets[0] / "SKILL.md").read_text() == "mine"


def demo_is_dated_from_today():
    from datetime import date
    from omabench import demo
    for today in (date(2026, 9, 12), date(2031, 3, 1)):
        conn, _ = fresh()
        r = demo.seed(conn, today=today)
        s, d = call(conn, "GET", f"/api/projects/{r['project_id']}/dashboard",
                    query={"today": today.isoformat()})
        # the same story on any day: same overdue count, same next milestone gap
        counts = (len(d["due"]["overdue"]),
                  len(d["raid"]["decisions_pending"]))
        if today == date(2026, 9, 12):
            first = (counts, d["progress"]["tasks"]["total"])
        else:
            assert (counts, d["progress"]["tasks"]["total"]) == first, (counts, first)
        s, p = call(conn, "GET", f"/api/projects/{r['project_id']}")
        assert p["start_date"] < today.isoformat() < p["target_date"], p


if __name__ == "__main__":
    for fn in (demo_is_dated_from_today, brand_icon, table_cells_are_escaped,
               tailscale_off_touches_only_its_own_mount, service_reports_what_happened,
               manifest_fits_the_marketplace, asks_round_trip, import_ignores_unknown_columns, server_guards,
               cli_round_trip, skill_install):
        fn()
        print(f"ok  {fn.__name__}")
    print("all inbox tests passed")
