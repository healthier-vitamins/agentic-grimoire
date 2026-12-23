"""Reject a research file that lacks web evidence.

Usage: python3 check_sources.py <research-file.md> [more files]
"""
import re
import sys

MIN_SOURCES = 5


def problems(text):
    found = []
    match = re.search(r"^##+\s*Sources\b(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    if not match:
        return ["no '## Sources' section"]
    lines = [line for line in match.group(1).splitlines() if "http" in line]
    if len(lines) < MIN_SOURCES:
        found.append(f"{len(lines)} sources with a URL, need at least {MIN_SOURCES}")
    unmarked = [line for line in lines if not re.search(r"\b(read|seen)\b", line, re.I)]
    if unmarked:
        found.append(f"{len(unmarked)} sources not marked read or seen")
    if not any(re.search(r"\bread\b", line, re.I) for line in lines):
        found.append("no source marked read")
    return found


def main(paths):
    failed = False
    for path in paths:
        issues = problems(open(path, encoding="utf-8").read())
        print(f"{'FAIL' if issues else 'ok'} {path}" + "".join(f"\n  - {i}" for i in issues))
        failed = failed or bool(issues)
    return 1 if failed else 0


assert problems("# x\nno sources") == ["no '## Sources' section"]
assert problems("## Sources\n" + "".join(f"- https://a.org/{i} read\n" for i in range(5))) == []
assert "1 sources not marked read or seen" in problems(
    "## Sources\n" + "".join(f"- https://a.org/{i} seen\n" for i in range(4)) + "- https://b.org\n")

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
