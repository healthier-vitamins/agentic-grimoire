"""`tether setup` and `doctor` on a made-up computer: real servers, fake system programs."""

import contextlib
import http.server
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from tether import answers, doctor, probes, setup_flow
from tether.doctor import service_fingerprint
from tether.host import is_active, is_holding, is_listening
from tether.install import Install, SetupError

from .conftest import free_port
from .fake_cloudflare import ACCOUNT, HOSTNAME, TOKEN, TUNNEL_TOKEN, ZONE, FakeCloudflare
from .machine import SEARCH_RESULT, Machine, tailnet_status

TAILSCALE = ("--mode", "tailscale")
CLOUDFLARE = ("--mode", "cloudflare", "--hostname", HOSTNAME, "--email", "owner@example.com")
PAIRING = "tether-pair:127.0.0.2:8765:" + "s" * 32
TETHER = str(Path(sys.executable).with_name("tether"))


@pytest.fixture
def machines(tmp_path, monkeypatch):
    """Makes machines and stops whatever they started."""
    made = []

    def make(name: str = "box", address: str = "127.0.0.1") -> Machine:
        machine = Machine(tmp_path / name, monkeypatch, address)
        made.append(machine)
        return machine

    yield make
    for machine in made:
        machine.stop_everything()


@pytest.fixture
def machine(machines) -> Machine:
    return machines()


@pytest.fixture
def cloud(monkeypatch) -> FakeCloudflare:
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    return FakeCloudflare()


def test_tailscale_setup_serves_a_client_and_a_rerun_changes_nothing(machine, capsys):
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out

    url = f"http://localhost:{machine.ports['SERVE']}/mcp"
    assert f"claude mcp add --scope user --transport http tether {url}" in capsys.readouterr().out
    assert SEARCH_RESULT in probes.web_search(url, "kopi")
    for name in ("nexus.env", "hub.env", "devices.toml", "setup.json"):
        assert (machine.config / name).stat().st_mode & 0o777 == 0o600, name
    assert "TETHER_NEXUS_BIND=127.0.0.1" in (machine.config / "nexus.env").read_text()
    files, changes = machine.files(), machine.changes()

    assert machine.setup() == 0, capsys.readouterr().out

    assert machine.files() == files
    assert machine.changes() == changes
    assert machine.doctor() == 0, capsys.readouterr().out


@pytest.mark.parametrize("is_on_path", [False, True])
def test_setup_says_when_the_tether_command_is_not_on_path(
    machine, monkeypatch, capsys, is_on_path
):
    tool_bin = machine.state / "toolbin"
    activate = machine.activate

    def activate_with_tool_bin():
        activate()
        if is_on_path:
            monkeypatch.setenv("PATH", f"{os.environ['PATH']}{os.pathsep}{tool_bin}/")

    monkeypatch.setattr(machine, "activate", activate_with_tool_bin)

    assert machine.setup(*TAILSCALE, "--plan") == 0, capsys.readouterr().out

    output = capsys.readouterr().out
    assert (f"todo  PATH: {tool_bin}" in output) is not is_on_path
    assert ("uv tool update-shell" in output) is not is_on_path


@pytest.mark.parametrize(
    "flags",
    [
        TAILSCALE,
        CLOUDFLARE,
        ("--mode", "split-home", "--server", "myserver"),
        ("--mode", "split-server", "--hostname", HOSTNAME, "--email", "owner@example.com")
        + ("--pairing", PAIRING),
    ],
    ids=["tailscale", "cloudflare", "split-home", "split-server"],
)
def test_plan_changes_nothing(machine, cloud, capsys, flags):
    (machine.state / "peers.json").write_text('{"myserver": "127.0.0.1"}')
    before = machine.files()

    code = machine.setup(*flags, "--plan", transport=cloud.transport)
    output = capsys.readouterr().out

    assert code == 0, output
    assert "would" in output and "Nothing was changed." in output
    assert machine.files() == before
    assert not machine.config.exists()
    assert machine.changes() == []
    assert cloud.requests == []
    assert not (machine.state / "serve.json").exists()


def test_cloudflare_setup_calls_the_api_as_documented(machine, cloud, capsys):
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out
    output = capsys.readouterr().out

    account = f"/accounts/{ACCOUNT}"
    assert cloud.writes() == [
        ("POST", f"{account}/cfd_tunnel"),
        ("POST", f"{account}/access/policies"),
        ("POST", f"{account}/access/apps"),
        ("PUT", f"{account}/cfd_tunnel/tunnel1/configurations"),
        ("POST", f"/zones/{ZONE}/dns_records"),
    ]
    assert cloud.tunnels == [
        {"id": "tunnel1", "name": f"tether {HOSTNAME}", "config_src": "cloudflare"}
    ]
    assert cloud.policies[0]["include"] == [{"email": {"email": "owner@example.com"}}]
    assert cloud.policies[0]["decision"] == "allow"
    app = cloud.apps[0]
    assert app["type"] == "self_hosted"
    assert app["destinations"] == [{"type": "public", "uri": f"{HOSTNAME}/mcp"}]
    assert app["policies"] == [{"id": "policies1", "precedence": 1}]
    assert app["oauth_configuration"] == {
        "enabled": True,
        "dynamic_client_registration": {
            "enabled": True,
            "allow_any_on_localhost": True,
            "allow_any_on_loopback": True,
            "allowed_uris": [
                "https://claude.ai/api/mcp/auth_callback",
                "https://claude.com/api/mcp/auth_callback",
            ],
        },
    }
    assert cloud.ingress == [
        {
            "hostname": HOSTNAME,
            "path": "^/mcp(/|$)",
            "service": f"http://127.0.0.1:{machine.ports['HUB']}",
        },
        {"service": "http_status:404"},
    ]
    record = cloud.records[0]
    assert (record["type"], record["proxied"]) == ("CNAME", True)
    assert record["content"] == "tunnel1.cfargotunnel.com"
    hub_settings = (machine.config / "hub.env").read_text()
    assert "TETHER_MCP_AUD=aud1\n" in hub_settings
    assert "TETHER_TEAM_DOMAIN=team.cloudflareaccess.com\n" in hub_settings

    token_path = machine.config / "cloudflared.token"
    assert token_path.read_text() == TUNNEL_TOKEN + "\n"
    assert token_path.stat().st_mode & 0o777 == 0o600
    started = machine.state / "cloudflared.json"  # the fake writes it once it is up
    assert probes.wait_until(lambda: started.is_file() and started.read_text().endswith("]"), 10)
    cloudflared = json.loads(started.read_text())
    assert cloudflared[-2:] == ["--token-file", str(token_path)]
    everything_written = b"".join(
        path.read_bytes() for path in machine.root.rglob("*") if path.is_file()
    )
    assert TOKEN.encode() not in everything_written
    assert TOKEN not in output and TUNNEL_TOKEN not in output


