# REVIEW.md — simple-web-app

Review criteria enforced during Code Factory v2 Stage 5 (4-Lens Review Matrix) and standalone `factory-review`.

## Active Lenses
- `code`: ENABLED (always on)
- `security`: ENABLED (always on)
- `ux`: ENABLED (frontend detected)
- `ui`: ENABLED (frontend detected)

## Blocking Rules (`P0` / `P1`)
- Any change outside `02-spec.md` `allowed_paths`.
- Missing unit/regression tests for new behavior or bug fixes.
- Hardcoded secrets, unsafe dynamic SQL/HTML/shell execution, or missing auth checks.
- Test tampering (`.skip()`, `@pytest.mark.skip`, `t.Skip()`, or net assertion removals).

## Mandatory Human Escalation Triggers
- Changes touching critical paths: `.github/workflows/**`, `Dockerfile`, `nginx.conf.template`
- Schema migrations that are not expand/contract safe.
- Any unresolved `P0`/`P1` finding after 2 adjudicated rework rounds.
