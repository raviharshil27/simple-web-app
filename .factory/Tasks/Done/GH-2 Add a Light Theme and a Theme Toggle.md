# GH-2 Add a Light Theme and a Theme Toggle

**Status:** Done · **Story:** [[GH-1 Theming and Appearance]] · **Created:** 2026-12-23 · **Updated:** 2026-12-23 · **Order:** 10 · **Ticket:** GH-2 · **PR:** https://github.sie.sony.com/hshah/simple-web-app/pull/3

---

Add a `[data-theme="light"]` block to `style.css`. It uses the same variable names as the dark block (`--bg`, `--card`, `--text`, `--muted`, `--border`, `--accent`, `--weekend`, `--today-bg`, `--today-text`), with no hardcoded colors in the rules. Add a toggle button to the header in `index.html`. Its handler in `app.js` switches `data-theme` on `<html>` between `dark` and `light` and saves the choice to `localStorage`. On load, the page applies the saved theme before it renders the calendar, falling back to `dark`. Update the Theming section of the repo's `CLAUDE.md`, which currently says there is no theme switcher.

Done = Serving the site locally and clicking the toggle switches every card, day cell, weekend and today highlight between dark and light. After a reload, the last choice is still applied. With empty `localStorage`, the page loads in dark.

## Context

- Who asked: hshah, in a Claude Code session, 2026-12-23.
- Request, word for word: "draft a ticket for a light theme plus a theme toggle"
- Open questions:
  1. Should a first visit follow the OS setting (`prefers-color-scheme`) instead of defaulting to dark? The draft defaults to dark.
  2. Should the toggle be a text button ("Light" / "Dark") or an icon (☀/☾)? Left to the worker.

## Outcome

The calendar now has a light theme and a header button that switches between light and dark. PR #3 is open for review: https://github.sie.sony.com/hshah/simple-web-app/pull/3

- `style.css` has a `[data-theme="light"]` block with the same nine variables as the dark block. The toggle button is styled only with theme variables.
- `app.js` applies the theme saved in `localStorage` (`theme`) on load, or dark when nothing is saved. Each click switches the theme and saves it. The button label names the theme it switches to.
- The repo's `CLAUDE.md` Theming section now describes the toggle.

How it was tested: the repo has no test or lint commands. I served the branch on the local stack and drove it in headless Chromium with Playwright:
- With empty `localStorage` the page loaded in dark.
- A click switched the body, cards, weekend days and the today cell to light.
- The choice survived a reload, and so did switching back to dark.
- The page threw no errors.
Dark and light screenshots are attached to the PR. The PR has no CI checks; the only workflow is the Pages deploy, which runs on main.

Open questions from the ticket: a first visit defaults to dark, not the OS setting, and the toggle is a text button. No follow-up tasks filed.

## Notes

- Merged 2026-12-23 (PR #3, merge commit f01ce84).

- 2026-12-23: PR review ([[2026-12-23 GH-2 PR 3]]) found a blank page when browser storage is blocked (high) and an out-of-date `CLAUDE.md` passage (low). Both fixed on the PR branch in 4070506 and retested on the local stack with storage working and blocked.

## Related

- Ticket: https://github.sie.sony.com/hshah/simple-web-app/issues/2
- Requested by hshah in a Claude Code session, 2026-12-23
