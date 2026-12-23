"""Reject a research file that lacks web evidence.

Usage: python3 check_sources.py <research-file.md> [more files]

The file ends with a "## Sources" section, one line per source:
- https://a.org/paper | read | Google, Codex | accepted | cuts errors by half on 400 cases
"""
import re
import sys

MIN_SOURCES = 5


def problems(text):
    match = re.search(r"^##+\s*Sources\b(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    if not match:
        return ["no '## Sources' section"]
    lines = [line for line in match.group(1).splitlines() if "http" in line]
    found = []
    if len(lines) < MIN_SOURCES:
        found.append(f"{len(lines)} sources with a URL, need at least {MIN_SOURCES}")
    opened = 0
    for line in lines:
        fields = [field.strip().lower() for field in line.split(" | ", 4)]
        if len(fields) < 5 or not all(fields):
            found.append(f"needs URL | read or seen | search | accepted or rejected | why: {line.strip()}")
            continue
        if fields[1] not in ("read", "seen"):
            found.append(f"not marked read or seen: {line.strip()}")
        if fields[3] not in ("accepted", "rejected"):
            found.append(f"not marked accepted or rejected: {line.strip()}")
        if fields[1] == "read" and fields[3] == "accepted":
            opened += 1
    if not opened:
        found.append("no accepted source was opened and read")
    return found


def main(paths):
    failed = False
    for path in paths:
        with open(path, encoding="utf-8") as file:
            issues = problems(file.read())
        print(f"{'FAIL' if issues else 'ok'} {path}" + "".join(f"\n  - {issue}" for issue in issues))
        failed = failed or bool(issues)
    return 1 if failed else 0


GOOD_LINE = "- https://a.org | read | Google | accepted | why\n"
assert problems("# x\nno sources") == ["no '## Sources' section"]
assert problems("## Sources\n" + GOOD_LINE * 5) == []
assert problems("## Sources\n" + GOOD_LINE * 4) == ["4 sources with a URL, need at least 5"]
assert len(problems("## Sources\n" + GOOD_LINE * 5 + "- https://b.org read\n")) == 1
assert len(problems("## Sources\n" + GOOD_LINE * 5 + GOOD_LINE.replace("accepted", "maybe"))) == 1
assert problems("## Sources\n" + GOOD_LINE.replace("read", "seen") * 5) == ["no accepted source was opened and read"]

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
