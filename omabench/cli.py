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

  The asks inbox (decisions waiting on you; see omabench/inbox.py):
    ask <project> <question> [--options "A|B"] [--why W] [--by AGENT] [--due D] [--json]
    inbox [--by AGENT] [--project P] [--json]
    answer <id> <response> | answer <id> --drop
    answers [--by AGENT] [--since ISO] [--json]   what was answered (for the asker)
    badge [--json]                          asks waiting + overdue tasks

  Tasks:
    task add <project> <title> [--assignee A] [--due D] [--status S]
    task done <id> | task set <id> [--status S] [--assignee A] [--due D]
    tasks [project] [--status S] [--assignee A] [--open] [--json]

    open                                    open the web UI in your browser
    skill install|uninstall|show           teach coding agents to use Omabench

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


def _print_json(x):
    print(json.dumps(x, indent=2, default=str))


def _age(iso: str | None) -> str:
    from datetime import datetime, timezone
    if not iso:
        return ""
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
    except ValueError:
        return ""
    d = (datetime.now(timezone.utc) - t).days
    return "today" if d <= 0 else f"{d}d"


def _ask_line(r) -> str:
    who = f" <- {r['asked_by']}" if r.get("asked_by") else ""
    due = f"  due {r['due_date']}" if r.get("due_date") else ""
    return (f"#{r['id']:<4} {r['project_key']:<18} {r['code']:<8} {_age(r['created_at']):>5}"
            f"{due}{who}\n      {r['summary']}")


def cmd_ask(args):
    conn = _conn(args)
    body = {"project": args.project, "question": args.question, "why": args.why or "",
            "options": args.options or "", "asked_by": args.by or "", "due": args.due or ""}
    r = _api(conn, "POST", "/api/inbox", body)
    if args.json:
        return _print_json(r)
    verb = "filed" if r["created"] else "already waiting"
    print(f"{verb}: #{r['id']} {r['project_key']} {r['code']}  {r['summary']}")


def cmd_inbox(args):
    conn = _conn(args)
    q = {k: v for k, v in (("asked_by", args.by), ("project", args.project)) if v}
    rows = _api(conn, "GET", "/api/inbox", query=q)
    if args.json:
        return _print_json(rows)
    if not rows:
        print("nothing is waiting on you")
        return
    for r in rows:
        print(_ask_line(r))
        if r["detail"]:
            print(f"      why: {r['detail']}")
        for i, o in enumerate(r["options"], 1):
            print(f"      {i}. {o}")


def cmd_answer(args):
    conn = _conn(args)
    response = args.response or ""
    if not args.drop and not response:
        sys.exit("give a response, or --drop to close it without one")
    # `answer 12 2` picks the second offered option
    if response.isdigit():
        cur = _api(conn, "GET", f"/api/raid/{args.id}")
        opts = [o for o in (cur.get("options") or "").split("\n") if o.strip()]
        if 1 <= int(response) <= len(opts):
            response = opts[int(response) - 1]
    r = _api(conn, "POST", f"/api/inbox/{args.id}/answer",
             {"response": response, "status": "closed" if args.drop else "decided"})
    print(f"{r['code']} {r['status']}: {r['response'] or '(dropped)'}")


def cmd_answers(args):
    conn = _conn(args)
    q = {k: v for k, v in (("asked_by", args.by), ("since", args.since)) if v}
    rows = _api(conn, "GET", "/api/inbox/answered", query=q)
    if args.json:
        return _print_json(rows)
    if not rows:
        print("no answers yet")
        return
    for r in rows:
        print(f"#{r['id']:<4} {r['project_key']:<18} {r['code']:<8} {r['status']:<8} "
              f"{str(r['answered_at'])[:16]}\n      Q: {r['summary']}\n      A: {r['response']}")


def cmd_badge(args):
    conn = _conn(args)
    b = _api(conn, "GET", "/api/badge")
    if args.json:
        return print(json.dumps(b))
    n, o = b["asks"], b["overdue_tasks"]
    print(f"{n} ask{'' if n == 1 else 's'} waiting, {o} overdue task{'' if o == 1 else 's'}")


def _task_line(t) -> str:
    due = t.get("due_date") or ""
    return (f"#{t['id']:<5} {t['status']:<8} {due:<10}  {(t.get('assignee') or '-'):<10} "
            f"{t['title']}")


def cmd_task_add(args):
    conn = _conn(args)
    pid = _resolve_project(conn, args.project)
    body = {"project_id": pid, "title": args.title, "status": args.status}
    if args.assignee:
        body["assignee"] = args.assignee
    if args.due:
        body["due_date"] = args.due
    t = _api(conn, "POST", "/api/tasks", body)
    print(json.dumps(t, default=str) if args.json else f"created {_task_line(t)}")


def cmd_task_set(args, status=None):
    conn = _conn(args)
    body = {}
    for k, v in (("status", status or getattr(args, "status", None)),
                 ("assignee", getattr(args, "assignee", None)),
                 ("due_date", getattr(args, "due", None))):
        if v is not None:
            body[k] = v
    if not body:
        sys.exit("nothing to change: give --status, --assignee or --due")
    t = _api(conn, "PATCH", f"/api/tasks/{args.id}", body)
    print(_task_line(t))


def cmd_tasks(args):
    conn = _conn(args)
    q = {}
    if args.project:
        q["project_id"] = str(_resolve_project(conn, args.project))
    if args.status:
        q["status"] = args.status
    if args.assignee:
        q["assignee"] = args.assignee
    rows = _api(conn, "GET", "/api/tasks", query=q)
    if args.open:
        rows = [t for t in rows if t["status"] != "done"]
    if args.json:
        return _print_json(rows)
    for t in rows:
        print(_task_line(t))
    if not rows:
        print("(no tasks)")


