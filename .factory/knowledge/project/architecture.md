---
type: Reference
title: Simple Web App — Architecture
description: How app.js renders the year calendar, how style.css themes it, and the rules a change must follow.
tags: [project, architecture, theming]
generated:
  by: claude-code/claude-sonnet-5-5
  at: "2026-12-23T16:48:11Z"
status: draft
sources:
  - id: app-js
    title: "app.js, calendar rendering"
    resource: "app.js (code repo)"
    last_modified: "2026-12-21T22:45:57-08:00"
  - id: style-css
    title: "style.css, styling and themes"
    resource: "style.css (code repo)"
  - id: index-html
    title: "index.html, page shell"
    resource: "index.html (code repo)"
  - id: repo-claude-md
    title: "CLAUDE.md in the code repo"
    resource: "CLAUDE.md (code repo)"
---

# Architecture

Three files, no dependencies, no build step.

| File | Role |
|---|---|
| `index.html` | Shell. Sets `data-theme="dark"` on `<html>`, defines `#title` and `#calendar`, and loads `style.css` and `app.js`[^index-html]. |
| `app.js` | Builds all DOM at load time[^app-js]. |
| `style.css` | All styling, driven by CSS variables[^style-css]. |

# Rendering

`app.js` takes the current date from `new Date()`, so the page always shows the current year. It sets `#title` and `document.title` to the year. For each of 12 months it creates a `section.month` with an `h2` month name and a 7-column `.grid`[^app-js].

- Weeks start on Sunday. The `DOW` array starts with `Su`, and `getDay()` of the 1st gives the number of blank cells before day 1.
- Each day is a `.day` cell. Saturday and Sunday get `.weekend`. The cell matching today's month and date gets `.today`.
- The month name uses the browser locale (`toLocaleString("default")`).

# Theming

Colors come only from CSS variables defined in a `[data-theme="<name>"]` block. The `dark` theme defines `--bg`, `--card`, `--text`, `--muted`, `--border`, `--accent`, `--weekend`, `--today-bg` and `--today-text`[^style-css]. To add a theme, copy that block, rename it, and change the values; keep the same variable names. Rules below the theme blocks must not hardcode colors[^repo-claude-md]. There is no theme switcher: changing theme means editing the `data-theme` attribute in `index.html`.

# Notes for changes

- Keep the site dependency-free and buildable by copying files. The Pages workflow copies only `index.html`, `style.css` and `app.js`, so a new asset needs a change to `.github/workflows/pages.yml`.
- Nothing tests the rendering. Verify a change by serving the repo and looking at the page in a browser.

[^app-js]: app.js, calendar rendering.
[^style-css]: style.css, styling and themes.
[^index-html]: index.html, page shell.
[^repo-claude-md]: CLAUDE.md in the code repo.
