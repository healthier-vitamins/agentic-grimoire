"""The hub: one MCP server that the owner's apps and devices reach, which asks nexus to search.

    owner's apps ───── /mcp ───────┐
                                   ├─▶ AccessGate ─▶ MCP tools ─▶ Hub.call_tool ─▶ nexus
    owner's devices ── /agent/mcp ─┘

Every request passes the gate first, in one of two ways to sign in:

- Cloudflare: `/mcp` admits only the owner's email; `/agent/mcp` admits only a service token
  listed in `devices.toml`.
- Tailscale (TETHER_TAILSCALE_HOST set): `tailscale serve` sits in front of a hub bound to
  127.0.0.1 and names the signed-in user in a header. Only `/mcp`, only the owner.

Each caller sees and may run only the tools its permissions allow, and every call writes one
log line.
"""

import asyncio
import email.errors
import email.header
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.dispatcher import ProgressFnT
from pydantic import Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.routing import Mount
from starlette.types import ASGIApp, Receive, Scope, Send

from tether.access import AccessDenied, AccessVerifier
from tether.calllog import append_call
from tether.devices import Device, load_devices
from tether.nexus_client import NexusOffline, NexusStopped, NexusToolError, call_nexus

__all__ = ["AccessGate", "Hub", "HubConfig", "build_app"]

# Which device runs each tool the hub offers. Phase 1 has one.
TOOL_DEVICES = {"web_search": "nexus"}
OWNER = "owner"
MAX_SEARCH_RESULTS = 10  # results per web_search call


@dataclass(frozen=True)
class HubConfig:
    team_domain: str  # e.g. <team>.cloudflareaccess.com
    owner_email: str
    mcp_audience: str  # AUD tag of the Access app on /mcp
    agent_audience: str  # AUD tag of the Access app on /agent
    devices_path: Path
    data_dir: Path
    nexus_url: str  # nexus's MCP server
    nexus_secret: str
    # "host.tailnet.ts.net:8099" switches to Tailscale sign-in; owner_email is then the login
    tailscale_host: str = ""

    @classmethod
    def from_env(cls) -> "HubConfig":
        tailscale_host = os.environ.get("TETHER_TAILSCALE_HOST", "")
        # Tailscale mode has no Cloudflare Access, so it reads none of its three values.
        access = {"team_domain": "", "mcp_audience": "", "agent_audience": ""}
        if not tailscale_host:
            access = {
                "team_domain": os.environ["TETHER_TEAM_DOMAIN"],
                "mcp_audience": os.environ["TETHER_MCP_AUD"],
                "agent_audience": os.environ["TETHER_AGENT_AUD"],
            }
        return cls(
            owner_email=os.environ["TETHER_OWNER_EMAIL"],
            devices_path=Path(os.environ.get("TETHER_DEVICES", "/config/devices.toml")),
            data_dir=Path(os.environ.get("TETHER_DATA", "/data")),
            nexus_url=os.environ["TETHER_NEXUS_URL"],
            nexus_secret=os.environ["TETHER_NEXUS_SECRET"],
            tailscale_host=tailscale_host,
            **access,
        )


