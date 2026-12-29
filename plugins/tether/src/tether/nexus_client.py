"""The hub's side of the call to nexus: one MCP request over Tailscale, with the shared secret.

nexus pings while it works. Each ping goes on to the caller and restarts the silence limit, so a
slow search keeps going and a nexus that froze or died is given up on.
"""

from typing import Any

import anyio
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.dispatcher import ProgressFnT
from mcp.types import TextContent

__all__ = ["NexusOffline", "NexusStopped", "NexusToolError", "call_nexus", "first_cause"]

CONNECT_TIMEOUT_SECONDS = 10
SILENCE_LIMIT_SECONDS = 20  # nexus pings every 5 s, so this is three missed pings and some slack


class NexusOffline(Exception):
    """nexus did not answer: it is off, asleep, or its server is stopped."""


class NexusStopped(Exception):
    """nexus was reached, but went silent or broke off the call. The message says which."""


class NexusToolError(Exception):
    """nexus answered, but its tool failed. The message is nexus's error text."""


async def call_nexus(
    url: str, secret: str, tool: str, arguments: dict[str, Any], report_progress: ProgressFnT
) -> str:
    """Runs one tool on nexus and returns its text, passing nexus's pings to report_progress.

    Raises NexusOffline when it cannot connect, NexusStopped when nexus goes silent or breaks
    off the call, and NexusToolError when the tool fails there.
    """
    http_client = httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {secret}"},
        timeout=httpx2.Timeout(None, connect=CONNECT_TIMEOUT_SECONDS),  # silence does the rest
        follow_redirects=True,
        trust_env=False,  # a proxy variable must not send the secret through a proxy
    )
    silence = anyio.CancelScope(deadline=anyio.current_time() + SILENCE_LIMIT_SECONDS)

    async def on_ping(progress: float, total: float | None, message: str | None) -> None:
        silence.deadline = anyio.current_time() + SILENCE_LIMIT_SECONDS
        await report_progress(progress, total, message)

    result = None
    try:
        with silence:
            async with (
                http_client,
                streamable_http_client(url, http_client=http_client) as streams,
                ClientSession(*streams[:2]) as session,
            ):
                await session.initialize()
                result = await session.call_tool(tool, arguments, progress_callback=on_ping)
    except Exception as error:
        if _is_connect_failure(error):
            raise NexusOffline(str(error)) from error
        raise NexusStopped(f"broke off the call ({first_cause(error)})") from error
    if result is None:
        raise NexusStopped(f"went silent for {SILENCE_LIMIT_SECONDS} s")
    text = "\n".join(
        part.text for part in getattr(result, "content", []) if isinstance(part, TextContent)
    )
    if getattr(result, "is_error", False):
        raise NexusToolError(text)
    return text


def first_cause(error: BaseException) -> BaseException:
    """The error inside anyio's exception groups, whose own text only counts sub-exceptions."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


def _is_connect_failure(error: BaseException) -> bool:
    """anyio wraps transport errors in exception groups, so look inside them."""
    if isinstance(error, httpx2.ConnectError | httpx2.ConnectTimeout):
        return True
    if isinstance(error, BaseExceptionGroup):
        return any(_is_connect_failure(inner) for inner in error.exceptions)
    return False
