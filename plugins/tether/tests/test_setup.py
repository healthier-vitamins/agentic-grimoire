"""`tether setup` and `doctor` on a made-up computer: real servers, fake system programs."""

import json
import re
import socket

import pytest

from tether import answers, probes, setup_flow
from tether.install import SetupError

from .conftest import free_port
from .fake_cloudflare import ACCOUNT, HOSTNAME, TOKEN, TUNNEL_TOKEN, ZONE, FakeCloudflare
from .machine import SEARCH_RESULT, Machine, tailnet_status

TAILSCALE = ("--mode", "tailscale")
CLOUDFLARE = ("--mode", "cloudflare", "--hostname", HOSTNAME, "--email", "owner@example.com")
PAIRING = "tether-pair:127.0.0.2:8765:" + "s" * 32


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
        {"hostname": HOSTNAME, "service": f"http://127.0.0.1:{machine.ports['HUB']}"},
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
    cloudflared = json.loads((machine.state / "cloudflared.json").read_text())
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
    assert machine.changes() == [f"uv tool install --reinstall {_source()}"]

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", TOKEN)
    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 0, capsys.readouterr().out

    made = [cloud.tunnels, cloud.policies, cloud.apps, cloud.records]
    assert [len(items) for items in made] == [1, 1, 1, 1]


def _source() -> str:
    from .machine import SOURCE

    return str(SOURCE)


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


def test_doctor_names_the_fix_for_each_fault(machine, capsys):
    assert machine.doctor() == 1
    assert "run `tether setup`" in capsys.readouterr().out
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
    expect("FAIL  front door", "run `tether setup` again")
    machine.set_tailnet(tailnet_status("127.0.0.1", login="other@example.com"))
    expect("FAIL  front door", "tether setup --email")
    machine.set_tailnet(tailnet_status("127.0.0.1"))

    hub_env.chmod(0o644)
    expect("FAIL  hub settings", f"chmod 600 {hub_env}")
    hub_env.chmod(0o600)

    hub_env.write_text(good_env.replace("TETHER_NEXUS_SECRET=", "TETHER_NEXUS_SECRET=x"))
    expect("FAIL  hub to nexus", "pairing")
    hub_env.write_text(good_env)

    serve.write_text("{}")
    expect("FAIL  tailscale serve", "run `tether setup` again")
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

    assert "TETHER_SETUP_HUB_PORT" in capsys.readouterr().out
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
    assert "run `tether setup` again" in capsys.readouterr().out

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
    ],
    ids=["tunnel", "policy"],
)
def test_a_tunnel_or_policy_setup_did_not_record_is_left_alone(machine, cloud, capsys, existing):
    for name, items in existing.items():
        setattr(cloud, name, [dict(item) for item in items])

    assert machine.setup(*CLOUDFLARE, transport=cloud.transport) == 1

    output = capsys.readouterr().out
    assert "id theirs" in output and "delete it" in output
    assert cloud.writes() == []


@pytest.mark.parametrize("lost_call", ["POST .*/cfd_tunnel", "POST .*/access/policies"])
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
