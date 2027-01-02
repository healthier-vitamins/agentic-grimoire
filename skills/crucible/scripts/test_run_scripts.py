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
SOURCES = [f"- https://a.org/{number} | read | Google | accepted | why\n" for number in range(5)]


def row(round_number, decision, why="w", evidence="runs/a", result="right 9 of 10, baseline 5 of 10, tested at size 16,000"):
    return "\t".join(["t", f"round {round_number}", decision, why, evidence, result])


def bet(round_number, name):
    return row(round_number, f"bet {name}: x", "w; closest dropped: none; ceiling: 10 of 10", "a.org", "cheap check: 20 saved cases; drop if: right below the baseline")


WHOLE_RESULT = {"gain": "9 of 10, moved 4, spread 1, on fresh cases", "no gain": "9 of 10, moved 0, spread 1, on practice cases"}


def full_round(round_number, part="speed", gain="gain", verdict="kept"):
    """Return the rows of one complete round with candidates a and b."""
    return [
        bet(round_number, f"{part}/a"),
        bet(round_number, f"{part}/b"),
        row(round_number, f"{verdict} a: x", "w; settled by: more cases"),
        row(round_number, "dropped b: x", result="4 of 10, baseline 5"),
        row(round_number, f"whole v{round_number}: {gain}", result=WHOLE_RESULT[gain]),
    ]


BET_A, BET_B, KEPT_A, DROPPED_B, WHOLE = LOG = full_round(1)
NOTES = ("## Now\n- Goal: g\n- Marks: speed, right first\n- Real size: 16,000 orders\n- Ending: none\n- Round: 1\n- Next: n\n"
         "- Rules: r\n- Questions: Q2 title\n- Log rows: 5\n\n## Plan\n")
REPORT = "[a](https://a.org) Speed: 3 s, today 5 s. Right first: 9 of 10, today 5."


def write(run_folder, path, text):
    file = run_folder / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def write_log(run_folder, rows, notes=NOTES):
    """Write the log, and the run notes with the round and row count that belong to it."""
    last_round = max(int(line.split("\t")[1].split()[1]) for line in rows)
    write(run_folder, "decisions.tsv", "\n".join(["ts\tphase\tdecision\twhy\tevidence\tresult", *rows]) + "\n")
    write(run_folder, "RUN.md", notes.replace("Round: 1", f"Round: {last_round}").replace("Log rows: 5", f"Log rows: {len(rows)}"))
    for number in range(last_round + 1):
        write(run_folder, f"research/round{number}-angle.md", "## Sources\n" + "".join(SOURCES))
        write(run_folder, f"reports/round{number}.md", REPORT)


def problems_of(run_folder):
    return "\n".join(check_round.round_problems(run_folder))


@pytest.fixture
def run_folder(tmp_path):
    write(tmp_path, "runs/a/score.txt", "9 of 10")
    write_log(tmp_path, LOG)
    return tmp_path


def test_docstring_examples():
    assert doctest.testmod(run_link).failed == 0
    assert doctest.testmod(check_round).failed == 0


def test_a_complete_round_passes(run_folder):
    assert check_round.round_problems(run_folder) == []


@pytest.mark.parametrize("path, old, new, expected", [
    ("research/round1-angle.md", "".join(SOURCES), "", "0 different addresses"),
    ("research/round1-angle.md", "".join(SOURCES), SOURCES[0] * 5, "1 different addresses"),
    ("decisions.tsv", "4 of 10, baseline 5", "worse", "no score"),
    ("reports/round1.md", "https", "x", "no link"),
    ("reports/round1.md", "Right first", "Order", "add 'right first: <score now>"),
    ("RUN.md", "Round: 1", "Round: 0", "the log says 1"),
    ("RUN.md", "Q2 title", "title", "not numbered"),
    ("RUN.md", "Q2 title", "", "needs the line '- Questions: "),
    ("RUN.md", "Q2 title", "Q2 title (go ahead 2020-01-01 10:00)", "Q2 is past its go-ahead time"),
    ("RUN.md", "- Real size: 16,000 orders\n", "", "needs the line '- Real size: "),
    ("RUN.md", "- Marks: speed, right first\n", "", "'- Marks (from round 2): <names>'"),
    ("RUN.md", "Log rows: 5", "Log rows: 4", "'- Log rows: 5'"),
    ("RUN.md", "- Log rows: 5\n", "", "'- Log rows: 5'"),
    ("RUN.md", "Goal: g", "Goal: " + "g" * run_link.MAX_NOTES_CHARACTERS, "cuts it at 7000"),
])
def test_each_missing_item_is_named(run_folder, path, old, new, expected):
    text = (run_folder / path).read_text(encoding="utf-8")
    assert old in text
    write(run_folder, path, text.replace(old, new))
    assert expected in problems_of(run_folder)


