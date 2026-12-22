---
name: comprehensive-review
description: "Orchestrate comprehensive multi-dimensional code review using specialized review agents across architecture, security, performance, testing, and best practices"
argument-hint: "<target path or description> [--security-focus] [--performance-critical] [--strict-mode] [--framework react|spring|django|rails]"
---

# Comprehensive Code Review Orchestrator

## CRITICAL BEHAVIORAL RULES

You MUST follow these rules exactly. Violating any of them is a failure.

1. **Execute phases in order.** Do NOT skip ahead, reorder, or merge phases.
2. **Write output files.** Each phase MUST produce its output file in `.full-review/` before the next phase begins. Read from prior phase files -- do NOT rely on context window memory.
3. **Stop at checkpoints.** When you reach a `PHASE CHECKPOINT`, you MUST stop and wait for explicit user approval before continuing.
4. **Halt on failure.** If any step fails (agent error, missing files, access issues), STOP immediately. Present the error and ask the user how to proceed. Do NOT silently continue.
5. **Use only local agents.** All `subagent_type` references use agents bundled with this plugin or `general-purpose`. No cross-plugin dependencies.
6. **Never enter plan mode autonomously.** Do NOT enter plan mode. This command IS the plan -- execute it.

## Pre-flight Checks

Before starting, perform these checks:

### 1. Check for existing session

Check if `.full-review/state.json` exists:

- If it exists and `status` is `"in_progress"`: Read it, display the current phase, and ask the user whether to resume from where you left off or archive and start fresh.
- If it exists and `status` is `"complete"`: Ask whether to archive and start fresh.

### 2. Initialize state

Create `.full-review/` directory and `state.json`:

```json
{
  "target": "$ARGUMENTS",
  "status": "in_progress",
  "flags": {
    "security_focus": false,
    "performance_critical": false,
    "strict_mode": false,
    "framework": null
  },
  "current_step": 1,
  "current_phase": 1,
  "completed_steps": [],
  "files_created": [],
  "started_at": "ISO_TIMESTAMP",
  "last_updated": "ISO_TIMESTAMP"
}
```

Parse `$ARGUMENTS` for `--security-focus`, `--performance-critical`, `--strict-mode`, and `--framework` flags and update `flags` accordingly.

### 3. Identify review target

Determine what code to review from `$ARGUMENTS`:

- If a file/directory path is given, verify it exists.
- If a description is given (e.g., "recent changes", "authentication module"), identify the relevant files.
- List the files that will be reviewed and confirm scope.

**Output file:** `.full-review/00-scope.md`

```markdown
# Review Scope

## Target
[Description of what is being reviewed]

## Files
[List of files/directories included in the review]

## Flags
- Security Focus: [yes/no]
- Performance Critical: [yes/no]
- Strict Mode: [yes/no]
- Framework: [name or auto-detected]

## Review Phases
1. Code Quality & Architecture
2. Security & Performance
3. Testing & Documentation
4. Best Practices & Standards
5. Consolidated Report
```

Update `state.json`: add `"00-scope.md"` to `files_created`, add step `0` to `completed_steps`.

---

## Phase 1: Code Quality & Architecture Review (Steps 1A-1B)

Run both specialist agents in parallel:

### Step 1A: Code Quality Analysis (`comprehensive-review-code-reviewer`)
Analyze:
1. **Code complexity**: Cyclomatic complexity, cognitive complexity, deeply nested logic
2. **Maintainability**: Naming conventions, function/method length, class cohesion
3. **Code duplication**: Copy-pasted logic, missed abstraction opportunities
4. **Clean Code principles**: SOLID violations, code smells, anti-patterns
5. **Technical debt**: Areas increasingly costly to change
6. **Error handling**: Missing error handling, swallowed exceptions, unclear error messages

### Step 1B: Architecture & Design Review (`comprehensive-review-architect-review`)
Evaluate:
1. **Component boundaries**: Separation of concerns, module cohesion
2. **Dependency management**: Circular dependencies, coupling, dependency direction
3. **API design**: Endpoint design, request/response schemas, error contracts, versioning
4. **Data model**: Schema design, relationships, data access patterns
5. **Design patterns**: Appropriate patterns, missing abstractions, over-engineering
6. **Architectural consistency**: Alignment with repository patterns

