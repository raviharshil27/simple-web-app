#!/usr/bin/env bash
# SessionStart hook: load the per-user .env and tell the agent who it's working with.
# Stdout becomes session context; exports go to $CLAUDE_ENV_FILE so every Bash call sees them.
# Written for bash 3.2, so it runs on a stock macOS.
ws="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
env_file="$ws/.env"
title="$(python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); print(c.get("title") or c.get("name"))' "$ws/factory.json" 2>/dev/null || echo factory)"

if [[ ! -f "$env_file" ]]; then
  echo "$title factory setup REQUIRED: there is no .env at the workspace root, so you don't know who you're working with."
  echo "On your first turn, whatever the user asked, run the software-factory:factory-setup skill first"
  echo "(ask for their name and email, write .env, check the repo checkout). Tell the user you're doing this,"
  echo "then go back to their request."
  exit 0
fi

# Keep values the caller already set: a factory worker sets FACTORY_REPO to its own worktree.
vars=(FACTORY_USER_NAME FACTORY_USER_EMAIL FACTORY_WORKSPACE FACTORY_REPO JIRA_TOKEN JIRA_EMAIL JIRA_API_TOKEN)
preset=()
for v in "${vars[@]}"; do [[ -n "${!v:-}" ]] && preset+=("$v=${!v}"); done
set -a; . "$env_file"; set +a
for kv in ${preset[@]+"${preset[@]}"}; do printf -v "${kv%%=*}" '%s' "${kv#*=}"; done
: "${FACTORY_WORKSPACE:=$ws}"
# Where the code is, in the order the factory CLI uses: FACTORY_REPO (.env, or a woken session),
# the repo an embedded workspace sits in, repo.path when it exists here, then the managed clone.
repo_note=""
# An embedded workspace's repo is the one it sits in, whatever .env says (the CLI does the same).
# A woken worker's own FACTORY_REPO (its worktree) is kept.
repo_preset=0
for kv in ${preset[@]+"${preset[@]}"}; do [[ "${kv%%=*}" == FACTORY_REPO ]] && repo_preset=1; done
layout="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("layout") or "companion")' "$ws/factory.json" 2>/dev/null)"
if [[ "$layout" == embedded && $repo_preset == 0 ]]; then
  FACTORY_REPO="$(dirname "$ws")"; repo_note=embedded
