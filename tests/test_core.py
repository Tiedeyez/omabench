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
    dashboard_numbers()
    dashboard_matches_lists()
    dashboard_respects_spaces()
    dashboard_cli()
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


TODAY = "2026-06-15"          # every dashboard test is pinned to this day


def _dashboard_project(conn):
    """A small invented project with something in every state the dashboard
    distinguishes — including a status the app does not know."""
    def make(resource, **body):
        st, row = handle("POST", f"/api/{resource}", {}, body, conn)
        assert st == 201, (resource, st, row)
        return row

    pid = make("projects", name="Lighthouse Rota", start_date="2026-05-01",
               target_date="2026-08-01")["id"]
    ms = {name: make("milestones", project_id=pid, name=name, due_date=due, status=status)["id"]
          for name, due, status in [
              ("Brief agreed", "2026-05-10", "hit"),
              ("Supplier picked", "2026-05-20", "missed"),
              ("Pilot rota", "2026-06-10", "planned"),          # date gone, nobody called it
              ("Training done", "2026-06-20", "at_risk"),
              ("Go live", "2026-06-29", "planned"),             # day 14: inside the window
              ("Review", "2026-06-30", "planned"),              # day 15: outside it
              ("Handover", None, "planned")]}
    for title, who, status, due, m in [
            ("Draft the rota", "Ines Okafor", "done", "2026-05-08", "Brief agreed"),
            ("Collect shift preferences", "Ines Okafor", "done", "2026-05-30", "Pilot rota"),
            ("Build the swap form", "Tomas Reyes", "doing", "2026-06-12", "Pilot rota"),
            ("Print the wall chart", "Tomas Reyes", "blocked", "2026-06-18", None),
            ("Write the handover note", "ines okafor", "todo", "2026-06-29", None),
            ("Book the training room", "", "todo", "2026-07-20", None),
            ("Archive last year's rota", "Tomas Reyes", "parked", None, None),
            ("Garbled date", "Tomas Reyes", "todo", "next week", None)]:
        make("tasks", project_id=pid, title=title, assignee=who, status=status,
             due_date=due, milestone_id=ms.get(m))
    reqs = [make("requirements", project_id=pid, title=f"Requirement {i}", status=st, priority=pr)
            for i, (st, pr) in enumerate([("verified", "must"), ("delivered", "must"),
                                          ("in_progress", "should"), ("proposed", "must"),
                                          ("rejected", "could")])]
    story = make("stories", project_id=pid, i_want="swap a shift", status="review")
    tests = [make("test_cases", project_id=pid, title=f"Check {i}", status=st)
             for i, st in enumerate(["passed", "failed", "partly", "draft"])]
    # REQ-001: story + test (traced). REQ-002: test only. The rest: neither.
    make("links", project_id=pid, from_type="requirement", from_id=reqs[0]["id"],
         to_type="story", to_id=story["id"], relation="traces_to")
    for r, t in ((0, 0), (1, 1)):
        make("links", project_id=pid, from_type="test_case", from_id=tests[t]["id"],
             to_type="requirement", to_id=reqs[r]["id"], relation="verifies")
    for kind, summary, impact, status, owner, due in [
            ("risk", "Agency cover costs more than budgeted", "high", "open", "Ines Okafor", "2026-06-01"),
            ("risk", "Wall chart printer is unreliable", "medium", "mitigating", "Tomas Reyes", None),
            ("risk", "Rota clashes with the school holidays", "", "open", "", None),
            ("risk", "Old rota file gets lost", "low", "closed", "Ines Okafor", None),
            ("issue", "Two people booked on the same shift", "high", "open", "Tomas Reyes", "2026-06-16"),
            ("assumption", "Head count stays at twelve", "", "open", "", None),
            ("decision", "Weekend shifts paid or swapped", "", "open", "Ines Okafor", "2026-06-22"),
            ("decision", "Paper chart as well as the form", "", "decided", "Tomas Reyes", None)]:
        make("raid", project_id=pid, kind=kind, summary=summary, impact=impact,
             status=status, owner=owner, due_date=due)
    make("meetings", project_id=pid, met_on="2026-06-08", notes_md=(
        "ACTION: send the draft to the team @ines due 2026-06-12\n"
        "ACTION: order the lanyards @tomas due 2026-06-25\n"
        "ACTION: tidy the store room\n"))
    return pid


