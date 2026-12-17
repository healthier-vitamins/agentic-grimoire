#!/usr/bin/env bash
# Self-check for .githooks/pre-commit, with a fake codex. Run: .githooks/pre-commit.test.sh
hook="$(cd "$(dirname "$0")" && pwd)/pre-commit"
tmp=$(mktemp -d "${TMPDIR:-/tmp}/grimoire-hook.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"
cat > "$tmp/bin/codex" <<'FAKE'
#!/bin/sh
cat > "$FAKE_CODEX_PROMPT"
[ -n "$FAKE_CODEX_EDIT" ] && echo "- ported rule" >> guidelines/codex.md
exit 0
FAKE
chmod +x "$tmp/bin/codex"
export PATH="$tmp/bin:$PATH" FAKE_CODEX_PROMPT="$tmp/prompt.txt"

expect() { [ "$2" = "$3" ] && echo "ok   $1" || { echo "FAIL $1: got '$2', want '$3'"; failed=1; }; }

reset_repo() {
  rm -rf "$tmp/repo" "$FAKE_CODEX_PROMPT"
  git init -q --template= "$tmp/repo" && cd "$tmp/repo" || exit 1
  mkdir guidelines && echo "# Claude" > guidelines/claude.md && echo "# Codex" > guidelines/codex.md && echo a > README.md
  git add . && git -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -qm init
}

run_hook() { "$hook" > "$tmp/out.txt" 2>&1; echo $?; }

reset_repo
echo b >> README.md && git add README.md
expect "other files commit without codex" "$(run_hook)" "0"
expect "codex is not called for other files" "$([ -e "$FAKE_CODEX_PROMPT" ] && echo called || echo skipped)" "skipped"

reset_repo
echo "- new rule" >> guidelines/claude.md && echo "- new rule" >> guidelines/codex.md && git add guidelines
expect "claude.md staged with codex.md commits" "$(run_hook)" "0"

reset_repo
echo "- new rule" >> guidelines/claude.md && git add guidelines/claude.md
expect "claude.md alone stops the commit" "$(FAKE_CODEX_EDIT=1 run_hook)" "1"
expect "codex gets the staged claude.md diff" "$(grep -c '^+- new rule' "$FAKE_CODEX_PROMPT")" "1"
expect "codex's edit is left unstaged for review" "$(git status --short guidelines/codex.md)" " M guidelines/codex.md"
expect "message says to review and stage" "$(grep -c 'git diff guidelines/codex.md' "$tmp/out.txt")" "1"

reset_repo
echo "- claude only" >> guidelines/claude.md && git add guidelines/claude.md
expect "nothing to port still stops the commit" "$(run_hook)" "1"
expect "message offers the skip" "$(grep -c 'SKIP_CODEX_PORT=1' "$tmp/out.txt")" "1"
expect "skip lets the commit through" "$(SKIP_CODEX_PORT=1 run_hook)" "0"

reset_repo
echo "- new rule" >> guidelines/claude.md && git add guidelines/claude.md
expect "missing codex stops the commit" "$(PATH=/usr/bin:/bin run_hook)" "1"
expect "missing codex is named" "$(grep -c 'codex is not installed' "$tmp/out.txt")" "1"

exit "${failed:-0}"
