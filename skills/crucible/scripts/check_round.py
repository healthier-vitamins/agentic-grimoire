"""Refuse to start a round while an earlier one is incomplete.

Usage:
  python3 check_round.py <run folder>  check the run
  python3 check_round.py rows          print the form of each row it reads

The check prints everything that is missing, or that the run is paused or its end time has come, and
exits 1. Otherwise it prints "ok" and exits 0. It also links the chat to the run again, so the
reload after a compaction works even if the first link was missed.

It names the oldest unfinished round, and every one once the end time has come. The last two rounds
get every check. An older one that the Marks line covers must only have its verdicts and its whole
score, since the notes may have changed after it. A round exists once decisions.tsv has a bet, kept,
dropped or hold row with phase "round <N>"; other rows, such as plans, do not count.
ROW_FORMS below lists the rows it reads, and NOTE_LINES the lines of the top block of RUN.md.
Its Marks line switches on the checks of the newer rows: "- Marks: ..." for every round,
"- Marks (from round 5): ..." from round 5 on, for a log that began before those checks.

Codex grading in RUN.md says "off", "on" or "on for round <N>". No line means off. One round
covers round <N> and any review still owed by then. After that the line must say off.

Round 0 is the first version, built from what the models know, so it needs no web research.
"""
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import check_sources
import run_link

MIN_CANDIDATES = 2
MAX_EMPTY_ROUNDS = 3  # rounds in a row on one part with nothing kept, before the user is asked
VERDICTS = ("kept", "dropped", "hold")
NUMBER = r"-?\d+(?:,\d{3})*(?:\.\d+)?"


def amount(name):
    """Return the pattern of a number and its unit, such as "500 MB", "90%" or "9 of 10"."""
    return rf"(?P<{name}>{NUMBER})(?![\d.])(?P<{name}_unit>[^,;]*)"


LIMIT = re.compile(rf"(?P<measure>.+?) (?P<side>above|below) (?:(?:the )?(?P<baseline>baseline)|{amount('bound')})", re.I)
MEASURED = rf":? {amount('value')}(?:, baseline {amount('baseline')})?"  # what follows the name of the measure
MOVED = re.compile(rf"moved \+?({NUMBER})[^,;]*, spread ({NUMBER})", re.I)
AT_SIZE = re.compile(r"tested at size [^\d|;]*(\d[\d.,]*)", re.I)

# The cells after the time: phase | decision | why | evidence | result.
ROW_FORMS = {
    "bet": "bet <part>/<name>: <change> | <why>; closest dropped: <name and the new evidence, or none>; "
           "ceiling: <the whole's score if this part were perfect> | <source>"
           " | cheap check: <test>; drop if: <measure> above <number>, or <measure> below baseline",
    "kept": "kept <name>: <change> | <why> | runs/<folder> | <measure> <value>, baseline <value>; "
            "<one such pair for each drop if measure>; moved <its average paired difference; better is positive>, spread <spread>; tested at size <the size this test ran at>",
    "dropped": "dropped <name>: <change> | <why> | runs/<folder> | <score and the baseline's>",
    "hold": "hold <name>: <change> | <why>; settled by: <test> | runs/<folder> | <score and the baseline's>",
    "whole": "whole <version>: <gain or no gain> | <why> | runs/<folder> | <score of the whole product>, "
             "moved <change since the last whole, or in round 0 since what exists today; better is positive>, spread <spread>, on <fresh or practice> cases, at size <the size this score ran at>",
    "premise": "premise <name>: <the assumption the candidates share> | <why> | runs/<folder> | <what the direct test measured>",
    "continue": "continue <part>: <the user's yes> | <why> | <question number> | <what goes on>",
    "blocked": "blocked <name>: <what it waits for> | <why> | <evidence> | meanwhile: <the work that goes on>",
    "note": "note <name>: <why the kept, dropped or hold row of this name was a note and not a candidate> | <why> | <evidence> | <result>",
}
# Words a row must hold, in any cell, with text after them.
WORDS_NEEDED = {
    "bet": ("cheap check:", "drop if:", "closest dropped:"),
    "hold": ("settled by:",),
    "blocked": ("meanwhile:",),
}
NOTE_LINES = {
    "Goal": "<the goal and its pass mark>",
    "Real size": "<how big the real data is, such as 40,000 orders, or none>",
    "Ending": "<end YYYY-MM-DD HH:MM, or none>",
    "Round": "<number>",
    "Next": "<the next action>",
    "Rules": "<what every round must follow>",
    "Questions": "<Q1 title (default in use), or none>",
}