def test_cloudflare_rerun_makes_no_duplicates(machine, cloud, monkeypatch, capsys):
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out
    files, changes, writes = machine.files(), machine.changes(), cloud.writes()

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    assert machine.setup(transport=cloud.transport) == 0, capsys.readouterr().out
    assert cloud.writes() == writes

    cloud.requests.clear()
    assert machine.setup(transport=cloud.transport) == 0, capsys.readouterr().out

    assert cloud.requests == []  # without a token it asks Cloudflare nothing
    assert machine.files() == files
    assert machine.changes() == changes
    assert machine.doctor(cloud.transport) == 0, capsys.readouterr().out


@pytest.mark.parametrize(
    "failing_call",
    [
        "GET /zones",
        "GET .*/access/organizations",
        "GET .*/dns_records",
        "GET .*/access/apps",
        "GET .*/cfd_tunnel",
        "POST .*/cfd_tunnel",
        "GET .*/access/policies",
        "POST .*/access/policies",
        "POST .*/access/apps",
        "GET .*/configurations",
        "PUT .*/configurations",
        "POST .*/dns_records",
        "GET .*/token",
    ],
)
def test_a_cloudflare_failure_half_way_is_finished_by_a_rerun(
    machine, cloud, monkeypatch, capsys, failing_call
):
    cloud.fail_once = failing_call
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 1
    stopped = capsys.readouterr().out
    assert "something broke" in stopped and TOKEN not in stopped
    assert not is_active("tether-cloudflared.service")  # the public name leads nowhere yet

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out

    made = [cloud.tunnels, cloud.policies, cloud.apps, cloud.records]
    assert [len(items) for items in made] == [1, 1, 1, 1]


@pytest.mark.parametrize(
    "existing",
    [
        {"records": [{"id": "r", "type": "A", "name": HOSTNAME, "content": "203.0.113.5"}]},
        {"records": [{"id": "r", "type": "CNAME", "name": HOSTNAME, "content": "x.example.net"}]},
        {"apps": [{"id": "a", "name": "their app", "domain": f"{HOSTNAME}/mcp", "aud": "x"}]},
    ],
    ids=["A record", "CNAME", "Access app"],
)
def test_a_name_setup_did_not_make_is_refused_before_any_write(machine, cloud, capsys, existing):
    for name, items in existing.items():
        setattr(cloud, name, items)

    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 1

    assert "setup did not make" in capsys.readouterr().out
    assert cloud.writes() == []


@pytest.mark.parametrize("token", ["wrong-token-value", "two words\nand a line"])
def test_a_bad_token_is_refused_without_being_shown(machine, cloud, monkeypatch, capsys, token):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", token)

    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 1

    output = capsys.readouterr().out
    assert token not in output and "words" not in output
    assert "token" in output


def test_two_computers_pair(machines, cloud, monkeypatch, capsys):
    home = machines("home", "127.0.0.2")
    server = machines("server")
    (home.state / "peers.json").write_text('{"myserver": "127.0.0.1"}')

    assert home.setup("--mode", "split-home", "--server", "myserver") == 0
    printed = capsys.readouterr().out
    pairing = re.search(r"^tether-pair:\S+$", printed, re.MULTILINE)
    assert pairing, printed
    nexus_url = f"http://127.0.0.2:{home.ports['NEXUS']}/mcp"

    server_flags = ("--mode", "split-server", "--hostname", HOSTNAME, "--email")
    server_flags += ("owner@example.com", "--pairing", pairing[0])
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)  # setup removes it from the environment
    assert server.setup(*server_flags, transport=cloud.transport) == 0, capsys.readouterr().out
    assert f"test search: 3 links through {nexus_url}" in capsys.readouterr().out
    assert not (server.config / "nexus.env").exists()
    assert not (home.config / "hub.env").exists()

    assert server.doctor(cloud.transport) == 0, capsys.readouterr().out
    assert home.doctor() == 0, capsys.readouterr().out
    assert home.setup() == 0
    assert pairing[0] in capsys.readouterr().out

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    wrong = pairing[0].rsplit(":", 1)[0] + ":" + "w" * 32
    assert server.setup("--pairing", wrong, transport=cloud.transport) == 1
    assert "hub cannot use nexus" in capsys.readouterr().out


def test_after_a_new_pairing_line_the_leaked_one_is_refused(machines, cloud, monkeypatch, capsys):
    home = machines("home", "127.0.0.2")
    server = machines("server")
    (home.state / "peers.json").write_text('{"myserver": "127.0.0.1"}')
    leaked = _ok(home, capsys, "--mode", "split-home", "--server", "myserver").splitlines()[-1]
    server_flags = ("--mode", "split-server", "--hostname", HOSTNAME, "--email")
    server_flags += ("owner@example.com", "--pairing", leaked)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)  # the home's setup removed it
    assert server.setup(*server_flags, transport=cloud.transport) == 0, capsys.readouterr().out
    capsys.readouterr()

    (home.config / "nexus.env").unlink()  # the steps the README gives
    fresh = _ok(home, capsys).splitlines()[-1]
    (server.config / "hub.env").unlink()
    code = server.setup("--pairing", fresh, transport=cloud.transport)
    assert code == 0, capsys.readouterr().out

    url = f"http://127.0.0.2:{home.ports['NEXUS']}/mcp"
    old_secret, new_secret = (line.rsplit(":", 1)[1] for line in (leaked, fresh))
    assert old_secret != new_secret
    assert "web_search" in probes.list_tools(url, new_secret)
    old_header = {"Authorization": f"Bearer {old_secret}"}
    assert httpx.get(url, headers=old_header, trust_env=False).status_code == 401
    assert old_secret not in (server.config / "hub.env").read_text()


