"""Reading `tailscale status` and `tailscale serve status`, from hand-written answers."""

import json

import pytest

from tether import tailscale
from tether.install import SetupError

NAME = "box.tail1234.ts.net"
TARGET = "http://127.0.0.1:8098"
PROXY = {"Handlers": {"/": {"Proxy": TARGET}}}
PLAIN = {"TCP": {"8099": {"HTTP": True}}, "Web": {f"{NAME}:8099": PROXY}}
ELSE = tailscale.SOMETHING_ELSE


def _answering(monkeypatch, status: dict) -> None:
    monkeypatch.setattr(tailscale, "run_command", lambda command: (0, json.dumps(status)))


@pytest.mark.parametrize(
    ("status", "found"),
    [
        pytest.param({}, ("", False), id="free"),
        pytest.param(PLAIN, (TARGET, True), id="plain proxy"),
        pytest.param(PLAIN | {"AllowFunnel": {f"{NAME}:8099": True}}, (ELSE, True), id="funnel"),
        pytest.param(
            {"TCP": {"8099": {"TCPForward": "127.0.0.1:9"}}}, (ELSE, False), id="TCP forward"
        ),
        pytest.param({"Foreground": {"session": PLAIN}}, (TARGET, True), id="foreground"),
        pytest.param(
            PLAIN | {"Web": {"old.tail1234.ts.net:8099": PROXY}}, (TARGET, False), id="renamed"
        ),
        pytest.param(
            PLAIN | {"Web": {"old.tail1234.ts.net:8099": PROXY, f"{NAME}:8099": PROXY}},
            (TARGET, True),
            id="renamed and repaired",
        ),
    ],
)
def test_serve_target(monkeypatch, status, found):
    _answering(monkeypatch, status)

    assert tailscale.serve_target(8099, NAME) == found


def test_a_computer_with_no_ipv4_address_is_told_so(monkeypatch):
    own = {"DNSName": f"{NAME}.", "UserID": 7, "TailscaleIPs": ["fd7a::1"]}
    _answering(monkeypatch, {"BackendState": "Running", "Self": own})

    with pytest.raises(SetupError, match="no IPv4 address"):
        tailscale.read_tailnet()
