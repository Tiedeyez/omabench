"""Dashboard — where a project stands, computed from the rows it already has.

Nothing here is stored and nothing here is new data: every number is a count of
rows the other modules own, and every number is counted by the *stored* status
so that a figure on the dashboard and the filtered list behind it can never
disagree. Two views:

    project(conn, pid)      one project, in full
    overview(conn)          one line per project

Read-only and deterministic for a given `today`.

Vocabulary
- A status is whatever the row holds. The API does not police status values, so
  an unfamiliar one is kept and counted (bucket "other") rather than dropped —
  totals always add up to the number of rows.
- A *bucket* is the dashboard's reading of a status: done / in_progress /
  blocked / not_started / set_aside / other. Percent done ignores set-aside
  work (a rejected requirement is not unfinished work).
- "Open" follows the RAID vocabulary: anything not closed, accepted or decided.
- Coverage is `api._matrix` — one definition of "traced", three renderings
  (the matrix screen, the traceability document, and this).
"""
from __future__ import annotations

import datetime as _dt
import sqlite3
from typing import Any

HORIZON_DAYS = 14

BUCKETS = ("done", "in_progress", "blocked", "not_started", "set_aside", "other")

# status -> bucket, in the order the dashboard lists them (furthest along first)
_FLOW: dict[str, tuple[tuple[str, str], ...]] = {
    "tasks": (("done", "done"), ("doing", "in_progress"), ("blocked", "blocked"),
              ("todo", "not_started")),
    "requirements": (("verified", "done"), ("delivered", "done"),
                     ("in_progress", "in_progress"), ("approved", "not_started"),
                     ("proposed", "not_started"), ("deferred", "set_aside"),
                     ("rejected", "set_aside")),
    "stories": (("done", "done"), ("review", "in_progress"),
                ("in_progress", "in_progress"), ("ready", "not_started"),
                ("backlog", "not_started")),
}

# A test's status read as an outcome. The canonical five come first; the rest
# are spellings people reach for when they type a status by hand through the API.
_TEST_ORDER = ("passed", "failed", "blocked", "ready", "draft")
_TEST_OUTCOME = {
    "passed": "pass", "pass": "pass",
    "partly": "partial", "partial": "partial", "partially_passed": "partial",
    "failed": "fail", "fail": "fail",
    "blocked": "blocked",
    "ready": "not_run", "draft": "not_run", "not_run": "not_run",
}
TEST_OUTCOMES = ("pass", "partial", "fail", "blocked", "not_run", "other")

_RAID_KINDS = ("risk", "assumption", "issue", "decision")
_RAID_CLOSED = ("closed", "accepted", "decided")
_LEVELS = ("high", "medium", "low")
_MS_DONE = ("hit", "missed")


# -- small helpers ----------------------------------------------------------- #
def _today(today: Any = None) -> _dt.date:
    if isinstance(today, _dt.date):
        return today
    if today:
        try:
            return _dt.date.fromisoformat(str(today))
        except ValueError:
            raise ValueError(f"today must be YYYY-MM-DD, not '{today}'")
    return _dt.date.today()


def _date(s: Any) -> _dt.date | None:
    """A stored date, or None. Dates are free text in the database; one that
    does not parse is treated as no date rather than failing the whole view."""
    try:
        return _dt.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def _local_date(stamp: Any) -> _dt.date | None:
    """The local calendar day of a stored UTC timestamp — `today` is local, and
    a row made late in the evening must not come out a day in the future."""
    try:
        return _dt.datetime.fromisoformat(str(stamp)).astimezone().date()
    except ValueError:
        return _date(stamp)


def _norm(s: Any) -> str:
    return str(s or "").strip().lower().replace(" ", "_").replace("-", "_")


