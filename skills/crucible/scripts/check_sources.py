"""Reject a research file that lacks web evidence.

Usage: python3 check_sources.py <research-file.md> [more files]

The file ends with a "## Sources" section, one line per source:
- https://a.org/paper | read | Google, Codex | accepted | cuts errors by half on 400 cases
"""
import re
import sys

MIN_SOURCES = 5
SOURCE_LINE = "'- <URL> | read or seen | <which search> | accepted or rejected | <why>'"


def address(line):
    """Return the page a line points to, so that one page linked twice counts once."""
    url = re.search(r"https?://[^\s|)>]+", line)
    return url.group().split("#")[0].rstrip("/") if url else ""


def problems(text):
    match = re.search(r"^##+\s*Sources\b(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    if not match:
        return [f"no '## Sources' section: add it with lines such as {SOURCE_LINE}"]
    lines = [line for line in match.group(1).splitlines() if "http" in line]
    found = []
    addresses = {address(line) for line in lines}
    if len(addresses) < MIN_SOURCES:
        found.append(f"{len(addresses)} different addresses, need at least {MIN_SOURCES}: add {SOURCE_LINE}")
    opened = 0
    for line in lines:
        fields = [field.strip().lower() for field in line.split(" | ", 4)]
        if len(fields) < 5 or not all(fields):
            found.append(f"write {SOURCE_LINE} in place of: {line.strip()}")
            continue
        if fields[1] not in ("read", "seen"):
            found.append(f"write read or seen in the second field of: {line.strip()}")
        if fields[3] not in ("accepted", "rejected"):
            found.append(f"write accepted or rejected in the fourth field of: {line.strip()}")
        if fields[1] == "read" and fields[3] == "accepted":
            opened += 1
    if not opened:
        found.append("no accepted source was opened: open one, then mark its line read and accepted")
    return found


def main(paths):
    failed = False
    for path in paths:
        with open(path, encoding="utf-8") as file:
            issues = problems(file.read())
        print(f"{'FAIL' if issues else 'ok'} {path}" + "".join(f"\n  - {issue}" for issue in issues))
        failed = failed or bool(issues)
    return 1 if failed else 0


GOOD_LINES = [f"- https://a.org/{number} | read | Google | accepted | why\n" for number in range(5)]
GOOD = "## Sources\n" + "".join(GOOD_LINES)
assert "no '## Sources' section" in problems("# x\nno sources")[0]
assert problems(GOOD) == []
assert problems("## Sources\n" + "".join(GOOD_LINES[:4]))[0].startswith("4 different addresses, need at least 5")
assert problems("## Sources\n" + GOOD_LINES[0] * 4 + GOOD_LINES[0].replace("/0", "/0/#part"))[0].startswith("1 different addresses")
assert len(problems(GOOD + "- https://b.org read\n")) == 1
assert len(problems(GOOD + GOOD_LINES[0].replace("accepted", "maybe"))) == 1
assert problems(GOOD.replace("read", "seen"))[0].startswith("no accepted source was opened")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
