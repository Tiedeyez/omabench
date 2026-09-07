"""Core smoke tests — run: python3 -m tests.test_core  (or pytest)."""
import os
import sys
import tempfile
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from omabench import db
from omabench.api import handle


def fresh():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    return db.connect(path), path


def ok(status, cond, msg):
    assert cond, f"[{msg}] got status={status}"


def run():
    conn, _ = fresh()

    # schema applied
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    assert v == len(db.MIGRATIONS), f"schema version {v}"

    # create project -> key auto-slugged
    st, p = handle("POST", "/api/projects", {}, {"name": "ACME Portal"}, conn)
    ok(st, st == 201 and p["key"] == "acme-portal", "create project")
    pid = p["id"]

    # missing required
    st, e = handle("POST", "/api/projects", {}, {"summary": "x"}, conn)
    ok(st, st == 422, "reject project without name")

    # patch charter fields
    st, p = handle("PATCH", f"/api/projects/{pid}", {}, {"problem": "Users can't self-serve."}, conn)
    ok(st, st == 200 and p["problem"].startswith("Users"), "patch project")

    # requirements get per-project sequential codes
    st, r1 = handle("POST", "/api/requirements", {}, {"project_id": pid, "title": "Reset password", "priority": "must"}, conn)
    st, r2 = handle("POST", "/api/requirements", {}, {"project_id": pid, "title": "MFA"}, conn)
    ok(st, r1["code"] == "REQ-001" and r2["code"] == "REQ-002", "requirement codes")

    # raid codes are per-kind
    st, k1 = handle("POST", "/api/raid", {}, {"project_id": pid, "kind": "risk", "summary": "Vendor slip"}, conn)
    st, k2 = handle("POST", "/api/raid", {}, {"project_id": pid, "kind": "issue", "summary": "Env down"}, conn)
    st, k3 = handle("POST", "/api/raid", {}, {"project_id": pid, "kind": "risk", "summary": "Scope creep"}, conn)
    ok(st, k1["code"] == "RSK-001" and k2["code"] == "ISS-001" and k3["code"] == "RSK-002", "raid codes per kind")

    # summary counts
    st, s = handle("GET", f"/api/projects/{pid}/summary", {}, None, conn)
    ok(st, s["counts"]["requirements"] == 2 and s["counts"]["risks_open"] == 2, "summary counts")

    # generated docs
    st, d = handle("GET", f"/api/projects/{pid}/charter", {}, None, conn)
    ok(st, st == 200 and "# Project Charter — ACME Portal" in d["body_md"], "charter doc")
    st, d = handle("GET", f"/api/projects/{pid}/status", {}, None, conn)
    ok(st, "Vendor slip" in d["body_md"], "status doc lists risk")

    # list scoped by project
    st, lst = handle("GET", "/api/requirements", {"project_id": str(pid)}, None, conn)
    ok(st, len(lst) == 2, "scoped list")

    # column filter on list
    st, lst = handle("GET", "/api/requirements", {"project_id": str(pid), "priority": "must"}, None, conn)
    ok(st, len(lst) == 1 and lst[0]["code"] == "REQ-001", "priority filter")

    # requirements register doc, ordered by MoSCoW
    handle("PATCH", f"/api/requirements/{r1['id']}", {}, {"acceptance": "Given a user, When they request reset, Then an email is sent."}, conn)
    st, d = handle("GET", f"/api/projects/{pid}/register", {}, None, conn)
    ok(st, "# Requirements Register" in d["body_md"]
       and d["body_md"].index("REQ-001") < d["body_md"].index("REQ-002")
       and "Acceptance criteria" in d["body_md"], "requirements register")

    # delete cascades
    st, _ = handle("DELETE", f"/api/projects/{pid}", {}, None, conn)
    ok(st, conn.execute("SELECT COUNT(*) FROM requirement").fetchone()[0] == 0, "cascade delete")

    theme_tokens()
    spaces_are_contained()
    print("all core tests passed")


def spaces_are_contained():
    """The private space must never be reachable through a shared digest."""
    conn, _ = fresh()
    st, mine = handle("POST", "/api/projects", {}, {"name": "Private Thing"}, conn)
    assert mine["space"] == "personal", mine
    st, ours = handle("POST", "/api/projects", {},
                      {"name": "Group Thing", "space": "hivemind"}, conn)
    ok(st, ours["space"] == "hivemind", "project lands in a named space")
    handle("POST", "/api/raid", {}, {"project_id": ours["id"], "kind": "issue",
                                     "summary": "Shared blocker"}, conn)
    handle("POST", "/api/raid", {}, {"project_id": mine["id"], "kind": "issue",
                                     "summary": "SECRET blocker"}, conn)

    # the private space is refused by name, not merely filtered
    st, e = handle("GET", "/api/spaces/personal/digest", {}, None, conn)
    ok(st, st == 403 and "private" in e["error"], "personal digest is refused")

    # a shared digest carries only its own space's work
    st, d = handle("GET", "/api/spaces/hivemind/digest", {}, None, conn)
    ok(st, st == 200, "shared digest served")
    body = d["body_md"]
    assert "Group Thing" in body and "Shared blocker" in body, body
    assert "Private Thing" not in body and "SECRET" not in body, body

    # unknown space is a 404, not an empty leak
    st, _e = handle("GET", "/api/spaces/nope/digest", {}, None, conn)
    ok(st, st == 404, "unknown space 404s")

    st, sp = handle("GET", "/api/spaces", {}, None, conn)
    keys = {s["key"]: s["private"] for s in sp}
    ok(st, keys == {"personal": True, "hivemind": False}, "space listing flags private")

    # scoping the plain project list still works
    st, lst = handle("GET", "/api/projects", {"space": "hivemind"}, None, conn)
    ok(st, len(lst) == 1 and lst[0]["name"] == "Group Thing", "project list scoped by space")


def theme_tokens():
    """The theme reader must not eat `#` inside quoted colour values."""
    from omabench.integrations import omarchy
    flat = omarchy._flat_toml(
        '# a comment line\n'
        'accent    = "#ffffff"   # trailing comment\n'
        'mode = "dark"\n'
        '[controls]\n'
        'normal-fill-alpha = 0.04\n'
        'normal-border-width = 1\n'
    )
    assert flat["accent"] == "#ffffff", flat
    assert flat["mode"] == "dark"
    assert flat["controls.normal-fill-alpha"] == "0.04", flat
    assert omarchy._hex_to_rgb("#0a0a0a") == "10,10,10"
    assert omarchy._hex_to_rgb("nope") is None
    t = omarchy.tokens()
    assert "available" in t
    if t["available"]:
        for required in ("--bg", "--text", "--accent", "--radius", "--font-base"):
            assert required in t["css"], required


if __name__ == "__main__":
    run()
