---
name: okf-lint
description: Audit OKF v0.2 bundles for missing frontmatter, missing # Citations, index.md orphan drift, broken links, and expired stale_after dates.
---

# OKF Bundle Lint Protocol

1. Verify every `.md` file under `wiki/` declares `type` and `title` YAML frontmatter.
2. Verify every factual concept ends with `# Citations`.
3. Verify every concept under `wiki/` is registered in `index.md` and report expired `stale_after` dates.