def test_doctor_names_the_fix_for_each_fault(machine, capsys):
    assert machine.doctor() == 1
    assert "run `bin/tether setup`" in capsys.readouterr().out
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out
    capsys.readouterr()
    hub_env = machine.config / "hub.env"
    serve = machine.state / "serve.json"
    good_env, good_serve = hub_env.read_text(), serve.read_text()

    def expect(*fragments: str) -> None:
        code = machine.doctor()
        output = capsys.readouterr().out
        assert code == 1, output
        for fragment in fragments:
            assert fragment in output, output

    machine.web_facts.rename(machine.web_facts.with_suffix(".gone"))
    expect("FAIL  scout", "scout setup")
    machine.web_facts.with_suffix(".gone").rename(machine.web_facts)

    (machine.state / "no-linger").touch()
    expect("FAIL  linger", "loginctl enable-linger")
    (machine.state / "no-linger").unlink()

    machine.set_tailnet(tailnet_status("127.0.0.1") | {"BackendState": "Stopped"})
    expect("FAIL  Tailscale", "sudo tailscale up")
    tagged = tailnet_status("127.0.0.1")
    tagged["Self"]["Tags"] = ["tag:server"]
    machine.set_tailnet(tagged)
    expect("FAIL  Tailscale", "tagged")
    machine.set_tailnet(tailnet_status("127.0.0.1", dns_name="renamed"))
    expect("FAIL  tailscale serve", "under an old name", "run setup again")
    machine.set_tailnet(tailnet_status("127.0.0.1", login="other@example.com"))
    expect("FAIL  front door", "run setup again with `--email`")
    machine.set_tailnet(tailnet_status("127.0.0.1"))

    hub_env.chmod(0o644)
    expect("FAIL  hub settings", f"chmod 600 {hub_env}")
    hub_env.chmod(0o600)

    hub_env.write_text(good_env.replace("TETHER_NEXUS_SECRET=", "TETHER_NEXUS_SECRET=x"))
    expect("FAIL  tether-hub.service", "run setup again to restart it")
    hub_env.write_text(good_env)

    serve.write_text("{}")
    expect("FAIL  tailscale serve", "run setup again")
    serve.write_text(good_serve)

    machine.activate()
    for unit in ("tether-hub.service", "tether-nexus.service"):
        _fake_systemctl("disable", unit)
        expect(f"FAIL  {unit}", f"systemctl --user restart {unit}")
        _fake_systemctl("restart", unit)

    assert machine.setup() == 0, capsys.readouterr().out
    assert machine.doctor() == 0, capsys.readouterr().out


def test_doctor_names_cloudflare_faults(machine, cloud, capsys):
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out
    capsys.readouterr()

    for status, fragment in [
        (200, "without any sign-in"),
        (530, "tunnel is not connected"),
        (302, "repair the Access app"),
    ]:
        cloud.door_status = status
        assert machine.doctor(cloud.transport) == 1
        assert fragment in capsys.readouterr().out
    cloud.door_status = 0

    machine.activate()
    _fake_systemctl("disable", "tether-cloudflared.service")
    assert machine.doctor(cloud.transport) == 1
    assert "systemctl --user restart tether-cloudflared.service" in capsys.readouterr().out

    (machine.config / "cloudflared.token").unlink()
    assert machine.doctor(cloud.transport) == 1
    assert "cloudflared.token is missing" in capsys.readouterr().out


def _fake_systemctl(verb: str, unit: str) -> None:
    from tether.host import run_command

    assert run_command(["systemctl", "--user", verb, unit])[0] == 0


def _existing_config(machine: Machine) -> None:
    machine.config.mkdir(parents=True)
    (machine.config / "nexus.env").write_text("TETHER_NEXUS_SECRET=theirs\n")


def _existing_unit(machine: Machine) -> None:
    unit = machine.home / ".config/systemd/user/tether-nexus.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nExecStart=/bin/true\n")


def _unit_elsewhere(machine: Machine) -> None:
    elsewhere = {"tether-hub.service": "/etc/systemd/user/tether-hub.service"}
    (machine.state / "elsewhere.json").write_text(json.dumps(elsewhere))


def _existing_command(machine: Machine) -> None:
    command = machine.state / "toolbin/tether"
    command.parent.mkdir()
    command.write_text("#!/bin/sh\n")


def _existing_serve_entry(machine: Machine) -> None:
    port = str(machine.ports["SERVE"])
    entry = {"TCP": {port: {"TCPForward": "127.0.0.1:9"}}}
    (machine.state / "serve.json").write_text(json.dumps(entry))


@pytest.mark.parametrize(
    "install_by_hand",
    [
        _existing_config,
        _existing_unit,
        _unit_elsewhere,
        _existing_command,
        _existing_serve_entry,
    ],
)
def test_what_setup_did_not_make_is_left_alone(machine, capsys, install_by_hand):
    install_by_hand(machine)
    files = machine.files()

    assert machine.setup(*TAILSCALE) == 1

    assert "you:" in capsys.readouterr().out
    assert machine.files() == files
    assert machine.changes() == []


def test_a_busy_port_stops_setup_before_it_changes_anything(machine, capsys):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", machine.ports["HUB"]))
        taken.listen()
        files = machine.files()

        assert machine.setup(*TAILSCALE) == 1

    output = capsys.readouterr().out
    assert "TETHER_SETUP_HUB_PORT" in output and "run the same command again" in output
    assert machine.files() == files and machine.changes() == []


def test_a_failing_search_says_where_to_look(machine, capsys):
    machine.web_facts.write_text(
        "HITS_PER_QUERY = 5\ndef discover(item, live=False):\n    raise OSError('no searcher')\n"
    )

    assert machine.setup(*TAILSCALE) == 1

    assert "journalctl --user -n 50 -u 'tether-*'" in capsys.readouterr().out


def test_serve_without_permission_says_what_to_run(machine, capsys):
    (machine.state / "serve-denied").touch()

    assert machine.setup(*TAILSCALE) == 1
    assert "sudo tailscale set --operator=$USER" in capsys.readouterr().out

    (machine.state / "serve-denied").unlink()
    assert machine.setup() == 0, capsys.readouterr().out