@pytest.mark.parametrize("rows, expected", [
    ([BET_A, BET_B, KEPT_A, WHOLE], "'b' has a bet in round 1 and no verdict"),
    ([BET_A, KEPT_A, WHOLE], "need at least 2"),
    ([BET_A.replace("speed/", ""), *LOG[1:]], "line 2, bet 'a', lacks the part"),
    ([BET_A.replace("cheap check: 20 saved cases; ", ""), *LOG[1:]], "'cheap check:'"),
    ([BET_A.replace("drop if: right below the baseline", "drop if:"), *LOG[1:]], "'drop if:' with text after it"),
    ([BET_A.replace("; closest dropped: none", ""), *LOG[1:]], "'closest dropped:'"),
    ([BET_A, BET_B, KEPT_A.replace(", tested at size 16,000", ""), DROPPED_B, WHOLE], "'tested at size 16,000 orders'"),
    ([BET_A, BET_B, KEPT_A.replace("size 16,000", "size 112"), DROPPED_B, WHOLE], "'tested at size 16,000 orders'"),
    ([BET_A, BET_B, KEPT_A.replace("right 9 of 10, baseline 5 of 10", "better"), DROPPED_B, WHOLE], "candidate 'a' has no score"),
    ([BET_A, BET_B, KEPT_A.replace("runs/a", "x" * 5000), DROPPED_B, WHOLE], "a file or folder of the run folder"),
    ([BET_A, BET_B, KEPT_A.replace("runs/a", "runs/gone"), DROPPED_B, WHOLE], "a file or folder of the run folder"),
    ([BET_A, BET_B, KEPT_A.replace("runs/a", "decisions.tsv"), DROPPED_B, WHOLE], "a file or folder of the run folder"),
    ([BET_A, BET_B, KEPT_A.replace("kept", "hold").replace("settled by: more cases", ""), DROPPED_B, WHOLE], "'settled by:'"),
    ([BET_A, BET_B, KEPT_A.replace("a: x", "a, x"), DROPPED_B, WHOLE], "line 4 of the log cannot be read"),
    ([BET_A, BET_B, KEPT_A.rpartition("\t")[0], DROPPED_B, WHOLE], "line 4 of the log cannot be read"),
    ([BET_A, BET_B, KEPT_A, DROPPED_B], "no score of the whole product"),
    ([BET_A, BET_B, KEPT_A, WHOLE, DROPPED_B], "no score of the whole product"),
    ([*LOG[:4], WHOLE.replace("9 of 10", "better")], "no score of the whole product"),
    ([*LOG[:4], WHOLE.replace("gain", "done")], "no score of the whole product"),
    ([*LOG, row(1, "blocked c: a login", result="waiting")], "'meanwhile:'"),
    ([BET_B, *LOG[2:]], "candidate 'a' has a verdict and no bet"),
    ([BET_A.replace("; ceiling: 10 of 10", ""), *LOG[1:]], "'ceiling:' with a number"),
    ([BET_A.replace("right below the baseline", "it feels slow"), *LOG[1:]], "a measure in 'it feels slow'"),
    ([BET_A.replace("below the baseline", "below 9.5 of 10"), *LOG[1:]], "crossed its own limit 'right below 9.5 of 10'"),
    ([BET_A.replace("below the baseline", "below 9.5 of 10"), BET_A, *LOG[1:]], "crossed its own limit 'right below 9.5 of 10'"),
    ([BET_A.replace("the baseline", "the baseline, or cost above 5 USD"), *LOG[1:]], "does not give 'cost <value>"),
    ([*LOG[:4], WHOLE.replace("moved 4", "moved 1")], "says gain, and its numbers say no gain"),
    ([BET_A.replace("the baseline", "the baseline, cost above 5 USD"), *LOG[1:]], "does not give 'cost <value>"),
    ([BET_A.replace("10 of 10\ta.org\t", "10 of 10; drop if: cost above 5\ta.org\t").replace("drop if: right below the baseline", ""), *LOG[1:]],
     "a limit after 'drop if:' in its last cell"),
    ([*LOG[:4], WHOLE.replace(", on fresh cases", "")], "lacks 'moved <change>"),
])
def test_each_faulty_row_is_named_with_the_row_to_write(run_folder, rows, expected):
    write_log(run_folder, rows)
    assert expected in problems_of(run_folder)
    assert "'round 1 | " in problems_of(run_folder)


