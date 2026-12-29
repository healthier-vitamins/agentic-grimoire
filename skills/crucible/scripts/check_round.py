"""Refuse to start a round while the last one is incomplete.

Usage: python3 check_round.py <run folder>

Prints everything that is missing, or that the end time has come, and exits 1. Otherwise it
prints "ok" and exits 0. It also links the chat to the run again, so the reload after a
compaction works even if the first link was missed.

What it reads in decisions.tsv, where <N> is the round and <name> the candidate:
  phase "round <N>", decision "bet <name>: ..."
  phase "round <N>", decision "kept <name>: ..." or "dropped <name>: ...", result with the score
  decision "codex owes <name>: ..." and later "codex done <name>: ..."

What it reads in RUN.md about Codex grading: "off", "on" or "on for round <N>". No line means off.
One round covers round <N> and any review still owed by then. After that the line must say off.

Round 0 is the first version, built from what the models know, so it needs no web research.
"""
import re
import sys
from datetime import datetime
from pathlib import Path

import check_sources
import run_link

MIN_CANDIDATES = 2
NOTE_FIELDS = ("Goal", "Ending", "Round", "Next", "Rules", "Questions")


def read_log(log_text):
    """Turn the log into one record per named decision.

    >>> read_log("ts\\tround 2\\tkept A: faster\\twhy\\truns/a\\t9 of 10")
    [{'round': 2, 'verb': 'kept', 'name': 'a', 'result': '9 of 10'}]
    """
    records = []
    for line in log_text.splitlines():
        cells = line.split("\t")
        if len(cells) < 6:
            continue
        round_match = re.match(r"round (\d+)\b", cells[1].strip(), re.I)
        if not round_match:
            continue
        decision = re.match(r"(bet|kept|dropped|codex owes|codex done) ([^:]+):", cells[2].strip(), re.I)
        records.append({
            "round": int(round_match.group(1)),
            "verb": decision.group(1).lower() if decision else "",
            "name": decision.group(2).strip().lower() if decision else "",
            "result": cells[5].strip(),
        })
    return records


def candidate_problems(records, last_round):
    bets = set()
    verdicts = {}
    for record in records:
        if record["verb"] == "bet":
            bets.add(record["name"])
        if record["verb"] in ("kept", "dropped"):
            verdicts[record["name"]] = record

    found = []
    for name in sorted(bets - set(verdicts)):
        found.append(f"candidate '{name}' has a bet and no kept or dropped row")
    judged = [record for record in verdicts.values() if record["round"] == last_round]
    if len(judged) < MIN_CANDIDATES:
        found.append(f"{len(judged)} candidates kept or dropped in round {last_round}, need at least {MIN_CANDIDATES}")
    for record in judged:
        if not re.search(r"\d", record["result"]):
            found.append(f"candidate '{record['name']}' has no score in its result cell")
    return found


def research_problems(run_folder, last_round):
    files = sorted((run_folder / "research").glob(f"round{last_round}-*.md"))
    if not files:
        return [f"no web research: research/round{last_round}-<angle>.md"]
    found = []
    for file in files:
        for problem in check_sources.problems(file.read_text(encoding="utf-8")):
            found.append(f"research/{file.name}: {problem}")
    return found


def report_problems(run_folder, last_round):
    report = run_folder / "reports" / f"round{last_round}.md"
    if not report.is_file():
        return [f"no progress report: reports/{report.name}"]
    if last_round > 0 and "](http" not in report.read_text(encoding="utf-8"):
        return [f"reports/{report.name} has no link to a source"]
    return []


def notes_problems(run_folder, last_round):
    notes_file = run_folder / "RUN.md"
    if not notes_file.is_file():
        return ["no RUN.md"]
    notes = run_link.opening_block(notes_file.read_text(encoding="utf-8"))
    fields = dict(re.findall(r"^- (\w+):[ \t]*(.*)$", notes, re.M))
    found = []
    for question in run_link.questions_past_their_time(notes, datetime.now()):
        found.append(f"{question} is past its go-ahead time: go ahead as recommended, tell the user, and take it off the Questions line")
    for name in NOTE_FIELDS:
        if not fields.get(name, "").strip():
            found.append(f"the top block of RUN.md has no '- {name}: ...' line")
    if fields.get("Round") and not re.match(rf"{last_round}\b", fields["Round"]):
        found.append(f"RUN.md says round {fields['Round']}, the log says {last_round}")
    if fields.get("Questions") and not re.match(r"none\b|.*\bQ\d+", fields["Questions"], re.I):
        found.append("the questions in RUN.md are not numbered (Q1, Q2) and do not say none")
    if notes_file.stat().st_mtime < (run_folder / "decisions.tsv").stat().st_mtime:
        found.append("RUN.md is older than the last log row, bring it up to date")
    return found


def codex_grading(run_folder):
    """Return the setting in the top block of RUN.md, "off" when it is not there."""
    notes_file = run_folder / "RUN.md"
    if not notes_file.is_file():
        return "off"
    notes = run_link.opening_block(notes_file.read_text(encoding="utf-8"))
    line = re.search(r"^- Codex grading:[ \t]*(\S.*)$", notes, re.M)
    return line.group(1).strip().lower() if line else "off"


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


def round_problems(run_folder):
    log_file = run_folder / "decisions.tsv"
    if not log_file.is_file():
        return ["no decisions.tsv"]
    records = read_log(log_file.read_text(encoding="utf-8"))
    if not records:
        return ["the log has no row with phase 'round <N>'"]
    last_round = max(record["round"] for record in records)

    found = candidate_problems(records, last_round)
    if last_round > 0:
        found += research_problems(run_folder, last_round)
    found += report_problems(run_folder, last_round)
    found += notes_problems(run_folder, last_round)
    found += codex_grading_problems(codex_grading(run_folder), records, last_round, last_round_is_complete=not found)
    return found


def main(run_folder):
    run_link.main(["start", str(run_folder)])
    notes_file = run_folder / "RUN.md"
    if notes_file.is_file() and run_link.end_has_come(notes_file.read_text(encoding="utf-8"), datetime.now()):
        print("STOP, the end time the user set has come: start no new round, hand over the best version")
        return 1
    found = round_problems(run_folder)
    print("ok, start the next round" if not found else "FAIL, finish the last round first")
    for problem in found:
        print(f"  - {problem}")
    if (run_folder / "decisions.tsv").is_file():
        records = read_log((run_folder / "decisions.tsv").read_text(encoding="utf-8"))
        for name, reset in reviews_codex_owes(records, codex_grading(run_folder)).items():
            print(f"  note: Codex still owes a review of '{name}' ({reset}). Run it now if its quota is back.")
    return 1 if found else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
