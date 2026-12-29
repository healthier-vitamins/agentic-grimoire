"""Run with: python3 -m pytest skills/crucible/scripts"""
import doctest
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import check_round
import run_link

SCRIPTS = Path(__file__).parent
SOURCE = "- https://a.org | read | Google | accepted | why\n"
LOG = [
    "ts\tphase\tdecision\twhy\tevidence\tresult",
    "t\tround 1\tbet A: x\tw\te\tdrop below 5",
    "t\tround 1\tbet B: x\tw\te\tdrop below 5",
    "t\tround 1\tkept A: x\tw\te\t9 of 10, baseline 5",
    "t\tround 1\tdropped B: x\tw\te\t4 of 10, baseline 5",
]
NOTES = "## Now\n- Goal: g\n- Ending: none\n- Round: 1\n- Next: n\n- Rules: r\n- Questions: Q2 title\n\n## Plan\n"


def write(run_folder, path, text):
    file = run_folder / path
    file.parent.mkdir(exist_ok=True)
    file.write_text(text, encoding="utf-8")


@pytest.fixture
def run_folder(tmp_path):
    write(tmp_path, "decisions.tsv", "\n".join(LOG) + "\n")
    write(tmp_path, "research/round1-angle.md", "## Sources\n" + SOURCE * 5)
    write(tmp_path, "reports/round1.md", "[a](https://a.org)")
    write(tmp_path, "RUN.md", NOTES)
    return tmp_path


def test_docstring_examples():
    assert doctest.testmod(run_link).failed == 0
    assert doctest.testmod(check_round).failed == 0


def test_a_complete_round_passes(run_folder):
    assert check_round.round_problems(run_folder) == []


@pytest.mark.parametrize("path, old, new, expected", [
    ("research/round1-angle.md", SOURCE * 5, "", "0 sources"),
    ("decisions.tsv", LOG[2] + "\n" + LOG[3] + "\n" + LOG[4], LOG[3], "need at least 2"),
    ("decisions.tsv", "4 of 10, baseline 5", "worse", "no score"),
    ("decisions.tsv", LOG[4] + "\n", "", "no kept or dropped row"),
    ("reports/round1.md", "https", "x", "no link"),
    ("RUN.md", "Round: 1", "Round: 0", "the log says 1"),
    ("RUN.md", "Q2 title", "title", "not numbered"),
    ("RUN.md", "Q2 title", "", "'- Questions: ...' line"),
    ("RUN.md", "Q2 title", "Q2 title (go ahead 2020-01-01 10:00)", "Q2 is past its go-ahead time"),
])
def test_each_missing_item_is_named(run_folder, path, old, new, expected):
    text = (run_folder / path).read_text(encoding="utf-8")
    assert old in text
    write(run_folder, path, text.replace(old, new))
    os.utime(run_folder / "RUN.md")
    assert expected in "\n".join(check_round.round_problems(run_folder))


@pytest.mark.parametrize("path, expected", [
    ("research/round1-angle.md", "no web research"),
    ("reports/round1.md", "no progress report"),
    ("RUN.md", "no RUN.md"),
    ("decisions.tsv", "no decisions.tsv"),
])
def test_each_missing_file_is_named(run_folder, path, expected):
    (run_folder / path).unlink()
    assert expected in "\n".join(check_round.round_problems(run_folder))


def test_notes_older_than_the_log_fail(run_folder):
    os.utime(run_folder / "RUN.md", (1, 1))
    assert "older than the last log row" in "\n".join(check_round.round_problems(run_folder))


def test_the_first_version_needs_no_research(run_folder):
    write(run_folder, "decisions.tsv", "\n".join(LOG).replace("round 1", "round 0"))
    write(run_folder, "reports/round0.md", "first version")
    write(run_folder, "RUN.md", NOTES.replace("Round: 1", "Round: 0"))
    assert check_round.round_problems(run_folder) == []


CODEX_OWES = "t\tround 1\tcodex owes A: grade\tw\te\tresets 18:00\n"
CODEX_DONE = "t\tround 1\tcodex done A: grade\tw\te\t8 of 10\n"


def check_with_codex_grading(run_folder, line, more_log=""):
    write(run_folder, "decisions.tsv", "\n".join(LOG) + "\n" + more_log)
    write(run_folder, "RUN.md", NOTES.replace("- Questions", line + "- Questions"))
    return run_script("check_round.py", str(run_folder))


