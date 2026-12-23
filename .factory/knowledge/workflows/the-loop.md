---
type: Workflow
title: The Loop — From a Request to a Merged, Reviewed Change
description: How the Simple Web App factory turns a request into a ticket, a ticket into a tested PR that a human merges, and the running system into reviewed findings. It covers each step, what the human says or clicks to start it, the human gate at each step, and how background agents are watched and answered. Open it before you start a step.
tags: [workflow, loop, intake, worker, ops, context, factory]
generated:
  by: software-factory/factory-init
  at: "2026-12-23T08:47:41-08:00"
sources:
  - id: plugin
    title: "software-factory plugin 0.6.1: skills and the factory CLI"
    resource: "software-factory plugin, skills/ and bin/factory"
---

# The Loop

A human starts each step, watches it, and approves its output[^plugin]. No agent runs on a schedule, and no agent merges a PR unless the human tells their own session to.

There are two ways to run a step, and they share the board, the knowledge bundle, and the rules:

- **In a terminal:** the human opens Claude Code in this workspace and says what they want in plain English. The session's agent does the step itself and says what comes next. The human types no `factory` commands.
- **In the dashboard:** the human clicks a button, and the step runs as a background agent in its own tmux session.

| Step | In a terminal, the human says | Background agent (dashboard, or `factory wake`) | The human gate |
|---|---|---|---|
| 1. File a request | "File this: <request>" | `factory wake intake "<who, where: request text>"` | Approve the ticket draft before it's filed |
| 2. Build a ticket | "Handle <KEY>" or "do the next one" | `factory wake worker [KEY]` | Review the PR it leaves open |
| 3. Merge | "Merge it" | None: a background agent never merges | The human merges, or tells their own session to |
| 4. Review the system | "How is the system doing?" | `factory wake ops [hours]` | Pick which findings become tickets |
| Beside the loop: add context | "Keep this: <note or file>" | `factory wake context <file or "text">` | Approve the plan for the kb |

At the end of a terminal session, the human types `/end`: the agent checks that the work is saved on the board, in the kb, and in git.

## Watch and answer background agents

- The dashboard (`factory dash`) shows what waits on the human, each background session as a chat, Approve and Reject buttons, and the board.
- `factory list` lists the sessions. `factory attach <session>` opens one in tmux (detach with Ctrl-b d). `factory stop <session>` ends one.
- Each background agent ends every turn with a tag: `[needs input]`, `[approve]`, `[blocked]`, `[waiting]`, or `[done]`. The dashboard sorts sessions by it.

## Workers

Each background worker runs in its own git worktree under `$HOME/git-personal/simple-web-app-worktrees`, with the main checkout's gitignored config linked in. Up to 3 run at once. A worker in the human's own session works in the main checkout. They take turns on the local stack with the `stack` lock; see [Local Test](/workflows/local-test.md). `factory worktrees` lists the worktrees, and `factory prune` removes the ones whose work has merged.

[^plugin]: software-factory plugin 0.6.1: skills and the factory CLI.
