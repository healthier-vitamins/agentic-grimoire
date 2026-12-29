"""Stand-ins for tailscale, systemctl, loginctl, uv and cloudflared, for a made-up machine.

Run as `python fakes.py <program> <arguments>`. Everything they know lives in $FAKE_STATE.
The fake systemctl really starts each unit's ExecStart, and the fake `tailscale serve`
really proxies: only for the names it has an entry for, adding the login header as Tailscale does.
"""

import contextlib
import json
import os
import shlex
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

STATE = Path(os.environ["FAKE_STATE"])


def read(name: str, default):
    path = STATE / name
    return json.loads(path.read_text()) if path.is_file() else default


def write(name: str, value) -> None:
    (STATE / name).write_text(json.dumps(value))


def is_alive(pid: int) -> bool:
    try:
        status = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return False
    return "State:\tZ" not in status


def stop(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 10
    while is_alive(pid):
        if time.monotonic() > deadline:
            os.kill(pid, signal.SIGKILL)
        time.sleep(0.02)


def start(command: list[str], environment: dict[str, str], log_name: str) -> int:
    with (STATE / log_name).open("ab") as log:
        process = subprocess.Popen(
            command,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    return process.pid


def systemctl(arguments: list[str]) -> int:
    arguments = [argument for argument in arguments if argument != "--user"]
    verb = arguments[0]
    unit = arguments[-1]
    unit_path = Path(os.environ["HOME"]) / ".config/systemd/user" / unit
    pids = read("units.json", {})
    if "--property=MainPID" in arguments:
        pid = pids.get(unit, 0)
        print(pid if pid and is_alive(pid) else 0)
    elif verb == "show":
        elsewhere = read("elsewhere.json", {})
        print(elsewhere.get(unit) or (str(unit_path) if unit_path.is_file() else ""))
    elif verb == "is-active":
        active = unit in pids and is_alive(pids[unit])
        print("active" if active else "inactive")
        return 0 if active else 3
    elif verb in ("restart", "disable"):
        if unit in pids:
            stop(pids.pop(unit))
        if verb == "restart":
            pids[unit] = start_unit(unit_path)
        write("units.json", pids)
    return 0


def start_unit(unit_path: Path) -> int:
    """Like systemd, a service gets a bare environment, not the caller's."""
    environment = {
        "HOME": os.environ["HOME"],
        "PATH": "/usr/bin:/bin",
        "FAKE_STATE": str(STATE),
    }
    command = []
    for line in unit_path.read_text().splitlines():
        key, _, value = line.partition("=")
        value = value.replace("%%", "%")
        if key == "ExecStart":
            command = shlex.split(value.removeprefix(":"))  # ":" means: substitute nothing
        elif key == "Environment":
            name, _, content = shlex.split(value)[0].partition("=")
            environment[name] = content
        elif key == "EnvironmentFile":
            for setting in Path(value).read_text().splitlines():
                if not setting.startswith("#"):
                    name, _, content = setting.partition("=")
                    environment[name] = content
    return start(command, environment, f"{unit_path.name}.log")


def tailscale(arguments: list[str]) -> int:
    if arguments[0] == "status":
        print((STATE / "tailnet.json").read_text())
    elif arguments[0] == "ip":
        peers = read("peers.json", {})
        if arguments[-1] not in peers:
            print("no such host", file=sys.stderr)
            return 1
        print(peers[arguments[-1]])
    elif arguments[:2] == ["serve", "status"]:
        print(json.dumps(read("serve.json", {})))
    elif arguments[0] == "serve":
        return serve(arguments[1:])
    return 0


def serve(arguments: list[str]) -> int:
    if (STATE / "serve-denied").exists():
        print("sending serve config: Access denied: serve config denied", file=sys.stderr)
        return 1
    port = next(a for a in arguments if a.startswith("--http=")).split("=")[1]
    config = read("serve.json", {})
    proxies = read("proxies.json", {})
    host = json.loads((STATE / "tailnet.json").read_text())["Self"]["DNSName"].rstrip(".")
    if arguments[-1] == "off":
        # as Tailscale: `off` finds the entry of the present name only, then closes the port
        if config.get("Web", {}).pop(f"{host}:{port}", None) is None:
            print("error: failed to remove web serve: handler does not exist", file=sys.stderr)
            return 1
        config.get("TCP", {}).pop(port, None)
        if port in proxies:
            stop(proxies.pop(port))
    else:
        target = arguments[-1]
        config.setdefault("TCP", {})[port] = {"HTTP": True}
        config.setdefault("Web", {})[f"{host}:{port}"] = {"Handlers": {"/": {"Proxy": target}}}
        command = [sys.executable, __file__, "proxy", port, target]
        if port in proxies:
            stop(proxies.pop(port))
        proxies[port] = start(command, dict(os.environ), "proxy.log")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", int(port))) == 0:
                    break
            time.sleep(0.02)
    write("serve.json", config)
    write("proxies.json", proxies)
    return 0


def current_login() -> str | None:
    status = json.loads((STATE / "tailnet.json").read_text())
    own = status["Self"]
    if own.get("Tags"):
        return None
    return status["User"][str(own["UserID"])]["LoginName"]


class Proxy(socketserver.BaseRequestHandler):
    """Forwards each request, replacing any login header with the caller's real one."""

    listen_port = 0
    target_port = 0

    def handle(self) -> None:
        with socket.create_connection(("127.0.0.1", self.target_port)) as upstream:
            threading.Thread(target=self.copy_back, args=(upstream,), daemon=True).start()
            reader = self.request.makefile("rb")
            while head := self.read_head(reader):
                if not self.has_entry(head):
                    self.request.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                    continue
                lines = [line for line in head if not line.lower().startswith(b"tailscale-user-")]
                login = current_login()
                if login:
                    lines.insert(1, f"Tailscale-User-Login: {login}\r\n".encode())
                length = 0
                for line in lines:
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":")[1])
                upstream.sendall(b"".join(lines) + b"\r\n" + reader.read(length))

    def has_entry(self, head: list[bytes]) -> bool:
        """Tailscale picks the handler by the name in Host: another name's entry is not used."""
        for line in head:
            if line.lower().startswith(b"host:"):
                name = line.split(b":")[1].strip().decode()
                return f"{name}:{self.listen_port}" in read("serve.json", {}).get("Web", {})
        return False

    def read_head(self, reader) -> list[bytes]:
        lines = []
        while (line := reader.readline()) not in (b"\r\n", b""):
            lines.append(line)
        return lines

    def copy_back(self, upstream: socket.socket) -> None:
        with contextlib.suppress(OSError):
            while data := upstream.recv(65536):
                self.request.sendall(data)
            self.request.shutdown(socket.SHUT_RDWR)


