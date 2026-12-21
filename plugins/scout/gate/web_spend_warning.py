#!/usr/bin/env python3
"""Warn when web calls in one agent have re-read a lot of context.

PostToolUse hook on the web tools. Each model call re-reads the agent's whole context,
so the cost of a run of web calls is roughly calls x context size. This hook adds the
agent's current context size to a running total per agent (the main session and each
subagent count apart), and each time the total crosses another WARN_STEP_TOKENS it adds
a note to the tool result asking Claude to batch repeated per-item steps.

    context 400k  ->  warns after about 12 web calls
    context  20k  ->  warns after about 250 web calls

It never blocks: per-item calls are right when each item needs fresh judgement.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context_size import context_tokens, transcript_of

__all__ = ["main", "record_call"]

WARN_STEP_TOKENS = 5_000_000
WINDOW_TOKENS = 190_000_000  # one 5-hour window, measured 2026-12-01
STATE_DIR = Path.home() / ".cache" / "web-gate" / "spend"


def main():
    event = json.load(sys.stdin)
    agent_id = event.get("agent_id")
    transcript = transcript_of(event.get("transcript_path"), agent_id)
    warning = record_call(
        f"{event.get('session_id')}-{agent_id or 'main'}",
        context_tokens(transcript),
        "subagent" if agent_id else "session",
    )
    if warning:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": warning,
                    }
                }
            )
        )


def record_call(agent_key, context_now, agent_kind):
    """Add one web call to the agent's total; return a warning text or None.

    State file per agent: {"web_calls": 13, "tokens_reread": 5_200_000, "warnings": 1}.
    """
    state_file = STATE_DIR / f"{agent_key}.json"
    state = {"web_calls": 0, "tokens_reread": 0, "warnings": 0}
    if state_file.exists():
        state = json.loads(state_file.read_text())
    state["web_calls"] += 1
    state["tokens_reread"] += context_now
    steps_crossed = state["tokens_reread"] // WARN_STEP_TOKENS
    should_warn = steps_crossed > state["warnings"]
    state["warnings"] = steps_crossed
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state))
    if not should_warn:
        return None
    share_of_window = state["tokens_reread"] / WINDOW_TOKENS
    return (
        f"Spend check: web calls in this {agent_kind} have re-read about "
        f"{state['tokens_reread'] / 1e6:.0f}M tokens ({state['web_calls']} calls, "
        f"context now {context_now / 1000:.0f}k, {share_of_window:.0%} of a 5-hour window). "
        "If these calls repeat one step per item, stop and batch them: one loop in one "
        "call (browser_run_code, a script, web-facts), or fresh subagents of 5 to 8 items "
        "that write results to a file. If each call needs its own judgement, carry on."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - a warning hook must never break a tool call
        print(f"web_spend_warning: {error}", file=sys.stderr)
