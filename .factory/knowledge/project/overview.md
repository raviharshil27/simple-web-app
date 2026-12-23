---
type: Project
title: Simple Web App — Project Overview
description: What Simple Web App is, where its code lives, how it's built, tested, and run, and how its factory is set up. Start here; it maps common questions to the concept that answers them.
tags: [project, overview, simple-web-app]
generated:
  by: software-factory/factory-init
  at: "2026-12-23T08:47:41-08:00"
sources:
  - id: app-js
    title: "app.js, calendar rendering"
    resource: "app.js (code repo)"
    last_modified: "2026-12-21T22:45:57-08:00"
  - id: index-html
    title: "index.html, page shell"
    resource: "index.html (code repo)"
  - id: style-css
    title: "style.css, styling and themes"
    resource: "style.css (code repo)"
  - id: pages-workflow
    title: "GitHub Pages deploy workflow"
    resource: ".github/workflows/pages.yml (code repo)"
  - id: factory-json
    title: "factory.json, this factory's settings"
    resource: "factory.json (workspace root)"
  - id: detect
    title: "factory detect output for the repo at bootstrap"
    resource: "factory init, 2026-12-23"
---

# Simple Web App

A static, dependency-free year-calendar page. It shows the current year as 12 month cards, marks weekends and today, and uses CSS-variable theming (currently `dark`)[^app-js][^style-css]. `index.html` is only a shell with `#title` and `#calendar` elements[^index-html]. There is no build, lint, or test tooling, and no JavaScript tests.

CI is a single workflow. On each push to `main` it copies `index.html`, `style.css` and `app.js` into `_site/` and deploys them to GitHub Pages[^pages-workflow]. It runs only on personal GitHub; the enterprise host publishes from the branch instead, as [How the Site Deploys](deploy.md) explains. A new runtime file must be added to that copy step, or it will not be published. See [Architecture](architecture.md) for how the code fits together.

## Where things are

| What | Where |
|---|---|
| Code repo | `$FACTORY_REPO` (main checkout `$HOME/git-personal/simple-web-app`), remote `git@github.sie.sony.com:hshah/simple-web-app.git` |
| Default branch | `main` |
| Task board | `Tasks/` in this workspace, mirrored to GitHub Issues in `hshah/simple-web-app` |
| Worker worktrees | `$HOME/git-personal/simple-web-app-worktrees` |

## Build, test, run

These are the commands the factory's agents use[^factory-json]. The repo has no language markers[^detect], so no test or lint command exists. The deploy command serves the checkout with `python3 -m http.server` on port 8765 and records its PID in `.factory-server.pid`.

| Step | Command |
|---|---|
| Test, lint | none (unset) |
| Deploy | `{ [ -f .factory-server.pid ] && kill $(cat .factory-server.pid) 2>/dev/null || true; } && { nohup python3 -m http.server 8765 >/dev/null 2>&1 & echo $! > .factory-server.pid; }` |
| Health | `curl -fsS http://localhost:8765/ >/dev/null` |

## Questions and where they're answered

| Question | Concept |
|---|---|
| How does a request become a merged change? | [The Loop](/workflows/the-loop.md) |
| How does a worker test a change before Done? | [Local Test](/workflows/local-test.md) |
| How is the calendar built, and how do themes work? | [Architecture](architecture.md) |
| Why does this project use a software factory, and what did we decide? | [Adopt the Software Factory](/decisions/0001-adopt-software-factory.md) |

Add rows as the bundle grows.

[^app-js]: app.js, calendar rendering.
[^index-html]: index.html, page shell.
[^style-css]: style.css, styling and themes.
[^pages-workflow]: GitHub Pages deploy workflow.
[^factory-json]: factory.json, this factory's settings.
[^detect]: factory detect output for the repo at bootstrap.
