"""One setup of tether on this computer: its names, ports and files, and which of them it made.

Setup marks what it writes, and refuses to write over anything with the same name that lacks
the mark, so a tether somebody installed by hand is left as it is.
"""

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "MARKER",
    "PRIVATE_FILE_MODE",
    "ROLES",
    "ROLES_BY_MODE",
    "Install",
    "SetupError",
    "env_values",
    "is_written",
    "one_line",
    "write_private_file",
]

MARKER = "# Made by tether setup."
STATE_MADE_BY = "tether setup"
PRIVATE_FILE_MODE = 0o600
PRIVATE_FOLDER_MODE = 0o700
TEMPORARY_PREFIX = ".writing-"  # a half-written file, left behind when setup is stopped
INSTALL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")  # names a folder and three units
MAX_PORT = 65535
ROLES = ("nexus", "hub", "cloudflared")
ROLES_BY_MODE = {  # the services each way of setting up runs on this computer
    "tailscale": ("nexus", "hub"),
    "cloudflare": ("nexus", "hub", "cloudflared"),
    "split-home": ("nexus",),
    "split-server": ("hub", "cloudflared"),
}


class SetupError(Exception):
    """Setup cannot go on. `you` is what the user has to do, when only they can.

    Both are printed to a terminal and may quote a server's or a program's words.
    """

    def __init__(self, message: str, you: str = ""):
        super().__init__(one_line(message))
        self.you = one_line(you)


def one_line(text: str) -> str:
    """Text from outside, without its line breaks and control characters.

    >>> one_line("A title\\n## Codex\\x1b[2J")
    'A title ## Codex[2J'
    """
    return "".join(character for character in " ".join(text.split()) if character.isprintable())


@dataclass(frozen=True)
class Install:
    """Where one setup lives. Tests pass another name and other ports.

    With the defaults:
        config folder  ~/.config/tether
        services       tether-nexus.service, tether-hub.service, tether-cloudflared.service
        hub            127.0.0.1:8098, behind `tailscale serve --http=8099`
        nexus          port 8765
    """

    name: str = "tether"
    hub_port: int = 8098
    nexus_port: int = 8765
    serve_port: int = 8099

    @classmethod
    def from_env(cls) -> "Install":
        """TETHER_SETUP_NAME and the three _PORT variables move a setup out of the way.

        A port comes from its variable, then from the last run of this name, then the default,
        so `tether doctor` needs no variables after a setup that moved a port.
        """
        name = os.environ.get("TETHER_SETUP_NAME", cls.name)
        if not INSTALL_NAME.fullmatch(name):
            raise SetupError(
                f"TETHER_SETUP_NAME {name!r} is not a plain name",
                you="use letters, digits, - and _ only, or unset it",
            )
        saved_ports = cls(name=name).read_state().get("ports", {})
        ports = {}
        for field in ("hub_port", "nexus_port", "serve_port"):
            variable = f"TETHER_SETUP_{field.upper()}"
            default = saved_ports.get(field, getattr(cls, field))
            port = str(os.environ.get(variable) or default)
            if not (port.isdecimal() and 1 <= int(port) <= MAX_PORT):
                raise SetupError(
                    f"{variable} {port!r} is not a port",
                    you=f"give a number from 1 to {MAX_PORT}, or unset it",
                )
            ports[field] = int(port)
        return cls(name=name, **ports)

    @property
    def ports(self) -> dict[str, int]:
        return {
            "hub_port": self.hub_port,
            "nexus_port": self.nexus_port,
            "serve_port": self.serve_port,
        }

    @property
    def config_dir(self) -> Path:
        return Path.home() / ".config" / self.name

    @property
    def state_path(self) -> Path:
        return self.config_dir / "setup.json"

    @property
    def token_path(self) -> Path:
        return self.config_dir / "cloudflared.token"

    @property
    def unit_dir(self) -> Path:
        return Path.home() / ".config/systemd/user"

    def env_path(self, role: str) -> Path:
        return self.config_dir / f"{role}.env"

    def settings_path(self, role: str) -> Path:
        """The file a role's service takes its settings from when it starts."""
        return self.token_path if role == "cloudflared" else self.env_path(role)

    def unit(self, role: str) -> str:
        return f"{self.name}-{role}.service"

    def unit_path(self, role: str) -> Path:
        return self.unit_dir / self.unit(role)

    def read_state(self) -> dict[str, Any]:
        """What earlier runs answered and made; {} before the first run.

        Shape:
            {"made_by": "tether setup", "mode": "tailscale", "owner": "owner@example.com",
             "running": {"tether-nexus.service": "9f2c..."}}
        """
        if not self.state_path.is_file():
            return {}
        try:
            state = json.loads(self.state_path.read_text())
        except (OSError, ValueError) as error:
            raise SetupError(
                f"{self.state_path} is there but cannot be read ({type(error).__name__})",
                you="repair that file or restore a copy of it; to start over, move the folder"
                f" {self.config_dir} aside and run setup again",
            ) from None
        is_ours = isinstance(state, dict) and state.get("made_by") == STATE_MADE_BY
        return state if is_ours else {}

    def write_state(self, **updates: Any) -> None:
        state = self.read_state() | {"made_by": STATE_MADE_BY} | updates
        write_private_file(self.state_path, json.dumps(state, indent=2) + "\n")
        self.config_dir.chmod(PRIVATE_FOLDER_MODE)  # it may have been there before setup

    def read_env(self, role: str) -> dict[str, str]:
        """The variables setup wrote for one service; {} when it wrote none."""
        if not self.env_path(role).is_file():
            return {}
        return env_values(self.env_path(role).read_text())

    def foreign_files(self) -> list[Path]:
        """Folders and unit files of this name that setup did not make."""
        foreign = []
        if self.config_dir.exists():
            is_empty = self.config_dir.is_dir() and all(
                path.name.startswith(TEMPORARY_PREFIX) for path in self.config_dir.iterdir()
            )
            if not is_empty and not self.read_state():
                foreign.append(self.config_dir)
        for role in ROLES:
            path = self.unit_path(role)
            is_present = path.exists() or path.is_symlink()
            if is_present and not (path.is_file() and path.read_text().startswith(MARKER)):
                foreign.append(path)
        return foreign


def env_values(text: str) -> dict[str, str]:
    """The variables of an environment file.

    >>> env_values("# Made by tether setup.\\nTETHER_HUB_PORT=8098\\n")
    {'TETHER_HUB_PORT': '8098'}
    """
    values = {}
    for line in text.splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value
    return values


def is_written(path: Path, content: str) -> bool:
    """Whether the file holds exactly this and only its owner can read it."""
    is_private = path.is_file() and path.stat().st_mode & 0o777 == PRIVATE_FILE_MODE
    return is_private and path.read_text() == content


def write_private_file(path: Path, content: str) -> None:
    """Writes a file only its owner can read, whole or not at all; an equal one is left alone."""
    if is_written(path, content):
        return
    path.parent.mkdir(mode=PRIVATE_FOLDER_MODE, parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(dir=path.parent, prefix=TEMPORARY_PREFIX)
    with os.fdopen(handle, "w") as temporary_file:
        os.fchmod(temporary_file.fileno(), PRIVATE_FILE_MODE)
        temporary_file.write(content)
    os.replace(temporary_name, path)
