"""Running programs on this computer, and its systemd user services."""

import getpass
import shutil
import subprocess
import sys
from pathlib import Path

from tether.install import MARKER, SetupError

__all__ = [
    "enable_and_restart",
    "is_active",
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
            you="run tether setup as a user whose home folder path has none of these",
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


def enable_and_restart(unit: str) -> None:
    for command in (["daemon-reload"], ["enable", unit], ["restart", unit]):
        code, output = _systemctl(*command)
        if code != 0:
            raise SetupError(f"systemctl --user {' '.join(command)} failed: {output}")


def remove_unit(unit: str, path: Path) -> None:
    _systemctl("disable", "--now", unit)
    path.unlink(missing_ok=True)
    _systemctl("daemon-reload")


def _systemctl(*arguments: str) -> tuple[int, str]:
    return run_command(["systemctl", "--user", *arguments])