def dashboard_numbers():
    """Every figure on the dashboard, against a project where the right answer
    is known by construction."""
    from omabench import dashboard as dash
    conn, _ = fresh()
    pid = _dashboard_project(conn)
    st, d = handle("GET", f"/api/projects/{pid}/dashboard", {"today": TODAY}, None, conn)
    ok(st, st == 200 and d["today"] == TODAY, "dashboard served")

    # progress: an unknown status is counted, never dropped
    tasks = d["progress"]["tasks"]
    assert tasks["total"] == 8, tasks
    assert tasks["buckets"] == {"done": 2, "in_progress": 1, "blocked": 1, "not_started": 3,
                                "set_aside": 0, "other": 1}, tasks["buckets"]
    assert tasks["by_status"][-1] == {"status": "parked", "count": 1, "bucket": "other"}
    assert sum(e["count"] for e in tasks["by_status"]) == tasks["total"]
    assert tasks["percent_done"] == 25
    reqs = d["progress"]["requirements"]
    # a rejected requirement is set aside: 2 done of the 4 that are still wanted
    assert (reqs["buckets"]["done"], reqs["active"], reqs["percent_done"]) == (2, 4, 50), reqs
    assert d["progress"]["stories"]["buckets"]["in_progress"] == 1
    assert d["progress"]["headline"] == {"basis": "tasks", "done": 2, "total": 8, "percent": 25}

    # milestones: state is the stored status read against today
    states = {m["name"]: m["state"] for m in d["milestones"]["items"]}
    assert states == {"Brief agreed": "hit", "Supplier picked": "missed", "Pilot rota": "overdue",
                      "Training done": "at_risk", "Go live": "due_soon", "Review": "planned",
                      "Handover": "planned"}, states
    assert d["milestones"]["counts"] == {"hit": 1, "missed": 1, "overdue": 1, "at_risk": 1,
                                         "due_soon": 1, "planned": 2}
    assert [m["name"] for m in d["milestones"]["items"]][-1] == "Handover", "undated sorts last"
    nxt = d["milestones"]["next"]
    assert (nxt["name"], nxt["days"]) == ("Pilot rota", -5), "an overdue milestone is still next"
    pilot = next(m for m in d["milestones"]["items"] if m["name"] == "Pilot rota")
    assert (pilot["tasks_total"], pilot["tasks_done"]) == (2, 1), pilot

    # overdue and the two-week window, with owners
    over = [(i["type"], i["label"], i["owner"], i["days"]) for i in d["due"]["overdue"]]
    assert over == [
        ("risk", "Agency cover costs more than budgeted", "Ines Okafor", -14),
        ("milestone", "Pilot rota", "", -5),
        ("action", "send the draft to the team", "ines", -3),
        ("task", "Build the swap form", "Tomas Reyes", -3)], over
    soon = [(i["type"], i["label"], i["days"]) for i in d["due"]["upcoming"]]
    assert soon == [
        ("issue", "Two people booked on the same shift", 1),
        ("task", "Print the wall chart", 3),
        ("milestone", "Training done", 5),
        ("decision", "Weekend shifts paid or swapped", 7),
        ("action", "order the lanyards", 10),
        ("milestone", "Go live", 14),
        ("task", "Write the handover note", 14)], soon
    assert d["due"]["until"] == "2026-06-29" and d["due"]["horizon_days"] == 14
    # finished work, closed risks and unparseable dates are never "due"
    flat = str(d["due"])
    assert "Draft the rota" not in flat and "Old rota file" not in flat and "Garbled" not in flat

    # tests: a hand-typed status is kept and read as an outcome
    assert d["tests"]["outcomes"] == {"pass": 1, "partial": 1, "fail": 1, "blocked": 0,
                                      "not_run": 1, "other": 0}, d["tests"]["outcomes"]
    assert {"status": "partly", "count": 1, "outcome": "partial"} in d["tests"]["by_status"]

    # coverage is the matrix's own answer, plus which side is missing
    st, m = handle("GET", f"/api/projects/{pid}/matrix", {}, None, conn)
    for k, v in m["coverage"].items():
        assert d["coverage"][k] == v, k
    assert d["coverage"]["breakdown"] == {"traced": 1, "tests_only": 1, "stories_only": 0,
                                          "untraced": 3}, d["coverage"]["breakdown"]
    assert d["coverage"]["gaps"] == 4 and d["coverage"]["percent"] == 20

    # RAID: open means not closed, accepted or decided
    r = d["raid"]
    assert r["risks"]["open"] == 3 and r["issues"]["open"] == 1, r
    assert [(e["impact"], e["count"]) for e in r["risks"]["by_impact"]] == [
        ("high", 1), ("medium", 1), ("low", 0), ("", 1)], r["risks"]["by_impact"]
    assert [x["code"] for x in r["top"]] == ["RSK-001", "ISS-001", "RSK-002", "RSK-003"], r["top"]  # impact, then soonest due
    assert {k["kind"]: (k["open"], k["total"]) for k in r["kinds"]} == {
        "risk": (3, 4), "assumption": (1, 1), "issue": (1, 1), "decision": (1, 2)}
    waiting = r["decisions_pending"]
    assert len(waiting) == 1 and waiting[0]["code"] == "DEC-001", waiting
    assert (waiting[0]["owner"], waiting[0]["days"]) == ("Ines Okafor", 7)

    # workload: names merge case-insensitively and nothing is lost
    who = {w["assignee"]: w for w in d["workload"]}
    assert set(who) == {"Ines Okafor", "Tomas Reyes", "", "ines", "tomas"}, set(who)
    assert who["Ines Okafor"]["tasks"] == {"todo": 1, "doing": 0, "blocked": 0, "done": 2, "other": 0}
    assert who["Tomas Reyes"]["open_tasks"] == 4 and who["Tomas Reyes"]["overdue_tasks"] == 1
    assert who[""]["open_tasks"] == 1 and who[""]["open_actions"] == 1
    assert who["ines"]["open_actions"] == 1 and who["ines"]["open_tasks"] == 0
    assert sum(sum(w["tasks"].values()) for w in d["workload"]) == 8
    assert d["workload"][0]["assignee"] == "Tomas Reyes", "heaviest load first"

    # an empty project is a valid dashboard, not an error
    st, e = handle("POST", "/api/projects", {}, {"name": "Blank"}, conn)
    st, blank = handle("GET", f"/api/projects/{e['id']}/dashboard", {"today": TODAY}, None, conn)
    ok(st, st == 200 and blank["progress"]["headline"]["basis"] is None
       and blank["milestones"]["next"] is None and blank["workload"] == [], "empty dashboard")

    # the reference day is a date or it is refused; the view is read-only
    st, err = handle("GET", f"/api/projects/{pid}/dashboard", {"today": "soon"}, None, conn)
    ok(st, st == 400 and "YYYY-MM-DD" in err["error"], "bad today refused")
    st, _e = handle("GET", "/api/projects/9999/dashboard", {}, None, conn)
    ok(st, st == 404, "unknown project 404s")
    st, _e = handle("POST", f"/api/projects/{pid}/dashboard", {}, {}, conn)
    ok(st, st == 405, "dashboard is GET only")

    # percentages never claim more than the rows support
    assert [dash._pct(*a) for a in ((0, 0), (0, 9), (1, 400), (399, 400), (400, 400), (1, 3))] \
        == [0, 0, 1, 99, 100, 33]

    # and the demo project, gaps and all, has a dashboard worth opening
    from omabench.demo import seed
    demo = seed(conn)
    st, dd = handle("GET", f"/api/projects/{demo['project_id']}/dashboard", {}, None, conn)
    ok(st, st == 200 and dd["progress"]["tasks"]["total"] == 10
       and len(dd["raid"]["decisions_pending"]) == 1
       and dd["coverage"]["covered"] == demo["coverage"]["covered"], "demo dashboard")


