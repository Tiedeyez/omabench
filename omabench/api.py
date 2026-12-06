"""JSON API dispatch.

`handle(method, path, query, body, conn)` returns `(status, payload)`.
The server layer owns HTTP; this layer owns data + rules.

Resources are declared in `RESOURCES` with their writable columns and the
per-project code prefix (if any). CRUD is generic over that table; anything
richer gets an explicit branch.
"""
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from . import dashboard, db, reports

Json = dict[str, Any]


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# resource name -> (table, writable columns, code prefix or None, code kind-column or None)
RESOURCES: dict[str, tuple[str, tuple[str, ...], str | None, str | None]] = {
    "projects": ("project",
                 ("key", "name", "summary", "status", "problem", "objectives",
                  "scope_in", "scope_out", "sponsor", "start_date", "target_date",
                  "space"),
                 None, None),
    "stakeholders": ("stakeholder",
                     ("project_id", "name", "role", "org", "influence", "interest",
                      "raci", "contact", "notes"),
                     None, None),
    "requirements": ("requirement",
                     ("project_id", "title", "detail", "kind", "priority", "status",
                      "rationale", "acceptance", "source_id"),
                     "REQ", None),
    "stories": ("story",
                ("project_id", "epic", "as_a", "i_want", "so_that", "points", "status"),
                "US", None),
    "test_cases": ("test_case",
                   ("project_id", "title", "steps", "expected", "status", "last_run"),
                   "TC", None),
    "raid": ("raid",
             ("project_id", "kind", "summary", "detail", "owner", "probability",
              "impact", "status", "response", "due_date", "options", "asked_by"),
             None, "kind"),  # prefix derived from kind, see _raid_prefix
    "milestones": ("milestone",
                   ("project_id", "name", "due_date", "status"), None, None),
    "tasks": ("task",
              ("project_id", "milestone_id", "title", "assignee", "status",
               "start_date", "due_date"),
              None, None),
    "meetings": ("meeting",
                 ("project_id", "title", "met_on", "attendees", "notes_md"), None, None),
    "action_items": ("action_item",
                     ("project_id", "meeting_id", "description", "owner", "due_date", "status"),
                     None, None),
    "activity": ("activity", (), None, None),   # read-only; written by _log
    "links": ("link",
              ("project_id", "from_type", "from_id", "to_type", "to_id", "relation"),
              None, None),
}

# What may sit at each end of a traceability link.
LINKABLE = ("requirement", "story", "test_case", "raid", "task", "milestone")

_RAID_PREFIX = {"risk": "RSK", "assumption": "ASM", "issue": "ISS", "decision": "DEC"}

_PATH = re.compile(r"^/api/([a-z_]+)(?:/(\d+))?(?:/([a-z_]+))?$")


def handle(method: str, path: str, query: dict, body: Json | None,
           conn: sqlite3.Connection) -> tuple[int, Json | list]:
    try:
        return _route(method, path, query, body, conn)
    except ApiError as e:
        return e.status, {"error": e.message}
    except sqlite3.IntegrityError as e:
        return 409, {"error": f"constraint: {e}"}
    except (KeyError, ValueError, TypeError) as e:
        return 400, {"error": str(e)}