def test_changing_mode_removes_what_the_new_mode_does_not_use(machine, cloud, monkeypatch, capsys):
    assert machine.setup(*TAILSCALE) == 0, capsys.readouterr().out
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)  # setup removes it from the environment

    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out

    assert json.loads((machine.state / "serve.json").read_text()) == {"TCP": {}, "Web": {}}
    assert "TETHER_TAILSCALE_HOST" not in (machine.config / "hub.env").read_text()


def _serve_config(machine: Machine) -> dict:
    return json.loads((machine.state / "serve.json").read_text())


def _state(machine: Machine) -> dict:
    return json.loads((machine.config / "setup.json").read_text())


def _ok(machine: Machine, capsys, *flags: str, transport=None) -> str:
    """Runs setup, which must succeed, and returns what it printed."""
    code = machine.setup(*flags, transport=transport)
    output = capsys.readouterr().out
    assert code == 0, output
    return output


def test_a_server_that_was_another_mode_keeps_its_pairing_on_a_rerun(
    machines, cloud, monkeypatch, capsys
):
    home = machines("home", "127.0.0.2")
    server = machines("server")
    (home.state / "peers.json").write_text('{"myserver": "127.0.0.1"}')
    _ok(server, capsys, *CLOUDFLARE, transport=cloud.transport)  # leaves a nexus.env behind
    printed = _ok(home, capsys, "--mode", "split-home", "--server", "myserver")
    pairing = re.findall(r"^tether-pair:\S+$", printed, re.MULTILINE)[0]
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    server_flags = ("--mode", "split-server", "--hostname", HOSTNAME, "--email")
    server_flags += ("owner@example.com", "--pairing", pairing)
    _ok(server, capsys, *server_flags, transport=cloud.transport)
    hub_settings = (server.config / "hub.env").read_text()

    _ok(server, capsys, transport=cloud.transport)

    assert (server.config / "hub.env").read_text() == hub_settings
    assert pairing.rsplit(":", 1)[1] in hub_settings

    # replacing a leaked line: delete nexus.env on the home computer and run setup there
    (home.config / "nexus.env").unlink()
    assert pairing not in _ok(home, capsys)


def test_split_server_without_the_line_leaves_a_working_setup_alone(
    machine, cloud, monkeypatch, capsys
):
    _ok(machine, capsys, *TAILSCALE)
    files, changes = machine.files(), machine.changes()
    asked = []

    def no_terminal(label, flag, **_):
        asked.append(flag)
        raise SetupError(f"no answer for {label!r}", you=f"pass {flag}")

    monkeypatch.setattr(answers, "ask", no_terminal)
    flags = ("--mode", "split-server", "--hostname", HOSTNAME, "--email", "owner@example.com")

    assert machine.setup(*flags, transport=cloud.transport) == 1

    assert asked == ["--pairing"]
    assert machine.files() == files and machine.changes() == changes
    assert cloud.requests == []
    assert machine.setup(*flags, "--plan", transport=cloud.transport) == 0  # needs no line


@pytest.mark.parametrize("mode", ["cloudflare", "split-server"])
def test_a_tailscale_login_is_not_taken_for_the_cloudflare_email(
    machine, cloud, monkeypatch, capsys, mode
):
    machine.set_tailnet(tailnet_status("127.0.0.1", login="someone@github"))
    _ok(machine, capsys, *TAILSCALE)
    asked = []

    def answer(label, flag, **_):
        asked.append(flag)
        return "owner@example.com"

    monkeypatch.setattr(answers, "ask", answer)
    flags = ("--mode", mode, "--hostname", HOSTNAME, "--plan")
    flags += ("--pairing", PAIRING) if mode == "split-server" else ()

    assert machine.setup(*flags, transport=cloud.transport) == 0, capsys.readouterr().out

    assert asked == ["--email"]


def test_a_rerun_after_a_rename_repairs_the_serve_entry(machine, capsys):
    _ok(machine, capsys, *TAILSCALE)
    machine.set_tailnet(tailnet_status("127.0.0.1", dns_name="127.0.0.1"))
    assert machine.doctor() == 1
    assert "run setup again" in capsys.readouterr().out

    _ok(machine, capsys)

    assert f"127.0.0.1:{machine.ports['SERVE']}" in _serve_config(machine)["Web"]
    assert machine.doctor() == 0, capsys.readouterr().out


def test_a_change_of_mode_right_after_a_rename_closes_the_port(machine, cloud, monkeypatch, capsys):
    _ok(machine, capsys, *TAILSCALE)
    machine.set_tailnet(tailnet_status("127.0.0.1", dns_name="127.0.0.1"))
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)  # setup removes it from the environment

    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)

    assert _serve_config(machine)["TCP"] == {}


THEIRS = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}


def test_moving_either_port_replaces_our_entry_and_leaves_theirs(
    machine, cloud, monkeypatch, capsys
):
    (machine.state / "serve.json").write_text(
        json.dumps({"TCP": {"443": {"HTTPS": True}}, "Web": {"localhost:443": THEIRS}})
    )
    _ok(machine, capsys, *TAILSCALE)

    machine.ports["HUB"] = free_port()
    _ok(machine, capsys)
    old_serve_port, machine.ports["SERVE"] = machine.ports["SERVE"], free_port()
    _ok(machine, capsys)

    serve = _serve_config(machine)
    assert set(serve["TCP"]) == {"443", str(machine.ports["SERVE"])}
    ours = serve["Web"][f"localhost:{machine.ports['SERVE']}"]["Handlers"]["/"]["Proxy"]
    assert ours == f"http://127.0.0.1:{machine.ports['HUB']}"
    assert f"localhost:{old_serve_port}" not in serve["Web"]
    assert machine.doctor() == 0, capsys.readouterr().out

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)

    theirs_alone = {"TCP": {"443": {"HTTPS": True}}, "Web": {"localhost:443": THEIRS}}
    assert _serve_config(machine) == theirs_alone