def row_to_write(verb, round_number, name="<name>"):
    return f"'round {round_number} | {ROW_FORMS[verb].replace('<name>:', name + ':')}'"


def read_log(log_text):
    """Turn the log into one record per named decision.

    A bet, kept or dropped row in another form becomes an "unreadable" record named after its
    first word, so that it is reported and not skipped.

    >>> log = "ts\\tround 2\\tbet speed/A: cache\\twhy\\ta.org\\tdrop if: slower"
    >>> read_log(log) == [{'line': 1, 'round': 2, 'verb': 'bet', 'part': 'speed', 'name': 'a', 'says': 'cache',
    ...     'cells': 'bet speed/A: cache | why | a.org | drop if: slower', 'evidence': 'a.org', 'result': 'drop if: slower'}]
    True
    >>> [(row["verb"], row["name"]) for row in read_log("ts\\tround 2\\tkept A, faster\\twhy\\truns/a\\t9 of 10")]
    [('unreadable', 'kept')]
    """
    records = []
    for line_number, line in enumerate(log_text.splitlines(), start=1):
        cells = [cell.strip() for cell in line.split("\t")]
        round_match = re.match(r"round (\d+)\b", cells[1], re.I) if len(cells) >= 3 else None
        if not round_match:
            continue
        verbs = "|".join([*ROW_FORMS, "codex owes", "codex done"])
        decision = re.match(rf"({verbs}) ([^:]+):(.*)", cells[2], re.I)
        if decision and len(cells) >= 6:
            verb, full_name, says = decision.groups()
            part, slash, name = full_name.partition("/")
            if not slash:
                part, name = "", full_name
        else:
            first_word = re.match(r"\W*(bet|kept|dropped)\b", cells[2], re.I)
            if not first_word:
                continue
            verb, part, name, says = "unreadable", "", first_word.group(1), ""
        records.append({
            "line": line_number,
            "round": int(round_match.group(1)),
            "verb": verb.lower(),
            "part": part.strip().lower(),
            "name": name.strip().lower(),
            "says": says.strip(),
            "cells": " | ".join(cells[2:]),
            "evidence": cells[4] if len(cells) > 4 else "",
            "result": cells[5] if len(cells) > 5 else "",
        })
    return records


def was_only_a_note(row, note):
    """Tell whether a note row takes back a row that began with a verdict. One with a test's numbers was a candidate.

    >>> note = {"round": 1, "name": "the old menu"}
    >>> was_only_a_note({"round": 1, "cells": "kept the old menu | no time | none | none"}, note)
    True
    >>> was_only_a_note({"round": 1, "cells": "kept the old menu: x | w | runs/a | right 2 of 10, baseline 5 of 10"}, note)
    False
    """
    is_named = re.match(rf"\W*({'|'.join(VERDICTS)}) {re.escape(note['name'])} *([:|]|$)", row["cells"], re.I)
    has_test = re.search(r"baseline:? \d|moved \W*\d|tested at size", row["cells"], re.I)
    return row["round"] == note["round"] and bool(is_named) and not has_test


