# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Serve a trail with `code serve-web` and share it on the tailnet; or stop and verify.

    uv run serve.py --section-dir <root>/.codewalk/<slug>/trail          # start (or reuse), print the link
    uv run serve.py --section-dir <root>/.codewalk/<slug>/trail --stop   # stop, print three checks

The server runs in its own process group, which `server.pgid` records; stopping signals that
group and never matches a process by name. State lives in the trail folder: `token` (mode 600),
`server.pgid`, `server.json` (the local port and the tailnet HTTPS port), `server.log`.
The downloaded VS Code server and its extensions live in `~/.cache/codetrail/`, shared by every
trail, so they are fetched and installed once.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CACHE = Path.home() / ".cache" / "codetrail"
FIRST_HTTPS_PORT = 8443
_READY_SECONDS = 180  # the first start downloads the VS Code server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--section-dir", required=True, help="the trail folder, .codewalk/<slug>/trail"
    )
    parser.add_argument(
        "--stop", action="store_true", help="stop the server and the share"
    )
    args = parser.parse_args(argv)
    trail = Path(args.section_dir).resolve()
    return stop(trail) if args.stop else start(trail)


# ---- start ---------------------------------------------------------------------------------------


def start(trail: Path) -> int:
    if not (trail / "trail.code-workspace").is_file():
        print(
            f"no trail.code-workspace in {trail}; run build_trail.py first",
            file=sys.stderr,
        )
        return 1
    state = _read_state(trail)
    if state and _is_ours(state["pgid"]):
        print(f"reusing the server of process group {state['pgid']}")
    else:
        state = _launch(trail)
    state = _share(trail, state)
    token = (trail / "token").read_text()
    print(f"local:   http://127.0.0.1:{state['port']}/?tkn={token}")
    print(f"tailnet: https://{_tailnet_name()}:{state['https_port']}/?tkn={token}")
    return 0


