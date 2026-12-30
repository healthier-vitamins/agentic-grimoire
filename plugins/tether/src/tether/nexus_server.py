"""The MCP server on nexus that the hub calls over Tailscale.

    hub (server, 100.64.0.1) ──Tailscale──▶ CallerCheck ──▶ MCP tools ──▶ web-facts searches

It binds to nexus's Tailscale address only. CallerCheck admits the server's address with the
shared secret; other apps on the server share that address, hence the secret. A tool runs only
if this machine's own config switches it on, so nexus can refuse even if the hub is compromised.

While a search or a page read runs, nexus pings the hub with how long it has taken and when it
gives up.
"""

import asyncio
import hmac
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from tether.closed_sessions import serve_leaving_clients

__all__ = ["CallerCheck", "NexusConfig", "build_nexus_app"]

logger = logging.getLogger("tether.nexus")

PING_SECONDS = 5
# web-facts' own slowest case is about 180 s: two 30 s login checks, then a 120 s native search.
SEARCH_LIMIT_SECONDS = 240

type WebSearch = Callable[[str, int], Awaitable[str]]
type ReadPage = Callable[[str], Awaitable[str]]
type ReportProgress = Callable[[float, float | None, str | None], Awaitable[None]]


@dataclass(frozen=True)
class NexusConfig:
    bind_address: str  # nexus's Tailscale address
    port: int
    hub_address: str  # the server's Tailscale address, the only caller
    secret: str
    capabilities: frozenset[str]  # switched on here, e.g. {"web_search", "read_page"}

    @classmethod
    def from_env(cls) -> "NexusConfig":
        return cls(
            bind_address=os.environ["TETHER_NEXUS_BIND"],
            port=int(os.environ.get("TETHER_NEXUS_PORT", "8765")),
            hub_address=os.environ["TETHER_HUB_ADDRESS"],
            secret=os.environ["TETHER_NEXUS_SECRET"],
            capabilities=frozenset(os.environ.get("TETHER_CAPABILITIES", "").split()),
        )


def build_nexus_app(
    config: NexusConfig, web_search: WebSearch, read_page: ReadPage
) -> "CallerCheck":
    mcp = MCPServer("tether-nexus")
    if "web_search" in config.capabilities:

        async def web_search_tool(query: str, ctx: Context, max_results: int = 5) -> str:
            """Search with Google in Neko, Claude and Codex at once; one section per search."""
            logger.info("web_search")  # not the query: the hub's call log is the one record
            return await run_with_pings(web_search(query, max_results), ctx.report_progress)

        mcp.add_tool(web_search_tool, name="web_search")
    if "read_page" in config.capabilities:

        async def read_page_tool(url: str, ctx: Context) -> str:
            """Read the text of one public web page."""
            logger.info("read_page")
            return await run_with_pings(read_page(url), ctx.report_progress)

        mcp.add_tool(read_page_tool, name="read_page")
    app = mcp.streamable_http_app(
        # The Host header is nexus's Tailscale address; CallerCheck is the check.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return CallerCheck(app, config.hub_address, config.secret)


async def run_with_pings(work: Awaitable[str], report_progress: ReportProgress) -> str:
    """Runs a search or a page read, reporting every PING_SECONDS, up to SEARCH_LIMIT_SECONDS.

    Work it gives up on may finish in its thread; web-facts' own timeouts end it.
    """
    started = time.monotonic()
    running = asyncio.ensure_future(work)
    try:
        while True:
            finished, _ = await asyncio.wait({running}, timeout=PING_SECONDS)
            if finished:
                return running.result()
            elapsed = time.monotonic() - started
            if elapsed >= SEARCH_LIMIT_SECONDS:
                raise ToolError(f"it was stuck, so nexus stopped it after {elapsed:.0f} s.")
            await report_progress(
                elapsed,
                SEARCH_LIMIT_SECONDS,
                f"Still working: {elapsed:.0f} s so far,"
                f" at most {SEARCH_LIMIT_SECONDS - elapsed:.0f} s more.",
            )
    finally:
        running.cancel()


class CallerCheck:
    """Refuses any request not from the hub's address with the shared secret (403 or 401)."""

    def __init__(self, app: ASGIApp, hub_address: str, secret: str):
        self.app = app
        self.hub_address = hub_address
        self.expected_header = f"Bearer {secret}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client_address = (scope.get("client") or ("", 0))[0]
        if client_address != self.hub_address:
            await _respond(send, 403)
            return
        authorization = dict(scope["headers"]).get(b"authorization", b"")
        if not hmac.compare_digest(authorization, self.expected_header):
            await _respond(send, 401)
            return
        await serve_leaving_clients(self.app, scope, receive, send)


async def _respond(send: Send, status: int) -> None:
    await send({"type": "http.response.start", "status": status, "headers": []})
    await send({"type": "http.response.body", "body": b""})