def without_superseded(records):
    """Keep the newest of the rows that say the same thing, since a wrong row is corrected by a new one.

    A verdict logged again unchanged keeps its place, since the product did not change. An unreadable
    row goes once a later row of its kind and round can be read, and a row that was only a note goes once
    a "note" row says so.

    >>> log = "t\\tround 1\\tkept a: x\\tw\\te\\t9\\nt\\tround 1\\tdropped a: x\\tw\\te\\t4"
    >>> [(row["verb"], row["result"]) for row in without_superseded(read_log(log))]
    [('dropped', '4')]
    >>> log = "t\\tround 1\\tkept as it is: the old menu\\tw\\te\\tr\\nt\\tround 1\\tnote as it is: no candidate\\tw\\te\\tr"
    >>> [row["verb"] for row in without_superseded(read_log(log))]
    ['note']
    """
    names_with_a_bet = {record["name"] for record in records if record["verb"] == "bet"}
    newest = {}
    for record in records:
        kind = "verdict" if record["verb"] in VERDICTS else record["verb"]
        if kind == "unreadable":
            kind = record["line"]
        for key, older in list(newest.items()):
            if older["verb"] == "unreadable" and (older["round"], older["name"]) == (record["round"], record["verb"]):
                del newest[key]
        if kind == "note" and record["name"] not in names_with_a_bet:
            newest = {key: older for key, older in newest.items() if not was_only_a_note(older, record)}
        key = (record["round"], kind, record["name"])
        is_same_verdict = kind == "verdict" and key in newest and newest[key]["verb"] == record["verb"]
        if not is_same_verdict:
            newest.pop(key, None)  # so that the new row goes to the end
        newest[key] = record
    return list(newest.values())


def match_verdicts(records):
    """Return the bets without a verdict and the verdicts, both by the round of the bet and its name.

    A verdict belongs to the bet of its own round. Without one, it closes the oldest open bet of that name,
    or changes the verdict of the newest one, as when a hold is settled.

    >>> log = "t\\tround 1\\tbet a: x\\tw\\te\\tr\\nt\\tround 2\\tbet a: y\\tw\\te\\tr\\nt\\tround 2\\tkept a: y\\tw\\te\\t9"
    >>> open_bets, verdicts = match_verdicts(read_log(log))
    >>> list(open_bets), list(verdicts)
    ([(1, 'a')], [(2, 'a')])
    """
    bets = {(record["round"], record["name"]): record for record in records if record["verb"] == "bet"}
    verdicts = {}
    for record in records:
        if record["verb"] not in VERDICTS:
            continue
        bet = (record["round"], record["name"])
        if bet not in bets:
            same_name = sorted(key for key in bets if key[1] == record["name"] and key[0] < record["round"])
            still_open = [key for key in same_name if key not in verdicts]
            if same_name:
                bet = still_open[0] if still_open else same_name[-1]
        verdicts[bet] = record
    open_bets = {key: record for key, record in bets.items() if key not in verdicts}
    return open_bets, verdicts


def candidate_problems(records, round_number):
    open_bets, verdicts = match_verdicts(records)
    found = []
    candidates = 0
    for bet_round, name in sorted(open_bets):
        if bet_round <= round_number:
            found.append(f"candidate '{name}' has a bet in round {bet_round} and no verdict: "
                         f"log {row_to_write('kept', bet_round, name)}, or dropped or hold")
        if bet_round == round_number:
            candidates += 1
    candidates += sum(bet_round == round_number for bet_round, _ in verdicts)
    if candidates < MIN_CANDIDATES:
        found.append(f"{candidates} candidates in round {round_number}, need at least {MIN_CANDIDATES}: "
                     f"build another from {row_to_write('bet', round_number)}")
    for record in records:
        if record["verb"] not in VERDICTS or record["round"] != round_number:
            continue
        if not re.search(r"\d", re.sub(AT_SIZE, "", record["result"])):
            found.append(f"candidate '{record['name']}' has no score in its result cell: "
                         f"log it again as {row_to_write(record['verb'], record['round'], record['name'])}")
    return found


def numbers_in(text):
    """
    >>> numbers_in("2 tables, 16,000 rows"), numbers_in("none")
    (['2', '16000'], [])
    """
    return [number.rstrip(".,").replace(",", "") for number in re.findall(r"\d[\d.,]*", text)]


def names_a_file_of_the_run(evidence, run_folder):
    """Tell whether the cell names something in the run folder. The log cannot be its own evidence."""
    folder = run_folder.resolve()
    for path in [evidence, *re.split(r"[\s,;:`]+", evidence)]:
        file = (folder / path).resolve()
        # os.path.exists says False for a cell too long to be a path, where Path.exists raises.
        if folder in file.parents and os.path.exists(file) and file != folder / "decisions.tsv":
            return True
    return False


