---
type: Reference
title: Simple Web App — How the Site Deploys
description: Where the calendar site is published and how each host builds it. On the enterprise host, Pages publishes from the main branch and Actions is off. On personal GitHub, the pages.yml workflow deploys it. Read it before you change .github/workflows/pages.yml, the Pages settings, or the files at the repo root.
tags: [project, deploy, github-pages, ci]
status: active
stale_after: "2027-06-23"
generated:
  by: claude-code/session
  at: "2026-12-23T10:05:00-08:00"
verified:
  by: hshah
  at: "2026-12-23"
  note: "hshah enabled Pages on the enterprise host and said the site works; hshah said pages.yml must stay for personal GitHub."
sources:
  - id: session
    title: "Claude Code session, 2026-12-23: PR #3 merge and Pages investigation"
    resource: "Tasks/Done/GH-2 Add a Light Theme and a Theme Toggle.md"
  - id: pages-workflow
    title: "GitHub Pages deploy workflow"
    resource: ".github/workflows/pages.yml (code repo)"
  - id: remotes
    title: "git remotes of the code repo"
    resource: "git remote -v: origin (github.sie.sony.com/hshah/simple-web-app), github-personal (github.com/raviharshil27/simple-web-app)"
---

# Simple Web App — How the Site Deploys

The repo has two remotes, and each one publishes the site in a different way[^remotes].

| Remote | Host | How the site is published |
|---|---|---|
| `origin` | github.sie.sony.com | GitHub Pages builds from the `main` branch, at the repo root. Actions is turned off for this repo, so `pages.yml` never runs here[^session]. |
| `github-personal` | github.com | The `pages.yml` workflow copies `index.html`, `style.css`, and `app.js` into `_site/` and deploys them on each push to `main`[^pages-workflow]. |

## Rules

- **Keep `.github/workflows/pages.yml`.** It does nothing on the enterprise host, but personal GitHub needs it[^session]. Don't remove it because it has no runs on `origin`.
- **A new runtime file needs two checks.** On personal GitHub, add it to the copy step in `pages.yml`[^pages-workflow]. On the enterprise host, everything at the repo root is published, so put it at the root (or in a folder under it).
- **Assume root files are public on the enterprise host.** Pages publishes the repo root. Folders whose names start with a dot, such as `.factory/` and `.claude/`, should be skipped, but nobody has confirmed that yet. A file like `CLAUDE.md` is probably readable on the site. The site sits behind the enterprise sign-in[^session].
- **A merge to `main` doesn't show up in GitHub's Actions runs on `origin`.** Check the Pages build status in the repo's Pages settings instead.

[^session]: Claude Code session, 2026-12-23: PR #3 merge and Pages investigation.
[^pages-workflow]: GitHub Pages deploy workflow.
[^remotes]: git remotes of the code repo.
