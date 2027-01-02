"""Tests for tools/scout.py's file writers, run against a throwaway home folder."""

import contextlib
import importlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse

import pytest

NOTHING_THERE = "http://127.0.0.1:9"


@pytest.fixture
def scout(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    import answer_model
    import scout as module

    importlib.reload(answer_model)
    monkeypatch.setattr(answer_model, "OLLAMA_URL", NOTHING_THERE)
    return importlib.reload(module)  # its paths are read from HOME at import


def test_config_is_written_once_with_secrets_private(scout):
    first = scout.apply_config()
    assert "neko.env" in first and scout.check_config()[0]
    assert stat.S_IMODE(scout.NEKO_ENV.stat().st_mode) == 0o600
    assert "__SECRET_KEY__" not in scout.SEARXNG_SETTINGS.read_text()
    scout.NEKO_ENV.write_text("edited\n")
    assert scout.apply_config() == "wrote "
    assert scout.NEKO_ENV.read_text() == "edited\n"


def test_compare_switch_rewrites_or_adds_the_key(scout):
    scout.apply_config()
    scout.set_setting("compare", "enabled", "false", plan_only=False)
    assert scout.read_config()["compare"]["enabled"] is False
    scout.CONFIG_FILE.write_text('[neko]\nviewer_url = "x"\n')
    scout.set_setting("compare", "enabled", "true", plan_only=False)
    assert scout.read_config()["compare"]["enabled"] is True


def test_commands_never_replace_a_file_that_is_not_scouts(scout):
    scout.COMMANDS_DIR.mkdir(parents=True)
    (scout.COMMANDS_DIR / "web-facts").write_text("#!/bin/sh\necho mine\n")
    with pytest.raises(RuntimeError, match="not scout's"):
        scout.apply_commands()


def test_an_own_compose_folder_replaces_scouts_containers(scout):
    scout.apply_config()
    assert "scout" in scout.compose("up")
    with scout.STACK_ENV.open("a") as file:
        file.write("SCOUT_COMPOSE_DIR=/srv/web-stack\n")
    assert scout.compose("up") == [
        "docker", "compose", "--project-directory", "/srv/web-stack", "up",
    ]  # fmt: skip


def test_the_daily_update_touches_only_the_own_compose_folder(scout, tmp_path):
    scout.apply_config()
    with scout.STACK_ENV.open("a") as file:
        file.write("SCOUT_COMPOSE_DIR=/srv/web-stack\n")
    calls = tmp_path / "docker-calls"
    programs = tmp_path / "programs"
    programs.mkdir()
    for name, script in {
        "docker": f'echo "$@" >>"{calls}"; [ "$1" = buildx ] && echo sha256:new\n'
        'case "$*" in *"config --images") echo searxng/searxng:1@sha256:pin; echo my-neko:local;; esac',
        "curl": "exit 1",
    }.items():
        (programs / name).write_text(f"#!/bin/sh\n{script}\n")
        (programs / name).chmod(0o755)
    subprocess.run(
        ["bash", str(scout.ROOT / "gate" / "web-stack-update.sh")],
        input=b"{}",
        env={"HOME": str(tmp_path), "PATH": f"{programs}:{os.environ['PATH']}"},
        check=True,
    )
    compose_calls = []
    deadline = time.time() + 10  # the update itself runs in the background
    while time.time() < deadline and len(compose_calls) < 3:
        time.sleep(0.05)
        compose_calls = [
            line for line in calls.read_text().splitlines() if "compose" in line
        ]
    assert compose_calls == [
        "compose --project-directory /srv/web-stack config --images",
        "compose --project-directory /srv/web-stack build -q",
        "compose --project-directory /srv/web-stack up -d",
    ]
    pulls = [line for line in calls.read_text().splitlines() if line[:4] == "pull"]
    assert pulls == [
        "pull -q searxng/searxng:1@sha256:pin",
        "pull -q ghcr.io/m1k1o/neko/google-chrome:latest",
    ]


def test_images_and_mcp_servers_are_pinned(scout):
    compose_file = (scout.ROOT / "stack" / "compose.yaml").read_text()
    images = re.findall(r"^ +image: (.+)$", compose_file, re.MULTILINE)
    assert len(images) == 3
    for image in images:
        assert image == "scout-neko:local" or re.search(
            r":[\w.-]+@sha256:\w{64}$", image
        )
    for arguments in (both for pair in scout.MCP_SERVERS.values() for both in pair):
        if "npx" in arguments:
            assert re.search(r"@\d+\.\d+\.\d+$", arguments[arguments.index("-y") + 1])
    connector = (scout.ROOT / "bin" / "neko-mcp").read_text()
    assert re.search(r"npx -y patchright-mcp@\d+\.\d+\.\d+ ", connector)


def test_the_rule_comes_from_the_link_in_claude_and_from_the_hook_elsewhere(
    scout, tmp_path
):
    def hook_output(**environment):
        return subprocess.run(
            [sys.executable, str(scout.ROOT / "gate" / "session_start.py")],
            input="{}",
            text=True,
            env={"HOME": str(tmp_path), **environment},
            check=True,
            capture_output=True,
        ).stdout

    scout.apply_config()
    rule = (scout.ROOT / "rules" / "web-access.md").read_text()
    assert "read all of" in hook_output()
    scout.apply_rule()
    assert scout.RULE_LINK.read_text() == rule
    assert hook_output() == ""
    assert "read all of" in hook_output(SCOUT_HOST="codex")


def test_a_retired_copy_only_repairs_the_current_link(monkeypatch, tmp_path):
    import session_start

    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    (old / ".orphaned_at").write_text("")  # Claude Code's mark on a retired version
    current = tmp_path / "share" / "current"
    monkeypatch.setattr(session_start, "CURRENT", current)

    def start_session(root):
        monkeypatch.setattr(session_start, "ROOT", root)
        session_start.point_current_at_root()
        return current.resolve()

    assert start_session(old) == old, "a missing link is repaired"
    assert start_session(new) == new, "a normal copy takes over"
    assert start_session(old) == new, "a working link is left alone"
    current.unlink()
    current.symlink_to(tmp_path / "deleted")
    assert start_session(old) == old, "a broken link is repaired"


def test_a_gate_wired_in_codex_is_reported(scout):
    hooks = scout.HOME / ".codex" / "hooks.json"
    hooks.parent.mkdir(parents=True)
    hooks.write_text(json.dumps({"hooks": {"PreToolUse": ["web_gate.py"]}}))
    done, detail = scout.check_duplicate_hooks()
    assert not done and str(hooks) in detail


def test_a_gate_wired_in_settings_is_reported_even_with_scout_enabled(scout):
    settings = scout.HOME / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(
        json.dumps(
            {
                "enabledPlugins": {"scout@agentic-grimoire": True},
                "hooks": {
                    "PreToolUse": [
                        {"hooks": [{"command": "python3 ~/.claude/hooks/web_gate.py"}]}
                    ]
                },
            }
        )
    )
    assert scout.check_duplicate_hooks()[0] is False
    settings.write_text(
        json.dumps({"enabledPlugins": {"scout@agentic-grimoire": True}})
    )
    assert scout.check_duplicate_hooks()[0] is True


def test_sign_in_record_survives_a_quote_in_a_site_name(scout, monkeypatch):
    monkeypatch.setattr(
        scout,
        "catalog",
        lambda: [
            {
                "name": 'Jo\'s "portal"',
                "why": "w",
                "login": "https://x.example/",
                "local": True,
            }
        ],
    )
    monkeypatch.setattr(scout, "answers", lambda url, timeout=5: True)
    monkeypatch.setattr(scout, "open_in_neko", lambda url: None)
    monkeypatch.setattr(scout.shutil, "which", lambda name: None)
    scout.SCOUT_CONFIG_DIR.mkdir(parents=True)
    scout.signin('jo\'s "portal"')
    assert 'Jo\'s "portal"' in scout.signed_in_before()


def test_the_neko_image_clears_stale_locks_before_it_starts(scout, tmp_path):
    dockerfile = (scout.ROOT / "stack" / "neko" / "Dockerfile").read_text()
    command = next(line for line in dockerfile.splitlines() if line.startswith("CMD "))
    cleanup = json.loads(command.removeprefix("CMD "))[2].split("; exec ")[0]
    profile = tmp_path / "home" / "neko" / "chrome-profile"
    profile.mkdir(parents=True)
    (tmp_path / "tmp" / ".X11-unix").mkdir(parents=True)
    x_locks = [tmp_path / "tmp" / ".X99-lock", tmp_path / "tmp" / ".X11-unix" / "X99"]
    for lock in x_locks:
        lock.write_text("1\n")
    (profile / "SingletonLock").symlink_to("oldhost-50")  # dangling, as Chrome makes it
    (profile / "Cookies").write_text("signed in")
    # The image's own start script, pointed at copies of the two folders it cleans.
    cleanup = re.sub("/tmp/|/home/", lambda found: f"{tmp_path}{found[0]}", cleanup)
    subprocess.run(["sh", "-c", cleanup], check=True)
    assert not any(lock.exists() for lock in x_locks)
    assert [file.name for file in profile.iterdir()] == ["Cookies"]


def test_setup_without_docker_waits_on_the_user(scout, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PATH", str(tmp_path / "no-programs"))
    monkeypatch.setattr(scout, "answers", lambda url, timeout=5: False)
    monkeypatch.setitem(scout.URLS, "searxng", "http://127.0.0.1:9/")
    scout.setup()
    output = capsys.readouterr().out
    waiting = "Node.js 22+, Docker, Web stack (SearXNG, Crawl4AI, Neko)"
    assert f"Waiting on you: {waiting}." in output
    assert "FAIL" not in output


def test_finished_setup_says_where_the_viewer_and_its_password_are(scout, capsys):
    scout.apply_config()
    scout.print_next_steps([], plan_only=False)
    output = capsys.readouterr().out
    assert "http://localhost:8090" in output and str(scout.NEKO_ENV) in output
    password = scout.NEKO_ENV.read_text().split("ADMIN_PASSWORD=")[1].split()[0]
    assert password not in output


def test_a_taken_port_names_the_way_out(scout, monkeypatch):
    scout.apply_config()
    refusal = "Bind for 127.0.0.1:9222 failed: port is already allocated"
    monkeypatch.setattr(
        scout,
        "run",
        lambda command, timeout=60: (0, "") if "pull" in command else (1, refusal),
    )
    with pytest.raises(RuntimeError, match="SCOUT_COMPOSE_DIR"):
        scout.apply_stack()


def test_a_server_of_the_same_name_pointing_elsewhere_is_named(scout, monkeypatch):
    ports = {"searxng": 8888, "crawl4ai": 11235, "neko-browser": 4444}

    def mcp_get(command, timeout=60):
        return 0, f"args: http://127.0.0.1:{ports.get(command[3], 9222)}"

    monkeypatch.setattr(scout.shutil, "which", lambda name: name)
    monkeypatch.setattr(scout, "run", mcp_get)
    done, detail = scout.check_mcp("claude")()
    assert done and "; neko-browser points elsewhere" in detail


def test_a_login_address_reaches_neko_whole(scout, monkeypatch):
    requested = []

    def devtools(request, timeout):
        requested.append(request.full_url)
        return contextlib.nullcontext()

    monkeypatch.setattr(scout.urllib.request, "urlopen", devtools)
    address = "https://example.com/login?next=/a&x=1#top"
    scout.open_in_neko(address)
    query = requested[0].split("?", 1)[1]
    assert "&" not in query and "#" not in query
    assert urllib.parse.unquote(query) == address


@pytest.fixture
def offline(scout, monkeypatch):
    """Scout on a machine with no programs and no services; returns the addresses it asked."""
    asked = []

    def refuse(request, timeout=None):
        asked.append(getattr(request, "full_url", request))
        raise OSError("offline")

    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(scout, "run", lambda command, timeout=60: (127, "not found"))
    monkeypatch.setattr(scout.shutil, "which", lambda name: None)
    monkeypatch.setattr(scout.urllib.request, "urlopen", refuse)
    return asked


def run_scout(scout, monkeypatch, *words):
    """Run the `scout` command line in this process; return its exit code."""
    monkeypatch.setattr(sys, "argv", ["scout", *words])
    try:
        scout.main()
    except SystemExit as stop:
        return stop.code
    return 0


def test_a_rerun_remakes_only_the_broken_container(scout, offline, monkeypatch):
    def container(digit, service, networks):
        return {
            "Id": digit * 64,
            "Config": {"Labels": {"com.docker.compose.service": service}},
            "State": {"Status": "running"},
            "HostConfig": {"NetworkMode": "scout_default", "PortBindings": {"80": []}},
            "NetworkSettings": {
                "Networks": networks,
                "Ports": {"80": [{}]} if networks else {},
            },
        }

    containers = [
        container("a", "searxng", {}),  # lost a port clash
        container("b", "neko", {"neko": {}}),
    ]
    commands = []

    def docker(command, timeout=60):
        commands.append(command)
        if "config" in command:
            return 0, "searxng\nneko"
        if "ps" in command:
            return 0, "\n".join(found["Id"] for found in containers)
        if "inspect" in command:
            return 0, json.dumps(containers)
        return 0, ""

    scout.apply_config()
    monkeypatch.setattr(scout, "run", docker)
    monkeypatch.setattr(scout, "answers", lambda url, timeout=5: True)
    scout.apply_stack()
    forced = [command for command in commands if "--force-recreate" in command]
    assert [command[-2:] for command in forced] == [["--no-deps", "searxng"]]


@pytest.mark.parametrize("restart_works", [True, False], ids=["works", "fails"])
def test_a_rerun_restarts_neko_when_only_its_chrome_stopped(
    scout, offline, monkeypatch, restart_works
):
    commands = []

    def docker(command, timeout=60):
        commands.append(command)
        is_restart = command[-2:] == ["restart", "neko"]
        return (
            (1, "no such service: neko")
            if is_restart and not restart_works
            else (0, "")
        )

    def answers(url, timeout=5):
        has_restarted = any("restart" in command for command in commands)
        return url != scout.URLS["cdp"] or has_restarted

    scout.apply_config()
    monkeypatch.setattr(scout, "run", docker)
    monkeypatch.setattr(scout, "answers", answers)
    if restart_works:
        assert "restarted Neko" in scout.apply_stack()
    else:
        with pytest.raises(
            RuntimeError, match="restarting it failed:\nno such service"
        ):
            scout.apply_stack()


@pytest.mark.parametrize(
    "words, code",
    [
        ("--help", 0),
        ("setup --help", 0),
        ("setup -h", 0),
        ("setup signin --help", 0),
        ("doctor -h", 0),
        ("setup --pln", 2),
        ("setup now", 2),
        ("doctor now", 2),
        ("setup signin --sites", 2),
        ("setup signin --sites gogle", 2),
        ("setup --platform", 2),
        ("setup --plan --platform beos", 2),
    ],
)
def test_help_and_a_mistake_change_nothing(
    scout, offline, monkeypatch, capsys, words, code
):
    assert run_scout(scout, monkeypatch, *words.split()) == code
    assert not list(scout.HOME.iterdir())
    output = capsys.readouterr()
    if code:
        assert output.out == "" and "Traceback" not in output.err
    else:
        assert "usage: scout" in output.out


def test_a_plan_asks_no_search(scout, offline, monkeypatch):
    run_scout(scout, monkeypatch, "setup", "--plan")
    assert offline and not any("search?" in address for address in offline)


def test_engines_are_reported_only_when_every_web_one_fails(scout, monkeypatch):
    def engine(name, category):
        return {"name": name, "enabled": True, "categories": ["general", category]}

    def record(percentage):
        return [{"percentage": percentage, "secondary": False}]

    pages = {
        "/config": {
            "engines": [
                engine("google", "web"),
                engine("qwant", "web"),
                engine("lingva", "translate"),
            ]
        },
        "/stats/errors": {"google": record(100), "qwant": record(95)},
    }

    def searxng(address, timeout):
        page = pages[urllib.parse.urlsplit(address).path]
        return io.BytesIO(json.dumps(page).encode())

    monkeypatch.setattr(scout.urllib.request, "urlopen", searxng)
    done, detail = scout.check_engines()
    assert not done and detail.endswith("google, qwant")
    pages["/stats/errors"]["qwant"] = record(10)
    assert scout.check_engines()[0]


def test_an_unusable_config_file_is_named_and_left_as_it_is(scout, offline, capsys):
    scout.apply_config()
    scout.CONFIG_FILE.write_text("[compare]\nenabled =")
    scout.NEKO_ENV.write_text("")
    scout.LOCAL_CATALOG.write_text("[[site]\n")
    done, detail = scout.check_config()
    assert not done
    assert f"{scout.CONFIG_FILE} cannot be read" in detail and "at line 2" in detail
    assert f"{scout.NEKO_ENV} is empty" in detail
    assert str(scout.LOCAL_CATALOG) in detail and "line 1" in detail
    with pytest.raises(RuntimeError, match="neko.env is empty"):
        scout.apply_config()
    assert scout.NEKO_ENV.read_text() == ""
    scout.print_next_steps([], plan_only=True)  # lists sites past the broken file
    assert "Google" in capsys.readouterr().out
    scout.CONFIG_FILE.write_bytes(b"[compare]\n\xff")
    scout.LOCAL_CATALOG.write_text("")  # no sites of your own yet: nothing wrong
    detail = scout.check_config()[1]
    assert "not UTF-8 text at line 2" in detail
    assert str(scout.LOCAL_CATALOG) not in detail


@pytest.mark.parametrize("cli", ["claude", "codex"])
def test_a_changed_token_is_registered_again(scout, offline, monkeypatch, cli):
    scout.apply_config()
    header = "Authorization: Bearer old-token"
    claude_entry = {
        "url": "http://localhost:11235/mcp/sse",
        "headers": {"Authorization": "Bearer old-token"},
    }
    (scout.HOME / ".claude.json").write_text(
        json.dumps({"mcpServers": {"crawl4ai": claude_entry}})
    )
    # `claude mcp get` redacts the header; `codex mcp get --json` prints it.
    shown = "[REDACTED]" if cli == "claude" else header
    commands = []

    def mcp(command, timeout=60):
        commands.append(command)
        if command[2] == "add" and "crawl4ai" in command and refuse_adds:
            return 1, f"cannot add: {' '.join(command)}"
        if command[2] != "get":
            return 0, ""
        ports = {"searxng": 8888, "crawl4ai": 11235}
        address = f"http://localhost:{ports.get(command[3], 9222)}/mcp/sse"
        return 0, f"{address} {shown if command[3] == 'crawl4ai' else ''}"

    refuse_adds = False
    monkeypatch.setattr(scout.shutil, "which", lambda name: name)
    monkeypatch.setattr(scout, "run", mcp)
    done, detail = scout.check_mcp(cli)()
    assert not done and "different token" in detail and "old-token" not in detail
    result = scout.apply_mcp(cli)()
    changes = [command[2] for command in commands if command[2] != "get"]
    assert changes == ["remove", "add"]
    token = scout.crawl4ai_token()
    assert any(token in part for part in commands[-1]) and token not in result
    refuse_adds = True
    with pytest.raises(RuntimeError) as failure:
        scout.apply_mcp(cli)()
    assert token not in str(failure.value)


@pytest.mark.parametrize("cli", ["claude", "codex"])
def test_a_connector_registered_without_the_crash_fix_is_registered_again(
    scout, offline, monkeypatch, cli
):
    scout.apply_config()
    unfixed = "npx -y patchright-mcp@0.0.68 --cdp-endpoint http://127.0.0.1:9222"
    another_browser = (
        "npx -y patchright-mcp@0.0.68 --cdp-endpoint http://127.0.0.1:4444"
    )
    entries = {
        "searxng": "http://localhost:8888",
        "crawl4ai": "http://localhost:11235/mcp/sse",
        "neko-browser": unfixed,
        "neko-browser-2": unfixed,
        "neko-browser-3": another_browser,
    }

    def mcp(command, timeout=60):
        action = command[2]
        if action == "get":
            return 0, entries[command[3]]
        if action == "remove":
            del entries[command[-1]]
        if action == "add":
            separator = command.index("--")
            entries[command[separator - 1]] = " ".join(command[separator + 1 :])
        return 0, ""

    monkeypatch.setattr(scout.shutil, "which", lambda name: name)
    monkeypatch.setattr(scout, "run", mcp)
    done, detail = scout.check_mcp(cli)()
    assert not done
    assert "neko-browser, neko-browser-2 runs without scout's crash fix" in detail
    scout.apply_mcp(cli)()
    for name in ("neko-browser", "neko-browser-2"):
        assert "/bin/neko-mcp --cdp-endpoint http://127.0.0.1:9222" in entries[name]
    assert entries["neko-browser-3"] == another_browser
    assert scout.check_mcp(cli)()[0]


# The part of patchright-core 1.58.2's CRBrowser that crashed: it asserts on the profile id.
CRASHING_BROWSER = """
class CRBrowser {
  constructor(session) { this._session = session; this.seen = []; }
  _onAttachedToTarget({ targetInfo }) {
    if (targetInfo.type === "browser") return;
    if (!targetInfo.browserContextId) throw new Error("targetInfo: no browserContextId");
    this.seen.push(targetInfo.type);
  }
}
module.exports = { CRBrowser };
"""
ATTACH_TO_THREE_TARGETS = """
const { CRBrowser } = require(process.argv[2]);
const detached = [];
const session = { createChildSession: (id) => ({ detach: async () => detached.push(id) }) };
const browser = new CRBrowser(session);
browser._onAttachedToTarget({ sessionId: "a", targetInfo: { type: "browser" } });
browser._onAttachedToTarget({ sessionId: "b", targetInfo: { type: "service_worker" } });
browser._onAttachedToTarget({ sessionId: "c", targetInfo: { type: "page", browserContextId: "1" } });
console.log(JSON.stringify({ detached, seen: browser.seen }));
"""


def test_the_connector_survives_a_target_without_a_profile(scout, tmp_path):
    """An `npx` that runs a stand-in patchright-core, so bin/neko-mcp itself is under test."""
    plugin = tmp_path / "a folder" / "scout"  # NODE_OPTIONS splits on unquoted spaces
    parts = ["bin/neko-mcp"] + [
        f"neko/{name}.cjs"
        for name in ("skip-targets-without-profile", "act-at-human-pace", "human-pace")
    ]
    for part in parts:
        (plugin / part).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(scout.ROOT / part, plugin / part)
    browser = (
        tmp_path / "patchright-core" / "lib" / "server" / "chromium" / "crBrowser.js"
    )
    browser.parent.mkdir(parents=True)
    browser.write_text(CRASHING_BROWSER)
    script = tmp_path / "attach.js"
    script.write_text(ATTACH_TO_THREE_TARGETS)
    npx = tmp_path / "npx"
    npx.write_text(f'#!/bin/sh\nexec node "{script}" "{browser}"\n')
    npx.chmod(0o755)
    result = subprocess.run(
        [plugin / "bin" / "neko-mcp"],
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"detached": ["b"], "seen": ["page"]}


# Stands in for patchright-core's client: each class notes what reaches the browser, and when.
STAND_IN_CLIENT = {
    "frame.js": """
const note = (...event) => global.events.push([Date.now(), ...event]);
class Frame {
  constructor(type) { this.type_ = type; this.keyboard = new (require("./input.js").Keyboard)(); }
  page() { return { keyboard: this.keyboard }; }
  async getAttribute() { return this.type_; }
  async focus() { note("focus"); }
  async click(selector, options) { note("click", options.delay > 0); }
  async dblclick() {} async hover() {} async tap() {} async check() {} async uncheck() {}
  async selectOption() {} async press() {} async dragAndDrop() {} async type() {}
  async fill(selector, value) { note("fill", value); }
}
module.exports = { Frame };
""",
    "input.js": """
const note = (...event) => global.events.push([Date.now(), ...event]);
class Keyboard {
  async type(text) { note("key", text); }
  async press(key) { note("press", key); }
  async insertText(text) { note("paste", text.length); }
}
class Mouse { async wheel(x, y) { note("wheel", y); if (global.pageMovesOn) throw new Error("closed"); } }
module.exports = { Keyboard, Mouse };
""",
}
DRIVE_THE_STAND_IN = """
const { Frame } = require(process.argv[2] + "/frame.js");
const { Mouse } = require(process.argv[2] + "/input.js");
async function eventsOf(action) {
  global.events = [];
  const started = Date.now();
  await action();
  return { events: global.events.map(([at, ...event]) => event), first: (global.events[0]?.[0] ?? 0) - started, took: Date.now() - started };
}
(async () => {
  const text = new Frame("text");
  const click = await eventsOf(() => text.click("#a"));
  const typed = await eventsOf(() => text.fill("#a", "tide"));
  const date = await eventsOf(() => new Frame("date").fill("#a", "2027-01-02"));
  const pasted = await eventsOf(() => text.fill("#a", "z".repeat(201)));
  const wheel = await eventsOf(() => new Mouse().wheel(0, -360));
  global.pageMovesOn = true;
  await new Mouse().wheel(0, 120);
  console.log(JSON.stringify({ click, typed, date, pasted, wheel }));
})();
"""


def test_the_connector_clicks_types_and_scrolls_at_a_persons_speed(scout, tmp_path):
    client = tmp_path / "patchright-core" / "lib" / "client"
    client.mkdir(parents=True)
    for name, source in STAND_IN_CLIENT.items():
        (client / name).write_text(source)
    script = tmp_path / "drive.js"
    script.write_text(DRIVE_THE_STAND_IN)
    pace = scout.ROOT / "neko" / "act-at-human-pace.cjs"
    result = subprocess.run(
        ["node", "--require", pace, script, client],
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    did = json.loads(result.stdout)
    assert did["click"]["events"] == [["click", True]]
    assert did["click"]["first"] >= 290  # a person sees the button before pressing it
    assert did["typed"]["events"] == [["fill", ""], *(["key", key] for key in "tide")]
    assert did["typed"]["took"] >= 4 * 70
    assert did["date"]["events"] == [["fill", "2027-01-02"]]
    assert did["pasted"]["events"] == [["fill", "z" * 201]]
    assert did["wheel"]["events"] == [["wheel", -120]] * 3
    assert did["wheel"]["took"] >= 800


@pytest.mark.parametrize(
    ("connector", "exit_code", "line"),
    [
        ('echo "Error: targetInfo: no browserContextId" >&2; exit 1', 1, "FAIL"),
        ("exec sleep 60", 1, "FAIL"),
        ("""echo '{"id": 2, "result": {"isError": true}}'; exec sleep 60""", 1, "FAIL"),
        ("""echo '{"id": 2, "result": {"content": []}}'; exec sleep 60""", 0, "ok"),
    ],
    ids=["crashes", "hangs", "refuses", "works"],
)
def test_doctor_fails_when_chrome_answers_but_no_connector_can_use_it(
    scout, monkeypatch, tmp_path, capsys, connector, exit_code, line
):
    program = tmp_path / "neko-mcp"
    program.write_text(f"#!/bin/sh\n{connector}\n")
    program.chmod(0o755)
    monkeypatch.setattr(scout, "NEKO_MCP", [str(program)])
    monkeypatch.setattr(scout, "CONNECTOR_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(scout, "answers", lambda url: True)
    neko = [step for step in scout.steps(None) if step.name == "Neko connection"]
    monkeypatch.setattr(scout, "steps", lambda choice: neko)
    assert run_scout(scout, monkeypatch, "doctor") == exit_code
    output = capsys.readouterr().out
    assert re.search(rf"^  {line} +Neko connection: ", output, re.MULTILINE), output
    if "browserContextId" in connector:
        assert "no browserContextId" in output


def test_uninstall_covers_what_setup_adds(scout):
    readme = (scout.ROOT / "README.md").read_text()
    uninstall = readme.split("## Uninstall")[1]
    added = [
        "codex mcp remove",
        "~/.codex/agents/web-researcher.toml",
        "~/.local/share/scout/current",
        "docker volume rm scout_neko-profile",
        "logins",
        *scout.MCP_SERVERS,
        *scout.COMMANDS,
    ]
    assert not [name for name in added if name not in uninstall]


def test_checks_name_what_is_really_wrong(scout, offline, monkeypatch, capsys):
    scout.SCOUT_CONFIG_DIR.mkdir(parents=True)
    scout.PYTHON_RECORD.write_text("/gone/bin/python3\n")
    done, detail = scout.check_python()
    assert not done and "/gone/bin/python3 is gone" in detail
    scout.COMMANDS_DIR.mkdir(parents=True)
    (scout.COMMANDS_DIR / "web-facts").write_text("#!/bin/sh\necho mine\n")
    done, detail = scout.check_commands()
    assert not done and "not scout's: web-facts" in detail
    monkeypatch.setattr(scout.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(scout, "run", lambda command, timeout=60: (1, "no daemon"))
    monkeypatch.setattr(scout, "detect_platform", lambda: "linux-amd64")
    run_scout(scout, monkeypatch, "setup", "--plan")
    assert "you: start it" in capsys.readouterr().out


def test_shipped_files_promise_nothing_scout_does_not_do(scout):
    assert "Change a port" not in scout.CONFIG_FILES[scout.STACK_ENV]()
    assert "~/.claude" not in (scout.ROOT / "stack" / "policy.toml").read_text()


def answer_step(scout, choice=None):
    return next(step for step in scout.steps(choice) if step.name.startswith("Answer"))


def test_the_chosen_model_is_saved_and_kept_beside_the_other_settings(scout):
    scout.save_model("haiku")
    assert scout.answer_model.saved_choice() == "haiku"
    assert scout.read_config()["compare"]["enabled"] is True
    scout.save_model("gemma4:e2b")
    assert scout.read_config()["answers"] == {"model": "gemma4:e2b"}


def test_doctor_names_the_model_that_answers(scout, monkeypatch):
    models = scout.answer_model
    monkeypatch.setattr(models, "haiku_problem", lambda: None)
    done, detail = answer_step(scout).check()
    assert not done and "Claude Haiku answers for now" in detail
    done, detail = answer_step(scout, "haiku").check()
    assert done and "sends page text to Anthropic" in detail
    monkeypatch.setattr(models, "local_models", lambda: ["gemma4:12b"])
    assert answer_step(scout).check() == (True, "gemma4:12b, on this computer")
    done, detail = answer_step(scout, "gemma4:e2b").check()
    assert not done and "gemma4:e2b is not pulled" in detail


@pytest.mark.parametrize(
    "typed, model", [("", "gemma4:12b"), ("2", "haiku"), ("9\n3", "gemma4:e2b")]
)
def test_setup_asks_for_a_model_only_when_the_default_is_missing(
    scout, monkeypatch, typed, model
):
    terminal = io.StringIO(f"{typed}\n")
    terminal.isatty = lambda: True
    monkeypatch.setattr(sys, "stdin", terminal)
    assert scout.choose_model(plan_only=True) is None
    assert scout.choose_model(plan_only=False) == model
    monkeypatch.setattr(scout.answer_model, "local_models", lambda: ["gemma4:12b"])
    assert scout.choose_model(plan_only=False) is None


def test_setup_without_a_terminal_asks_nothing(scout, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    assert scout.choose_model(plan_only=False) is None
