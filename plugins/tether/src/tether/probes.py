"""Asking a running server whether it answers. Setup and doctor share these."""

import asyncio
import time

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from .nexus_client import first_cause

__all__ = [
    "NEXUS_CHECK_PATH",
    "ask_hub_about_nexus",
    "http_answer",
    "list_tools",
    "wait_until",
    "web_search",
]

NEXUS_CHECK_PATH = "/nexus-check"  # the hub's answer to setup and doctor, from this computer only

PROBE_TIMEOUT_SECONDS = 10
SEARCH_TIMEOUT_SECONDS = 300  # nexus gives a search up at 240 s


def http_answer(url: str, transport: httpx.BaseTransport | None = None) -> tuple[int, str]:
    """(status, WWW-Authenticate header) of a GET with no sign-in; (0, why) with no answer."""
    try:
        with httpx.Client(
            timeout=PROBE_TIMEOUT_SECONDS, transport=transport, trust_env=False
        ) as client:
            response = client.get(url)
    except httpx.HTTPError as error:
        return 0, str(error) or type(error).__name__
    return response.status_code, response.headers.get("www-authenticate", "")


def ask_hub_about_nexus(url: str, secret: str) -> tuple[int, str]:
    """(status, why) of the running hub trying nexus; (0, why) with no answer."""
    try:
        with httpx.Client(timeout=PROBE_TIMEOUT_SECONDS, trust_env=False) as client:
            response = client.get(url, headers={"Authorization": f"Bearer {secret}"})
    except (httpx.HTTPError, ValueError) as error:  # ValueError: a secret no header can carry
        return 0, type(error).__name__
    return response.status_code, response.text.strip()


def wait_until(is_true, seconds: float) -> bool:
    """Asks every half second until the answer is yes or the time is up."""
    deadline = time.monotonic() + seconds
    while True:
        if is_true():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def list_tools(url: str, secret: str = "") -> list[str]:
    """The tools an MCP server offers this caller. Raises when it cannot be asked."""

    async def ask(session: ClientSession) -> list[str]:
        return [tool.name for tool in (await session.list_tools()).tools]

    return _ask_server(url, secret, ask)


def web_search(url: str, query: str, secret: str = "") -> str:
    """One search through the server at `url`. Raises when the call or the tool fails."""

    async def ask(session: ClientSession) -> str:
        result = await session.call_tool("web_search", {"query": query, "max_results": 3})
        parts = [part.text for part in result.content if isinstance(part, TextContent)]
        text = "\n".join(parts)
        if result.is_error:
            raise RuntimeError(text)
        return text

    return _ask_server(url, secret, ask)


def _ask_server(url: str, secret: str, ask):
    """Raises the real error, not anyio's "1 sub-exception" group around it."""
    try:
        return asyncio.run(_with_session(url, secret, ask))
    except BaseExceptionGroup as group:
        raise first_cause(group) from group


async def _with_session(url: str, secret: str, ask):
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    http_client = httpx2.AsyncClient(
        headers=headers, timeout=httpx2.Timeout(SEARCH_TIMEOUT_SECONDS), trust_env=False
    )
    async with (
        http_client,
        streamable_http_client(url, http_client=http_client) as streams,
        ClientSession(*streams[:2]) as session,
    ):
        await session.initialize()
        return await ask(session)
