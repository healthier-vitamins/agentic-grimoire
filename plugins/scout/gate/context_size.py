"""Read an agent's current context size from its Claude Code transcript.

Shared by web_spend_warning.py and context_notice.py. Each model call re-reads the whole
context, so this number is what every next step costs.
"""

import json
from pathlib import Path

__all__ = ["context_tokens", "transcript_of"]

TRANSCRIPT_TAIL_BYTES = 512_000


def context_tokens(transcript):
    """Context size of the last model call in a transcript, 0 when unknown.

    Reads only the file's tail. Sums input_tokens + cache_read + cache_creation from the
    last line like {"type": "assistant", "message": {"usage": {...}}}.
    """
    if transcript is None or not transcript.exists():
        return 0
    with transcript.open("rb") as file:
        file.seek(max(0, transcript.stat().st_size - TRANSCRIPT_TAIL_BYTES))
        tail_lines = file.read().decode("utf-8", "replace").splitlines()
    for line in reversed(tail_lines):
        if '"usage"' not in line:
            continue
        try:
            usage = json.loads(line)["message"]["usage"]
        except (ValueError, KeyError, TypeError):
            continue  # the first tail line is usually cut mid-record
        return (
            usage.get("input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0)
        )
    return 0


def transcript_of(transcript_path, agent_id):
    """Main session: transcript_path. Subagent: <session>/subagents/agent-<id>.jsonl."""
    if not transcript_path:
        return None
    main_transcript = Path(transcript_path)
    if not agent_id:
        return main_transcript
    return main_transcript.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl"