def _route(method, path, query, body, conn):
    if path == "/api/meta":
        return 200, {"app": "omabench", "version": _version(), "projects":
                     conn.execute("SELECT COUNT(*) FROM project").fetchone()[0]}

    if path == "/api/theme":
        from .integrations import omarchy
        return 200, omarchy.tokens()

    if path == "/api/brand":
        from .integrations import omarchy
        return 200, omarchy.icon()

    # Restoring an export. Named rather than pattern-matched, because the
    # generic route below only accepts a numeric id after a resource.
    if path == "/api/projects/import":
        if method != "POST":
            raise ApiError(405, method)
        return 201, import_project(conn, body or {})

    # Every project on one line. It serves exactly the projects the plain
    # `/api/projects` list does (and takes the same `space` filter), so it is a
    # local view like that list — it is deliberately NOT mounted under
    # `/api/spaces/`, where the private space has to be refused.
    if path == "/api/overview":
        if method != "GET":
            raise ApiError(405, method)
        return 200, dashboard.overview(conn, query.get("space") or None,
                                       query.get("today"))

    # -- the asks inbox --------------------------------------------------- #
    # `/api/inbox`                  decisions waiting on you, every project
    # `/api/inbox/answered`         answered asks, for the asker to collect
    # `/api/inbox/<id>/answer`      POST {response}: decide it
    # `/api/badge`                  two numbers for a bar widget
    if path.startswith("/api/inbox") or path == "/api/badge":
        from . import inbox
        return inbox.route(method, path, query, body or {}, conn)

    # -- spaces ---------------------------------------------------------- #
    # `/api/spaces`                 what spaces exist
    # `/api/spaces/<key>/digest`    a shareable status roll-up for one space
    #
    # The digest is the ONLY endpoint a shared surface is given, and it refuses
    # the private space by name. Containment lives here, in the server, so a
    # bug or an injected instruction on the far side of a group chat still
    # cannot reach personal work.
    if path == "/api/spaces":
        return 200, _spaces(conn)
    m_sp = re.fullmatch(r"/api/spaces/([A-Za-z0-9_-]{1,40})/digest", path)
    if m_sp:
        key = m_sp.group(1)
        if key == db.PRIVATE_SPACE:
            raise ApiError(403, f"the '{db.PRIVATE_SPACE}' space is private and "
                                f"is never served through a shared digest")
        if not conn.execute("SELECT 1 FROM project WHERE space = ? LIMIT 1",
                            (key,)).fetchone():
            raise ApiError(404, f"no space named '{key}'")
        return 200, {"space": key, "body_md": reports.space_digest(conn, key)}

    m = _PATH.match(path)
    if not m:
        raise ApiError(404, f"no route: {path}")
    resource, rid, sub = m.group(1), m.group(2), m.group(3)
    rid = int(rid) if rid else None

    if resource not in RESOURCES:
        raise ApiError(404, f"unknown resource: {resource}")
    table, cols, prefix, kind_col = RESOURCES[resource]

    # sub-resources / generated docs
    if resource == "projects" and rid and sub:
        if method != "GET":
            raise ApiError(405, method)
        return 200, _project_sub(conn, rid, sub, query)

    if method == "GET" and rid is None:
        return 200, _list(conn, table, query)
    if method == "GET":
        return 200, _get(conn, table, rid)
    if method == "POST" and rid is None:
        row = _create(conn, resource, table, cols, prefix, kind_col, body or {})
        if resource == "meetings":
            _harvest_actions(conn, row)
        return 201, row
    if method in ("PATCH", "PUT") and rid:
        row = _update(conn, table, cols, rid, body or {})
        if resource == "meetings":
            _harvest_actions(conn, row)
        return 200, row
    if method == "DELETE" and rid:
        _delete(conn, table, rid)
        return 200, {"ok": True}
    raise ApiError(405, f"{method} {path}")


# -- generic CRUD --------------------------------------------------------- #
def _list(conn, table, query):
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    clauses, args = [], []
    if "project_id" in cols and query.get("project_id"):
        clauses.append("project_id = ?")
        args.append(int(query["project_id"]))
    # any other query key that names a real column is an equality filter
    for k, v in query.items():
        if k in ("project_id", "order", "limit"):
            continue
        if k in cols:
            clauses.append(f"{k} = ?")
            args.append(v)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    order = " ORDER BY code" if "code" in cols else " ORDER BY id"
    rows = conn.execute(f"SELECT * FROM {table}{where}{order}", args).fetchall()
    return [dict(r) for r in rows]


def _get(conn, table, rid):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (rid,)).fetchone()
    if not row:
        raise ApiError(404, f"{table} {rid} not found")
    return dict(row)


