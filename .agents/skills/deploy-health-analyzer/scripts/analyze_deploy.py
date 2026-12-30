#!/usr/bin/env python3
"""Read-only deployment health analyzer for Google Cloud Run and generic HTTP/Browser targets.

Stdlib-only (Python 3.9+), zero hard dependency on Code Factory / `.factory/`.
Optionally reads `.factory/factory.json` defaults (`--from-factory`) and writes
Code Factory-compatible `--slo-metrics-out` and `--monitor-events-out` payloads.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_window_seconds(window_str: str) -> int:
    """Parse durations like '300s', '15m', '1h', '6h', '24h', '7d' into seconds."""
    text = (window_str or "").strip().lower()
    m = re.fullmatch(r"(\d+)\s*([smhd])", text)
    if not m:
        raise ValueError(f"Invalid window '{window_str}'. Expected e.g. 300s, 15m, 1h, 24h, 7d.")
    val = int(m.group(1))
    unit = m.group(2)
    if val <= 0:
        raise ValueError(f"Window duration must be positive: '{window_str}'.")
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return val * mult


def load_factory_defaults(repo_or_file: Optional[str]) -> Dict[str, Any]:
    """Read optional defaults from `.factory/factory.json` without failing if absent."""
    if not repo_or_file:
        return {}
    p = Path(repo_or_file)
    cfg_path = p if p.is_file() else (p / ".factory" / "factory.json")
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    cd_cfg = data.get("delivery", {}).get("cdAndRollout", {}) if isinstance(data, dict) else {}
    slo_cfg = cd_cfg.get("sloKillSwitch", {}) if isinstance(cd_cfg, dict) else {}
    return {
        "source": str(cfg_path),
        "service": cd_cfg.get("serviceName") or None,
        "region": cd_cfg.get("region") or None,
        "url": cd_cfg.get("stagingUrl") or None,
        "max5xxDeltaPct": slo_cfg.get("max5xxDeltaPct"),
        "maxP99Ratio": slo_cfg.get("maxP99RatioVsBaseline"),
    }


def detect_gcp_auth_mode() -> str:
    """Return GCP auth mode without reading or exposing secret values."""
    if os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN"):
        return "access_token_env"
    token_file = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN_FILE", "")
    if token_file and Path(token_file).is_file() and Path(token_file).stat().st_size > 0:
        return "access_token_file"
    gac = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    if gac and Path(gac).is_file():
        return "service_account_file"
    return "gcloud_default"


def uses_access_token_quota_header(auth_mode: str) -> bool:
    """Only send --billing-project / X-Goog-User-Project for access-token auth."""
    return auth_mode in ("access_token_env", "access_token_file")


def get_gcp_access_token(auth_mode: str) -> Optional[str]:
    """Obtain an access token for Cloud Monitoring REST calls (never log or emit it)."""
    if auth_mode == "access_token_env":
        tok = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN", "").strip()
        return tok or None
    if auth_mode == "access_token_file":
        tf = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN_FILE", "")
        if tf and Path(tf).is_file():
            try:
                tok = Path(tf).read_text(encoding="utf-8").strip()
                return tok or None
            except Exception:
                return None
        return None
    if not shutil.which("gcloud"):
        return None
    env = os.environ.copy()
    if auth_mode == "service_account_file":
        env["CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE"] = env.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    try:
        res = subprocess.run(
            ["gcloud", "auth", "print-access-token", "--quiet"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
            env=env,
        )
        if res.returncode == 0:
            tok = res.stdout.strip()
            return tok or None
    except Exception:
        pass
    return None


def _redact_secret(text: str, token: Optional[str]) -> str:
    if not text:
        return ""
    out = text
    if token and len(token) >= 8:
        out = out.replace(token, "[REDACTED]")
    out = re.sub(r"ya29\.[0-9A-Za-z\-_.]+", "[REDACTED]", out)
    out = re.sub(r"Bearer\s+[0-9A-Za-z\-_.]+", "Bearer [REDACTED]", out, flags=re.IGNORECASE)
    return out


def _gcloud_env(auth_mode: str) -> Dict[str, str]:
    env = os.environ.copy()
    if auth_mode == "service_account_file":
        env["CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE"] = env.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    return env


def resolve_gcp_project(explicit_project: Optional[str], auth_mode: str) -> Optional[str]:
    if explicit_project:
        return explicit_project.strip()
    env_proj = os.environ.get("CLOUDSDK_CORE_PROJECT", "").strip()
    if env_proj:
        return env_proj
    if not shutil.which("gcloud"):
        return None
    try:
        res = subprocess.run(
            ["gcloud", "config", "get-value", "project", "--quiet"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env=_gcloud_env(auth_mode),
        )
        val = res.stdout.strip()
        if res.returncode == 0 and val and val != "(unset)":
            return val
    except Exception:
        pass
    return None


def infer_revisions_from_traffic(
    traffic: Sequence[Dict[str, Any]],
    latest_ready: Optional[str],
    explicit_canary: Optional[str] = None,
    explicit_baseline: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Infer (canary_rev, baseline_rev) from Cloud Run traffic entries."""
    if explicit_canary or explicit_baseline:
        return explicit_canary, explicit_baseline

    active: List[Dict[str, Any]] = []
    for entry in traffic:
        pct = int(entry.get("percent") or 0)
        rev = entry.get("revisionName") or (latest_ready if entry.get("latestRevision") else None)
        if rev and pct > 0:
            active.append({"revision": rev, "percent": pct, "tag": entry.get("tag") or ""})

    if len(active) >= 2:
        # Prefer explicit "canary" tag if present, otherwise lower traffic percentage.
        tagged_canary = [a for a in active if "canary" in a["tag"].lower()]
        if tagged_canary:
            canary = tagged_canary[0]["revision"]
            others = sorted([a for a in active if a["revision"] != canary], key=lambda x: x["percent"], reverse=True)
            baseline = others[0]["revision"] if others else None
            return canary, baseline
        ordered = sorted(active, key=lambda x: x["percent"])
        return ordered[0]["revision"], ordered[-1]["revision"]

    if len(active) == 1:
        return active[0]["revision"], None
    return latest_ready, None


