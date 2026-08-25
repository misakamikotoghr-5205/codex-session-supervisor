#!/usr/bin/env bash
# Copy or link the canonical skill body into host skill directories.
# Canonical: .agents/skills/session-supervisor/
# Never installs to ~/.cursor/skills-cursor/
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$REPO/.agents/skills/session-supervisor"
MODE="copy"
DO_PROJECT=0
DO_USER=0
PROJECT_ROOT=""
HOSTS="codex,cursor,claude,grok"

usage() {
  cat <<EOF
usage: install.sh [--project [DIR]] [--user] [--hosts codex,cursor,claude,grok] [--mode copy|link]

  --project [DIR]  install into DIR (default: this repo)
  --user           install into \$HOME skill dirs
  --hosts          comma list: codex,cursor,claude,grok
  --mode           copy (default) or link

With no --project/--user flags, both are installed.
Canonical body stays at .agents/skills/session-supervisor/. Copies must not drift;
prefer re-running this script over editing a copy.

Grok does not auto-read project .agents/skills — grok host installs .grok/skills.
Never writes ~/.cursor/skills-cursor/.
EOF
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      DO_PROJECT=1
      if [[ -n "${2:-}" && "$2" != -* ]]; then
        PROJECT_ROOT="$2"
        shift 2
      else
        PROJECT_ROOT="$REPO"
        shift
      fi
      ;;
    --user) DO_USER=1; shift ;;
    --hosts)
      if [[ -z "${2:-}" || "$2" == -* ]]; then usage; fi
      HOSTS="$2"
      shift 2
      ;;
    --mode)
      if [[ -z "${2:-}" || "$2" == -* ]]; then usage; fi
      MODE="$2"
      shift 2
      ;;
    -h|--help) usage ;;
    *) usage ;;
  esac
done

if [[ "$DO_PROJECT" -eq 0 && "$DO_USER" -eq 0 ]]; then
  DO_PROJECT=1
  DO_USER=1
  PROJECT_ROOT="${PROJECT_ROOT:-$REPO}"
fi

if [[ "$MODE" != "link" && "$MODE" != "copy" ]]; then
  echo "mode must be link or copy" >&2
  exit 2
fi

if [[ ! -d "$SRC" || ! -f "$SRC/SKILL.md" ]]; then
  echo "canonical skill missing: $SRC" >&2
  exit 1
fi

want_host() {
  local host="$1"
  [[ ",$HOSTS," == *",$host,"* ]]
}

install_one() {
  local dest="$1"
  if [[ "$dest" == "$SRC" ]]; then
    echo "  $dest (canonical)"
    return 0
  fi
  case "$dest" in
    */.cursor/skills-cursor/*|*/.cursor/skills-cursor)
      echo "refusing $dest (never ~/.cursor/skills-cursor/)" >&2
      return 1
      ;;
  esac
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  if [[ "$MODE" == "link" ]]; then
    local src="$SRC"
    if command -v realpath >/dev/null 2>&1; then
      src="$(realpath --relative-to="$(dirname "$dest")" "$SRC")"
    fi
    if ! ln -s "$src" "$dest" 2>/dev/null; then
      echo "symlink failed for $dest; copying" >&2
      cp -R "$SRC" "$dest"
    fi
  else
    cp -R "$SRC" "$dest"
  fi
  echo "  $dest"
}

echo "canonical: $SRC"
echo "hosts: $HOSTS"
echo "installed:"

if [[ "$DO_PROJECT" -eq 1 ]]; then
  PROJECT_ROOT="${PROJECT_ROOT:-$REPO}"
  echo "  $SRC (canonical)"
  if want_host cursor; then
    mkdir -p "$PROJECT_ROOT/.cursor/skills"
    install_one "$PROJECT_ROOT/.cursor/skills/session-supervisor"
  fi
  if want_host claude; then
    mkdir -p "$PROJECT_ROOT/.claude/skills"
    install_one "$PROJECT_ROOT/.claude/skills/session-supervisor"
  fi
  if want_host grok; then
    mkdir -p "$PROJECT_ROOT/.grok/skills"
    install_one "$PROJECT_ROOT/.grok/skills/session-supervisor"
  fi
  if want_host codex; then
    echo "  $PROJECT_ROOT/.agents/skills/session-supervisor (canonical / Codex)"
  fi
fi

if [[ "$DO_USER" -eq 1 ]]; then
  if want_host codex; then
    mkdir -p "$HOME/.agents/skills" "$HOME/.codex/skills"
    install_one "$HOME/.agents/skills/session-supervisor"
    install_one "$HOME/.codex/skills/session-supervisor"
  fi
  if want_host cursor; then
    mkdir -p "$HOME/.cursor/skills"
    install_one "$HOME/.cursor/skills/session-supervisor"
  fi
  if want_host claude; then
    mkdir -p "$HOME/.claude/skills"
    install_one "$HOME/.claude/skills/session-supervisor"
  fi
  if want_host grok; then
    mkdir -p "$HOME/.grok/skills"
    install_one "$HOME/.grok/skills/session-supervisor"
  fi
  echo "restart Codex / Cursor / Claude Code / Grok to load the skill"
fi
