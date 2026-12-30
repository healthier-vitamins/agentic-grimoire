import httpx

from tests.conftest import (
    NEXUS_SECRET,
    FakeSearch,
    fake_page,
    free_port,
    mcp_session,
    serving,
    text_of,
)
from tether.nexus_server import NexusConfig, build_nexus_app


def _config(port, hub_address="127.0.0.1", capabilities=frozenset({"web_search"})):
    return NexusConfig("127.0.0.1", port, hub_address, NEXUS_SECRET, capabilities)


async def test_wrong_secret_gets_401():
    port = free_port()
    app = build_nexus_app(_config(port), FakeSearch(), fake_page)
    async with serving(app, port), httpx.AsyncClient() as client:
        response = await client.post(
            f"http://127.0.0.1:{port}/mcp", headers={"Authorization": "Bearer nope"}
        )
    assert response.status_code == 401


async def test_another_address_gets_403():
    port = free_port()
    async with (
        serving(
            build_nexus_app(_config(port, hub_address="100.64.0.1"), FakeSearch(), fake_page), port
        ),
        httpx.AsyncClient() as client,
    ):
        response = await client.post(
            f"http://127.0.0.1:{port}/mcp", headers={"Authorization": f"Bearer {NEXUS_SECRET}"}
        )
    assert response.status_code == 403


async def test_tool_switched_off_locally_is_not_served():
    port, search = free_port(), FakeSearch()
    async with serving(
        build_nexus_app(_config(port, capabilities=frozenset()), search, fake_page), port
    ):
        headers = {"Authorization": f"Bearer {NEXUS_SECRET}"}
        async with mcp_session(f"http://127.0.0.1:{port}/mcp", headers) as session:
            assert (await session.list_tools()).tools == []
            result = await session.call_tool("web_search", {"query": "q"})
    assert result.is_error and "web_search" in text_of(result)
    assert search.queries == []
