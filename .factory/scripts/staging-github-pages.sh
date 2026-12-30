#!/usr/bin/env bash
set -euo pipefail

# Project-specific Stage 11 CD Staging validator for simple-web-app (GitHub Pages).
# - Runs quick static verification
# - Deploys (or reuses) GitHub Pages workflow run for HEAD SHA
# - Resolves live GitHub Pages URL & checks HTTP 200 on core assets
# - Validates rendered DOM and captures desktop/mobile screenshots via Playwright (if installed)
#   or headless Google Chrome fallback
# - Writes staging-evidence.json and STAGING_REPORT.md into the release directory
#
# Usage:
#   ./.factory/scripts/staging-github-pages.sh [--release v0.2.0] [--skip-deploy]

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

RELEASE="${FACTORY_RELEASE:-}"
SKIP_DEPLOY=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --release) RELEASE="$2"; shift 2 ;;
    --skip-deploy) SKIP_DEPLOY=1; shift ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

# Resolve output directory
if [ -n "${FACTORY_RELEASE_DIR:-}" ]; then
  OUT_DIR="$FACTORY_RELEASE_DIR"
  if [ -z "$RELEASE" ]; then
    RELEASE="$(basename "$OUT_DIR")"
    RELEASE="${RELEASE#release-}"
  fi
elif [ -n "$RELEASE" ]; then
  OUT_DIR="${REPO_ROOT}/.factory/runs/release-${RELEASE}"
else
  LATEST_DIR="$(ls -dt "${REPO_ROOT}/.factory/runs"/release-* 2>/dev/null | head -n 1 || true)"
  if [ -n "$LATEST_DIR" ]; then
    OUT_DIR="$LATEST_DIR"
    RELEASE="$(basename "$OUT_DIR")"
    RELEASE="${RELEASE#release-}"
  else
    OUT_DIR="${REPO_ROOT}/.factory/runs/staging-latest"
    RELEASE="staging-latest"
  fi
fi

mkdir -p "${OUT_DIR}/screenshots"

echo "[staging-github-pages] Release=${RELEASE} OutDir=${OUT_DIR}"

# 1. Run quick static verification first
./.factory/scripts/verify.sh --quick

# 2. Resolve GitHub repo slug and HEAD SHA
REMOTE_URL="$(git remote get-url github-personal 2>/dev/null || git remote get-url origin 2>/dev/null || true)"
REPO_SLUG="$(python3 - "$REMOTE_URL" <<'PY'
import re, sys
url = sys.argv[1].strip()
m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?$", url)
print(m.group(1) if m else "raviharshil27/simple-web-app")
PY
)"
COMMIT_SHA="$(git rev-parse HEAD)"
SHORT_SHA="$(git rev-parse --short HEAD)"

echo "[staging-github-pages] Repo=${REPO_SLUG} HEAD=${SHORT_SHA}"

# 3. Deploy (or reuse existing completed run for HEAD) via GitHub Pages workflow
WORKFLOW_RUN_URL=""
WORKFLOW_RUN_ID=""
if [ "$SKIP_DEPLOY" -eq 0 ]; then
  if ! command -v gh >/dev/null 2>&1; then
    echo "ERROR: gh CLI is required for GitHub Pages deployment (or pass --skip-deploy)" >&2
    exit 1
  fi

  MATCH_JSON="$(gh run list -R "$REPO_SLUG" --workflow=pages.yml --limit 10 --json databaseId,headSha,status,conclusion,url)"
  ACTION_INFO="$(python3 - "$MATCH_JSON" "$COMMIT_SHA" <<'PY'
import json, sys
runs = json.loads(sys.argv[1])
sha = sys.argv[2]
for r in runs:
    if r.get("headSha") == sha:
        st = r.get("status", "")
        concl = r.get("conclusion", "")
        if st == "completed" and concl == "success":
            print(f"REUSE|{r.get('databaseId')}|{r.get('url')}")
            raise SystemExit(0)
        if st in ("queued", "in_progress", "waiting", "pending", "requested"):
            print(f"WAIT|{r.get('databaseId')}|{r.get('url')}")
            raise SystemExit(0)
