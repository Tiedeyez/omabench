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

from . import db, reports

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
              "impact", "status", "response", "due_date"),
             None, "kind"),  # prefix derived from kind, see _raid_prefix
    "milestones": ("milestone",
                   ("project_id", "name", "due_date", "status"), None, None),
    "tasks": ("task",
              ("project_id", "milestone_id", "title", "assignee", "status", "due_date"),
              None, None),
    "meetings": ("meeting",
                 ("project_id", "title", "met_on", "attendees", "notes_md"), None, None),
    "action_items": ("action_item",
                     ("project_id", "meeting_id", "description", "owner", "due_date", "status"),
                     None, None),
}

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
        return 201, _create(conn, resource, table, cols, prefix, kind_col, body or {})
    if method in ("PATCH", "PUT") and rid:
        return 200, _update(conn, table, cols, rid, body or {})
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
    fields = list(data) + ["created_at", "updated_at"]
    vals = list(data.values()) + [ts, ts]
    ph = ", ".join("?" * len(fields))
    cur = conn.execute(
        f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({ph})", vals)
    return _get(conn, table, cur.lastrowid)


def _update(conn, table, cols, rid, body):
    data = {k: body[k] for k in cols if k in body}
    if not data:
        return _get(conn, table, rid)
    data["updated_at"] = db.now_iso()
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE {table} SET {sets} WHERE id = ?", list(data.values()) + [rid])
    return _get(conn, table, rid)


def _delete(conn, table, rid):
    cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (rid,))
    if cur.rowcount == 0:
        raise ApiError(404, f"{table} {rid} not found")


# -- project sub-resources --------------------------------------------------- #
def _project_sub(conn, pid, sub, query):
    _get(conn, "project", pid)  # 404 if missing
    if sub == "summary":
        return _project_summary(conn, pid)
    if sub == "charter":
        return {"kind": "charter", "body_md": reports.charter(conn, pid)}
    if sub == "status":
        return {"kind": "status", "body_md": reports.status_report(conn, pid)}
    if sub == "register":
        return {"kind": "register", "body_md": reports.requirements_register(conn, pid)}
    raise ApiError(404, f"project sub-resource: {sub}")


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