@pytest.mark.parametrize("rows", [
    [BET_A, BET_B, KEPT_A.replace("kept", "hold"), DROPPED_B, WHOLE],
    [*LOG[:4], WHOLE.replace("gain", "no gain, nothing in the product changed").replace("moved 4", "moved 0")],
    [*LOG, row(1, "blocked c: a login", result="meanwhile: the offline tests")],
    [BET_A.replace("drop if:", "drops:"), *LOG[1:], BET_A],
    [*LOG, row(16, "plan for later: kept short")],
    [BET_A, BET_B, KEPT_A.replace("a: x", "a, x"), KEPT_A, DROPPED_B, WHOLE],
    [BET_A, BET_B, KEPT_A.replace("tested at size 16,000", ""), DROPPED_B, WHOLE, KEPT_A],
], ids=["hold", "unchanged product", "blocked", "a corrected bet", "a plan for a later round",
        "an unreadable row logged again", "a verdict corrected after the whole was scored"])
def test_each_correct_row_passes(run_folder, rows):
    write_log(run_folder, rows)
    write(run_folder, "RUN.md", NOTES.replace("Log rows: 5", f"Log rows: {len(rows)}"))  # the round stays 1
    assert problems_of(run_folder) == ""


@pytest.mark.parametrize("limit, result, expected", [
    ("cost above 5, latency above 3", "cost 4; latency 9", "crossed its own limit 'latency above 3'"),
    ("latency above 1.5s", "latency 1.2s", None),
    ("latency above 1,500ms", "latency 1,600ms", "crossed"),
    ("memory above 500 MB", "memory 1.2 GB", "same unit"),
    ("errors above 5%", "errors 3 of 10", "same unit"),
    ("latency above 3", "typical latency 2; latency 9", "crossed"),
    ("cost above baseline", "cost 9, latency 5, baseline 10", "does not give"),
    ("failed runs above baseline", "failed runs 1 of 200, baseline 14 of 200", None),
    ("change below -2", "change -3", "crossed"),
    ("wait after 3 retries above 13 s", "wait after 3 retries 10.6 s, baseline 23 s", None),
    ("wait after 3 retries above 13 s", "wait after 3 retries 14 s, baseline 23 s", "crossed"),
    ("orders lost in 100 at 16,000 above 0.5", "orders lost in 100 at 16,000 0.0, baseline 0.0", None),
    ("latency above 3", "latency p95 9; latency 2", None),
    ("latency (p95) above 3", "latency (p95) 9", "crossed"),
])
def test_a_limit_is_compared_with_its_own_measure(limit, result, expected):
    bet, kept = check_round.read_log("\n".join([row(1, "bet speed/a: x", result=f"drop if: {limit}"), row(1, "kept a: x", result=result)]))
    found = "\n".join(check_round.limit_problems(kept, [bet, kept]))
    assert expected in found if expected else found == ""


def test_a_limit_loosened_in_a_later_round_still_counts():
    log = [row(1, "bet speed/a: x", result="drop if: cost above 5"), row(2, "bet speed/a: x", result="drop if: cost above 50"),
           row(2, "kept a: x", result="cost 9")]
    records = check_round.read_log("\n".join(log))
    assert "cost above 5'" in check_round.limit_problems(records[-1], records)[0]