print("TRIGGER||")
PY
)"
  ACTION="${ACTION_INFO%%|*}"
  REST="${ACTION_INFO#*|}"
  WORKFLOW_RUN_ID="${REST%%|*}"
  WORKFLOW_RUN_URL="${REST#*|}"

  if [ "$ACTION" = "TRIGGER" ]; then
    echo "[staging-github-pages] Triggering pages.yml for ${SHORT_SHA}..."
    gh workflow run pages.yml -R "$REPO_SLUG" --ref main
    # Wait briefly for the newly queued run to appear
    for _ in $(seq 1 15); do
      sleep 2
      RUN_LIST="$(gh run list -R "$REPO_SLUG" --workflow=pages.yml --limit 5 --json databaseId,headSha,status,conclusion,url)"
      FOUND="$(python3 - "$RUN_LIST" "$COMMIT_SHA" <<'PY'
import json, sys
runs = json.loads(sys.argv[1])
sha = sys.argv[2]
for r in runs:
    if r.get("headSha") == sha:
        print(f"{r.get('databaseId')}|{r.get('url')}")
        break
PY
)"
      if [ -n "$FOUND" ]; then
        WORKFLOW_RUN_ID="${FOUND%%|*}"
        WORKFLOW_RUN_URL="${FOUND#*|}"
        break
      fi
    done
    if [ -z "$WORKFLOW_RUN_ID" ]; then
      echo "ERROR: Could not locate triggered pages.yml run for ${SHORT_SHA}" >&2
      exit 1
    fi
    ACTION="WAIT"
  fi

  if [ "$ACTION" = "WAIT" ]; then
    echo "[staging-github-pages] Waiting for pages.yml run #${WORKFLOW_RUN_ID} (${WORKFLOW_RUN_URL})..."
    gh run watch "$WORKFLOW_RUN_ID" -R "$REPO_SLUG" --exit-status
  else
    echo "[staging-github-pages] Reusing completed pages.yml run #${WORKFLOW_RUN_ID} (${WORKFLOW_RUN_URL})"
  fi
fi

# 4. Resolve live GitHub Pages URL
PAGES_URL=""
if command -v gh >/dev/null 2>&1; then
  PAGES_URL="$(gh api "repos/${REPO_SLUG}/pages" --jq '.html_url' 2>/dev/null || true)"
fi
if [ -z "$PAGES_URL" ]; then
  OWNER="${REPO_SLUG%%/*}"
  REPO_NAME="${REPO_SLUG##*/}"
  PAGES_URL="https://${OWNER}.github.io/${REPO_NAME}/"
fi
case "$PAGES_URL" in
  */) ;;
  *) PAGES_URL="${PAGES_URL}/" ;;
esac
echo "[staging-github-pages] Staging URL: ${PAGES_URL}"

# 5. Verify HTTP 200 on core assets (with brief retry for CDN propagation)
HTTP_CHECKS_JSON="$(python3 - "$PAGES_URL" <<'PY'
import json, sys, time, urllib.request

base = sys.argv[1]
urls = [base, base + "style.css", base + "app.js"]
results = []
all_ok = True