def _create(conn, resource, table, cols, prefix, kind_col, body):
    data = {k: body[k] for k in cols if k in body}
    _require(data, _required_for(resource))
    if resource == "links":
        for end in ("from_type", "to_type"):
            if data.get(end) not in LINKABLE:
                raise ApiError(422, f"{end} must be one of {', '.join(LINKABLE)}")
        if data.get("relation") == "depends_on":
            if data.get("from_type") != "task" or data.get("to_type") != "task":
                raise ApiError(422, "depends_on is task→task only")
            if data.get("from_id") == data.get("to_id"):
                raise ApiError(422, "a task cannot depend on itself")
    ts = db.now_iso()
    if resource == "projects" and "key" not in data:
        data["key"] = _slug(data.get("name", ""))
    if prefix or resource == "raid":
        pid = int(data["project_id"])
        if resource == "raid":
            pfx = _RAID_PREFIX.get(data.get("kind", ""), "RAID")
            data["code"] = db.next_code(conn, table, pid, pfx, kind=data.get("kind"))
        else:
            data["code"] = db.next_code(conn, table, pid, prefix)
    # not every table carries both timestamps (link is create-only)
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    stamps = [c for c in ("created_at", "updated_at") if c in have]
    fields = list(data) + stamps
    vals = list(data.values()) + [ts] * len(stamps)
    ph = ", ".join("?" * len(fields))
    cur = conn.execute(
        f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({ph})", vals)
    row = _get(conn, table, cur.lastrowid)
    _log(conn, table, "created", row)
    return row


def _update(conn, table, cols, rid, body):
    data = {k: body[k] for k in cols if k in body}
    if not data:
        return _get(conn, table, rid)
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    if "updated_at" in have:
        data["updated_at"] = db.now_iso()
    before = _get(conn, table, rid)
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE {table} SET {sets} WHERE id = ?", list(data.values()) + [rid])
    if table == "raid" and before.get("kind") == "decision" and "status" in data:
        # However a decision gets settled (the inbox, the RAID form, an import),
        # stamp when, so whoever asked can collect the answer; reopening clears it.
        from .inbox import OPEN
        was, now = before.get("status") in OPEN, data["status"] in OPEN
        if was and not now:
            conn.execute("UPDATE raid SET answered_at = ? WHERE id = ?", (db.now_iso(), rid))
        elif now and not was:
            conn.execute("UPDATE raid SET answered_at = NULL WHERE id = ?", (rid,))
    row = _get(conn, table, rid)
    _log(conn, table, "changed", row, before)
    return row


def _delete(conn, table, rid):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (rid,)).fetchone()
    if not row:
        raise ApiError(404, f"{table} {rid} not found")
    row = dict(row)
    # log before the row goes, and only if the project itself survives —
    # deleting a project cascades its own log away, which is correct
    if table != "project":
        _log(conn, table, "deleted", row)
    conn.execute(f"DELETE FROM {table} WHERE id = ?", (rid,))


# -- project sub-resources --------------------------------------------------- #
def _project_sub(conn, pid, sub, query):
    _get(conn, "project", pid)  # 404 if missing
    if sub == "summary":
        return _project_summary(conn, pid)
    if sub == "dashboard":
        return dashboard.project(conn, pid, query.get("today"))
    if sub == "charter":
        return {"kind": "charter", "body_md": reports.charter(conn, pid)}
    if sub == "status":
        return {"kind": "status", "body_md": reports.status_report(conn, pid)}
    docs = {
        "register": reports.requirements_register,
        "raid_log": reports.raid_log,
        "stakeholder_register": reports.stakeholder_register,
        "traceability": reports.traceability_matrix,
        "brd": reports.brd,
    }
    if sub in docs:
        return {"kind": sub, "body_md": docs[sub](conn, pid)}
    if sub == "matrix":
        return _matrix(conn, pid)
    if sub == "export":
        return export_project(conn, pid)
    if sub == "activity":
        rows = conn.execute(
            "SELECT * FROM activity WHERE project_id = ? ORDER BY at DESC, id DESC "
            "LIMIT ?", (pid, int(query.get("limit", 200)))).fetchall()
        return {"activity": [dict(r) for r in rows]}
    raise ApiError(404, f"project sub-resource: {sub}")