def as_number(text):
    return float(text.replace(",", ""))


def limits_in(bet):
    """Return the limits of a bet's drop rule, and the pieces that cannot be read as one.

    >>> limits, unreadable = limits_in({"result": "cheap check: 20 cases; drop if: cost above 1,500 USD, or finished tasks below the baseline"})
    >>> [(limit["measure"], limit["side"], limit["bound"], limit["bound_unit"], limit["baseline"]) for limit in limits]
    [('cost', 'above', '1,500', ' USD', None), ('finished tasks', 'below', None, None, 'baseline')]
    >>> limits_in({"result": "drop if: it feels slow"})
    ([], ['it feels slow'])
    """
    limits, unreadable = [], []
    rule = "".join(re.split(r"drop if:", bet["result"], maxsplit=1, flags=re.I)[1:])
    for piece in re.split(r",? or |,? and |;|, ", rule):
        limit = LIMIT.fullmatch(piece.strip())
        if limit:
            limits.append(limit)
        elif piece.strip():
            unreadable.append(piece.strip())
    return limits, unreadable


def crossing(limit, kept):
    """Return what is wrong with a kept row under one limit, None when the result stays within it."""
    # Looked up by its whole name, which may hold a number of its own, such as "wait after 3 retries".
    measure = re.compile(re.escape(limit["measure"]) + MEASURED, re.I)
    pieces = [measure.fullmatch(piece.strip()) for piece in re.split(r";|, (?!baseline )", kept["result"])]
    measured = next((piece for piece in pieces if piece), None)
    if not measured or (limit["baseline"] and not measured["baseline"]):
        return f"does not give '{limit['measure']} <value>, baseline <value>' for its limit '{limit[0]}'"
    bound, unit = (measured["baseline"], measured["baseline_unit"]) if limit["baseline"] else (limit["bound"], limit["bound_unit"])
    if measured["value_unit"].strip().lower() != unit.strip().lower():
        return f"gives '{measured[0]}' for its limit '{limit[0]}': write both amounts in the same unit"
    value, bound = as_number(measured["value"]), as_number(bound)
    is_crossed = value > bound if limit["side"].lower() == "above" else value < bound
    return f"crossed its own limit '{limit[0]}' with '{measured[0]}'" if is_crossed else None


def limit_problems(kept, all_records):
    """Hold a kept row against every limit logged for its name, so a loosened limit changes nothing.

    >>> log = "t\\tround 1\\tbet cost/a: x\\tw\\te\\tdrop if: memory above 500 MB\\nt\\tround 1\\tkept a: x\\tw\\te\\tmemory 515 MB"
    >>> bet, kept = read_log(log)
    >>> limit_problems(kept, [bet, kept])
    ["crossed its own limit 'memory above 500 MB' with 'memory 515 MB'"]
    """
    found = []
    for bet in all_records:
        if (bet["verb"], bet["name"]) != ("bet", kept["name"]) or bet["round"] > kept["round"]:
            continue
        for limit in limits_in(bet)[0]:
            problem = crossing(limit, kept)
            if problem and problem not in found:
                found.append(problem)
    return found


def moves_in(result):
    """Return each change with its spread.

    >>> moves_in("right 9 of 10, moved 3, spread 1; speed 4 s, moved \u22122, spread \u00b11")
    [(3.0, 1.0), (-2.0, 1.0)]
    """
    plain = result.replace("\u2212", "-").replace("\u00b1", "")
    return [(as_number(change), as_number(spread)) for change, spread in MOVED.findall(plain)]


def has_gained(moves):
    """Tell whether one change is up by more than its spread, and none is down by more."""
    return any(change > spread for change, spread in moves) and not any(change < -spread for change, spread in moves)


