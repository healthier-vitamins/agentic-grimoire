"""The trail of one web-facts run in scout's web log, so a post-mortem can follow it afterwards.

Every line of a run carries its run_id, the gate's own lines included. `analyze-web-logs --run ID`
prints them in order. A run that was killed outright has no RunEnded line.
"""

import contextlib
import os
import signal
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime

import web_gate

__all__ = ["attempt", "collect_attempts", "note_attempt", "recorded_run", "step"]

# The tries behind the page or search this thread is working on.
_attempts = ContextVar("attempts", default=None)


@contextlib.contextmanager
def recorded_run(mode, **fields):
    """Marks every web-log line written inside as one run, and records how the run ended."""
    run_id = f"{datetime.now(UTC):%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    web_gate.HOOK_EVENT.update(run_id=run_id, session_id=_chat_id())
    previous = {
        number: signal.signal(number, _log_the_kill)
        for number in (signal.SIGTERM, signal.SIGHUP)
    }
    step("RunStarted", mode=mode, **fields)
    try:
        yield run_id
    except BaseException as error:
        step("RunEnded", status="crashed", why=f"{type(error).__name__}: {error}"[:300])
        raise
    else:
        step("RunEnded", status="finished")
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
        web_gate.HOOK_EVENT.clear()
        print(f"log of this run: analyze-web-logs --run {run_id}", file=sys.stderr)


def step(event, **fields):
    """One line of the run. Outside a run (Tether loads web-facts as a module) nothing is written."""
    if not web_gate.HOOK_EVENT.get("run_id"):
        return
    try:
        web_gate._write_log({"event": event, **fields})
    except OSError as error:  # a full disk must not stop the research
        print(f"web log not written: {error}", file=sys.stderr)


def collect_attempts():
    """A fresh list that receives every attempt this thread makes from here on.

    Example: [{"by": "neko", "ok": False, "waited_s": 7.1, "took_s": 20.3, "why": "fetch failed: ..."},
              {"by": "crawl4ai", "ok": True, "waited_s": 0.0, "took_s": 2.2}]
    """
    attempts = []
    _attempts.set(attempts)
    return attempts


def note_attempt(by, waited_s, took_s, why=None, cached=False):
    """`why` is the reason it failed, or None when it worked."""
    attempts = _attempts.get()
    if attempts is None:
        return
    attempts.append(
        {
            "by": by,
            "ok": why is None,
            "waited_s": round(waited_s, 1),
            "took_s": round(took_s, 1),
            **({"why": why[:300]} if why else {}),
            **({"cached": True} if cached else {}),
        }
    )


@contextlib.contextmanager
def attempt(by):
    """Notes the block as one attempt, failed when it raises."""
    started = time.monotonic()
    try:
        yield
    except Exception as error:
        note_attempt(by, 0, time.monotonic() - started, why=str(error) or repr(error))
        raise
    note_attempt(by, 0, time.monotonic() - started)


def _chat_id():
    """The Claude Code or Codex chat that started the run, so its timeline includes the run."""
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID")


def _log_the_kill(number, _frame):
    """Records the kill, then lets it happen: a command timeout sends SIGTERM."""
    step(
        "RunEnded",
        status="killed",
        why=f"stopped from outside ({signal.Signals(number).name}), such as by a command timeout",
    )
    signal.signal(number, signal.SIG_DFL)
    os.kill(os.getpid(), number)