def test_an_entry_setup_did_not_record_is_not_taken_over(machine, capsys):
    """e.g. another user of this computer, whose hub on the same port is stopped."""
    port = str(machine.ports["SERVE"])
    proxy = {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{machine.ports['HUB']}"}}}
    entry = {"TCP": {port: {"HTTP": True}}, "Web": {f"localhost:{port}": proxy}}
    (machine.state / "serve.json").write_text(json.dumps(entry))

    assert machine.setup(*TAILSCALE) == 1

    assert "already forwards to" in capsys.readouterr().out
    assert machine.changes() == []


def test_a_mistyped_server_name_saves_nothing(machine, capsys):
    (machine.state / "peers.json").write_text('{"myserver": "127.0.0.1"}')

    assert machine.setup("--mode", "split-home", "--server", "typo") == 1

    assert "no machine called 'typo'" in capsys.readouterr().out
    assert not machine.config.exists()
    assert machine.changes() == []


def _stopping_after(function):
    """The real function, then Ctrl-C before setup can write down that it ran."""

    def run(*arguments):
        function(*arguments)
        raise KeyboardInterrupt

    return run


def test_a_stop_right_after_installing_the_command_is_finished_by_a_rerun(
    machine, monkeypatch, capsys
):
    with monkeypatch.context() as patch:
        patch.setattr(setup_flow, "install_tool", _stopping_after(setup_flow.install_tool))
        assert machine.setup(*TAILSCALE) == 130

    _ok(machine, capsys)


def test_a_stop_right_after_serve_on_still_closes_the_port_on_a_change_of_mode(
    machine, cloud, monkeypatch, capsys
):
    with monkeypatch.context() as patch:
        patch.setattr(setup_flow, "serve_on", _stopping_after(setup_flow.serve_on))
        assert machine.setup(*TAILSCALE) == 130
    assert _serve_config(machine)["TCP"]
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)

    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)

    assert _serve_config(machine)["TCP"] == {}


def test_a_stop_during_the_very_first_write_is_finished_by_a_rerun(machine, capsys):
    machine.config.mkdir(parents=True)
    (machine.config / ".writing-k3j9").write_text("{")

    _ok(machine, capsys, *TAILSCALE)


def test_devices_added_by_hand_survive_a_rerun(machine, capsys):
    _ok(machine, capsys, *TAILSCALE)
    devices = machine.config / "devices.toml"
    by_hand = devices.read_text() + '[phone]\nservice_token = "phone.access"\n'
    devices.write_text(by_hand)

    _ok(machine, capsys)

    assert devices.read_text() == by_hand


def test_leaving_cloudflare_says_what_is_left_there(machine, cloud, monkeypatch, capsys):
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    writes = cloud.writes()
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)

    output = _ok(machine, capsys, *TAILSCALE, transport=cloud.transport)

    for left in (f"tunnel 'tether {HOSTNAME}'", f"application 'tether {HOSTNAME}'", "DNS record"):
        assert left in output, output
    assert f"policy 'tether {HOSTNAME} owner'" in output
    assert str(machine.config / "cloudflared.token") in output
    assert cloud.writes() == writes  # nothing is deleted there
    assert "still there" not in _ok(machine, capsys)  # said once


@pytest.mark.parametrize(
    "existing",
    [
        {"tunnels": [{"id": "theirs", "name": f"tether {HOSTNAME}"}]},
        {"policies": [{"id": "theirs", "name": f"tether {HOSTNAME} owner", "include": []}]},
        {"apps": [{"id": "theirs", "name": f"tether {HOSTNAME}", "domain": f"{HOSTNAME}/mcp"}]},
    ],
    ids=["tunnel", "policy", "application"],
)
def test_what_setup_did_not_record_making_is_left_alone(machine, cloud, capsys, existing):
    for name, items in existing.items():
        setattr(cloud, name, [dict(item) for item in items])

    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 1

    output = capsys.readouterr().out
    assert "id theirs" in output and "delete it" in output
    assert cloud.writes() == []


@pytest.mark.parametrize(
    "lost_call", ["POST .*/cfd_tunnel", "POST .*/access/policies", "POST .*/access/apps"]
)
def test_a_create_whose_answer_was_lost_is_finished_by_a_rerun(
    machine, cloud, monkeypatch, capsys, lost_call
):
    cloud.lose_once = lost_call
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 1
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)

    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)

    assert [len(cloud.tunnels), len(cloud.policies)] == [1, 1]


def test_a_home_folder_systemd_cannot_take_is_refused_before_any_change(machines, capsys):
    machine = machines("o'brien")

    assert machine.setup(*TAILSCALE) == 1

    assert "systemd cannot take" in capsys.readouterr().out
    assert not machine.config.exists()
    assert machine.changes() == []


def test_the_config_folder_is_closed_even_when_it_was_there(machine, capsys):
    machine.config.mkdir(parents=True)
    machine.config.chmod(0o755)

    _ok(machine, capsys, *TAILSCALE)

    assert machine.config.stat().st_mode & 0o777 == 0o700


def _rule_port(cloud: FakeCloudflare) -> int:
    """The port the public hostname's tunnel rule leads to."""
    rule = next(rule for rule in cloud.ingress if rule.get("hostname") == HOSTNAME)
    return int(rule["service"].rsplit(":", 1)[1])


def _public_name_and_hub(cloud: FakeCloudflare, ports: tuple[int, int]) -> tuple[int, bool, int]:
    """(port the tunnel rule leads to, whether cloudflared runs, port the hub holds).

    While cloudflared runs the two ports must be equal, or the public name leads to whatever
    else listens there.
    """

    def held() -> list[int]:
        return [port for port in ports if is_holding("tether-hub.service", "127.0.0.1", port)]

    probes.wait_until(lambda: bool(held()), 10)  # a run stopped right after a restart
    return _rule_port(cloud), is_active("tether-cloudflared.service"), held()[0]


def _moving_the_hub_port(
    machine: Machine, cloud: FakeCloudflare, monkeypatch, capsys
) -> tuple[int, int]:
    """A finished Cloudflare setup whose next run has another hub port: (old port, new)."""
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    old = machine.ports["HUB"]
    machine.ports["HUB"] = free_port()
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    return old, machine.ports["HUB"]