def whole_claim_problem(whole):
    """Compare the word gain with the numbers: one pass mark up by more than its spread, and none down by more.

    >>> whole_claim_problem({"says": "gain", "result": "210 of 263, moved 0, spread 2, on practice cases"})
    "says gain, and its numbers say no gain: write 'no gain'"
    >>> whole_claim_problem({"says": "gain", "result": "right 9 of 10, moved 3, spread 1; cost 4 USD, moved -0.2, spread 0.5, on 20 fresh cases"})
    """
    moves = moves_in(whole["result"])
    if not moves or not re.search(r"on (\d+ )?(fresh|practice) cases", whole["result"], re.I):
        return "lacks 'moved <change>, spread <spread>, on <fresh or practice> cases'"
    really = "gain" if has_gained(moves) else "no gain"
    says = "no gain" if whole["says"].lower().startswith("no gain") else "gain"
    return None if says == really else f"says {says}, and its numbers say {really}: write '{really}'"


def row_problems(records, all_records, round_number, real_size, run_folder):
    found = []
    real_sizes = [] if real_size.lower().startswith("none") else numbers_in(real_size)
    names_with_a_bet = {record["name"] for record in records if record["verb"] == "bet"}
    for record in records:
        if record["round"] != round_number:
            continue
        verb = record["verb"]
        if verb == "unreadable":
            found.append(f"line {record['line']} of the log cannot be read: log it again as six cells with tabs between them, "
                         f"the time and then {row_to_write(record['name'], round_number)}, "
                         f"or, when it was only a note, {row_to_write('note', round_number)}")
            continue
        if verb in VERDICTS and record["name"] not in names_with_a_bet:
            found.append(f"candidate '{record['name']}' has a verdict and no bet: log {row_to_write('bet', round_number)}, "
                         f"or, when it was only a note with no test behind it, {row_to_write('note', round_number, record['name'])}")
        missing = []
        if verb == "bet" and not record["part"]:
            missing.append("the part it works on, '<part>/<name>'")
        if verb == "bet" and round_number > 0 and not re.search(r"ceiling:[^;|]*\d", record["cells"], re.I):
            missing.append("'ceiling:' with a number after it")
        if verb == "bet" and not any(limits_in(record)):
            missing.append("a limit after 'drop if:' in its last cell")
        if verb == "bet" and limits_in(record)[1]:
            missing.append(f"a measure in '{limits_in(record)[1][0]}', as '<measure> above or below <number or baseline>'")
        for words in WORDS_NEEDED.get(verb, ()):
            if not re.search(re.escape(words) + r" *[^\s|;,.]", record["cells"], re.I):
                missing.append(f"'{words}' with text after it")
        size = AT_SIZE.search(record["result"]) or AT_SIZE.search(record["cells"])
        if verb == "kept" and real_sizes and not (size and numbers_in(size.group(1))[0] in real_sizes):
            missing.append(f"'tested at size {real_size}' (when the test was smaller, log hold)")
        if verb in VERDICTS and not names_a_file_of_the_run(record["evidence"], run_folder):
            missing.append("a file or folder of the run folder in its evidence cell, not the log")
        if missing:
            found.append(f"line {record['line']}, {verb} '{record['name']}', lacks {' and '.join(missing)}: "
                         f"log it again as {row_to_write(verb, round_number, record['name'])}")
        if verb == "kept":
            for problem in limit_problems(record, all_records):
                found.append(f"kept '{record['name']}' {problem}: give the missing value in {row_to_write('kept', round_number, record['name'])}, "
                             "or log a crossed limit as hold when the baseline crosses it too, else as dropped")
        moves = moves_in(record["result"])
        if verb == "kept" and moves and not has_gained(moves):
            found.append(f"kept '{record['name']}' has no gain above its spread, or a loss below it: write a change for the better as positive, "
                         f"or log {row_to_write('hold', round_number, record['name'])}")
        if verb == "whole" and whole_claim_problem(record):
            found.append(f"line {record['line']}, whole '{record['name']}', {whole_claim_problem(record)}. "
                         f"Log it again as {row_to_write('whole', round_number, record['name'])}")
    return found


