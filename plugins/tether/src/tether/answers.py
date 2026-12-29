"""The questions `tether setup` asks, each one also a flag, and the answers it works from."""

import argparse
import re
from dataclasses import dataclass

from tether.doctor import check_tailnet
from tether.install import ROLES_BY_MODE, Install, SetupError
from tether.menu import ask, choose

__all__ = ["PAIRING", "Answers", "add_setup_flags", "collect_answers"]

# Each label stays under 77 characters: the arrow menu cuts what an 80-column line cannot hold.
HUB_IS = "The hub is the front door: it checks it is you, then asks for the search."
MODE_CHOICES = [
    ("tailscale", "Tailscale only: searches and hub run here, for your own devices"),
    ("cloudflare", "Cloudflare: searches and hub run here, and claude.ai can use it"),
    ("split-home", "Cloudflare, two computers, home one (1st): searches here, hub on server"),
    ("split-server", "Cloudflare, two computers, server (2nd): hub here, searches at home"),
]
PAIRING = re.compile(r"tether-pair:(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5}):([A-Za-z0-9_-]{20,})")
HOSTNAME = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}")
LOGIN = re.compile(r"[^@\s\"'\\#]+@[^@\s\"'\\#]+")


@dataclass(frozen=True)
class Answers:
    """Everything the user decides. Fields a mode does not need stay empty.

    e.g. Answers("split-home", server="myserver") or
         Answers("cloudflare", owner="owner@example.com", hostname="hub.example.com")
    """

    mode: str
    owner: str = ""  # the email or Tailscale login that may use the hub
    hostname: str = ""  # public name of a Cloudflare setup
    server: str = ""  # split-home: the server's Tailscale name or address
    pairing: str = ""  # split-server: the line the home computer printed


def add_setup_flags(parser: argparse.ArgumentParser) -> None:
    """Every question setup asks is also a flag, so it can run without a person."""
    parser.add_argument("--mode", choices=list(ROLES_BY_MODE))
    parser.add_argument("--email", help="who may use the hub (default: your Tailscale login)")
    parser.add_argument("--hostname", help="Cloudflare setups: e.g. hub.example.com")
    parser.add_argument("--server", help="split-home: the server's Tailscale name or address")
    parser.add_argument(
        "--pairing",
        help="split-server: the secret line split-home printed (a flag shows in the process"
        " list; leave it out to paste it hidden)",
    )
    parser.add_argument("--plan", action="store_true", help="show what setup would do")


def collect_answers(arguments: argparse.Namespace, install: Install) -> Answers:
    """From the flags, else the last run, else the user."""
    state = install.read_state()
    mode = arguments.mode or state.get("mode")
    if not mode:
        print(HUB_IS)
        mode = choose("How should tether be reached?", MODE_CHOICES)
    owner, hostname, server, pairing = "", "", "", ""
    if mode == "tailscale":
        saved_login = state.get("owner") if state.get("mode") == mode else ""
        login = check_tailnet(mode).login
        owner = arguments.email or saved_login or login
        _require(LOGIN.fullmatch(owner), f"{owner!r} is not a Tailscale login", "--email")
        if owner.casefold() != login.casefold():  # the test search signs in as this computer
            raise SetupError(
                f"{owner} may not be the owner: this computer is signed in to Tailscale as {login}",
                you=f"run the same command with --email {login}",
            )
    if "cloudflared" in ROLES_BY_MODE[mode]:
        hostname = arguments.hostname or state.get("hostname") or ""
        hostname = hostname or ask("Hostname for the hub, e.g. hub.example.com", "--hostname")
        hostname = hostname.strip().lower().removeprefix("https://").removesuffix("/mcp")
        _require(HOSTNAME.fullmatch(hostname), f"{hostname!r} is not a hostname", "--hostname")
        was_cloudflare = "cloudflared" in ROLES_BY_MODE.get(state.get("mode", ""), ())
        saved_email = state.get("owner") if was_cloudflare else ""  # else a Tailscale login
        owner = arguments.email or saved_email or ""
        owner = (owner or ask("The email that may sign in", "--email")).strip().lower()
        _require(LOGIN.fullmatch(owner), f"{owner!r} is not an email address", "--email")
    if mode == "split-home":
        server = arguments.server or state.get("server") or ""
        server = server or ask("The server's Tailscale name or 100.x address", "--server")
    if mode == "split-server":
        pairing = arguments.pairing or ""
        saved_url = install.read_env("hub").get("TETHER_NEXUS_URL", "")
        # a hub of another mode points at this computer's own nexus, on 127.0.0.1
        is_paired = state.get("mode") == mode and bool(saved_url)
        is_paired = is_paired and not saved_url.startswith("http://127.0.0.1:")
        if not (pairing or is_paired or arguments.plan):
            pairing = ask("The pairing line from the home computer", "--pairing", secret=True)
        if pairing:
            _require(_is_pairing_line(pairing.strip()), "that is not a pairing line", "--pairing")
    return Answers(mode, owner, hostname, server, pairing.strip())


def _is_pairing_line(line: str) -> bool:
    """Whether `line` is a pairing line with an address and a port a computer can have.

    >>> _is_pairing_line("tether-pair:100.64.0.1:8765:aaaaaaaaaaaaaaaaaaaa")
    True
    >>> _is_pairing_line("tether-pair:999.64.0.1:8765:aaaaaaaaaaaaaaaaaaaa")
    False
    >>> _is_pairing_line("tether-pair:100.64.0.1:99999:aaaaaaaaaaaaaaaaaaaa")
    False
    """
    paired = PAIRING.fullmatch(line)
    if not paired:
        return False
    is_address = all(int(part) <= 255 for part in paired[1].split("."))
    return is_address and 1 <= int(paired[2]) <= 65535


def _require(is_valid: object, message: str, flag: str) -> None:
    if not is_valid:
        raise SetupError(message, you=f"give a correct one with {flag}")
