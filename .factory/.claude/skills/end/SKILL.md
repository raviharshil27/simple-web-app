---
name: end
description: "Check that this session's work in the factory is finished and saved, so the next session's agent has the context it needs, before the user closes the session: the task board, the knowledge bundle, locks and background agents, git, and Temp/. Only the user starts it, by typing /end."
disable-model-invocation: true
allowed-tools: Bash, Read, Write, Edit
---

# End the session

The user wants to close this session. Answer one question: is everything finished and saved, so that the next session's agent has the context it needs?

Check each item against this conversation and the real state of the files. Don't answer from memory. Fix every gap you can fix without the user, then report.

The rules come from the workspace contracts: `CLAUDE.md`, `Tasks/CLAUDE.md`, and the policies in `knowledge/policies/`. Read them now. When this list and those files disagree, the files win.

## 1. Unfinished work

List what the user asked for in this session that isn't done, including anything you said you would do later.

## 2. Running work

- Check for background commands and subagents that are still running in this session.
- List the background agents (`factory list`). For each one this session started, report its result, and stop it if it's finished or idle (`factory stop <session>`). Leave one running only when its agent is still working or the user said to keep it, and say so in the report. An open question for the user isn't a reason to keep a session: record it on the board (step 3).
- If this session holds a lock (`factory lock status`), release it: `factory lock release <name>`. A lock taken in the user's own session shows as held by "(no session)" and doesn't free itself when the session ends, so don't leave one. If you see one that this session didn't take, ask the user before you release it. Never release a lock that a named session holds.
- If this session started the dashboard only to show the user something, ask whether to leave it running.

## 3. The task board

Use `factory board` for every move, as `Tasks/CLAUDE.md` says.

- Every task this session touched is in the right status folder (`factory board list`).
- A task that is In Progress or Blocked has a `## Resume Point` that is current as of now: what's done, what's mid-flight, what's next, and any live state.
- A task moved to Done has an `## Outcome` and, if it touched the repo, its PR in the `**PR:**` field.
- A PR this session merged is noted as merged under the task's `## Notes`.
- A step that only the human can take, such as a PR review, is in the parent Story's `## Waiting on You` section, and steps they took are removed from it.
- New follow-up work is filed as a task under a Story.

## 4. The knowledge bundle

Decisions, standing rules the user set, procedures that worked, new or changed systems (`.env` key names only, never values), and incidents with their causes each belong in a concept in `knowledge/`, cited to its source. Use the `software-factory:okf-new` skill to add or update one. If a concept already covers the topic, update it. Correct anything this session proved wrong. Never record a secret, and never keep project knowledge in your cross-session auto-memory instead.

Then run `factory kb validate` (0 errors) and `factory kb index`.

## 5. Git

- **Workspace:** save what belongs in its history: `factory save "<what changed>"`. An embedded workspace's changes are left for the user to commit; say so.
- **Code:** run `git status` in `$FACTORY_REPO` and in each worktree this session used. Commit work that belongs on its branch, push it, and name any branch that isn't pushed.
- **PRs:** name each open PR that waits on the user. Don't merge one now unless the user asked this session to.

## 6. Cleanup

- Empty `Temp/` except `.gitkeep`. Move a file worth keeping to `Attachments/` as `YYYY-MM-DD <name>` first.
- Delete other temporary files this session made.

## Report

Give the user a short report:

- Start with a clear answer: ready to close, or not ready and why.
- List what you fixed during this check.
- List what still needs them: a decision, a PR review, a push.

If nothing is missing, say so in one or two sentences. Don't end the session yourself: tell the user to type `/exit`.
