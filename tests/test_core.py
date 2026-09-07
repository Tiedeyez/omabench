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
    traceability()
    meeting_actions()
    export_round_trip()
    task_dependencies()
    print("all core tests passed")


def traceability():
    """Coverage must read a link from either end, and only count a requirement
    traced when it has both a story and a test."""
    conn, _ = fresh()
    st, p = handle("POST", "/api/projects", {}, {"name": "Trace"}, conn)
    pid = p["id"]
    st, r1 = handle("POST", "/api/requirements", {}, {"project_id": pid, "title": "A", "priority": "must"}, conn)
    st, r2 = handle("POST", "/api/requirements", {}, {"project_id": pid, "title": "B", "priority": "must"}, conn)
    st, s1 = handle("POST", "/api/stories", {}, {"project_id": pid, "i_want": "a thing"}, conn)
    st, t1 = handle("POST", "/api/test_cases", {}, {"project_id": pid, "title": "checks A"}, conn)

    # requirement -> story (forward) and test -> requirement (reverse)
    handle("POST", "/api/links", {}, {"project_id": pid, "from_type": "requirement",
                                      "from_id": r1["id"], "to_type": "story", "to_id": s1["id"]}, conn)
    handle("POST", "/api/links", {}, {"project_id": pid, "from_type": "test_case",
                                      "from_id": t1["id"], "to_type": "requirement", "to_id": r1["id"]}, conn)
    st, m = handle("GET", f"/api/projects/{pid}/matrix", {}, None, conn)
    row1 = next(r for r in m["requirements"] if r["id"] == r1["id"])
    row2 = next(r for r in m["requirements"] if r["id"] == r2["id"])
    ok(st, row1["covered"] and [s["code"] for s in row1["stories"]] == ["US-001"]
       and [t["code"] for t in row1["tests"]] == ["TC-001"], "links read from both ends")
    ok(st, not row2["covered"], "untraced requirement is a gap")
    ok(st, m["coverage"] == {"total": 2, "covered": 1, "must_total": 2,
                             "must_covered": 1, "uncovered": ["REQ-002"]}, "coverage counts")

    # a story alone is not coverage
    handle("POST", "/api/links", {}, {"project_id": pid, "from_type": "requirement",
                                      "from_id": r2["id"], "to_type": "story", "to_id": s1["id"]}, conn)
    st, m = handle("GET", f"/api/projects/{pid}/matrix", {}, None, conn)
    ok(st, not next(r for r in m["requirements"] if r["id"] == r2["id"])["covered"],
       "story without a test is still a gap")

    st, e = handle("POST", "/api/links", {}, {"project_id": pid, "from_type": "banana",
                                             "from_id": 1, "to_type": "story", "to_id": s1["id"]}, conn)
    ok(st, st == 422, "link endpoints are validated")

    st, d = handle("GET", f"/api/projects/{pid}/traceability", {}, None, conn)
    assert "Traceability Matrix" in d["body_md"] and "REQ-002" in d["body_md"]
    st, d = handle("GET", f"/api/projects/{pid}/brd", {}, None, conn)
    assert "Business Requirements Document" in d["body_md"], "BRD assembles"


def export_round_trip():
    """An export must come back identical — including the traceability links,
    whose ids all change on the way in."""
    conn, _ = fresh()
    st, p = handle("POST", "/api/projects", {}, {"name": "Trip"}, conn)
    pid = p["id"]
    st, sh = handle("POST", "/api/stakeholders", {}, {"project_id": pid, "name": "A. Sponsor"}, conn)
    st, r1 = handle("POST", "/api/requirements", {}, {"project_id": pid, "title": "R", "priority": "must", "source_id": sh["id"]}, conn)
    st, s1 = handle("POST", "/api/stories", {}, {"project_id": pid, "i_want": "a thing"}, conn)
    st, t1 = handle("POST", "/api/test_cases", {}, {"project_id": pid, "title": "checks R"}, conn)
    st, ms = handle("POST", "/api/milestones", {}, {"project_id": pid, "name": "M1"}, conn)
    handle("POST", "/api/tasks", {}, {"project_id": pid, "title": "T", "milestone_id": ms["id"]}, conn)
    handle("POST", "/api/links", {}, {"project_id": pid, "from_type": "requirement",
                                      "from_id": r1["id"], "to_type": "story", "to_id": s1["id"]}, conn)
    handle("POST", "/api/links", {}, {"project_id": pid, "from_type": "test_case",
                                      "from_id": t1["id"], "to_type": "requirement", "to_id": r1["id"]}, conn)

    st, bundle = handle("GET", f"/api/projects/{pid}/export", {}, None, conn)
    ok(st, bundle["format"] == "omabench.project" and len(bundle["rows"]["link"]) == 2, "export shape")

    st, res = handle("POST", "/api/projects/import", {}, bundle, conn)
    ok(st, st == 201, "import accepted")
    new = res["imported"]["id"]
    ok(st, res["imported"]["key"] == "trip-2", "key de-duplicated, original untouched")

    st, a = handle("GET", f"/api/projects/{pid}/matrix", {}, None, conn)
    st, b = handle("GET", f"/api/projects/{new}/matrix", {}, None, conn)
    ok(st, a["coverage"] == b["coverage"], "coverage survives the round trip")
    shape = lambda m: [(r["code"], [x["code"] for x in r["stories"]],
                        [x["code"] for x in r["tests"]]) for r in m["requirements"]]
    ok(st, shape(a) == shape(b), "links remapped to the new ids")

    # foreign keys inside the bundle follow too
    st, tasks = handle("GET", "/api/tasks", {"project_id": str(new)}, None, conn)
    st, mss = handle("GET", "/api/milestones", {"project_id": str(new)}, None, conn)
    ok(st, tasks[0]["milestone_id"] == mss[0]["id"], "task keeps its milestone")
    st, reqs = handle("GET", "/api/requirements", {"project_id": str(new)}, None, conn)
    st, shs = handle("GET", "/api/stakeholders", {"project_id": str(new)}, None, conn)
    ok(st, reqs[0]["source_id"] == shs[0]["id"], "requirement keeps its source")

    st, e = handle("POST", "/api/projects/import", {}, {"format": "nope"}, conn)
    ok(st, st == 422, "a foreign bundle is refused")