def proxy(arguments: list[str]) -> int:
    port, target = int(arguments[0]), arguments[1]
    Proxy.listen_port, Proxy.target_port = port, int(target.rsplit(":", 1)[1])
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    socketserver.ThreadingTCPServer.daemon_threads = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", port), Proxy) as server:
        server.serve_forever()
    return 0


def uv(arguments: list[str]) -> int:
    tool_bin = STATE / "toolbin"
    if arguments[:2] == ["tool", "dir"]:
        print(tool_bin)
    elif arguments[:2] == ["tool", "install"]:
        tool_bin.mkdir(exist_ok=True)
        shim = tool_bin / "tether"
        run_tether = "from tether.cli import main; main()"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" -c "{run_tether}" "$@"\n')
        shim.chmod(0o755)
    return 0


def loginctl(_arguments: list[str]) -> int:
    print("Linger=no" if (STATE / "no-linger").exists() else "Linger=yes")
    return 0


def cloudflared(arguments: list[str]) -> int:
    write("cloudflared.json", arguments)
    signal.pause()
    return 0


if __name__ == "__main__":
    program, arguments = sys.argv[1], sys.argv[2:]
    with (STATE / "calls.log").open("a") as calls:
        if program != "proxy":
            calls.write(f"{program} {' '.join(arguments)}\n")
    programs = {
        "systemctl": systemctl,
        "tailscale": tailscale,
        "uv": uv,
        "loginctl": loginctl,
        "cloudflared": cloudflared,
        "proxy": proxy,
    }
    sys.exit(programs[program](arguments))
