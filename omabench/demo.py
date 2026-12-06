"""Seed an obviously-fictional project so a fresh install has something to look at.

    python3 -m omabench demo --db /tmp/demo.db

Everything here is invented — Northwind is the standard fake company. It is
deliberately *not* finished: some requirements have no test case, a risk is
still open, an action is overdue. A tidy demo teaches nothing; the point of a
traceability matrix is that it shows you the gaps.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from .api import handle

# The story below is told as of this day. Seeding moves every date by the same
# amount so that "today" in the demo is the day you run it: the dashboard reads
# as a project in flight, not one abandoned months ago.
STORY_TODAY = date(2026, 9, 12)
_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_shift = timedelta(0)


def _move(v):
    if isinstance(v, str):
        return _DATE.sub(lambda m: (date(int(m[1]), int(m[2]), int(m[3])) + _shift).isoformat(), v)
    if isinstance(v, dict):
        return {k: _move(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_move(x) for x in v]
    return v


def _c(conn, method, path, body=None, query=None):
    status, payload = handle(method, path, query or {}, _move(body), conn)
    if status >= 400:
        raise RuntimeError(f"{status}: {payload}")
    return payload


PROJECT = dict(
    key="northwind-returns", name="Northwind Returns Portal", status="active",
    space="personal",
    summary="Self-service returns for retail customers — cut contact-centre volume",
    sponsor="D. Ashworth (VP Customer Operations)",
    start_date="2026-08-03", target_date="2026-12-18",
    problem=("Every return goes through an agent. 38% of contact-centre volume is a "
             "customer asking to start, track, or amend a return — work the customer "
             "would happily do themselves. Average handle time is 7m40s and the "
             "queue lengthens every peak."),
    objectives=("Cut returns-related contacts by 50% within two quarters of launch. "
                "Keep customer satisfaction at or above the agent-handled baseline "
                "(CSAT 4.2). No increase in fraudulent return rate."),
    scope_in=("Initiate a return, print or display a label, track status, amend or "
              "cancel before dispatch, view refund timing. Web and mobile web."),
    scope_out=("Exchanges (phase 2). Warehouse receiving changes. Native apps. "
               "Anything touching the payment processor's refund logic."),
)

STAKEHOLDERS = [
    ("D. Ashworth", "VP Customer Operations", "Northwind", "high", "high", "A", "Sponsor. Signs off scope."),
    ("R. Okonkwo", "Product Owner", "Northwind Digital", "high", "high", "R", "Day-to-day decisions."),
    ("M. Lindqvist", "Contact Centre Lead", "Northwind", "medium", "high", "C", "Owns the volume target."),
    ("S. Baptiste", "Security Architect", "Northwind", "high", "low", "C", "Must clear the auth approach."),
    ("T. Iyer", "Warehouse Systems", "Fulfilment 3PL", "medium", "low", "I", "Downstream of label generation."),
    ("J. Whitlock", "Legal & Compliance", "Northwind", "high", "low", "C", "Consumer returns regulation."),
]

REQUIREMENTS = [
    ("Customer can start a return without contacting an agent", "must", "functional", "approved",
     "This is the whole business case — 38% of contacts are exactly this.",
     "Given a signed-in customer with a delivered order,\nWhen they select an item and a reason,\nThen a return is created and a label is issued within 30 seconds."),
    ("Customer can track a return's status end to end", "must", "functional", "approved",
     "Second-largest contact driver after initiation.",
     "Given an open return,\nWhen the customer opens the portal,\nThen they see the current stage and the expected refund date."),
    ("Customer can amend or cancel a return before dispatch", "must", "functional", "in_progress",
     "Cheaper to let them cancel than to process and re-ship.",
     "Given a return not yet scanned by the carrier,\nWhen the customer cancels,\nThen the label is voided and the order restored."),
    ("Returns are authenticated without a password reset loop", "must", "nonfunctional", "approved",
     "Password reset is itself a top-five contact driver; solving returns with a login wall moves the problem.",
     "Magic-link or existing session. No new credential."),
    ("Portal is usable on mobile web at 360px", "should", "nonfunctional", "approved",
     "71% of returns traffic is mobile.", "No horizontal scroll; all actions reachable one-handed."),
    ("Refund timing is stated before the customer commits", "should", "business", "proposed",
     "Contact centre says this is the #1 follow-up question.", ""),
    ("Return reasons map to the existing warehouse reason codes", "should", "transition", "proposed",
     "Avoids a change on the 3PL side.", ""),
    ("Meets WCAG 2.1 AA", "must", "constraint", "proposed",
     "Public-sector customer contracts require it.", ""),
    ("Fraud signals are captured for later review", "could", "functional", "deferred",
     "Wanted by finance; not needed to hit the contact-volume target.", ""),
]

STORIES = [
    ("Returns", "customer with a delivered order", "to start a return in a few taps", "I don't have to call anyone", 5, "done"),
    ("Returns", "customer", "to see where my return is", "I stop wondering when my money arrives", 3, "in_progress"),
    ("Returns", "customer who changed their mind", "to cancel a return I started", "I can just keep the item", 3, "ready"),
    ("Access", "returning customer", "to prove who I am without a password", "I don't get stuck in a reset loop", 8, "done"),
    ("Access", "customer on a phone", "the portal to work one-handed", "I can do it standing in a queue", 5, "ready"),
]

TESTS = [
    ("Return created and label issued within 30s", "passed", "2026-09-04"),
    ("Status reflects carrier scan within 5 minutes", "ready", None),
    ("Magic link expires after single use", "passed", "2026-09-05"),
    ("Portal has no horizontal scroll at 360px", "failed", "2026-09-06"),
]

# requirement index -> (story indexes, test indexes). Gaps are deliberate.
TRACE = {0: ([0], [0]), 1: ([1], [1]), 2: ([2], []), 3: ([3], [2]), 4: ([4], [3])}

RAID = [
    ("risk", "Carrier label API has no sandbox before November", "high", "high", "open",
     "Build against a recorded fixture; book integration week of 11 Nov.", "R. Okonkwo", "2026-11-11"),
    ("risk", "Magic-link auth not yet cleared by Security", "medium", "high", "mitigating",
     "Design review booked 12 Sep. Fallback is existing session only.", "S. Baptiste", "2026-09-12"),
    ("issue", "Mobile layout fails at 360px — TC-004 red", "", "medium", "open",
     "Reproduced on the reason-code step. Fix in the current sprint.", "R. Okonkwo", "2026-09-10"),
    ("issue", "Warehouse reason codes differ between the two 3PL sites", "", "medium", "open",
     "Awaiting the canonical list from T. Iyer.", "T. Iyer", None),
    ("assumption", "Peak returns volume stays within 2x the December 2025 figure", "", "", "open",
     "If it doubles again the queue model needs revisiting.", "M. Lindqvist", None),
    ("assumption", "Refunds continue to settle in 3–5 working days", "", "", "open",
     "Stated timing depends on it.", "D. Ashworth", None),
    ("decision", "Exchanges are out of scope for phase 1", "", "", "closed",
     "Agreed 2026-08-14. Doubles the warehouse change and does not move the contact-volume target.",
     "D. Ashworth", None),
    ("decision", "Magic link over a new password", "", "", "closed",
     "Agreed 2026-08-27, subject to Security sign-off (RSK-002).", "S. Baptiste", None),
    ("decision", "Whether the pilot includes guest-checkout orders", "", "", "open",
     "Needs the sponsor's call before the pilot scope is frozen.", "D. Ashworth", "2026-11-20"),
]

MILESTONES = [
    ("Discovery complete", "2026-08-29", "hit"),
    ("Auth approach signed off", "2026-09-12", "at_risk"),
    ("Carrier integration week", "2026-11-11", "planned"),
    ("Pilot with 5% of traffic", "2026-12-01", "planned"),
]

# (title, assignee, milestone name or None, start, due, status)
TASKS = [
    ("Canonical reason-code list", "F. Iyer", None, "2026-09-01", "2026-09-09", "done"),
    ("Mobile layout test", "R. Okonkwo", None, None, "2026-09-11", "blocked"),
    ("Write amend-and-cancel test case", "R. Okonkwo", None, "2026-09-08", "2026-09-11", "blocked"),
    ("Refund parsing", "M. Lindqvist", None, "2026-09-10", "2026-09-22", "doing"),
    ("Warehouse credit flow", "R. Okonkwo", None, "2026-09-23", "2026-10-08", "todo"),
    ("Inventory reconciliation", "D. Ashworth", None, "2026-10-09", "2026-10-30", "todo"),
    ("Carrier integration", "M. Lindqvist", "Carrier integration week", "2026-11-02", "2026-11-11", "todo"),
    ("Pilot ramp", "S. Baptiste", "Pilot with 5% of traffic", "2026-11-16", "2026-11-27", "todo"),
    # parallel to the long chain, with slack — stays off the critical path
    ("Draft pilot comms", "M. Lindqvist", None, "2026-09-15", "2026-10-06", "todo"),
    ("Support runbook", "M. Lindqvist", None, "2026-10-07", "2026-10-24", "todo"),
]

# (dependent task index, dependency task index) — "can't start until that one finishes"
TASKS_DEPS = [
    (3, 0),    # Refund parsing ← canonical reason codes
    (4, 3),    # Warehouse credit ← Refund parsing
    (5, 4),    # Inventory ← Warehouse credit
    (6, 5),    # Carrier integration ← Inventory
    (7, 6),    # Pilot ramp ← Carrier integration
    (2, 3),    # test case starts before Refund parsing is due → a real schedule conflict
    (8, 3),    # Draft pilot comms ← Refund parsing
    (9, 8),    # Support runbook ← Draft pilot comms
    (7, 9),    # Pilot ramp ← Support runbook  (parallel branch, shorter → slack)
]

MEETING_NOTES = """Weekly steering, week 6.

