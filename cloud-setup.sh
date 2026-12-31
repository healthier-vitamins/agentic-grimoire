#!/usr/bin/env bash
# Cloud sessions start from a blank home folder, so nothing installed on your own computer reaches them.
# Installs the guidelines for Claude Code and Codex, and the grimoire plugin plus any named as arguments.
# Usage and where to paste it: README.md, "Optional: cloud sessions".
set -u

repo=healthier-vitamins/agentic-grimoire
start='<!-- AGENTIC-GRIMOIRE: MANAGED FILE -->'
end='<!-- END AGENTIC-GRIMOIRE: MANAGED FILE -->'

work=$(mktemp -d) || exit 0
trap 'rm -rf "$work"' EXIT

warn() { echo "cloud-setup: $*" >&2; }

# Same markers as the README's install prompts, so either one can update what the other wrote.
write_guidelines() {
  local source=$1 target=$2
  mkdir -p "$(dirname "$target")" && touch "$target" || return
  {
    awk -v start="$start" -v end="$end" '$0 == start {skip = 1} !skip {print} $0 == end {skip = 0}' "$target"
    echo "$start"
    cat "$source"
    echo "$end"
  } > "$work/merged" && cat "$work/merged" > "$target"
}

if git clone -q --depth 1 "https://github.com/$repo.git" "$work/repo"; then
  write_guidelines "$work/repo/guidelines/claude.md" "$HOME/.claude/CLAUDE.md" || warn "Claude guidelines not written"
  write_guidelines "$work/repo/guidelines/codex.md" "$HOME/.codex/AGENTS.md" || warn "Codex guidelines not written"
  mkdir -p "$HOME/.codex/agents" && cp "$work/repo"/agents/codex/*.toml "$HOME/.codex/agents/" || warn "Codex agents not written"
else
  warn "could not download $repo, guidelines not written"
fi

if command -v claude >/dev/null; then
  claude plugin marketplace add "$repo" || warn "Claude marketplace not added"
  for plugin in grimoire "$@"; do
    claude plugin install "$plugin@agentic-grimoire" || warn "Claude plugin $plugin not installed"
  done
fi
if command -v codex >/dev/null; then
  codex plugin marketplace add "$repo" || warn "Codex marketplace not added"
  for plugin in grimoire "$@"; do
    codex plugin add "$plugin@agentic-grimoire" || warn "Codex plugin $plugin not installed"
  done
fi

# A non-zero exit stops the whole session from starting, which is worse than starting without a skill.
exit 0