def _launch(trail: Path) -> dict[str, Any]:
    token_file = trail / "token"
    token_file.unlink(missing_ok=True)
    token = secrets.token_urlsafe(24)
    os.close(os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    token_file.write_text(token)
    port = _free_local_port()
    command = [
        "code",
        "serve-web",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--connection-token-file",
        str(token_file),
        "--accept-server-license-terms",
        "--cli-data-dir",
        str(CACHE / "cli"),
        "--server-data-dir",
        str(CACHE / "server-data"),
        "--disable-telemetry",
        "--default-workspace",
        str(trail / "trail.code-workspace"),
    ]
    with (trail / "server.log").open("w") as log:
        server = subprocess.Popen(
            command,
            cwd=trail,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    state = {"pgid": server.pid, "port": port, "https_port": None}
    _write_state(trail, state)
    try:
        _wait_until_ready(server, port, token)
        _install_extensions(trail)
    except (RuntimeError, subprocess.CalledProcessError) as error:
        os.killpg(server.pid, signal.SIGKILL)
        raise SystemExit(
            f"server failed: {error}\nlog: {trail / 'server.log'}"
        ) from error
    return state


def _free_local_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_until_ready(server: subprocess.Popen[bytes], port: int, token: str) -> None:
    """The server answers 202 while it downloads, then 302 to `/` with cookies; 200 is ready."""
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    deadline = time.monotonic() + _READY_SECONDS
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError(f"code serve-web exited with {server.returncode}")
        try:
            with opener.open(
                f"http://127.0.0.1:{port}/?tkn={token}", timeout=5
            ) as reply:
                if reply.status == 200:
                    return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(1)
    raise RuntimeError(f"no HTTP 200 within {_READY_SECONDS} s")


def _install_extensions(trail: Path) -> None:
    """Install the workspace's recommended extensions that the server does not have yet, with
    the server's own `code-server` (the newest downloaded one)."""
    wanted = json.loads((trail / "trail.code-workspace").read_text())["extensions"][
        "recommendations"
    ]
    binary = max(
        (CACHE / "cli" / "serve-web").glob("*/bin/code-server"),
        key=lambda p: p.stat().st_mtime,
    )
    base = [str(binary), "--extensions-dir", str(CACHE / "server-data" / "extensions")]
    have = subprocess.run(
        [*base, "--list-extensions"], capture_output=True, text=True, check=True
    )
    have_names = have.stdout.lower().split()
    missing = [name for name in wanted if name.lower() not in have_names]
    if missing:
        flags = [flag for name in missing for flag in ("--install-extension", name)]
        subprocess.run([*base, *flags], check=True, stdout=sys.stderr)


def _share(trail: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Make sure `tailscale serve` forwards an HTTPS port to the local port; keep it if it is there."""
    shared = _serve_status().get("TCP", {})
    if state["https_port"] is None or str(state["https_port"]) not in shared:
        port = FIRST_HTTPS_PORT
        while str(port) in shared or _listening(port):
            port += 1
        subprocess.run(
            [
                "tailscale",
                "serve",
                "--bg",
                f"--https={port}",
                f"http://127.0.0.1:{state['port']}",
            ],
            check=True,
        )
        state = {**state, "https_port": port}
        _write_state(trail, state)
    return state


def _tailnet_name() -> str:
    status = subprocess.run(
        ["tailscale", "status", "--json"], capture_output=True, text=True, check=True
    )
    return json.loads(status.stdout)["Self"]["DNSName"].rstrip(".")


# ---- stop ----------------------------------------------------------------------------------------


def stop(trail: Path) -> int:
    state = _read_state(trail)
    if state is None:
        print(f"no server recorded in {trail}")
        return 0
    pgid, port, https_port = state["pgid"], state["port"], state["https_port"]
    if _is_ours(pgid):
        _kill_group(pgid)
    if https_port is not None:
        subprocess.run(
            ["tailscale", "serve", f"--https={https_port}", "off"], check=False
        )
    checks = {
        f"port {port} refuses connections": not _listening(port),
        f"tailscale serve no longer lists :{https_port}": str(https_port)
        not in _serve_status().get("TCP", {}),
        f"no process left in group {pgid}": not _group(pgid),
    }
    for name, passed in checks.items():
        print(f"{'ok  ' if passed else 'FAIL'} {name}")
    if all(checks.values()):
        for name in ("server.pgid", "server.json", "token"):
            (trail / name).unlink(missing_ok=True)
    return 0 if all(checks.values()) else 1


def _kill_group(pgid: int) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return
        for _ in range(50):
            if not _group(pgid):
                return
            time.sleep(0.1)


# ---- shared helpers ------------------------------------------------------------------------------


def _group(pgid: int) -> list[str]:
    """The command lines of every process in the process group."""
    listing = subprocess.run(
        ["ps", "-e", "-o", "pgid=,args="], capture_output=True, text=True, check=True
    )
    rows = (line.split(None, 1) for line in listing.stdout.splitlines() if line.strip())
    return [args for group, args in rows if group == str(pgid)]


def _is_ours(pgid: int) -> bool:
    """The group exists and runs our server, so a recycled group id is never signalled."""
    return any("serve-web" in args or str(CACHE) in args for args in _group(pgid))


def _listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _serve_status() -> dict[str, Any]:
    status = subprocess.run(
        ["tailscale", "serve", "status", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(status.stdout or "{}")


def _read_state(trail: Path) -> dict[str, Any] | None:
    pgid_file = trail / "server.pgid"
    if not pgid_file.is_file():
        return None
    return {
        "pgid": int(pgid_file.read_text()),
        **json.loads((trail / "server.json").read_text()),
    }


def _write_state(trail: Path, state: dict[str, Any]) -> None:
    (trail / "server.pgid").write_text(str(state["pgid"]))
    (trail / "server.json").write_text(
        json.dumps({"port": state["port"], "https_port": state["https_port"]})
    )


if __name__ == "__main__":
    sys.exit(main())