def whole_row(records, round_number):
    """Return the round's newest score of the whole product, or None when a later verdict changed the product."""
    newest = None
    for record in records:
        if record["round"] != round_number:
            continue
        if record["verb"] in ("kept", "dropped"):
            newest = None
        is_scored = re.match(r"(no )?gain\b", record["says"], re.I) and re.search(r"\d", record["result"].split("moved")[0])
        if record["verb"] == "whole" and is_scored:
            newest = record
    return newest


def whole_problems(records, rounds, round_number):
    whole = whole_row(records, round_number)
    if not whole:
        return [f"round {round_number} has no score of the whole product after its last kept or dropped row: "
                f"log {row_to_write('whole', round_number)}. If nothing in the product changed, repeat the earlier score and say so"]
    earlier_rounds = [number for number in rounds if number < round_number]
    whole_before = whole_row(records, earlier_rounds[-1]) if earlier_rounds else None
    if not whole_before:
        return []
    for row in (whole_before, whole):
        if not row["says"].lower().startswith("no gain"):
            return []
    for record in records:
        if record["verb"] == "premise" and record["line"] > whole["line"] and re.search(r"\d", record["result"]):
            return []
    return [f"rounds {earlier_rounds[-1]} and {round_number} both brought no gain: test the assumption their candidates share, "
            f"then log {row_to_write('premise', round_number)}, with a number in the result"]


def empty_rounds_on(part, records, before_round):
    """Return the rounds that bet on a part since its last kept row or the user's last answer about it.

    >>> log = "\\n".join(f"t\\tround {number}\\tbet speed/a: x\\tw\\te\\tr" for number in (1, 2, 3))
    >>> empty_rounds_on("speed", read_log(log), before_round=4)
    [1, 2, 3]
    >>> empty_rounds_on("speed", read_log(log + "\\nt\\tround 3\\tcontinue speed: yes\\tw\\tQ4\\tr"), before_round=4)
    []
    """
    bets = [record for record in records if record["verb"] == "bet" and record["part"] == part]
    names = {bet["name"] for bet in bets}
    last_kept_round = -1
    answered_on_line = 0
    for record in records:
        if record["verb"] == "kept" and record["round"] < before_round and record["name"] in names and record["part"] in ("", part):
            last_kept_round = max(last_kept_round, record["round"])
        if record["verb"] == "continue" and record["name"] == part:
            answered_on_line = record["line"]
    empty = {bet["round"] for bet in bets if bet["line"] > answered_on_line and last_kept_round < bet["round"] < before_round}
    return sorted(empty)


def stopped_parts(records, round_number):
    """Return the parts that may get no bet in this round, each with its empty rounds."""
    stopped = {}
    for part in sorted({record["part"] for record in records if record["verb"] == "bet" and record["part"]}):
        empty = empty_rounds_on(part, records, round_number)
        if len(empty) >= MAX_EMPTY_ROUNDS:
            stopped[part] = f"part '{part}' kept nothing in rounds {', '.join(map(str, empty))}"
    return stopped


def stopped_part_problems(records, round_number):
    found = []
    for part, reason in stopped_parts(records, round_number).items():
        bets = [record for record in records if (record["verb"], record["part"], record["round"]) == ("bet", part, round_number)]
        if bets:
            found.append(f"{reason}, and round {round_number} bet on it again: ask the user, then log {row_to_write('continue', round_number)}")
    return found


def research_problems(run_folder, round_number):
    files = sorted((run_folder / "research").glob(f"round{round_number}-*.md"))
    if not files:
        return [f"no web research: write research/round{round_number}-<angle>.md"]
    found = []
    for file in files:
        for problem in check_sources.problems(file.read_text(encoding="utf-8")):
            found.append(f"research/{file.name}: {problem}")
    return found


def report_problems(run_folder, round_number, marks):
    report = run_folder / "reports" / f"round{round_number}.md"
    if not report.is_file():
        return [f"no progress report: write reports/{report.name}"]
    text = report.read_text(encoding="utf-8")
    found = []
    if round_number > 0 and "](http" not in text:
        found.append(f"reports/{report.name} has no link to a source: add [<site>](https://...)")
    for mark in marks:
        if mark.lower() not in text.lower():
            found.append(f"reports/{report.name} leaves out a pass mark: add '{mark}: <score now>, <score of what exists today>'")
    return found


