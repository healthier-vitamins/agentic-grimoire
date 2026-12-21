#!/usr/bin/env python3
"""Log every web tool call to ~/.claude/web-logs/web-YYYY-MM.jsonl for later analysis.

Runs as a PreToolUse / PostToolUse / PostToolUseFailure hook. Each line records the
tool tier (searxng, crawl4ai, neko, tinyfish, websearch, webfetch, condense), what was
asked (query or URL), and for results: response size, whether it looks empty, and any
block signal (CAPTCHA, bot challenge, rate limit). Pairing Pre and Post lines by
tool_use_id gives the duration. It never blocks the tool call: logging must not get in
the way, so any error only goes to stderr.
"""

import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

LOG_DIR = (
    Path.home()
    / (".codex" if os.environ.get("SCOUT_HOST") == "codex" else ".claude")
    / "web-logs"
)
MAX_INPUT_CHARS = 300
READ_TIERS = {"crawl4ai", "neko", "tinyfish", "webfetch", "condense"}
EMPTY_BELOW_CHARS = 200
# condense-url run as a command, not merely named (e.g. `which condense-url`).
CONDENSE_CALL = re.compile(r"(^|[;&|(]\s*)condense-url\s")

BLOCK_SIGNALS = {
    "captcha": r"captcha|select all squares|verify you are human|are you a robot",
    "bot_challenge": r"request unsuccessful|incapsula|just a moment\.\.\.|cf-chl|attention required",
    "rate_limited": r"too many requests|\b429\b|rate.?limit|suspended",
    "auth_required": r"authentication required|please log ?in|sign in to continue",
    # Error wording only: a bare "timeout" also matched setTimeout/waitForTimeout in the
    # Playwright code that Neko echoes back, flagging healthy calls.
    "timeout": r"TimeoutError|timed out|Timeout \d+ ?ms exceeded|ETIMEDOUT|ReadTimeout",
}


def tier_of(tool_name, tool_input):
    if tool_name.startswith("mcp__searxng__"):
        return "searxng"
    if tool_name.startswith("mcp__crawl4ai__"):
        return "crawl4ai"
    if re.match(r"mcp__neko[-_]browser", tool_name):  # Codex: mcp__neko_browser_2__
        return "neko"
    if tool_name.startswith("mcp__claude_ai_TinyFish__"):
        return "tinyfish"
    if tool_name == "WebSearch":
        return "websearch"
    if tool_name == "WebFetch":
        return "webfetch"
    if tool_name == "Bash" and CONDENSE_CALL.search(str(tool_input.get("command", ""))):
        return "condense"
    return None


def summarize_input(tool_input):
    for key in (
        "query",
        "url",
        "urls",
        "function",
        "code",
        "command",
        "element",
        "text",
    ):
        if key in tool_input:
            return {key: str(tool_input[key])[:MAX_INPUT_CHARS]}
    return {"input": json.dumps(tool_input)[:MAX_INPUT_CHARS]}


def response_text(response):
    if isinstance(response, str):
        return response
    if isinstance(response, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in response
        )
    if isinstance(response, dict):
        if "content" in response:
            return response_text(response["content"])
        return json.dumps(response)
    return str(response or "")


def main():
    event = json.load(sys.stdin)
    tool_name = event.get("tool_name", "")
    tool_input = event.get("tool_input") or {}
    tier = tier_of(tool_name, tool_input)
    if tier is None:
        return

    record = {
        "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "event": event.get("hook_event_name"),
        "session_id": event.get("session_id"),
        "tool_use_id": event.get("tool_use_id"),
        "tier": tier,
        "tool": tool_name,
        **summarize_input(tool_input),
    }
    if record["event"] == "PostToolUse":
        text = response_text(event.get("tool_response"))
        record["response_chars"] = len(text)
        record["empty"] = tier in READ_TIERS and len(text) < EMPTY_BELOW_CHARS
        record["block_signals"] = [
            name
            for name, pattern in BLOCK_SIGNALS.items()
            if re.search(pattern, text[:20000], re.IGNORECASE)
        ]
    elif record["event"] == "PostToolUseFailure":
        record["error"] = str(event.get("error") or event.get("tool_response") or "")[
            :500
        ]

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOG_DIR / f"web-{datetime.now():%Y-%m}.jsonl"
    with log_file.open("a") as log:
        log.write(json.dumps(record) + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - logging must never break a tool call
        print(f"web-log: {error}", file=sys.stderr)
