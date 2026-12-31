import asyncio
import json
import logging
import threading
from dataclasses import replace

import anyio
import httpx
import jwt
import pytest
from mcp.server.streamable_http import StreamableHTTPServerTransport

from tests.conftest import (
    FAILING_QUERY,
    NEXUS_TOKEN,
    OWNER,
    PHONE_TOKEN,
    SLOW_QUERY,
    free_port,
    mcp_session,
    serving,
    text_of,
    write_devices,
)
from tether import nexus_client, nexus_server
from tether.hub import Hub, build_app

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}


async def test_stranger_gets_401_on_every_path(stack, access):
    stranger = {"Cf-Access-Jwt-Assertion": access.token("mcp-aud", email="someone@else.com")}
    unknown_device = access.device_headers("nobody.access")
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        assert (await client.post("/mcp")).status_code == 401
        assert (await client.post("/agent/mcp")).status_code == 401
        assert (await client.get("/")).status_code == 401
        assert (await client.post("/mcp", headers=stranger)).status_code == 401
        assert (await client.post("/agent/mcp", headers=unknown_device)).status_code == 401


async def test_a_sign_in_that_cannot_be_checked_gets_503_not_401(stack, access, monkeypatch):
    class UnreachableKeys:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("Fail to fetch data from the url")

    monkeypatch.setattr(access.verifier, "signing_keys", UnreachableKeys())
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        assert (await client.post("/mcp", headers=access.owner_headers())).status_code == 503
        assert (await client.post("/mcp")).status_code == 401


async def test_owner_searches_through_nexus_and_one_line_is_logged(stack, access):
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        assert [tool.name for tool in (await session.list_tools()).tools] == [
            "web_search",
            "read_page",
        ]
        result = await session.call_tool("web_search", {"query": "kopi near me"})
    assert text_of(result) == "1. Result for kopi near me"
    logged = [
        json.loads(line)
        for line in (stack.config.data_dir / "calls.jsonl").read_text().splitlines()
    ]
    assert len(logged) == 1
    assert (logged[0]["caller"], logged[0]["device"], logged[0]["outcome"]) == (
        OWNER,
        "nexus",
        "ok",
    )


async def test_owner_reads_a_page_through_nexus(stack, access):
    page = "https://example.com/kopi"
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        assert text_of(await session.call_tool("read_page", {"url": page})) == f"Text of {page}"
        refused = await session.call_tool("read_page", {"url": "file:///etc/passwd"})
    assert refused.is_error
    logged = (stack.config.data_dir / "calls.jsonl").read_text().splitlines()
    assert [json.loads(line)["tool"] for line in logged] == ["read_page"]


async def test_device_runs_only_what_its_may_call_lists(stack, access):
    async with mcp_session(
        f"{stack.hub_url}/agent/mcp", access.device_headers(PHONE_TOKEN)
    ) as session:
        assert [tool.name for tool in (await session.list_tools()).tools] == ["web_search"]
        assert text_of(await session.call_tool("web_search", {"query": "q"})) == "1. Result for q"

    async with mcp_session(
        f"{stack.hub_url}/agent/mcp", access.device_headers(NEXUS_TOKEN)
    ) as session:
        assert (await session.list_tools()).tools == [], "nexus has no may_call entries"
        refused = await session.call_tool("web_search", {"query": "q"})
    assert text_of(refused) == "nexus may not call web_search."
    assert stack.search.queries == ["q"], "the refused call never reached nexus"
    logged = (stack.config.data_dir / "calls.jsonl").read_text().splitlines()
    assert [json.loads(line)["caller"] for line in logged] == ["phone", "nexus"]


async def test_removing_a_device_from_devices_toml_cuts_it_off(stack, access):
    write_devices(stack.config.devices_path, phone_may_call=[], include_phone=False)
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        response = await client.post("/agent/mcp", headers=access.device_headers(PHONE_TOKEN))
    assert response.status_code == 401


async def test_stopped_nexus_answers_offline(tmp_path, access):
    from tests.conftest import AGENT_AUD, MCP_AUD, TEAM_DOMAIN, free_port, serving
    from tether.hub import HubConfig, build_app

    devices_path = tmp_path / "devices.toml"
    write_devices(devices_path, phone_may_call=[])
    hub_port = free_port()
    config = HubConfig(
        TEAM_DOMAIN,
        OWNER,
        MCP_AUD,
        AGENT_AUD,
        devices_path,
        tmp_path,
        f"http://127.0.0.1:{free_port()}/mcp",
        "s",
    )
    async with (
        serving(build_app(config, access.verifier), hub_port),
        mcp_session(f"http://127.0.0.1:{hub_port}/mcp", access.owner_headers()) as session,
    ):
        result = await session.call_tool("web_search", {"query": "q"})
    assert text_of(result) == "nexus is offline."
    assert json.loads((tmp_path / "calls.jsonl").read_text())["outcome"] == "offline"