def read_notes(run_folder):
    """Return the top block of RUN.md, "" when the file is not there."""
    notes_file = run_folder / "RUN.md"
    return run_link.opening_block(notes_file.read_text(encoding="utf-8")) if notes_file.is_file() else ""


def note(notes, name):
    line = re.search(rf"^- {name}:[ \t]*(\S.*)$", notes, re.M)
    return line.group(1).strip() if line else ""


def read_marks(notes):
    """Return the round from which the newer rows are checked, and the name of each pass mark.

    >>> read_marks("- Marks: speed, right first"), read_marks("- Marks (from round 5): speed"), read_marks("")
    ((0, ['speed', 'right first']), (5, ['speed']), (None, []))
    """
    line = re.search(r"^- Marks(?: \(from round (\d+)\))?:[ \t]*(\S.*)$", notes, re.M)
    if not line:
        return None, []
    names = [name.strip() for name in line.group(2).split(",") if name.strip()]
    return int(line.group(1) or 0), names


def notes_problems(notes, last_round, log_text):
    if not notes:
        return ["no RUN.md"]
    found = []
    for question in run_link.questions_past_their_time(notes, datetime.now()):
        found.append(f"{question} is past its go-ahead time: go ahead as recommended, tell the user, and take it off the Questions line")
    for name, value in NOTE_LINES.items():
        if not note(notes, name):
            found.append(f"the top block of RUN.md needs the line '- {name}: {value}'")
    if read_marks(notes)[0] is None:
        found.append("the top block of RUN.md needs the line '- Marks: <short name of each pass mark, with commas>', or, when the log "
                     f"began before this line existed, '- Marks (from round {last_round + 1}): <names>', which leaves the older rows as they are")
    round_line = note(notes, "Round")
    if round_line and not re.match(rf"({last_round}|{last_round + 1})\b", round_line):
        found.append(f"RUN.md says round {round_line}, the log says {last_round}: write '- Round: {last_round}'")
    questions = note(notes, "Questions")
    if questions and not re.match(r"none\b|.*\bQ\d+", questions, re.I):
        found.append("the questions in RUN.md are not numbered: write '- Questions: Q1 <title>, Q2 <title>' or '- Questions: none'")
    log_rows = [line for line in log_text.splitlines() if line.strip() and not line.startswith("ts\t")]
    if note(notes, "Log rows") != str(len(log_rows)):
        found.append(f"RUN.md was not brought up to date after the last log row: do that, then write '- Log rows: {len(log_rows)}' in its top block")
    if len(notes) > run_link.MAX_NOTES_CHARACTERS:
        found.append(f"the top block of RUN.md has {len(notes)} characters and the reload after a compaction cuts it at "
                     f"{run_link.MAX_NOTES_CHARACTERS}: move detail below the second heading")
    return found


def codex_grading(notes):
    """Return the Codex grading setting, "off" when the line is not there."""
    return note(notes, "Codex grading").lower() or "off"


def codex_grading_problems(setting, records, last_round, last_round_is_complete):
    if setting in ("off", "on"):
        return []
    one_round = re.fullmatch(r"on for round (\d+)", setting)
    if not one_round:
        return [f"Codex grading in RUN.md says '{setting}', it must say off, on, or on for round <N>"]
    covered_round = int(one_round.group(1))
    is_closed = covered_round < last_round or (covered_round == last_round and last_round_is_complete)
    if not is_closed or reviews_codex_owes(records, setting):
        return []
    return [f"Codex grading was on for round {covered_round} only, and that round is closed: set it to off"]


def codex_grading_covers(setting, round_number):
    """Tell whether a review owed from this round still counts.

    One round also covers earlier rounds, so a new request does not hide a review still owed.

    >>> [codex_grading_covers("on for round 3", number) for number in (1, 3, 4)]
    [True, True, False]
    """
    one_round = re.fullmatch(r"on for round (\d+)", setting)
    return setting == "on" or (one_round is not None and round_number <= int(one_round.group(1)))


