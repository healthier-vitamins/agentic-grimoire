"""The `tether` command: set it up, check it, or run one of its two servers."""

import argparse
import logging
import os

import uvicorn

from tether.access import AccessVerifier
from tether.answers import add_setup_flags
from tether.doctor import run_doctor
from tether.hub import HubConfig, build_app
from tether.install import Install, SetupError
from tether.nexus_server import NexusConfig, build_nexus_app
from tether.page_reader import owners_page_reader
from tether.setup_flow import run_setup
from tether.switch_off import run_off
from tether.web_search import owners_search

__all__ = ["main"]

HUB_PORT = 8000  # inside the container; compose maps it to 127.0.0.1:8099


def main() -> None:
    parser = argparse.ArgumentParser(prog="tether")
    commands = parser.add_subparsers(dest="command", required=True)
    add_setup_flags(commands.add_parser("setup", help="set tether up on this computer"))
    commands.add_parser("doctor", help="check every link of the chain and name the fix")
    commands.add_parser("off", help="stop tether and keep its settings; setup turns it back on")
    commands.add_parser("hub", help="run the hub (reads TETHER_* environment variables)")
    commands.add_parser("nexus", help="run nexus's MCP server (reads TETHER_* variables)")
    arguments = parser.parse_args()
    if arguments.command == "setup":
        raise SystemExit(run_setup(arguments, _install()))
    if arguments.command == "doctor":
        raise SystemExit(run_doctor(_install()))
    if arguments.command == "off":
        raise SystemExit(run_off(_install()))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if arguments.command == "hub":
        _run_hub()
    else:
        nexus = NexusConfig.from_env()
        app = build_nexus_app(nexus, owners_search(), owners_page_reader())
        uvicorn.run(app, host=nexus.bind_address, port=nexus.port)


def _install() -> Install:
    try:
        return Install.from_env()
    except SetupError as error:
        raise SystemExit(f"  FAIL  {error}\n        you: {error.you}") from None


def _run_hub() -> None:
    config = HubConfig.from_env()
    host = os.environ.get("TETHER_HUB_BIND", "0.0.0.0")
    verifier = None
    if config.tailscale_host:
        # Tailscale sign-in trusts a header, so nothing but this machine may reach the hub.
        host = "127.0.0.1"
    else:
        verifier = AccessVerifier(config.team_domain)
    port = int(os.environ.get("TETHER_HUB_PORT", str(HUB_PORT)))
    uvicorn.run(build_app(config, verifier), host=host, port=port)