for u in urls:
    status = 0
    err = ""
    for attempt in range(1, 7):
        try:
            req = urllib.request.Request(u, headers={"Cache-Control": "no-cache", "User-Agent": "code-factory-staging/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                status = resp.status
                body_len = len(resp.read())
                if status == 200 and body_len > 0:
                    err = ""
                    break
        except Exception as exc:
            err = str(exc)
        time.sleep(2 * attempt if attempt < 6 else 0)
    ok = (status == 200)
    if not ok:
        all_ok = False
    results.append({"url": u, "status": status, "ok": ok, "error": err or None})

print(json.dumps({"passed": all_ok, "results": results}))
if not all_ok:
    raise SystemExit(1)
PY
)"

# 6. Validate rendered DOM and capture screenshots
BROWSER_ENGINE=""
SCREENSHOTS_JSON="[]"
DOM_CHECKS_JSON="{}"

PLAYWRIGHT_PY=""
for cand in "${HOME}/venv/.venv3.12/bin/python" "python3"; do
  if [ -x "$cand" ] || command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import playwright" >/dev/null 2>&1; then
      PLAYWRIGHT_PY="$cand"
      break
    fi
  fi
done

if [ -n "$PLAYWRIGHT_PY" ]; then
  BROWSER_ENGINE="playwright"
  echo "[staging-github-pages] Capturing screenshots & verifying DOM with Playwright (${PLAYWRIGHT_PY})..."
  PW_OUT="$("$PLAYWRIGHT_PY" - "$PAGES_URL" "${OUT_DIR}/screenshots" <<'PY'
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

url = sys.argv[1]
shot_dir = Path(sys.argv[2])
console_errors = []
failed_requests = []
shots = []

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("requestfailed", lambda r: failed_requests.append(r.url))
    page.goto(url, wait_until="networkidle")

    month_count = page.locator("section.month").count()
    today_count = page.locator(".day.today").count()
    toggle_visible = page.locator("#theme-toggle").is_visible()
    initial_theme = page.locator("html").get_attribute("data-theme")

    p_dark = shot_dir / "staging-desktop-dark.png"
    page.screenshot(path=str(p_dark), full_page=True)
    shots.append(f"screenshots/{p_dark.name}")

    page.locator("#theme-toggle").click()
    toggled_theme = page.locator("html").get_attribute("data-theme")
    p_light = shot_dir / "staging-desktop-light.png"
    page.screenshot(path=str(p_light), full_page=True)
    shots.append(f"screenshots/{p_light.name}")

    ctx_m = browser.new_context(viewport={"width": 390, "height": 844})
    page_m = ctx_m.new_page()
    page_m.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page_m.on("requestfailed", lambda r: failed_requests.append(r.url))
    page_m.goto(url, wait_until="networkidle")
    p_mob = shot_dir / "staging-mobile-dark.png"
    page_m.screenshot(path=str(p_mob), full_page=True)
    shots.append(f"screenshots/{p_mob.name}")
    browser.close()

passed = (
    month_count == 12
    and today_count >= 1
    and toggle_visible
    and initial_theme == "dark"
    and toggled_theme == "light"
    and len(console_errors) == 0
    and len(failed_requests) == 0
)
print(json.dumps({
    "passed": passed,
    "domChecks": {
        "monthCount": month_count,
        "todayCount": today_count,
        "themeTogglePresent": toggle_visible,
        "themeSwitchVerified": (initial_theme == "dark" and toggled_theme == "light"),
        "consoleErrors": console_errors,
        "failedRequests": failed_requests,
    },
    "screenshots": shots,
}))
if not passed:
    raise SystemExit(1)
PY
)"
  DOM_CHECKS_JSON="$(python3 -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1])["domChecks"]))' "$PW_OUT")"
  SCREENSHOTS_JSON="$(python3 -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1])["screenshots"]))' "$PW_OUT")"
else
  CHROME_BIN=""
  for cand in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" "google-chrome" "chromium"; do
    if [ -x "$cand" ]; then
      CHROME_BIN="$cand"
      break
    elif command -v "$cand" >/dev/null 2>&1; then
      CHROME_BIN="$(command -v "$cand")"
      break
    fi
  done

  if [ -z "$CHROME_BIN" ]; then
    echo "ERROR: Neither Playwright nor headless Chrome/Chromium is available." >&2
    exit 1
  fi

  BROWSER_ENGINE="headless-chrome"
  CHROME_PROFILE="$(mktemp -d "${TMPDIR:-/tmp}/cf-staging-chrome.XXXXXX")"
  trap 'rm -rf "$CHROME_PROFILE"' EXIT

  echo "[staging-github-pages] Capturing screenshots & verifying DOM with headless Chrome..."
  DUMP_DOM="$("$CHROME_BIN" \
    --user-data-dir="$CHROME_PROFILE" \
    --headless=new \
    --disable-gpu \
    --no-sandbox \
    --hide-scrollbars \
    --virtual-time-budget=4000 \
    --dump-dom \
    "$PAGES_URL" 2>/dev/null)"

  DOM_CHECKS_JSON="$(python3 -c '
import json, re, sys
dom = sys.stdin.read()
month_count = len(re.findall(r"<section\s+class=\"month\"", dom))
today_count = len(re.findall(r"class=\"[^\"]*\bday\b[^\"]*\btoday\b", dom))
toggle_present = "id=\"theme-toggle\"" in dom
title_match = re.search(r"<title>(.*?)</title>", dom, flags=re.S)
title_text = title_match.group(1).strip() if title_match else ""
passed = (month_count == 12 and today_count >= 1 and toggle_present)
out = {
    "monthCount": month_count,
    "todayCount": today_count,
    "themeTogglePresent": toggle_present,
    "pageTitle": title_text,
    "passed": passed,
}
print(json.dumps(out))
if not passed:
    raise SystemExit(1)
