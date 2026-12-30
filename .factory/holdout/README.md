# Holdout Scenario Suite (Hidden from Coding Agents)

Place behavioral acceptance scripts (`*.sh` or `test_*.py`) here.
During `factory-builder` and `factory-ci-healer` turns, `PreToolUse` hard-denies
all reads, edits, and command access to `.factory/holdout/`.
`PRE_REVIEW_GATE` and `PRE_PR_GATE` run these checks from the host and surface
only sanitized behavioral symptoms on failure.
