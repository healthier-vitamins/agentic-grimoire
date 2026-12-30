"""`tether doctor`: check each link of the chain, and name the fix for what is broken.

    programs ─▶ Tailscale ─▶ settings files ─▶ services ─▶ nexus ─▶ hub ─▶ front door

Each check returns what it found, or raises SetupError with the fix. Setup runs the same
checks, so the two never disagree about what "working" means.
"""

import hashlib
import shutil
import socket
import stat
from collections.abc import Callable
from pathlib import Path

import httpx

from tether import web_search as web_search_module
from tether.devices import load_devices
from tether.host import is_active, is_holding, is_lingering, is_listening, loaded_by
from tether.install import PRIVATE_FILE_MODE, ROLES_BY_MODE, Install, SetupError, env_values
from tether.probes import NEXUS_CHECK_PATH, ask_hub_about_nexus, http_answer, list_tools
from tether.tailscale import Tailnet, own_host, read_tailnet, serve_target

__all__ = [
    "check_hub",
    "check_nexus",
    "check_nexus_link",
    "check_program",
    "check_public_door",
    "check_tailnet",
    "check_web_facts",
    "hub_local_url",
    "is_behind",
    "nexus_url",
    "run_doctor",
    "service_fingerprint",
]

PROGRAM_FIXES = {
    "uv": "install uv: https://docs.astral.sh/uv/getting-started/installation/",
    "cloudflared": "install cloudflared: https://pkg.cloudflare.com/index.html",
}
TUNNEL_DOWN_STATUSES = (502, 530)  # Cloudflare's answers when no cloudflared is connected
# shortcut: cloudflared reads its token from its file, so only the file's time can show a change.
# A clock stepped back by more than this fails a healthy tunnel, and a file changed this soon
# after the start passes; raise it if time sync steps the clock further.
CLOCK_STEP_TOLERANCE_SECONDS = 5

type Check = Callable[[], str]


def run_doctor(install: Install, transport: httpx.BaseTransport | None = None) -> int:
    """0 when every check passes, 1 otherwise. A check that needs a failed one is left out,
    so each fault is reported once, at its cause.
    """
    state = install.read_state()
    if state.get("mode") not in ROLES_BY_MODE:
        print(f"  FAIL  setup: {install.name} has not been set up on this computer")
        print("        you: run `bin/tether setup` from the tether plugin folder")
        return 1
    if state.get("is_off"):
        print(f"  FAIL  setup: {install.name} is switched off")
        print("        you: run `tether setup` to turn it back on")
        return 1
    print(f"tether doctor: {state['mode']} setup in {install.config_dir}")
    failures = 0
    broken: set[str] = set()  # the checks that failed, or were left out
    for name, needs, check in _checks(install, state, transport):
        if broken.intersection(needs):
            broken.add(name)
            continue
        try:
            print(f"  ok    {name}: {check()}")
        except SetupError as error:
            broken.add(name)
            failures += 1
            print(f"  FAIL  {name}: {error}")
            print(f"        you: {error.you or 'run setup again'}")
    print("Everything works." if failures == 0 else f"{failures} check(s) failed.")
    return 1 if failures else 0


def _checks(
    install: Install, state: dict, transport: httpx.BaseTransport | None
) -> list[tuple[str, tuple[str, ...], Check]]:
    """(name, needs, check) in the order a request travels, for the services this mode runs.

    `needs` names the earlier checks this one cannot pass without.
    """
    mode = state["mode"]
    roles = ROLES_BY_MODE[mode]
    checks: list[tuple[str, tuple[str, ...], Check]] = []

    def add(name: str, check: Check, *needs: str) -> None:
        checks.append((name, needs, check))

    add("uv", lambda: check_program("uv"))
    add("tether command", lambda: _check_command(state))
    if "nexus" in roles:
        add("scout", check_web_facts)
    if "cloudflared" in roles:
        add("cloudflared", lambda: check_program("cloudflared"))
    add("linger", _check_linger)
    if mode != "cloudflare":
        add("Tailscale", lambda: _describe(check_tailnet(mode)))
    for role in roles:
        add(f"{role} settings", lambda role=role: _check_settings(install, role))
    unit_needs = {"nexus": ["scout"], "hub": [], "cloudflared": ["cloudflared"]}
    if mode == "split-home":
        unit_needs["nexus"].append("Tailscale")  # nexus listens on the tailnet address
    for role in roles:
        needs = (f"{role} settings", *unit_needs[role])
        add(install.unit(role), lambda role=role: _check_service(install, role), *needs)
    if "nexus" in roles:
        add("nexus", lambda: check_nexus(nexus_url(install)), install.unit("nexus"))
    if "hub" in roles:
        add("hub", lambda: check_hub(hub_local_url(install)), install.unit("hub"))
        way_to_nexus = "Tailscale" if mode == "split-server" else "nexus"
        add("hub to nexus", lambda: check_nexus_link(install), "hub", way_to_nexus)
    if mode == "tailscale":
        add("tailscale serve", lambda: _check_serve(install), "Tailscale")
        needs = ("hub to nexus", "tailscale serve")  # it says the hub offers web_search
        add("front door", lambda: _check_tailnet_door(install, state), *needs)
    if "cloudflared" in roles:
        needs = ("hub", install.unit("cloudflared"))
        add("front door", lambda: _check_published(state, transport), *needs)
    return checks


