"""The device list: which service token belongs to which device, what it offers, what it may call.

`devices.toml` is the hub's half of the two-place capability rule. The device's own config
is the other half, so a device can always refuse.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Device", "load_devices"]


@dataclass(frozen=True)
class Device:
    name: str
    service_token: str  # the Access client id; Access puts it in the token as common_name
    offers: frozenset[str]  # tools this device runs for others, e.g. {"web_search"}
    may_call: frozenset[str]  # "device.tool" entries, e.g. {"nexus.web_search"}


def load_devices(path: Path) -> dict[str, Device]:
    """Reads `devices.toml` into one `Device` per table.

    File shape:
        [nexus]
        service_token = "7d21....access"
        offers = ["web_search"]
        may_call = ["nexus.web_search"]

    A missing list means empty, so every capability starts off. A missing token raises,
    so a typo never silently opens or closes a door.
    """
    raw_tables = tomllib.loads(path.read_text())
    devices: dict[str, Device] = {}
    for name, table in raw_tables.items():
        devices[name] = Device(
            name=name,
            service_token=table["service_token"],
            offers=frozenset(table.get("offers", [])),
            may_call=frozenset(table.get("may_call", [])),
        )
    return devices
