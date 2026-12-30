"""A made-up computer for setup to work on: its own HOME, programs, tailnet and ports."""

import argparse
import contextlib
import json
import os
import signal
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tether import web_search
from tether.answers import add_setup_flags
from tether.doctor import run_doctor
from tether.install import Install
from tether.setup_flow import run_setup
from tether.switch_off import run_off

from . import fakes_path
from .conftest import free_port

PROGRAMS = ("tailscale", "systemctl", "loginctl", "uv", "cloudflared")
SOURCE = Path(__file__).resolve().parents[1]
SEARCH_RESULT = "https://example.org/result"
FAKE_WEB_FACTS = f"""
HITS_PER_QUERY = 5


def discover(item, live=False):
    query = item["queries"][0]
    hit = {{"title": "Example", "url": "{SEARCH_RESULT}", "snippet": "A result."}}
    names = ("yours", "claude", "codex")
    run = {{"query": query, "status": "ok", "tier": "neko"}}
    return {{
        "hits": {{name: {{query: [hit]}} for name in names}},
        "providers": {{name: {{"status": "ok", "queries": [run]}} for name in names}},
    }}


def log_union(*arguments):
    pass
"""


def tailnet_status(address: str, login: str = "owner@example.com", dns_name: str = "localhost"):
    return {
        "BackendState": "Running",
        "CurrentTailnet": {"MagicDNSEnabled": True},
        "Self": {"DNSName": f"{dns_name}.", "UserID": 7, "TailscaleIPs": [address, "fd7a::1"]},
        "User": {"7": {"LoginName": login}},
    }


@dataclass
class Machine:
    root: Path
    monkeypatch: pytest.MonkeyPatch
    address: str = "127.0.0.1"
    ports: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for folder in (self.home, self.state, self.root / "bin"):
            folder.mkdir(parents=True)
        for program in PROGRAMS:
            script = self.root / "bin" / program
            script.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{fakes_path()}" {program} "$@"\n'
            )
            script.chmod(0o755)
        self.web_facts.parent.mkdir(parents=True)
        self.web_facts.write_text(FAKE_WEB_FACTS)
        self.set_tailnet(tailnet_status(self.address))
        self.ports = {name: free_port() for name in ("HUB", "NEXUS", "SERVE")}

    @property
    def home(self) -> Path:
        return self.root / "home"

    @property
    def state(self) -> Path:
        return self.root / "state"

    @property
    def web_facts(self) -> Path:
        return self.home / ".local/share/scout/current/tools/web_facts.py"

    @property
    def config(self) -> Path:
        return self.home / ".config/tether"

    def set_tailnet(self, status: dict) -> None:
        (self.state / "tailnet.json").write_text(json.dumps(status))

    def activate(self) -> None:
        """Makes this the computer that in-process setup and doctor see."""
        self.monkeypatch.setenv("HOME", str(self.home))
        self.monkeypatch.setenv("FAKE_STATE", str(self.state))
        self.monkeypatch.setenv("PATH", f"{self.root / 'bin'}{os.pathsep}/usr/bin:/bin")
        self.monkeypatch.setenv("TETHER_SOURCE", str(SOURCE))
        for name, port in self.ports.items():
            self.monkeypatch.setenv(f"TETHER_SETUP_{name}_PORT", str(port))
        self.monkeypatch.delenv("TETHER_SETUP_NAME", raising=False)
        self.monkeypatch.setattr(web_search, "DEFAULT_WEB_FACTS_PATH", self.web_facts)

    def setup(self, *flags: str, transport=None) -> int:
        self.activate()
        parser = argparse.ArgumentParser()
        add_setup_flags(parser)
        return run_setup(parser.parse_args(flags), Install.from_env(), transport)

    def doctor(self, transport=None) -> int:
        self.activate()
        return run_doctor(Install.from_env(), transport)

    def off(self) -> int:
        self.activate()
        return run_off(Install.from_env())

    def calls(self, start: str = "") -> list[str]:
        log = self.state / "calls.log"
        lines = log.read_text().splitlines() if log.is_file() else []
        return [line for line in lines if line.startswith(start)]

    def changes(self) -> list[str]:
        """Every command run that changes something."""
        changing = ("systemctl --user restart", "systemctl --user enable", "uv tool install")
        changing += ("tailscale serve --", "systemctl --user disable")
        return [line for line in self.calls() if line.startswith(changing)]

    def files(self) -> dict[str, tuple[bytes, int, int]]:
        """Content, mode and write time of all under HOME, to see that nothing was written.

        Left out: the hub's call log, which each test search adds a line to.
        """
        found = {}
        for path in sorted(self.home.rglob("*")):
            is_cache = "__pycache__" in path.parts or ".claude" in path.parts
            if path.is_file() and not is_cache and path.name != "calls.jsonl":
                found[str(path.relative_to(self.home))] = (
                    path.read_bytes(),
                    path.stat().st_mode & 0o777,
                    path.stat().st_mtime_ns,
                )
        return found

    def stop_everything(self) -> None:
        for name in ("units.json", "proxies.json"):
            path = self.state / name
            if path.is_file():
                for pid in json.loads(path.read_text()).values():
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGTERM)