def parse_cloud_run_service_doc(
    doc: Dict[str, Any],
    explicit_canary: Optional[str] = None,
    explicit_baseline: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract normalized revision, traffic, readiness, and URL info from Cloud Run describe JSON."""
    status = doc.get("status") if isinstance(doc.get("status"), dict) else {}
    conditions_raw = status.get("conditions") if isinstance(status.get("conditions"), list) else []
    conditions = [
        {
            "type": c.get("type", ""),
            "status": c.get("status", ""),
            "reason": c.get("reason") or "",
            "message": c.get("message") or "",
        }
        for c in conditions_raw
        if isinstance(c, dict)
    ]
    traffic_raw = status.get("traffic") if isinstance(status.get("traffic"), list) else []
    latest_ready = status.get("latestReadyRevisionName") or None
    traffic = []
    for t in traffic_raw:
        if not isinstance(t, dict):
            continue
        rev = t.get("revisionName") or (latest_ready if t.get("latestRevision") else None)
        traffic.append(
            {
                "revisionName": rev,
                "percent": int(t.get("percent") or 0),
                "tag": t.get("tag") or "",
                "latestRevision": bool(t.get("latestRevision")),
                "url": t.get("url") or None,
            }
        )
    canary_rev, baseline_rev = infer_revisions_from_traffic(traffic, latest_ready, explicit_canary, explicit_baseline)
    return {
        "status": "ok",
        "url": status.get("url") or None,
        "latestReadyRevisionName": latest_ready,
        "latestCreatedRevisionName": status.get("latestCreatedRevisionName") or None,
        "conditions": conditions,
        "traffic": traffic,
        "canaryRevision": canary_rev,
        "baselineRevision": baseline_rev,
    }


def inspect_cloud_run_service(
    project: str,
    region: str,
    service: str,
    auth_mode: str,
    billing_project: Optional[str],
    explicit_canary: Optional[str] = None,
    explicit_baseline: Optional[str] = None,
) -> Dict[str, Any]:
    if not shutil.which("gcloud"):
        return {"status": "skipped", "reason": "gcloud CLI not found in PATH"}
    cmd = [
        "gcloud",
        "run",
        "services",
        "describe",
        service,
        f"--region={region}",
        f"--project={project}",
        "--format=json",
        "--quiet",
    ]
    if billing_project:
        cmd.append(f"--billing-project={billing_project}")
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=25,
            env=_gcloud_env(auth_mode),
        )
    except Exception as exc:
        return {"status": "error", "error": _redact_secret(str(exc), None)[:300]}
    if res.returncode != 0:
        err = _redact_secret((res.stderr or res.stdout or "gcloud run services describe failed").strip(), None)
        return {"status": "error", "error": err[:300]}
    try:
        doc = json.loads(res.stdout)
    except Exception as exc:
        return {"status": "error", "error": f"Invalid JSON from gcloud: {exc}"}
    return parse_cloud_run_service_doc(doc, explicit_canary, explicit_baseline)


def _normalize_log_message(text: str) -> str:
    msg = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    msg = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "<uuid>", msg, flags=re.I)
    msg = re.sub(r"\b\d{4,}\b", "<num>", msg)
    return msg[:140]


def summarize_cloud_run_logs(entries: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Group Cloud Logging entries into 5xx, 4xx, error-severity counts and top samples."""
    count_5xx = 0
    count_4xx = 0
    count_error_sev = 0
    groups: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        labels = (entry.get("resource") or {}).get("labels") or {}
        rev = str(labels.get("revision_name") or "unknown")
        http_req = entry.get("httpRequest") if isinstance(entry.get("httpRequest"), dict) else {}
        http_status = http_req.get("status")
        severity = str(entry.get("severity") or "DEFAULT").upper()

        req_path = ""
        if http_req.get("requestUrl"):
            parsed = urllib.parse.urlparse(str(http_req["requestUrl"]))
            req_path = parsed.path or "/"

        raw_msg = (
            entry.get("textPayload")
            or (entry.get("jsonPayload") or {}).get("message")
            or (entry.get("jsonPayload") or {}).get("error")
            or ""
        )
        if not raw_msg and req_path:
            raw_msg = f"{http_req.get('requestMethod', 'HTTP')} {req_path}"
        norm_msg = _normalize_log_message(str(raw_msg)) or f"{severity} entry"

        is_5xx = isinstance(http_status, int) and 500 <= http_status <= 599
        is_4xx = isinstance(http_status, int) and 400 <= http_status <= 499
        is_err_sev = severity in ("ERROR", "CRITICAL", "ALERT", "EMERGENCY")

        if is_5xx:
            count_5xx += 1
            kind = f"HTTP {http_status}"
        elif is_4xx:
            count_4xx += 1
            kind = f"HTTP {http_status}"
        else:
            kind = severity

        if is_err_sev:
            count_error_sev += 1

        key = (rev, kind, norm_msg)
        if key not in groups:
            groups[key] = {
                "revision": rev,
                "kind": kind,
                "message": norm_msg,
                "severity": severity,
                "count": 0,
                "sampleTimestamp": entry.get("timestamp") or None,
            }
        groups[key]["count"] += 1

    top_groups = sorted(groups.values(), key=lambda g: g["count"], reverse=True)[:10]
    return {
        "status": "ok",
        "totalEntries": len(entries),
        "count5xx": count_5xx,
        "count4xx": count_4xx,
        "countErrorSeverity": count_error_sev,
        "topGroups": top_groups,
    }


def fetch_cloud_run_logs(
    project: str,
    region: str,
    service: str,
    revisions: Sequence[str],
    window_sec: int,
    auth_mode: str,
    billing_project: Optional[str],
) -> Dict[str, Any]:
    if not shutil.which("gcloud"):
        return {"status": "skipped", "reason": "gcloud CLI not found in PATH"}
    clauses = [
        'resource.type="cloud_run_revision"',
        f'resource.labels.service_name="{service}"',
        f'resource.labels.location="{region}"',
        "(httpRequest.status>=400 OR severity>=ERROR)",
    ]
    clean_revs = [r for r in revisions if r]
    if clean_revs:
        rev_filter = " OR ".join(f'resource.labels.revision_name="{r}"' for r in clean_revs)
        clauses.append(f"({rev_filter})")
    log_filter = " AND ".join(clauses)

    cmd = [
        "gcloud",
        "logging",
        "read",
        log_filter,
        f"--project={project}",
        f"--freshness={window_sec}s",
        "--limit=100",
        "--format=json",
        "--quiet",
    ]
    if billing_project:
        cmd.append(f"--billing-project={billing_project}")
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            env=_gcloud_env(auth_mode),
        )
    except Exception as exc:
        return {"status": "error", "error": _redact_secret(str(exc), None)[:300]}
    if res.returncode != 0:
        err = _redact_secret((res.stderr or res.stdout or "gcloud logging read failed").strip(), None)
        return {"status": "error", "error": err[:300]}
    try:
        entries = json.loads(res.stdout) if res.stdout.strip() else []
    except Exception as exc:
        return {"status": "error", "error": f"Invalid JSON from gcloud logging: {exc}"}
    result = summarize_cloud_run_logs(entries if isinstance(entries, list) else [])
    result["filter"] = log_filter
    return result


def _bucket_bounds(bucket_options: Dict[str, Any], num_counts: int) -> List[Tuple[float, float]]:
    """Build (low, high) boundaries for Cloud Monitoring distribution buckets."""
    if "exponentialBuckets" in bucket_options:
        eb = bucket_options["exponentialBuckets"]
        n = int(eb.get("numFiniteBuckets") or 0)
        growth = float(eb.get("growthFactor") or 2.0)
        scale = float(eb.get("scale") or 1.0)
        bounds: List[Tuple[float, float]] = [(0.0, scale)]
        for i in range(n):
            lo = scale * (growth ** i)
            hi = scale * (growth ** (i + 1))
            bounds.append((lo, hi))
        if bounds:
            last_hi = bounds[-1][1]
            bounds.append((last_hi, last_hi * growth))
        else:
            bounds.append((0.0, 1.0))
        return bounds

    if "linearBuckets" in bucket_options:
        lb = bucket_options["linearBuckets"]
        n = int(lb.get("numFiniteBuckets") or 0)
        width = float(lb.get("width") or 1.0)
        offset = float(lb.get("offset") or 0.0)
        bounds = [(min(0.0, offset), offset)]
        for i in range(n):
            lo = offset + i * width
            hi = lo + width
            bounds.append((lo, hi))
        last_hi = offset + n * width
        bounds.append((last_hi, last_hi + width))
        return bounds

    if "explicitBuckets" in bucket_options:
        raw = [float(b) for b in (bucket_options["explicitBuckets"].get("bounds") or [])]
        if not raw:
            return [(0.0, 1.0)] * max(1, num_counts)
        bounds = [(0.0, raw[0])]
        for i in range(len(raw) - 1):
            bounds.append((raw[i], raw[i + 1]))
        width = (raw[-1] - raw[-2]) if len(raw) >= 2 else max(raw[-1], 1.0)
        bounds.append((raw[-1], raw[-1] + width))
        return bounds

    return []


def estimate_histogram_percentile(
    bucket_options: Dict[str, Any],
    bucket_counts: Sequence[Any],
    percentile: float,
) -> Optional[float]:
    """Estimate percentile (0-100) from a Cloud Monitoring distribution via linear interpolation."""
    if not bucket_options or not bucket_counts:
        return None
    counts = [float(c) for c in bucket_counts]
    total = sum(counts)
    if total <= 0:
        return None
    bounds = _bucket_bounds(bucket_options, len(counts))
    if not bounds:
        return None
    while len(bounds) < len(counts):
        lo = bounds[-1][1]
        bounds.append((lo, lo + max(1.0, bounds[-1][1] - bounds[-1][0])))

    p = max(0.0, min(100.0, float(percentile))) / 100.0
    target = total * p
    cumulative = 0.0
    for count, (lo, hi) in zip(counts, bounds):
        if count <= 0:
            continue
        if cumulative + count >= target:
            frac = (target - cumulative) / count
            return round(lo + frac * (hi - lo), 2)
        cumulative += count
    return round(bounds[min(len(counts), len(bounds)) - 1][1], 2)


def _monitoring_get(
    url: str,
    token: str,
    billing_project: Optional[str],
    timeout: int = 20,
) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if billing_project:
        headers["X-Goog-User-Project"] = billing_project
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _query_time_series(
    project: str,
    monitoring_filter: str,
    start_iso: str,
    end_iso: str,
    token: str,
    billing_project: Optional[str],
) -> List[Dict[str, Any]]:
    params = urllib.parse.urlencode(
        {
            "filter": monitoring_filter,
            "interval.startTime": start_iso,
            "interval.endTime": end_iso,
            "view": "FULL",
        }
    )
    url = f"https://monitoring.googleapis.com/v3/projects/{urllib.parse.quote(project)}/timeSeries?{params}"
    data = _monitoring_get(url, token, billing_project)
    return data.get("timeSeries", []) if isinstance(data, dict) else []


