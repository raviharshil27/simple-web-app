---
name: html-verifier
description: Verify HTML files for validity, accessibility basics, broken local references, and whether the page actually renders in a browser without console errors. Use whenever the user asks to check, validate, lint, verify, audit, or sanity-test an HTML page or static site, or after you edit an .html file and want to confirm it works, even if they don't say "verifier".
---

# HTML Verifier

Two layers, because static checks can't catch runtime failures and a browser won't tell you about missing `alt` text.

## 1. Static checks (always)

Run the bundled script (stdlib only; use the user's venv Python per their global rules):

```bash
~/venv/.venv3.12/bin/python <skill-dir>/scripts/verify_html.py <file-or-directory>
```

It reports, with line numbers:
- **Structure**: missing doctype, `lang`, `<title>`, charset/viewport; unclosed or stray tags; duplicate ids
- **Accessibility**: `<img>` without `alt`, unlabeled form controls, links/buttons with no accessible name, multiple/missing `<h1>`, skipped heading levels
- **References**: local `src`/`href` (scripts, stylesheets, images, links) that point to files that don't exist

Exit code is 1 when there are errors; warnings don't fail it.

## 2. Render check (when a browser is available)

Static analysis won't see JS-generated DOM or runtime errors. Load the page and look at it:

1. Serve the directory (`python3 -m http.server <port>` in the background) rather than using `file://`, so relative fetches behave like production.
2. Use Playwright (see the `example-skills:webapp-testing` skill) to open the page, collect `console` errors and failed network requests, and take a screenshot.
3. Read the screenshot. Confirm the page isn't blank and the main content is present. For JS-rendered pages, assert on specific elements that should exist.
4. Stop the server you started when done.

If Playwright isn't installed, say the render check was skipped instead of implying the page was verified.

## Report

Summarize as: errors (must fix), warnings (should fix), and what was not checked (e.g. render check skipped, external URLs not fetched). Don't auto-fix unless asked; list the fix for each error. Judge warnings in context: a single-page app may legitimately lack a `<h1>` in the static shell if JS adds it.

## Limits

This is not a full W3C validator: it doesn't check content-model rules (e.g. `<div>` inside `<p>`), attribute validity, or color contrast. For strict validation, suggest `npx html-validate` or the Nu validator, and for contrast, axe or Lighthouse.
