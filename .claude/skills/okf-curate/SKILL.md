---
name: okf-curate
description: Distill completed task diffs, test logs, and review notes into OKF v0.2 wiki concept updates, ADRs, index.md entries, and append-only log.md entries.
---

# OKF Post-Task Curation

1. Read immutable run logs under `/okf/raw/runs/`.
2. Never overwrite or delete files under `raw/`.
3. Draft `wiki/` updates with `verified: false`, `generated: { by, at }`, and `# Citations`.
4. Register all new concepts in `index.md` and append a dated record to `log.md`.
