"""Live test: page loads inside a Neko browser_run_code script pass the web gate.

Drives a real patchright-mcp against Neko's CDP port and fires the hooks exactly as
hooks/hooks.json wires them, with HOME pointed at a temp dir so the real gate state and web log
stay untouched. It opens tabs in Neko and loads example.com and Wikipedia, so it runs only on
request: SCOUT_LIVE=1 uvx --python 3.12 pytest tests/test_run_code_gate.py
"""

import itertools
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
HOOKS = PLUGIN / "hooks" / "hooks.json"
CDP = "http://127.0.0.1:9222"
TOOL = "mcp__neko-browser__browser_run_code"
URLS = [f"https://example.com/?gate-test={n}" for n in range(3)]
THREE_GOTOS = (
    f"async (page) => {{ const at = []; for (const url of {json.dumps(URLS)}) {{ await page.goto(url);"
    " at.push(Date.now()); } return at; }"
)


def neko_running():
    try:
        urllib.request.urlopen(f"{CDP}/json/version", timeout=2)
        return True
    except OSError:
        return False


needs_live_neko = pytest.mark.skipif(
    os.environ.get("SCOUT_LIVE") != "1" or not neko_running(),
    reason="set SCOUT_LIVE=1 with Neko running",
)


class McpServer:
    """patchright-mcp over stdio, started the way ~/.claude.json starts neko-browser."""

    def __init__(self):
        self.process = subprocess.Popen(
            [
                "npx",
                "-y",
                "patchright-mcp@0.0.68",
                "--cdp-endpoint",
                CDP,
                "--snapshot-mode",
                "none",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.next_id = 0
        self.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "gate-test", "version": "0"},
            },
        )
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method, params):
        self.next_id += 1
        self.send(
            {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        )
        while True:
            reply = json.loads(self.process.stdout.readline())
            if reply.get("id") == self.next_id:
                return reply

    def call(self, tool, arguments):
        return self.request("tools/call", {"name": tool, "arguments": arguments})[
            "result"
        ]

    def close(self):
        self.process.terminate()


def run_hooks(event_name, payload, home):
    """Every web_gate.py hook hooks.json runs for this event and tool; their outputs."""
    hooks = json.loads(HOOKS.read_text())["hooks"].get(event_name, [])
    outputs = []
    for group in hooks:
        if not re.fullmatch(group["matcher"], payload["tool_name"]):
            continue
        for hook in group["hooks"]:
            if "web_gate.py" not in hook["command"]:
                continue
            done = subprocess.run(
                hook["command"],
                check=False,
                shell=True,
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                env={
                    **os.environ,
                    "HOME": str(home),
                    "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
                },
                timeout=hook.get("timeout", 60),
            )
            outputs.append(done.stdout)
    return outputs


def gate_lines(home, tool_use_id):
    lines = []
    for log in (home / ".claude" / "web-logs").glob("web-*.jsonl"):
        for line in log.read_text().splitlines():
            record = json.loads(line)
            if (
                record.get("event") == "Gate"
                and record["sites"] == ["example.com"]
                and str(record.get("tool_use_id", "")).startswith(tool_use_id)
            ):
                lines.append(record)
    return sorted(lines, key=lambda record: record["ts"])


def run_script(code, home):
    """Run a script through patchright-mcp with the hooks around it, as Claude Code does.

    Returns (tool_use_id, result text, what the PostToolUse hooks added).
    """
    (home / ".claude").mkdir(exist_ok=True)
    tool_use_id = f"toolu_test_{uuid.uuid4().hex[:12]}"
    event = {
        "session_id": "gate-test",
        "tool_use_id": tool_use_id,
        "tool_name": TOOL,
        "tool_input": {"code": code},
    }
    server = McpServer()
    try:
        server.call("browser_tabs", {"action": "new"})
        pre = run_hooks("PreToolUse", {**event, "hook_event_name": "PreToolUse"}, home)
        assert not any('"deny"' in output for output in pre), pre
        answers = [
            json.loads(output).get("hookSpecificOutput", {}) for output in pre if output
        ]
        sent = next(
            (a["updatedInput"] for a in answers if "updatedInput" in a), {"code": code}
        )
        result = server.call("browser_run_code", sent)
        post_event = "PostToolUseFailure" if result.get("isError") else "PostToolUse"
        post = run_hooks(
            post_event,
            {
                **event,
                "hook_event_name": post_event,
                "tool_response": result["content"],
            },
            home,
        )
        server.call("browser_tabs", {"action": "close"})
    finally:
        server.close()
    text = "".join(part.get("text", "") for part in result["content"])
    return tool_use_id, text, "".join(post)


@needs_live_neko
def test_each_goto_in_run_code_is_paced_and_logged(tmp_path):
    tool_use_id, text, _ = run_script(THREE_GOTOS, tmp_path)
    loaded_at = json.loads(re.search(r"### Result\n(\[.*?\])", text).group(1))
    script_gaps = [(b - a) / 1000 for a, b in itertools.pairwise(loaded_at)]
    lines = gate_lines(tmp_path, tool_use_id)
    assert len(lines) == 3, (
        f"expected one Gate log line per goto, got {len(lines)}: {lines}; "
        f"pages loaded at gaps {script_gaps} s"
    )
    admitted = [datetime.fromisoformat(line["ts"]) for line in lines]
    log_gaps = [(b - a).total_seconds() for a, b in itertools.pairwise(admitted)]
    assert all(4.0 <= gap <= 9.0 for gap in log_gaps), (
        f"gate admitted at gaps {log_gaps}"
    )
    # Load times jitter each gap; the whole run still spans two 4 s gaps, less one load.
    assert sum(script_gaps) >= 7, f"pages loaded at gaps {script_gaps}"


@needs_live_neko
def test_a_challenge_page_stops_the_script_and_starts_the_captcha_flow(tmp_path):
    # Wikipedia's article "Attention Required" has a title the gate reads as a challenge.
    code = (
        "async (page) => { await page.goto('https://en.wikipedia.org/wiki/Attention_Required');"
        " await page.goto('https://example.com/?gate-test=after'); return 'not stopped'; }"
    )
    _, text, added = run_script(code, tmp_path)
    assert "ERR_BLOCKED_BY_CLIENT" in text and "not stopped" not in text, text
    assert "wikipedia.org is showing a challenge" in added, added
    assert "stopped this script's later page loads" in added, added


@needs_live_neko
def test_a_script_never_holds_another_drivers_tab(tmp_path):
    """Another driver's page is never gated. It can still wait for the script's current
    hold to end, because every patchright client intercepts every tab. The bound is a site gap
    (up to 8 s) plus the page load: 7.3 to 11.0 s in seven runs on 2026-12-28."""
    other_driver = McpServer()
    try:
        other_driver.call("browser_tabs", {"action": "new"})
        script = threading.Thread(target=run_script, args=(THREE_GOTOS, tmp_path))
        script.start()
        time.sleep(4)  # the script's warden is up and holding its own tab
        started = time.monotonic()
        other_driver.call(
            "browser_navigate", {"url": "https://example.com/?other-driver"}
        )
        took = time.monotonic() - started
        script.join()
        other_driver.call("browser_tabs", {"action": "close"})
    finally:
        other_driver.close()
    urls = [line.get("url", "") for line in gate_lines(tmp_path, "toolu_test_")]
    assert not any("other-driver" in url for url in urls), urls
    assert took < 15, f"the other driver's page took {took:.1f} s"