def _pct(done: int, total: int) -> int:
    """Whole percent that never rounds to a claim the rows do not support:
    99.6% is 99 until the last item lands, and 0.4% is 1 once anything has."""
    if total <= 0:
        return 0
    p = int(100 * done / total + 0.5)
    if done < total:
        p = min(p, 99)
    if done > 0:
        p = max(p, 1)
    return p


def _rows(conn: sqlite3.Connection, sql: str, pid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, (pid,))]


def _flow(rows: list[dict], kind: str) -> dict:
    """Count rows by stored status, canonical statuses first and in order."""
    order = _FLOW[kind]
    bucket_of = dict(order)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"] or ""] = counts.get(r["status"] or "", 0) + 1
    by_status = [{"status": s, "count": counts.pop(s, 0), "bucket": b} for s, b in order]
    by_status += [{"status": s, "count": n, "bucket": "other"}
                  for s, n in sorted(counts.items())]
    buckets = dict.fromkeys(BUCKETS, 0)
    for e in by_status:
        buckets[e["bucket"]] += e["count"]
    total = len(rows)
    active = total - buckets["set_aside"]
    return {"total": total, "active": active, "by_status": by_status,
            "buckets": buckets, "percent_done": _pct(buckets["done"], active)}


def _is_open_raid(status: str) -> bool:
    return _norm(status) not in _RAID_CLOSED


def _by_impact(rows: list[dict]) -> list[dict]:
    counts = dict.fromkeys(_LEVELS + ("",), 0)
    for r in rows:
        lvl = _norm(r["impact"])
        counts[lvl if lvl in _LEVELS else ""] += 1
    return [{"impact": lvl, "count": counts[lvl]} for lvl in _LEVELS + ("",)]