# Tables that belong to a project, in an order that satisfies foreign keys on
# the way back in. `link` last: it references rows in the others.
_OWNED = ("stakeholder", "requirement", "story", "test_case", "raid",
          "milestone", "task", "meeting", "action_item", "link")


def export_project(conn, pid: int) -> dict:
    """Everything about one project, as plain JSON.

    Your data is yours: this is a complete, re-importable copy — not a summary
    and not a lossy report. `import_project` round-trips it.
    """
    proj = _get(conn, "project", pid)
    out = {"format": "omabench.project", "version": 1,
           "exported_at": db.now_iso(), "project": proj, "rows": {}}
    for table in _OWNED:
        out["rows"][table] = [dict(r) for r in conn.execute(
            f"SELECT * FROM {table} WHERE project_id = ? ORDER BY id", (pid,))]
    return out


def import_project(conn, bundle: dict) -> dict:
    """Restore an exported bundle as a new project.

    Old row ids are remapped rather than reused, so importing alongside the
    original cannot collide with it — and the traceability links are rewritten
    to the new ids so the matrix survives the trip.
    """
    if bundle.get("format") != "omabench.project":
        raise ApiError(422, "not an omabench project export")
    src = dict(bundle.get("project") or {})
    if not src.get("name"):
        raise ApiError(422, "export has no project name")

    src.pop("id", None)
    base = src.get("key") or _slug(src["name"])
    key, n = base, 1
    while conn.execute("SELECT 1 FROM project WHERE key = ?", (key,)).fetchone():
        n += 1
        key = f"{base}-{n}"
    src["key"] = key
    cols = RESOURCES["projects"][1]
    proj = _create(conn, "projects", "project", cols, None, None, src)
    pid = proj["id"]

    idmap: dict[str, dict[int, int]] = {t: {} for t in _OWNED}
    rows_in = bundle.get("rows") or {}
    if not isinstance(rows_in, dict):
        raise ApiError(422, "export rows must be an object")
    for table in _OWNED:
        # A bundle is a file someone handed you. Its keys become column names
        # in the INSERT below, so only the table's real columns are let through.
        real = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for row in rows_in.get(table) or []:
            if not isinstance(row, dict):
                raise ApiError(422, f"{table}: every row must be an object")
            row = {k: v for k, v in row.items() if k in real}
            old = row.pop("id", None)
            row["project_id"] = pid
            if table == "task" and row.get("milestone_id"):
                row["milestone_id"] = idmap["milestone"].get(row["milestone_id"])
            if table == "action_item" and row.get("meeting_id"):
                row["meeting_id"] = idmap["meeting"].get(row["meeting_id"])
            if table == "requirement" and row.get("source_id"):
                row["source_id"] = idmap["stakeholder"].get(row["source_id"])
            if table == "link":
                row["from_id"] = idmap.get(row.get("from_type"), {}).get(row.get("from_id"))
                row["to_id"] = idmap.get(row.get("to_type"), {}).get(row.get("to_id"))
                if not row["from_id"] or not row["to_id"]:
                    continue          # an end that did not come with the bundle
            fields = [k for k in row if k != "project_id"]
            names = ["project_id"] + fields
            vals = [pid] + [row[k] for k in fields]
            ph = ", ".join("?" * len(names))
            cur = conn.execute(
                f"INSERT INTO {table} ({', '.join(names)}) VALUES ({ph})", vals)
            if old is not None:
                idmap[table][old] = cur.lastrowid
    return {"imported": proj, "counts": {t: len(idmap[t]) for t in _OWNED}}


