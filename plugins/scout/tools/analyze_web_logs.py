#!/usr/bin/env python3
"""Summarize ~/.claude/web-logs/*.jsonl: how each web tool tier performed, and which tiers answered.

Usage: python3 -I analyze-web-logs.py [--days 7]
       python3 -I analyze-web-logs.py --session ID [--days 30]   (postmortem timeline)
"""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Claude and Codex sessions log apart (the gate picks the folder); the review reads both.
LOG_DIRS = [Path.home() / ".claude" / "web-logs", Path.home() / ".codex" / "web-logs"]


def load_records(since):
    records = []
    for log_file in sorted(
        path for folder in LOG_DIRS for path in folder.glob("web-*.jsonl")
    ):
        for line in log_file.read_text().splitlines():
            record = json.loads(line)
            if datetime.fromisoformat(record["ts"]) >= since:
                records.append(record)
    return records


def tool_call_stats(records):
    started = {
        r["tool_use_id"]: r
        for r in records
        if r["event"] == "PreToolUse" and r.get("tool_use_id")
    }
    stats = defaultdict(
        lambda: {
            "calls": 0,
            "failed": 0,
            "empty": 0,
            "blocked": Counter(),
            "seconds": [],
        }
    )
    for record in records:
        if record["event"] not in ("PostToolUse", "PostToolUseFailure"):
            continue
        tier = stats[record["tier"]]
        tier["calls"] += 1
        tier["failed"] += record["event"] == "PostToolUseFailure"
        tier["empty"] += bool(record.get("empty"))
        tier["blocked"].update(record.get("block_signals", []))
        start = started.get(record.get("tool_use_id"))
        if start:
            tier["seconds"].append(
                (
                    datetime.fromisoformat(record["ts"])
                    - datetime.fromisoformat(start["ts"])
                ).total_seconds()
            )
    return stats


def print_report(records):
    stats = tool_call_stats(records)
    print(
        f"{'tier':<10} {'calls':>5} {'failed':>6} {'empty':>5} {'median s':>8}  block signals"
    )
    for name, tier in sorted(stats.items(), key=lambda item: -item[1]["calls"]):
        median = f"{statistics.median(tier['seconds']):.1f}" if tier["seconds"] else "-"
        blocked = (
            ", ".join(
                f"{signal}×{count}" for signal, count in tier["blocked"].most_common()
            )
            or "-"
        )
        print(
            f"{name:<10} {tier['calls']:>5} {tier['failed']:>6} {tier['empty']:>5} {median:>8}  {blocked}"
        )

    print_gate_report(records)
    print_captcha_report(records)
    print_search_comparison(records)

    notes = [r for r in records if r["event"] == "TaskNote"]
    print(f"\n{len(notes)} task notes")
    print("answered by:", dict(Counter(n["answered_by"] for n in notes).most_common()))
    print("results:    ", dict(Counter(n["result"] for n in notes)))
    print("login needed:", dict(Counter(n["login_needed"] for n in notes)))
    print("fallback chains:")
    for chain, count in Counter(n["fallbacks"] or "(none)" for n in notes).most_common(
        10
    ):
        print(f"  {count:>3}  {chain}")


def _from_cache(state):
    return any(query.get("tier") == "cache" for query in state.get("queries", []))


def print_search_comparison(records):
    """SearXNG vs Claude vs Codex, from web-facts' SearchUnion lines: who ran, who found what alone.

    >>> line = {"event": "SearchUnion", "mode": "compare", "providers": {"searxng": {"status": "ok"}, "codex": {"status": "failed"}},
    ...         "coverage": {"searxng": {"pages": 2, "only_here": 1, "missed": 1}, "codex": {"pages": 0, "only_here": 0, "missed": 3}},
    ...         "results": [{"url": "https://a.com/x", "found_by": ["searxng"]}, {"url": "https://b.com/", "found_by": ["searxng", "codex"]}]}
    >>> print_search_comparison([line])
    <BLANKLINE>
    search comparisons: 1 {'compare': 1}
      search    runs  ok  failed  unavailable  skipped  pages  only here  missed
      searxng      1   1       0            0        0      2          1       1
      codex        1   0       1            0        0      0          0       3
      pages found by every search that ran: 2 of 2
      sites only searxng found: {'a.com': 1}
    """
    unions = [r for r in records if r["event"] == "SearchUnion" and "coverage" in r]
    fresh = [
        r
        for r in unions
        if not any(_from_cache(state) for state in r["providers"].values())
    ]
    cached_runs = len(unions) - len(fresh)
    unions = fresh  # a reused result says nothing new about that search
    if not unions:
        return
    print(
        f"\nsearch comparisons: {len(unions)} {dict(Counter(r['mode'] for r in unions))}"
    )
    print(
        f"  {'search':<8} {'runs':>5} {'ok':>3} {'failed':>7} {'unavailable':>12} {'skipped':>8} {'pages':>6} {'only here':>10} {'missed':>7}"
    )
    totals = defaultdict(Counter)
    for record in unions:
        for name, state in record["providers"].items():
            totals[name]["runs"] += 1
            totals[name][state["status"] if state["status"] != "partial" else "ok"] += 1
            totals[name].update(record["coverage"].get(name, {}))
    for name, total in totals.items():
        print(
            f"  {name:<8} {total['runs']:>5} {total['ok']:>3} {total['failed']:>7} {total['unavailable']:>12}"
            f" {total['skipped']:>8} {total['pages']:>6} {total['only_here']:>10} {total['missed']:>7}"
        )
    if cached_runs:
        print(
            f"  left out: {cached_runs} comparisons that reused a cached Claude or Codex result"
        )
    agreed = pages = 0
    only_sites = defaultdict(Counter)
    for record in unions:
        ran = {
            name
            for name, state in record["providers"].items()
            if state["status"] in ("ok", "partial")
        }
        for result in record["results"]:
            pages += 1
            agreed += ran <= set(result["found_by"])
            if len(result["found_by"]) == 1:
                site = result["url"].split("/")[2].removeprefix("www.")
                only_sites[result["found_by"][0]][site] += 1
    print(f"  pages found by every search that ran: {agreed} of {pages}")
    tiers = Counter(
        q["tier"]
        for r in unions
        for s in r["providers"].values()
        for q in s.get("queries", [])
        if "tier" in q
    )
    if tiers:
        print(f"  your search answered by: {dict(tiers)}")
    for name, sites in only_sites.items():
        print(f"  sites only {name} found: {dict(sites.most_common(5))}")


