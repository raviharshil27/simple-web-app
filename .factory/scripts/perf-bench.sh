#!/usr/bin/env bash
set -euo pipefail
# Thin wrapper delegating to plugin factory-perf engine when available.
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PLUGIN_PERF="/Users/hshah/.gemini/config/plugins/code-factory/skills/factory-perf/scripts/perf-bench.sh"
if [ -x "$PLUGIN_PERF" ] && [ "$#" -gt 0 ]; then
  exec "$PLUGIN_PERF" --repo "$REPO_ROOT" "$@"
fi
echo "[perf-bench.sh] simple-web-app"
echo 'perf benchmark placeholder (pass --baseline-metrics/--candidate-metrics in CI)'
