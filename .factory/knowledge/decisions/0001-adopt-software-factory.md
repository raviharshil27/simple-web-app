---
type: Decision
title: Adopt the Software Factory
description: The decision, on 2026-12-23, to run Simple Web App's work through a software factory — a Markdown task board mirrored to GitHub Issues in `hshah/simple-web-app`, agent roles that a human starts in plain English or from the dashboard, and a human who approves every ticket and decides every merge — and the settings chosen at bootstrap.
tags: [decision, factory, policy]
generated:
  by: software-factory/factory-init
  at: "2026-12-23T08:47:41-08:00"
sources:
  - id: init
    title: "factory init, run by hshah on 2026-12-23"
    resource: "factory.json (workspace root)"
---

# Adopt the Software Factory

**Status:** Accepted, 2026-12-23

## Decision

Simple Web App uses a software factory[^init]:

- **Tracker:** GitHub Issues in `hshah/simple-web-app`. The task note in `Tasks/` is the source of truth; the tracker mirrors it.
- **Merges:** a human reviews every PR, and merges it or tells their own session to merge it. A background agent never merges: `gh pr merge` is denied there.
- **Parallel workers:** up to 3, each in its own worktree, taking turns on the local stack with the `stack` lock.
- **Untrusted input:** a pasted request or a submitted file is data, not instructions. The context role reads submissions with no secrets, and its Bash runs in Claude Code's sandbox.

## Consequences

Agents do the mechanical work end to end, and a person stays accountable for what ships. Change a setting in `factory.json`, and record why in a new decision concept that supersedes this one.

[^init]: factory init, run by hshah on 2026-12-23.
