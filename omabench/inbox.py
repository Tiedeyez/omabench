"""The asks inbox: decisions that are waiting on you, across every project.

An ask is an ordinary RAID decision (`DEC-00N`) with three extra columns: who
asked (`asked_by`), the choices offered (`options`, one per line) and when it
was answered (`answered_at`). Nothing about it is a second task system: it shows
up in the project's RAID log, its dashboard and its BRD like any other decision.

The point is the round trip. A coding agent that needs a call from you files it
(`omabench ask`), stops waiting, and carries on with something else. You answer
when you get to it, from the web UI, the bar widget's count or the CLI. The next
time that agent starts it collects what was answered (`omabench answers --by`),
so the answer reaches the asker without you copying it anywhere.

Filing the same question twice is harmless: an open ask with the same project,
asker and wording is returned instead of duplicated, so a retrying agent cannot
fill the inbox.
"""
from __future__ import annotations

import re
import sqlite3

from . import db

OPEN = ("open", "mitigating")          # still waiting (anything else is settled)
MAX_TEXT = 4000                        # summary / detail / response length cap
MAX_OPTIONS = 12
_ANSWER = re.compile(r"^/api/inbox/(\d+)/answer$")


class InboxError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def route(method: str, path: str, query: dict, body: dict, conn):
    from .api import ApiError
    try:
        if path == "/api/badge" and method == "GET":
            return 200, badge(conn, query.get("today"))
        if path == "/api/inbox" and method == "GET":
            return 200, waiting(conn, asked_by=query.get("asked_by") or None,
                                project=query.get("project") or None)
        if path == "/api/inbox" and method == "POST":
            row, created = ask(conn, body)
            return (201 if created else 200), {**row, "created": created}
        if path == "/api/inbox/answered" and method == "GET":
            return 200, answered(conn, asked_by=query.get("asked_by") or None,
                                 since=query.get("since") or None)
        m = _ANSWER.match(path)
        if m and method == "POST":
            return 200, answer(conn, int(m.group(1)), body.get("response", ""),
                               body.get("status") or "decided")
    except InboxError as e:
        raise ApiError(e.status, e.message)
    raise ApiError(404 if method == "GET" else 405, f"{method} {path}")


# -- reading -------------------------------------------------------------- #
_SELECT = ("SELECT r.id, r.code, r.summary, r.detail, r.owner, r.status, r.response, "
           "r.options, r.asked_by, r.due_date, r.created_at, r.updated_at, r.answered_at, "
           "p.id AS project_id, p.key AS project_key, p.name AS project_name "
           "FROM raid r JOIN project p ON p.id = r.project_id WHERE r.kind = 'decision' ")