def reviews_codex_owes(records, setting):
    """Return the reviews still owed from the rounds the setting covers.

    >>> records = [{"round": 1, "verb": "codex owes", "name": "a", "result": "resets 18:00"}]
    >>> reviews_codex_owes(records, "on for round 1")
    {'a': 'resets 18:00'}
    >>> reviews_codex_owes(records, "off")
    {}
    """
    owed = {}
    for record in records:
        if record["verb"] == "codex owes" and codex_grading_covers(setting, record["round"]):
            owed[record["name"]] = record["result"]
        if record["verb"] == "codex done":
            owed.pop(record["name"], None)
    return owed


def one_round_problems(run_folder, records, all_records, rounds, round_number, notes):
    first_checked_round, marks = read_marks(notes)
    has_new_rows = first_checked_round is not None and round_number >= first_checked_round
    found = candidate_problems(records, round_number)
    if round_number not in rounds[-2:]:
        return found + whole_problems(records, rounds, round_number)
    if has_new_rows:
        found += row_problems(records, all_records, round_number, note(notes, "Real size"), run_folder)
        found += whole_problems(records, rounds, round_number)
        found += stopped_part_problems(records, round_number)
    if round_number > 0:
        found += research_problems(run_folder, round_number)
    found += report_problems(run_folder, round_number, marks if has_new_rows else [])
    return found


def candidate_rounds(records):
    """Return the rounds that hold a candidate's row. A plan for the next round does not start it."""
    return sorted({record["round"] for record in records if record["verb"] in ("bet", *VERDICTS, "unreadable")})


def round_problems(run_folder, names_every_round=False):
    log_file = run_folder / "decisions.tsv"
    if not log_file.is_file():
        return ["no decisions.tsv"]
    log_text = log_file.read_text(encoding="utf-8")
    all_records = read_log(log_text)
    records = without_superseded(all_records)
    rounds = candidate_rounds(records)
    if not rounds:
        return [f"the log has no candidate: log {row_to_write('bet', 0)}"]

    notes = read_notes(run_folder)
    found = []
    first_checked_round = read_marks(notes)[0]
    covered = [number for number in rounds if first_checked_round is not None and number >= first_checked_round]
    for round_number in sorted({*covered, *rounds[-2:]}):
        found += one_round_problems(run_folder, records, all_records, rounds, round_number, notes)
        if found and not names_every_round:
            break  # the oldest unfinished round comes first
    found += notes_problems(notes, rounds[-1], log_text)
    found += codex_grading_problems(codex_grading(notes), all_records, rounds[-1], last_round_is_complete=not found)
    return found


def print_rows():
    print("The cells after the time, with a tab in place of each ' | '. No two parts share a candidate name:")
    for verb in ROW_FORMS:
        print(row_to_write(verb, "<N>").strip("'"))


def main(run_folder):
    run_link.main(["start", str(run_folder)])
    notes = read_notes(run_folder)
    if run_link.is_paused(notes):
        print("PAUSED: start nothing until the user says resume, then take PAUSED out of the Ending line")
        return 1
    if run_link.end_has_come(notes, datetime.now()):
        print("STOP, the end time the user set has come: start no new round, hand over the best version")
        for problem in round_problems(run_folder, names_every_round=True):
            print(f"  - not done: {problem}")
        return 1
    found = round_problems(run_folder)
    print("ok, start the next round" if not found else "FAIL, finish this first")
    for problem in found:
        print(f"  - {problem}")
    if (run_folder / "decisions.tsv").is_file():
        records = read_log((run_folder / "decisions.tsv").read_text(encoding="utf-8"))
        for name, reset in reviews_codex_owes(records, codex_grading(notes)).items():
            print(f"  note: Codex still owes a review of '{name}' ({reset}). Run it now if its quota is back.")
        next_round = max(candidate_rounds(records), default=0) + 1
        for reason in stopped_parts(without_superseded(records), next_round).values():
            print(f"  note: {reason}, so it stops. Ask the user about it, bet on other parts, and after a yes log {row_to_write('continue', next_round)}.")
    return 1 if found else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if sys.argv[1] == "rows":
        sys.exit(print_rows())
    sys.exit(main(Path(sys.argv[1])))