def test_a_kept_gain_within_the_spread_belongs_on_hold(run_folder):
    within, beyond = [KEPT_A.replace("tested at", f"moved {moved}, spread 2, tested at") for moved in (2, 3)]
    write_log(run_folder, [BET_A, BET_B, within, DROPPED_B, WHOLE])
    assert "'round 1 | hold a:" in problems_of(run_folder)
    write_log(run_folder, [BET_A, BET_B, beyond, DROPPED_B, WHOLE])
    assert problems_of(run_folder) == ""


def test_a_kept_gain_that_costs_another_mark_belongs_on_hold(run_folder):
    write_log(run_folder, [BET_A, BET_B, KEPT_A.replace("tested at", "moved 4, spread 1; cost 9, moved -8, spread 1; tested at"), DROPPED_B, WHOLE])
    assert "'round 1 | hold a:" in problems_of(run_folder)


def test_the_size_of_a_side_test_does_not_replace_the_size_of_the_main_one(run_folder):
    write_log(run_folder, [BET_A, BET_B, KEPT_A.replace("\tw\t", "\tthe wording was tested at size 200\t"), DROPPED_B, WHOLE])
    assert problems_of(run_folder) == ""
    write_log(run_folder, [BET_A, BET_B, KEPT_A.replace("\tw\t", "\ttested at size 16,000\t").replace("baseline 5 of 10, tested at size 16,000", "baseline 5 of 10, tested at size 200"), DROPPED_B, WHOLE])
    assert "lacks 'tested at size 16,000 orders'" in problems_of(run_folder)


def test_notes_changed_later_leave_old_rounds_finished(run_folder):
    log = [line for number in (1, 2, 3) for line in full_round(number)]
    later_rounds = [line.replace("16,000", "20,000") for number in (4, 5) for line in full_round(number)]
    write_log(run_folder, [*log, *later_rounds], NOTES.replace("16,000", "20,000").replace("right first", "right first, cost"))
    for number in (4, 5):
        write(run_folder, f"reports/round{number}.md", REPORT + " Cost: 2, today 3.")
    assert problems_of(run_folder) == ""


def test_a_note_is_told_apart_from_a_candidate(run_folder):
    note_read_as_candidate = row(1, "kept as it is: the old menu", result="4 orders")
    write_log(run_folder, [*LOG[:4], note_read_as_candidate, WHOLE])
    assert "'round 1 | note as it is:" in problems_of(run_folder)
    write_log(run_folder, [*LOG[:4], note_read_as_candidate, WHOLE, row(1, "note as it is: no candidate")])
    assert problems_of(run_folder) == ""
    write_log(run_folder, [*LOG[:2], KEPT_A.replace("right", "wrong"), *LOG[3:], row(1, "note a: no candidate")])
    assert "kept 'a' does not give 'right <value>" in problems_of(run_folder)  # a bet stands behind it
    tested = row(1, "kept c: x", result="right 2 of 10, baseline 5 of 10")
    write_log(run_folder, [*LOG[:4], tested, WHOLE, row(1, "note c: no candidate")])
    assert "'c' has a verdict and no bet" in problems_of(run_folder)
    write_log(run_folder, [*LOG, row(1, "kept the old menu for now", result="none")])
    assert "'round 1 | note <name>:" in problems_of(run_folder)
    write_log(run_folder, [*LOG, row(1, "kept the old menu for now", result="none"), row(1, "note the old menu for now: no candidate")])
    assert problems_of(run_folder) == ""


def test_one_mark_that_fell_makes_the_whole_no_gain():
    result = "right 9 of 10, moved 3, spread 1; speed 4 s, moved \u22122, spread \u00b11, on fresh cases"
    assert "write 'no gain'" in check_round.whole_claim_problem({"says": "gain", "result": result})


def test_the_skill_gives_every_line_and_row_the_check_wants():
    skill = run_link.SKILL_FILE.read_text(encoding="utf-8")
    for name in [*check_round.NOTE_LINES, "Marks", "Log rows"]:
        assert f"     - {name}: <" in skill
    assert "check_round.py rows" in skill
    printed = run_script("check_round.py", "rows").stdout
    for verb in check_round.ROW_FORMS:
        assert f"| {verb} <" in printed