# -- one project -------------------------------------------------------------- #
def project(conn: sqlite3.Connection, pid: int, today: Any = None) -> dict:
    from . import api                      # coverage and counts have one definition

    day = _today(today)
    horizon = day + _dt.timedelta(days=HORIZON_DAYS)
    p = api._get(conn, "project", pid)

    tasks = _rows(conn, "SELECT id, title, assignee, status, start_date, due_date, "
                        "milestone_id FROM task WHERE project_id = ? ORDER BY id", pid)
    reqs = _rows(conn, "SELECT id, status FROM requirement WHERE project_id = ?", pid)
    stories = _rows(conn, "SELECT id, status FROM story WHERE project_id = ?", pid)
    tests = _rows(conn, "SELECT id, status FROM test_case WHERE project_id = ?", pid)
    raid = _rows(conn, "SELECT id, code, kind, summary, owner, probability, impact, "
                       "status, due_date, created_at FROM raid WHERE project_id = ? "
                       "ORDER BY code", pid)
    milestones = _rows(conn, "SELECT id, name, due_date, status FROM milestone "
                             "WHERE project_id = ? ORDER BY id", pid)
    actions = _rows(conn, "SELECT id, description, owner, due_date, status "
                          "FROM action_item WHERE project_id = ? ORDER BY id", pid)

    # -- progress ------------------------------------------------------------ #
    progress = {"tasks": _flow(tasks, "tasks"),
                "requirements": _flow(reqs, "requirements"),
                "stories": _flow(stories, "stories")}
    headline = {"basis": None, "done": 0, "total": 0, "percent": 0}
    for basis in ("tasks", "requirements", "stories"):
        f = progress[basis]
        if f["active"]:
            headline = {"basis": basis, "done": f["buckets"]["done"],
                        "total": f["active"], "percent": f["percent_done"]}
            break
    progress["headline"] = headline

    # -- milestones ---------------------------------------------------------- #
    per_ms: dict[int, list[int]] = {}
    for t in tasks:
        if t["milestone_id"]:
            tally = per_ms.setdefault(t["milestone_id"], [0, 0])
            tally[0] += 1
            tally[1] += _norm(t["status"]) == "done"
    ms_items = []
    for m in milestones:
        due = _date(m["due_date"])
        status = _norm(m["status"])
        days = (due - day).days if due else None
        if status in _MS_DONE:
            state = status
        elif due and due < day:
            state = "overdue"              # the date has gone and nobody has called it
        elif status == "at_risk":
            state = "at_risk"
        elif due and due <= horizon:
            state = "due_soon"
        else:
            state = "planned"
        n_tasks, n_done = per_ms.get(m["id"], (0, 0))
        ms_items.append({"id": m["id"], "name": m["name"], "due_date": m["due_date"] if due else None,
                         "status": m["status"], "state": state, "days": days,
                         "tasks_total": n_tasks, "tasks_done": n_done})
    ms_items.sort(key=lambda m: (m["due_date"] is None, m["due_date"] or "", m["id"]))
    ms_counts = {s: 0 for s in ("hit", "missed", "overdue", "at_risk", "due_soon", "planned")}
    for m in ms_items:
        ms_counts[m["state"]] += 1
    # the next one to hit is the earliest dated milestone still open — an overdue
    # one is still next, and says so
    open_dated = [m for m in ms_items if m["state"] not in _MS_DONE and m["due_date"]]
    ms = {"total": len(ms_items), "counts": ms_counts, "items": ms_items,
          "next": open_dated[0] if open_dated else None,
          "undated": sum(1 for m in ms_items if not m["due_date"])}

    # -- due and overdue ------------------------------------------------------ #
    dated = []

    def due_item(kind, row, label, owner, tab, module, code=""):
        due = _date(row["due_date"])
        if due:
            dated.append({"type": kind, "id": row["id"], "code": code, "label": label,
                          "owner": owner or "", "due_date": row["due_date"][:10],
                          "days": (due - day).days, "status": row["status"],
                          "tab": tab, "module": module})

    for t in tasks:
        if _norm(t["status"]) != "done":
            due_item("task", t, t["title"], t["assignee"], "plan", "tasks")
    for m in milestones:
        if _norm(m["status"]) not in _MS_DONE:
            due_item("milestone", m, m["name"], "", "plan", "milestones")
    for a in actions:
        if _norm(a["status"]) == "open":
            due_item("action", a, a["description"], a["owner"], "actions", "actions")
    for r in raid:
        if _is_open_raid(r["status"]):
            due_item(r["kind"] if r["kind"] in _RAID_KINDS else "raid", r, r["summary"],
                     r["owner"], "raid", "raid", r["code"])
    dated.sort(key=lambda d: (d["due_date"], d["type"], d["id"]))
    due = {"horizon_days": HORIZON_DAYS, "until": horizon.isoformat(),
           "overdue": [d for d in dated if d["days"] < 0],
           "upcoming": [d for d in dated if 0 <= d["days"] <= HORIZON_DAYS]}

    # -- tests and coverage --------------------------------------------------- #
    t_counts: dict[str, int] = {}
    for t in tests:
        t_counts[t["status"] or ""] = t_counts.get(t["status"] or "", 0) + 1
    t_by = [{"status": s, "count": t_counts.pop(s, 0), "outcome": _TEST_OUTCOME[s]}
            for s in _TEST_ORDER]
    t_by += [{"status": s, "count": n, "outcome": _TEST_OUTCOME.get(_norm(s), "other")}
             for s, n in sorted(t_counts.items())]
    outcomes = dict.fromkeys(TEST_OUTCOMES, 0)
    for e in t_by:
        outcomes[e["outcome"]] += e["count"]
    test_block = {"total": len(tests), "by_status": t_by, "outcomes": outcomes,
                  "percent_passed": _pct(outcomes["pass"], len(tests))}

    matrix = api._matrix(conn, pid)
    shape = {"traced": 0, "tests_only": 0, "stories_only": 0, "untraced": 0}
    for r in matrix["requirements"]:
        has_s, has_t = bool(r["stories"]), bool(r["tests"])
        shape["traced" if has_s and has_t else "tests_only" if has_t
              else "stories_only" if has_s else "untraced"] += 1
    c = matrix["coverage"]
    coverage = {**c, "gaps": len(c["uncovered"]), "breakdown": shape,
                "percent": _pct(c["covered"], c["total"])}

    # -- RAID ------------------------------------------------------------------ #
    kinds = []
    for k in _RAID_KINDS:
        mine = [r for r in raid if r["kind"] == k]
        kinds.append({"kind": k, "total": len(mine),
                      "open": sum(1 for r in mine if _is_open_raid(r["status"]))})
    rank = {"high": 0, "medium": 1, "low": 2}

    def exposure(k):
        live = [r for r in raid if r["kind"] == k and _is_open_raid(r["status"])]
        by_status: dict[str, int] = {}
        for r in live:
            by_status[r["status"] or ""] = by_status.get(r["status"] or "", 0) + 1
        return live, {"open": len(live), "by_impact": _by_impact(live),
                      "by_status": [{"status": s, "count": n}
                                    for s, n in sorted(by_status.items(),
                                                       key=lambda kv: (kv[0] != "open", kv[0]))]}

    live_risks, risks = exposure("risk")
    live_issues, issues = exposure("issue")
    top = sorted(live_risks + live_issues,
                 key=lambda r: (rank.get(_norm(r["impact"]), 3),
                                rank.get(_norm(r["probability"]), 3),
                                r["due_date"] or "9999", r["code"]))

    def raid_row(r):
        d = _date(r["due_date"])
        return {"id": r["id"], "code": r["code"], "kind": r["kind"], "summary": r["summary"],
                "owner": r["owner"] or "", "impact": r["impact"] or "",
                "probability": r["probability"] or "", "status": r["status"],
                "due_date": r["due_date"] if d else None,
                "days": (d - day).days if d else None}

    pending = []
    for r in raid:
        if r["kind"] == "decision" and _is_open_raid(r["status"]):
            row = raid_row(r)
            made = _local_date(r["created_at"])
            row["age_days"] = max(0, (day - made).days) if made else None
            pending.append(row)
    pending.sort(key=lambda r: (r["due_date"] or "9999", r["code"]))
    raid_block = {"kinds": kinds, "risks": risks, "issues": issues,
                  "top": [raid_row(r) for r in top[:8]], "top_total": len(top),
                  "decisions_pending": pending}

    # -- workload --------------------------------------------------------------- #
    people: dict[str, dict] = {}

    def person(name):
        name = (name or "").strip()
        key = name.lower()
        if key not in people:
            people[key] = {"assignee": name,
                           "tasks": {"todo": 0, "doing": 0, "blocked": 0, "done": 0, "other": 0},
                           "open_tasks": 0, "overdue_tasks": 0, "open_actions": 0}
        return people[key]

    for t in tasks:
        who = person(t["assignee"])
        status = _norm(t["status"])
        who["tasks"][status if status in who["tasks"] else "other"] += 1
        if status != "done":
            who["open_tasks"] += 1
            d = _date(t["due_date"])
            if d and d < day:
                who["overdue_tasks"] += 1
    for a in actions:
        if _norm(a["status"]) == "open":
            person(a["owner"])["open_actions"] += 1
    workload = sorted(people.values(),
                      key=lambda w: (-(w["open_tasks"] + w["open_actions"]),
                                     w["assignee"] == "", w["assignee"].lower()))

    return {
        "project": {k: p[k] for k in ("id", "key", "name", "summary", "status", "space",
                                      "sponsor", "start_date", "target_date")},
        "today": day.isoformat(),
        "progress": progress,
        "milestones": ms,
        "due": due,
        "tests": test_block,
        "coverage": coverage,
        "raid": raid_block,
        "workload": workload,
    }


