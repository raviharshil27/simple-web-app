# CLAUDE.md — Simple Web App task board

The operating contract for agents working in `Tasks/`. Read it in full before you create, move, or edit a task note.

## What this is

A Markdown kanban: one note per task, filed under a status folder, mirrored by a ticket in the tracker (GitHub Issues in `hshah/simple-web-app`).

```
Tasks/
  TODO/            not started
  In Progress/     being worked
  Blocked/         started, or found un-startable, and waiting on something external
  Done/            finished
  Tasks Index.md   generated summary of all four columns; never edit it by hand
  _Task Template.md  the shape of a task note
  CLAUDE.md        this file
```

**The folder is the source of truth for status.** The note's `**Status:**` field echoes it. **The note's `**Order:**` decides what's next**, not the filename or the index row. **The note's `**Ticket:**` is its key**, and the filename and H1 start with it (`GH-12 Add Dark Mode`).

## Use the CLI for the mechanics

`factory board` does every mechanical step, holds a lock while it writes, and regenerates `Tasks Index.md`. Several workers share this board, so never move a note or edit the index by hand.

| To | Run |
|---|---|
| See the board | `factory board list` |
| Find what's next | `factory board next` (lowest `Order` in `TODO/`, skipping Stories and deferred tasks) |
| File a task | `factory board new --title "<Title>" --body-file <file> [--story <KEY>] [--order N]` |
| File a Story | `factory board new --type story --title "<Theme>" --body-file <file>` |
| Move a task | `factory board move <KEY> "In Progress"` (or `todo`, `blocked --on "<what>"`, `done`) |
| Set a field | `factory board set <KEY> PR <url>` (also `Order`, `Deferred Until`) |
| Rebuild the index | `factory board index` |

You still write the prose: the opening description, `## Resume Point`, `## Outcome`, and `## Notes`. Edit a note with small, exact replacements, and read it just before you edit it: another session may have changed it.

## Creating a task

1. **Pick the Story.** Every task belongs to a Story, an open theme of work. Scan the open Stories (`factory board list` shows them). Use the one whose scope covers the new task. If none fits, file a new Story first, with a summary broad enough for later tasks to join. Never put a task under a Story in `Done/`. A request with several distinct deliverables is a new Story with one task per deliverable. Tell the human which Story you chose, and whether it's new.
2. **Write the description** in a temp file: what to build or fix, and a `Done =` sentence that a worker can test on the local stack. Name the code area, files, and behavior, so an agent with no other context knows what to do. Don't write a task that an agent would have to ask the human to decode.
3. **File it:** `factory board new --title "<Verb Phrase in Title Case>" --body-file <file> --story <KEY>`. It creates the ticket, writes the note in `TODO/` with the next `Order` (steps of 10), and adds it to the Story's `## Subtasks`.
4. Link related notes under `## Related` with `[[wikilinks]]`. Don't copy their content.

## Moving a task

`factory board move` relocates the note, updates `**Status:**` and `**Updated:**`, transitions the ticket, and rebuilds the index. The rules it enforces, and the parts you do:

- **Into In Progress:** it adds a `## Resume Point` skeleton and moves the parent Story along. If the task touches code, cut its branch now: `git fetch origin && git checkout -b gh-12-add-dark-mode origin/main` in `$FACTORY_REPO`.
- **Into Blocked:** pass `--on "<the external thing>"`. Blocked is for something outside the team: an approval, someone else's action, a decision. A TODO task that is only sequenced behind other tasks stays in `TODO/`; `Order` handles that. Overwrite `## Resume Point` with the blocker and how to tell it's resolved. Moving out of Blocked returns the task to where it came from.
- **Into Done:** it refuses until the note has a `## Outcome` (what shipped, and any follow-up tasks you filed). It deletes `## Resume Point` and posts the Outcome to the ticket as a comment. Before you write `## Outcome` as if the work shipped, run `git status` in the repo and confirm the change is committed and pushed.

## Code changes ship as PRs that wait for the human

When a task touches the repo:

