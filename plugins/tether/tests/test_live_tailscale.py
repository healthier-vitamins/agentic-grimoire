"""The real thing on this computer, only with TETHER_LIVE=1: real systemd, Tailscale and search.

It installs under the name `tether-livetest` with free ports and its own uv tool folder, so a
tether that is already here is left alone, and removes everything it made. It runs three real
searches: setup's, one of its own, and the rerun's. It saves `tailscale serve status --json` and
the unit files before and after in TETHER_LIVE_EVIDENCE (default: the test's temporary folder).
"""

import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from tether import probes
from tether.tailscale import read_tailnet

from .conftest import free_port
from .machine import SOURCE

pytestmark = pytest.mark.skipif(os.environ.get("TETHER_LIVE") != "1", reason="needs TETHER_LIVE=1")

NAME = "tether-livetest"
UNITS = (f"{NAME}-nexus.service", f"{NAME}-hub.service")
TETHER = str(Path(sys.executable).with_name("tether"))


def run(*command: str, environment: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        command, capture_output=True, text=True, env=environment, timeout=600, check=False
    )
    print(f"$ {' '.join(command)}\n{result.stdout}{result.stderr}")
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def snapshot(evidence: Path, moment: str) -> tuple[str, str]:
    serve = run("tailscale", "serve", "status", "--json")
    units = run("systemctl", "--user", "list-unit-files", "--type=service", "--no-legend")
    (evidence / f"serve-{moment}.json").write_text(serve)
    (evidence / f"units-{moment}.txt").write_text(units)
    return serve, units


@pytest.fixture
def install(tmp_path):
    """The test install's environment and folders; removes all it made afterwards."""
    config = Path.home() / ".config" / NAME
    unit_folder = Path.home() / ".config/systemd/user"
    taken = [path for path in (config, *(unit_folder / unit for unit in UNITS)) if path.exists()]
    assert not taken, f"leftovers of an earlier run, remove them first: {taken}"
    evidence = Path(os.environ.get("TETHER_LIVE_EVIDENCE") or tmp_path)
    evidence.mkdir(parents=True, exist_ok=True)
    before = snapshot(evidence, "before")
    ports = {name: free_port() for name in ("HUB", "NEXUS", "SERVE")}
    assert f'"{ports["SERVE"]}"' not in before[0]
    environment = os.environ | {
        "TETHER_SETUP_NAME": NAME,
        "TETHER_SOURCE": str(SOURCE),
        "UV_TOOL_DIR": str(tmp_path / "tools"),
        "UV_TOOL_BIN_DIR": str(tmp_path / "bin"),
    }
    environment |= {f"TETHER_SETUP_{name}_PORT": str(port) for name, port in ports.items()}

    yield environment, ports, config, unit_folder

    off = ["tailscale", "serve", f"--http={ports['SERVE']}", "off"]
    subprocess.run(off, capture_output=True, check=False)
    subprocess.run(["systemctl", "--user", "disable", "--now", *UNITS], check=False)
    for unit in UNITS:
        (unit_folder / unit).unlink(missing_ok=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "--user", "reset-failed", *UNITS], capture_output=True)
    if config.is_dir():
        for path in sorted(config.rglob("*"), reverse=True):
            path.rmdir() if path.is_dir() else path.unlink()
        config.rmdir()
    assert snapshot(evidence, "after") == before


def state_of(config: Path, unit_folder: Path) -> dict:
    """What a rerun must not touch: settings, units, serve and the running processes."""
    files = [path for path in config.iterdir() if path.is_file()]
    files += [unit_folder / unit for unit in UNITS]
    return {
        "files": {str(path): (path.read_text(), path.stat().st_mtime_ns) for path in files},
        "processes": [
            run("systemctl", "--user", "show", "--property=MainPID", unit) for unit in UNITS
        ],
        "serve": run("tailscale", "serve", "status", "--json"),
    }


def test_setup_serves_real_search_over_tailscale(install):
    environment, ports, config, unit_folder = install
    tailnet = read_tailnet()
    host = f"{tailnet.dns_name}:{ports['SERVE']}"
    front_door = f"http://{host}/mcp"

    output = run(TETHER, "setup", "--mode", "tailscale", environment=environment)

    assert f"claude mcp add --scope user --transport http {NAME} {front_door}" in output
    reply = probes.web_search(front_door, "Debian latest stable release")
    print(reply)
    assert any(line.startswith("https://") for line in reply.splitlines())

    refused = {
        "no login": {"Host": host},
        "wrong login": {"Host": host, "Tailscale-User-Login": "someone@example.com"},
        "wrong Host": {"Host": "attacker.example.com", "Tailscale-User-Login": tailnet.login},
    }
    hub = f"http://127.0.0.1:{ports['HUB']}/mcp"
    forged = {"Tailscale-User-Login": "someone@example.com"}
    with httpx.Client(trust_env=False) as client:
        for case, headers in refused.items():
            status = client.post(hub, headers=headers).status_code
            print(f"straight to the hub, {case}: {status}")
            assert status == 401, case
        # serve replaces a login the caller sends, so a forged one changes nothing here
        status = client.get(front_door, headers=forged).status_code
        print(f"through serve, forged login: {status}")
        assert status != 401

    before_rerun = state_of(config, unit_folder)
    run(TETHER, "setup", environment=environment)
    assert state_of(config, unit_folder) == before_rerun

    run(TETHER, "doctor", environment=environment)
