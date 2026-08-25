#!/usr/bin/env bash
# Create a .supervisor/<run-id>/ workspace from the skill templates.
set -euo pipefail

usage() {
  echo "usage: init_run.sh [--root DIR] [--run-id ID]" >&2
  exit 2
}

ROOT="."
RUN_ID=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --root)
      if [[ -z "${2:-}" || "$2" == -* ]]; then usage; fi
      ROOT="$2"
      shift 2
      ;;
    --run-id)
      if [[ -z "${2:-}" || "$2" == -* ]]; then usage; fi
      RUN_ID="$2"
      shift 2
      ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

if [[ -z "$RUN_ID" ]]; then
  RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TPL="$SKILL_DIR/templates"
DEST="$ROOT/.supervisor/$RUN_ID"

mkdir -p "$DEST/nodes" "$DEST/snapshots" "$DEST/chores" "$DEST/vendor-skills"

copy_tpl() {
  local src="$1"
  local dst="$2"
  if [[ -f "$dst" ]]; then
    return 0
  fi
  sed "s/REPLACE_RUN_ID/$RUN_ID/g" "$src" > "$dst"
}

copy_tpl "$TPL/OVERVIEW.md" "$DEST/OVERVIEW.md"
copy_tpl "$TPL/SEARCH_LOG.md" "$DEST/SEARCH_LOG.md"
copy_tpl "$TPL/FILE_INDEX.md" "$DEST/FILE_INDEX.md"
copy_tpl "$TPL/DIRECTIVES.md" "$DEST/DIRECTIVES.md"
copy_tpl "$TPL/UNDERSTANDING.md" "$DEST/UNDERSTANDING.md"
copy_tpl "$TPL/ROUTE.md" "$DEST/ROUTE.md"
copy_tpl "$TPL/LEDGER.md" "$DEST/LEDGER.md"

if [[ ! -f "$DEST/TARGET.md" ]]; then
  cat > "$DEST/TARGET.md" <<EOF
# Target

- kind:
- id:
- path_or_url:
- cwd:
- first_user_intent:
- excluded_self_ids:
- act_backend: cursor-cloud-api | send-to-agent | codex-exec-resume | claude-print-resume | grok-print-resume | none
- act_last: sent | queued | needs_host_tool | unavailable | skipped
- mode: auto
- schedule_host: auto | cursor-cloud | cursor | claude | grok-build | grok-bot | codex
- identified_at: $(date -u +%Y-%m-%dT%H:%M:%SZ)

Implemented kinds: codex-rollout | cursor-cloud | cursor-local | grok-bot | claude-project | grok-build | workspace-only
If no transcript is reachable or readable, set kind: workspace-only and say that here.
The worker tree does not have to be a git repo.
ACT: run scripts/act_session.py after writing DIRECTIVES.md. If the host cannot send, keep DIRECTIVES.md and record unavailable.
Auto (default): run scripts/auto_tick.py and self-wake. Manual: one tick and stop. Do not sleep 10 minutes.
Spine: scripts/spine.py history/fill/route/align/ledger. Local db: store.sqlite. Floor: 500 papers + 500 skills.
EOF
fi

echo "$DEST"
