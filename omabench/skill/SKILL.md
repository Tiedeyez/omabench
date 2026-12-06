---
name: omabench
description: Use Omabench, the user's local project workbench, to ask the user for decisions you are blocked on, collect their answers, and keep project tasks current. Use whenever you need a decision or input from the user that they may not answer right now, when you start work on a project (to collect answers to earlier asks), and when you finish or create work items the user tracks in Omabench.
---

# Omabench: asks and tasks

Omabench is the user's local project workbench. Run it as:

    OMABENCH

Everything below has `--json`. Never edit its database directly.

## When you need a decision from the user

Do not stop and wait, and do not let the question die with this session. File it:

    OMABENCH ask <project> "<one-line question>" \
      --options "Option A|Option B" \
      --why "what it unblocks; your recommendation and why" \
      --by <your-agent-name>

- `<project>` is the project key (`OMABENCH projects` lists them). If the work has
  no project yet, ask the user once whether to create one, rather than inventing it.
- `--by` is a stable name for you (for example `claude-code` or `codex`). Answers
  are collected by it.
- Put your recommendation first in `--options` and say so in `--why`.
- Filing the same question twice returns the existing ask, so retrying is safe.
- Then carry on with work that does not depend on the answer, and tell the user
  in one line that the question is in their Omabench inbox.

## When you start work

Collect what the user has answered since your last asks:

    OMABENCH answers --by <your-agent-name> --json

Act on answers for the project you are working on. An ask with status `closed`
was dropped: do not re-ask it unless something has changed.

## Tasks

    OMABENCH tasks <project> --open --json
    OMABENCH task add <project> "<title>" --assignee <name> --due YYYY-MM-DD
    OMABENCH task done <id>

Mark a task done only when the work is verified, not when it is started.

## Rules

- Ask only real decisions: something the user has to choose, approve or supply.
  Do not file status updates or questions you can answer from the code or docs.
- Never answer or close an ask yourself (`answer`, `--drop`). Those are the user's.
- Keep questions short and answerable without opening a transcript.
