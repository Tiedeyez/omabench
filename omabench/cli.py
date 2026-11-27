"""Command line: `python3 -m omabench ...`

    serve [--host H] [--port N] [--db PATH]
    init  [--db PATH]                       create/upgrade the database
    projects                                list projects
    project add <name> [--key K] [--summary S]
    project show <key|id>
    project charter <key|id>               print the generated charter (Markdown)
    project status  <key|id>               print the generated status report
    project dashboard <key|id> [--json]    where the project stands, at a glance
    overview [--space S] [--json]          every project on one line
    req add <project> <title> [--priority must|should|could|wont] [--kind ...]
    reqs <project>                          list requirements

Everything the CLI does goes through the same API layer as the web UI.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__, db
from .api import handle


def _conn(args):
    return db.connect(getattr(args, "db", None) or None)


def _resolve_project(conn, ref: str) -> int:
    if str(ref).isdigit():
        return int(ref)
    row = conn.execute("SELECT id FROM project WHERE key = ?", (ref,)).fetchone()
    if not row:
        sys.exit(f"no project with key '{ref}'")
    return row["id"]


def _api(conn, method, path, body=None, query=None):
    status, payload = handle(method, path, query or {}, body, conn)
    if status >= 400:
        sys.exit(f"error {status}: {payload.get('error', payload)}")
    return payload


def cmd_serve(args):
    from .server import serve
    serve(host=args.host, port=args.port, db_path=args.db or None)


def cmd_init(args):
    conn = _conn(args)
    print(f"database ready at {args.db or db.default_db_path()}  "
          f"(schema v{conn.execute('PRAGMA user_version').fetchone()[0]})")


def cmd_projects(args):
    conn = _conn(args)
    rows = _api(conn, "GET", "/api/projects")
    if not rows:
        print("(no projects)")
        return
    for r in rows:
        print(f"{r['id']:>3}  {r['key']:<20}  {r['status']:<10}  {r['name']}")


def cmd_project_add(args):
    conn = _conn(args)
    body = {"name": args.name}
    if args.key:
        body["key"] = args.key
    if args.summary:
        body["summary"] = args.summary
    r = _api(conn, "POST", "/api/projects", body)
    print(f"created #{r['id']}  {r['key']}")


def cmd_project_show(args):
    conn = _conn(args)
    pid = _resolve_project(conn, args.ref)
    print(json.dumps(_api(conn, "GET", f"/api/projects/{pid}/summary"), indent=2, default=str))


def cmd_project_doc(args, sub):
    conn = _conn(args)
    pid = _resolve_project(conn, args.ref)
    print(_api(conn, "GET", f"/api/projects/{pid}/{sub}")["body_md"])


def cmd_project_dashboard(args):
    from . import dashboard
    conn = _conn(args)
    pid = _resolve_project(conn, args.ref)
    d = _api(conn, "GET", f"/api/projects/{pid}/dashboard")
    print(json.dumps(d, indent=2, default=str) if args.json
          else dashboard.render_text(d), end="" if not args.json else "\n")


def cmd_overview(args):
    from . import dashboard
    conn = _conn(args)
    o = _api(conn, "GET", "/api/overview",
             query={"space": args.space} if args.space else None)
    print(json.dumps(o, indent=2, default=str) if args.json
          else dashboard.render_overview_text(o), end="" if not args.json else "\n")


def cmd_req_add(args):
    conn = _conn(args)
    pid = _resolve_project(conn, args.project)
    body = {"project_id": pid, "title": args.title,
            "priority": args.priority, "kind": args.kind}
    r = _api(conn, "POST", "/api/requirements", body)
    print(f"{r['code']}  {r['title']}")


def cmd_reqs(args):
    conn = _conn(args)
    pid = _resolve_project(conn, args.project)
    rows = _api(conn, "GET", "/api/requirements", query={"project_id": str(pid)})
    for r in rows:
        print(f"{r['code']}  [{r['priority']:<6}] {r['status']:<11}  {r['title']}")


def cmd_demo(args):
    from .demo import seed
    conn = _conn(args)
    r = seed(conn)
    c = r["coverage"]
    print(f"seeded '{r['name']}' (#{r['project_id']})")
    print(f"  {c['total']} requirements · {c['covered']} fully traced · "
          f"{len(c['uncovered'])} gaps: {', '.join(c['uncovered']) or 'none'}")


def cmd_export(args):
    conn = _conn(args)
    pid = _resolve_project(conn, args.project)
    bundle = _api(conn, "GET", f"/api/projects/{pid}/export")
    text = json.dumps(bundle, indent=2, default=str)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text + "\n")
        n = sum(len(v) for v in bundle["rows"].values())
        print(f"wrote {args.out} — {bundle['project']['name']}, {n} rows")
    else:
        print(text)


def cmd_import(args):
    conn = _conn(args)
    with open(args.file) as fh:
        bundle = json.load(fh)
    r = _api(conn, "POST", "/api/projects/import", bundle)
    p = r["imported"]
    print(f"imported '{p['name']}' as {p['key']} (#{p['id']})")
    for table, n in r["counts"].items():
        if n:
            print(f"  {table:<14} {n}")


def cmd_spaces(args):
    conn = _conn(args)
    for s in _api(conn, "GET", "/api/spaces"):
        tag = "private" if s["private"] else "shared"
        print(f"{s['key']:<16} {s['projects']:>3} projects  {s['active']:>3} active  [{tag}]")


def cmd_digest(args):
    """The shareable roll-up for one space. Refuses the private space."""
    conn = _conn(args)
    print(_api(conn, "GET", f"/api/spaces/{args.space}/digest")["body_md"])


def cmd_tailscale(args):
    from .integrations import tailscale as ts
    if args.action == "status":
        s = ts.status()
        if not s["available"]:
            print("tailscale CLI not found — Omabench runs fine without it.")
            return
        print(f"tailnet host: {s['dns'] or '(unknown)'}")
        if s["mounts"]:
            for path, target in s["mounts"].items():
                print(f"  {path:<12} -> {target}")
        else:
            print("  (no serve mounts)")
        return
    if args.action == "serve":
        r = ts.serve(port=args.port, path=args.path)
        if not r["ok"]:
            sys.exit(f"could not serve: {r['reason']}")
        print(f"Omabench is on your tailnet:\n  {r['url']}")
        print(f"\nMake sure the server is running:  omabench serve --port {args.port}")
        return
    if args.action == "off":
        r = ts.off(path=args.path)
        print("removed the mount" if r["ok"] else f"failed: {r['reason']}")


def cmd_service(args):
    from .integrations import service
    if args.action == "install":
        r = service.install(port=args.port)
        if not r["ok"]:
            sys.exit(r.get("reason") or f"unit state: {r.get('state')}")
        print(f"installed and started: {r['unit']}\nstate: {r['state']}")
    else:
        service.uninstall()
        print("service removed")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="omabench", description="A business analyst's workbench.")
    p.add_argument("--version", action="version", version=f"omabench {__version__}")
    p.add_argument("--db", help="database path (default: $XDG_DATA_HOME/omabench/omabench.db)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the web UI + API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=7790)
    s.set_defaults(func=cmd_serve)

    sub.add_parser("init", help="create/upgrade the database").set_defaults(func=cmd_init)
    sub.add_parser("projects", help="list projects").set_defaults(func=cmd_projects)

    pr = sub.add_parser("project", help="project operations")
    prs = pr.add_subparsers(dest="sub", required=True)
    a = prs.add_parser("add"); a.add_argument("name"); a.add_argument("--key"); a.add_argument("--summary")
    a.set_defaults(func=cmd_project_add)
    for name in ("show",):
        x = prs.add_parser(name); x.add_argument("ref"); x.set_defaults(func=cmd_project_show)
    for name in ("charter", "status", "register", "traceability", "raid_log", "stakeholder_register", "brd"):
        x = prs.add_parser(name, help=f"print the generated {name} (Markdown)")
        x.add_argument("ref")
        x.set_defaults(func=lambda args, _s=name: cmd_project_doc(args, _s))

    x = prs.add_parser("dashboard", help="where the project stands: progress, milestones, "
                                         "what is due, tests, RAID, workload")
    x.add_argument("ref")
    x.add_argument("--json", action="store_true", help="the same data the web dashboard draws")
    x.set_defaults(func=cmd_project_dashboard)

    ov = sub.add_parser("overview", help="every project on one line: progress, next milestone")
    ov.add_argument("--space", help="only projects in this space")
    ov.add_argument("--json", action="store_true")
    ov.set_defaults(func=cmd_overview)

    r = sub.add_parser("req", help="requirement operations")
    rs = r.add_subparsers(dest="sub", required=True)
    ra = rs.add_parser("add")
    ra.add_argument("project"); ra.add_argument("title")
    ra.add_argument("--priority", default="should", choices=["must", "should", "could", "wont"])
    ra.add_argument("--kind", default="functional",
                    choices=["functional", "nonfunctional", "business", "transition", "constraint"])
    ra.set_defaults(func=cmd_req_add)

    rl = sub.add_parser("reqs", help="list requirements for a project")
    rl.add_argument("project")
    rl.set_defaults(func=cmd_reqs)

    ex = sub.add_parser("export", help="write a complete, re-importable copy of a project")
    ex.add_argument("project"); ex.add_argument("-o", "--out", help="file to write (default: stdout)")
    ex.set_defaults(func=cmd_export)

    im = sub.add_parser("import", help="restore an exported project")
    im.add_argument("file")
    im.set_defaults(func=cmd_import)

    sub.add_parser("demo", help="seed a fictional demo project to explore").set_defaults(func=cmd_demo)
    sub.add_parser("spaces", help="list spaces and which are shareable").set_defaults(func=cmd_spaces)

    dg = sub.add_parser("digest", help="shareable roll-up for one space (never 'personal')")
    dg.add_argument("space")
    dg.set_defaults(func=cmd_digest)

    t = sub.add_parser("tailscale", help="expose the web UI on your tailnet (tailnet-only)")
    t.add_argument("action", choices=["serve", "status", "off"])
    t.add_argument("--port", type=int, default=7790)
    t.add_argument("--path", default="/bench")
    t.set_defaults(func=cmd_tailscale)

    sv = sub.add_parser("service", help="install/remove the systemd --user service (Linux)")
    sv.add_argument("action", choices=["install", "uninstall"])
    sv.add_argument("--port", type=int, default=7790)
    sv.set_defaults(func=cmd_service)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)
