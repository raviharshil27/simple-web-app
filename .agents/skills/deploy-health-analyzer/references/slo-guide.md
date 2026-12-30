# SLI / SLO / SLA & Output Schema Reference

## Golden Signals on Cloud Run

| Signal | Cloud Monitoring Metric | Grouping | Purpose |
| :--- | :--- | :--- | :--- |
| Errors | `run.googleapis.com/request_count` | `revision_name`, `response_code_class` | Availability, 5xx %, 4xx % |
| Latency | `run.googleapis.com/request_latencies` | `revision_name` | Distribution histogram (p50 / p95 / p99) |
| Traffic | `run.googleapis.com/request_count` | `revision_name` | Sample-size gate (`--min-samples`) |
| Saturation | `run.googleapis.com/container/instance_count` | `revision_name`, `state` | Peak active and idle instances |

### Default Cloud Logging Filter

```text
resource.type="cloud_run_revision"
AND resource.labels.service_name="<SERVICE>"
AND resource.labels.location="<REGION>"
AND (httpRequest.status>=400 OR severity>=ERROR)
```

Scoped with `--freshness=<window_sec>s --limit=100 --format=json --quiet`.

## Default SLO Targets & Burn Rates

| Metric | Default Flag | Default Value | Breach Level |
| :--- | :--- | :--- | :--- |
| Availability SLO (28d) | `--availability-slo` | `99.9%` | `BREACHING` if below SLO with ≥ `--min-samples` |
| Latency p99 SLO | `--p99-slo-ms` | `300.0 ms` | `BREACHING` if above ceiling with ≥ `--min-samples` |
| Canary Δ5xx ceiling | `--max-5xx-delta-pct` | `+0.25%` | `BREACHING` when canary 5xx % − baseline 5xx % > `0.25` |
| Canary p99 ratio ceiling | `--max-p99-ratio` | `1.15×` | `BREACHING` when canary p99 / baseline p99 > `1.15` |
| Fast burn rate | *(derived)* | `≥ 14.4×` | `BREACHING` (~2% of 28d budget consumed per hour) |
| Slow burn rate | *(derived)* | `≥ 6.0×` | `DEGRADED` (~5% of 28d budget consumed per 6h) |
| 4xx spike warning | *(built-in)* | `> 5.0%` | `DEGRADED` when ≥ `--min-samples` |

### Burn-Rate Formula

$$\text{errorBudgetPct} = 100 - \text{availabilitySloPct}$$

$$\text{burnRate} = \frac{100 - \text{availabilityPct}}{\text{errorBudgetPct}}$$

For a `99.9%` SLO, the error budget is `0.1%`. A `1.44%` error rate yields a `14.4×` burn rate (exhausting the 28-day budget in ~1.9 days).

### SLO vs. SLA Framing

Keep internal **SLOs** stricter than external **SLAs** (e.g., operate to a `99.9%` SLO when promising a `99.5%` SLA) so burn-rate alerts trigger before customer-facing commitments are at risk.

### Low-Traffic Caveat

When a canary or low-traffic service serves fewer than `--min-samples` requests (default `20`), `0%` errors does not prove health. Pair Cloud Monitoring checks with live synthetic HTTP and browser probes (`--url` + `--expect-selector`).

## JSON Output Schemas

### 1. `--slo-metrics-out <path>` (`rollout-controller.sh --check-slo --metrics`)

```json
{
  "canary5xxPct": 0.02,
  "baseline5xxPct": 0.01,
  "canaryP99Ms": 42.0,
  "baselineP99Ms": 39.0,
  "metadata": {
    "service": "year-calendar",
    "region": "us-west1",
    "project": "my-project",
    "window": "15m",
    "canaryRevision": "year-calendar-00002-abc",
    "baselineRevision": "year-calendar-00001-xyz",
    "generatedAt": "2026-12-30T17:00:00Z",
    "lowTraffic": false,
    "verdict": "HEALTHY"
  }
}
```

### 2. `--monitor-events-out <path>` (`monitor-watcher.sh --events-file`)

```json
{
  "events": [
    {
      "provider": "cloud-monitoring",
      "title": "5xx delta +0.50% exceeds ceiling +0.25%",
      "file": "year-calendar",
      "fingerprint": "deploy-health:abc123def456",
      "severity": "error",
      "details": {}
    }
  ]
}
```

### 3. `--json-out <path>` (Full Report)

Contains `generatedAt`, `verdict`, `target`, `window`, `thresholds`, `cloudRun`, `logs`, `metrics`, `http`, `browser`, `evaluation` (`sloComparison`, `burnRate`, `findings`, `warnings`, `notChecked`).
