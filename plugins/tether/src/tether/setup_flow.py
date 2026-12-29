"""`tether setup`: ask what is not known yet, check each link, make what is missing.

    answers ─▶ refuse what setup did not make ─▶ requirements ─▶ tether command
            ─▶ Cloudflare tunnel and sign-in ─▶ settings ─▶ nexus and hub
            ─▶ Cloudflare way in, cloudflared ─▶ tailscale serve ─▶ one real search
            ─▶ how to connect

The public name never leads to a port the hub does not hold: cloudflared is taken down before
the hub restarts, and the tunnel rule moves only once the hub holds its port.

Each step looks before it acts: a rerun changes nothing that is already right, and a run
that stopped half way carries on. With --plan every step only looks.
"""

import argparse
import asyncio
import os
import secrets
import shutil
import socket
from pathlib import Path

import httpx

from tether import web_search as web_search_module
from tether.answers import Answers, collect_answers
from tether.cloudflare import (
    CloudflareAPI,
    Publication,
    leftovers,
    open_publication,
    prepare_publication,
)
from tether.doctor import (
    check_hub,
    check_nexus,
    check_nexus_link,
    check_program,
    check_public_door,
    check_tailnet,
    check_web_facts,
    hub_local_url,
    is_behind,
    nexus_url,
    service_fingerprint,
)
from tether.host import (
    enable_and_restart,
    is_active,
    is_holding,
    is_lingering,
    is_listening,
    remove_unit,
    render_unit,
    require_linux_with_systemd,
    require_unit_path,
    unit_source,
)
from tether.install import (
    ROLES,
    ROLES_BY_MODE,
    Install,
    SetupError,
    is_written,
    write_private_file,
)
from tether.menu import ask
from tether.probes import wait_until, web_search
from tether.settings import settings_files
from tether.tailscale import (
    Tailnet,
    read_tailnet,
    resolve_address,
    serve_off,
    serve_on,
    serve_target,
)
from tether.uv_tool import install_tool, source_digest, source_folder, tool_command

__all__ = ["run_setup"]

TEST_QUERY = "Python programming language official site"
SEARCH_PROGRAMS = ("claude", "codex", "node", "docker")  # what web_facts runs on nexus
SYSTEM_PATH_FOLDERS = ("/usr/local/bin", "/usr/bin", "/bin")
HEALTH_WAIT_SECONDS = 60
PUBLIC_WAIT_SECONDS = 90  # a new DNS name and tunnel take a moment