# -- every project, one line each -------------------------------------------- #
def overview(conn: sqlite3.Connection, space: str | None = None, today: Any = None) -> dict:
    """One row per project. Serves the same projects `GET /api/projects` does,
    narrowed by the same `space` filter — it is a local view, not a shared one,
    and is deliberately not offered under `/api/spaces/`."""
    day = _today(today)
    q, args = "SELECT id FROM project", []
    if space:
        q, args = q + " WHERE space = ?", [space]
    q += " ORDER BY status = 'active' DESC, name COLLATE NOCASE"
    rows = []
    for (pid,) in conn.execute(q, args).fetchall():
        d = project(conn, pid, day)
        head = d["progress"]["headline"]
        flow = d["progress"][head["basis"]] if head["basis"] else None
        rows.append({
            **{k: d["project"][k] for k in ("id", "key", "name", "status", "space",
                                            "target_date")},
            "progress": {**head, "buckets": flow["buckets"] if flow else None},
            "milestones": {"total": d["milestones"]["total"], **d["milestones"]["counts"]},
            "next_milestone": d["milestones"]["next"],
            "overdue": len(d["due"]["overdue"]),
            "due_soon": len(d["due"]["upcoming"]),
            "risks_open": d["raid"]["risks"]["open"],
            "issues_open": d["raid"]["issues"]["open"],
            "decisions_pending": len(d["raid"]["decisions_pending"]),
        })
    return {"today": day.isoformat(), "space": space or None,
            "horizon_days": HORIZON_DAYS, "projects": rows}