@pytest.mark.parametrize("real_size", ["none", "none (3 made-up cases)"])
def test_a_run_without_real_data_needs_no_size(run_folder, real_size):
    write_log(run_folder, [line.replace(", tested at size 16,000", "") for line in LOG], NOTES.replace("16,000 orders", real_size))
    assert problems_of(run_folder) == ""


@pytest.mark.parametrize("real_size, size_in_row", [
    ("about 16,000 orders", "about 16,000 orders"),
    ("2 tables, 16,000 rows", "16,000 rows"),
])
def test_the_real_size_may_be_written_as_in_the_notes(run_folder, real_size, size_in_row):
    write_log(run_folder, [line.replace("size 16,000", f"size {size_in_row}") for line in LOG], NOTES.replace("16,000 orders", real_size))
    assert problems_of(run_folder) == ""


def test_a_settled_hold_is_no_new_candidate(run_folder):
    settled = [*full_round(1, verdict="hold"), row(2, "kept a: x"), bet(2, "ranking/c"), row(2, "dropped c: x")]
    write_log(run_folder, [*settled, row(2, "whole v2: gain", result=WHOLE_RESULT["gain"])])
    assert "1 candidates in round 2, need at least 2" in problems_of(run_folder)
    write_log(run_folder, [*settled, bet(2, "ranking/d"), row(2, "dropped d: x"), row(2, "whole v2: gain", result=WHOLE_RESULT["gain"])])
    assert problems_of(run_folder) == ""


def test_a_verdict_changed_after_the_whole_was_scored_needs_a_new_score(run_folder):
    write_log(run_folder, [BET_A, BET_B, KEPT_A.replace("kept", "hold"), DROPPED_B, WHOLE, KEPT_A])
    assert "no score of the whole product" in problems_of(run_folder)


def test_an_unfinished_earlier_round_is_not_hidden(run_folder):
    write_log(run_folder, [BET_A, BET_B, KEPT_A, WHOLE, bet(2, "speed/c"), bet(2, "speed/d")])
    assert "'b' has a bet in round 1" in problems_of(run_folder)
    assert "round 2 and no verdict" not in problems_of(run_folder)


@pytest.mark.parametrize("marks, is_named", [("Marks:", True), ("Marks (from round 2):", False)])
def test_an_unfinished_round_stays_named_however_old(run_folder, marks, is_named):
    later_rounds = [line for number in (2, 3, 4) for line in full_round(number)]
    write_log(run_folder, [*LOG[:4], *later_rounds], NOTES.replace("Marks:", marks))
    assert ("round 1 has no score of the whole product" in problems_of(run_folder)) == is_named


def test_a_verdict_closes_the_bet_of_its_own_round_first(run_folder):
    round_1_without_b = [BET_A, BET_B, bet(1, "speed/c"), KEPT_A, row(1, "dropped c: x"), WHOLE]
    write_log(run_folder, [*round_1_without_b, *full_round(2)])
    assert "'b' has a bet in round 1 and no verdict" in problems_of(run_folder)
    round_2 = [bet(2, "speed/d"), bet(2, "speed/e"), row(2, "kept d: x"), row(2, "dropped e: x"), row(2, "dropped b: x"), row(2, "whole v2: gain", result=WHOLE_RESULT["gain"])]
    write_log(run_folder, [*round_1_without_b, *round_2])
    assert problems_of(run_folder) == ""


@pytest.mark.parametrize("first, second, premise, is_missing", [
    ("no gain", "no gain", [], True),
    ("no gain", "no gain", [row(2, "premise same cause: x", result="not measured")], True),
    ("no gain", "no gain", [row(2, "premise same cause: x", result="true in 3 of 40")], False),
    ("no gain", "gain", [], False),
])
def test_two_rounds_without_gain_need_a_tested_premise(run_folder, first, second, premise, is_missing):
    write_log(run_folder, [*full_round(1, gain=first), *full_round(2, gain=second), *premise])
    assert ("'round 2 | premise <name>:" in problems_of(run_folder)) == is_missing


