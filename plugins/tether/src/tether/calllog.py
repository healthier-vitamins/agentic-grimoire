"""One JSON line per call, appended to a file on the hub's volume and never deleted.

Results are never written, only their size, so a location or app list read through
the hub leaves only the fact that it was read.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__all__ = ["append_call"]

# the log holds every search and who made it
LOG_FILE_MODE = 0o600
LOG_FOLDER_MODE = 0o700


def append_call(
    log_path: Path,
    *,
    caller: str,
    tool: str,
    device: str | None,
    arguments: dict[str, Any],
    outcome: str,
    duration_seconds: float,
    result_bytes: int,
) -> None:
    """Line shape:
    {"time": "2026-12-20T09:01:40+00:00", "caller": "owner@example.com", "tool": "web_search",
     "device": "nexus", "arguments": {"query": "kopi"}, "outcome": "ok",
     "duration_seconds": 2.1, "result_bytes": 4096}
    """
    line = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "caller": caller,
        "tool": tool,
        "device": device,
        "arguments": arguments,
        "outcome": outcome,
        "duration_seconds": round(duration_seconds, 3),
        "result_bytes": result_bytes,
    }
    log_path.parent.mkdir(mode=LOG_FOLDER_MODE, parents=True, exist_ok=True)
    log_path.parent.chmod(LOG_FOLDER_MODE)  # both may have been made before with a wider mode
    handle = os.open(log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, LOG_FILE_MODE)
    with os.fdopen(handle, "a") as log_file:
        os.fchmod(log_file.fileno(), LOG_FILE_MODE)
        log_file.write(json.dumps(line) + "\n")
