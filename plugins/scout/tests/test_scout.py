"""Tests for tools/scout.py's file writers, run against a throwaway home folder."""

import importlib
import json
import os
import stat
import subprocess
import sys
import time

import pytest


@pytest.fixture
def scout(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    import scout as module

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
    scout.set_compare(False, plan_only=False)
    assert scout.read_config()["compare"]["enabled"] is False
    scout.CONFIG_FILE.write_text('[neko]\nviewer_url = "x"\n')
    scout.set_compare(True, plan_only=False)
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
        "docker": f'echo "$@" >>"{calls}"; [ "$1" = buildx ] && echo sha256:new; exit 0',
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
    while time.time() < deadline and len(compose_calls) < 2:
        time.sleep(0.05)
        compose_calls = [
            line for line in calls.read_text().splitlines() if "compose" in line
        ]
    assert compose_calls == [
        "compose --project-directory /srv/web-stack build -q",
        "compose --project-directory /srv/web-stack up -d",
    ]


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
    scout.signin(["--sites", 'jo\'s "portal"'])
    assert 'Jo\'s "portal"' in scout.signed_in_before()