def _stop_after(patch, name: str, is_the_step) -> None:
    """Ctrl-C right after the one call of setup_flow.<name> that `is_the_step` picks."""
    function = getattr(setup_flow, name)

    def run(*arguments):
        function(*arguments)
        if is_the_step(*arguments):
            raise KeyboardInterrupt

    patch.setattr(setup_flow, name, run)


def _fail(call: str):
    return lambda patch, cloud: setattr(cloud, "fail_once", call)


def _lose(call: str):
    return lambda patch, cloud: setattr(cloud, "lose_once", call)


def _stop(name: str, argument_name: str):
    """Stops after the call whose first argument, a unit or a file, has this name."""
    is_the_step = lambda first, *others: Path(first).name == argument_name  # noqa: E731
    return lambda patch, cloud: _stop_after(patch, name, is_the_step)


OLD, NEW = "old", "new"
STOPS = {
    # where the run stops: (how, tunnel rule's port, is cloudflared up, hub's port)
    "reading DNS": (_fail("GET .*/dns_records"), OLD, True, OLD),
    "reading the tunnel token": (_fail("GET .*/token"), OLD, True, OLD),
    "cloudflared removed": (_stop("remove_unit", "tether-cloudflared.service"), OLD, False, OLD),
    "hub settings written": (_stop("write_private_file", "hub.env"), OLD, False, OLD),
    "hub restarted": (_stop("enable_and_restart", "tether-hub.service"), OLD, False, NEW),
    "reading tunnel rules": (_fail("GET .*/configurations"), OLD, False, NEW),
    "writing tunnel rules": (_fail("PUT .*/configurations"), OLD, False, NEW),
    "tunnel rules answer lost": (_lose("PUT .*/configurations"), NEW, False, NEW),
    "token file written": (_stop("write_private_file", "cloudflared.token"), NEW, False, NEW),
    "cloudflared restarted": (
        _stop("enable_and_restart", "tether-cloudflared.service"),
        NEW,
        True,
        NEW,
    ),
}


@pytest.mark.parametrize("stop, rule, is_up, hub", STOPS.values(), ids=STOPS.keys())
def test_a_stopped_port_change_never_leads_the_public_name_to_a_port_the_hub_lost(
    machine, cloud, monkeypatch, capsys, stop, rule, is_up, hub
):
    ports = _moving_the_hub_port(machine, cloud, monkeypatch, capsys)
    port = dict(zip((OLD, NEW), ports, strict=True))

    with monkeypatch.context() as patch:
        stop(patch, cloud)
        assert machine.setup(transport=cloud.transport) != 0

    assert _public_name_and_hub(cloud, ports) == (port[rule], is_up, port[hub])

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)  # setup removes it from the environment
    _ok(machine, capsys, transport=cloud.transport)

    assert _public_name_and_hub(cloud, ports) == (port[NEW], True, port[NEW])
    made = [cloud.tunnels, cloud.policies, cloud.apps, cloud.records]
    assert [len(items) for items in made] == [1, 1, 1, 1]


def test_a_rerun_without_a_token_does_not_open_a_half_published_tunnel(
    machine, cloud, monkeypatch, capsys
):
    old, _ = _moving_the_hub_port(machine, cloud, monkeypatch, capsys)
    cloud.lose_once = "PUT .*/configurations"
    assert machine.setup(transport=cloud.transport) == 1
    machine.ports["HUB"] = old  # back to what the last finished run had

    def no_answer(*arguments, **options):
        raise SetupError("no answer")

    monkeypatch.setattr(setup_flow, "ask", no_answer)

    assert machine.setup(transport=cloud.transport) == 1

    assert not is_active("tether-cloudflared.service")


def test_a_port_taken_after_the_check_is_not_published(machine, cloud, monkeypatch, capsys):
    old, new = _moving_the_hub_port(machine, cloud, monkeypatch, capsys)
    monkeypatch.setattr(setup_flow, "_is_port_free", lambda address, port: True)
    monkeypatch.setattr(setup_flow, "HEALTH_WAIT_SECONDS", 1)

    with _another_program(new):
        assert machine.setup(transport=cloud.transport) == 1

    assert "does not hold port" in capsys.readouterr().out
    assert _rule_port(cloud) == old
    assert not is_active("tether-cloudflared.service")


@contextlib.contextmanager
def _another_program(port: int):
    """Holds `port` and refuses every request, as a signed-out hub would."""

    class Refusing(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(401)
            self.end_headers()

        def log_message(self, format: str, *arguments) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Refusing)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield port
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    "server, flags",
    [("HUB", TAILSCALE), ("NEXUS", TAILSCALE), ("HUB", CLOUDFLARE), ("NEXUS", CLOUDFLARE)],
    ids=["hub", "nexus", "published hub", "published nexus"],
)
@pytest.mark.parametrize("plan", [(), ("--plan",)], ids=["run", "plan"])
def test_moving_a_running_service_onto_a_busy_port_stops_before_any_change(
    machine, cloud, monkeypatch, capsys, server, flags, plan
):
    _ok(machine, capsys, *flags, transport=cloud.transport)
    files, changes, writes = machine.files(), machine.changes(), cloud.writes()
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)

    with _another_program(free_port()) as port:
        machine.ports[server] = port
        assert machine.setup(*plan, transport=cloud.transport) == 1

    assert f"port {machine.ports[server]} on 127.0.0.1 is already in use" in capsys.readouterr().out
    assert machine.files() == files
    assert machine.changes() == changes
    assert cloud.writes() == writes


def test_leaving_tailscale_finishes_when_tailscale_is_signed_out(
    machine, cloud, monkeypatch, capsys
):
    _ok(machine, capsys, *TAILSCALE)
    machine.set_tailnet({"BackendState": "NeedsLogin"})
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)

    output = _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)

    assert f"`tailscale serve --http={machine.ports['SERVE']} off`" in output
    assert _state(machine)["served_port"] == machine.ports["SERVE"]

    machine.set_tailnet(tailnet_status("127.0.0.1"))
    _ok(machine, capsys, transport=cloud.transport)

    assert _serve_config(machine) == {"TCP": {}, "Web": {}}


