"""Running programs on this computer, and its systemd user services."""

import contextlib
import getpass
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from tether.install import MARKER, SetupError

__all__ = [
    "enable_and_restart",
    "is_active",
    "is_holding",
    "is_lingering",
    "remove_unit",
    "render_unit",
    "require_linux_with_systemd",
    "require_unit_path",
    "run_command",
    "unit_source",
]

COMMAND_TIMEOUT_SECONDS = 30
RESTART_PAUSE_SECONDS = 5  # a service that cannot start yet, e.g. before Tailscale is up
UNIT_UNSAFE_CHARACTERS = "'\"\\\n"  # systemd cannot run a program whose path holds one
LISTENING = "0A"  # the state of a listening socket in /proc/net/tcp


def run_command(command: list[str], timeout: float = COMMAND_TIMEOUT_SECONDS) -> tuple[int, str]:
    """(exit code, stdout and stderr). A missing program is code 127, a timeout 124."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return 127, f"{command[0]}: not found"
    except subprocess.TimeoutExpired as error:
        partial = error.stdout or b""
        text = partial.decode(errors="replace") if isinstance(partial, bytes) else partial
        return 124, f"{command[0]}: no answer after {timeout:.0f} s {text}".strip()
    return result.returncode, (result.stdout + result.stderr).strip()


def require_linux_with_systemd() -> None:
    if not sys.platform.startswith("linux"):
        raise SetupError("tether setup runs on Linux with systemd only; this is not Linux.")
    if shutil.which("systemctl") is None or _systemctl("show-environment")[0] != 0:
        raise SetupError(
            "tether setup needs systemd user services, and `systemctl --user` does not work here."
        )


def require_unit_path(path: Path) -> None:
    """Refuses a path that a unit file cannot name, before anything is written."""
    if any(character in str(path) for character in UNIT_UNSAFE_CHARACTERS):
        raise SetupError(
            f"systemd cannot take the path {str(path)!r}: it holds a quote, a backslash or a"
            " newline",
            you="run setup as a user whose home folder path has none of these",
        )


def is_lingering() -> bool:
    """True when this user's services keep running after logout and start at boot."""
    _, output = run_command(["loginctl", "show-user", getpass.getuser(), "--property=Linger"])
    return output == "Linger=yes"


def render_unit(
    description: str, command: list[str], env_path: Path | None = None, search_path: str = ""
) -> str:
    """The text of one user service. The ":" before the command keeps a `$` in a path as it is.

    >>> print(render_unit("demo", ["/bin/tether", "hub"], Path("/c/hub.env")))
    # Made by tether setup.
    [Unit]
    Description=demo
    After=network-online.target
    StartLimitIntervalSec=0
    <BLANKLINE>
    [Service]
    EnvironmentFile=/c/hub.env
    ExecStart=:/bin/tether hub
    Restart=on-failure
    RestartSec=5
    <BLANKLINE>
    [Install]
    WantedBy=default.target
    <BLANKLINE>
    """
    lines = [
        MARKER,
        "[Unit]",
        f"Description={description}",
        "After=network-online.target",
        "StartLimitIntervalSec=0",
        "",
        "[Service]",
    ]
    if search_path:
        lines.append(f"Environment={_quoted('PATH=' + search_path)}")
    if env_path:
        lines.append(f"EnvironmentFile={str(env_path).replace('%', '%%')}")
    lines += [
        "ExecStart=:" + " ".join(_quoted(argument) for argument in command),
        "Restart=on-failure",
        f"RestartSec={RESTART_PAUSE_SECONDS}",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def _quoted(word: str) -> str:
    """One word of a unit file: `%` doubled, quoted when it holds a space or a quote.

    >>> _quoted("/home/a b/tether"), _quoted("50%")
    ('"/home/a b/tether"', '50%%')
    """
    escaped = word.replace("%", "%%")
    if not any(character in escaped for character in ' "\\'):
        return escaped
    return '"' + escaped.replace("\\", "\\\\").replace('"', '\\"') + '"'


def unit_source(unit: str) -> str:
    """The file systemd loads this unit from, or "" when it knows no such unit."""
    code, output = _systemctl("show", "--property=FragmentPath", "--value", unit)
    return output if code == 0 else ""


def is_active(unit: str) -> bool:
    return _systemctl("is-active", unit)[1] == "active"


def is_holding(unit: str, address: str, port: int) -> bool:
    """True when the unit's own process listens on exactly this IPv4 address and port,
    e.g. ("tether-hub.service", "127.0.0.1", 8098). A port that only answers may be another's.
    """
    _, process_id = _systemctl("show", "--property=MainPID", "--value", unit)
    if not process_id.isdecimal() or process_id == "0":
        return False
    open_files = set()
    for descriptor in Path(f"/proc/{process_id}/fd").glob("*"):
        with contextlib.suppress(OSError):  # closed while we looked
            open_files.add(str(descriptor.readlink()))
    # /proc/net/tcp writes an address as its 32-bit number in this machine's byte order
    number = int.from_bytes(socket.inet_aton(address), sys.byteorder)
    wanted = f"{number:08X}:{port:04X}"
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        local_address, state, inode = fields[1], fields[3], fields[9]
        if local_address == wanted and state == LISTENING and f"socket:[{inode}]" in open_files:
            return True
    return False


def enable_and_restart(unit: str) -> None:
    for command in (["daemon-reload"], ["enable", unit], ["restart", unit]):
        code, output = _systemctl(*command)
        if code != 0:
            raise SetupError(f"systemctl --user {' '.join(command)} failed: {output}")


def remove_unit(unit: str, path: Path) -> None:
    _, output = _systemctl("disable", "--now", unit)
    if is_active(unit):  # nothing may go on as though it were down
        raise SetupError(f"systemctl --user disable --now {unit} failed: {output}")
    path.unlink(missing_ok=True)
    _systemctl("daemon-reload")


def _systemctl(*arguments: str) -> tuple[int, str]:
    return run_command(["systemctl", "--user", *arguments])
