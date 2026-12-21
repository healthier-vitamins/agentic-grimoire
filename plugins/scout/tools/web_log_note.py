#!/usr/bin/env python3
"""Append Claude's end-of-task note to the web log (the part hooks can't see: why and how it went).

Usage: web-log-note --task "..." --answered-by neko --fallbacks "crawl4ai empty -> neko" \
                    --why "..." --login-needed no --result answered
"""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

LOG_DIR = (
    Path.home()
    / (".codex" if os.environ.get("SCOUT_HOST") == "codex" else ".claude")
    / "web-logs"
)

parser = argparse.ArgumentParser(
    description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
)
parser.add_argument("--task", required=True, help="what the user asked, in one line")
parser.add_argument(
    "--answered-by",
    required=True,
    help="tier that produced the answer, e.g. crawl4ai, neko, websearch",
)
parser.add_argument(
    "--fallbacks",
    default="",
    help="chain of fallbacks and their triggers, e.g. 'crawl4ai empty -> neko'",
)
parser.add_argument("--why", default="", help="reasoning behind the tool choices")
parser.add_argument("--login-needed", choices=["yes", "no", "skipped"], default="no")
parser.add_argument(
    "--result", choices=["answered", "partial", "failed"], required=True
)
args = parser.parse_args()

record = {
    "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
    "event": "TaskNote",
    "session_id": os.environ.get("CLAUDE_CODE_SESSION_ID"),
    "task": args.task[:300],
    "answered_by": args.answered_by,
    "fallbacks": args.fallbacks[:300],
    "why": args.why[:500],
    "login_needed": args.login_needed,
    "result": args.result,
}
LOG_DIR.mkdir(parents=True, exist_ok=True)
with (LOG_DIR / f"web-{datetime.now():%Y-%m}.jsonl").open("a") as log:
    log.write(json.dumps(record) + "\n")