def _running(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/meta", timeout=1) as r:
            return b'"omabench"' in r.read(4096)
    except OSError:
        return False


def cmd_open(args):
    """Open the web UI. With --start, start the server first if it is not up
    (detached, loopback only, your default database). The bar widget uses this."""
    import subprocess
    import time
    import webbrowser
    if not _running(args.port):
        if not args.start:
            sys.exit(f"Omabench is not running on port {args.port}. Start it with "
                     f"`omabench serve`, `omabench open --start` or `omabench service install`.")
        cmd = [sys.executable, "-m", "omabench"] + (["--db", args.db] if args.db else []) + \
              ["serve", "--port", str(args.port)]
        env = dict(__import__("os").environ)
        env["PYTHONPATH"] = str(__import__("pathlib").Path(__file__).resolve().parent.parent)
        subprocess.Popen(cmd, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            time.sleep(0.1)
            if _running(args.port):
                break
        else:
            sys.exit("started the server, but it did not answer within 3 seconds")
    url = f"http://127.0.0.1:{args.port}/" + (f"#/{args.to}" if args.to else "")
    webbrowser.open(url)
    print(url)


def cmd_skill(args):
    from . import skill
    if args.action == "show":
        print(skill.text(), end="")
    elif args.action == "install":
        for p in skill.install():
            print(f"installed {p}")
    else:
        for p in skill.uninstall():
            print(f"removed {p}")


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
        if not s["known"]:
            sys.exit(f"could not read the Serve status: {s.get('error', 'unknown error')}")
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
        if not r["ok"]:
            sys.exit(f"failed: {r['reason']}")
        print(r.get("note") and f"nothing to remove: {args.path} is not mounted" or "removed the mount")


def cmd_service(args):
    from .integrations import service
    if args.action == "install":
        r = service.install(port=args.port)
        if not r["ok"]:
            sys.exit(r.get("reason") or f"unit state: {r.get('state')}")
        print(f"installed and started: {r['unit']}\nstate: {r['state']}")
    else:
        r = service.uninstall()
        if not r["ok"]:
            sys.exit(f"failed: {r['reason']}")
        print("nothing to remove: the service is not installed" if r.get("note") == "not installed"
              else "service removed" + (f" ({r['note']})" if r.get("note") else ""))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="omabench", description="A personal project management suite.")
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

    # -- the asks inbox --------------------------------------------------
    ak = sub.add_parser("ask", help="file a decision you need from the person (agents use this)")
    ak.add_argument("project"); ak.add_argument("question")
    ak.add_argument("--options", help='choices, separated by "|"')
    ak.add_argument("--why", help="what the answer unblocks, and any recommendation")
    ak.add_argument("--by", help="who is asking, e.g. claude-code; answers are collected by this")
    ak.add_argument("--due", help="YYYY-MM-DD, when the answer is needed by")
    ak.add_argument("--json", action="store_true")
    ak.set_defaults(func=cmd_ask)

    ib = sub.add_parser("inbox", help="decisions waiting on you, every project, oldest first")
    ib.add_argument("--by", help="only asks from this asker")
    ib.add_argument("--project")
    ib.add_argument("--json", action="store_true")
    ib.set_defaults(func=cmd_inbox)

    an = sub.add_parser("answer", help="answer an ask (a number picks that option)")
    an.add_argument("id", type=int); an.add_argument("response", nargs="?")
    an.add_argument("--drop", action="store_true", help="close it without deciding")
    an.set_defaults(func=cmd_answer)

    aw = sub.add_parser("answers", help="answered asks, newest first (askers collect these)")
    aw.add_argument("--by"); aw.add_argument("--since", help="ISO time")
    aw.add_argument("--json", action="store_true")
    aw.set_defaults(func=cmd_answers)

    bd = sub.add_parser("badge", help="asks waiting + overdue tasks (for a bar widget)")
    bd.add_argument("--json", action="store_true")
    bd.set_defaults(func=cmd_badge)

    # -- tasks -------------------------------------------------------------
    tk = sub.add_parser("task", help="task operations")
    tks = tk.add_subparsers(dest="sub", required=True)
    ta = tks.add_parser("add"); ta.add_argument("project"); ta.add_argument("title")
    ta.add_argument("--assignee"); ta.add_argument("--due")
    ta.add_argument("--status", default="todo", choices=["todo", "doing", "blocked", "done"])
    ta.add_argument("--json", action="store_true")
    ta.set_defaults(func=cmd_task_add)
    td = tks.add_parser("done"); td.add_argument("id", type=int)
    td.set_defaults(func=lambda a: cmd_task_set(a, status="done"))
    tset = tks.add_parser("set"); tset.add_argument("id", type=int)
    tset.add_argument("--status", choices=["todo", "doing", "blocked", "done"])
    tset.add_argument("--assignee"); tset.add_argument("--due")
    tset.set_defaults(func=cmd_task_set)

    tl = sub.add_parser("tasks", help="list tasks (all projects unless one is named)")
    tl.add_argument("project", nargs="?")
    tl.add_argument("--status"); tl.add_argument("--assignee")
    tl.add_argument("--open", action="store_true", help="hide done tasks")
    tl.add_argument("--json", action="store_true")
    tl.set_defaults(func=cmd_tasks)

    op = sub.add_parser("open", help="open the web UI in your browser")
    op.add_argument("--port", type=int, default=7790)
    op.add_argument("--start", action="store_true", help="start the server if it is not running")
    op.add_argument("--to", choices=["inbox", "overview"], help="open this page")
    op.set_defaults(func=cmd_open)

    sk = sub.add_parser("skill", help="teach coding agents to use Omabench")
    sk.add_argument("action", choices=["install", "uninstall", "show"])
    sk.set_defaults(func=cmd_skill)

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