def _matrix(conn, pid):
    """Structured coverage: every requirement with the stories and tests that
    trace to it. Drives the traceability view; `reports.traceability_matrix`
    renders the same relationships as a document."""
    reqs = [dict(r) for r in conn.execute(
        "SELECT id, code, title, priority, status FROM requirement "
        "WHERE project_id = ? ORDER BY code", (pid,))]
    stories = {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, code, i_want, status FROM story WHERE project_id = ?", (pid,))}
    tests = {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, code, title, status FROM test_case WHERE project_id = ?", (pid,))}

    links = conn.execute(
        "SELECT id, from_type, from_id, to_type, to_id FROM link WHERE project_id = ?",
        (pid,)).fetchall()
    by_req: dict[int, dict] = {r["id"]: {"stories": [], "tests": [], "link_ids": []}
                               for r in reqs}
    for l in links:
        # a link is read from either end, so a requirement finds its coverage
        # however the analyst happened to draw it
        for near, far_t, far_i in ((l["from_id"], l["to_type"], l["to_id"]),
                                   (l["to_id"], l["from_type"], l["from_id"])):
            ends = (l["from_type"], l["to_type"])
            if "requirement" not in ends or near not in by_req:
                continue
            if far_t == "story" and far_i in stories:
                by_req[near]["stories"].append(stories[far_i])
                by_req[near]["link_ids"].append(l["id"])
            elif far_t == "test_case" and far_i in tests:
                by_req[near]["tests"].append(tests[far_i])
                by_req[near]["link_ids"].append(l["id"])

    rows = []
    for r in reqs:
        cov = by_req[r["id"]]
        rows.append({**r, "stories": cov["stories"], "tests": cov["tests"],
                     "covered": bool(cov["stories"]) and bool(cov["tests"])})
    musts = [r for r in rows if r["priority"] == "must"]
    return {
        "requirements": rows,
        "all_stories": list(stories.values()),
        "all_tests": list(tests.values()),
        "coverage": {
            "total": len(rows),
            "covered": sum(1 for r in rows if r["covered"]),
            "must_total": len(musts),
            "must_covered": sum(1 for r in musts if r["covered"]),
            "uncovered": [r["code"] for r in rows if not r["covered"]],
        },
    }


# `ACTION: chase the vendor @rivera due 2026-09-12`
_ACTION = re.compile(
    r"^\s*(?:[-*]\s*)?ACTION\s*[:\-]\s*(?P<desc>.+?)"
    r"(?:\s+@(?P<owner>[\w.\-]+))?"
    r"(?:\s+due\s+(?P<due>\d{4}-\d{2}-\d{2}))?\s*$",
    re.IGNORECASE)


def _harvest_actions(conn, meeting) -> int:
    """Turn `ACTION:` lines in a meeting's notes into tracked action items.

    Re-runs safely: an action already recorded for this meeting with the same
    description is left alone, so editing the notes never duplicates or
    resurrects one you have since closed.
    """
    seen = {r[0] for r in conn.execute(
        "SELECT description FROM action_item WHERE meeting_id = ?", (meeting["id"],))}
    made = 0
    for line in (meeting.get("notes_md") or "").splitlines():
        m = _ACTION.match(line)
        if not m:
            continue
        desc = m.group("desc").strip()
        if not desc or desc in seen:
            continue
        seen.add(desc)
        ts = db.now_iso()
        conn.execute(
            "INSERT INTO action_item (project_id, meeting_id, description, owner, "
            "due_date, status, created_at, updated_at) VALUES (?,?,?,?,?,'open',?,?)",
            (meeting["project_id"], meeting["id"], desc,
             m.group("owner") or "", m.group("due"), ts, ts))
        made += 1
    return made


# Fields whose changes are worth a line in the log. Prose bodies (detail,
# notes_md, acceptance) are deliberately excluded — logging every keystroke of a
# textarea buries the state changes that people actually go looking for.
_TRACKED = {
    "requirement": ("title", "priority", "kind", "status", "source_id"),
    "story": ("i_want", "status", "points", "epic"),
    "test_case": ("title", "status", "last_run"),
    "raid": ("summary", "kind", "status", "impact", "probability", "owner", "due_date"),
    "stakeholder": ("name", "role", "influence", "interest", "raci"),
    "milestone": ("name", "due_date", "status"),
    "task": ("title", "assignee", "status", "start_date", "due_date", "milestone_id"),
    "action_item": ("description", "owner", "status", "due_date"),
    "meeting": ("title", "met_on", "attendees"),
    "project": ("name", "status", "space", "sponsor", "start_date", "target_date"),
}


def _label(row: dict) -> str:
    for k in ("code", "name", "title", "summary", "description"):
        if row.get(k):
            return str(row[k])[:80]
    return f"#{row.get('id', '?')}"


def _log(conn, table, action, row, before=None):
    """One row per changed field, so the log reads as a sentence."""
    fields = _TRACKED.get(table)
    if not fields:
        return
    pid = row.get("project_id") or (row.get("id") if table == "project" else None)
    if not pid:
        return
    ts = db.now_iso()
    code = _label(row)
    entries = []
    if action in ("created", "deleted"):
        entries.append(("", "", ""))
    else:
        for f in fields:
            old, new = (before or {}).get(f), row.get(f)
            if old != new and not (old in (None, "") and new in (None, "")):
                entries.append((f, "" if old is None else str(old),
                                "" if new is None else str(new)))
        if not entries:
            return
    conn.executemany(
        "INSERT INTO activity (project_id, entity_type, entity_id, entity_code, "
        "action, field, old_value, new_value, at) VALUES (?,?,?,?,?,?,?,?,?)",
        [(pid, table, row.get("id"), code, action, f, o, n, ts) for f, o, n in entries])


def _spaces(conn):
    rows = conn.execute(
        "SELECT space, COUNT(*) n, SUM(status = 'active') active "
        "FROM project GROUP BY space ORDER BY space = ? DESC, space",
        (db.PRIVATE_SPACE,)).fetchall()
    return [{"key": r["space"], "projects": r["n"], "active": r["active"] or 0,
             "private": r["space"] == db.PRIVATE_SPACE} for r in rows]


def _project_summary(conn, pid):
    def count(table, extra=""):
        return conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE project_id = ?{extra}", (pid,)
        ).fetchone()[0]
    return {
        "project": _get(conn, "project", pid),
        "counts": {
            "requirements": count("requirement"),
            "requirements_open": count("requirement",
                                      " AND status NOT IN ('delivered','verified','rejected')"),
            "stories": count("story"),
            "risks_open": count("raid", " AND kind='risk' AND status='open'"),
            "issues_open": count("raid", " AND kind='issue' AND status='open'"),
            "stakeholders": count("stakeholder"),
            "actions_open": count("action_item", " AND status='open'"),
            "milestones": count("milestone"),
        },
    }


# -- helpers ------------------------------------------------------------- #
_REQUIRED = {
    "projects": ("name",),
    "stakeholders": ("project_id", "name"),
    "requirements": ("project_id", "title"),
    "stories": ("project_id",),
    "test_cases": ("project_id", "title"),
    "raid": ("project_id", "kind", "summary"),
    "milestones": ("project_id", "name"),
    "tasks": ("project_id", "title"),
    "meetings": ("project_id", "met_on"),
    "action_items": ("project_id", "description"),
    "links": ("project_id", "from_type", "from_id", "to_type", "to_id"),
}


def _required_for(resource):
    return _REQUIRED.get(resource, ())


def _require(data, keys):
    missing = [k for k in keys if not str(data.get(k, "")).strip()]
    if missing:
        raise ApiError(422, f"missing required: {', '.join(missing)}")


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "project"


def _has_column(conn, table, col) -> bool:
    return any(r[1] == col for r in conn.execute(f"PRAGMA table_info({table})"))


def _version():
    from . import __version__
    return __version__
