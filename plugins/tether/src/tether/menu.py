"""Asking the user: an arrow-key menu in a terminal, a numbered list without one."""

import os
import select
import shutil
import sys
import termios
import tty
from getpass import getpass

from tether.install import SetupError

__all__ = ["ask", "choose"]

UP, DOWN, ENTER, QUIT = "up", "down", "enter", "quit"
ESCAPE_SEQUENCE_WAIT_SECONDS = 0.05  # an arrow key arrives as three bytes at once


def choose(title: str, options: list[tuple[str, str]]) -> str:
    """The key of the picked option. q or Ctrl-C raises KeyboardInterrupt.

    options are (key, label) pairs, e.g. [("tailscale", "Tailscale only: one computer")].
    """
    if sys.stdin.isatty() and sys.stdout.isatty():
        return _arrow_menu(title, options)
    return _numbered_menu(title, options)


def ask(label: str, flag: str, secret: bool = False) -> str:
    """One line from the user."""
    shown = f"{label}: "
    try:
        answer = (getpass(shown) if secret else input(shown)).strip()
    except EOFError:
        raise SetupError(f"no answer for {label!r}", you=f"pass {flag}") from None
    if answer:
        return answer
    raise SetupError(f"no answer for {label!r}", you=f"pass {flag}")


def _arrow_menu(title: str, options: list[tuple[str, str]]) -> str:
    selected = 0
    print(f"{title}  (arrows, Enter, q to leave)")
    handle = sys.stdin.fileno()
    saved_terminal = termios.tcgetattr(handle)
    try:
        tty.setcbreak(handle)  # keys arrive one by one; Ctrl-C still interrupts
        _draw(options, selected)
        while True:
            key = _read_key(handle)
            if key == ENTER:
                return options[selected][0]
            if key == QUIT:
                raise KeyboardInterrupt
            if key in (UP, DOWN):
                selected = (selected + (1 if key == DOWN else -1)) % len(options)
                print(f"\x1b[{len(options)}A", end="")  # back to the first option's line
                _draw(options, selected)
    finally:
        termios.tcsetattr(handle, termios.TCSADRAIN, saved_terminal)


def _draw(options: list[tuple[str, str]], selected: int) -> None:
    for position, (_, label) in enumerate(options):
        pointer = ">" if position == selected else " "
        # cut: a wrapped option takes two rows, and the redraw counts one for each
        line = f" {pointer} {label}"[: shutil.get_terminal_size().columns - 1]
        print(f"\x1b[2K{line}")  # clear the line, then write it again
    sys.stdout.flush()


def _read_key(handle: int) -> str:
    first = os.read(handle, 1)
    if first in (b"\r", b"\n"):
        return ENTER
    if first in (b"q", b"Q", b"\x04", b""):  # Ctrl-D, or the terminal is gone
        return QUIT
    if first != b"\x1b":
        return ""
    sequence = b""
    while len(sequence) < 2 and select.select([handle], [], [], ESCAPE_SEQUENCE_WAIT_SECONDS)[0]:
        sequence += os.read(handle, 1)
    return {b"[A": UP, b"[B": DOWN, b"OA": UP, b"OB": DOWN}.get(sequence, "")


def _numbered_menu(title: str, options: list[tuple[str, str]]) -> str:
    print(title)
    for number, (_, label) in enumerate(options, start=1):
        print(f"  {number}) {label}")
    while True:
        answer = ask("Number, or q to leave", "--mode")
        if answer in ("q", "Q"):
            raise KeyboardInterrupt
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1][0]
        print(f"Type a number from 1 to {len(options)}.")