def test_a_premise_from_before_the_second_round_does_not_count(run_folder):
    write_log(run_folder, [*full_round(1, gain="no gain"), row(1, "premise old: x"), *full_round(2, gain="no gain")])
    assert "both brought no gain" in problems_of(run_folder)


def test_a_part_stops_after_three_empty_rounds_until_the_user_answers(run_folder):
    empty_rounds = [line for number in (1, 2, 3) for line in full_round(number, verdict="hold")]
    write_log(run_folder, empty_rounds)
    result = run_script("check_round.py", str(run_folder))
    assert (result.returncode, "part 'speed' kept nothing in rounds 1, 2, 3, so it stops" in result.stdout) == (0, True)

    write_log(run_folder, [*empty_rounds, *full_round(4, part="ranking")])
    assert problems_of(run_folder) == ""
    write_log(run_folder, [*empty_rounds, *full_round(4)])
    assert "round 4 bet on it again" in problems_of(run_folder)
    write_log(run_folder, [*empty_rounds, row(3, "continue speed: yes"), *full_round(4)])
    assert problems_of(run_folder) == ""


OLD_LOG = [
    row(1, "bet A: x", result="below 5"),
    row(1, "bet B: x", result="below 5"),
    row(1, "kept A: x", evidence="commit 1a2b", result="9 of 10"),
    row(1, "dropped B: x", evidence="commit 1a2b", result="4 of 10"),
    row(1, "kept both, see above"),
]


def test_an_old_log_only_needs_new_lines_in_the_notes(run_folder):
    write_log(run_folder, OLD_LOG, NOTES.replace("- Marks: speed, right first\n", ""))
    assert len(check_round.round_problems(run_folder)) == 1
    assert "'- Marks (from round 2): <names>'" in problems_of(run_folder)

    notes = NOTES.replace("- Marks:", "- Marks (from round 2):")
    write_log(run_folder, OLD_LOG, notes)
    assert problems_of(run_folder) == ""
    write_log(run_folder, [*OLD_LOG, *full_round(2)], notes)
    assert problems_of(run_folder) == ""
    write_log(run_folder, [*OLD_LOG, *full_round(2)[:4]], notes)
    assert "round 2 has no score of the whole product" in problems_of(run_folder)


@pytest.mark.parametrize("path, expected", [
    ("research/round1-angle.md", "no web research"),
    ("reports/round1.md", "no progress report"),
    ("RUN.md", "no RUN.md"),
    ("decisions.tsv", "no decisions.tsv"),
])
def test_each_missing_file_is_named(run_folder, path, expected):
    (run_folder / path).unlink()
    assert expected in problems_of(run_folder)


def test_the_first_version_needs_no_research(run_folder):
    write_log(run_folder, full_round(0))
    (run_folder / "research/round0-angle.md").unlink()
    assert problems_of(run_folder) == ""


CODEX_OWES = row(1, "codex owes A: grade", result="resets 18:00")
CODEX_DONE = row(1, "codex done A: grade", result="8 of 10")


def check_with_codex_grading(run_folder, line, more_log=()):
    write_log(run_folder, [*LOG, *more_log], NOTES.replace("- Questions", line + "- Questions"))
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
    result = check_with_codex_grading(run_folder, line, [CODEX_OWES])
    assert (result.returncode, "Codex still owes" in result.stdout) == (0, is_mentioned)
    assert "Codex still owes" not in check_with_codex_grading(run_folder, line, [CODEX_OWES, CODEX_DONE]).stdout


@pytest.mark.parametrize("setting, more_log, expected", [
    ("on for round 2", [], None),
    ("on for round 1", [], "set it to off"),
    ("on for round 0", [], "set it to off"),
    ("on for round 1", [CODEX_OWES], None),
    ("on for round 1", [CODEX_OWES, CODEX_DONE], "set it to off"),
    ("on for this round", [], "must say off, on"),
])
def test_one_round_of_codex_grading_expires_when_nothing_is_owed(run_folder, setting, more_log, expected):
    result = check_with_codex_grading(run_folder, f"- Codex grading: {setting}\n", more_log)
    assert result.returncode == (1 if expected else 0)
    assert (expected or "ok") in result.stdout


