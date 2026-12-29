"""Names, ports and files of one setup, and the call log beside them."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tether.answers import Answers
from tether.calllog import append_call
from tether.host import render_unit, require_linux_with_systemd
from tether.install import Install, SetupError
from tether.settings import settings_files
from tether.tailscale import Tailnet

from .machine import SOURCE


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in list(os.environ):
        if name.startswith("TETHER_SETUP_"):
            monkeypatch.delenv(name)
    return tmp_path


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        *(("TETHER_SETUP_HUB_PORT", value) for value in ("abc", "0", "-1", "70000", "8 0")),
        *(("TETHER_SETUP_NAME", value) for value in ("../evil", "a/b", "a b", "", ".x")),
    ],
)
def test_a_bad_port_or_name_is_refused_with_a_next_step(monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)

    with pytest.raises(SetupError) as refused:
        Install.from_env()

    assert variable in str(refused.value) and refused.value.you


def test_the_command_prints_no_traceback_for_a_bad_port(monkeypatch):
    monkeypatch.setenv("TETHER_SETUP_HUB_PORT", "abc")
    tether = str(Path(sys.executable).with_name("tether"))

    result = subprocess.run([tether, "doctor"], capture_output=True, text=True, timeout=60)

    assert result.returncode == 1
    assert "FAIL" in result.stderr and "Traceback" not in result.stderr


def test_a_message_that_quotes_a_server_cannot_drive_the_terminal():
    refused = SetupError("answered \x1b]0;x\x07\n  ok    hub", you="read\rthis")

    assert str(refused) == "answered ]0;x ok hub" and refused.you == "read this"


def test_on_serve_port_80_the_hub_expects_the_name_without_a_port():
    tailnet = Tailnet("box.tail1234.ts.net", "owner@example.com", "100.64.0.1", False, True)
    answers = Answers("tailscale", owner="owner@example.com")
    install = Install(serve_port=80)

    files = settings_files(install, answers, tailnet, "s" * 32)

    assert "\nTETHER_TAILSCALE_HOST=box.tail1234.ts.net\n" in files[install.env_path("hub")]


def test_a_state_file_that_is_not_an_object_is_not_ours(home):
    Install().config_dir.mkdir(parents=True)
    Install().state_path.write_text('["tether setup"]')

    assert Install().read_state() == {}
    assert Install().foreign_files() == [Install().config_dir]


def test_the_call_log_and_its_folder_are_closed_to_others(tmp_path):
    log_path = tmp_path / "data/calls.jsonl"
    log_path.parent.mkdir(mode=0o755)
    log_path.write_text("")
    log_path.chmod(0o644)

    append_call(
        log_path,
        caller="owner@example.com",
        tool="web_search",
        device="nexus",
        arguments={},
        outcome="ok",
        duration_seconds=1,
        result_bytes=1,
    )

    assert log_path.stat().st_mode & 0o777 == 0o600
    assert log_path.parent.stat().st_mode & 0o777 == 0o700
    assert json.loads(log_path.read_text())["tool"] == "web_search"


def test_the_readme_command_runs_the_newest_cached_version(home):
    cache = home / ".claude/plugins/cache/agentic-grimoire/tether"
    for version, installed_at in (("bbb", 1000), ("aaa", 2000), ("ccc", 500)):
        command = cache / version / "bin/tether"
        command.parent.mkdir(parents=True)
        command.write_text(f'#!/bin/sh\necho {version} "$@"\n')
        command.chmod(0o755)
        os.utime(command, (installed_at, installed_at))
    lines = (SOURCE / "README.md").read_text().splitlines()
    pick = next(line for line in lines if line.startswith("tether=$("))

    result = subprocess.run(
        ["sh", "-c", f'{pick}\n"$tether" setup'], capture_output=True, text=True, check=True
    )

    assert result.stdout == "aaa setup\n"


@pytest.mark.parametrize(
    ("platform", "systemctl_exit"), [("darwin", 0), ("linux", 1)], ids=["macos", "no-systemd"]
)
def test_setup_runs_only_on_linux_with_systemd_user_services(
    home, monkeypatch, platform, systemctl_exit
):
    systemctl = home / "systemctl"
    systemctl.write_text(f"#!/bin/sh\nexit {systemctl_exit}\n")
    systemctl.chmod(0o755)
    monkeypatch.setenv("PATH", str(home))
    monkeypatch.setattr(sys, "platform", platform)

    with pytest.raises(SetupError, match="systemd"):
        require_linux_with_systemd()


def test_systemd_substitutes_nothing_into_a_path_that_holds_a_dollar():
    unit = render_unit("demo", ["/home/a$HOME b/tether", "hub"])

    assert 'ExecStart=:"/home/a$HOME b/tether" hub' in unit.splitlines()
