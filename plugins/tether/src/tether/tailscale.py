"""What tether needs from Tailscale: who this machine is, and one `tailscale serve` entry.

Setup only ever turns off the port it added. It never runs `tailscale serve reset`.
"""

import json
from dataclasses import dataclass
from typing import Any

from tether.host import run_command
from tether.install import SetupError

__all__ = [
    "Tailnet",
    "close_port",
    "own_host",
    "read_tailnet",
    "resolve_address",
    "serve_on",
    "serve_target",
]

SERVE_TIMEOUT_SECONDS = 30
SOMETHING_ELSE = "something else"  # a serve entry that is not a plain http proxy


@dataclass(frozen=True)
class Tailnet:
    """This machine on the tailnet, e.g. ("box.tail1234.ts.net", "owner@example.com",
    "100.64.0.1", tagged=False, magic_dns=True)."""

    dns_name: str
    login: str
    address: str
    tagged: bool
    magic_dns: bool


def read_tailnet() -> Tailnet:
    code, output = run_command(["tailscale", "status", "--json"])
    if code == 127:
        raise SetupError(
            "Tailscale is not installed", you="install it: https://tailscale.com/download"
        )
    status = _parsed(output) if code == 0 else {}
    if status.get("BackendState") != "Running":
        raise SetupError("Tailscale is not connected", you="run `sudo tailscale up` and sign in")
    own = status["Self"]
    user = status.get("User", {}).get(str(own.get("UserID")), {})
    ipv4_addresses = [address for address in own.get("TailscaleIPs", []) if ":" not in address]
    if not ipv4_addresses:
        raise SetupError(
            "this computer has no IPv4 address on the tailnet",
            you="turn Tailscale IPv4 back on for it (the `disableIPv4` policy setting)",
        )
    return Tailnet(
        dns_name=own.get("DNSName", "").rstrip("."),
        login=user.get("LoginName", ""),
        address=ipv4_addresses[0],
        tagged=bool(own.get("Tags")),
        magic_dns=(status.get("CurrentTailnet") or {}).get("MagicDNSEnabled", False),
    )


def resolve_address(name_or_address: str) -> str:
    """The Tailscale IPv4 address of a machine named on this tailnet."""
    code, output = run_command(["tailscale", "ip", "-4", name_or_address])
    lines = output.split()
    if code != 0 or not lines:
        raise SetupError(
            f"Tailscale knows no machine called {name_or_address!r}",
            you="run `tailscale status` and give the server's name or 100.x address",
        )
    return lines[0]


def own_host(dns_name: str, port: int) -> str:
    """The Host header a caller sends to this `tailscale serve` port; http leaves out 80.

    >>> own_host("box.tail1234.ts.net", 8099), own_host("box.tail1234.ts.net", 80)
    ('box.tail1234.ts.net:8099', 'box.tail1234.ts.net')
    """
    return dns_name if port == 80 else f"{dns_name}:{port}"


def serve_target(port: int, dns_name: str) -> tuple[str, bool]:
    """(what `tailscale serve` sends this port to, whether it answers to dns_name).

    The target is "" when the port is free. A plain http proxy gives its target, e.g.
    ("http://127.0.0.1:8098", True). A TCP forward, a funnel, a path handler or anything
    else gives SOMETHING_ELSE. Tailscale picks a web entry by the name the caller used, so
    after a rename the old name's entry still holds the port but answers nobody: the flag
    is False.
    """
    code, output = run_command(["tailscale", "serve", "status", "--json"])
    if code != 0:
        raise SetupError(f"`tailscale serve status` failed: {output}")
    status = _parsed(output)
    own_name = f"{dns_name}:{port}"
    targets = []
    is_named = False
    for config in [status, *(status.get("Foreground") or {}).values()]:
        entry = (config.get("TCP") or {}).get(str(port))
        if entry is None:
            continue
        web = _web_on(config, port)
        is_named = is_named or own_name in web
        # without an entry for the present name, judge the ones left under other names
        entries = [web[own_name]] if own_name in web else list(web.values())
        proxies = {_proxy_of(handlers) for handlers in entries}
        is_funnelled = any(
            name.endswith(f":{port}")
            for name, on in (config.get("AllowFunnel") or {}).items()
            if on
        )
        is_plain_proxy = entry == {"HTTP": True} and not is_funnelled and len(proxies) == 1
        targets.append(proxies.pop() if is_plain_proxy else SOMETHING_ELSE)
    if not targets:
        return "", False
    return (targets[0] if len(targets) == 1 else SOMETHING_ELSE), is_named


def _web_on(config: dict[str, Any], port: int) -> dict[str, dict[str, Any]]:
    """{name:port: its handler table} of every web entry on this port."""
    found = {}
    for name, web in (config.get("Web") or {}).items():
        if name.endswith(f":{port}"):
            found[name] = web.get("Handlers") or {}
    return found


def _proxy_of(handlers: dict[str, Any]) -> str:
    """The target of a table that proxies "/" and does nothing else."""
    is_one_proxy = list(handlers) == ["/"] and list(handlers["/"]) == ["Proxy"]
    return handlers["/"]["Proxy"] if is_one_proxy else SOMETHING_ELSE


def serve_on(port: int, target: str) -> None:
    code, output = run_command(
        ["tailscale", "serve", "--bg", f"--http={port}", target], timeout=SERVE_TIMEOUT_SECONDS
    )
    if code == 0:
        return
    if "denied" in output.lower():
        raise SetupError(
            "this user may not change `tailscale serve`",
            you="run `sudo tailscale set --operator=$USER` once, then run the same command again",
        )
    raise SetupError(f"`tailscale serve` failed: {output}")


def close_port(port: int, target: str, is_named: bool) -> None:
    """Turns off an entry of ours, given what `serve_target` said of its name."""
    if not is_named:
        serve_on(port, target)  # `off` only finds an entry under the present name
    code, output = run_command(["tailscale", "serve", f"--http={port}", "off"])
    if code != 0:
        raise SetupError(f"`tailscale serve --http={port} off` failed: {output}")


def _parsed(output: str) -> dict[str, Any]:
    """The JSON object in a command's output, skipping any warning printed around it."""
    start = output.find("{")
    if start < 0:
        return {}
    try:
        value, _ = json.JSONDecoder().raw_decode(output[start:])
    except json.JSONDecodeError:
        return {}
    return value