def print_gate_report(records):
    """What the web gate (pace, cache, site rests) did this period."""
    gates = [r for r in records if r["event"] == "Gate"]
    if not gates:
        return
    decisions = Counter(g["decision"] for g in gates)
    waits = [g["waited_s"] for g in gates if g["decision"] == "passed"]
    rested_sites = Counter(
        s for r in records if r["event"] == "Breaker" for s in r["sites"]
    )
    print(f"\nweb gate: {len(gates)} calls checked, decisions {dict(decisions)}")
    print(f"  cache hit rate: {decisions['cached'] / len(gates):.0%}")
    if waits:
        print(
            f"  wait before a call: median {statistics.median(waits):.1f} s, max {max(waits):.1f} s"
        )
    print(f"  sites rested after a block: {dict(rested_sites.most_common(10)) or '-'}")


def print_captcha_report(records):
    """Each challenge Neko met, how it ended, and how many helper tries it took."""
    captchas = [r for r in records if r["event"] == "Captcha"]
    if not captchas:
        return
    endings = Counter(
        r["stage"] if r["stage"] != "cleared" else f"cleared by {r['by']}"
        for r in captchas
        if r["stage"] in ("cleared", "expired", "handed_over")
    )
    helpers = [r for r in captchas if r["stage"] == "helper"]
    gave_up = sum(r["gave_up"] for r in helpers)
    print(f"\ncaptchas: {sum(r['stage'] == 'seen' for r in captchas)} seen")
    print(f"  helper runs: {len(helpers)} ({gave_up} gave up)")
    print(f"  outcomes: {dict(endings) or '-'}")
    errors = [r for r in records if r["event"] == "GateError"]
    if errors:
        print(f"  gate errors: {len(errors)}, last: {errors[-1]['error']}")


def session_timeline(records, session_id):
    """Every logged step of one session in order: calls, gate decisions, captchas, errors.

    Gate lines written before 2026-12-03 carry no session_id, so they join by tool_use_id.
    """
    tool_ids = {r["tool_use_id"] for r in records if r.get("session_id") == session_id}
    mine = [
        r
        for r in records
        if r.get("session_id") == session_id or r.get("tool_use_id") in tool_ids
    ]
    finished = {
        r["tool_use_id"]
        for r in mine
        if r["event"] in ("PostToolUse", "PostToolUseFailure")
    }
    started = {r["tool_use_id"]: r for r in mine if r["event"] == "PreToolUse"}
    lines = []
    for r in mine:
        event = r["event"]
        when = r["ts"][11:19]
        what = (
            r.get("query")
            or r.get("url")
            or r.get("function")
            or r.get("code")
            or r.get("command")
        )
        if event == "PreToolUse":
            if r["tool_use_id"] not in finished:
                lines.append(
                    f"{when} NO RESULT  {r['tier']} {what} (cancelled or hung)"
                )
            continue
        if event in ("PostToolUse", "PostToolUseFailure"):
            start = started.get(r["tool_use_id"])
            took = (
                (
                    datetime.fromisoformat(r["ts"])
                    - datetime.fromisoformat(start["ts"])
                ).total_seconds()
                if start
                else 0
            )
            what = what or (start and (start.get("query") or start.get("url"))) or ""
            if event == "PostToolUseFailure":
                status = f"FAILED: {r.get('error', '')[:120]}"
            else:
                flags = r.get("block_signals", []) + (
                    ["empty"] if r.get("empty") else []
                )
                status = f"ok {r['response_chars']} chars" + (
                    f" [{', '.join(flags)}]" if flags else ""
                )
            lines.append(f"{when} {r['tier']:<9} {took:5.1f}s {status}  {what}"[:220])
        elif event == "Gate":
            if r["decision"] != "passed" or r["waited_s"] >= 1:
                lines.append(
                    f"{when} gate      {r['decision']} after {r['waited_s']}s  {r['sites']}"
                )
        elif event == "Captcha":
            extra = {
                k: v
                for k, v in r.items()
                if k
                not in (
                    "ts",
                    "event",
                    "session_id",
                    "tool_use_id",
                    "kind",
                    "stage",
                    "sites",
                )
            }
            lines.append(
                f"{when} CAPTCHA   {r['stage']:<11} {r['sites']} {json.dumps(extra)}"[
                    :300
                ]
            )
        else:
            rest = {
                k: v for k, v in r.items() if k not in ("ts", "event", "session_id")
            }
            lines.append(f"{when} {event.upper():<9} {json.dumps(rest)}"[:300])
    return lines


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--session", help="print one session's timeline instead")
    args = parser.parse_args()
    records = load_records(datetime.now(UTC) - timedelta(days=args.days))
    if args.session:
        print("\n".join(session_timeline(records, args.session)) or "nothing logged")
    else:
        print_report(records)