def test_one_round_of_codex_grading_lasts_while_the_round_is_incomplete(run_folder):
    result = check_with_codex_grading(run_folder, "- Codex grading: on for round 1\n", [bet(1, "speed/c")])
    assert "'c' has a bet in round 1 and no verdict" in result.stdout
    assert "set it to off" not in result.stdout


def run_script(*arguments, stdin=""):
    environment = {**os.environ, "CLAUDE_CODE_SESSION_ID": "s1"}
    return subprocess.run([sys.executable, *arguments], cwd=SCRIPTS, input=stdin, env=environment,
                          capture_output=True, text=True)


def hook_output(tmp_path, *command_outputs, **more_input):
    transcript = tmp_path / "chat.jsonl"
    lines = [json.dumps({"type": "tool_result", "content": output}) for output in command_outputs]
    # json.dumps above writes "type": "tool_result"; Claude Code writes the same value, unspaced.
    transcript.write_text("\n".join(lines), encoding="utf-8")
    hook_input = {"session_id": "s1", "transcript_path": str(transcript), "source": "compact"}
    hook_input = json.dumps(hook_input | more_input)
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


def test_midnight_written_as_24_00_does_not_stop_the_check_or_the_reload(run_folder, tmp_path):
    notes = NOTES.replace("Ending: none", "Ending: end 2999-01-01 24:00").replace("Q2 title", "Q2 a (go ahead 2999-01-01 24:00)")
    write(run_folder, "RUN.md", notes)
    result = run_script("check_round.py", str(run_folder))
    assert (result.returncode, result.stderr) == (0, "")
    assert "24:00" in hook_output(tmp_path, result.stdout)


@pytest.mark.parametrize("year, has_come", [("2020", True), ("2999", False)])
def test_no_round_starts_after_the_end_time(run_folder, tmp_path, year, has_come):
    write(run_folder, "RUN.md", NOTES.replace("Ending: none", f"Ending: end {year}-01-01 17:00, 30% left"))
    result = run_script("check_round.py", str(run_folder))
    assert ("STOP" in result.stdout, result.returncode) == (has_come, int(has_come))
    assert ("end time the user set has come" in hook_output(tmp_path, result.stdout)) == has_come


def test_the_end_time_still_lists_every_unfinished_round(run_folder):
    log = [*LOG[:4], *full_round(2), *full_round(3)[:4]]
    write_log(run_folder, log, NOTES.replace("Ending: none", "Ending: end 2020-01-01 17:00"))
    printed = run_script("check_round.py", str(run_folder)).stdout
    for number in (1, 3):
        assert f"not done: round {number} has no score of the whole product" in printed


def test_a_paused_run_starts_nothing_and_hands_nothing_over(run_folder, tmp_path):
    ending = "Ending: end 2020-01-01 17:00, PAUSED by the user"
    write(run_folder, "RUN.md", NOTES.replace("Ending: none", ending).replace("Q2 title", "Q2 title (go ahead 2020-01-01 10:00)"))
    result = run_script("check_round.py", str(run_folder))
    assert (result.returncode, "PAUSED: start nothing" in result.stdout) == (1, True)
    reload = hook_output(tmp_path, result.stdout)
    assert "PAUSED: start nothing" in reload
    for wrong_order in ("hand over", "go ahead as recommended"):
        assert wrong_order not in result.stdout + reload


def test_the_round_check_links_the_chat(run_folder, tmp_path):
    result = run_script("check_round.py", str(run_folder))
    assert result.returncode == 0
    assert "- Round: 1" in hook_output(tmp_path, result.stdout)


def test_a_chat_still_planning_gets_the_rules(tmp_path):
    assert "Phase 1" in hook_output(tmp_path, run_script("run_link.py", "start").stdout)


def test_a_subagent_of_a_linked_chat_gets_nothing(run_folder, tmp_path):
    link = run_script("run_link.py", "start", str(run_folder)).stdout
    assert hook_output(tmp_path, link, agent_id="a1") == ""
    # `claude --agent` sets a type on the main chat, which is still the orchestrator.
    assert hook_output(tmp_path, link, agent_type="reviewer") != ""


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