def build_app(config: HubConfig, verifier: AccessVerifier | None = None) -> "AccessGate":
    """Wires the hub's MCP tools behind the gate, on both /mcp and /agent/mcp.

    The verifier checks Cloudflare Access tokens; Tailscale sign-in needs none.
    """
    hub = Hub(config)
    mcp = CallerScopedServer("tether", hub)
    mcp.add_tool(
        _web_search_tool(hub),
        name="web_search",
        description=(
            "Search the web from the owner's home machine, nexus: Google in Neko (SearXNG"
            " when Neko is down), Claude's and Codex's native search, one section each."
        ),
    )
    mcp_app = mcp.streamable_http_app(
        # Requests arrive through cloudflared with Host hub.example.com; the gate is the check.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    routes = [Mount("/agent", app=mcp_app), Mount("/", app=mcp_app)]
    return AccessGate(Starlette(routes=routes, lifespan=lifespan), hub, verifier)


class Hub:
    """Decides who may call what, sends allowed calls to nexus, and logs every call."""

    def __init__(self, config: HubConfig):
        self.config = config
        self.call_log_path = config.data_dir / "calls.jsonl"

    def devices(self) -> dict[str, Device]:
        # Read per request: an edit to devices.toml (a revoke) applies to the next call.
        return load_devices(self.config.devices_path)

    def admit(
        self, path: str, headers: list[tuple[bytes, bytes]], verifier: AccessVerifier | None
    ) -> str:
        """Returns "owner" on /mcp, or the device name on /agent. Raises AccessDenied."""
        if self.config.tailscale_host:
            return self._admit_tailscale(path, headers)
        if verifier is None:
            raise AccessDenied("no way to check an Access token")
        token_bytes = dict(headers).get(b"cf-access-jwt-assertion")
        # latin-1 decodes any byte, so a garbled token is refused by the check, not a crash
        token = token_bytes.decode("latin-1") if token_bytes else None
        if path.startswith("/agent"):
            claims = verifier.verify(token, self.config.agent_audience)
            for device in self.devices().values():
                if device.service_token == claims.get("common_name"):
                    return device.name
            raise AccessDenied("service token is not in devices.toml")
        claims = verifier.verify(token, self.config.mcp_audience)
        email = claims.get("email")
        if not email or email.casefold() != self.config.owner_email.casefold():
            raise AccessDenied("only the owner may use /mcp")
        return OWNER

    def _admit_tailscale(self, path: str, headers: list[tuple[bytes, bytes]]) -> str:
        """Admits the owner's login, as `tailscale serve` names it, on this machine's own name.

        The Host check stops a web page that rebinds its own DNS name to 127.0.0.1 and sends
        a forged login header: the browser would send the page's name as Host. A tagged
        device gets no login header, so it is refused. A program already running on this
        machine can forge both headers; that is not checked.
        """
        if path.startswith("/agent"):
            raise AccessDenied("there is no /agent path with Tailscale sign-in")
        hosts = [value.decode("latin-1") for name, value in headers if name == b"host"]
        if [host.casefold() for host in hosts] != [self.config.tailscale_host.casefold()]:
            raise AccessDenied("the Host header is not this machine's tailnet name")
        logins = [value for name, value in headers if name == b"tailscale-user-login"]
        # letter case does not count, as with a Cloudflare sign-in
        named = [_header_text(login).casefold() for login in logins]
        if named != [self.config.owner_email.casefold()]:
            raise AccessDenied("only the owner's Tailscale login may use /mcp")
        return OWNER

    def may_call(self, caller: str, tool: str) -> bool:
        """True when the tool's device offers it and the caller is allowed it.

        The owner may call every offered tool. A device may call only the "device.tool"
        entries in its may_call list, e.g. "nexus.web_search".
        """
        devices = self.devices()
        device = devices.get(TOOL_DEVICES.get(tool, ""))
        if device is None or tool not in device.offers:
            return False
        if caller == OWNER:
            return True
        calling_device = devices.get(caller)
        return calling_device is not None and f"{device.name}.{tool}" in calling_device.may_call

    async def call_tool(
        self, caller: str, tool: str, arguments: dict[str, Any], report_progress: ProgressFnT
    ) -> str:
        started = time.monotonic()
        device_name = TOOL_DEVICES.get(tool)
        outcome, reply = await self._run(caller, tool, arguments, report_progress)
        append_call(
            self.call_log_path,
            caller=self.config.owner_email if caller == OWNER else caller,
            tool=tool,
            device=device_name,
            arguments=arguments,
            outcome=outcome,
            duration_seconds=time.monotonic() - started,
            result_bytes=len(reply.encode()),
        )
        if outcome in ("error", "stopped"):
            raise ToolError(reply)
        return reply

    async def _run(
        self, caller: str, tool: str, arguments: dict[str, Any], report_progress: ProgressFnT
    ) -> tuple[str, str]:
        """Returns (outcome, reply), e.g. ("offline", "nexus is offline.")."""
        if not self.may_call(caller, tool):
            return "refused", f"{caller} may not call {tool}."
        try:
            reply = await call_nexus(
                self.config.nexus_url, self.config.nexus_secret, tool, arguments, report_progress
            )
        except NexusOffline:
            return "offline", "nexus is offline."
        except NexusStopped as error:
            return "stopped", (
                f"nexus {error} before {tool} finished, so the hub gave up. Try once more;"
                " if it happens again, check tether-nexus.service on nexus."
            )
        except NexusToolError as error:
            return "error", f"nexus error: {error}"
        return "ok", reply


class CallerScopedServer(MCPServer):
    """An MCP server whose tool list depends on who is asking.

    Pattern: Template Method. The SDK's list handler is overridden to filter by caller,
    and each tool also checks again when called, so a hidden tool cannot be run by name.
    """

    def __init__(self, name: str, hub: Hub):
        super().__init__(name)
        self.hub = hub

    async def _handle_list_tools(self, ctx: Any, params: Any) -> Any:
        result = await super()._handle_list_tools(ctx, params)
        caller = caller_of(ctx.request)
        result.tools = [tool for tool in result.tools if self.hub.may_call(caller, tool.name)]
        return result


def _header_text(value: bytes) -> str:
    """Tailscale sends a login with non-ASCII letters as an RFC 2047 encoded word.

    >>> _header_text(b"=?utf-8?q?zo=C3=AB@example.com?=")
    'zoë@example.com'
    """
    try:
        return str(email.header.make_header(email.header.decode_header(value.decode("latin-1"))))
    except (LookupError, ValueError, email.errors.MessageError) as error:
        raise AccessDenied("the login header does not decode") from error


def caller_of(request: Request | None) -> str:
    """The caller the gate admitted, kept in the ASGI scope."""
    assert request is not None, "tools are only served over HTTP, behind the gate"
    return request.scope["tether_caller"]


def _web_search_tool(hub: Hub):
    async def web_search(
        query: Annotated[str, Field(pattern=r"\S")],
        ctx: Context,
        max_results: Annotated[int, Field(ge=1, le=MAX_SEARCH_RESULTS)] = 5,
    ) -> str:
        """Search the web. Returns titles, links and snippets, one section per search."""
        caller = caller_of(ctx.request_context.request)
        arguments = {"query": query, "max_results": max_results}
        return await hub.call_tool(caller, "web_search", arguments, ctx.report_progress)

    return web_search


class AccessGate:
    """ASGI wrapper that refuses every request that does not sign in, with 401."""

    def __init__(self, app: ASGIApp, hub: Hub, verifier: AccessVerifier | None):
        self.app = app
        self.hub = hub
        self.verifier = verifier

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            # in a thread: the check may fetch Cloudflare's keys, which must not stop other calls
            scope["tether_caller"] = await asyncio.to_thread(
                self.hub.admit, scope["path"], scope["headers"], self.verifier
            )
        except AccessDenied:
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-type", b"text/plain")],
                }
            )
            await send({"type": "http.response.body", "body": b"Unauthorized\n"})
            return
        await self.app(scope, receive, send)