# -- plain text, for the terminal --------------------------------------------- #
def _when(days: int | None) -> str:
    if days is None:
        return "no date"
    if days == 0:
        return "today"
    n = abs(days)
    unit = "day" if n == 1 else "days"
    return f"in {n} {unit}" if days > 0 else f"{n} {unit} late"


def _words(s: str) -> str:
    return str(s).replace("_", " ")


def meter(percent: float, cells: int = 20) -> str:
    """A proportion as a row of blocks: full for done, light for the rest."""
    n = max(0, min(cells, round(cells * (percent or 0) / 100)))
    return "\u2588" * n + "\u2591" * (cells - n)


def render_text(d: dict) -> str:
    p = d["project"]
    title = f"{p['name']} — dashboard as of {d['today']}"
    out = [title, "\u2550" * len(title), ""]

    head = d["progress"]["headline"]
    if head["basis"]:
        out.append(f"Progress      {head['percent']}% done "
                   f"({head['done']} of {head['total']} {head['basis']})")
        out.append(f"              {meter(head['percent'], 30)}")
    else:
        out.append("Progress      nothing tracked yet")
    for basis in ("tasks", "requirements", "stories"):
        f = d["progress"][basis]
        if f["total"]:
            parts = " · ".join(f"{_words(e['status'] or 'no status')} {e['count']}"
                               for e in f["by_status"] if e["count"])
            out.append(f"  {basis:<13} {meter(f['percent_done'], 10)} {parts}")
    out.append("")

    ms = d["milestones"]
    if ms["total"]:
        parts = " · ".join(f"{n} {_words(s)}" for s, n in ms["counts"].items() if n)
        out.append(f"Milestones    {parts}")
        for m in ms["items"]:
            tail = "" if m["state"] in _MS_DONE else f"  ({_when(m['days'])})"
            out.append(f"  {m['due_date'] or 'no date   '}  {_words(m['state']):<9} "
                       f"{m['name']}{tail}")
        out.append("")

    for key, title in (("overdue", "Overdue"),
                       ("upcoming", f"Due in the next {d['due']['horizon_days']} days")):
        items = d["due"][key]
        out.append(f"{title} ({len(items)})")
        for i in items:
            label = f"{i['code']} {i['label']}".strip()
            out.append(f"  {i['due_date']}  {i['type']:<10} {label} — "
                       f"{i['owner'] or 'unassigned'} ({_when(i['days'])})")
        out.append("")

    t = d["tests"]
    if t["total"]:
        parts = " · ".join(f"{_words(e['status'] or 'no status')} {e['count']}"
                           for e in t["by_status"] if e["count"])
        out.append(f"Tests         {parts}")
    c = d["coverage"]
    if c["total"]:
        b = c["breakdown"]
        out.append(f"Coverage      {c['covered']} of {c['total']} requirements traced · "
                   f"must-haves {c['must_covered']} of {c['must_total']}")
        out.append(f"              {meter(100 * c['covered'] / c['total'], 30)}")
        out.append(f"  story and test {b['traced']} · test only {b['tests_only']} · "
                   f"story only {b['stories_only']} · neither {b['untraced']}")
    if t["total"] or c["total"]:
        out.append("")

    r = d["raid"]

    def impacts(block):
        return ", ".join(f"{e['impact'] or 'unrated'} {e['count']}"
                         for e in block["by_impact"] if e["count"])

    kinds = {k["kind"]: k for k in r["kinds"]}
    out.append(f"RAID          risks open {r['risks']['open']}"
               + (f" ({impacts(r['risks'])})" if r["risks"]["open"] else "")
               + f" · issues open {r['issues']['open']}"
               + (f" ({impacts(r['issues'])})" if r["issues"]["open"] else "")
               + f" · assumptions open {kinds['assumption']['open']}"
               + f" · decisions pending {len(r['decisions_pending'])}")
    for x in r["top"]:
        out.append(f"  {x['code']}  {x['impact'] or 'unrated':<7} {x['summary']} — "
                   f"{x['owner'] or 'unassigned'}")
    if r["decisions_pending"]:
        out += ["", f"Decisions waiting ({len(r['decisions_pending'])})"]
        for x in r["decisions_pending"]:
            due = f", due {x['due_date']}" if x["due_date"] else ""
            out.append(f"  {x['code']}  {x['summary']} — waiting on "
                       f"{x['owner'] or 'nobody yet'}{due}")
    out.append("")

    if d["workload"]:
        out.append("Workload")
        width = max(len(w["assignee"] or "unassigned") for w in d["workload"])
        most = max(w["open_tasks"] for w in d["workload"])
        for w in d["workload"]:
            tk = w["tasks"]
            parts = [f"{tk[s]} {s}" for s in ("todo", "doing", "blocked", "other") if tk[s]]
            line = (f"  {(w['assignee'] or 'unassigned'):<{width}}  "
                    f"{chr(0x2588) * min(w['open_tasks'], 20):<{min(most, 20)}}  "
                    f"{w['open_tasks']} open" + (f" ({', '.join(parts)})" if parts else ""))
            if w["overdue_tasks"]:
                line += f" · {w['overdue_tasks']} overdue"
            if w["open_actions"]:
                line += f" · {w['open_actions']} action{'' if w['open_actions'] == 1 else 's'}"
            if tk["done"]:
                line += f" · {tk['done']} done"
            out.append(line)
    return "\n".join(out).rstrip() + "\n"


def render_overview_text(o: dict) -> str:
    rows = o["projects"]
    if not rows:
        return "(no projects)\n"
    width = max(len(r["key"]) for r in rows)
    out = [f"All projects as of {o['today']}", "\u2550" * len(f"All projects as of {o['today']}"), ""]
    for r in rows:
        head = r["progress"]
        prog = (f"{meter(head['percent'], 12)} {head['percent']:>3}% "
                f"{head['done']}/{head['total']} {head['basis']}"
                if head["basis"] else f"{meter(0, 12)}   — nothing tracked")
        nxt = r["next_milestone"]
        nxt_s = (f"next: {nxt['name']} {nxt['due_date']} ({_when(nxt['days'])})"
                 if nxt else "next: —")
        out.append(f"{r['key']:<{width}}  {_words(r['status']):<9}  {prog:<41}  "
                   f"{r['overdue']} overdue · {r['risks_open']} risks · "
                   f"{r['issues_open']} issues  {nxt_s}")
    return "\n".join(out) + "\n"
