---
name: deploy-health-analyzer
description: >-
  Read-only deployment health analyzer for Google Cloud Run services and
  generic HTTP/HTTPS web apps. Use whenever the user asks to validate, inspect,
  or analyze a live deployment, production or staging logs, Cloud Run revisions,
  traffic splits, Cloud Monitoring golden signals, SLIs/SLOs/SLAs, error-budget
  burn rates, canary vs. baseline health, HTTP asset probes, or
  Playwright/headless-Chrome smoke checks — standalone outside Code Factory.
---

# Deploy Health Analyzer

Standalone, **read-only** observability tool for validating live deployments across:
1. **Serving layer (Cloud Run):** active revisions, traffic splits, readiness conditions, Cloud Logging errors, Cloud Monitoring golden signals, and SLO burn rates.
2. **Client/edge layer (Generic HTTP + Browser):** HTTP status, latency, headers, auto-discovered local CSS/JS assets, rendered DOM assertions, and console/network errors via Playwright (with headless Chrome fallback).

Works anywhere with zero dependency on Code Factory or `.factory/`. When run inside a Code Factory repo, it can optionally read defaults (`--from-factory`) and emit JSON compatible with `rollout-controller.sh --check-slo` and `monitor-watcher.sh --events-file`.

## Safety Invariants

- **Strictly read-only:** Never deploy, shift traffic, roll back, or mutate cloud resources.
- **No secret leakage:** Never print, log, or write GCP access tokens or credential file contents.
- **Honest blind spots:** Always report **What was not checked** (skipped Cloud Run, low sample size, headless Chrome without console-error capture, missing client RUM/Sentry).

## Prerequisites

- **Generic HTTP/Browser mode:** Python 3.9+ (stdlib only). Optional Playwright or Chrome/Chromium for rendered DOM checks.
- **Cloud Run mode:** `gcloud` CLI authenticated non-interactively (connected OAuth token env/file, ADC, or existing `~/.config/gcloud` credentials).

## Usage

Run [analyze_deploy.py](./scripts/analyze_deploy.py) directly:

### 1. Generic HTTP + Browser Mode (no GCP required)

Works on any URL (GitHub Pages, Cloud Run URL, staging, or local preview server):

```bash
python3 .agents/skills/deploy-health-analyzer/scripts/analyze_deploy.py \
  --url https://example.com \
  --expect-selector "section.month=12" \
  --expect-selector ".day.today=1" \
  --expect-selector "#theme-toggle=1"
```

### 2. Full Cloud Run + HTTP + Browser Mode

Inspects revision traffic splits, Cloud Logging errors, Cloud Monitoring golden signals (5xx, 4xx, p50/p95/p99, instance counts), 28-day error-budget burn rate, and probes the live service URL (auto-resolved from Cloud Run if `--url` is omitted):

```bash
python3 .agents/skills/deploy-health-analyzer/scripts/analyze_deploy.py \
  --service year-calendar \
  --region us-west1 \
  --project <PROJECT_ID> \
  --window 15m \
  --expect-selector "section.month=12" \
  --expect-selector ".day.today=1"
```

To compare specific revisions explicitly, pass `--canary-rev <rev> --baseline-rev <rev>`. Otherwise, revisions are inferred from `status.traffic` when 2+ revisions receive traffic.

### 3. Code Factory Integration (optional)

Reuse defaults from `.factory/factory.json` and export factory-compatible artifacts:

```bash
python3 .agents/skills/deploy-health-analyzer/scripts/analyze_deploy.py \
  --from-factory \
  --project <PROJECT_ID> \
  --window 15m \
  --slo-metrics-out /tmp/m.json \
  --monitor-events-out /tmp/events.json \
  --fail-on breaching
```

Feed those directly into Code Factory:
- `./.factory/scripts/rollout-controller.sh --check-slo --release <ver> --metrics /tmp/m.json`
- `monitor-watcher.sh --repo . --release <ver> --events-file /tmp/events.json --dry-run`

## Interpreting the Report

| Verdict | Meaning |
| :--- | :--- |
| `HEALTHY` | All executed checks passed within SLO and canary ceilings. |
| `DEGRADED` | Non-critical warning (e.g., slow burn 6×–14.4×, 4xx spike > 5%, non-ready warning condition, or unexpected error logs). |
| `BREACHING` | Hard failure (5xx delta breach, p99 ratio breach, fast burn ≥ 14.4×, Cloud Run `Ready=False`, HTTP 5xx/probe error, missing asset, or browser console/DOM failure). |
| `INCOMPLETE` | No live check succeeded (e.g., unauthenticated Cloud Run and no `--url` probed). |

When reporting results to the user:
1. Lead with the **Verdict** and any **BREACHING** / **DEGRADED** findings.
2. Call out **low-traffic warnings** (when request count `< --min-samples`, default `20`).
3. Include **What was not checked** verbatim so blind spots stay explicit.
4. Keep exit code `0` for ad-hoc analysis (default `--fail-on none`); use `--fail-on breaching` only for CI/CD gates.

## References

- See [slo-guide.md](./references/slo-guide.md) for SLI/SLO/SLA definitions, Cloud Monitoring metrics, burn-rate math, and JSON output schemas.