1. Commit on the task's branch, push it, and open a PR with `gh pr create`. Title it per Conventional Commits with a `(GH-###)` suffix, for example `feat: add dark mode (GH-12)`. In the body, put `## Ask` (from the note's opening description), `## What shipped` (from a draft of `## Outcome`), `## How it was tested`, and `## Screenshots` (see step 2).
2. **Test it on the local stack** before Done. See `knowledge/workflows/local-test.md`: take the `stack` lock (`factory lock acquire stack`), rebase onto `origin/main`, run the tests, deploy, run the health check, and confirm the ticket's `Done =` condition on the running stack. **Screenshots are required when the change affects visual output.** If it changes how something looks (the layout or styling of a page, a component, a dashboard, a CLI's output, or a rendered doc; a new or rearranged section or view), check it in a browser with the Playwright tools, take a screenshot of each changed view (`browser_take_screenshot`, before and after when that helps), and add them to the PR: `factory pr-screenshot <PR number> <file>... --caption "<what it shows>"`. That stores the images under the repo's `refs/factory/pr-screenshots` ref (not a branch, so clones skip them) and lists them under the PR body's `## Screenshots`. A wording edit in existing text doesn't need one. If nothing visual changed, write "No visible change." there. If it's visual but you couldn't take a screenshot (no browser tools, no running stack), say why there and in the Outcome; never leave the section out.
3. If the test fails, fix the branch, push, and test again. If you can't make it pass this session, put the stack back on `main`, release the lock, write `## Resume Point`, and leave the task In Progress.
   - Rerun the whole test command, not only the files you changed. A test that also fails on a clean checkout of `origin/main` is pre-existing: don't fix it in this task, and it doesn't block Done. Name it in the PR's `## How it was tested` and in `## Outcome`, and ask the human whether to file a ticket for it. Never pass over a failing test in silence.
4. When it passes, release the lock, and wait for the PR's CI: `factory ci wait --pr <number>` (exit 0 passed, 1 failed, 2 still running, 3 no CI). A failing CI blocks Done: fix it, push, and wait again. The one exception is a CI failure only in tests that step 3 already showed fail on `origin/main`: handle those as step 3 says. While CI still runs, write `## Resume Point` and stop; a later session picks it up. Then record the PR (`factory board set <KEY> PR <url>`), write `## Outcome`, and move the task to Done. **Leave the PR open.** Building a ticket never includes merging it: the human reviews the PR, then merges it or tells their own session to (the workspace `CLAUDE.md`, "Merging"). A background agent never merges. Add the review to the Story's `## Waiting on You` section.
5. A PR that changes only docs or the kb has nothing to deploy, so it skips the local test. It still waits for review.

## Stories

A Story note has `**Type:** Story` and a `## Subtasks` list instead of a done condition: the list is the plan. It moves to In Progress with its first subtask, and to Done once every subtask is Done. Its Done needs its own `## Outcome`, summarizing across the subtasks. A Story may carry a `## Waiting on You` section before `## Notes`: a dated, numbered snapshot of the steps only the human can take (a review, an approval, a release), each with the command or link that does it. Overwrite it; don't append. Drop an item once it's done.

## Handing off mid-task

A session ends, and the next one starts with no memory of it. While a task is In Progress or Blocked, every session that touches it **overwrites** `## Resume Point` before it ends, even a session that changed no code, and even one that concluded an approach doesn't work.

- Overwrite, don't append. It's a last-known-state snapshot; `## Notes` is the log.
- Say what's done, what's mid-flight, and what's next. Name any **live state** outside the note: a running stack, a held lock, uncommitted changes, an open question for the human. If there is none, write "no live state".
- A resuming agent reads `## Resume Point` first.

## Ordering

`Order` is an integer, lower is sooner, in steps of 10 so a task can go between two others (15 between 10 and 20). To defer a task to a date, set `factory board set <KEY> "Deferred Until" YYYY-MM-DD`; `next` skips it until then. `Order` is a board-only field; it isn't synced to the tracker.

## After Done: feed the kb

When a task reaches Done, check whether it produced durable knowledge: a decision, a workflow, a project fact an agent will need later, or a change to the tech stack. If it did, add or update a concept in `knowledge/` in the same session with the `software-factory:okf-new` skill, citing the task note. Not every task needs one, but don't skip the check.

## Defaults, not rules

This is a starting convention. If the work outgrows it (a new status, a new field), change it, and update this file in the same session.

## Related

- [[Tasks Index]]
