"""The hub behind `tailscale serve`: only the owner's login, on this machine's own name."""

from collections.abc import AsyncIterator

import httpx2
import pytest

from tether.hub import HubConfig, build_app
from tether.nexus_server import NexusConfig, build_nexus_app

from .conftest import (
    NEXUS_SECRET,
    OWNER,
    FakeSearch,
    fake_page,
    free_port,
    mcp_session,
    serving,
    text_of,
    write_devices,
)

HOST = "box.tail1234.ts.net:8099"
OWN_HEADERS = {"Host": HOST, "Tailscale-User-Login": OWNER}


@pytest.fixture
async def hub_url(tmp_path) -> AsyncIterator[str]:
    devices_path = tmp_path / "devices.toml"
    write_devices(devices_path, phone_may_call=[], include_phone=False)
    nexus_port, hub_port = free_port(), free_port()
    nexus_config = NexusConfig(
        "127.0.0.1", nexus_port, "127.0.0.1", NEXUS_SECRET, frozenset({"web_search"})
    )
    hub_config = HubConfig(
        team_domain="",
        owner_email=OWNER,
        mcp_audience="",
        agent_audience="",
        devices_path=devices_path,
        data_dir=tmp_path,
        nexus_url=f"http://127.0.0.1:{nexus_port}/mcp",
        nexus_secret=NEXUS_SECRET,
        tailscale_host=HOST,
    )
    async with (
        serving(build_nexus_app(nexus_config, FakeSearch(), fake_page), nexus_port),
        serving(build_app(hub_config), hub_port),
    ):
        yield f"http://127.0.0.1:{hub_port}"


async def test_owner_searches(hub_url):
    async with mcp_session(f"{hub_url}/mcp", OWN_HEADERS) as session:
        result = await session.call_tool("web_search", {"query": "kopi"})

    assert text_of(result) == "1. Result for kopi"


async def test_the_login_is_matched_whatever_its_case(hub_url):
    headers = OWN_HEADERS | {"Tailscale-User-Login": OWNER.upper()}

    async with mcp_session(f"{hub_url}/mcp", headers) as session:
        assert [tool.name for tool in (await session.list_tools()).tools] == [
            "web_search",
            "read_page",
        ]


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param([("Host", HOST)], id="no login, as from a tagged device"),
        pytest.param(
            [("Host", HOST), ("Tailscale-User-Login", "someone@example.com")], id="wrong login"
        ),
        pytest.param(
            [("Host", "attacker.example.com:8099"), ("Tailscale-User-Login", OWNER)],
            id="a rebinding page's Host",
        ),
        pytest.param(
            [("Host", "127.0.0.1:8099"), ("Tailscale-User-Login", OWNER)], id="local Host"
        ),
        pytest.param(
            [
                ("Host", HOST),
                ("Tailscale-User-Login", OWNER),
                ("Tailscale-User-Login", "someone@example.com"),
            ],
            id="two logins",
        ),
        pytest.param([("Cf-Access-Jwt-Assertion", "x"), ("Host", HOST)], id="a Cloudflare token"),
        *(
            pytest.param([("Host", HOST), ("Tailscale-User-Login", login)], id=case)
            for case, login in [
                ("unknown charset", b"=?nope?q?owner?="),
                ("broken base64", b"=?utf-8?b?a?="),
                ("not UTF-8", b"=?utf-8?q?=FF?="),
            ]
        ),
    ],
)
async def test_everyone_else_gets_401(hub_url, headers):
    async with httpx2.AsyncClient(base_url=hub_url) as client:
        response = await client.post("/mcp", headers=headers, json={})

    assert response.status_code == 401


async def test_there_is_no_agent_path(hub_url):
    async with httpx2.AsyncClient(base_url=hub_url) as client:
        response = await client.post("/agent/mcp", headers=OWN_HEADERS, json={})

    assert response.status_code == 401


def test_tailscale_mode_needs_no_cloudflare_variables(monkeypatch):
    for name in ("TETHER_TEAM_DOMAIN", "TETHER_MCP_AUD", "TETHER_AGENT_AUD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TETHER_TAILSCALE_HOST", HOST)
    monkeypatch.setenv("TETHER_OWNER_EMAIL", OWNER)
    monkeypatch.setenv("TETHER_NEXUS_URL", "http://127.0.0.1:8765/mcp")
    monkeypatch.setenv("TETHER_NEXUS_SECRET", NEXUS_SECRET)

    assert HubConfig.from_env().tailscale_host == HOST


def test_cloudflare_mode_still_needs_its_variables(monkeypatch):
    monkeypatch.delenv("TETHER_TAILSCALE_HOST", raising=False)
    monkeypatch.delenv("TETHER_TEAM_DOMAIN", raising=False)

    with pytest.raises(KeyError):
        HubConfig.from_env()
