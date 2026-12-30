"""`tether off`: close the way in and stop the services, and keep every setting.

    tailscale serve entry ─▶ cloudflared ─▶ hub ─▶ nexus

The way in goes first, so it never leads to a port the hub has let go. Only what setup's saved
state and unit marker say is ours is touched. `tether setup` turns it all back on.
"""

from tether.host import is_active, remove_unit, require_linux_with_systemd
from tether.install import ROLES, ROLES_BY_MODE, Install, SetupError
from tether.setup_flow import refuse_what_setup_did_not_make
from tether.tailscale import close_port, read_tailnet, serve_target

__all__ = ["run_off"]


def run_off(install: Install) -> int:
    """0 when nothing of this setup runs any more, 1 when it stopped at a fault."""
    try:
        require_linux_with_systemd()
        refuse_what_setup_did_not_make(install)
        state = install.read_state()
        if state.get("mode") not in ROLES_BY_MODE:
            print(f"  FAIL  {install.name} has not been set up on this computer")
            return 1
        print(f"tether off ({state['mode']}, {install.config_dir})")
        _close_tailnet_door(install, state)
        for role in reversed(ROLES):
            _stop_service(install, role)
        install.write_state(is_off=True)
    except (SetupError, OSError) as error:
        print(f"  FAIL  {error}")
        if isinstance(error, SetupError) and error.you:
            print(f"        you: {error.you}")
        print("Something may still be running. Fix this and run `tether off` again.")
        return 1
    published = state.get("published")
    if published:
        print(
            f"  ok    Cloudflare: the tunnel and sign-in for {published[0]} stay in your account,"
        )
        print("        and lead nowhere until you turn tether back on")
    print("tether is off and your settings are kept. `tether setup` turns it back on.")
    return 0


def _close_tailnet_door(install: Install, state: dict) -> None:
    port, target = state.get("served_port"), state.get("served_target")
    if not (port and target):
        return
    try:
        found, is_named = serve_target(port, read_tailnet().dns_name)
        if found == target:
            close_port(port, target, is_named)
    except SetupError as error:
        # the services must still stop, and the port stays saved for the next run
        print(f"  todo  tailscale serve: port {port} may still forward here; {error}")
        print("        you: connect Tailscale and run `tether off` again")
        return
    install.write_state(served_port=None, served_target=None)
    print(f"  done  tailscale serve: port {port} off")


def _stop_service(install: Install, role: str) -> None:
    unit = install.unit(role)
    path = install.unit_path(role)
    was_started_by_setup = unit in install.read_state().get("running", {})
    if path.is_file() or (was_started_by_setup and is_active(unit)):
        remove_unit(unit, path)
        print(f"  done  {unit}: stopped")
