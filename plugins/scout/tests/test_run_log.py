"""Tests for the post-mortem trail: tools/run_log.py, and how analyze_web_logs.py prints it."""

import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import analyze_web_logs
import pytest
import run_log
import web_facts

TOOLS = Path(run_log.__file__).parent
GUIDE = "https://luma.example/guide"
PRICES = "https://luma.example/prices"


@pytest.fixture
def logs(monkeypatch, tmp_path):
    """Sends the web log to a folder of its own, and returns a reader of its records."""
    gate = web_facts.web_gate
    monkeypatch.setattr(gate, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(gate, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(gate, "_notify", lambda *_: None)
    monkeypatch.setattr(web_facts, "NATIVE_CACHE", tmp_path / "native")
    monkeypatch.setattr(analyze_web_logs, "LOG_DIRS", [tmp_path / "logs"])
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "chat-1")
    return lambda: analyze_web_logs.load_records(datetime.now(UTC) - timedelta(hours=1))


@pytest.fixture
def fake_web(monkeypatch):
    """Google shows a captcha, SearXNG stands in, Codex cannot open its own find, Claude is absent."""
    hit = lambda url: {"title": url, "url": url, "snippet": "text"}

    def gate_lets_through(tool_name, tool_input, fetch):
        try:
            return fetch(), None
        except RuntimeError as error:
            return None, f"fetch failed: {error}"

    def neko(url):
        if url == GUIDE:
            raise RuntimeError("the page took too long")
        return "prices " * 60

    def codex_cannot_open(command):
        raise RuntimeError("the page did not open")

    fakes = {
        "_fetch_when_allowed": gate_lets_through,
        "_run_google_helper": lambda url: json.dumps({"challenge": True}),
        "_get_json": lambda url: json.dumps({"results": [hit(GUIDE)]}),
        "native_unavailable": lambda name: (
            "not installed" if name == "claude" else None
        ),
        "NATIVE_SEARCHES": {"codex": lambda query: [hit(PRICES)]},
        "_run_page_helper": neko,
        "_crawl": lambda url, mode: json.dumps({"markdown": "guide " * 60}),
        "_run_cli": codex_cannot_open,
        "extract_answer": lambda *_: {
            "answer": "ok",
            "found": True,
            "answered_by": "m",
            "gaps": ["secret gap"],
            "unsupported": ["x"],
        },
    }
    for name, fake in fakes.items():
        monkeypatch.setattr(web_facts, name, fake)
    monkeypatch.setattr(web_facts.answer_model, "pick_model", lambda *_: "m")


def run_items(monkeypatch, tmp_path, item):
    (tmp_path / "items.json").write_text(json.dumps([item]))
    arguments = ["web-facts", str(tmp_path / "items.json"), str(tmp_path / "out")]
    monkeypatch.setattr(sys, "argv", arguments)
    web_facts.main()


def test_a_run_can_be_followed_from_its_log(
    logs, fake_web, monkeypatch, tmp_path, capsys
):
    item = {
        "id": "luma",
        "queries": ["luma price"],
        "why": ["its own page would list prices"],
        "from": "memory",
        "ask": "What does it cost?",
    }
    run_items(monkeypatch, tmp_path, item)
    printed = capsys.readouterr()
    summary = json.loads(printed.out)
    assert summary["read_by"] == {GUIDE: "crawl4ai", PRICES: "neko"}
    assert f"analyze-web-logs --run {summary['run']}" in printed.err

    timeline = "\n".join(analyze_web_logs.run_timeline(logs(), "last"))
    for expected in (
        f"run {summary['run']}, chat chat-1",
        "ITEM     luma: What does it cost?",
        "SEARCH   yours: luma price  [ok, by searxng",
        "chosen because: its own page would list prices (terms from: memory)",
        "gap: secret gap",
        "1 facts set aside",
        "showed a challenge",
        '"stage": "handed_over"',
        "SEARCH   claude: luma price  [unavailable",
        "COMBINED 2 different pages, 0 duplicates merged",
        f"READ     {GUIDE}  by crawl4ai",
        "neko failed in 0.0s: fetch failed: the page took too long",
        f"READ     {PRICES}  by neko, ",
        "codex failed in 0.0s: the page did not open",
        "STOP     yours: ran out: read 1 of the 1 it had, wanted 2",
        "STOP     claude: no page for it to read",
        "ANSWER   m: found True",
        "END      finished",
    ):
        assert expected in timeline
    assert summary["run"] in analyze_web_logs.list_runs(logs())[0]
    assert any(
        "SEARCH   yours" in line
        for line in analyze_web_logs.session_timeline(logs(), "chat-1")
    )


def test_private_text_stays_out_of_the_trail(
    logs, fake_web, monkeypatch, tmp_path, capsys
):
    item = {
        "id": "secret name",
        "queries": ["secret query"],
        "why": "secret reason",
        "ask": "secret question",
        "native": False,
    }
    run_items(monkeypatch, tmp_path, item)
    assert "secret" not in json.dumps(logs())


def test_a_crash_is_the_last_line_of_the_run(logs):
    with pytest.raises(ZeroDivisionError), run_log.recorded_run("items"):
        raise ZeroDivisionError("by zero")
    last = analyze_web_logs.run_timeline(logs(), "last")[-1]
    assert last.endswith("END      crashed: ZeroDivisionError: by zero")


def test_nothing_is_written_outside_a_run(logs):
    run_log.step("Read", url="https://a.example")
    assert logs() == []


def test_a_killed_run_says_so(tmp_path):
    script = (
        "import sys, time; sys.path[:0] = sys.argv[1:3]; import run_log\n"
        "with run_log.recorded_run('items'):\n"
        "    print('started', flush=True); time.sleep(30)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(TOOLS), str(TOOLS.parent / "gate")],
        env={**os.environ, "HOME": str(tmp_path)},
        stdout=subprocess.PIPE,
    )
    process.stdout.readline()
    process.terminate()
    assert process.wait(10) == -signal.SIGTERM
    log = next((tmp_path / ".claude" / "web-logs").iterdir()).read_text()
    ended = json.loads(log.splitlines()[-1])
    assert ended["event"] == "RunEnded" and ended["status"] == "killed"


def test_an_agents_notes_show_in_its_chat(logs, tmp_path):
    def note(*arguments):
        return subprocess.run(
            [sys.executable, str(TOOLS / "web_log_note.py"), *arguments],
            env={**os.environ, "HOME": str(tmp_path)},
            check=False,
        ).returncode

    step = ("--step", "trying the register, which would hold the date")
    assert note(*step, "--from", "memory") == 0
    done = ("--task", "find the date", "--answered-by", "neko", "--result", "answered")
    assert note(*done, "--stopped-because", "two sources agree") == 0
    assert note("--task", "no result given") == 2
    analyze_web_logs.LOG_DIRS[:] = [tmp_path / ".claude" / "web-logs"]
    lines = analyze_web_logs.session_timeline(logs(), "chat-1")
    assert "NOTE     trying the register" in lines[0]
    assert lines[0].endswith("(terms from: memory)")
    assert "two sources agree" in lines[1]


def test_a_chat_shows_the_pages_its_neko_scripts_opened(logs):
    gate = web_facts.web_gate
    gate._write_log(
        {
            "event": "PreToolUse",
            "session_id": "chat-1",
            "tool_use_id": "t9",
            "tier": "neko",
        }
    )
    opened = gate.describe_call(
        gate.NAVIGATE_TOOL, {"url": "https://luma.example/menu"}
    )
    gate.HOOK_EVENT["session_id"] = "chat-1"
    gate._log("Gate", "t9#1", opened, decision="passed", waited_s=0.1, url=opened.url)
    gate.HOOK_EVENT.clear()
    lines = analyze_web_logs.session_timeline(logs(), "chat-1")
    assert any(
        line.endswith("script opens https://luma.example/menu") for line in lines
    )