def check_program(program: str) -> str:
    found = shutil.which(program)
    if found is None:
        raise SetupError(f"{program} is not installed", you=PROGRAM_FIXES.get(program, ""))
    return found


def _check_command(state: dict) -> str:
    command = state.get("command", "")
    if not command or not Path(command).is_file():
        raise SetupError(
            "the installed tether command is gone",
            you="run `bin/tether setup` from the tether plugin folder",
        )
    return command


def check_web_facts() -> str:
    path = web_search_module.DEFAULT_WEB_FACTS_PATH
    if not path.is_file():
        raise SetupError(
            f"scout's web_facts.py is not at {path}",
            you="install the scout plugin and run `scout setup`, then run this again",
        )
    return str(path)


def _check_linger() -> str:
    if not is_lingering():
        raise SetupError(
            "services stop when you log out and do not start at boot",
            you="run `loginctl enable-linger`",
        )
    return "services keep running after logout"


def check_tailnet(mode: str) -> Tailnet:
    """This machine on the tailnet, fit for this mode. Tailscale sign-in needs more of it."""
    tailnet = read_tailnet()
    if mode != "tailscale":
        return tailnet
    if tailnet.tagged:
        raise SetupError(
            "this computer is a tagged Tailscale device, so Tailscale names no user for it",
            you="sign it in as your own user, or choose a Cloudflare setup",
        )
    if not tailnet.magic_dns or not tailnet.dns_name:
        raise SetupError(
            "MagicDNS is off, so this computer has no tailnet name",
            you="turn MagicDNS on in the Tailscale admin console, under DNS",
        )
    return tailnet


def _describe(tailnet: Tailnet) -> str:
    return f"connected as {tailnet.login or 'a tagged device'} ({tailnet.address})"


def _check_settings(install: Install, role: str) -> str:
    paths = [install.settings_path(role)]
    if role == "hub":
        paths.append(install.config_dir / "devices.toml")
    for path in paths:
        if not path.is_file():
            raise SetupError(f"{path} is missing", you="run setup again")
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode != PRIVATE_FILE_MODE:
            raise SetupError(
                f"{path} has mode {mode:o}; only you should be able to read it",
                you=f"run `chmod 600 {path}`",
            )
    if role == "hub":
        _check_devices(install.config_dir / "devices.toml")
    return ", ".join(path.name for path in paths)


def _check_devices(path: Path) -> None:
    """The hub reads this file on every call, so one typo there stops every search."""
    try:
        load_devices(path)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise SetupError(
            f"{path} cannot be read ({type(error).__name__}: {error})",
            you="correct that file; every device needs a [name] line and a service_token",
        ) from None


def _check_service(install: Install, role: str) -> str:
    unit = install.unit(role)
    if not install.unit_path(role).is_file():  # e.g. setup stopped with cloudflared taken down
        raise SetupError("the service is not there", you="run setup again")
    if role != "cloudflared":
        _require_own_port(install, role)
    if not is_active(unit):
        raise SetupError(
            "the service is not running",
            you=f"run `systemctl --user restart {unit}`; if it stops again, read"
            f" `journalctl --user -u {unit} -n 50`",
        )
    settings = install.settings_path(role).read_text()
    if is_behind(install, role, install.unit_path(role).read_text(), settings):
        raise SetupError(
            "the service was not started with the settings, scout and tether code here now",
            you="run setup again to restart it",
        )
    return "running"


