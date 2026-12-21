"""SessionStart hook: load scout's web rule into every Claude or Codex session.

A plugin's own CLAUDE.md is ignored, so the rule (rules/web-access.md) arrives as
additionalContext instead. Also points ~/.local/share/scout/current at this copy of the
plugin, so the commands `scout setup` put in ~/.local/bin follow plugin updates.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CURRENT = Path.home() / ".local" / "share" / "scout" / "current"
CONFIG = Path.home() / ".config" / "scout" / "config.toml"
NOT_SET_UP = (
    "Scout (the local web search plugin) is installed but not set up on this machine, so its "
    "SearXNG, Crawl4AI and Neko tools are missing. If a task needs the web, use the built-in "
    "web tools, and tell the user once that `/scout-setup` sets scout up."
)


def point_current_at_root():
    if CURRENT.is_symlink() and CURRENT.resolve() == ROOT:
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
    context = (
        (ROOT / "rules" / "web-access.md").read_text()
        if CONFIG.exists()
        else NOT_SET_UP
    )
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