elif [[ -n "${FACTORY_REPO:-}" && "$FACTORY_REPO" != /* ]]; then
  FACTORY_REPO="$ws/$FACTORY_REPO"
fi
if [[ -z "${FACTORY_REPO:-}" ]]; then
  IFS=$'\t' read -r FACTORY_REPO repo_note < <(python3 - "$ws" <<'PY' 2>/dev/null
import json, os, sys
ws = sys.argv[1]
c = json.load(open(os.path.join(ws, "factory.json")))
repo = c.get("repo") or {}
if c.get("layout") == "embedded":
    print(os.path.dirname(ws) + "\tembedded"); raise SystemExit
p = os.path.expandvars(os.path.expanduser(repo.get("path") or ""))
if p and not os.path.isabs(p):
    p = os.path.normpath(os.path.join(ws, p))
if p and (os.path.exists(os.path.join(p, ".git")) or not repo.get("remote")):
    print(p + "\tlocal"); raise SystemExit
if repo.get("remote"):
    home = os.environ.get("FACTORY_HOME")
    cache = os.path.join(home, "cache") if home else os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "software-factory")
    print(os.path.join(cache, c["name"], "repo") + "\tmanaged")
PY
)
fi

# `factory wake` sets FACTORY_NO_SECRETS=1 for a session that reads untrusted input (the context
# role): drop the secrets and unset them in every Bash call.
secrets=(JIRA_TOKEN JIRA_EMAIL JIRA_API_TOKEN GH_TOKEN GITHUB_TOKEN)
if [[ "${FACTORY_NO_SECRETS:-}" == 1 ]]; then
  unset "${secrets[@]}"
  [[ -n "${CLAUDE_ENV_FILE:-}" ]] && printf 'unset %s\n' "${secrets[@]}" >> "$CLAUDE_ENV_FILE"
  vars=(FACTORY_USER_NAME FACTORY_USER_EMAIL FACTORY_WORKSPACE FACTORY_REPO)
fi

if [[ -n "${CLAUDE_ENV_FILE:-}" ]]; then
  for v in "${vars[@]}"; do
    [[ -n "${!v:-}" ]] && printf 'export %s=%q\n' "$v" "${!v}" >> "$CLAUDE_ENV_FILE"
  done
fi

echo "$title factory: you are working with ${FACTORY_USER_NAME:-<FACTORY_USER_NAME unset>} (${FACTORY_USER_EMAIL:-<FACTORY_USER_EMAIL unset>})."
echo "- workspace: $FACTORY_WORKSPACE"
missing=0
if [[ -e "${FACTORY_REPO:-/nonexistent}/.git" ]]; then
  case "$repo_note" in
    managed)  echo "- repo: $FACTORY_REPO (the factory's managed clone of the remote; you pull it with: factory repo sync)" ;;
    embedded) echo "- repo: $FACTORY_REPO (this workspace is embedded in it, at $(basename "$ws")/)" ;;
    *)        echo "- repo: $FACTORY_REPO" ;;
  esac
  echo "  Work on the code there (or in your own worktree, if you are a woken worker), never in a fresh clone."
elif [[ "$repo_note" == managed ]]; then
  echo "- repo: not cloned yet. You run: factory repo clone (the factory keeps its own clone of the remote), or set FACTORY_REPO in .env to the user's."
  missing=1
else echo "- repo: NOT FOUND at ${FACTORY_REPO:-<unset>}"; missing=1; fi
if ! command -v factory >/dev/null 2>&1; then
  echo "- the factory CLI is not on PATH. Enable the software-factory plugin, or run its install.sh."
fi
# Where the gate dashboard runs: its status file under the factory's private state (the CLI
# writes it at start). Only a live process on an open port counts.
python3 - "$ws" <<'PY' 2>/dev/null || true
import json, os, socket, sys
ws = sys.argv[1]
name = json.load(open(os.path.join(ws, "factory.json")))["name"]
# The same rule as the CLI's config_home(); tests/test_dash.py checks that the two agree.
home = os.path.expanduser(os.environ.get("FACTORY_HOME") or "") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "software-factory")
try:
    st = json.load(open(os.path.join(home, "factories", name, "dash.json")))
    os.kill(int(st["pid"]), 0)
    socket.create_connection(("127.0.0.1" if st["host"] in ("0.0.0.0", "") else st["host"], int(st["port"])), timeout=1).close()
    host = socket.gethostname() if st["host"] == "0.0.0.0" else st["host"]
    how = "HTTPS, password sign-in" if st.get("remote") else "a sign-in link: factory dash link"
    print(f"- dashboard: {st['scheme']}://{host}:{st['port']}/ (port {st['port']}; {how})")
except Exception:
    print("- dashboard: not running. If the user asks for it, you start it: `factory dash` (port 8787, or the next free one).")
PY
[[ -z "${FACTORY_USER_NAME:-}" || -z "${FACTORY_USER_EMAIL:-}" ]] && missing=1
# Where the board stands, for the user's own session (a background agent has its own task).
if [[ -z "${FACTORY_SESSION:-}" ]]; then
  # Tasks only: a Story note says "**Type:** Story" on its metadata line.
  tasks() { for f in "$ws/Tasks/$1"/*.md; do [[ -e "$f" ]] && ! grep -q '\*\*Type:\*\* Story' "$f" && echo "$f"; done; }
  count() { tasks "$1" | wc -l | tr -d ' '; }
  echo "- board (tasks): $(count TODO) to do, $(count "In Progress") in progress, $(count Blocked) blocked, $(count Done) done"
  tasks "In Progress" | while IFS= read -r f; do echo "  in progress: $(basename "$f" .md)"; done
  echo "The user works in plain English and doesn't type factory commands: you run them. Follow"
  echo "\"How a session goes\" in CLAUDE.md: if they open without a request, tell them where things"
  echo "stand and propose the next step; end each reply with what comes next; and when they sign"
  echo "off, remind them to type /end before /exit."
fi
if (( missing )); then
  echo "Factory setup INCOMPLETE: on your first turn, tell the user what's missing and run the"
  echo "software-factory:factory-setup skill to fix .env or the repo path, then go back to their request."
fi
exit 0
