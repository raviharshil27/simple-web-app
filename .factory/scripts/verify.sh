#!/usr/bin/env bash
set -euo pipefail

# Single-command deterministic verification harness for simple-web-app
# Modes: --quick (default) | --full | --holdout

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MODE="${1:---quick}"
cd "$REPO_ROOT"

run_quick() {
  for f in index.html style.css app.js; do
    if [ ! -f "$f" ]; then
      echo "ERROR: Missing required file: $f" >&2
      exit 1
    fi
  done
  python3 .claude/skills/html-verifier/scripts/verify_html.py index.html
  if command -v node >/dev/null 2>&1; then
    node --check app.js
    echo "JS syntax check passed: app.js"
  else
    echo "WARN: node not found; skipping JS syntax check" >&2
  fi
}

case "$MODE" in
  --quick)
    echo "[verify.sh --quick] simple-web-app"
    run_quick
    ;;
  --full)
    echo "[verify.sh --full] simple-web-app"
    run_quick
    python3 - <<'PY'
import json
import re
from pathlib import Path

factory_json = Path(".factory/factory.json")
json.loads(factory_json.read_text(encoding="utf-8"))
print("JSON check passed: .factory/factory.json")

raw_css = Path("style.css").read_text(encoding="utf-8")
css = re.sub(r"/\*.*?\*/", "", raw_css, flags=re.S)

open_braces = css.count("{")
close_braces = css.count("}")
if open_braces != close_braces:
    raise SystemExit(f"ERROR: Unbalanced braces in style.css ({{={open_braces}, }}={close_braces})")

required_vars = [
    "--bg",
    "--card",
    "--text",
    "--muted",
    "--border",
    "--accent",
    "--weekend",
    "--today-bg",
    "--today-text",
]

theme_pattern = re.compile(r'\[data-theme="([^"]+)"\]\s*\{([^}]*)\}', flags=re.S)
themes = {m.group(1): m.group(2) for m in theme_pattern.finditer(css)}
for theme_name in ("dark", "light"):
    if theme_name not in themes:
        raise SystemExit(f'ERROR: Missing [data-theme="{theme_name}"] block in style.css')
    block = themes[theme_name]
    missing = [v for v in required_vars if re.search(rf"{re.escape(v)}\s*:", block) is None]
    if missing:
        raise SystemExit(f'ERROR: Theme "{theme_name}" missing variables: {", ".join(missing)}')

outside_themes = theme_pattern.sub("", css)
color_pattern = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(")
hits = color_pattern.findall(outside_themes)
if hits:
    raise SystemExit(f"ERROR: Hardcoded color(s) found outside [data-theme] blocks in style.css: {', '.join(hits)}")

print(f"CSS theme contract check passed: themes={sorted(themes.keys())}, no hardcoded colors outside theme blocks")
PY
    ;;
  --holdout)
    echo "[verify.sh --holdout] simple-web-app"
    HOLDOUT_DIR="${REPO_ROOT}/.factory/holdout"
    if [ ! -d "$HOLDOUT_DIR" ]; then
      echo "[verify.sh --holdout] No holdout directory present; skipping."
      exit 0
    fi
    FAIL=0
    COUNT=0
    for script in "$HOLDOUT_DIR"/*.sh; do
      [ -f "$script" ] || continue
      COUNT=$((COUNT + 1))
      if ! bash "$script" "${2:-$REPO_ROOT}" >/dev/null 2>&1; then
        echo "HOLDOUT_SYMPTOM: Check #${COUNT} failed behavioral contract" >&2
        FAIL=1
      fi
    done
    for pytest_file in "$HOLDOUT_DIR"/test_*.py; do
      [ -f "$pytest_file" ] || continue
      COUNT=$((COUNT + 1))
      if ! python3 "$pytest_file" >/dev/null 2>&1; then
        echo "HOLDOUT_SYMPTOM: Check #${COUNT} failed behavioral contract" >&2
        FAIL=1
      fi
    done
    if [ "$COUNT" -eq 0 ]; then
      echo "[verify.sh --holdout] No executable holdout checks found."
      exit 0
    fi
    exit "$FAIL"
    ;;
  *)
    echo "Usage: $0 [--quick | --full | --holdout [target-worktree]]" >&2
    exit 2
    ;;
esac
