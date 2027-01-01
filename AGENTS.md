# AGENTS.md

This file provides guidance to code generation agents when working with code in this repository.

## Running

Static site with no build, lint, or test tooling. Open `index.html` in a browser (or serve the directory, e.g. `python3 -m http.server`).

## Architecture

Three files, no dependencies:

- `app.js` renders the current year (from `new Date()`) into `#calendar` as 12 `.month` cards, each with a 7-column grid. It adds `.weekend` and `.today` classes to day cells. It also sets the active theme on load and wires the theme toggle. All other DOM is generated here; `index.html` is a shell with the header and the toggle button.
- `style.css` holds all styling through CSS variables. Colors come only from variables defined in a `[data-theme="<name>"]` block.
- `index.html` sets the default theme with `data-theme` on `<html>` (`dark`); `app.js` replaces it with the saved theme on load.

## Theming

To add a theme, copy the `[data-theme="dark"]` block in `style.css`, rename it, and change the values. Keep the same variable names (`--bg`, `--card`, `--text`, `--muted`, `--border`, `--accent`, `--weekend`, `--today-bg`, `--today-text`). Do not hardcode colors in the rules below the theme blocks. Two themes exist, `dark` and `light`. The header button (`#theme-toggle`) switches between them in `app.js` and saves the choice to `localStorage` under `theme`; with nothing saved, the page loads in `dark`, the default set in `index.html`.

Weeks start on Sunday (`DOW` array and `getDay()` offset in `app.js`).

## Code Factory

- Dynamic coordinator: `/factory` (Lines 1–3 orchestration with bounded agentic loops and human approval gates)
- Quick verify: `./.factory/scripts/verify.sh --quick`
- Full verify (CI parity): `./.factory/scripts/verify.sh --full`
- Perf gate: `./.factory/scripts/perf-bench.sh`
- Policy & rubric: `.factory/factory.json`, `REVIEW.md`, and `.factory/checklists/`
- Critical paths requiring human spec sign-off: `.github/workflows/**`, `Dockerfile`, `nginx.conf.template`
- Holdout isolation: `.factory/holdout/` is strictly hidden from coding agents.