@pytest.mark.parametrize("path", ["/mcp", "/agent/mcp"])
async def test_valid_token_for_the_other_path_is_refused(stack, access, path):
    wrong = access.device_headers(PHONE_TOKEN) if path == "/mcp" else access.owner_headers()
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        assert (await client.post(path, headers=wrong)).status_code == 401


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": ""},
        {"query": "   "},
        {"query": "q", "max_results": -1},
        {"query": "q", "max_results": 11},
    ],
)
async def test_bad_search_input_is_an_error_and_never_reaches_nexus(stack, access, arguments):
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        result = await session.call_tool("web_search", arguments)
    assert result.is_error
    assert stack.search.queries == []


async def test_a_failing_search_on_nexus_is_an_error_and_logged_as_one(stack, access):
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        result = await session.call_tool("web_search", {"query": FAILING_QUERY})
    assert result.is_error
    assert "nexus error" in text_of(result)
    logged = json.loads((stack.config.data_dir / "calls.jsonl").read_text())
    assert logged["outcome"] == "error"


async def test_a_slow_search_outlives_the_silence_limit_and_tells_the_caller(
    stack, access, monkeypatch
):
    monkeypatch.setattr(nexus_server, "PING_SECONDS", 0.1)
    monkeypatch.setattr(nexus_client, "SILENCE_LIMIT_SECONDS", 0.6)
    messages = []

    async def on_ping(progress, total, message):
        messages.append(message)

    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        result = await session.call_tool(
            "web_search", {"query": SLOW_QUERY}, progress_callback=on_ping
        )
    assert text_of(result) == f"1. Result for {SLOW_QUERY}"
    assert messages[0] == "Still working: 0 s so far, at most 240 s more."


async def test_a_stuck_search_is_stopped_at_the_limit(stack, access, monkeypatch):
    monkeypatch.setattr(nexus_server, "PING_SECONDS", 0.1)
    monkeypatch.setattr(nexus_server, "SEARCH_LIMIT_SECONDS", 0.3)
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        result = await session.call_tool("web_search", {"query": SLOW_QUERY})
    assert result.is_error
    assert "it was stuck, so nexus stopped it" in text_of(result)
    logged = json.loads((stack.config.data_dir / "calls.jsonl").read_text())
    assert logged["outcome"] == "error"


async def test_a_silent_nexus_is_given_up_on(stack, access, monkeypatch):
    monkeypatch.setattr(nexus_server, "PING_SECONDS", 60)
    monkeypatch.setattr(nexus_client, "SILENCE_LIMIT_SECONDS", 0.5)
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        result = await session.call_tool("web_search", {"query": SLOW_QUERY})
    assert result.is_error
    assert "nexus went silent for 0.5 s before web_search finished" in text_of(result)
    logged = json.loads((stack.config.data_dir / "calls.jsonl").read_text())
    assert logged["outcome"] == "stopped"


async def test_a_nexus_that_breaks_off_the_call_is_reported_with_the_reason(stack, access):
    hub_port = free_port()
    config = replace(stack.config, nexus_secret="not the one nexus knows")
    async with (
        serving(build_app(config, access.verifier), hub_port),
        mcp_session(f"http://127.0.0.1:{hub_port}/mcp", access.owner_headers()) as session,
    ):
        result = await session.call_tool("web_search", {"query": "q"})
    assert result.is_error
    assert "nexus broke off the call (Server returned an error response)" in text_of(result)


async def test_a_search_the_caller_cancels_is_logged_as_cancelled(stack, access):
    log = stack.config.data_dir / "calls.jsonl"
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        with anyio.move_on_after(0.3):
            await session.call_tool("web_search", {"query": SLOW_QUERY})
        for _ in range(100):  # the hub hears of the cancel a moment after the caller gives up
            if log.is_file():
                break
            await asyncio.sleep(0.01)
    assert [json.loads(line)["outcome"] for line in log.read_text().splitlines()] == ["cancelled"]