def meeting_actions():
    """ACTION: lines become tracked items, and re-saving must not duplicate."""
    conn, _ = fresh()
    st, p = handle("POST", "/api/projects", {}, {"name": "Meet"}, conn)
    pid = p["id"]
    notes = ("Discussed the rollout.\n"
             "- ACTION: chase the vendor @rivera due 2026-09-12\n"
             "ACTION: book the UAT room\n"
             "Just a note, not an action.\n")
    st, mt = handle("POST", "/api/meetings", {},
                    {"project_id": pid, "met_on": "2026-09-07", "notes_md": notes}, conn)
    st, acts = handle("GET", "/api/action_items", {"project_id": str(pid)}, None, conn)
    ok(st, len(acts) == 2, "two actions harvested")
    a = next(x for x in acts if "vendor" in x["description"])
    ok(st, a["owner"] == "rivera" and a["due_date"] == "2026-09-12", "owner and due parsed")
    assert all("Just a note" not in x["description"] for x in acts)

    handle("PATCH", f"/api/meetings/{mt['id']}", {}, {"notes_md": notes + "ACTION: send the recap\n"}, conn)
    st, acts = handle("GET", "/api/action_items", {"project_id": str(pid)}, None, conn)
    ok(st, len(acts) == 3, "editing notes adds only the new action")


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


def task_dependencies():
    """depends_on must be task→task and must not be self-referential — the
    timeline's critical path assumes exactly that shape."""
    conn, _ = fresh()
    st, p = handle("POST", "/api/projects", {}, {"name": "Deps"}, conn)
    pid = p["id"]
    st, a = handle("POST", "/api/tasks", {}, {"project_id": pid, "title": "Alpha", "status": "todo"}, conn)
    st, b = handle("POST", "/api/tasks", {}, {"project_id": pid, "title": "Beta", "status": "todo"}, conn)
    ok(st, st == 201 and a["id"] != b["id"], "tasks created")

    st, l = handle("POST", "/api/links", {}, dict(
        project_id=pid, from_type="task", from_id=a["id"],
        to_type="task", to_id=b["id"], relation="depends_on"), conn)
    ok(st, st == 201, "depends_on task→task accepted")

    st, e = handle("POST", "/api/links", {}, dict(
        project_id=pid, from_type="task", from_id=a["id"],
        to_type="task", to_id=a["id"], relation="depends_on"), conn)
    ok(st, st == 422 and "itself" in e["error"], "self-dependency refused")

    st, e = handle("POST", "/api/links", {}, dict(
        project_id=pid, from_type="requirement", from_id=1,
        to_type="task", to_id=a["id"], relation="depends_on"), conn)
    ok(st, st == 422 and "task→task" in e["error"], "non-task source refused")

    st, e = handle("POST", "/api/links", {}, dict(
        project_id=pid, from_type="task", from_id=a["id"],
        to_type="milestone", to_id=1, relation="depends_on"), conn)
    ok(st, st == 422 and "task→task" in e["error"], "non-task target refused")

    st, lk = handle("GET", "/api/links", {"project_id": str(pid)}, None, conn)
    ok(st, len(lk) == 1 and lk[0]["relation"] == "depends_on", "only the valid edge stored")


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
