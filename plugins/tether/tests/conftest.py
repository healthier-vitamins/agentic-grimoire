import asyncio
import socket
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx2
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tether.access import AccessVerifier
from tether.hub import HubConfig, build_app
from tether.nexus_server import NexusConfig, build_nexus_app

TEAM_DOMAIN = "team.cloudflareaccess.com"
OWNER = "owner@example.com"
MCP_AUD = "mcp-aud"
AGENT_AUD = "agent-aud"
NEXUS_TOKEN = "nexus-client.access"
PHONE_TOKEN = "phone-client.access"
NEXUS_SECRET = "test-secret"


class FakeSigningKeys:
    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        return type("Key", (), {"key": self.public_key})()


@dataclass
class Access:
    """Mints Access tokens the way Cloudflare would, signed by a test key."""

    private_key: rsa.RSAPrivateKey
    verifier: AccessVerifier

    def token(self, audience: str, signer=None, expires_in: int = 300, **claims) -> str:
        payload = {
            "aud": [audience],
            "iss": f"https://{TEAM_DOMAIN}",
            "exp": int(time.time()) + expires_in,
            **claims,
        }
        return jwt.encode(payload, signer or self.private_key, algorithm="RS256")

    def owner_headers(self) -> dict[str, str]:
        return {"Cf-Access-Jwt-Assertion": self.token(MCP_AUD, email=OWNER)}

    def device_headers(self, service_token: str) -> dict[str, str]:
        return {"Cf-Access-Jwt-Assertion": self.token(AGENT_AUD, common_name=service_token)}


@pytest.fixture
def access() -> Access:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return Access(
        private_key, AccessVerifier(TEAM_DOMAIN, FakeSigningKeys(private_key.public_key()))
    )


def write_devices(path: Path, *, phone_may_call: list[str], include_phone: bool = True) -> None:
    text = f'[nexus]\nservice_token = "{NEXUS_TOKEN}"\noffers = ["web_search", "read_page"]\n'
    if include_phone:
        text += (
            f'[phone]\nservice_token = "{PHONE_TOKEN}"\nmay_call = {phone_may_call!r}\n'.replace(
                "'", '"'
            )
        )
    path.write_text(text)


FAILING_QUERY = "make searxng fail"
SLOW_QUERY = "take a second"


@dataclass
class FakeSearch:
    queries: list[str] = field(default_factory=list)

    async def __call__(self, query: str, max_results: int) -> str:
        self.queries.append(query)
        if query == FAILING_QUERY:
            raise RuntimeError("SearXNG answered 400")
        if query == SLOW_QUERY:
            await asyncio.sleep(1)
        return f"1. Result for {query}"


async def fake_page(url: str) -> str:
    return f"Text of {url}"


@asynccontextmanager
async def serving(app, port: int) -> AsyncIterator[None]:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    yield
    server.should_exit = True
    await task


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@dataclass
class Stack:
    hub_url: str
    search: FakeSearch
    config: HubConfig


@pytest.fixture
async def stack(tmp_path, access) -> AsyncIterator[Stack]:
    """The hub and a nexus server on localhost, nexus with web_search switched on."""
    devices_path = tmp_path / "devices.toml"
    write_devices(devices_path, phone_may_call=["nexus.web_search"])
    nexus_port, hub_port = free_port(), free_port()
    search = FakeSearch()
    nexus_config = NexusConfig(
        "127.0.0.1", nexus_port, "127.0.0.1", NEXUS_SECRET, frozenset({"web_search", "read_page"})
    )
    hub_config = HubConfig(
        TEAM_DOMAIN,
        OWNER,
        MCP_AUD,
        AGENT_AUD,
        devices_path,
        tmp_path,
        f"http://127.0.0.1:{nexus_port}/mcp",
        NEXUS_SECRET,
    )
    async with (
        serving(build_nexus_app(nexus_config, search, fake_page), nexus_port),
        serving(build_app(hub_config, access.verifier), hub_port),
    ):
        yield Stack(f"http://127.0.0.1:{hub_port}", search, hub_config)


@asynccontextmanager
async def mcp_session(url: str, headers: dict[str, str]) -> AsyncIterator[ClientSession]:
    http_client = httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30))
    async with (
        http_client,
        streamable_http_client(url, http_client=http_client) as streams,
        ClientSession(*streams[:2]) as session,
    ):
        await session.initialize()
        yield session


def text_of(result) -> str:
    return "\n".join(part.text for part in result.content)
