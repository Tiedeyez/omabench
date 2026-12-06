"""SQLite store: connection, schema, migrations.

The schema is a linear list of migration scripts. `PRAGMA user_version` records
how many have run; `migrate()` applies the rest in order inside one transaction
each. Never edit a migration that has shipped — append a new one.

Design notes:
- Timestamps are ISO-8601 UTC strings (`now_iso()`).
- Every row has integer `id`; human-facing codes (REQ-001, RSK-003) are generated
  per project by `next_code()` and stored in `code`.
- `link` is the traceability spine: a typed edge between any two rows.
"""
from __future__ import annotations

import os
import sqlite3
import datetime as _dt
from pathlib import Path

APP_DIR_NAME = "omabench"


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def default_db_path() -> Path:
    env = os.environ.get("OMABENCH_DB")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_DIR_NAME / "omabench.db"


# -- migrations -------------------------------------------------------------- #
# Each entry is a full SQL script run once, in order. Append only.
MIGRATIONS: list[str] = [
    # 1 — core project + entity tables
    """
    CREATE TABLE project (
        id            INTEGER PRIMARY KEY,
        key           TEXT NOT NULL UNIQUE,          -- short slug, e.g. "acme-portal"
        name          TEXT NOT NULL,
        summary       TEXT NOT NULL DEFAULT '',
        status        TEXT NOT NULL DEFAULT 'discovery',  -- discovery|active|on_hold|delivered|closed
        problem       TEXT NOT NULL DEFAULT '',      -- charter: problem statement
        objectives    TEXT NOT NULL DEFAULT '',      -- charter: objectives / success measures
        scope_in      TEXT NOT NULL DEFAULT '',
        scope_out     TEXT NOT NULL DEFAULT '',
        sponsor       TEXT NOT NULL DEFAULT '',
        start_date    TEXT,
        target_date   TEXT,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    CREATE TABLE stakeholder (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        name          TEXT NOT NULL,
        role          TEXT NOT NULL DEFAULT '',
        org           TEXT NOT NULL DEFAULT '',
        influence     TEXT NOT NULL DEFAULT 'medium',  -- low|medium|high
        interest      TEXT NOT NULL DEFAULT 'medium',  -- low|medium|high
        raci          TEXT NOT NULL DEFAULT '',        -- default RACI letter(s)
        contact       TEXT NOT NULL DEFAULT '',
        notes         TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    CREATE TABLE requirement (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        code          TEXT NOT NULL,                 -- REQ-001, per project
        title         TEXT NOT NULL,
        detail        TEXT NOT NULL DEFAULT '',
        kind          TEXT NOT NULL DEFAULT 'functional',  -- functional|nonfunctional|business|transition|constraint
        priority      TEXT NOT NULL DEFAULT 'should',      -- must|should|could|wont  (MoSCoW)
        status        TEXT NOT NULL DEFAULT 'proposed',    -- proposed|approved|in_progress|delivered|verified|rejected|deferred
        rationale     TEXT NOT NULL DEFAULT '',
        acceptance    TEXT NOT NULL DEFAULT '',      -- acceptance criteria (freeform / Given-When-Then)
        source_id     INTEGER REFERENCES stakeholder(id) ON DELETE SET NULL,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL,
        UNIQUE (project_id, code)
    );

    CREATE TABLE story (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        code          TEXT NOT NULL,                 -- US-001
        epic          TEXT NOT NULL DEFAULT '',
        as_a          TEXT NOT NULL DEFAULT '',
        i_want        TEXT NOT NULL DEFAULT '',
        so_that       TEXT NOT NULL DEFAULT '',
        points        INTEGER,
        status        TEXT NOT NULL DEFAULT 'backlog',  -- backlog|ready|in_progress|review|done
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL,
        UNIQUE (project_id, code)
    );

    CREATE TABLE test_case (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        code          TEXT NOT NULL,                 -- TC-001
        title         TEXT NOT NULL,
        steps         TEXT NOT NULL DEFAULT '',
        expected      TEXT NOT NULL DEFAULT '',
        status        TEXT NOT NULL DEFAULT 'draft',   -- draft|ready|passed|failed|blocked
        last_run      TEXT,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL,
        UNIQUE (project_id, code)
    );

    CREATE TABLE raid (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        code          TEXT NOT NULL,                 -- RSK-001 / ASM-001 / ISS-001 / DEC-001
        kind          TEXT NOT NULL,                 -- risk|assumption|issue|decision
        summary       TEXT NOT NULL,
        detail        TEXT NOT NULL DEFAULT '',
        owner         TEXT NOT NULL DEFAULT '',
        probability   TEXT NOT NULL DEFAULT '',      -- risk: low|medium|high
        impact        TEXT NOT NULL DEFAULT '',      -- risk/issue: low|medium|high
        status        TEXT NOT NULL DEFAULT 'open',  -- open|mitigating|closed|accepted (decision: decided)
        response      TEXT NOT NULL DEFAULT '',      -- mitigation / resolution / decision outcome
        due_date      TEXT,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL,
        UNIQUE (project_id, code)
    );

    CREATE TABLE milestone (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        name          TEXT NOT NULL,
        due_date      TEXT,
        status        TEXT NOT NULL DEFAULT 'planned',  -- planned|at_risk|hit|missed
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    CREATE TABLE task (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        milestone_id  INTEGER REFERENCES milestone(id) ON DELETE SET NULL,
        title         TEXT NOT NULL,
        assignee      TEXT NOT NULL DEFAULT '',
        status        TEXT NOT NULL DEFAULT 'todo',   -- todo|doing|blocked|done
        due_date      TEXT,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    CREATE TABLE meeting (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        title         TEXT NOT NULL DEFAULT '',
        met_on        TEXT NOT NULL,
        attendees     TEXT NOT NULL DEFAULT '',
        notes_md      TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    CREATE TABLE action_item (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        meeting_id    INTEGER REFERENCES meeting(id) ON DELETE SET NULL,
        description   TEXT NOT NULL,
        owner         TEXT NOT NULL DEFAULT '',
        due_date      TEXT,
        status        TEXT NOT NULL DEFAULT 'open',   -- open|done|dropped
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );

    -- the traceability spine: a typed edge between any two rows
    CREATE TABLE link (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        from_type     TEXT NOT NULL,                 -- requirement|story|test_case|raid|task|milestone
        from_id       INTEGER NOT NULL,
        to_type       TEXT NOT NULL,
        to_id         INTEGER NOT NULL,
        relation      TEXT NOT NULL DEFAULT 'traces_to',  -- traces_to|verifies|depends_on|relates_to|implements
        created_at    TEXT NOT NULL,
        UNIQUE (from_type, from_id, to_type, to_id, relation)
    );

    CREATE TABLE document (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        kind          TEXT NOT NULL,                 -- charter|brd|traceability|status|raid
        title         TEXT NOT NULL,
        body_md       TEXT NOT NULL,
        generated_at  TEXT NOT NULL
    );

    CREATE INDEX idx_stakeholder_project ON stakeholder(project_id);
    CREATE INDEX idx_requirement_project ON requirement(project_id);
    CREATE INDEX idx_story_project       ON story(project_id);
    CREATE INDEX idx_test_case_project   ON test_case(project_id);
    CREATE INDEX idx_raid_project        ON raid(project_id);
    CREATE INDEX idx_task_project        ON task(project_id);
    CREATE INDEX idx_meeting_project     ON meeting(project_id);
    CREATE INDEX idx_action_project      ON action_item(project_id);
    CREATE INDEX idx_link_project        ON link(project_id);
    CREATE INDEX idx_link_from           ON link(from_type, from_id);
    CREATE INDEX idx_link_to             ON link(to_type, to_id);
    """,
    # 2 — spaces: which audience a project belongs to.
    #
    # `personal` is reserved and never leaves this machine: the space-scoped
    # digest endpoint refuses it outright, so a shared surface (the Telegram
    # group bot) cannot reach private work even if it asks for it. Any other
    # value is a shared space, named by whoever is in it.
    """
    ALTER TABLE project ADD COLUMN space TEXT NOT NULL DEFAULT 'personal';
    CREATE INDEX idx_project_space ON project(space);
    """,
    # 3 — activity: what changed, when, and from what.
    #
    # Smartsheet keeps cell history and Jira keeps an issue history for the same
    # reason a BA needs one: "when did REQ-003 become in-progress, and what was
    # it before?" is a question the current row cannot answer. One row per
    # changed field, so the log reads as a sentence rather than a JSON blob.
    """
    CREATE TABLE activity (
        id            INTEGER PRIMARY KEY,
        project_id    INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
        entity_type   TEXT NOT NULL,        -- requirement | raid | task | ...
        entity_id     INTEGER NOT NULL,
        entity_code   TEXT NOT NULL DEFAULT '',   -- REQ-003, so the log survives deletion
        action        TEXT NOT NULL,        -- created | changed | deleted
        field         TEXT NOT NULL DEFAULT '',
        old_value     TEXT NOT NULL DEFAULT '',
        new_value     TEXT NOT NULL DEFAULT '',
        at            TEXT NOT NULL
    );
    CREATE INDEX idx_activity_project ON activity(project_id, at DESC);
    CREATE INDEX idx_activity_entity  ON activity(entity_type, entity_id);
    """,
    # 4 — a task needs a start to be a bar rather than a point on the timeline.
    """
    ALTER TABLE task ADD COLUMN start_date TEXT;
    """,
    # 5 — the asks inbox. A decision can be *asked* of the person by an agent
    # (or a colleague): who asked, the choices offered, and when it was answered,
    # so the asker can collect the answer later without anyone relaying it.
    """
    ALTER TABLE raid ADD COLUMN options TEXT NOT NULL DEFAULT '';
    ALTER TABLE raid ADD COLUMN asked_by TEXT NOT NULL DEFAULT '';
    ALTER TABLE raid ADD COLUMN answered_at TEXT;
    CREATE INDEX idx_raid_inbox ON raid(kind, status);
    """,
]