def _require_own_port(install: Install, role: str) -> None:
    """A service that lost its port starts over and over, so a restart cannot help."""
    try:
        url = httpx.URL(nexus_url(install) if role == "nexus" else hub_local_url(install))
        address, port = url.host, url.port or 80
        is_lost = is_listening(address, port) and not is_holding(install.unit(role), address, port)
    except (OSError, httpx.InvalidURL):  # edited by hand to no real address
        return
    if is_lost:
        raise SetupError(
            f"another program holds port {port} on {address}, which this service needs",
            you=_free_the_port(port, f"TETHER_SETUP_{role.upper()}_PORT"),
        )


def _free_the_port(port: int, variable: str) -> str:
    return (
        f"find it with `sudo ss -ltnp 'sport = :{port}'` and stop it, or run setup again"
        f" with {variable}=<another port>"
    )


def is_behind(install: Install, role: str, unit_text: str, settings: str) -> bool:
    """Whether a running service has to be restarted to hold what is here now: setup last
    started it with another unit, settings or code; or its process holds other values than its
    settings file. cloudflared reads its token from the file, so there the file must not have
    changed after the process started.
    """
    state = install.read_state()
    wanted = service_fingerprint(role, unit_text, settings, state.get("installed_source", ""))
    if state.get("running", {}).get(install.unit(role)) != wanted:
        return True
    path = install.settings_path(role)
    loaded = loaded_by(install.unit(role))
    if loaded is None or not path.is_file():
        return True
    started, environment = loaded
    if role == "cloudflared":
        return path.stat().st_mtime > started + CLOCK_STEP_TOLERANCE_SECONDS
    return any(environment.get(name) != value for name, value in env_values(settings).items())


def service_fingerprint(role: str, unit_text: str, settings: str, installed_source: str) -> str:
    """Changes when a service has to be restarted to take something in."""
    scout_code = ""
    if role == "nexus":  # it loads scout's search code once, when it starts
        web_facts = web_search_module.DEFAULT_WEB_FACTS_PATH
        for path in (web_facts, web_facts.parent.parent / "gate/web_gate.py"):
            if path.is_file():
                scout_code += path.read_text()
    content = f"{unit_text}{settings}{installed_source}{scout_code}"
    return hashlib.sha256(content.encode()).hexdigest()


def nexus_url(install: Install) -> str:
    address = install.read_env("nexus").get("TETHER_NEXUS_BIND", "127.0.0.1")
    port = install.read_env("nexus").get("TETHER_NEXUS_PORT", str(install.nexus_port))
    return f"http://{address}:{port}/mcp"


def hub_local_url(install: Install) -> str:
    port = install.read_env("hub").get("TETHER_HUB_PORT", str(install.hub_port))
    return f"http://127.0.0.1:{port}/mcp"


def check_nexus(url: str) -> str:
    """nexus refuses a caller with no secret: 401, or 403 from an address that is not the hub."""
    status, detail = http_answer(url)
    if status not in (401, 403):
        raise SetupError(
            f"no nexus server answers at {url} ({status or detail})",
            you="read the nexus service's `journalctl --user` log",
        )
    return f"answers at {url} and refuses strangers"


def check_hub(url: str) -> str:
    status, detail = http_answer(url)
    if status != 401:
        raise SetupError(
            f"the hub at {url} should refuse a request with no sign-in, got {status or detail}",
            you="read the hub service's `journalctl --user` log",
        )
    return f"answers at {url} and refuses strangers"


def check_nexus_link(install: Install) -> str:
    """The running hub tries nexus with what it holds now, which the files may not."""
    settings = install.read_env("hub")
    url = hub_local_url(install).removesuffix("/mcp") + NEXUS_CHECK_PATH
    status, problem = ask_hub_about_nexus(url, settings.get("TETHER_NEXUS_SECRET", ""))
    if status == 200:
        return "nexus accepts the hub and offers web_search"
    if status == 401:
        raise SetupError(
            "the running hub holds another nexus secret than hub.env",
            you="run setup again to restart it",
        )
    if status == 403:
        raise SetupError(
            f"the hub refuses every search: {problem}",
            you='give it a [nexus] table with offers = ["web_search"]',
        )
    if install.read_state().get("mode") == "split-server":
        advice = (
            "check that the home computer is on and on Tailscale; if its pairing line"
            f" changed, delete {install.env_path('hub')} here, run setup again and paste"
            " the new one"
        )
    else:
        journal = f"journalctl --user -u {install.unit('nexus')} -n 50"
        advice = f"run setup again; if it stays, read `{journal}`"
    nexus = settings.get("TETHER_NEXUS_URL", "")
    raise SetupError(f"the hub cannot use nexus at {nexus} ({problem or status})", you=advice)


