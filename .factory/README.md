# Simple Web App — software factory workspace

The control room for the Simple Web App software factory: the task board, the knowledge bundle, and the notes that agents write. The code lives in `$HOME/git-personal/simple-web-app`. Open this folder in Obsidian if you like; everything is plain Markdown.

Made with the software-factory Claude Code plugin on 2026-12-23.

## Before you start

You need Claude Code, git, tmux, and Python 3.9 or later, and the software-factory plugin installed.

## Set up after a clone

Start Claude Code in this folder. If there's no `.env`, the agent runs the `software-factory:factory-setup` skill: it asks for your name and email, writes the gitignored `.env`, and checks where your clone of the code repo is.

## Run the factory

Open a terminal in this folder, start Claude Code (`claude`), and say what you want in plain English. The agent does the work, tells you what comes next, and asks you only at the points where you decide. You don't need to learn any commands.

| You say | What happens |
|---|---|
| "What's next?" | The agent tells you where things stand and proposes a next step |
| "File this: <a request>" | It drafts a ticket, and files it when you approve the draft |
| "Handle <KEY>" or "do the next one" | It builds the ticket, tests it, and opens a PR |
| "Merge it" | It checks the PR's CI and merges it |
| "How is the system doing?" | It reviews the running system and proposes tickets for what it finds |
| "Keep this: <a note, a decision, a file>" | It adds it to the knowledge bundle when you approve its plan |
| "Open the dashboard" | It starts the dashboard and gives you the link |

When you're done for the day, type `/end`. The agent checks that the session's work is saved, then you type `/exit`.

Prefer a UI? Ask for the dashboard. It shows what waits on you, and its buttons run the same steps as background agents.

See `knowledge/workflows/the-loop.md` for the whole loop, and `CLAUDE.md` for the rules that agents follow.

## Folders

| Folder | Contents |
|---|---|
| `Tasks/` | The task board: `TODO/`, `In Progress/`, `Blocked/`, `Done/`, one note per task. `Tasks Index.md` is generated. |
| `knowledge/` | The OKF knowledge bundle: project facts, workflows, decisions. |
| `Ops-Reviews/` | Dated Ops agent reviews. |
| `Context/` | Dated record notes of context submissions. |
| `Standups/` | Dated standup summaries. |
| `Attachments/` | Files that notes embed. |
| `Temp/` | A drop zone for a file you hand an agent. |