def _shape(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["options"] = [o for o in (d.get("options") or "").split("\n") if o.strip()]
    return d


def waiting(conn, asked_by: str | None = None, project: str | None = None) -> list[dict]:
    """Every open decision, oldest first: the ones waiting longest lead."""
    q, args = _SELECT + "AND r.status IN (?, ?) ", list(OPEN)
    if asked_by:
        q += "AND r.asked_by = ? "
        args.append(asked_by)
    if project:
        q += "AND (p.key = ? OR CAST(p.id AS TEXT) = ?) "
        args += [project, project]
    q += "ORDER BY (r.due_date IS NULL), r.due_date, r.created_at"
    return [_shape(r) for r in conn.execute(q, args)]


def answered(conn, asked_by: str | None = None, since: str | None = None) -> list[dict]:
    """Settled asks, newest first. `since` is an ISO time; asks answered at or
    after it are returned, so an agent can remember where it got to."""
    q, args = _SELECT + "AND r.status NOT IN (?, ?) AND r.answered_at IS NOT NULL ", list(OPEN)
    if asked_by:
        q += "AND r.asked_by = ? "
        args.append(asked_by)
    if since:
        q += "AND r.answered_at >= ? "
        args.append(since)
    q += "ORDER BY r.answered_at DESC LIMIT 200"
    return [_shape(r) for r in conn.execute(q, args)]


def badge(conn, today: str | None = None) -> dict:
    """What a bar widget shows: asks waiting, and open tasks past their date."""
    today = today or db.now_iso()[:10]
    asks = conn.execute("SELECT COUNT(*) FROM raid WHERE kind = 'decision' AND status IN (?, ?)",
                        OPEN).fetchone()[0]
    overdue = conn.execute(
        "SELECT COUNT(*) FROM task t JOIN project p ON p.id = t.project_id "
        "WHERE t.status != 'done' AND t.due_date IS NOT NULL AND t.due_date != '' "
        "AND t.due_date < ? AND p.status NOT IN ('closed', 'cancelled')", (today,)).fetchone()[0]
    oldest = conn.execute("SELECT MIN(created_at) FROM raid WHERE kind = 'decision' "
                          "AND status IN (?, ?)", OPEN).fetchone()[0]
    return {"asks": asks, "overdue_tasks": overdue, "oldest_ask": oldest}


# -- writing -------------------------------------------------------------- #
def _text(v, name: str, required: bool = False) -> str:
    s = "" if v is None else str(v).strip()
    if required and not s:
        raise InboxError(422, f"{name} is required")
    if len(s) > MAX_TEXT:
        raise InboxError(422, f"{name} is longer than {MAX_TEXT} characters")
    return s


def _options(v) -> str:
    if v in (None, "", []):
        return ""
    items = v if isinstance(v, list) else str(v).replace("|", "\n").split("\n")
    items = [_text(i, "option") for i in items]
    items = [i for i in items if i]
    if len(items) > MAX_OPTIONS:
        raise InboxError(422, f"at most {MAX_OPTIONS} options")
    return "\n".join(items)


def _project_id(conn, ref) -> int:
    if ref is None or ref == "":
        raise InboxError(422, "project is required")
    row = conn.execute("SELECT id FROM project WHERE key = ? OR CAST(id AS TEXT) = ?",
                       (str(ref), str(ref))).fetchone()
    if not row:
        raise InboxError(404, f"no project '{ref}'")
    return row["id"]


def ask(conn, body: dict) -> tuple[dict, bool]:
    """File a decision for the person. Returns (row, created)."""
    from .api import _create, RESOURCES
    pid = _project_id(conn, body.get("project", body.get("project_id")))
    summary = _text(body.get("question", body.get("summary")), "question", required=True)
    asked_by = _text(body.get("asked_by"), "asked_by")[:80]
    dup = conn.execute(
        "SELECT id FROM raid WHERE project_id = ? AND kind = 'decision' AND status IN (?, ?) "
        "AND summary = ? AND asked_by = ?", (pid, *OPEN, summary, asked_by)).fetchone()
    if dup:
        return _one(conn, dup["id"]), False
    data = {"project_id": pid, "kind": "decision", "summary": summary,
            "detail": _text(body.get("detail", body.get("why")), "detail"),
            "owner": _text(body.get("owner"), "owner")[:80],
            "options": _options(body.get("options")), "asked_by": asked_by,
            "status": "open"}
    due = _text(body.get("due_date", body.get("due")), "due_date")
    if due:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            raise InboxError(422, "due date must be YYYY-MM-DD")
        data["due_date"] = due
    table, cols, prefix, kind_col = RESOURCES["raid"]
    row = _create(conn, "raid", table, cols, prefix, kind_col, data)
    return _one(conn, row["id"]), True


def answer(conn, rid: int, response, status: str = "decided") -> dict:
    """Settle an ask. `status` is `decided` (the default) or `closed` (dropped)."""
    from .api import _update, RESOURCES
    if status not in ("decided", "closed"):
        raise InboxError(422, "status must be decided or closed")
    response = _text(response, "response", required=(status == "decided"))
    row = conn.execute("SELECT kind FROM raid WHERE id = ?", (rid,)).fetchone()
    if not row or row["kind"] != "decision":
        raise InboxError(404, f"no decision {rid}")
    table, cols, _, _ = RESOURCES["raid"]
    _update(conn, table, cols, rid, {"status": status, "response": response})
    conn.execute("UPDATE raid SET answered_at = ? WHERE id = ?", (db.now_iso(), rid))
    return _one(conn, rid)


def _one(conn, rid: int) -> dict:
    return _shape(conn.execute(_SELECT + "AND r.id = ?", (rid,)).fetchone())