def _point_numeric(val_obj: Dict[str, Any]) -> float:
    if "int64Value" in val_obj:
        return float(val_obj["int64Value"])
    if "doubleValue" in val_obj:
        return float(val_obj["doubleValue"])
    return 0.0


def parse_cloud_run_time_series(
    req_series: Sequence[Dict[str, Any]],
    lat_series: Sequence[Dict[str, Any]],
    inst_series: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate Cloud Monitoring timeSeries payloads into per-revision golden signals."""
    revs: Dict[str, Dict[str, Any]] = {}

    def ensure_rev(rev_name: str) -> Dict[str, Any]:
        if rev_name not in revs:
            revs[rev_name] = {
                "totalRequests": 0,
                "count5xx": 0,
                "count4xx": 0,
                "countOther": 0,
                "error5xxPct": 0.0,
                "error4xxPct": 0.0,
                "availabilityPct": 100.0,
                "p50Ms": None,
                "p95Ms": None,
                "p99Ms": None,
                "peakActiveInstances": 0,
                "peakIdleInstances": 0,
            }
        return revs[rev_name]

    for ts in req_series:
        rev = str(((ts.get("resource") or {}).get("labels") or {}).get("revision_name") or "unknown")
        code_class = str(((ts.get("metric") or {}).get("labels") or {}).get("response_code_class") or "")
        total = sum(_point_numeric(pt.get("value") or {}) for pt in (ts.get("points") or []))
        bucket = ensure_rev(rev)
        cnt = int(round(total))
        bucket["totalRequests"] += cnt
        if code_class == "5xx":
            bucket["count5xx"] += cnt
        elif code_class == "4xx":
            bucket["count4xx"] += cnt
        else:
            bucket["countOther"] += cnt

    lat_acc: Dict[str, Tuple[Optional[Dict[str, Any]], List[float]]] = {}
    for ts in lat_series:
        rev = str(((ts.get("resource") or {}).get("labels") or {}).get("revision_name") or "unknown")
        ensure_rev(rev)
        for pt in ts.get("points") or []:
            dist = (pt.get("value") or {}).get("distributionValue")
            if not isinstance(dist, dict):
                continue
            opts = dist.get("bucketOptions") or {}
            counts = [float(c) for c in (dist.get("bucketCounts") or [])]
            if rev not in lat_acc:
                lat_acc[rev] = (opts, list(counts))
            else:
                prev_opts, prev_counts = lat_acc[rev]
                max_len = max(len(prev_counts), len(counts))
                prev_counts.extend([0.0] * (max_len - len(prev_counts)))
                counts.extend([0.0] * (max_len - len(counts)))
                lat_acc[rev] = (prev_opts or opts, [a + b for a, b in zip(prev_counts, counts)])

    for rev, (opts, counts) in lat_acc.items():
        if opts and counts:
            revs[rev]["p50Ms"] = estimate_histogram_percentile(opts, counts, 50.0)
            revs[rev]["p95Ms"] = estimate_histogram_percentile(opts, counts, 95.0)
            revs[rev]["p99Ms"] = estimate_histogram_percentile(opts, counts, 99.0)

    for ts in inst_series:
        rev = str(((ts.get("resource") or {}).get("labels") or {}).get("revision_name") or "unknown")
        state = str(((ts.get("metric") or {}).get("labels") or {}).get("state") or "").lower()
        peak = max((_point_numeric(pt.get("value") or {}) for pt in (ts.get("points") or [])), default=0.0)
        bucket = ensure_rev(rev)
        if state == "active":
            bucket["peakActiveInstances"] = max(bucket["peakActiveInstances"], int(round(peak)))
        elif state == "idle":
            bucket["peakIdleInstances"] = max(bucket["peakIdleInstances"], int(round(peak)))

    for rev_data in revs.values():
        total = rev_data["totalRequests"]
        if total > 0:
            rev_data["error5xxPct"] = round((rev_data["count5xx"] / total) * 100.0, 4)
            rev_data["error4xxPct"] = round((rev_data["count4xx"] / total) * 100.0, 4)
            rev_data["availabilityPct"] = round(100.0 - rev_data["error5xxPct"], 4)

    return {"status": "ok", "revisions": revs}


def fetch_cloud_run_metrics(
    project: str,
    region: str,
    service: str,
    window_sec: int,
    auth_mode: str,
    billing_project: Optional[str],
) -> Dict[str, Any]:
    token = get_gcp_access_token(auth_mode)
    if not token:
        return {"status": "skipped", "reason": "No GCP access token available for Cloud Monitoring API"}

    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(seconds=window_sec)
    start_iso = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_iso = end_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    base_filter = (
        f'resource.type="cloud_run_revision" '
        f'AND resource.labels.service_name="{service}" '
        f'AND resource.labels.location="{region}"'
    )
    try:
        req_ts = _query_time_series(
            project,
            f'metric.type="run.googleapis.com/request_count" AND {base_filter}',
            start_iso,
            end_iso,
            token,
            billing_project,
        )
        lat_ts = _query_time_series(
            project,
            f'metric.type="run.googleapis.com/request_latencies" AND {base_filter}',
            start_iso,
            end_iso,
            token,
            billing_project,
        )
        inst_ts = _query_time_series(
            project,
            f'metric.type="run.googleapis.com/container/instance_count" AND {base_filter}',
            start_iso,
            end_iso,
            token,
            billing_project,
        )
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        return {
            "status": "error",
            "error": _redact_secret(f"Cloud Monitoring HTTP {exc.code}: {body or exc.reason}", token),
        }
    except Exception as exc:
        return {"status": "error", "error": _redact_secret(str(exc), token)[:300]}

    result = parse_cloud_run_time_series(req_ts, lat_ts, inst_ts)
    result["startTime"] = start_iso
    result["endTime"] = end_iso
    return result


class _AssetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.assets: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag.lower() == "script" and attr_map.get("src"):
            self.assets.append(attr_map["src"])
        elif tag.lower() == "link":
            rel = attr_map.get("rel", "").lower()
            if "stylesheet" in rel and attr_map.get("href"):
                self.assets.append(attr_map["href"])


def _extract_local_assets(html: str, base_url: str) -> List[str]:
    parser = _AssetParser()
    parser.feed(html)
    base_parsed = urllib.parse.urlparse(base_url)
    seen: set[str] = set()
    urls: List[str] = []
    for ref in parser.assets:
        raw = ref.strip()
        if not raw or raw.startswith(("#", "data:", "javascript:", "mailto:")):
            continue
        if raw.startswith(("http://", "https://", "//")):
            continue
        full = urllib.parse.urljoin(base_url, raw)
        fp = urllib.parse.urlparse(full)
        if fp.netloc and base_parsed.netloc and fp.netloc != base_parsed.netloc:
            continue
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls


def _single_http_get(url: str, timeout: int) -> Tuple[Dict[str, Any], bytes, Dict[str, str]]:
    start = time.monotonic()
    req = urllib.request.Request(
        url,
        headers={"Cache-Control": "no-cache", "User-Agent": "deploy-health-analyzer/1.0"},
    )
    status = 0
    body = b""
    hdrs: Dict[str, str] = {}
    err: Optional[str] = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            body = resp.read()
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            body = exc.read()
        except Exception:
            body = b""
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        err = f"HTTP {exc.code}: {exc.reason}"
    except Exception as exc:
        err = str(exc)[:240]
    elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
    ok = (200 <= status < 400) and err is None
    record = {
        "url": url,
        "status": status,
        "latencyMs": elapsed_ms,
        "bytes": len(body),
        "contentType": hdrs.get("content-type", ""),
        "cacheControl": hdrs.get("cache-control", ""),
        "ok": ok,
        "error": err,
    }
    return record, body, hdrs


def probe_http(
    base_url: str,
    paths: Sequence[str],
    discover_assets: bool,
    expect_text: Sequence[str],
    expect_headers: Sequence[str],
    timeout: int = 15,
) -> Dict[str, Any]:
    norm_base = base_url.strip()
    if not norm_base:
        return {"status": "skipped", "reason": "No target URL provided"}

    target_urls: List[str] = []
    seen: set[str] = set()
    for p in paths or ["/"]:
        rel = p.strip() or "/"
        full = urllib.parse.urljoin(norm_base if norm_base.endswith("/") else norm_base + "/", rel.lstrip("/")) if rel != "/" else norm_base
        if full not in seen:
            seen.add(full)
            target_urls.append(full)

    results: List[Dict[str, Any]] = []
    root_html = ""
    root_headers: Dict[str, str] = {}
    for idx, url in enumerate(target_urls):
        rec, body, hdrs = _single_http_get(url, timeout)
        rec["kind"] = "path"
        results.append(rec)
        if idx == 0:
            root_headers = hdrs
            if "html" in rec["contentType"].lower() or body.lstrip().startswith(b"<"):
                root_html = body.decode("utf-8", errors="replace")

    if discover_assets and root_html:
        for asset_url in _extract_local_assets(root_html, target_urls[0]):
            if asset_url in seen:
                continue
            seen.add(asset_url)
            rec, _body, _hdrs = _single_http_get(asset_url, timeout)
            rec["kind"] = "asset"
            results.append(rec)

    header_checks: List[Dict[str, Any]] = []
    for spec in expect_headers:
        if "=" in spec:
            name, expected = spec.split("=", 1)
        else:
            name, expected = spec, ""
        key = name.strip().lower()
        actual = root_headers.get(key)
        ok = actual is not None and expected.strip().lower() in actual.lower()
        header_checks.append(
            {
                "header": name.strip(),
                "expected": expected.strip(),
                "actual": actual,
                "ok": ok,
            }
        )

    text_checks: List[Dict[str, Any]] = []
    for snippet in expect_text:
        text_checks.append(
            {
                "text": snippet,
                "foundInHtml": snippet in root_html,
            }
        )

    all_paths_ok = all(r["ok"] for r in results)
    all_headers_ok = all(h["ok"] for h in header_checks)
    return {
        "status": "ok",
        "baseUrl": norm_base,
        "results": results,
        "headerChecks": header_checks,
        "textChecks": text_checks,
        "passed": all_paths_ok and all_headers_ok,
    }


def parse_selector_spec(spec: str) -> Tuple[str, int]:
    """Parse 'selector' or 'selector=min_count' without breaking attribute selectors."""
    raw = spec.strip()
    m = re.match(r"^(.*?)[\s]*=[\s]*(\d+)$", raw)
    if m:
        candidate = m.group(1).strip()
        if candidate and candidate.count("[") == candidate.count("]"):
            return candidate, int(m.group(2))
    return raw, 1


def _find_playwright_python(explicit: Optional[str]) -> Optional[str]:
    candidates: List[str] = []
    if explicit:
        candidates.append(explicit)
    candidates.extend([str(Path.home() / "venv/.venv3.12/bin/python"), sys.executable])
    for cand in candidates:
        if not cand:
            continue
        exe = cand if os.path.isfile(cand) else shutil.which(cand)
        if not exe:
            continue
        try:
            probe = subprocess.run(
                [exe, "-c", "import playwright"],
                capture_output=True,
                check=False,
                timeout=8,
            )
            if probe.returncode == 0:
                return exe
        except Exception:
            continue
    return None


def _find_chrome_bin() -> Optional[str]:
    for cand in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "google-chrome",
        "chromium",
        "chromium-browser",
    ):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
        resolved = shutil.which(cand)
        if resolved:
            return resolved
    return None


class _DomCountParser(HTMLParser):
    """Lightweight DOM tree/node collector for simple CSS selector matching in Chrome fallback."""

    def __init__(self) -> None:
        super().__init__()
        self.nodes: List[Dict[str, Any]] = []
        self.text_parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        classes = set(attr_map.get("class", "").split())
        self.nodes.append(
            {
                "tag": tag.lower(),
                "id": attr_map.get("id", ""),
                "classes": classes,
                "attrs": attr_map,
            }
        )

    def handle_data(self, data: str) -> None:
        self.text_parts.append(data)


def _match_simple_selector(node: Dict[str, Any], selector: str) -> bool:
    sel = selector.strip()
    if not sel:
        return False
    # Parse attributes [name="val"] or [name]
    attrs_required: List[Tuple[str, Optional[str]]] = []

    def _pull_attr(match: re.Match[str]) -> str:
        name = match.group(1).lower()
        val = match.group(2)
        if val is not None:
            val = val.strip().strip('"').strip("'")
        attrs_required.append((name, val))
        return ""

    rest = re.sub(r"\[([a-zA-Z0-9_-]+)(?:\s*=\s*([^\]\s]+))?\]", _pull_attr, sel)
    id_matches = re.findall(r"#([a-zA-Z0-9_-]+)", rest)
    class_matches = re.findall(r"\.([a-zA-Z0-9_-]+)", rest)
    tag_part = re.sub(r"[#.][a-zA-Z0-9_-]+", "", rest).strip().lower()

    if tag_part and tag_part != "*" and node["tag"] != tag_part:
        return False
    if id_matches and any(node["id"] != req_id for req_id in id_matches):
        return False
    if class_matches and not set(class_matches).issubset(node["classes"]):
        return False
    for name, val in attrs_required:
        if name not in node["attrs"]:
            return False
        if val is not None and node["attrs"][name] != val:
            return False
    return True


def count_simple_selector_in_dom(dom_html: str, selector: str) -> int:
    parser = _DomCountParser()
    parser.feed(dom_html)
    # Use last token if caller passed a descendant selector like "main section.month".
    target = selector.strip().split()[-1]
    return sum(1 for node in parser.nodes if _match_simple_selector(node, target))


def probe_browser(
    url: str,
    mode: str,
    playwright_python: Optional[str],
    expect_selectors: Sequence[str],
    expect_text: Sequence[str],
    screenshot_dir: Optional[str],
    timeout: int = 15,
) -> Dict[str, Any]:
    if mode == "none":
        return {"status": "skipped", "engine": "none", "reason": "Browser check disabled (--browser none)"}
    if not url:
        return {"status": "skipped", "engine": "none", "reason": "No target URL provided"}

    selectors = [parse_selector_spec(s) for s in expect_selectors]
    shot_dir_path = Path(screenshot_dir) if screenshot_dir else None
    if shot_dir_path:
        shot_dir_path.mkdir(parents=True, exist_ok=True)

    pw_py = _find_playwright_python(playwright_python) if mode in ("auto", "playwright") else None
    if pw_py:
        runner_code = r"""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

cfg = json.loads(sys.argv[1])
url = cfg["url"]
selectors = cfg["selectors"]
texts = cfg["texts"]
shot_dir = Path(cfg["shotDir"]) if cfg["shotDir"] else None
timeout_ms = int(cfg["timeout"]) * 1000

console_errors = []
page_errors = []
failed_requests = []
shots = []
sel_results = []
text_results = []

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    page.set_default_timeout(timeout_ms)
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("requestfailed", lambda r: failed_requests.append(r.url))
    page.goto(url, wait_until="networkidle")
    body_text = page.locator("body").inner_text()
    title = page.title()

    for sel, min_cnt in selectors:
        cnt = page.locator(sel).count()
        sel_results.append({"selector": sel, "min": min_cnt, "count": cnt, "ok": cnt >= min_cnt})
    for t in texts:
        text_results.append({"text": t, "ok": t in body_text})

    if shot_dir:
        dp = shot_dir / "deploy-desktop.png"
        page.screenshot(path=str(dp), full_page=True)
        shots.append(str(dp))
        ctx_m = browser.new_context(viewport={"width": 390, "height": 844})
        page_m = ctx_m.new_page()
        page_m.set_default_timeout(timeout_ms)
        page_m.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page_m.on("pageerror", lambda e: page_errors.append(str(e)))
        page_m.on("requestfailed", lambda r: failed_requests.append(r.url))
        page_m.goto(url, wait_until="networkidle")
        mp = shot_dir / "deploy-mobile.png"
        page_m.screenshot(path=str(mp), full_page=True)
        shots.append(str(mp))
    browser.close()

passed = (
    not console_errors
    and not page_errors
    and not failed_requests
    and all(s["ok"] for s in sel_results)
    and all(t["ok"] for t in text_results)
)
print(json.dumps({
    "status": "ok",
    "engine": "playwright",
    "pageTitle": title,
    "consoleErrors": console_errors,
    "pageErrors": page_errors,
    "failedRequests": failed_requests,
    "selectorChecks": sel_results,
    "textChecks": text_results,
    "screenshots": shots,
    "passed": passed,
}))
"""
        payload = json.dumps(
            {
                "url": url,
                "selectors": selectors,
                "texts": list(expect_text),
                "shotDir": str(shot_dir_path) if shot_dir_path else "",
                "timeout": timeout,
            }
        )
        try:
            res = subprocess.run(
                [pw_py, "-c", runner_code, payload],
                capture_output=True,
                text=True,
                check=False,
                timeout=max(30, timeout * 3),
            )
            if res.returncode == 0 and res.stdout.strip():
                return json.loads(res.stdout.strip().splitlines()[-1])
            return {
                "status": "skipped",
                "engine": "playwright",
                "reason": (res.stderr or res.stdout or "Playwright probe failed").strip()[:240],
            }
        except Exception as exc:
            return {"status": "skipped", "engine": "playwright", "reason": str(exc)[:240]}

    if mode == "playwright":
        return {"status": "skipped", "engine": "playwright", "reason": "Playwright not installed in selected Python"}

    chrome = _find_chrome_bin()
    if not chrome:
        return {"status": "skipped", "engine": "none", "reason": "Neither Playwright nor headless Chrome/Chromium is available"}

    with tempfile.TemporaryDirectory(prefix="dha-chrome-") as profile_dir:
        base_args = [
            chrome,
            f"--user-data-dir={profile_dir}",
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--virtual-time-budget=4000",
        ]
        try:
            dump = subprocess.run(
                base_args + ["--dump-dom", url],
                capture_output=True,
                text=True,
                check=False,
                timeout=max(25, timeout * 2),
            )
        except Exception as exc:
            return {"status": "skipped", "engine": "headless-chrome", "reason": f"Headless Chrome failed: {exc}"[:240]}
        if dump.returncode != 0 or not dump.stdout.strip():
            err = (dump.stderr or "empty DOM dump").strip()
            return {"status": "skipped", "engine": "headless-chrome", "reason": f"Headless Chrome returned no DOM: {err}"[:240]}

        dom = dump.stdout
        title_match = re.search(r"<title>(.*?)</title>", dom, flags=re.S | re.I)
        page_title = title_match.group(1).strip() if title_match else ""
        sel_results = []
        for sel, min_cnt in selectors:
            cnt = count_simple_selector_in_dom(dom, sel)
            sel_results.append({"selector": sel, "min": min_cnt, "count": cnt, "ok": cnt >= min_cnt})
        text_parser = _DomCountParser()
        text_parser.feed(dom)
        rendered_text = " ".join(text_parser.text_parts)
        text_results = [{"text": t, "ok": (t in rendered_text or t in dom)} for t in expect_text]

        shots: List[str] = []
        if shot_dir_path:
            for name, size in (("deploy-desktop.png", "1280,900"), ("deploy-mobile.png", "390,844")):
                out_png = shot_dir_path / name
                sres = subprocess.run(
                    base_args + [f"--window-size={size}", f"--screenshot={out_png}", url],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=max(25, timeout * 2),
                )
                if sres.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
                    shots.append(str(out_png))

        passed = all(s["ok"] for s in sel_results) and all(t["ok"] for t in text_results)
        return {
            "status": "ok",
            "engine": "headless-chrome",
            "pageTitle": page_title,
            "consoleErrors": None,
            "pageErrors": None,
            "failedRequests": None,
            "selectorChecks": sel_results,
            "textChecks": text_results,
            "screenshots": shots,
            "passed": passed,
        }


def _aggregate_metrics_across_revisions(revisions: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    total = sum(int(r.get("totalRequests") or 0) for r in revisions.values())
    c5 = sum(int(r.get("count5xx") or 0) for r in revisions.values())
    c4 = sum(int(r.get("count4xx") or 0) for r in revisions.values())
    p99_vals = [float(r["p99Ms"]) for r in revisions.values() if r.get("p99Ms") is not None]
    err5 = round((c5 / total) * 100.0, 4) if total > 0 else 0.0
    err4 = round((c4 / total) * 100.0, 4) if total > 0 else 0.0
    return {
        "totalRequests": total,
        "count5xx": c5,
        "count4xx": c4,
        "error5xxPct": err5,
        "error4xxPct": err4,
        "availabilityPct": round(100.0 - err5, 4),
        "p99Ms": max(p99_vals) if p99_vals else None,
    }


def evaluate_health(
    cloud_run: Dict[str, Any],
    logs: Dict[str, Any],
    metrics: Dict[str, Any],
    http_result: Dict[str, Any],
    browser_result: Dict[str, Any],
    thresholds: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute verdict (HEALTHY | DEGRADED | BREACHING | INCOMPLETE), SLOs, burn rate, and blind spots."""
    availability_slo = float(thresholds.get("availabilitySloPct", 99.9))
    p99_slo_ms = float(thresholds.get("p99SloMs", 300.0))
    max_5xx_delta = float(thresholds.get("max5xxDeltaPct", 0.25))
    max_p99_ratio = float(thresholds.get("maxP99Ratio", 1.15))
    min_samples = int(thresholds.get("minSamples", 20))

    findings: List[Dict[str, str]] = []
    warnings: List[str] = []
    not_checked: List[str] = []
    live_checks_succeeded = 0

    def add_finding(severity: str, source: str, message: str) -> None:
        findings.append({"severity": severity, "source": source, "message": message})

    # 1. Cloud Run service & conditions
    canary_rev = None
    baseline_rev = None
    if cloud_run.get("status") == "ok":
        live_checks_succeeded += 1
        canary_rev = cloud_run.get("canaryRevision")
        baseline_rev = cloud_run.get("baselineRevision")
        for cond in cloud_run.get("conditions") or []:
            ctype = cond.get("type", "")
            cstatus = str(cond.get("status") or "")
            cmsg = cond.get("message") or cond.get("reason") or ""
            if ctype == "Ready":
                if cstatus == "False":
                    add_finding("breaching", "cloud-run", f"Cloud Run service condition Ready=False: {cmsg}")
                elif cstatus not in ("True", ""):
                    add_finding("degraded", "cloud-run", f"Cloud Run service condition Ready={cstatus}: {cmsg}")
            elif cstatus == "False":
                add_finding("degraded", "cloud-run", f"Cloud Run condition {ctype}=False: {cmsg}")
    elif cloud_run.get("status") == "error":
        not_checked.append(f"Cloud Run service describe failed: {cloud_run.get('error')}")
    else:
        not_checked.append(f"Cloud Run service inspection skipped ({cloud_run.get('reason', 'not configured')})")

    # 2. Cloud Monitoring metrics & SLOs
    slo_comparison: Optional[Dict[str, Any]] = None
    burn_rate_info: Optional[Dict[str, Any]] = None
    low_traffic = False

    if metrics.get("status") == "ok":
        live_checks_succeeded += 1
        revs = metrics.get("revisions") or {}
        if canary_rev and baseline_rev and canary_rev in revs and baseline_rev in revs:
            c_data = revs[canary_rev]
            b_data = revs[baseline_rev]
            c_total = int(c_data.get("totalRequests") or 0)
            b_total = int(b_data.get("totalRequests") or 0)
            c5 = float(c_data.get("error5xxPct") or 0.0)
            b5 = float(b_data.get("error5xxPct") or 0.0)
            cp99 = float(c_data["p99Ms"]) if c_data.get("p99Ms") is not None else 0.0
            bp99 = float(b_data["p99Ms"]) if b_data.get("p99Ms") is not None else 0.0
            delta_5xx = round(c5 - b5, 4)
            ratio_p99 = round(cp99 / bp99, 4) if bp99 > 0 else 1.0
            breaches: List[str] = []

            if c_total < min_samples or b_total < min_samples:
                low_traffic = True
                warnings.append(
                    f"Low traffic: canary={c_total}, baseline={b_total} requests (< {min_samples}); "
                    "error/latency ratios may be noisy."
                )

            if c_total > 0 and delta_5xx > max_5xx_delta:
                msg = f"Canary 5xx delta +{delta_5xx:.2f}% exceeds ceiling +{max_5xx_delta:.2f}%"
                breaches.append(msg)
                add_finding("breaching", "cloud-monitoring", msg)
            if c_total > 0 and bp99 > 0 and ratio_p99 > max_p99_ratio:
                msg = f"Canary p99 ratio {ratio_p99:.2f}x exceeds ceiling {max_p99_ratio:.2f}x"
                breaches.append(msg)
                add_finding("breaching", "cloud-monitoring", msg)

            slo_comparison = {
                "mode": "canary_vs_baseline",
                "canaryRevision": canary_rev,
                "baselineRevision": baseline_rev,
                "canary5xxPct": c5,
                "baseline5xxPct": b5,
                "delta5xxPct": delta_5xx,
                "canaryP99Ms": cp99,
                "baselineP99Ms": bp99,
                "p99Ratio": ratio_p99,
                "canaryRequests": c_total,
                "baselineRequests": b_total,
                "budgetHealthy": len(breaches) == 0,
                "breaches": breaches,
            }
            target_metrics = c_data
        else:
            if canary_rev and canary_rev in revs:
                target_metrics = revs[canary_rev]
            elif revs:
                target_metrics = _aggregate_metrics_across_revisions(revs)
            else:
                target_metrics = _aggregate_metrics_across_revisions({})

            total = int(target_metrics.get("totalRequests") or 0)
            avail = float(target_metrics.get("availabilityPct") or 100.0)
            err5 = float(target_metrics.get("error5xxPct") or 0.0)
            p99 = float(target_metrics["p99Ms"]) if target_metrics.get("p99Ms") is not None else 0.0
            breaches = []

            if total < min_samples:
                low_traffic = True
                warnings.append(
                    f"Low traffic: {total} requests in window (< {min_samples}); "
                    "rely on synthetic HTTP/browser probes as well."
                )
            elif avail < availability_slo:
                msg = f"Availability {avail:.3f}% is below SLO {availability_slo:.3f}%"
                breaches.append(msg)
                add_finding("breaching", "cloud-monitoring", msg)

            if total >= min_samples and p99 > p99_slo_ms:
                msg = f"p99 latency {p99:.1f}ms exceeds SLO {p99_slo_ms:.1f}ms"
                breaches.append(msg)
                add_finding("breaching", "cloud-monitoring", msg)

            slo_comparison = {
                "mode": "single_revision",
                "canaryRevision": canary_rev,
                "baselineRevision": None,
                "canary5xxPct": err5,
                "baseline5xxPct": round(100.0 - availability_slo, 4),
                "delta5xxPct": round(err5 - (100.0 - availability_slo), 4),
                "canaryP99Ms": p99,
                "baselineP99Ms": p99_slo_ms,
                "p99Ratio": round(p99 / p99_slo_ms, 4) if p99_slo_ms > 0 else 1.0,
                "canaryRequests": total,
                "baselineRequests": 0,
                "budgetHealthy": len(breaches) == 0,
                "breaches": breaches,
            }

        # Error-budget burn rate (28-day window convention)
        t_total = int(target_metrics.get("totalRequests") or 0)
        t_avail = float(target_metrics.get("availabilityPct") or 100.0)
        t_err4 = float(target_metrics.get("error4xxPct") or 0.0)
        budget_pct = max(0.0, 100.0 - availability_slo)
        if t_total > 0 and budget_pct > 0:
            burn = round((100.0 - t_avail) / budget_pct, 2)
        else:
            burn = 0.0
        burn_status = "healthy"
        if t_total >= min_samples:
            if burn >= 14.4:
                burn_status = "fast_burn"
                add_finding(
                    "breaching",
                    "cloud-monitoring",
                    f"Fast error-budget burn rate {burn:.2f}x (>= 14.4x threshold; availability {t_avail:.3f}% vs SLO {availability_slo:.3f}%)",
                )
            elif burn >= 6.0:
                burn_status = "slow_burn"
                add_finding(
                    "degraded",
                    "cloud-monitoring",
                    f"Slow error-budget burn rate {burn:.2f}x (>= 6.0x threshold; availability {t_avail:.3f}% vs SLO {availability_slo:.3f}%)",
                )
            if t_err4 > 5.0:
                add_finding(
                    "degraded",
                    "cloud-monitoring",
                    f"Elevated 4xx rate {t_err4:.2f}% (> 5.0% warning threshold)",
                )
        burn_rate_info = {
            "availabilityPct": t_avail,
            "availabilitySloPct": availability_slo,
            "errorBudgetPct": round(budget_pct, 4),
            "burnRate": burn,
            "status": burn_status,
        }
    elif metrics.get("status") == "error":
        not_checked.append(f"Cloud Monitoring metrics failed: {metrics.get('error')}")
    else:
        not_checked.append(f"Cloud Monitoring metrics skipped ({metrics.get('reason', 'not configured')})")

    # 3. Cloud Logging
    if logs.get("status") == "ok":
        live_checks_succeeded += 1
        c5_logs = int(logs.get("count5xx") or 0)
        err_sev = int(logs.get("countErrorSeverity") or 0)
        if c5_logs > 0:
            add_finding("breaching", "cloud-logging", f"Observed {c5_logs} HTTP 5xx log entries in window")
        elif err_sev > 0:
            add_finding("degraded", "cloud-logging", f"Observed {err_sev} ERROR+ severity log entries in window")
    elif logs.get("status") == "error":
        not_checked.append(f"Cloud Logging query failed: {logs.get('error')}")
    else:
        not_checked.append(f"Cloud Logging skipped ({logs.get('reason', 'not configured')})")

    # 4. Generic HTTP Probe
    if http_result.get("status") == "ok":
        live_checks_succeeded += 1
        for r in http_result.get("results") or []:
            if not r.get("ok"):
                status = int(r.get("status") or 0)
                kind = r.get("kind", "path")
                if status >= 500 or status == 0 or kind == "asset":
                    add_finding(
                        "breaching",
                        "http",
                        f"HTTP probe failed for {r['url']} ({r.get('error') or f'status {status}'})",
                    )
                else:
                    add_finding(
                        "degraded",
                        "http",
                        f"HTTP probe returned {status} for {r['url']}",
                    )
        for hc in http_result.get("headerChecks") or []:
            if not hc.get("ok"):
                add_finding(
                    "breaching",
                    "http",
                    f"Header '{hc['header']}' expected '{hc['expected']}', got '{hc.get('actual')}'",
                )
        # Only fail on HTML textChecks if browser check didn't run (SPAs render text via JS).
        if browser_result.get("status") != "ok":
            for tc in http_result.get("textChecks") or []:
                if not tc.get("foundInHtml"):
                    add_finding(
                        "breaching",
                        "http",
                        f"Expected text not found in HTML response: '{tc['text']}'",
                    )
    else:
        not_checked.append(f"HTTP probe skipped ({http_result.get('reason', 'no URL')})")

    # 5. Browser Probe
    if browser_result.get("status") == "ok":
        live_checks_succeeded += 1
        engine = browser_result.get("engine")
        if browser_result.get("consoleErrors"):
            add_finding(
                "breaching",
                "browser",
                f"Browser console errors detected ({len(browser_result['consoleErrors'])}): {browser_result['consoleErrors'][0]}",
            )
        if browser_result.get("pageErrors"):
            add_finding(
                "breaching",
                "browser",
                f"Uncaught page errors detected ({len(browser_result['pageErrors'])}): {browser_result['pageErrors'][0]}",
            )
        if browser_result.get("failedRequests"):
            add_finding(
                "breaching",
                "browser",
                f"Failed browser network requests ({len(browser_result['failedRequests'])}): {browser_result['failedRequests'][0]}",
            )
        for sc in browser_result.get("selectorChecks") or []:
            if not sc.get("ok"):
                add_finding(
                    "breaching",
                    "browser",
                    f"Selector '{sc['selector']}' matched {sc['count']} element(s), expected >= {sc['min']}",
                )
        for tc in browser_result.get("textChecks") or []:
            if not tc.get("ok"):
                add_finding(
                    "breaching",
                    "browser",
                    f"Expected rendered text not found: '{tc['text']}'",
                )
        if engine == "headless-chrome":
            not_checked.append(
                "Browser JS console errors, uncaught page errors, and failed sub-requests "
                "were not captured (headless-chrome fallback used instead of Playwright)."
            )
    else:
        not_checked.append(f"Browser render check skipped ({browser_result.get('reason', 'unavailable')})")

    # Always note client-side RUM / Sentry blind spot (read-only analyzer does not query Sentry directly).
    not_checked.append("Client-side RUM / Sentry error telemetry (not queried by this standalone analyzer).")

    if live_checks_succeeded == 0:
        verdict = "INCOMPLETE"
    elif any(f["severity"] == "breaching" for f in findings):
        verdict = "BREACHING"
    elif any(f["severity"] == "degraded" for f in findings):
        verdict = "DEGRADED"
    else:
        verdict = "HEALTHY"

    return {
        "verdict": verdict,
        "liveChecksSucceeded": live_checks_succeeded,
        "lowTraffic": low_traffic,
        "sloComparison": slo_comparison,
        "burnRate": burn_rate_info,
        "findings": findings,
        "warnings": warnings,
        "notChecked": not_checked,
    }


def build_slo_metrics_payload(report: Dict[str, Any]) -> Dict[str, Any]:
    """Emit JSON directly consumable by `rollout-controller.sh --check-slo --metrics`."""
    eval_data = report.get("evaluation") or {}
    slo = eval_data.get("sloComparison") or {}
    target = report.get("target") or {}
    return {
        "canary5xxPct": float(slo.get("canary5xxPct") or 0.0),
        "baseline5xxPct": float(slo.get("baseline5xxPct") or 0.0),
        "canaryP99Ms": float(slo.get("canaryP99Ms") or 0.0),
        "baselineP99Ms": float(slo.get("baselineP99Ms") or 0.0),
        "metadata": {
            "service": target.get("service"),
            "region": target.get("region"),
            "project": target.get("project"),
            "window": report.get("window"),
            "canaryRevision": slo.get("canaryRevision"),
            "baselineRevision": slo.get("baselineRevision"),
            "generatedAt": report.get("generatedAt"),
            "lowTraffic": bool(eval_data.get("lowTraffic")),
            "verdict": eval_data.get("verdict"),
        },
    }


def build_monitor_events_payload(report: Dict[str, Any]) -> Dict[str, Any]:
    """Emit JSON directly consumable by `monitor-watcher.sh --events-file`."""
    target = report.get("target") or {}
    culprit = target.get("service") or target.get("url") or "deployment"
    events: List[Dict[str, Any]] = []
    for f in (report.get("evaluation") or {}).get("findings") or []:
        provider = "cloud-monitoring" if f["source"] in ("cloud-monitoring", "cloud-logging", "cloud-run") else "synthetic-probe"
        fp_raw = f"{provider}:{culprit}:{f['source']}:{f['message']}"
        fp = f"deploy-health:{hashlib.sha256(fp_raw.encode('utf-8')).hexdigest()[:12]}"
        events.append(
            {
                "provider": provider,
                "title": f["message"],
                "file": culprit,
                "fingerprint": fp,
                "severity": "error" if f["severity"] == "breaching" else "warning",
                "details": {
                    "source": f["source"],
                    "verdict": (report.get("evaluation") or {}).get("verdict"),
                    "window": report.get("window"),
                },
            }
        )
    return {"events": events}


def render_markdown(report: Dict[str, Any]) -> str:
    ev = report["evaluation"]
    target = report["target"]
    lines: List[str] = [
        f"# Deployment Health Report — `{ev['verdict']}`",
        "",
        f"- **Generated:** `{report['generatedAt']}`",
        f"- **Window:** `{report['window']}`",
    ]
    if target.get("service"):
        lines.append(f"- **Cloud Run:** `{target['service']}` (`{target.get('region')}`, project `{target.get('project')}`)")
    if target.get("url"):
        lines.append(f"- **URL:** {target['url']}")
    if target.get("factoryConfig"):
        lines.append(f"- **Defaults Loaded From:** `{target['factoryConfig']}`")

    if ev["findings"]:
        lines.extend(["", "## Findings", ""])
        for f in ev["findings"]:
            lines.append(f"- **[{f['severity'].upper()}]** (`{f['source']}`) {f['message']}")

    if ev["warnings"]:
        lines.extend(["", "## Warnings", ""])
        for w in ev["warnings"]:
            lines.append(f"- {w}")

    cr = report.get("cloudRun") or {}
    if cr.get("status") == "ok":
        lines.extend(["", "## Cloud Run Revisions & Traffic", ""])
        lines.append("| Revision | Traffic % | Tag | Latest |")
        lines.append("| :--- | ---: | :--- | :--- |")
        for t in cr.get("traffic") or []:
            lines.append(f"| `{t.get('revisionName') or 'unknown'}` | {t.get('percent', 0)}% | `{t.get('tag') or '-'}` | `{t.get('latestRevision')}` |")

    slo = ev.get("sloComparison")
    if slo:
        lines.extend(["", "## SLO & Golden Signals", ""])
        if slo.get("mode") == "canary_vs_baseline":
            lines.extend(
                [
                    "| Metric | Canary | Baseline | Delta / Ratio | Status |",
                    "| :--- | ---: | ---: | ---: | :--- |",
                    f"| 5xx Rate | {slo['canary5xxPct']:.3f}% | {slo['baseline5xxPct']:.3f}% | {slo['delta5xxPct']:+.3f}% | {'PASS' if slo['budgetHealthy'] else 'CHECK'} |",
                    f"| p99 Latency | {slo['canaryP99Ms']:.1f} ms | {slo['baselineP99Ms']:.1f} ms | {slo['p99Ratio']:.2f}× | {'PASS' if slo['budgetHealthy'] else 'CHECK'} |",
                    f"| Requests | {slo['canaryRequests']} | {slo['baselineRequests']} | - | {'LOW' if ev['lowTraffic'] else 'OK'} |",
                ]
            )
        else:
            lines.extend(
                [
                    "| Metric | Observed | Target | Status |",
                    "| :--- | ---: | ---: | :--- |",
                    f"| 5xx Rate | {slo['canary5xxPct']:.3f}% | ≤ {slo['baseline5xxPct']:.3f}% | {'PASS' if slo['budgetHealthy'] else 'CHECK'} |",
                    f"| p99 Latency | {slo['canaryP99Ms']:.1f} ms | ≤ {slo['baselineP99Ms']:.1f} ms | {'PASS' if slo['budgetHealthy'] else 'CHECK'} |",
                    f"| Requests | {slo['canaryRequests']} | ≥ {report['thresholds']['minSamples']} | {'LOW' if ev['lowTraffic'] else 'OK'} |",
                ]
            )
        br = ev.get("burnRate")
        if br:
            lines.append(
                f"\n- **28-day Error-Budget Burn Rate:** `{br['burnRate']:.2f}×` (`{br['status']}`, availability `{br['availabilityPct']:.3f}%` vs SLO `{br['availabilitySloPct']:.3f}%`)"
            )

    logs = report.get("logs") or {}
    if logs.get("status") == "ok":
        lines.extend(["", "## Cloud Logging Anomalies", ""])
        lines.append(
            f"- Entries inspected: `{logs['totalEntries']}` (5xx: `{logs['count5xx']}`, 4xx: `{logs['count4xx']}`, ERROR+: `{logs['countErrorSeverity']}`)"
        )
        if logs.get("topGroups"):
            lines.extend(["", "| Revision | Kind | Count | Message |", "| :--- | :--- | ---: | :--- |"])
            for g in logs["topGroups"]:
                msg = g["message"].replace("|", "\\|")
                lines.append(f"| `{g['revision']}` | `{g['kind']}` | {g['count']} | `{msg}` |")

    http_res = report.get("http") or {}
    if http_res.get("status") == "ok":
        lines.extend(["", "## HTTP Asset Probes", ""])
        lines.append("| URL | Kind | Status | Latency | Bytes | Result |")
        lines.append("| :--- | :--- | ---: | ---: | ---: | :--- |")
        for r in http_res.get("results") or []:
            lines.append(
                f"| `{r['url']}` | `{r.get('kind', 'path')}` | `{r['status']}` | {r['latencyMs']:.1f} ms | {r['bytes']} | {'PASS' if r['ok'] else 'FAIL'} |"
            )

    br_res = report.get("browser") or {}
    if br_res.get("status") == "ok":
        lines.extend(["", "## Browser Render Probe", ""])
        lines.append(f"- **Engine:** `{br_res['engine']}` | **Passed:** `{br_res['passed']}` | **Title:** `{br_res.get('pageTitle', '')}`")
        if br_res.get("selectorChecks"):
            lines.append("")
            lines.append("| Selector | Observed | Required | Result |")
            lines.append("| :--- | ---: | ---: | :--- |")
            for sc in br_res["selectorChecks"]:
                lines.append(f"| `{sc['selector']}` | {sc['count']} | ≥ {sc['min']} | {'PASS' if sc['ok'] else 'FAIL'} |")
        if br_res.get("screenshots"):
            lines.append("")
            lines.append("- **Screenshots:** " + ", ".join(f"`{s}`" for s in br_res["screenshots"]))

    lines.extend(["", "## What Was Not Checked", ""])
    for item in ev.get("notChecked") or []:
        lines.append(f"- {item}")

    return "\n".join(lines) + "\n"


def _write_text(path_str: str, content: str) -> None:
    p = Path(path_str)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _write_json(path_str: str, data: Any) -> None:
    _write_text(path_str, json.dumps(data, indent=2) + "\n")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Read-only deployment health analyzer for Cloud Run and generic HTTP/Browser targets."
    )
    # Target & discovery
    p.add_argument("--url", default=None, help="Target HTTP/HTTPS URL to probe.")
    p.add_argument("--service", default=None, help="Cloud Run service name.")
    p.add_argument("--region", default=None, help="Cloud Run region (e.g. us-west1).")
    p.add_argument("--project", default=None, help="GCP project ID.")
    p.add_argument("--canary-rev", default=None, help="Explicit canary revision name.")
    p.add_argument("--baseline-rev", default=None, help="Explicit baseline revision name.")
    p.add_argument(
        "--from-factory",
        nargs="?",
        const=".",
        default=None,
        help="Optionally read default target/threshold settings from .factory/factory.json.",
    )
    # Window & thresholds
    p.add_argument("--window", default="15m", help="Lookback window (e.g. 300s, 15m, 1h, 24h).")
    p.add_argument("--availability-slo", type=float, default=99.9, help="Availability SLO percentage (default: 99.9).")
    p.add_argument("--p99-slo-ms", type=float, default=300.0, help="Latency p99 SLO ceiling in ms (default: 300.0).")
    p.add_argument("--max-5xx-delta-pct", type=float, default=None, help="Max canary 5xx delta %% (default: 0.25).")
    p.add_argument("--max-p99-ratio", type=float, default=None, help="Max canary/baseline p99 ratio (default: 1.15).")
    p.add_argument("--min-samples", type=int, default=20, help="Min requests before trusting ratios (default: 20).")
    # HTTP & Browser probes
    p.add_argument("--paths", default="/", help="Comma-separated paths to probe relative to --url (default: /).")
    p.add_argument("--discover-assets", dest="discover_assets", action="store_true", default=True, help="Auto-discover local CSS/JS assets.")
    p.add_argument("--no-discover-assets", dest="discover_assets", action="store_false", help="Disable local asset auto-discovery.")
    p.add_argument("--expect-text", action="append", default=[], help="Expected substring in response/rendered page (repeatable).")
    p.add_argument("--expect-selector", action="append", default=[], help="Expected CSS selector[=min] count (repeatable).")
    p.add_argument("--expect-header", action="append", default=[], help="Expected header 'Name=substr' on root response (repeatable).")
    p.add_argument("--browser", choices=["auto", "playwright", "chrome", "none"], default="auto", help="Browser engine mode.")
    p.add_argument("--playwright-python", default=None, help="Explicit Python binary with Playwright installed.")
    p.add_argument("--screenshot-dir", default=None, help="Optional directory to save desktop/mobile screenshots.")
    p.add_argument("--timeout", type=int, default=15, help="Per-request HTTP timeout in seconds.")
    # Output
    p.add_argument("--format", choices=["markdown", "json"], default="markdown", help="Stdout output format.")
    p.add_argument("--json-out", default=None, help="Write full JSON report to file.")
    p.add_argument("--markdown-out", default=None, help="Write Markdown report to file.")
    p.add_argument("--slo-metrics-out", default=None, help="Write rollout-controller.sh compatible metrics JSON.")
    p.add_argument("--monitor-events-out", default=None, help="Write monitor-watcher.sh compatible events JSON.")
    p.add_argument("--fail-on", choices=["none", "breaching", "degraded"], default="none", help="Exit 1 policy for CI/CD gating.")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        window_sec = parse_window_seconds(args.window)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    factory_defaults = load_factory_defaults(args.from_factory)
    service = args.service or factory_defaults.get("service")
    region = args.region or factory_defaults.get("region")
    url = args.url or (factory_defaults.get("url") if not args.service else None)
    # If --from-factory was given without --service or --url, use stagingUrl as fallback.
    if not url and not service:
        url = factory_defaults.get("url")

    max_5xx_delta = (
        args.max_5xx_delta_pct
        if args.max_5xx_delta_pct is not None
        else float(factory_defaults.get("max5xxDeltaPct") or 0.25)
    )
    max_p99_ratio = (
        args.max_p99_ratio
        if args.max_p99_ratio is not None
        else float(factory_defaults.get("maxP99Ratio") or 1.15)
    )

    thresholds = {
        "availabilitySloPct": args.availability_slo,
        "p99SloMs": args.p99_slo_ms,
        "max5xxDeltaPct": max_5xx_delta,
        "maxP99Ratio": max_p99_ratio,
        "minSamples": args.min_samples,
    }

    auth_mode = detect_gcp_auth_mode()
    project = resolve_gcp_project(args.project, auth_mode) if service else args.project
    billing_project = project if (project and uses_access_token_quota_header(auth_mode)) else None

    # 1. Cloud Run inspection (only when --service is set or loaded from factory)
    if service and region and project:
        cloud_run = inspect_cloud_run_service(
            project=project,
            region=region,
            service=service,
            auth_mode=auth_mode,
            billing_project=billing_project,
            explicit_canary=args.canary_rev,
            explicit_baseline=args.baseline_rev,
        )
        if not url and cloud_run.get("status") == "ok":
            url = cloud_run.get("url")
        revs_for_logs = [r for r in (cloud_run.get("canaryRevision"), cloud_run.get("baselineRevision")) if r]
        logs = fetch_cloud_run_logs(
            project=project,
            region=region,
            service=service,
            revisions=revs_for_logs,
            window_sec=window_sec,
            auth_mode=auth_mode,
            billing_project=billing_project,
        )
        metrics = fetch_cloud_run_metrics(
            project=project,
            region=region,
            service=service,
            window_sec=window_sec,
            auth_mode=auth_mode,
            billing_project=billing_project,
        )
    elif service:
        missing = []
        if not region:
            missing.append("--region")
        if not project:
            missing.append("--project")
        reason = f"Missing required Cloud Run parameters: {', '.join(missing)}"
        cloud_run = {"status": "skipped", "reason": reason}
        logs = {"status": "skipped", "reason": reason}
        metrics = {"status": "skipped", "reason": reason}
    else:
        reason = "No --service specified (generic HTTP/Browser mode)"
        cloud_run = {"status": "skipped", "reason": reason}
        logs = {"status": "skipped", "reason": reason}
        metrics = {"status": "skipped", "reason": reason}

    # 2. HTTP & Browser probes
    paths = [p.strip() for p in args.paths.split(",") if p.strip()] or ["/"]
    http_result = probe_http(
        base_url=url or "",
        paths=paths,
        discover_assets=args.discover_assets,
        expect_text=args.expect_text,
        expect_headers=args.expect_header,
        timeout=args.timeout,
    )
    browser_result = probe_browser(
        url=url or "",
        mode=args.browser,
        playwright_python=args.playwright_python,
        expect_selectors=args.expect_selector,
        expect_text=args.expect_text,
        screenshot_dir=args.screenshot_dir,
        timeout=args.timeout,
    )

    evaluation = evaluate_health(cloud_run, logs, metrics, http_result, browser_result, thresholds)

    report = {
        "generatedAt": utc_now_iso(),
        "window": args.window,
        "windowSeconds": window_sec,
        "target": {
            "url": url,
            "service": service,
            "region": region,
            "project": project,
            "authMode": auth_mode if service else None,
            "factoryConfig": factory_defaults.get("source"),
        },
        "thresholds": thresholds,
        "cloudRun": cloud_run,
        "logs": logs,
        "metrics": metrics,
        "http": http_result,
        "browser": browser_result,
        "evaluation": evaluation,
    }

    md = render_markdown(report)
    if args.json_out:
        _write_json(args.json_out, report)
    if args.markdown_out:
        _write_text(args.markdown_out, md)
    if args.slo_metrics_out:
        _write_json(args.slo_metrics_out, build_slo_metrics_payload(report))
    if args.monitor_events_out:
        _write_json(args.monitor_events_out, build_monitor_events_payload(report))

    if args.format == "json":
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
    else:
        sys.stdout.write(md)

    verdict = evaluation["verdict"]
    if args.fail_on == "breaching" and verdict in ("BREACHING", "INCOMPLETE"):
        return 1
    if args.fail_on == "degraded" and verdict in ("DEGRADED", "BREACHING", "INCOMPLETE"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
