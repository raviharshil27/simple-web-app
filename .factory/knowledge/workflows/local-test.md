---
type: Workflow
title: Local Test — Prove a Change on the Local Stack Before Done
description: The steps a worker follows to test a branch before it moves a task to Done in the Simple Web App factory — the shared-stack lock, the rebase, the test and deploy commands, the health check, and the UI check — and how to put the stack back when a test fails.
tags: [workflow, testing, worker, lock, stack]
generated:
  by: software-factory/factory-init
  at: "2026-12-23T08:47:41-08:00"
sources:
  - id: factory-json
    title: "factory.json: commands and stack"
    resource: "factory.json (workspace root)"
---

# Local Test

There is one local stack, so workers take turns on it with a lock[^factory-json].

1. Commit and push the branch. Take the lock: `factory lock acquire stack --note "<KEY> local test"`. It exits 0 when you hold it and 75 when it waited 9 minutes; then run it again.
2. Rebase: `git fetch origin && git rebase origin/main`. Resolve conflicts, then `git push --force-with-lease`.
3. Test: `(not set)`. Run it in the foreground with the Bash tool's timeout at 600000 ms, never in the background: a turn that waits on a background job resumes only when the job ends, so a hung test would hold the lock forever. If it can't finish in 10 minutes, stop and tell the human: `commands.test` in `factory.json` must fit in one tool call, so it needs a faster command (the full suite can still run in CI). For a failure that isn't yours, see "Code changes ship as PRs" in `Tasks/CLAUDE.md`.
4. Deploy: `{ [ -f .factory-server.pid ] && kill $(cat .factory-server.pid) 2>/dev/null || true; } && { nohup python3 -m http.server 8765 >/dev/null 2>&1 & echo $! > .factory-server.pid; }`
5. Health check: `curl -fsS http://localhost:8765/ >/dev/null`
6. Check the ticket's `Done =` condition on the running stack, at http://localhost:8765. If the condition is something a user does in the UI, do it in a browser with the Playwright tools. When anything visible changed, screenshot each changed view and add them to the PR with `factory pr-screenshot <PR number> <file>... --caption "<what it shows>"`; they appear under `## Screenshots`. If the tools aren't loaded, say so in the PR and the Outcome rather than claim the check.
7. Release the lock: `factory lock release stack`. Leave the stack running your branch, so the reviewer can try it until the next worker deploys.
8. Wait for the PR's CI: `factory ci wait --pr <number>`. It exits 0 when CI passed, 1 when it failed, 2 when it's still running, and 3 when the PR has no CI. A failing CI blocks Done.

If the test fails and you can't fix it this session, put the stack back on `main` (`git checkout --detach origin/main`, deploy, then check out your branch again), release the lock, and write `## Resume Point`.

When a step's command is `(not set)`, the factory has no such command yet. Set it in `factory.json` under `commands`, or ask the human how the project does that step.

[^factory-json]: factory.json: commands and stack.
