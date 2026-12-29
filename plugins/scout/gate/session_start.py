"""SessionStart hook: load scout's web rule into every Claude or Codex session.

A plugin's own CLAUDE.md is ignored, and Claude and Codex both cut a long hook text to a preview.
So `scout setup` links the rule (rules/web-access.md) into ~/.claude/rules, which Claude loads
whole, subagents included; where that link is missing, as in Codex, this hook says to read the
file. Also points ~/.local/share/scout/current at this copy of the
plugin, so the commands `scout setup` put in ~/.local/bin follow plugin updates. A retired copy
(Claude Code leaves `.orphaned_at` in its folder) only repairs a missing or broken link.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CURRENT = Path.home() / ".local" / "share" / "scout" / "current"
RULE_LINK = Path.home() / ".claude" / "rules" / "scout-web-access.md"
CONFIG = Path.home() / ".config" / "scout" / "config.toml"
READ_THE_RULE = (
    f"Before your first web search or page read in this session, read all of {CURRENT}/rules/"
    "web-access.md and follow it: it sets which search and reading tools to use, in what order, "
    "and the safety rules for the signed-in browser."
)
NOT_SET_UP = (
    "Scout (the local web search plugin) is installed but not set up on this machine, so its "
    "SearXNG, Crawl4AI and Neko tools are missing. If a task needs the web, use the built-in "
    "web tools, and tell the user once that `/scout-setup` sets scout up."
)


def point_current_at_root():
    if CURRENT.is_symlink() and CURRENT.resolve() == ROOT:
        return
    # A session begun on a since-retired version reruns that copy's hook on resume or compaction.
    # CURRENT.exists() follows the link, so a broken link is still repaired.
    if (ROOT / ".orphaned_at").exists() and CURRENT.exists():
        return
    CURRENT.parent.mkdir(parents=True, exist_ok=True)
    temporary = CURRENT.with_name("current.new")
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(ROOT)
    os.replace(temporary, CURRENT)


def main():
    sys.stdin.read()
    try:
        point_current_at_root()
    except OSError:
        pass  # the commands keep their last target; the rule still loads
    if os.environ.get("SCOUT_HOST") != "codex" and RULE_LINK.exists():
        return
    context = READ_THE_RULE if CONFIG.exists() else NOT_SET_UP
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": context,
                }
            }
        )
    )


if __name__ == "__main__":
    main()