@pytest.mark.parametrize("scout_file", ["tools/web_facts.py", "gate/web_gate.py"])
def test_a_scout_update_restarts_nexus(machine, capsys, scout_file):
    _ok(machine, capsys, *TAILSCALE)
    path = machine.web_facts.parents[1] / scout_file
    path.parent.mkdir(exist_ok=True)
    with path.open("a") as code:
        code.write("# a newer scout\n")

    assert machine.doctor() == 1
    assert "the service was not started with" in capsys.readouterr().out
    before = len(machine.changes())
    _ok(machine, capsys)

    restarted = [line for line in machine.changes()[before:] if " restart " in line]
    assert restarted == ["systemctl --user restart tether-nexus.service"]
    assert machine.doctor() == 0, capsys.readouterr().out


def test_a_hub_left_on_an_old_secret_is_found_and_restarted(machine, capsys):
    _ok(machine, capsys, *TAILSCALE)
    hub_env = machine.config / "hub.env"
    good_env = hub_env.read_text()
    hub_env.write_text(good_env.replace("TETHER_NEXUS_SECRET=", "TETHER_NEXUS_SECRET=x"))
    _fake_systemctl("restart", "tether-hub.service")  # the hub now holds the wrong secret
    hub_env.unlink()

    _ok(machine, capsys)

    url = f"http://localhost:{machine.ports['SERVE']}/mcp"
    assert SEARCH_RESULT in probes.web_search(url, "kopi")
    assert machine.doctor() == 0, capsys.readouterr().out


@pytest.mark.parametrize("keeps_its_time", [False, True], ids=["rewritten", "copied back"])
def test_doctor_sees_that_the_running_hub_loaded_other_settings(machine, capsys, keeps_its_time):
    _ok(machine, capsys, *TAILSCALE)
    hub_env = machine.config / "hub.env"
    good_env, written = hub_env.read_text(), hub_env.stat().st_mtime_ns
    hub_env.write_text(good_env.replace("TETHER_NEXUS_SECRET=", "TETHER_NEXUS_SECRET=x"))
    _fake_systemctl("restart", "tether-hub.service")
    hub_env.write_text(good_env)
    if keeps_its_time:
        os.utime(hub_env, ns=(written, written))  # as `cp -p` from a backup does

    assert machine.doctor() == 1
    assert "FAIL  tether-hub.service" in capsys.readouterr().out
    _ok(machine, capsys)
    assert machine.doctor() == 0, capsys.readouterr().out


def test_a_token_file_changed_after_the_tunnel_started_restarts_it(machine, cloud, capsys):
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    token = machine.config / "cloudflared.token"
    later = time.time() + 60  # as if changed well after the tunnel's process started
    os.utime(token, (later, later))

    assert machine.doctor(cloud.transport) == 1
    assert "FAIL  tether-cloudflared.service" in capsys.readouterr().out
    before = len(machine.changes())
    _ok(machine, capsys, transport=cloud.transport)
    assert "systemctl --user restart tether-cloudflared.service" in machine.changes()[before:]
    os.utime(token)  # out of the future, so the new process counts as started after it
    assert machine.doctor(cloud.transport) == 0, capsys.readouterr().out


def test_a_clock_stepped_back_leaves_a_healthy_install_healthy(machine, cloud, capsys, monkeypatch):
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    clock = time.time
    monkeypatch.setattr(time, "time", lambda: clock() - 0.5)  # as time sync may do

    assert machine.doctor(cloud.transport) == 0, capsys.readouterr().out


def test_doctor_does_not_pass_a_hub_that_refuses_every_search(machine, cloud, capsys):
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    devices = machine.config / "devices.toml"
    devices.write_text(devices.read_text().replace('"web_search", ', ""))

    assert machine.doctor(cloud.transport) == 1

    output = capsys.readouterr().out
    assert "FAIL  hub to nexus" in output and "devices.toml" in output, output


@pytest.mark.parametrize("plan", [(), ("--plan",)], ids=["run", "plan"])
def test_a_serve_port_another_program_listens_on_stops_setup_first(machine, capsys, plan):
    with socket.socket() as taken:
        taken.bind(("0.0.0.0", machine.ports["SERVE"]))
        taken.listen()
        files = machine.files()

        assert machine.setup(*TAILSCALE, *plan) == 1

    assert "TETHER_SETUP_SERVE_PORT" in capsys.readouterr().out
    assert machine.files() == files and machine.changes() == []


@pytest.mark.parametrize("flags", [TAILSCALE, CLOUDFLARE], ids=["tailscale", "cloudflare"])
@pytest.mark.parametrize("plan", [(), ("--plan",)], ids=["run", "plan"])
def test_one_port_for_hub_and_nexus_is_refused_before_any_change(
    machine, cloud, capsys, flags, plan
):
    machine.ports["NEXUS"] = machine.ports["HUB"]
    files = machine.files()

    assert machine.setup(*flags, *plan, transport=cloud.transport) == 1

    output = capsys.readouterr().out
    assert "TETHER_SETUP_HUB_PORT" in output and "TETHER_SETUP_NEXUS_PORT" in output, output
    assert machine.files() == files and machine.changes() == [] and cloud.requests == []


@pytest.mark.parametrize("command", [("setup", "--plan"), ("doctor",)], ids=["setup", "doctor"])
def test_a_damaged_state_file_is_named_with_what_to_do(machine, capsys, command):
    _ok(machine, capsys, *TAILSCALE)
    (machine.config / "setup.json").write_text('{"mode": "tail')
    files = machine.files()

    result = subprocess.run([TETHER, *command], capture_output=True, text=True, timeout=60)

    printed = result.stdout + result.stderr
    assert result.returncode == 1, printed
    assert f"{machine.config / 'setup.json'} is there but cannot be read" in printed
    assert "you:" in printed and machine.files() == files


