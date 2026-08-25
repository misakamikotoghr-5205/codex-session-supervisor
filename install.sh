#!/usr/bin/env bash
# Link or copy the canonical skill body into host skill directories.
# Canonical: .agents/skills/session-supervisor/
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$REPO/.agents/skills/session-supervisor"
MODE="link"
DO_PROJECT=0
DO_USER=0

usage() {
  cat <<EOF
usage: install.sh [--project] [--user] [--mode link|copy]

  --project  install into this repo (.cursor/.claude/.grok/skills)
  --user     install into \$HOME skill dirs
  --mode     link (default) or copy

With no --project/--user flags, both are installed.
EOF
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project) DO_PROJECT=1; shift ;;
    --user) DO_USER=1; shift ;;
    --mode)
      MODE="${2:-}"
      shift 2
      ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

if [[ "$DO_PROJECT" -eq 0 && "$DO_USER" -eq 0 ]]; then
  DO_PROJECT=1
  DO_USER=1
fi

if [[ "$MODE" != "link" && "$MODE" != "copy" ]]; then
  echo "mode must be link or copy" >&2
  exit 2
fi

if [[ ! -d "$SRC" || ! -f "$SRC/SKILL.md" ]]; then
  echo "canonical skill missing: $SRC" >&2
  exit 1
fi

install_one() {
  local dest="$1"
  if [[ "$dest" == "$SRC" ]]; then
    echo "  $dest (canonical)"
    return 0
  fi
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  if [[ "$MODE" == "copy" ]]; then
    cp -R "$SRC" "$dest"
  else
    local src="$SRC"
    if command -v realpath >/dev/null 2>&1; then
      src="$(realpath --relative-to="$(dirname "$dest")" "$SRC")"
    fi
    if ! ln -s "$src" "$dest" 2>/dev/null; then
      echo "symlink failed for $dest; copying" >&2
      cp -R "$SRC" "$dest"
    fi
  fi
  echo "  $dest"
}

echo "canonical: $SRC"
echo "installed:"

if [[ "$DO_PROJECT" -eq 1 ]]; then
  echo "  $SRC (canonical)"
  mkdir -p "$REPO/.cursor/skills" "$REPO/.claude/skills" "$REPO/.grok/skills"
  install_one "$REPO/.cursor/skills/session-supervisor"
  install_one "$REPO/.claude/skills/session-supervisor"
  install_one "$REPO/.grok/skills/session-supervisor"
fi

if [[ "$DO_USER" -eq 1 ]]; then
  mkdir -p "$HOME/.agents/skills" "$HOME/.codex/skills" "$HOME/.cursor/skills" \
    "$HOME/.claude/skills" "$HOME/.grok/skills"
  install_one "$HOME/.agents/skills/session-supervisor"
  install_one "$HOME/.codex/skills/session-supervisor"
  install_one "$HOME/.cursor/skills/session-supervisor"
  install_one "$HOME/.claude/skills/session-supervisor"
  install_one "$HOME/.grok/skills/session-supervisor"
  echo "restart Codex / Cursor / Claude Code / Grok to load the skill"
fi