def dashboard_matches_lists():
    """A count on the dashboard and the filtered list behind it are the same
    rows — which is what lets every figure be a link."""
    conn, _ = fresh()
    pid = _dashboard_project(conn)
    st, d = handle("GET", f"/api/projects/{pid}/dashboard", {"today": TODAY}, None, conn)

    def listed(resource, **where):
        st2, rows = handle("GET", f"/api/{resource}", {"project_id": str(pid), **where}, None, conn)
        assert st2 == 200
        return rows

    for key, resource in (("tasks", "tasks"), ("requirements", "requirements"),
                          ("stories", "stories")):
        for e in d["progress"][key]["by_status"]:
            assert e["count"] == len(listed(resource, status=e["status"])), (key, e)
    for e in d["tests"]["by_status"]:
        assert e["count"] == len(listed("test_cases", status=e["status"])), e
    for kind, block in (("risk", d["raid"]["risks"]), ("issue", d["raid"]["issues"])):
        live = {e["status"] for e in block["by_status"]}
        rows = [r for r in listed("raid", kind=kind) if r["status"] in live]
        assert len(rows) == block["open"], (kind, block)
        for e in block["by_impact"]:
            assert e["count"] == sum(1 for r in rows if r["impact"] == e["impact"]), (kind, e)
    for k in d["raid"]["kinds"]:
        assert k["total"] == len(listed("raid", kind=k["kind"])), k


