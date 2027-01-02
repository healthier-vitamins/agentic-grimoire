#!/usr/bin/env python3
"""Append an agent's note to the web log (the part hooks can't see: why, and how it went).

Usage: web-log-note --step "searching the register first, because it would hold the licence date" \\
                    --from memory
       web-log-note --task "..." --answered-by neko --fallbacks "crawl4ai empty -> neko" \
                    --why "..." --stopped-because "..." --login-needed no --result answered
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
MAX_STEP_CHARS = 1500  # the first note holds terms and three drafts

parser = argparse.ArgumentParser(
    description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
)
parser.add_argument(
    "--step", help="a note during the work: the next search or change of plan, and why"
)
parser.add_argument(
    "--from",
    dest="terms_from",
    choices=["question", "memory", "page"],
    help="with --step: where the next search's terms came from",
)
parser.add_argument("--task", help="what the user asked, in one line")
parser.add_argument(
    "--answered-by",
    help="tier that produced the answer, e.g. crawl4ai, neko, websearch",
)
parser.add_argument(
    "--fallbacks",
    default="",
    help="chain of fallbacks and their triggers, e.g. 'crawl4ai empty -> neko'",
)
parser.add_argument("--why", default="", help="reasoning behind the tool choices")
parser.add_argument("--stopped-because", default="", help="why the research ended")
parser.add_argument("--login-needed", choices=["yes", "no", "skipped"], default="no")
parser.add_argument("--result", choices=["answered", "partial", "failed"])
args = parser.parse_args()
if not args.step and not (args.task and args.answered_by and args.result):
    parser.error("give --step, or --task, --answered-by and --result")

record = {
    "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
    "session_id": os.environ.get("CLAUDE_CODE_SESSION_ID")
    or os.environ.get("CODEX_THREAD_ID"),
}
if args.step:
    record |= {
        "event": "StepNote",
        "note": args.step[:MAX_STEP_CHARS],
        "terms_from": args.terms_from,
    }
else:
    record |= {
        "event": "TaskNote",
        "task": args.task[:300],
        "answered_by": args.answered_by,
        "fallbacks": args.fallbacks[:300],
        "why": args.why[:500],
        "stopped_because": args.stopped_because[:300],
        "login_needed": args.login_needed,
        "result": args.result,
    }
LOG_DIR.mkdir(parents=True, exist_ok=True)
with (LOG_DIR / f"web-{datetime.now():%Y-%m}.jsonl").open("a") as log:
    log.write(json.dumps(record) + "\n")
