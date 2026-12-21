"""Read one SearXNG JSON search of CANARY on stdin; print one line of problems, or nothing.

An engine fails when under half of its results mention TOKEN or its links are dead.
Brave served dead links for a week in 2026-11 and Bing served unrelated pages; nobody noticed.

Self-check: python3 -I searxng_health.py --test
"""

import collections
import json
import sys

CANARY = "espresso machine bottomless portafilter 54mm basket fit"
TOKEN = "portafilter"


def problems(response: dict) -> str:
    on_topic = collections.defaultdict(list)
    for result in response.get("results", []):
        text = (
            result["url"] + result.get("title", "") + result.get("content", "")
        ).lower()
        alive = not result["url"].startswith("http:///")
        for engine in result["engines"]:
            on_topic[engine].append(alive and TOKEN in text)
    failing = [
        f"{engine} ({sum(hits)} of {len(hits)} results on topic)"
        for engine, hits in on_topic.items()
        if sum(hits) * 2 < len(hits)
    ]
    healthy = len(on_topic) - len(failing)
    found = []
    if failing:
        found.append("off-topic or dead results from " + ", ".join(failing))
    if healthy < 2:
        found.append(f"only {healthy} engine(s) answering well")
    return "; ".join(found)


def self_check() -> None:
    good = {"url": "https://a.example/portafilter", "engines": ["yahoo", "yandex"]}
    junk = {"url": "https://b.example/lolita", "engines": ["bing"]}
    dead = {"url": "http:///go/v1/portafilter", "engines": ["brave"]}
    assert problems({"results": [good]}) == ""
    assert "bing (0 of 1" in problems({"results": [good, junk]})
    assert "brave (0 of 1" in problems({"results": [good, dead]})
    assert "only 0 engine(s)" in problems({"results": []})
    print("ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        self_check()
    elif sys.argv[1:] == ["--query"]:
        print(CANARY.replace(" ", "+"))
    else:
        try:
            print(problems(json.load(sys.stdin)))
        except ValueError:
            print("SearXNG returned no JSON")
