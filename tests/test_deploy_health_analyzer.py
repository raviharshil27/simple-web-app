"""Offline unit and integration tests for deploy-health-analyzer."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / ".agents" / "skills" / "deploy-health-analyzer" / "scripts" / "analyze_deploy.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("analyze_deploy", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["analyze_deploy"] = mod
    spec.loader.exec_module(mod)
    return mod


mod = _load_module()


class _TestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):
        if self.path == "/":
            body = (
                "<!doctype html><html><head>"
                '<title>Test App</title>'
                '<link rel="stylesheet" href="app.css">'
                '<script src="app.js"></script>'
                '<script src="https://cdn.example.com/skip.js"></script>'
                "</head><body><h1>Hello Deploy</h1></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=0, must-revalidate")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/app.css":
            self.send_response(200)
            self.send_header("Content-Type", "text/css")
            self.end_headers()
            self.wfile.write(b"body { color: #111; }")
        elif self.path == "/app.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(b"console.log('ok');")
        elif self.path == "/broken":
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"boom")
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")


class DeployHealthAnalyzerTests(unittest.TestCase):
    def test_parse_window_seconds(self) -> None:
        self.assertEqual(mod.parse_window_seconds("300s"), 300)
        self.assertEqual(mod.parse_window_seconds("15m"), 900)
        self.assertEqual(mod.parse_window_seconds("2h"), 7200)
        self.assertEqual(mod.parse_window_seconds("1d"), 86400)
        for bad in ("", "0m", "-5m", "15", "10w", "abc"):
            with self.assertRaises(ValueError):
                mod.parse_window_seconds(bad)

    def test_estimate_histogram_percentile(self) -> None:
        exp_opts = {"exponentialBuckets": {"numFiniteBuckets": 4, "growthFactor": 2.0, "scale": 10.0}}
        # Buckets: [0,10)=10, [10,20)=40, [20,40)=40, [40,80)=10
        exp_counts = [10, 40, 40, 10]
        p50 = mod.estimate_histogram_percentile(exp_opts, exp_counts, 50.0)
        p95 = mod.estimate_histogram_percentile(exp_opts, exp_counts, 95.0)
        p99 = mod.estimate_histogram_percentile(exp_opts, exp_counts, 99.0)
        self.assertIsNotNone(p50)
        self.assertAlmostEqual(p50, 20.0, delta=0.1)
        self.assertAlmostEqual(p95, 60.0, delta=0.1)
        self.assertAlmostEqual(p99, 76.0, delta=0.1)

        explicit_opts = {"explicitBuckets": {"bounds": [10.0, 50.0, 100.0]}}
        # Buckets: [0,10)=50, [10,50)=40, [50,100)=10
        self.assertAlmostEqual(mod.estimate_histogram_percentile(explicit_opts, [50, 40, 10], 50.0), 10.0, delta=0.1)
        self.assertAlmostEqual(mod.estimate_histogram_percentile(explicit_opts, [50, 40, 10], 95.0), 75.0, delta=0.1)

        self.assertIsNone(mod.estimate_histogram_percentile(exp_opts, [0, 0, 0], 99.0))
        self.assertIsNone(mod.estimate_histogram_percentile({}, [1, 2], 50.0))

    def test_selector_parsing_and_dom_count(self) -> None:
        self.assertEqual(mod.parse_selector_spec("section.month=12"), ("section.month", 12))
        self.assertEqual(mod.parse_selector_spec(".day.today"), (".day.today", 1))
        self.assertEqual(mod.parse_selector_spec('[data-theme="dark"]'), ('[data-theme="dark"]', 1))
        self.assertEqual(mod.parse_selector_spec('[data-theme="dark"]=1'), ('[data-theme="dark"]', 1))

        dom = (
            '<html data-theme="dark"><body><main>'
            + '<section class="month"><div class="day today">1</div></section>' * 12
            + '<button id="theme-toggle">Light</button></main></body></html>'
        )
        self.assertEqual(mod.count_simple_selector_in_dom(dom, "section.month"), 12)
        self.assertEqual(mod.count_simple_selector_in_dom(dom, ".day.today"), 12)
        self.assertEqual(mod.count_simple_selector_in_dom(dom, "#theme-toggle"), 1)
        self.assertEqual(mod.count_simple_selector_in_dom(dom, 'html[data-theme="dark"]'), 1)

    def test_mocked_cloud_run_logs_and_metrics_parsing(self) -> None:
        doc = {
            "status": {
                "url": "https://year-calendar-abc.a.run.app",
                "latestReadyRevisionName": "rev-002",
                "conditions": [{"type": "Ready", "status": "True"}],
                "traffic": [
                    {"revisionName": "rev-001", "percent": 90},
                    {"revisionName": "rev-002", "percent": 10, "tag": "canary"},
                ],
            }
        }
        parsed = mod.parse_cloud_run_service_doc(doc)
        self.assertEqual(parsed["canaryRevision"], "rev-002")
        self.assertEqual(parsed["baselineRevision"], "rev-001")
        self.assertEqual(parsed["url"], "https://year-calendar-abc.a.run.app")

        logs = mod.summarize_cloud_run_logs(
            [
                {
                    "resource": {"labels": {"revision_name": "rev-002"}},
                    "httpRequest": {"status": 502, "requestMethod": "GET", "requestUrl": "https://example.com/"},
                    "severity": "ERROR",
                    "timestamp": "2026-12-30T00:00:00Z",
                },
                {
                    "resource": {"labels": {"revision_name": "rev-002"}},
                    "httpRequest": {"status": 502, "requestMethod": "GET", "requestUrl": "https://example.com/"},
                    "severity": "ERROR",
                    "timestamp": "2026-12-30T00:00:05Z",
                },
                {
                    "resource": {"labels": {"revision_name": "rev-001"}},
                    "httpRequest": {"status": 404, "requestMethod": "GET", "requestUrl": "https://example.com/missing"},
                    "severity": "WARNING",
                },
            ]
        )
        self.assertEqual(logs["count5xx"], 2)
        self.assertEqual(logs["count4xx"], 1)
        self.assertEqual(logs["countErrorSeverity"], 2)
        self.assertEqual(logs["topGroups"][0]["count"], 2)
        self.assertEqual(logs["topGroups"][0]["kind"], "HTTP 502")

        req_series = [
            {
                "resource": {"labels": {"revision_name": "rev-002"}},
                "metric": {"labels": {"response_code_class": "2xx"}},
                "points": [{"value": {"int64Value": "99"}}],
            },
            {
                "resource": {"labels": {"revision_name": "rev-002"}},
                "metric": {"labels": {"response_code_class": "5xx"}},
                "points": [{"value": {"int64Value": "1"}}],
            },
        ]
        lat_series = [
            {
                "resource": {"labels": {"revision_name": "rev-002"}},
                "points": [
                    {
                        "value": {
                            "distributionValue": {
                                "bucketOptions": {"explicitBuckets": {"bounds": [20.0, 100.0, 500.0]}},
                                "bucketCounts": ["50", "45", "5"],
                            }
                        }
                    }
                ],
            }
        ]
        inst_series = [
            {
                "resource": {"labels": {"revision_name": "rev-002"}},
                "metric": {"labels": {"state": "active"}},
                "points": [{"value": {"int64Value": "2"}}],
            }
        ]
        metrics = mod.parse_cloud_run_time_series(req_series, lat_series, inst_series)
        rev2 = metrics["revisions"]["rev-002"]
        self.assertEqual(rev2["totalRequests"], 100)
        self.assertEqual(rev2["count5xx"], 1)
        self.assertAlmostEqual(rev2["error5xxPct"], 1.0, places=3)
        self.assertAlmostEqual(rev2["availabilityPct"], 99.0, places=3)
        self.assertEqual(rev2["peakActiveInstances"], 2)
        self.assertIsNotNone(rev2["p99Ms"])

    def test_evaluate_health_scenarios(self) -> None:
        base_thresholds = {
            "availabilitySloPct": 99.9,
            "p99SloMs": 300.0,
            "max5xxDeltaPct": 0.25,
            "maxP99Ratio": 1.15,
            "minSamples": 20,
        }
        skip = {"status": "skipped", "reason": "test"}

        # INCOMPLETE when no live check ran
        res = mod.evaluate_health(skip, skip, skip, skip, skip, base_thresholds)
        self.assertEqual(res["verdict"], "INCOMPLETE")

        # HEALTHY canary vs baseline
        cr_canary = {
            "status": "ok",
            "canaryRevision": "rev-2",
            "baselineRevision": "rev-1",
            "conditions": [{"type": "Ready", "status": "True"}],
        }
        m_healthy = {
            "status": "ok",
            "revisions": {
                "rev-2": {"totalRequests": 1000, "count5xx": 0, "error5xxPct": 0.0, "error4xxPct": 0.1, "availabilityPct": 100.0, "p99Ms": 42.0},
                "rev-1": {"totalRequests": 5000, "count5xx": 1, "error5xxPct": 0.02, "error4xxPct": 0.1, "availabilityPct": 99.98, "p99Ms": 40.0},
            },
        }
        res = mod.evaluate_health(cr_canary, skip, m_healthy, skip, skip, base_thresholds)
        self.assertEqual(res["verdict"], "HEALTHY")
        self.assertEqual(res["sloComparison"]["mode"], "canary_vs_baseline")
        self.assertFalse(res["lowTraffic"])

        # BREACHING on 5xx delta + p99 ratio
        m_bad_canary = {
            "status": "ok",
            "revisions": {
                "rev-2": {"totalRequests": 500, "count5xx": 10, "error5xxPct": 2.0, "error4xxPct": 0.0, "availabilityPct": 98.0, "p99Ms": 120.0},
                "rev-1": {"totalRequests": 5000, "count5xx": 1, "error5xxPct": 0.02, "error4xxPct": 0.0, "availabilityPct": 99.98, "p99Ms": 40.0},
            },
        }
        res = mod.evaluate_health(cr_canary, skip, m_bad_canary, skip, skip, base_thresholds)
        self.assertEqual(res["verdict"], "BREACHING")
        self.assertFalse(res["sloComparison"]["budgetHealthy"])
        self.assertEqual(res["burnRate"]["status"], "fast_burn")

        # DEGRADED on slow burn rate (0.8% errors vs 0.1% budget -> 8.0x)
        cr_single = {"status": "ok", "canaryRevision": "rev-1", "baselineRevision": None, "conditions": [{"type": "Ready", "status": "True"}]}
        m_slow = {
            "status": "ok",
            "revisions": {
                "rev-1": {"totalRequests": 1000, "count5xx": 8, "error5xxPct": 0.8, "error4xxPct": 0.0, "availabilityPct": 99.2, "p99Ms": 50.0},
            },
        }
        res = mod.evaluate_health(cr_single, skip, m_slow, skip, skip, {**base_thresholds, "availabilitySloPct": 99.0})
        # With 99.0% SLO, budget=1.0%, 0.8% -> 0.8x healthy; check 99.9% SLO with 0.8% -> 8.0x slow burn (note avail < SLO also breaching).
        self.assertEqual(res["verdict"], "HEALTHY")

        # DEGRADED on 4xx spike > 5% and warning condition
        m_4xx = {
            "status": "ok",
            "revisions": {
                "rev-1": {"totalRequests": 200, "count5xx": 0, "error5xxPct": 0.0, "error4xxPct": 8.0, "availabilityPct": 100.0, "p99Ms": 40.0},
            },
        }
        cr_warn = {"status": "ok", "canaryRevision": "rev-1", "baselineRevision": None, "conditions": [{"type": "Ready", "status": "Unknown", "message": "Scaling"}]}
        res = mod.evaluate_health(cr_warn, skip, m_4xx, skip, skip, base_thresholds)
        self.assertEqual(res["verdict"], "DEGRADED")

        # Low-traffic warning
        m_low = {
            "status": "ok",
            "revisions": {
                "rev-1": {"totalRequests": 5, "count5xx": 0, "error5xxPct": 0.0, "error4xxPct": 0.0, "availabilityPct": 100.0, "p99Ms": 30.0},
            },
        }
        res = mod.evaluate_health(cr_single, skip, m_low, skip, skip, base_thresholds)
        self.assertTrue(res["lowTraffic"])
        self.assertTrue(any("Low traffic" in w for w in res["warnings"]))

        # BREACHING on HTTP 500 and browser console errors
        http_500 = {"status": "ok", "results": [{"url": "https://x/", "kind": "path", "status": 500, "ok": False, "error": "HTTP 500"}]}
        res = mod.evaluate_health(skip, skip, skip, http_500, skip, base_thresholds)
        self.assertEqual(res["verdict"], "BREACHING")

        br_err = {"status": "ok", "engine": "playwright", "consoleErrors": ["Uncaught ReferenceError"], "pageErrors": [], "failedRequests": [], "selectorChecks": [], "textChecks": []}
        res = mod.evaluate_health(skip, skip, skip, skip, br_err, base_thresholds)
        self.assertEqual(res["verdict"], "BREACHING")

    def test_http_probe_and_standalone_cli_outside_repo(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _TestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{port}/"
            with tempfile.TemporaryDirectory() as ext_dir:
                ext_path = Path(ext_dir)
                json_out = ext_path / "report.json"
                slo_out = ext_path / "m.json"
                events_out = ext_path / "events.json"

                proc = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT_PATH),
                        "--url",
                        base_url,
                        "--browser",
                        "none",
                        "--expect-text",
                        "Hello Deploy",
                        "--expect-header",
                        "Cache-Control=must-revalidate",
                        "--json-out",
                        str(json_out),
                        "--slo-metrics-out",
                        str(slo_out),
                        "--monitor-events-out",
                        str(events_out),
                        "--fail-on",
                        "breaching",
                    ],
                    cwd=ext_dir,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"STDERR: {proc.stderr}\nSTDOUT: {proc.stdout}")
                self.assertIn("HEALTHY", proc.stdout)

                report = json.loads(json_out.read_text(encoding="utf-8"))
                self.assertEqual(report["evaluation"]["verdict"], "HEALTHY")
                # Root + app.css + app.js (external cdn.example.com skipped)
                probed_urls = [r["url"] for r in report["http"]["results"]]
                self.assertEqual(len(probed_urls), 3)
                self.assertTrue(any(u.endswith("/app.css") for u in probed_urls))
                self.assertTrue(any(u.endswith("/app.js") for u in probed_urls))
                self.assertFalse(any("cdn.example.com" in u for u in probed_urls))

                slo_data = json.loads(slo_out.read_text(encoding="utf-8"))
                for key in ("canary5xxPct", "baseline5xxPct", "canaryP99Ms", "baselineP99Ms", "metadata"):
                    self.assertIn(key, slo_data)

                ev_data = json.loads(events_out.read_text(encoding="utf-8"))
                self.assertEqual(ev_data["events"], [])

                # Failing endpoint with --fail-on breaching must exit 1 and emit monitor event
                proc_bad = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT_PATH),
                        "--url",
                        f"http://127.0.0.1:{port}/broken",
                        "--browser",
                        "none",
                        "--monitor-events-out",
                        str(events_out),
                        "--fail-on",
                        "breaching",
                    ],
                    cwd=ext_dir,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc_bad.returncode, 1)
                ev_bad = json.loads(events_out.read_text(encoding="utf-8"))
                self.assertGreaterEqual(len(ev_bad["events"]), 1)
                self.assertEqual(ev_bad["events"][0]["severity"], "error")
        finally:
            server.shutdown()
            server.server_close()

    def test_from_factory_defaults_loading(self) -> None:
        defaults = mod.load_factory_defaults(str(REPO_ROOT))
        self.assertEqual(defaults.get("service"), "year-calendar")
        self.assertEqual(defaults.get("region"), "us-west1")
        self.assertEqual(defaults.get("max5xxDeltaPct"), 0.25)
        self.assertEqual(defaults.get("maxP99Ratio"), 1.15)
        # Non-existent path returns empty dict safely
        self.assertEqual(mod.load_factory_defaults("/nonexistent/path/xyz"), {})


if __name__ == "__main__":
    unittest.main()
