"""Read an agent's current context size from its Claude Code or Codex transcript.

Shared by web_spend_warning.py and context_notice.py. Each model call re-reads the whole
context, so this number is what every next step costs.
"""

import json
import os
from pathlib import Path

__all__ = ["context_tokens", "transcript_of"]

TRANSCRIPT_TAIL_BYTES = 512_000


def context_tokens(transcript):
    """Context size of the last model call in a transcript, 0 when unknown.

    Reads only the file's tail, and takes the last line holding a size, in either format:

    Claude: {"type": "assistant", "message": {"usage": {...}}}, the sum of input_tokens,
    cache_read_input_tokens and cache_creation_input_tokens.
    Codex: {"payload": {"type": "token_count", "info": {"last_token_usage":
    {"input_tokens": 123}}}}, that number alone: it already includes the cached tokens.
    Codex's total_token_usage is not read, as it adds up every call of the session.
    """
    if transcript is None or not transcript.exists():
        return 0
    with transcript.open("rb") as file:
        file.seek(max(0, transcript.stat().st_size - TRANSCRIPT_TAIL_BYTES))
        tail_lines = file.read().decode("utf-8", "replace").splitlines()
    for line in reversed(tail_lines):
        tokens = _tokens_in_line(line)
        if tokens is not None:
            return tokens
    return 0


def _tokens_in_line(line):
    """Context size that one transcript line records, None when it records none."""
    if '"usage"' not in line and '"token_count"' not in line:
        return None
    try:
        record = json.loads(line)
        if "payload" in record:  # only Codex lines have one
            if record["payload"]["type"] != "token_count":
                return None
            return record["payload"]["info"]["last_token_usage"]["input_tokens"]
        usage = record["message"]["usage"]
    except (ValueError, KeyError, TypeError):
        return None  # the first tail line is usually cut mid-record; Codex's info can be null
    return (
        usage.get("input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0)
    )


def transcript_of(transcript_path, agent_id):
    """The calling agent's own transcript.

    Claude: transcript_path for the main session; a subagent, which is handed its parent's
    path, has <session>/subagents/agent-<id>.jsonl.
    Codex: transcript_path, as every agent, subagents included, is handed its own.
    """
    if not transcript_path:
        return None
    main_transcript = Path(transcript_path)
    if not agent_id or os.environ.get("SCOUT_HOST") == "codex":
        return main_transcript
    return main_transcript.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl"