PRIVATE_SPACE = "personal"


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path) if path else default_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    # autocommit (we do explicit BEGIN in migrate); shared across the server's
    # worker threads under a lock held by the server layer.
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> int:
    # `executescript` commits any open transaction first, so each migration
    # carries its own BEGIN/COMMIT for atomicity.
    have = conn.execute("PRAGMA user_version").fetchone()[0]
    applied = 0
    for i in range(have, len(MIGRATIONS)):
        try:
            conn.executescript(
                f"BEGIN;\n{MIGRATIONS[i]}\nPRAGMA user_version = {i + 1};\nCOMMIT;")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.OperationalError:
                pass
            raise
        applied += 1
    return applied


def next_code(conn: sqlite3.Connection, table: str, project_id: int, prefix: str,
              kind: str | None = None) -> str:
    """Return the next `PREFIX-00N` code for a per-project sequence.

    `kind` narrows the count for tables that share one table across code
    families (e.g. `raid` holds risks/assumptions/issues/decisions).
    """
    q = f"SELECT code FROM {table} WHERE project_id = ?"
    args: list = [project_id]
    if kind is not None:
        q += " AND kind = ?"
        args.append(kind)
    highest = 0
    for (code,) in conn.execute(q, args):
        try:
            n = int(str(code).rsplit("-", 1)[-1])
        except ValueError:
            continue
        highest = max(highest, n)
    return f"{prefix}-{highest + 1:03d}"