def dashboard_respects_spaces():
    """The dashboard widens nothing: it is reachable where a project already
    is, and nowhere a shared surface is allowed to look."""
    import json
    conn, _ = fresh()
    st, mine = handle("POST", "/api/projects", {}, {"name": "Private Thing"}, conn)
    st, ours = handle("POST", "/api/projects", {},
                      {"name": "Group Thing", "space": "hivemind"}, conn)
    handle("POST", "/api/raid", {}, {"project_id": mine["id"], "kind": "issue",
                                     "summary": "SECRET blocker", "owner": "SECRET owner"}, conn)
    handle("POST", "/api/tasks", {}, {"project_id": mine["id"], "title": "SECRET task",
                                      "assignee": "SECRET person", "due_date": "2026-06-01"}, conn)
    handle("POST", "/api/tasks", {}, {"project_id": ours["id"], "title": "Shared task"}, conn)

    # one project's dashboard carries only that project's rows
    st, d = handle("GET", f"/api/projects/{ours['id']}/dashboard", {"today": TODAY}, None, conn)
    ok(st, st == 200 and "SECRET" not in json.dumps(d) and "Private Thing" not in json.dumps(d),
       "dashboard is scoped to its project")

    # the overview serves what the plain project list serves, with its filter
    st, lst = handle("GET", "/api/projects", {}, None, conn)
    st, o = handle("GET", "/api/overview", {"today": TODAY}, None, conn)
    ok(st, st == 200 and {p["id"] for p in o["projects"]} == {p["id"] for p in lst},
       "overview lists the projects the project list does")
    row = next(p for p in o["projects"] if p["id"] == mine["id"])
    assert (row["overdue"], row["issues_open"]) == (1, 1), row
    # ...and a line holds counts, never the rows behind them
    assert "SECRET" not in json.dumps(o), o
    st, o = handle("GET", "/api/overview", {"space": "hivemind", "today": TODAY}, None, conn)
    ok(st, [p["name"] for p in o["projects"]] == ["Group Thing"], "overview scoped by space")
    st, _e = handle("POST", "/api/overview", {}, {}, conn)
    ok(st, st == 405, "overview is GET only")

    # nothing new hangs off /api/spaces: the private space is still refused by
    # name there, and there is no dashboard or overview to ask it for
    st, e = handle("GET", "/api/spaces/personal/digest", {}, None, conn)
    ok(st, st == 403, "personal digest still refused")
    for sub in ("dashboard", "overview"):
        for space in ("personal", "hivemind"):
            st, _e = handle("GET", f"/api/spaces/{space}/{sub}", {}, None, conn)
            ok(st, st == 404, f"no /api/spaces/{space}/{sub}")
    # the shared digest is untouched by any of this
    st, dg = handle("GET", "/api/spaces/hivemind/digest", {}, None, conn)
    ok(st, st == 200 and "SECRET" not in dg["body_md"], "shared digest unchanged")


def dashboard_cli():
    """`project dashboard` and `overview` print what the API returns."""
    import contextlib
    import io
    import json
    from omabench import cli
    conn, path = fresh()
    pid = _dashboard_project(conn)
    conn.close()

    def run_cli(*argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.main(["--db", path, *argv])
        return buf.getvalue()

    text = run_cli("project", "dashboard", "lighthouse-rota")
    for needle in ("Lighthouse Rota — dashboard as of", "of 8 tasks", "Milestones",
                   "Supplier picked", "Overdue (", "Due in the next 14 days (",
                   "Tests         passed 1 · failed 1 · draft 1 · partly 1",
                   "Coverage      1 of 5 requirements traced · must-haves 1 of 3",
                   "RAID          risks open 3", "Decisions waiting (1)",
                   "waiting on Ines Okafor", "Workload", "Tomas Reyes"):
        assert needle in text, (needle, text)
    data = json.loads(run_cli("project", "dashboard", str(pid), "--json"))
    assert data["project"]["key"] == "lighthouse-rota" and data["progress"]["tasks"]["total"] == 8
    line = run_cli("overview")
    assert "lighthouse-rota" in line and "/8 tasks" in line and "next: " in line, line
    assert json.loads(run_cli("overview", "--json"))["projects"][0]["id"] == pid
    assert run_cli("overview", "--space", "nowhere").strip() == "(no projects)"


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
