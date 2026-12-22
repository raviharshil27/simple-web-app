# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running

Static site with no build tooling. Open `index.html` in a browser (or serve the directory, e.g. `python3 -m http.server`). Run unit and lint checks with `node --check app.js && node --test app.test.js`.

## Architecture

Three runtime files, no dependencies:

- `app.js` renders the current year (from `new Date()`) into `#calendar` as 12 `.month` cards, each with a 7-column grid, and renders the accessible theme switcher into `#theme-switcher` with `localStorage` persistence (`calendar-theme`). It adds `.weekend` and `.today` classes to day cells. All DOM is generated here; `index.html` is just a shell.
- `style.css` holds all styling through CSS variables. Colors come only from variables defined in a `[data-theme="<name>"]` block (`dark`, `playstation`).
- `index.html` sets the default theme with `data-theme` on `<html>` (`dark`) and includes a tiny head script to apply any saved theme before first paint.

## Theming

To add a theme, copy a `[data-theme="..."]` block in `style.css`, rename it, change the values, and register it in `THEMES` in `app.js` (and the head FOUC-prevention check in `index.html`). Keep the same variable names (`--bg`, `--card`, `--text`, `--muted`, `--border`, `--accent`, `--weekend`, `--today-bg`, `--today-text`). Do not hardcode colors in the rules below the theme blocks.

Weeks start on Sunday (`DOW` array and `getDay()` offset in `app.js`).