Volume baseline confirmed at 38% of contacts. R. Okonkwo walked the traceability
matrix — REQ-003 (amend/cancel) has a story but no test case yet, and the mobile
layout test is red.

Security raised the magic-link expiry window; agreed to shorten to 10 minutes.

- ACTION: write the test case for amend-and-cancel @okonkwo due 2026-09-11
- ACTION: get the canonical reason-code list from the 3PL @iyer due 2026-09-15
ACTION: book the Security design review @baptiste due 2026-09-12
Not an action — Legal has no concerns with the current reason wording.
"""


def seed(conn, today: date | None = None) -> dict:
    """Create the demo project, dated so that its story's today is `today`
    (default: the real today). Returns a small summary."""
    global _shift
    _shift = (today or date.today()) - STORY_TODAY
    existing = [p for p in _c(conn, "GET", "/api/projects") if p["key"] == PROJECT["key"]]
    for p in existing:
        _c(conn, "DELETE", f"/api/projects/{p['id']}")

    proj = _c(conn, "POST", "/api/projects", PROJECT)
    pid = proj["id"]

    people = {}
    for name, role, org, infl, inter, raci, notes in STAKEHOLDERS:
        s = _c(conn, "POST", "/api/stakeholders", dict(
            project_id=pid, name=name, role=role, org=org, influence=infl,
            interest=inter, raci=raci, notes=notes))
        people[name] = s["id"]

    reqs = []
    for i, (title, pri, kind, status, rationale, acc) in enumerate(REQUIREMENTS):
        src = list(people.values())[i % len(people)]
        reqs.append(_c(conn, "POST", "/api/requirements", dict(
            project_id=pid, title=title, priority=pri, kind=kind, status=status,
            rationale=rationale, acceptance=acc, source_id=src)))

    stories = [_c(conn, "POST", "/api/stories", dict(
        project_id=pid, epic=e, as_a=a, i_want=w, so_that=t, points=p, status=st))
        for e, a, w, t, p, st in STORIES]

    tests = [_c(conn, "POST", "/api/test_cases", dict(
        project_id=pid, title=t, status=st, last_run=lr,
        expected="As stated in the linked requirement's acceptance criteria."))
        for t, st, lr in TESTS]

    for ri, (sidx, tidx) in TRACE.items():
        for s in sidx:
            _c(conn, "POST", "/api/links", dict(
                project_id=pid, from_type="requirement", from_id=reqs[ri]["id"],
                to_type="story", to_id=stories[s]["id"], relation="traces_to"))
        for t in tidx:
            _c(conn, "POST", "/api/links", dict(
                project_id=pid, from_type="test_case", from_id=tests[t]["id"],
                to_type="requirement", to_id=reqs[ri]["id"], relation="verifies"))

    for kind, summary, prob, impact, status, response, owner, due in RAID:
        _c(conn, "POST", "/api/raid", dict(
            project_id=pid, kind=kind, summary=summary, probability=prob,
            impact=impact, status=status, response=response, owner=owner, due_date=due))

    ms_ids = {}
    for name, due, status in MILESTONES:
        ms_ids[name] = _c(conn, "POST", "/api/milestones", dict(
            project_id=pid, name=name, due_date=due, status=status))["id"]

    task_rows = [_c(conn, "POST", "/api/tasks", dict(
        project_id=pid, title=title, assignee=assignee,
        milestone_id=ms_ids.get(ms_name), start_date=start, due_date=due, status=status))
        for title, assignee, ms_name, start, due, status in TASKS]

    for dep_idx, base_idx in TASKS_DEPS:
        _c(conn, "POST", "/api/links", dict(
            project_id=pid, from_type="task", from_id=task_rows[dep_idx]["id"],
            to_type="task", to_id=task_rows[base_idx]["id"], relation="depends_on"))

    _c(conn, "POST", "/api/meetings", dict(
        project_id=pid, met_on="2026-09-08", title="Weekly steering — week 6",
        attendees="D. Ashworth, R. Okonkwo, M. Lindqvist, S. Baptiste",
        notes_md=MEETING_NOTES))

    m = _c(conn, "GET", f"/api/projects/{pid}/matrix")
    return {"project_id": pid, "key": proj["key"], "name": proj["name"],
            "coverage": m["coverage"]}