async def test_control_characters_in_a_query_never_reach_nexus(stack, access):
    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        cleaned = await session.call_tool("web_search", {"query": "kopi\x00near\x07 me\n\x1b"})
        empty = await session.call_tool("web_search", {"query": "\x00\x01"})
    assert text_of(cleaned) == "1. Result for kopi near me"
    assert empty.is_error
    assert stack.search.queries == ["kopi near me"]


async def test_only_this_computer_may_ask_the_hub_to_try_nexus(stack):
    secret = {"Authorization": f"Bearer {stack.config.nexus_secret}"}
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        assert (await client.get("/nexus-check", headers=secret)).status_code == 200
        assert (await client.get("/nexus-check")).status_code == 401
        wrong = {"Authorization": "Bearer guess"}
        assert (await client.get("/nexus-check", headers=wrong)).status_code == 401
        public = secret | {"Host": "hub.example.com"}
        assert (await client.get("/nexus-check", headers=public)).status_code == 401


@pytest.mark.parametrize("token", [b"\xff\xfe", b"a.\xff.c", b"not a token"])
async def test_a_token_header_of_bad_bytes_gets_401(stack, token):
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        for path in ("/mcp", "/agent/mcp"):
            headers = [(b"Cf-Access-Jwt-Assertion", token)]
            assert (await client.post(path, headers=headers)).status_code == 401


def test_the_owner_email_is_matched_whatever_its_case(stack, access):
    token = access.token("mcp-aud", email="Owner@Example.com").encode()

    admitted = Hub(stack.config).admit(
        "/mcp", [(b"cf-access-jwt-assertion", token)], access.verifier
    )

    assert admitted == "owner"


async def test_fetching_a_key_does_not_hold_up_other_callers(stack, access, monkeypatch):
    keys = access.verifier.signing_keys
    fetch = keys.get_signing_key_from_jwt
    answered = threading.Event()
    was_answered_meanwhile = []

    def slow_fetch(token):
        was_answered_meanwhile.append(answered.wait(2))
        return fetch(token)

    monkeypatch.setattr(keys, "get_signing_key_from_jwt", slow_fetch)
    async with httpx.AsyncClient(base_url=stack.hub_url) as client:
        slow = asyncio.create_task(client.post("/mcp", headers=access.owner_headers()))
        await asyncio.sleep(0.1)
        assert (await client.post("/mcp")).status_code == 401
        answered.set()
        await slow

    assert was_answered_meanwhile == [True]


async def test_the_secret_for_nexus_never_goes_through_a_proxy(stack, monkeypatch):
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{free_port()}")  # nothing listens there

    async def ignore(progress: float, total: float | None, message: str | None) -> None:
        pass

    reply = await nexus_client.call_nexus(
        stack.config.nexus_url, stack.config.nexus_secret, "web_search", {"query": "q"}, ignore
    )

    assert reply == "1. Result for q"


async def test_nexus_logs_no_query_text(stack, access, caplog):
    caplog.set_level("INFO")

    async with mcp_session(f"{stack.hub_url}/mcp", access.owner_headers()) as session:
        await session.call_tool("web_search", {"query": "kopi near me"})

    logged = [record.getMessage() for record in caplog.records if record.name.startswith("tether")]
    assert "web_search" in logged and not any("kopi" in message for message in logged)


async def test_a_client_that_leaves_during_its_last_message_leaves_no_traceback(
    stack, access, monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(logging.getLogger("uvicorn"), "propagate", True)
    check_headers = StreamableHTTPServerTransport._validate_request_headers

    async def close_after_the_check(transport, request, send) -> bool:
        is_valid = await check_headers(transport, request, send)
        await transport.terminate()  # as when the DELETE lands between the check and the hand-over
        return is_valid

    headers = access.owner_headers() | {"Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(headers=headers) as client:
        opened = await client.post(f"{stack.hub_url}/mcp", json=INITIALIZE)
        client.headers["mcp-session-id"] = opened.headers["mcp-session-id"]
        monkeypatch.setattr(
            StreamableHTTPServerTransport, "_validate_request_headers", close_after_the_check
        )
        cancel: dict[str, object] = {"jsonrpc": "2.0", "method": "notifications/cancelled"}
        cancel["params"] = {"requestId": 1}
        answer = await client.post(f"{stack.hub_url}/mcp", json=cancel)

    assert answer.status_code == 202
    assert "a client closed its session" in caplog.text
    assert "Traceback" not in caplog.text, caplog.text
