#!/usr/bin/env python3
"""Move very large web tool results out of the context and into a file.

PostToolUse hook on the web MCP tools (SearXNG, Crawl4AI, Neko, TinyFish). A result
over CAP_ABOVE_CHARS is saved whole to SPILL_DIR, and Claude gets the first
KEEP_CHARS plus a header naming the file. Every later call re-reads what stays in the
context, so a 50K page read once costs 50K on each of the following calls.

    52,000-char page  ->  "[Result was 52,000 chars ... Full text: <path> ...]"
                          + first 20,000 chars

Results under the cap pass untouched. Image parts (screenshots) are kept as they are.
Other hooks (web_gate's cache, web-log) see the original result, not this one.
"""

import json
import sys
from pathlib import Path

__all__ = ["capped_output", "main"]

CAP_ABOVE_CHARS = 30_000
KEEP_CHARS = 20_000
SPILL_DIR = Path.home() / ".cache" / "web-gate" / "spill"
MAX_SPILL_BYTES = 50_000_000  # about 1,000 large pages


def main():
    event = json.load(sys.stdin)
    updated = capped_output(
        event.get("tool_response"), event.get("tool_use_id") or "result"
    )
    if updated is not None:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "updatedToolOutput": updated,
                    }
                }
            )
        )


def capped_output(tool_response, tool_use_id):
    """Return the shortened tool_response, or None when it stays as it is.

    MCP shape kept: [{"type": "text", "text": "..."}, {"type": "image", ...}] becomes
    [{"type": "text", "text": "<header + first KEEP_CHARS>"}, {"type": "image", ...}].
    A shape this does not know (no text parts) is left alone rather than guessed at.
    """
    full_text = _text_of(tool_response)
    if len(full_text) <= CAP_ABOVE_CHARS:
        return None
    spill_file = _spill(full_text, tool_use_id)
    header = (
        f"[Result was {len(full_text):,} chars; the first {KEEP_CHARS:,} follow. "
        f"Full text: {spill_file}. If the answer is not below, Read that file "
        f"(offset/limit) or search it with rg.]\n\n"
    )
    return _with_text(tool_response, header + full_text[:KEEP_CHARS])


def _text_of(response):
    if isinstance(response, str):
        return response
    if isinstance(response, list):
        return "".join(
            part.get("text", "")
            for part in response
            if isinstance(part, dict) and part.get("type") == "text"
        )
    if isinstance(response, dict) and "content" in response:
        return _text_of(response["content"])
    return ""


def _spill(full_text, tool_use_id):
    SPILL_DIR.mkdir(parents=True, exist_ok=True)
    spill_file = SPILL_DIR / f"{tool_use_id}.txt"
    spill_file.write_text(full_text)
    _trim_spill_dir()
    return spill_file


def _trim_spill_dir():
    """Delete the oldest spill files until the folder is under MAX_SPILL_BYTES."""
    spill_files = sorted(SPILL_DIR.glob("*.txt"), key=lambda path: path.stat().st_mtime)
    total_bytes = sum(path.stat().st_size for path in spill_files)
    for oldest in spill_files:
        if total_bytes <= MAX_SPILL_BYTES:
            break
        total_bytes -= oldest.stat().st_size
        oldest.unlink()


def _with_text(response, new_text):
    if isinstance(response, str):
        return new_text
    if isinstance(response, dict):
        return {**response, "content": _with_text(response["content"], new_text)}
    kept_parts = [{"type": "text", "text": new_text}]
    for part in response:
        is_text = isinstance(part, dict) and part.get("type") == "text"
        if not is_text:
            kept_parts.append(part)
    return kept_parts


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - on any fault the original result goes through
        print(f"web_result_cap: {error}", file=sys.stderr)
