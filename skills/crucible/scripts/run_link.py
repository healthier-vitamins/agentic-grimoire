"""Tie a crucible run to this chat, and reload its rules after a compaction.

Usage:
  python3 run_link.py start               the chat is planning, no run folder yet
  python3 run_link.py start <run folder>  the chat owns this run
  python3 run_link.py end                 the run is over
  python3 run_link.py reload              the SessionStart hook; its input arrives on stdin

`start` and `end` only print a line. Claude Code keeps every command's output in the chat's
transcript, compactions included, so the hook finds the newest line there. Nothing is saved
elsewhere, and a chat that never printed the line gets no output from the hook.
"""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

SKILL_FILE = Path(__file__).resolve().parents[1] / "SKILL.md"
PLANNING = "planning"
ENDED = "ended"
# Claude Code replaces hook output over 10,000 characters with a short preview.
MAX_NOTES_CHARACTERS = 7000


def link_line(session_id, state):
    """
    >>> link_line("s1", "/my runs/a")
    '[crucible-run s1 /my%20runs/a]'
    """
    return f"[crucible-run {session_id} {quote(state)}]"


def linked_state(transcript_lines, session_id):
    """Return the newest state this chat printed: a run folder, "planning", "ended" or None.

    Only command output counts, so a message that quotes the line links nothing. The session ID
    must match, so neither does reading another chat's transcript.

    >>> linked_state(['"tool_result" [crucible-run s1 planning]', '"tool_result" [crucible-run s1 /a%20b]'], "s1")
    '/a b'
    >>> linked_state(['"tool_result" [crucible-run s2 /a]', '"text" [crucible-run s1 /a]'], "s1")
    """
    pattern = re.compile(rf"\[crucible-run {re.escape(session_id)} ([^\]\s]+)\]")
    state = None
    for line in transcript_lines:
        if '"tool_result"' not in line:
            continue
        for match in pattern.finditer(line):
            state = unquote(match.group(1))
    return state


def opening_block(run_notes):
    """Return RUN.md up to its second heading.

    >>> opening_block("Resume: x\\n## Now\\n- Round: 2\\n## Plan\\nlong")
    'Resume: x\\n## Now\\n- Round: 2'
    """
    second_heading = re.search(r"^## .*?(?=^## )", run_notes, re.M | re.S)
    if not second_heading:
        return run_notes.strip()
    return run_notes[: second_heading.end()].strip()


def questions_past_their_time(notes, now):
    """Return the questions whose go-ahead time has come without an answer.

    A question with no go-ahead time, such as a blocking one, is never returned.

    >>> notes = "- Questions: Q7 cache (go ahead 2026-03-14 15:40), Q8 queue (go ahead 2026-03-14 18:00), Q9 delete (blocking)"
    >>> questions_past_their_time(notes, datetime(2026, 3, 14, 16, 0))
    ['Q7']
    """
    overdue = []
    for line in re.findall(r"^- Questions:.*$", notes, re.M):
        # Split before each "Q<number>" so that a time belongs to the question it follows.
        for question in re.split(r"(?=\bQ\d+\b)", line):
            time = re.search(r"go ahead (\d{4}-\d\d-\d\d \d\d:\d\d)", question)
            if time and time.group(1) <= f"{now:%Y-%m-%d %H:%M}":
                overdue.append(question.split()[0])
    return overdue


def is_paused(notes):
    """Tell whether the user paused the run.

    >>> is_paused("- Ending: end 2026-03-14 17:00, PAUSED by the user"), is_paused("- Ending: none")
    (True, False)
    """
    return bool(re.search(r"^- Ending:.*\bPAUSED\b", notes, re.M))


def end_has_come(notes, now):
    """Tell whether the end time the user set has passed.

    >>> end_has_come("- Ending: end 2026-03-14 17:00, 30% left", datetime(2026, 3, 14, 17, 5))
    True
    >>> end_has_come("- Ending: none", datetime(2026, 3, 14, 17, 5))
    False
    """
    end = re.search(r"^- Ending:.*?\bend (\d{4}-\d\d-\d\d \d\d:\d\d)", notes, re.M)
    return bool(end) and end.group(1) <= f"{now:%Y-%m-%d %H:%M}"


def reload_message(state):
    """Return what the chat must see again, or "" when it has no open run."""
    if state in (None, ENDED):
        return ""
    orders = (
        "This chat is the orchestrator of an open crucible run, and it was just compacted or reopened. "
        "A summary that says crucible or poteto-mode is loaded does not count. Before anything else:\n"
        f"1. Read {SKILL_FILE} in full and follow it.\n"
        f"2. Follow {SKILL_FILE.parents[1] / 'ensure-poteto' / 'SKILL.md'}.\n"
    )
    if state == PLANNING:
        return orders + "3. No run folder is linked yet. Carry on with Phase 1 where the chat left off."

    notes_file = Path(state) / "RUN.md"
    orders += f"3. Read {notes_file} and the last rows of {Path(state) / 'decisions.tsv'}, then carry on from there.\n"
    try:
        notes = opening_block(notes_file.read_text(encoding="utf-8"))
    except OSError:
        return orders + f"\n{notes_file} could not be read. Find it, or ask the user, before you go on."
    if len(notes) > MAX_NOTES_CHARACTERS:
        notes = notes[:MAX_NOTES_CHARACTERS] + "\n[cut here, read the file for the rest]"
    top_of_notes = f"\nThe top of RUN.md:\n\n{notes}"
    if is_paused(notes):
        return f"{orders}4. The run is PAUSED: start nothing until the user says resume.\n{top_of_notes}"
    overdue = questions_past_their_time(notes, datetime.now())
    if overdue:
        orders += f"4. The go-ahead time has passed for {', '.join(overdue)}. With no answer from the user, go ahead as recommended and tell them.\n"
    if end_has_come(notes, datetime.now()):
        orders += "5. The end time the user set has come. Start no new round: hand over the best version, as references/deadline.md says.\n"
    return orders + top_of_notes


def print_link(state):
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session_id:
        sys.exit("CLAUDE_CODE_SESSION_ID is not set, so this chat cannot be linked to the run.")
    print(link_line(session_id, state))


def run_hook():
    hook_input = json.load(sys.stdin)
    # A subagent reads the main chat's transcript too, and only its hook input has an agent ID.
    if "agent_id" in hook_input:
        return
    with open(hook_input["transcript_path"], encoding="utf-8", errors="replace") as transcript:
        message = reload_message(linked_state(transcript, hook_input["session_id"]))
    if message:
        print(message)


def main(arguments):
    if arguments == ["reload"]:
        try:
            run_hook()
        except (OSError, ValueError, KeyError):
            pass  # A hook that fails must not disturb a chat that has no run.
    elif arguments == ["end"]:
        print_link(ENDED)
    elif arguments == ["start"]:
        print_link(PLANNING)
    elif len(arguments) == 2 and arguments[0] == "start":
        run_folder = Path(arguments[1]).resolve()
        if not run_folder.is_dir():
            sys.exit(f"no such folder: {run_folder}")
        print_link(str(run_folder))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
