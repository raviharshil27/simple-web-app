#!/usr/bin/env bash
set -euo pipefail
# Sanctioned deterministic rollout actuator (adapter: github-actions)
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PLUGIN_ROLLOUT="/Users/hshah/.gemini/config/plugins/code-factory/skills/factory-rollout/scripts/rollout-controller.sh"
if [ -x "$PLUGIN_ROLLOUT" ]; then
  exec "$PLUGIN_ROLLOUT" --repo "$REPO_ROOT" "$@"
fi
echo "ERROR: plugin rollout-controller.sh not found at $PLUGIN_ROLLOUT" >&2
exit 1