def run_setup(
    arguments: argparse.Namespace,
    install: Install,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """0 done, 1 stopped at a fault, 130 the user left. `transport` stands in for Cloudflare."""
    # taken out of the environment so that no program setup starts after this can see it
    api_token = os.environ.pop("CLOUDFLARE_API_TOKEN", "")
    try:
        require_linux_with_systemd()
        _refuse_what_setup_did_not_make(install)
        answers = collect_answers(arguments, install)
        setup = _Setup(install, answers, arguments.plan, api_token, transport)
        setup.run()
    except SetupError as error:
        _say_stopped(str(error), error.you)
        return 1
    except OSError as error:
        _say_stopped(str(error), "")
        return 1
    except KeyboardInterrupt:
        print("\nLeft setup. Run the same command again to carry on.")
        return 130
    return 0


def _say_stopped(message: str, you: str) -> None:
    print(f"  FAIL  {message}")
    if you:
        print(f"        you: {you}")
    print("Setup stopped here. Fix this and run the same command again.")


def _refuse_what_setup_did_not_make(install: Install) -> None:
    foreign = install.foreign_files()
    for role in ROLES:
        source = unit_source(install.unit(role))
        is_elsewhere = source and Path(source).resolve() != install.unit_path(role).resolve()
        if is_elsewhere:
            foreign.append(Path(source))
    if foreign:
        found = ", ".join(str(path) for path in foreign)
        raise SetupError(
            f"a tether that setup did not make is already here: {found}. Nothing was changed.",
            you="keep using it, or move those files away yourself before running setup",
        )


class _Setup:
    """One run. `run` is the whole flow; each method is one step, and only looks under --plan."""

    def __init__(
        self,
        install: Install,
        answers: Answers,
        is_plan: bool,
        api_token: str,
        transport: httpx.BaseTransport | None,
    ):
        self.install = install
        self.answers = answers
        self.is_plan = is_plan
        self.api_token = api_token
        self.transport = transport
        self.roles = ROLES_BY_MODE[answers.mode]
        self.tailnet: Tailnet | None = None
        self.command = ""
        self.new_secret = secrets.token_urlsafe(32)  # used only when none is saved

    def run(self) -> None:
        heading = "What `tether setup` would do" if self.is_plan else "tether setup"
        print(f"{heading} ({self.answers.mode}, {self.install.config_dir})")
        self.check_requirements()
        self.remember_answers()
        self.install_command()
        publication = None
        if "cloudflared" in self.roles:
            publication = self.prepare_cloudflare()
        settings = settings_files(self.install, self.answers, self.tailnet, self.new_secret)
        self.remove_services(settings)
        self.write_settings(settings)
        self.start_servers()
        if "cloudflared" in self.roles:
            self.open_tunnel(publication)
        self.set_tailnet_door()
        self.try_one_search()
        self.say_what_is_left_at_cloudflare()
        self.say_how_to_connect()

    def check_requirements(self) -> None:
        """Everything that could stop setup, before it changes anything."""
        self._say("ok", "uv", check_program("uv"))
        require_unit_path(Path.home())
        require_unit_path(tool_command())
        self._say_if_not_on_path(tool_command().parent)
        if "nexus" in self.roles:
            self._say("ok", "scout", check_web_facts())
        if "cloudflared" in self.roles:
            self._say("ok", "cloudflared", check_program("cloudflared"))
        if self.answers.mode != "cloudflare":
            self.tailnet = check_tailnet(self.answers.mode)
            self._say("ok", "Tailscale", f"connected ({self.tailnet.address})")
        if self.answers.mode == "split-home":
            address = resolve_address(self.answers.server)
            self._say("ok", "server", f"{self.answers.server} is at {address}")
        if self.answers.mode == "tailscale":
            self._require_free_serve_port()
        self._require_no_other_command()
        is_one_port = self.install.hub_port == self.install.nexus_port
        if is_one_port and {"nexus", "hub"} <= set(self.roles):
            raise SetupError(
                f"the hub and nexus cannot share port {self.install.hub_port}",
                you="change TETHER_SETUP_HUB_PORT or TETHER_SETUP_NEXUS_PORT",
            )
        for role, address, port in self._listening_ports():
            unit = self.install.unit(role)
            is_taken = not is_holding(unit, address, port) and not _is_port_free(address, port)
            if is_taken:
                variable = f"TETHER_SETUP_{role.upper()}_PORT"
                raise SetupError(
                    f"port {port} on {address} is already in use",
                    you=f"stop what uses it, or rerun with {variable}=<another port>",
                )
        if is_lingering():
            self._say("ok", "linger", "services keep running after logout")
        else:
            self._say("todo", "linger", "services will stop when you log out")
            print("        you: run `loginctl enable-linger`")

    def _say_if_not_on_path(self, folder: Path) -> None:
        """uv puts `tether` in a folder that a shell may not search."""
        searched = [Path(entry) for entry in os.environ.get("PATH", "").split(os.pathsep)]
        if folder not in searched:
            self._say("todo", "PATH", f"{folder} is not on it, so `tether` is not found by name")
            print("        you: run `uv tool update-shell`, then open a new terminal")

    def _require_no_other_command(self) -> None:
        command = tool_command()
        is_ours = "installed_source" in self.install.read_state()
        if source_folder() and command.exists() and not is_ours:
            raise SetupError(
                f"{command} is already there and setup did not install it",
                you="remove it yourself, e.g. `uv tool uninstall tether`, then rerun",
            )

    def _require_free_serve_port(self) -> None:
        """The port is free, or holds the entry an earlier run recorded as ours."""
        assert self.tailnet is not None
        port = self.install.serve_port
        found, _ = serve_target(port, self.tailnet.dns_name)
        state = self.install.read_state()
        is_ours = (state.get("served_port"), state.get("served_target")) == (port, found)
        if found and not is_ours:
            raise SetupError(
                f"tailscale serve port {port} already forwards to {found}",
                you="rerun with TETHER_SETUP_SERVE_PORT=<another port>",
            )
        # behind an entry of ours the listener is tailscaled itself, so only a new port is checked
        if not found and is_listening(self.tailnet.address, port):
            raise SetupError(
                f"port {port} on {self.tailnet.address} is already in use",
                you="stop what uses it, or rerun with TETHER_SETUP_SERVE_PORT=<another port>",
            )

    def _listening_ports(self) -> list[tuple[str, str, int]]:
        """(role, address, port) each server of this mode will listen on."""
        ports = []
        if "nexus" in self.roles:
            address = "127.0.0.1"
            if self.answers.mode == "split-home" and self.tailnet:
                address = self.tailnet.address
            ports.append(("nexus", address, self.install.nexus_port))
        if "hub" in self.roles:
            ports.append(("hub", "127.0.0.1", self.install.hub_port))
        return ports

    def remember_answers(self) -> None:
        """First write of all: it marks the config folder as setup's own."""
        if self.is_plan:
            return
        self.install.write_state(
            mode=self.answers.mode,
            owner=self.answers.owner,
            server=self.answers.server,
            ports=self.install.ports,
        )

    def install_command(self) -> None:
        """`uv tool install` gives a command that stays when the plugin updates."""
        command = tool_command()
        self.command = str(command)
        state = self.install.read_state()
        source = source_folder()
        if source is None:
            if not command.is_file():
                raise SetupError(
                    "the tether command is not installed",
                    you="run `bin/tether setup` from the tether plugin folder",
                )
            self._say("ok", "tether command", self.command)
            return
        digest = source_digest(source)
        if command.exists() and state.get("installed_source") == digest:
            self._say("ok", "tether command", self.command)
        elif self.is_plan:
            self._say("would", "tether command", f"`uv tool install` from {source}")
        else:
            # said first, so a stop during the install leaves the command known as ours
            self.install.write_state(installed_source="", command=self.command)
            install_tool(source)
            self.install.write_state(installed_source=digest)
            self._say("done", "tether command", self.command)

    def prepare_cloudflare(self) -> Publication | None:
        """The tunnel and the sign-in, with no way in yet. None when there is nothing to do:
        an earlier run finished publishing this hostname, owner and hub port.
        """
        state = self.install.read_state()
        url = f"https://{self.answers.hostname}/mcp"
        is_same = state.get("published") == self._published_answers()
        is_finished = is_same and not state.get("is_publishing")
        if is_finished and self.install.token_path.is_file() and not self.api_token:
            self._say("ok", "Cloudflare", f"{url} is already published")
            return None
        if self.is_plan:
            self._say(
                "would",
                "Cloudflare",
                f"make a tunnel, an Access app and a DNS name for {url}; needs an API token",
            )
            return None
        token = self.api_token or ask(
            "Cloudflare API token (hidden, used once, not saved)",
            "the CLOUDFLARE_API_TOKEN variable",
            secret=True,
        )
        api = CloudflareAPI(token, self.transport)
        if not is_same:  # if this run stops, the next one publishes again, whatever it answers
            self.install.write_state(is_publishing=True)
        publication = prepare_publication(
            api,
            self.install.name,
            self.answers.hostname,
            self.answers.owner,
            made=state.get("cloudflare_made", {}),
            save_made=lambda made: self.install.write_state(cloudflare_made=made),
        )
        self.install.write_state(
            hostname=self.answers.hostname,
            team_domain=publication.team_domain,
            mcp_audience=publication.mcp_audience,
        )
        return publication

    def _published_answers(self) -> list:
        """What a change of which sends setup back to Cloudflare, as the state keeps it."""
        return [self.answers.hostname, self.answers.owner, self.install.hub_port]

    def remove_services(self, settings: dict[Path, str]) -> None:
        """What must be down before settings change, cloudflared first: the services this mode
        does not use, and the tunnel when the hub is about to restart, so that the public name
        never leads to a port the hub does not hold. `open_tunnel` brings it back.
        """
        for role in reversed(ROLES):
            if role not in self.roles and self.install.unit_path(role).is_file():
                self._remove_service(role, "this mode does not use it")
        if "cloudflared" in self.roles and self.install.unit_path("cloudflared").is_file():
            *_, is_hub_current = self._wanted_service("hub", settings[self.install.env_path("hub")])
            if not is_hub_current:
                self._remove_service("cloudflared", "it comes back once the hub is ready")

    def write_settings(self, files: dict[Path, str]) -> None:
        for path, content in files.items():
            if is_written(path, content):
                self._say("ok", path.name, str(path))
            elif self.is_plan:
                self._say("would", path.name, f"write {path} (mode 600)")
            else:
                write_private_file(path, content)
                self._say("done", path.name, f"wrote {path} (mode 600)")

    def start_servers(self) -> None:
        """nexus and the hub, each holding its port before anything points at it."""
        for role in ("nexus", "hub"):
            if role in self.roles:
                self._start_service(role)
        if self.is_plan:
            return
        checks = {
            "nexus": lambda: check_nexus(nexus_url(self.install)),
            "hub": lambda: check_hub(hub_local_url(self.install)),
        }
        for role, address, port in self._listening_ports():
            self._wait_for(role, address, port, checks[role])

    def open_tunnel(self, publication: Publication | None) -> None:
        """Only now that the hub holds its port: the tunnel rule, the DNS name, cloudflared."""
        if publication:
            open_publication(publication, self.install.hub_port)
            write_private_file(self.install.token_path, publication.tunnel_token + "\n")
            published = self.install.read_state().get("published")
            if published and published[0] != self.answers.hostname:
                self._say_left_at_cloudflare(published[0])  # said before it is forgotten
            self.install.write_state(published=self._published_answers(), is_publishing=False)
            url = f"https://{self.answers.hostname}/mcp"
            self._say("done", "Cloudflare", f"{url}, only {self.answers.owner} may sign in")
        self._start_service("cloudflared")

    def _start_service(self, role: str) -> None:
        """Restarts only when the unit, its settings or the installed code changed."""
        unit = self.install.unit(role)
        path = self.install.unit_path(role)
        settings_path = self.install.settings_path(role)
        settings = settings_path.read_text() if settings_path.is_file() else ""
        text, fingerprint, is_current = self._wanted_service(role, settings)
        if is_current:
            self._say("ok", unit, "running")
            return
        if self.is_plan:
            self._say("would", unit, f"write {path} and start it")
            return
        write_private_file(path, text)
        enable_and_restart(unit)
        running = self.install.read_state().get("running", {})
        self.install.write_state(running=running | {unit: fingerprint})
        self._say("done", unit, "started")

    def _wanted_service(self, role: str, settings: str) -> tuple[str, str, bool]:
        """(unit text, fingerprint, whether exactly that runs now) of a role with these settings."""
        unit = self.install.unit(role)
        path = self.install.unit_path(role)
        state = self.install.read_state()
        text = self._unit_text(role, state)
        installed_source = state.get("installed_source", "")
        fingerprint = service_fingerprint(role, text, settings, installed_source)
        is_current = (
            path.is_file()
            and path.read_text() == text
            and is_active(unit)
            and not is_behind(self.install, role, text, settings)
        )
        return text, fingerprint, is_current

    def _unit_text(self, role: str, state: dict) -> str:
        if role == "cloudflared":
            command = [
                shutil.which("cloudflared") or "cloudflared",
                "--no-autoupdate",
                "tunnel",
                "run",
                "--token-file",
                str(self.install.token_path),
            ]
            return render_unit("tether tunnel to Cloudflare", command)
        search_path = ""
        if role == "nexus":
            search_path = _search_path(state.get("search_path", ""))
            if not self.is_plan:
                self.install.write_state(search_path=search_path)
        return render_unit(
            f"tether {role}", [self.command, role], self.install.env_path(role), search_path
        )

    def _remove_service(self, role: str, why: str) -> None:
        unit = self.install.unit(role)
        if self.is_plan:
            self._say("would", unit, f"stop and remove it; {why}")
            return
        remove_unit(unit, self.install.unit_path(role))
        self._say("done", unit, f"removed; {why}")

    def _wait_for(self, role: str, address: str, port: int, check) -> None:
        """Waits until the role's own service holds its port and answers as it should."""
        unit = self.install.unit(role)

        def is_healthy() -> bool:
            try:
                check()
            except SetupError:
                return False
            return is_holding(unit, address, port)

        wait_until(is_healthy, HEALTH_WAIT_SECONDS)
        detail = check()  # raises with the reason if it never came up
        if not is_holding(unit, address, port):
            raise SetupError(
                f"{unit} does not hold port {port} on {address}: another program answers there",
                you=f"stop that program, or read `journalctl --user -u {unit} -n 50`",
            )
        self._say("ok", role, detail)

    def set_tailnet_door(self) -> None:
        """Leaves the one `tailscale serve` entry this mode needs, and none of our old ones.

        An entry is ours when the state holds its port and target, e.g.
        served_port=8099, served_target="http://127.0.0.1:8098".
        """
        state = self.install.read_state()
        port, target = state.get("served_port"), state.get("served_target")
        wanted = None
        if self.answers.mode == "tailscale":
            wanted = (self.install.serve_port, self._hub_target())
        if port and target and (port, target) != wanted:
            self._remove_serve_entry(port, target)
        if wanted:
            self._add_serve_entry(*wanted)

    def _remove_serve_entry(self, port: int, target: str) -> None:
        try:
            dns_name = (self.tailnet or read_tailnet()).dns_name
            found, is_named = serve_target(port, dns_name)
        except SetupError as error:
            if self.answers.mode == "tailscale":
                raise
            # leaving Tailscale must not need it: the port stays saved, for a later run
            self._say("todo", "tailscale serve", f"port {port} may still forward here; {error}")
            print("        you: connect Tailscale and run the same command again, or run")
            print(f"             `tailscale serve --http={port} off`")
            return
        if found == target:
            if self.is_plan:
                self._say("would", "tailscale serve", f"turn port {port} off")
                return
            if not is_named:
                serve_on(port, target)  # `off` only finds an entry under the present name
            serve_off(port)
            self._say("done", "tailscale serve", f"port {port} off")
        if not self.is_plan:
            self.install.write_state(served_port=None, served_target=None)

    def _add_serve_entry(self, port: int, target: str) -> None:
        assert self.tailnet is not None
        found, is_named = serve_target(port, self.tailnet.dns_name)
        if found == target and is_named:
            self._say("ok", "tailscale serve", f"port {port} forwards to the hub")
        elif self.is_plan:
            self._say("would", "tailscale serve", f"forward port {port} to the hub")
        else:
            # written first, so a stop between the two still leaves the entry known as ours
            self.install.write_state(served_port=port, served_target=target)
            serve_on(port, target)
            self._say("done", "tailscale serve", f"port {port} forwards to the hub")

    def _hub_target(self) -> str:
        return f"http://127.0.0.1:{self.install.hub_port}"

    def try_one_search(self) -> None:
        """One real search, through the front door where setup can sign in there."""
        if self.is_plan:
            self._say("would", "test search", f"run one search for {TEST_QUERY!r}")
            return
        print("        running one real search; this can take a few minutes")
        if self.answers.mode == "tailscale":
            assert self.tailnet is not None
            url = f"http://{self.tailnet.dns_name}:{self.install.serve_port}/mcp"
            self._search_through(url, lambda: web_search(url, TEST_QUERY))
        elif self.answers.mode == "split-home":
            # nexus admits only the server, so the search runs in this process
            def search_here() -> str:
                search = web_search_module.owners_search(web_search_module.DEFAULT_WEB_FACTS_PATH)
                return asyncio.run(search(TEST_QUERY, 3))

            self._search_through("scout", search_here)
        else:
            settings = self.install.read_env("hub")
            url = settings["TETHER_NEXUS_URL"]
            check_nexus_link(self.install)
            self._search_through(
                url, lambda: web_search(url, TEST_QUERY, settings["TETHER_NEXUS_SECRET"])
            )
        if "cloudflared" in self.roles:
            self._check_public_door()

    def _search_through(self, door: str, search) -> None:
        try:
            reply = search()
        except Exception as error:  # the MCP client raises many kinds, some grouped
            raise SetupError(
                f"the test search through {door} failed ({type(error).__name__}: {error})",
                you=f"read why with `journalctl --user -n 50 -u '{self.install.name}-*'`"
                " (on the home computer for nexus), fix it, then run the same command again",
            ) from None
        if "http" not in reply:
            raise SetupError(
                f"the test search through {door} found no links: {reply[:300]}",
                you="run `scout doctor`, then the same command again",
            )
        link_count = sum(1 for line in reply.splitlines() if line.startswith("http"))
        self._say("ok", "test search", f"{link_count} links through {door}")

    def _check_public_door(self) -> None:
        def is_open() -> bool:
            try:
                check_public_door(self.answers.hostname, self.transport)
            except SetupError:
                return False
            return True

        wait_until(is_open, PUBLIC_WAIT_SECONDS)
        self._say("ok", "front door", check_public_door(self.answers.hostname, self.transport))

    def say_what_is_left_at_cloudflare(self) -> None:
        """Once, after a change away from Cloudflare. Setup deletes nothing there."""
        published = self.install.read_state().get("published")
        if "cloudflared" in self.roles or not published:
            return
        self._say_left_at_cloudflare(published[0])
        print(f"             then run `rm {self.install.token_path}`")
        if not self.is_plan:
            self.install.write_state(published=None)

    def _say_left_at_cloudflare(self, hostname: str) -> None:
        self._say("todo", "Cloudflare", f"still there: {leftovers(self.install.name, hostname)}")
        print(f"        you: if no other computer now serves {hostname}, delete them in the")
        print("             dashboard")

    def say_how_to_connect(self) -> None:
        if self.is_plan:
            print("Nothing was changed.")
            return
        if self.answers.mode == "split-home":
            settings = self.install.read_env("nexus")
            address, port = settings["TETHER_NEXUS_BIND"], settings["TETHER_NEXUS_PORT"]
            print("Home computer is ready. Now set up the server:")
            print("  you: run `tether setup --mode split-server` there and paste this secret line.")
            print("       (The first time, run `bin/tether` from the plugin folder there.)")
            print(f"tether-pair:{address}:{port}:{settings['TETHER_NEXUS_SECRET']}")
            return
        if self.answers.mode == "tailscale":
            assert self.tailnet is not None
            url = f"http://{self.tailnet.dns_name}:{self.install.serve_port}/mcp"
        else:
            url = f"https://{self.answers.hostname}/mcp"
        print("tether is ready. To use it from Claude Code:")
        print(f"  claude mcp add --scope user --transport http {self.install.name} {url}")
        if self.answers.mode == "tailscale":
            print(f"It works from devices signed in to your tailnet as {self.answers.owner}.")
            return
        print(f"Then type /mcp in Claude Code and sign in as {self.answers.owner}.")
        print("In claude.ai: Customize > Connectors > Add > Custom > Web, paste the URL,")
        print(f"then Connect and sign in as {self.answers.owner}.")

    def _say(self, status: str, name: str, detail: str) -> None:
        print(f"  {status:<5} {name}: {detail}", flush=True)


def _search_path(saved: str) -> str:
    """PATH for nexus's service, which starts with a bare one and needs the search programs.

    The saved PATH is kept while it still finds everything this shell finds, so a rerun from
    another shell changes nothing. A plugin's cache folder moves on update, so none is used.
    """
    folders = []
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if folder and "/plugins/cache/" not in folder:
            folders.append(folder)
    found = {}
    for program in SEARCH_PROGRAMS:
        path = shutil.which(program, path=os.pathsep.join(folders))
        if path:
            found[program] = str(Path(path).parent)
    if saved and all(shutil.which(program, path=saved) for program in found):
        return saved
    wanted = [*found.values(), str(Path.home() / ".local/bin"), *SYSTEM_PATH_FOLDERS]
    return os.pathsep.join(dict.fromkeys(wanted))


def _is_port_free(address: str, port: int) -> bool:
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((address, port))
        except OSError:
            return False
    return True