@pytest.mark.parametrize(
    ("broken", "only_failure"),
    [
        ("hub stopped", "tether-hub.service"),
        ("nexus stopped", "tether-nexus.service"),
        ("hub.env gone", "hub settings"),
        ("serve entry off", "tailscale serve"),
        ("device list damaged", "hub settings"),
    ],
)
def test_doctor_reports_the_cause_alone(machine, capsys, broken, only_failure):
    _ok(machine, capsys, *TAILSCALE)
    if broken == "hub stopped":
        _fake_systemctl("disable", "tether-hub.service")
    elif broken == "nexus stopped":
        _fake_systemctl("disable", "tether-nexus.service")
    elif broken == "hub.env gone":
        (machine.config / "hub.env").unlink()
    elif broken == "serve entry off":
        (machine.state / "serve.json").write_text("{}")
    else:
        (machine.config / "devices.toml").write_text("[phone\n")

    assert machine.doctor() == 1

    output = capsys.readouterr().out
    failures = re.findall(r"^  FAIL  ([^:]+):", output, re.MULTILINE)
    assert failures == [only_failure], output


@pytest.mark.parametrize("server", ["hub", "nexus"])
def test_doctor_names_the_port_another_program_took_from_a_service(machine, capsys, server):
    _ok(machine, capsys, *TAILSCALE)
    _fake_systemctl("disable", f"tether-{server}.service")

    with _another_program(machine.ports[server.upper()]) as port:
        assert machine.doctor() == 1

    output = capsys.readouterr().out
    assert f"FAIL  tether-{server}.service: another program holds port {port}" in output, output
    assert f"TETHER_SETUP_{server.upper()}_PORT=<another port>" in output


def test_doctor_names_the_serve_port_another_program_took(machine, capsys):
    _ok(machine, capsys, *TAILSCALE)
    for process_id in json.loads((machine.state / "proxies.json").read_text()).values():
        os.kill(process_id, signal.SIGKILL)  # Tailscale's entry stays, without its listener
    port = machine.ports["SERVE"]
    assert probes.wait_until(lambda: not is_listening("127.0.0.1", port), 5)

    with _another_program(port):
        assert machine.doctor() == 1

    output = capsys.readouterr().out
    assert "FAIL  front door: something other than the hub answers" in output, output
    assert "TETHER_SETUP_SERVE_PORT=<another port>" in output and "MagicDNS" not in output


def test_doctor_keeps_the_magicdns_advice_when_the_name_leads_nowhere(machine, monkeypatch, capsys):
    _ok(machine, capsys, *TAILSCALE)
    monkeypatch.setattr(doctor, "_addresses_of", lambda name: set())

    with monkeypatch.context() as patch:
        patch.setattr(doctor, "list_tools", _refuse_to_connect)
        assert machine.doctor() == 1

    assert "check that MagicDNS is on here" in capsys.readouterr().out


def _refuse_to_connect(url: str, secret: str = "") -> list[str]:
    raise ConnectionError(url)


def test_advice_about_nexus_fits_one_computer_and_names_its_service(machine, monkeypatch, capsys):
    activate = machine.activate

    def activate_under_another_name():
        activate()
        monkeypatch.setenv("TETHER_SETUP_NAME", "mine")

    monkeypatch.setattr(machine, "activate", activate_under_another_name)
    _ok(machine, capsys, *TAILSCALE)
    _rotate_nexus_secret_only(machine, "mine")

    assert machine.doctor() == 1
    output = capsys.readouterr().out
    assert "FAIL  hub to nexus" in output, output
    assert "pairing" not in output and "home computer" not in output
    assert "journalctl --user -u mine-nexus.service" in output
    url = f"http://localhost:{machine.ports['SERVE']}/mcp"
    with pytest.raises(RuntimeError, match="check mine-nexus.service on nexus"):
        probes.web_search(url, "kopi")


def _rotate_nexus_secret_only(machine: Machine, name: str) -> None:
    """nexus restarts with a new secret that the hub was never given, and setup's record says so."""
    unit = f"{name}-nexus.service"
    nexus_env = machine.home / ".config" / name / "nexus.env"
    settings = nexus_env.read_text()
    nexus_env.write_text(settings.replace("TETHER_NEXUS_SECRET=", "TETHER_NEXUS_SECRET=x"))
    _fake_systemctl("restart", unit)
    install = Install.from_env()
    url = f"http://127.0.0.1:{install.nexus_port}/mcp"
    assert probes.wait_until(lambda: probes.http_answer(url)[0] == 401, 10)
    state = install.read_state()
    unit_text = install.unit_path("nexus").read_text()
    fingerprint = service_fingerprint(
        "nexus", unit_text, nexus_env.read_text(), state["installed_source"]
    )
    install.write_state(running=state["running"] | {unit: fingerprint})


def test_doctor_names_a_broken_device_list_and_its_line(machine, capsys):
    _ok(machine, capsys, *TAILSCALE)
    devices = machine.config / "devices.toml"
    devices.write_text('[phone\nservice_token = "phone.access"\n')

    assert machine.doctor() == 1

    output = capsys.readouterr().out
    assert f"{devices} cannot be read" in output and "line 1" in output


def test_a_new_hostname_says_what_is_left_under_the_old_one(machine, cloud, monkeypatch, capsys):
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)

    output = _ok(machine, capsys, "--hostname", "new.example.com", transport=cloud.transport)

    assert f"tunnel 'tether {HOSTNAME}'" in output
    assert f"if no other computer now serves {HOSTNAME}" in output
    assert "still there" not in _ok(machine, capsys, transport=cloud.transport)  # said once


def test_letter_case_in_the_tailscale_login_does_not_matter(machine, capsys):
    _ok(machine, capsys, *TAILSCALE, "--email", "Owner@Example.com")

    assert machine.doctor() == 0, capsys.readouterr().out


@pytest.mark.parametrize("flags", [(), ("--plan",)], ids=["run", "plan"])
def test_another_persons_login_is_refused_before_anything_is_installed(machine, capsys, flags):
    files = machine.files()

    assert machine.setup(*TAILSCALE, "--email", "other@example.com", *flags) == 1

    assert "--email owner@example.com" in capsys.readouterr().out
    assert machine.files() == files and machine.changes() == []


def test_unused_services_go_before_the_others_restart(machine, cloud, monkeypatch, capsys):
    _ok(machine, capsys, *CLOUDFLARE, transport=cloud.transport)
    before = len(machine.changes())

    _ok(machine, capsys, *TAILSCALE, transport=cloud.transport)

    changes = machine.changes()[before:]
    removed = changes.index("systemctl --user disable --now tether-cloudflared.service")
    assert removed < changes.index("systemctl --user restart tether-hub.service")