def _check_serve(install: Install) -> str:
    port = install.serve_port
    state = install.read_state()
    wanted = f"http://127.0.0.1:{install.hub_port}"
    found, is_named = serve_target(port, read_tailnet().dns_name)
    if found == wanted and is_named:
        return f"port {port} forwards to the hub"
    # setup replaces an entry it recorded, and fills a free port
    is_ours = (state.get("served_port"), state.get("served_target")) == (port, found)
    under = "" if is_named or not found else " under an old name of this computer"
    raise SetupError(
        f"tailscale serve port {port} forwards to {found or 'nothing'}{under}",
        you="run setup again"
        if is_ours or not found
        else f"turn that entry off yourself: `tailscale serve --http={port} off`",
    )


def _check_tailnet_door(install: Install, state: dict) -> str:
    """Signs in the way the owner's other devices do, and lists the tools. No search."""
    host = install.read_env("hub").get("TETHER_TAILSCALE_HOST", "")
    tailnet = read_tailnet()
    wanted = own_host(tailnet.dns_name, install.serve_port)
    if host != wanted:
        raise SetupError(
            f"the hub expects the name {host}, but this computer is now {wanted}",
            you="run setup again",
        )
    if tailnet.login.casefold() != state.get("owner", "").casefold():
        raise SetupError(
            f"this computer is signed in to Tailscale as {tailnet.login or 'a tagged device'},"
            f" but the owner is {state.get('owner')}",
            you="run setup again with `--email` and the login you use now",
        )
    url = f"http://{host}/mcp"
    try:
        tools = list_tools(url)
    except Exception as error:  # the MCP client raises many kinds, some grouped
        # The hub answered behind this door, so with the name right the door leads elsewhere.
        is_name_right = tailnet.address in _addresses_of(tailnet.dns_name)
        if is_name_right and is_listening(tailnet.address, install.serve_port):
            raise SetupError(
                f"something other than the hub answers at {url} ({type(error).__name__}), so"
                f" another program probably holds port {install.serve_port}",
                you=_free_the_port(install.serve_port, "TETHER_SETUP_SERVE_PORT"),
            ) from None
        raise SetupError(
            f"signing in at {url} failed ({type(error).__name__})",
            you="check that MagicDNS is on here: `tailscale set --accept-dns=true`",
        ) from None
    if "web_search" not in tools:
        raise SetupError(f"{url} does not offer web_search", you="run setup again")
    return f"{url} lets you in and offers web_search"


def _addresses_of(name: str) -> set[str]:
    """The IPv4 addresses this computer finds for a name; none when it does not resolve."""
    try:
        return {str(entry[4][0]) for entry in socket.getaddrinfo(name, None, socket.AF_INET)}
    except OSError:
        return set()


def _check_published(state: dict, transport: httpx.BaseTransport | None) -> str:
    if not state.get("hostname"):
        raise SetupError(
            "the hub was never published on Cloudflare",
            you="run setup again with CLOUDFLARE_API_TOKEN set",
        )
    return check_public_door(state["hostname"], transport)


def check_public_door(hostname: str, transport: httpx.BaseTransport | None = None) -> str:
    """Cloudflare Access must answer 401 and say where to sign in (managed OAuth)."""
    url = f"https://{hostname}/mcp"
    status, detail = http_answer(url, transport)
    if status == 401 and "resource_metadata" in detail:
        return f"{url} asks for a sign-in"
    if status == 0:
        raise SetupError(
            f"{url} does not answer ({detail})",
            you="a new DNS name takes a few minutes; then check again",
        )
    if status in TUNNEL_DOWN_STATUSES:
        raise SetupError(
            f"Cloudflare answers {status}: the tunnel is not connected",
            you="restart the cloudflared service and read its `journalctl --user` log",
        )
    if status < 300:
        raise SetupError(
            f"{url} answers without any sign-in",
            you="stop the cloudflared service, then run setup again with an API token",
        )
    raise SetupError(
        f"{url} answers {status}, not Cloudflare Access's sign-in request",
        you="run setup again with CLOUDFLARE_API_TOKEN set, to repair the Access app",
    )
