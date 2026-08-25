#!/usr/bin/env bash
# Copy the skill into user-level Codex / agents skill dirs.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/.agents/skills/session-supervisor"
mkdir -p "$HOME/.agents/skills" "$HOME/.codex/skills"
rm -rf "$HOME/.agents/skills/session-supervisor" "$HOME/.codex/skills/session-supervisor"
cp -R "$SRC" "$HOME/.agents/skills/session-supervisor"
cp -R "$SRC" "$HOME/.codex/skills/session-supervisor"
echo "installed:"
echo "  $HOME/.agents/skills/session-supervisor"
echo "  $HOME/.codex/skills/session-supervisor"
echo "restart Codex to load the skill"