' <<< "$DUMP_DOM")"

  DESK_PNG="${OUT_DIR}/screenshots/staging-desktop-dark.png"
  MOB_PNG="${OUT_DIR}/screenshots/staging-mobile-dark.png"

  "$CHROME_BIN" \
    --user-data-dir="$CHROME_PROFILE" \
    --headless=new \
    --disable-gpu \
    --no-sandbox \
    --hide-scrollbars \
    --virtual-time-budget=4000 \
    --window-size=1280,900 \
    --screenshot="$DESK_PNG" \
    "$PAGES_URL" >/dev/null 2>&1

  "$CHROME_BIN" \
    --user-data-dir="$CHROME_PROFILE" \
    --headless=new \
    --disable-gpu \
    --no-sandbox \
    --hide-scrollbars \
    --virtual-time-budget=4000 \
    --window-size=390,844 \
    --screenshot="$MOB_PNG" \
    "$PAGES_URL" >/dev/null 2>&1

  for shot in "$DESK_PNG" "$MOB_PNG"; do
    if [ ! -s "$shot" ]; then
      echo "ERROR: Screenshot missing or empty: $shot" >&2
      exit 1
    fi
    SIZE="$(wc -c < "$shot" | tr -d ' ')"
    if [ "$SIZE" -le 1024 ]; then
      echo "ERROR: Screenshot suspiciously small (${SIZE} bytes): $shot" >&2
      exit 1
    fi
  done

  SCREENSHOTS_JSON='["screenshots/staging-desktop-dark.png", "screenshots/staging-mobile-dark.png"]'
fi

# 7. Write staging-evidence.json and STAGING_REPORT.md
python3 - "$OUT_DIR" "$RELEASE" "$PAGES_URL" "$WORKFLOW_RUN_URL" "$COMMIT_SHA" "$BROWSER_ENGINE" "$HTTP_CHECKS_JSON" "$DOM_CHECKS_JSON" "$SCREENSHOTS_JSON" <<'PY'
import json, sys
from datetime import datetime, timezone
from pathlib import Path

out_dir = Path(sys.argv[1])
release = sys.argv[2]
staging_url = sys.argv[3]
workflow_url = sys.argv[4] or None
commit_sha = sys.argv[5]
browser_engine = sys.argv[6]
http_checks = json.loads(sys.argv[7])
dom_checks = json.loads(sys.argv[8])
screenshots = json.loads(sys.argv[9])
ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

shot_details = []
for rel in screenshots:
    p = out_dir / rel
    size_bytes = p.stat().st_size if p.is_file() else 0
    if size_bytes <= 1024:
        raise SystemExit(f"ERROR: Screenshot missing or too small: {p}")
    shot_details.append({"path": rel, "bytes": size_bytes})

evidence = {
    "stage": "CD_STAGING",
    "release": release,
    "environment": "staging",
    "provider": "github-pages",
    "timestamp": ts,
    "commitSha": commit_sha,
    "stagingUrl": staging_url,
    "workflowRunUrl": workflow_url,
    "browserEngine": browser_engine,
    "httpChecks": http_checks,
    "domChecks": dom_checks,
    "screenshots": [s["path"] for s in shot_details],
    "screenshotDetails": shot_details,
    "reportFile": "STAGING_REPORT.md",
    "passed": bool(http_checks.get("passed")) and bool(dom_checks.get("passed", True)),
}

(out_dir / "staging-evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")

http_rows = "\n".join(
    f"| `{r['url']}` | `{r['status']}` | {'PASS' if r['ok'] else 'FAIL'} |"
    for r in http_checks.get("results", [])
)
shot_md = "\n\n".join(
    f"### `{Path(s['path']).name}` ({s['bytes']} bytes)\n\n![{Path(s['path']).stem}]({s['path']})"
    for s in shot_details
)

report = f"""# CD Staging Report — {release} (GitHub Pages)

- **Timestamp:** `{ts}`
- **Environment:** `staging` (`github-pages`)
- **Staging URL:** [{staging_url}]({staging_url})
- **Workflow Run:** {f'[{workflow_url}]({workflow_url})' if workflow_url else 'skipped (`--skip-deploy`)'}
- **Commit SHA:** `{commit_sha}`
- **Browser Engine:** `{browser_engine}`
- **Overall Status:** `{'PASS' if evidence['passed'] else 'FAIL'}`

## HTTP Asset Checks

| URL | Status | Result |
| :--- | :--- | :--- |
{http_rows}

## DOM Verification Checks

```json
{json.dumps(dom_checks, indent=2)}
```

## Screenshots

{shot_md}
"""

(out_dir / "STAGING_REPORT.md").write_text(report, encoding="utf-8")
print(json.dumps(evidence, indent=2))
if not evidence["passed"]:
    raise SystemExit(1)
PY
