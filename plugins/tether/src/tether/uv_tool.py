"""The installed `tether` command, which services run and which stays when a plugin updates."""

import hashlib
import os
from pathlib import Path

from tether.host import run_command
from tether.install import SetupError

__all__ = ["install_tool", "source_digest", "source_folder", "tool_command"]

INSTALL_TIMEOUT_SECONDS = 300


def tool_command() -> Path:
    """Where `uv tool install` puts `tether`, whether or not it is there yet."""
    code, output = run_command(["uv", "tool", "dir", "--bin"])
    if code != 0:
        raise SetupError(f"`uv tool dir --bin` failed: {output}")
    return Path(output.splitlines()[0]) / "tether"


def source_folder() -> Path | None:
    """The plugin folder or checkout to install from; None when running the installed copy."""
    named = os.environ.get("TETHER_SOURCE")
    if named:
        return Path(named)
    checkout = Path(__file__).resolve().parents[2]
    return checkout if (checkout / "pyproject.toml").is_file() else None


def source_digest(folder: Path) -> str:
    """Changes when the code to install changes, so a rerun upgrades and else does nothing."""
    digest = hashlib.sha256()
    sources = sorted(folder.glob("src/**/*.py"))
    for path in [folder / "pyproject.toml", *sources]:
        if path.is_file():
            digest.update(str(path.relative_to(folder)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def install_tool(source: Path) -> None:
    code, output = run_command(
        ["uv", "tool", "install", "--reinstall", str(source)], timeout=INSTALL_TIMEOUT_SECONDS
    )
    if code != 0:
        raise SetupError(f"`uv tool install` failed: {output[-600:]}")
