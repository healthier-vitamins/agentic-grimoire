"""What setup writes into each service's environment file, and into devices.toml."""

from pathlib import Path

from tether.answers import PAIRING, Answers
from tether.install import MARKER, ROLES_BY_MODE, Install
from tether.tailscale import Tailnet, own_host, resolve_address

__all__ = ["settings_files"]

DEVICES_TOML = '[nexus]\nservice_token = ""\noffers = ["web_search", "read_page"]\n'


def settings_files(
    install: Install, answers: Answers, tailnet: Tailnet | None, new_secret: str
) -> dict[Path, str]:
    """{path: content} of every settings file this mode needs.

    e.g. {~/.config/tether/nexus.env: "# Made by tether setup.\\nTETHER_NEXUS_BIND=...",
          ~/.config/tether/devices.toml: "[nexus]...", ~/.config/tether/hub.env: "..."}

    new_secret is used only when no earlier run saved one, so a rerun keeps a paired
    server working. An existing devices.toml keeps its content, which the owner edits.
    """
    roles = ROLES_BY_MODE[answers.mode]
    # a computer that runs nexus owns the secret; a split server has only its hub's copy,
    # beside which an earlier mode may have left a nexus.env
    secret_keeper = "nexus" if "nexus" in roles else "hub"
    saved_secret = install.read_env(secret_keeper).get("TETHER_NEXUS_SECRET") or new_secret
    files = {}
    if "nexus" in roles:
        nexus = _nexus_settings(install, answers, tailnet, saved_secret)
        files[install.env_path("nexus")] = _env_text(nexus)
    if "hub" in roles:
        devices = install.config_dir / "devices.toml"
        files[devices] = devices.read_text() if devices.is_file() else DEVICES_TOML
        hub = _hub_settings(install, answers, tailnet, saved_secret)
        files[install.env_path("hub")] = _env_text(hub)
    return files


def _nexus_settings(
    install: Install, answers: Answers, tailnet: Tailnet | None, secret: str
) -> dict[str, str]:
    address, hub_address = "127.0.0.1", "127.0.0.1"
    if answers.mode == "split-home":
        assert tailnet is not None
        address, hub_address = tailnet.address, resolve_address(answers.server)
    return {
        "TETHER_NEXUS_BIND": address,
        "TETHER_NEXUS_PORT": str(install.nexus_port),
        "TETHER_HUB_ADDRESS": hub_address,
        "TETHER_NEXUS_SECRET": secret,
        "TETHER_CAPABILITIES": "web_search read_page",
    }


def _hub_settings(
    install: Install, answers: Answers, tailnet: Tailnet | None, secret: str
) -> dict[str, str]:
    url = f"http://127.0.0.1:{install.nexus_port}/mcp"
    if answers.mode == "split-server":
        # nexus is on the home computer: its address and secret come from the pairing line
        saved = install.read_env("hub")
        url = saved.get("TETHER_NEXUS_URL", "")
        paired = PAIRING.fullmatch(answers.pairing)
        if paired:
            url, secret = f"http://{paired[1]}:{paired[2]}/mcp", paired[3]
    settings = {
        "TETHER_OWNER_EMAIL": answers.owner,
        "TETHER_DEVICES": str(install.config_dir / "devices.toml"),
        "TETHER_DATA": str(install.config_dir / "data"),
        "TETHER_NEXUS_URL": url,
        "TETHER_NEXUS_SECRET": secret,
        "TETHER_NEXUS_UNIT": install.unit("nexus"),
        "TETHER_HUB_BIND": "127.0.0.1",
        "TETHER_HUB_PORT": str(install.hub_port),
    }
    if answers.mode == "tailscale":
        assert tailnet is not None
        host = own_host(tailnet.dns_name, install.serve_port)
        return settings | {"TETHER_TAILSCALE_HOST": host}
    state = install.read_state()
    return settings | {
        "TETHER_TEAM_DOMAIN": state.get("team_domain", ""),
        "TETHER_MCP_AUD": state.get("mcp_audience", ""),
        "TETHER_AGENT_AUD": "",  # no /agent app: the hub refuses every token there
    }


def _env_text(settings: dict[str, str]) -> str:
    lines = [MARKER]
    lines += [f"{name}={value}" for name, value in settings.items()]
    return "\n".join(lines) + "\n"