Consolidate into `.full-review/01-quality-architecture.md` with a `Critical Issues for Phase 2 Context` section. Update `state.json` (`current_step: 2`, `current_phase: 2`, add `1A`, `1B`).

---

## Phase 2: Security & Performance Review (Steps 2A-2B)

Read `.full-review/01-quality-architecture.md` for context. Run both reviews in parallel:

### Step 2A: Security Vulnerability Assessment (`comprehensive-review-security-auditor`)
Analyze:
1. **OWASP Top 10**: Injection, broken auth, sensitive data exposure, XXE, broken access control, misconfig, XSS, insecure deserialization, vulnerable components, insufficient logging
2. **Input validation**: Missing sanitization, unvalidated redirects, path traversal
3. **Authentication/authorization**: Flawed auth logic, privilege escalation, session management
4. **Cryptographic issues**: Weak algorithms, hardcoded secrets, improper key management
5. **Dependency vulnerabilities**: Known CVEs, outdated packages
6. **Configuration security**: Debug mode, verbose errors, permissive CORS, missing security headers

### Step 2B: Performance & Scalability Analysis (`general-purpose`)
Analyze:
1. **Database performance**: N+1 queries, missing indexes, unoptimized queries, connection pools
2. **Memory management**: Leaks, unbounded collections, large allocations
3. **Caching opportunities**: Missing caching, stale cache risks, invalidation
4. **I/O bottlenecks**: Blocking calls, missing pagination, large payloads
5. **Concurrency issues**: Race conditions, deadlocks, thread safety
6. **Frontend performance**: Bundle size, render performance, unnecessary re-renders, lazy loading
7. **Scalability concerns**: Horizontal scaling barriers, stateful components, SPOFs

Consolidate into `.full-review/02-security-performance.md` with a `Critical Issues for Phase 3 Context` section. Update `state.json` (`current_step: "checkpoint-1"`, add `2A`, `2B`).

---

## PHASE CHECKPOINT 1 -- User Approval Required

Summarize Phase 1 & Phase 2 findings (Critical/High/Medium/Low counts) referencing:
- `.full-review/01-quality-architecture.md`
- `.full-review/02-security-performance.md`

Wait for explicit approval:
1. **Continue** -- proceed to Testing & Documentation review
2. **Fix critical issues first** -- address findings before continuing
3. **Pause** -- save progress and stop here

If `--strict-mode` is set and Critical findings exist, recommend option 2.

---

## Phase 3: Testing & Documentation Review (Steps 3A-3B)

Read `.full-review/01-quality-architecture.md` and `.full-review/02-security-performance.md`. Run both in parallel:

- **Step 3A — Test Coverage & Quality Analysis (`general-purpose`)**: coverage gaps, behavior vs implementation tests, test pyramid, edge cases, maintainability, security/performance test gaps.
- **Step 3B — Documentation & API Review (`general-purpose`)**: inline docs, API schemas/examples, ADRs/diagrams, README completeness, accuracy vs implementation, changelog/migration guides.

Consolidate into `.full-review/03-testing-documentation.md`. Update `state.json` (`current_step: 4`, `current_phase: 4`, add `3A`, `3B`).

---

## Phase 4: Best Practices & Standards (Steps 4A-4B)

Read all previous `.full-review/*.md` files. Run both in parallel:

- **Step 4A — Framework & Language Best Practices (`general-purpose`)**: language idioms, framework patterns, deprecated APIs, modernization opportunities, dependency hygiene, build config.
- **Step 4B — CI/CD & DevOps Practices Review (`general-purpose`)**: CI/CD pipelines, deployment/rollback strategy, IaC, observability/logging/metrics, incident response, environment parity and secret management.

Consolidate into `.full-review/04-best-practices.md`. Update `state.json` (`current_step: 5`, `current_phase: 5`, add `4A`, `4B`).

---

## Phase 5: Consolidated Report (Step 5)

Read all `.full-review/*.md` files and write `.full-review/05-final-report.md` containing:
- Review Target
- Executive Summary (2-3 sentences)
- Findings by Priority: **Critical (P0)**, **High (P1)**, **Medium (P2)**, **Low (P3)**
- Findings by Category across all 8 dimensions
- Recommended Action Plan (ordered, grouped, relative effort)
- Review Metadata (date, phases completed, active flags)

Update `state.json`: set `status` to `"complete"` and `last_updated`.
