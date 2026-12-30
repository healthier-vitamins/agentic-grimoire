"""`tether off` on a made-up computer: what it closes, what it keeps, and the way back."""

import json

import pytest

from tether import setup_flow
from tether.host import is_active, is_listening
from tether.install import SetupError

from .machine import tailnet_status
from .test_setup import (  # noqa: F401 - cloud, machine and machines are fixtures
    CLOUDFLARE,
    TAILSCALE,
    THEIRS,
    _serve_config,
    cloud,
    machine,
    machines,
)

KEPT = ("nexus.env", "hub.env", "devices.toml")


@pytest.fixture
def no_questions(monkeypatch):
    def no_answer(*arguments, **options):
        raise SetupError("setup asked a question")

    monkeypatch.setattr(setup_flow, "ask", no_answer)


def _ports_in_use(box) -> list[str]:
    return [name for name, port in box.ports.items() if is_listening("127.0.0.1", port)]


def test_off_closes_the_tailnet_door_and_setup_opens_it_again(machine, capsys):  # noqa: F811
    (machine.state / "serve.json").write_text(
        json.dumps({"TCP": {"443": {"HTTPS": True}}, "Web": {"localhost:443": THEIRS}})
    )
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out
    kept = {name: (machine.config / name).read_text() for name in KEPT}

    assert machine.off() == 0, capsys.readouterr().out

    assert _ports_in_use(machine) == []
    assert _serve_config(machine) == {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {"localhost:443": THEIRS},
    }
    assert kept == {name: (machine.config / name).read_text() for name in KEPT}
    assert machine.doctor() == 1
    assert "switched off" in capsys.readouterr().out

    assert machine.setup() == 0, capsys.readouterr().out
    assert machine.doctor() == 0, capsys.readouterr().out


def test_cloudflare_comes_back_without_the_token(machine, cloud, no_questions, capsys):  # noqa: F811
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out
    requests = len(cloud.requests)

    assert machine.off() == 0

    assert "stay in your account" in capsys.readouterr().out
    assert len(cloud.requests) == requests
    stops = [call.split()[-1] for call in machine.calls("systemctl --user disable")]
    assert stops == ["tether-cloudflared.service", "tether-hub.service", "tether-nexus.service"]
    assert _ports_in_use(machine) == []

    assert machine.setup(transport=cloud.transport) == 0, capsys.readouterr().out
    assert is_active("tether-cloudflared.service")
    assert machine.doctor(transport=cloud.transport) == 0, capsys.readouterr().out


def test_off_twice_changes_nothing_more(machine, capsys):  # noqa: F811
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out
    assert machine.off() == 0
    files, changes = machine.files(), machine.changes()

    assert machine.off() == 0

    assert machine.files() == files and machine.changes() == changes


def test_off_without_a_setup_of_ours_touches_nothing(machine, capsys):  # noqa: F811
    assert machine.off() == 1
    said = capsys.readouterr().out
    assert "has not been set up" in said and "still be running" not in said
    unit = machine.home / ".config/systemd/user/tether-nexus.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nExecStart=/bin/true\n")

    assert machine.off() == 1

    assert "setup did not make" in capsys.readouterr().out
    assert unit.is_file() and machine.changes() == []


def test_off_stops_the_services_while_tailscale_is_signed_out(machine, capsys):  # noqa: F811
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out
    machine.set_tailnet(tailnet_status("127.0.0.1") | {"BackendState": "NeedsLogin"})

    assert machine.off() == 0

    assert "may still forward here" in capsys.readouterr().out
    assert not is_active("tether-hub.service") and not is_active("tether-nexus.service")
    machine.set_tailnet(tailnet_status("127.0.0.1"))
    assert machine.off() == 0
    assert _serve_config(machine)["TCP"] == {}


def test_off_after_a_rename_closes_the_port(machine, capsys):  # noqa: F811
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out
    machine.set_tailnet(tailnet_status("127.0.0.1", dns_name="127.0.0.1"))

    assert machine.off() == 0, capsys.readouterr().out

    assert _serve_config(machine)["TCP"] == {}