@pytest.mark.parametrize("line, is_mentioned", [
    ("", False),
    ("- Codex grading:\n", False),
    ("- Codex grading: off\n", False),
    ("- Codex grading: on\n", True),
    ("- Codex grading: on for round 1\n", True),
    ("- Codex grading: on for round 2\n", True),
])
def test_an_owed_codex_review_is_mentioned_only_while_the_setting_covers_it(run_folder, line, is_mentioned):
    result = check_with_codex_grading(run_folder, line, CODEX_OWES)
    assert (result.returncode, "Codex still owes" in result.stdout) == (0, is_mentioned)
    assert "Codex still owes" not in check_with_codex_grading(run_folder, line, CODEX_OWES + CODEX_DONE).stdout


@pytest.mark.parametrize("setting, more_log, expected", [
    ("on for round 2", "", None),
    ("on for round 1", "", "set it to off"),
    ("on for round 0", "", "set it to off"),
    ("on for round 1", CODEX_OWES, None),
    ("on for round 1", CODEX_OWES + CODEX_DONE, "set it to off"),
    ("on for this round", "", "must say off, on"),
])
def test_one_round_of_codex_grading_expires_when_nothing_is_owed(run_folder, setting, more_log, expected):
    result = check_with_codex_grading(run_folder, f"- Codex grading: {setting}\n", more_log)
    assert result.returncode == (1 if expected else 0)
    assert (expected or "ok") in result.stdout


def test_one_round_of_codex_grading_lasts_while_the_round_is_incomplete(run_folder):
    (run_folder / "reports/round1.md").unlink()
    result = check_with_codex_grading(run_folder, "- Codex grading: on for round 1\n")
    assert "no progress report" in result.stdout
    assert "set it to off" not in result.stdout


def run_script(*arguments, stdin=""):
    environment = {**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"}
    return subprocess.run([sys.executable, *arguments], cwd=SCRIPTS, input=stdin, env=environment,
                          capture_output=True, text=True)


def hook_output(tmp_path, *command_outputs):
    transcript = tmp_path / "chat.jsonl"
    lines = [json.dumps({"type": "tool_result", "content": output}) for output in command_outputs]
    # json.dumps above writes "type": "tool_result"; Claude Code writes the same value, unspaced.
    transcript.write_text("\n".join(lines), encoding="utf-8")
    hook_input = json.dumps({"session_id": "s1", "transcript_path": str(transcript), "source": "compact"})
    result = run_script("run_link.py", "reload", stdin=hook_input)
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def test_a_linked_chat_gets_its_rules_and_notes_back(run_folder, tmp_path):
    link = run_script("run_link.py", "start", str(run_folder)).stdout
    output = hook_output(tmp_path, link)
    assert str(run_link.SKILL_FILE) in output
    assert "- Questions: Q2 title" in output
    assert "## Plan" not in output


def test_the_reload_names_only_questions_past_their_time(run_folder, tmp_path):
    link = run_script("run_link.py", "start", str(run_folder)).stdout
    questions = "Q2 a (go ahead 2020-01-01 10:00), Q3 b (go ahead 2999-01-01 10:00), Q4 c (blocking)"
    write(run_folder, "RUN.md", NOTES.replace("Q2 title", questions))
    assert "has passed for Q2." in hook_output(tmp_path, link)


@pytest.mark.parametrize("year, has_come", [("2020", True), ("2999", False)])
def test_no_round_starts_after_the_end_time(run_folder, tmp_path, year, has_come):
    write(run_folder, "RUN.md", NOTES.replace("Ending: none", f"Ending: end {year}-01-01 17:00, 30% left"))
    result = run_script("check_round.py", str(run_folder))
    assert ("STOP" in result.stdout, result.returncode) == (has_come, int(has_come))
    assert ("end time the user set has come" in hook_output(tmp_path, result.stdout)) == has_come


def test_the_round_check_links_the_chat(run_folder, tmp_path):
    result = run_script("check_round.py", str(run_folder))
    assert result.returncode == 0
    assert "- Round: 1" in hook_output(tmp_path, result.stdout)


def test_a_chat_still_planning_gets_the_rules(tmp_path):
    assert "Phase 1" in hook_output(tmp_path, run_script("run_link.py", "start").stdout)


def test_a_chat_without_an_open_run_gets_nothing(run_folder, tmp_path):
    link = run_script("run_link.py", "start", str(run_folder)).stdout
    assert hook_output(tmp_path, "hello") == ""
    assert hook_output(tmp_path, link, run_script("run_link.py", "end").stdout) == ""
    assert run_script("run_link.py", "reload", stdin="not json").stdout == ""


def test_long_or_missing_notes_stay_harmless(run_folder, tmp_path):
    link = run_script("run_link.py", "start", str(run_folder)).stdout
    write(run_folder, "RUN.md", "x" * 50000)
    assert len(hook_output(tmp_path, link)) < 10000
    (run_folder / "RUN.md").unlink()
    assert "could not be read" in hook_output(tmp_path, link)
