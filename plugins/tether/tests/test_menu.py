"""The setup menu in a real pseudo-terminal, and its numbered form without one."""

import fcntl
import os
import select
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

import pytest

from .machine import SOURCE, Machine

TETHER = str(Path(sys.executable).with_name("tether"))
DOWN = b"\x1b[B"
UP = b"\x1b[A"
# the shell reports how tether ended and what state it left the terminal in
REPORT = 'trap : INT; "$@"; echo "exit=$?"; stty -a'


@pytest.fixture
def environment(tmp_path, monkeypatch) -> dict[str, str]:
    machine = Machine(tmp_path / "box", monkeypatch)
    machine.activate()
    monkeypatch.setenv("TETHER_SOURCE", str(SOURCE))
    return dict(os.environ)


class Terminal:
    def __init__(self, environment: dict[str, str], columns: int = 100):
        self.master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, columns, 0, 0))
        self.process = subprocess.Popen(
            ["sh", "-c", REPORT, "sh", TETHER, "setup", "--plan"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=environment,
            start_new_session=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
        )
        os.close(slave)
        self.seen = ""

    def wait_for(self, text: str) -> None:
        deadline = time.monotonic() + 30
        while text not in self.seen:
            assert time.monotonic() < deadline, f"never saw {text!r} in {self.seen!r}"
            if select.select([self.master], [], [], 0.1)[0]:
                self.seen += os.read(self.master, 4096).decode()

    def type(self, keys: bytes) -> None:
        os.write(self.master, keys)

    def finish(self) -> str:
        self.wait_for("exit=")
        self.wait_for("echoe")  # the end of stty's report
        self.process.wait(timeout=30)
        os.close(self.master)
        return self.seen


def assert_terminal_restored(seen: str) -> None:
    modes = seen.split("exit=", 1)[1].split()
    assert "icanon" in modes and "echo" in modes


def test_arrows_and_enter_pick_a_setup(environment):
    terminal = Terminal(environment)
    terminal.wait_for("> Tailscale only")
    terminal.type(DOWN + DOWN + UP)
    terminal.wait_for("> Cloudflare: searches and hub run here")
    terminal.type(b"\r")
    terminal.wait_for("Hostname for the hub")
    terminal.type(b"hub.example.com\n")
    terminal.wait_for("may sign in")
    terminal.type(b"owner@example.com\n")

    seen = terminal.finish()

    assert "(cloudflare," in seen and "exit=0" in seen, seen
    assert_terminal_restored(seen)


def test_a_narrow_terminal_cuts_each_option_so_redraws_stay_in_place(environment):
    for variable in ("COLUMNS", "LINES"):
        environment.pop(variable, None)
    terminal = Terminal(environment, columns=40)
    terminal.wait_for("> Tailscale only")
    terminal.type(DOWN + b"q")

    seen = terminal.finish()

    drawn = [line.rstrip("\r\n") for line in seen.split("\x1b[2K")[1:]]
    options = [line.split("\r\n")[0] for line in drawn]
    assert len(options) >= 8 and all(len(line) < 40 for line in options), options


@pytest.mark.parametrize("keys", [b"q", b"\x03"], ids=["q", "ctrl-c"])
def test_leaving_the_menu_restores_the_terminal(environment, keys):
    terminal = Terminal(environment)
    terminal.wait_for("> Tailscale only")
    terminal.type(keys)

    seen = terminal.finish()

    assert "Left setup" in seen and "exit=130" in seen, seen
    assert_terminal_restored(seen)


@pytest.mark.parametrize(
    ("typed", "code", "expected"),
    [("9\n1\n", 0, "(tailscale,"), ("q\n", 130, "Left setup"), ("", 1, "pass --mode")],
)
def test_without_a_terminal_the_menu_is_numbered(environment, typed, code, expected):
    result = subprocess.run(
        [TETHER, "setup", "--plan"],
        input=typed,
        capture_output=True,
        text=True,
        env=environment,
        timeout=60,
    )

    assert "1) Tailscale only" in result.stdout
    assert result.returncode == code, result.stdout
    assert expected in result.stdout
