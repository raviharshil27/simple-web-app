# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running

Static site with no build, lint, or test tooling. Open `index.html` in a browser (or serve the directory, e.g. `python3 -m http.server`).

## Architecture

Three files, no dependencies:

- `app.js` renders the current year (from `new Date()`) into `#calendar` as 12 `.month` cards, each with a 7-column grid. It adds `.weekend` and `.today` classes to day cells. All DOM is generated here; `index.html` is just a shell.
- `style.css` holds all styling through CSS variables. Colors come only from variables defined in a `[data-theme="<name>"]` block.
- `index.html` sets the active theme with `data-theme` on `<html>` (currently `dark`).

## Theming

To add a theme, copy the `[data-theme="dark"]` block in `style.css`, rename it, and change the values. Keep the same variable names (`--bg`, `--card`, `--text`, `--muted`, `--border`, `--accent`, `--weekend`, `--today-bg`, `--today-text`). Do not hardcode colors in the rules below the theme blocks. Two themes exist, `dark` and `light`. The header button (`#theme-toggle`) switches between them in `app.js` and saves the choice to `localStorage` under `theme`; with nothing saved, the page loads in `dark`, the default set in `index.html`.

Weeks start on Sunday (`DOW` array and `getDay()` offset in `app.js`).
