"""Publishes the hub at https://<hostname>/mcp through the Cloudflare API.

    prepare_publication:  zone ─▶ refuse what is not ours ─▶ tunnel ─▶ Access policy and app
    (the caller starts the hub)
    open_publication:     tunnel rule ─▶ DNS name

Every step looks before it creates, so a run that stopped half way is finished by running it
again, with no duplicates. A rerun puts right only what tether needs to work and stay closed,
and sends the rest of each object back as it found it. A tunnel, policy or Access app is used
only when setup recorded making it; the DNS record carries its own mark. The Access app
exists before the DNS name does, so the hostname never resolves without a sign-in in front of
it, and the tunnel sends the hub only the paths that sign-in guards. The API token is held in
memory only.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from tether.install import SetupError

__all__ = ["CloudflareAPI", "Publication", "leftovers", "open_publication", "prepare_publication"]

API_BASE = "https://api.cloudflare.com/client/v4"
DNS_COMMENT = "made by tether setup"  # how a later run knows the DNS record is ours
TOKEN_PERMISSIONS = (
    "Account: Cloudflare Tunnel Edit, Access: Apps and Policies Edit,"
    " Access: Organizations, Identity Providers, and Groups Read; Zone: DNS Edit, Zone Read"
)
# where claude.ai sends the sign-in back to
CLAUDE_CALLBACKS = [
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
]
PAGE_SIZE = 100
# read back with an object, and not part of the update that replaces it
SERVER_FIELDS = {"id", "uid", "aud", "created_at", "updated_at"}
POLICY_SERVER_FIELDS = SERVER_FIELDS | {"account_id", "app_count", "reusable"}
NOT_FOUND = "http_status:404"  # the tunnel's answer to every name no rule serves
# a Go regular expression, matching /mcp and what is below it: the paths the Access app guards
MCP_PATH = "^/mcp(/|$)"


@dataclass(frozen=True)
class _Target:
    account_id: str
    zone_id: str
    hostname: str
    title: str  # names the tunnel and the Access app, e.g. "tether hub.example.com"

    @property
    def policy_name(self) -> str:
        return f"{self.title} owner"


class CloudflareAPI:
    """The v4 API with one token. `transport` lets a test stand in for Cloudflare."""

    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        token = token.strip()
        # A stray character would end up in an error message that quotes the whole header.
        if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
            raise SetupError("that is not a Cloudflare API token", you="copy the token again")
        self.client = httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
            transport=transport,
        )

    def call(self, method: str, path: str, **request: Any) -> Any:
        """The `result` of one call. A refused call raises with Cloudflare's own message."""
        return self._body(method, path, **request)["result"]

    def every(self, path: str, **params: Any) -> list[dict[str, Any]]:
        """Every item of a list, across its pages."""
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            query = params | {"page": page, "per_page": PAGE_SIZE}
            body = self._body("GET", path, params=query)
            # what is new: a list that ignores `page` answers with the same items again
            fresh = [item for item in body["result"] or [] if item not in items]
            items += fresh
            total_pages = (body.get("result_info") or {}).get("total_pages")
            is_last = len(fresh) < PAGE_SIZE if total_pages is None else page >= total_pages
            if is_last:
                return items
            page += 1

    def _body(self, method: str, path: str, **request: Any) -> dict[str, Any]:
        try:
            response = self.client.request(method, path, **request)
            body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise SetupError(
                f"Cloudflare {method} {path} did not answer ({type(error).__name__});"
                " run setup again to carry on"
            ) from None
        if response.is_success and body.get("success"):
            return body
        reasons = "; ".join(
            f"{reason.get('code')} {reason.get('message')}" for reason in body.get("errors") or []
        )
        you = ""
        if response.status_code in (401, 403):
            you = f"make a token with: {TOKEN_PERMISSIONS}"
        raise SetupError(
            f"Cloudflare {method} {path} answered {response.status_code}: {reasons}", you=you
        )


@dataclass(frozen=True)
class Publication:
    """A tunnel and a sign-in that are ready, with no way in to the hub yet."""

    team_domain: str
    mcp_audience: str
    tunnel_token: str
    api: CloudflareAPI
    target: _Target
    tunnel_id: str
    record: dict[str, Any] | None  # our DNS record, when an earlier run made it


def prepare_publication(
    api: CloudflareAPI,
    name: str,
    hostname: str,
    owner_email: str,
    made: dict[str, str],
    save_made: Callable[[dict[str, str]], None],
) -> Publication:
    """`made` records the tunnel, policy and app setup created, and `save_made` keeps it.

    e.g. {"tunnel tether hub.example.com": "f70f...", "policy tether hub.example.com owner": ""}
    "" means the create was asked for and its answer never came.
    """
    zone = _find_zone(api, hostname)
    target = _Target(zone["account"]["id"], zone["id"], hostname, _title(name, hostname))
    team_domain = _team_domain(api, target)
    # Look at all four before creating anything, so a refusal leaves Cloudflare as it was.
    record = _our_dns_record(api, target)
    app = _our_access_app(api, target, made)
    tunnel_id = _our_tunnel_id(api, target, made)
    policy = _our_policy(api, target, made)
    tunnel_id = _ensure_tunnel(api, target, tunnel_id, made, save_made)
    policy_id = _ensure_policy(api, target, owner_email, policy, made, save_made)
    audience = _ensure_access_app(api, target, app, policy_id, made, save_made)
    tunnel_token = api.call("GET", f"/accounts/{target.account_id}/cfd_tunnel/{tunnel_id}/token")
    return Publication(team_domain, audience, tunnel_token, api, target, tunnel_id, record)


def open_publication(publication: Publication, hub_port: int) -> None:
    """Points the tunnel rule and the DNS name at the hub. Call it only once the hub holds
    `hub_port`: from here the public name leads there.
    """
    api, target, tunnel_id = publication.api, publication.target, publication.tunnel_id
    _ensure_ingress(api, target, tunnel_id, hub_port)
    _ensure_dns_record(api, target, publication.record, tunnel_id)


def leftovers(name: str, hostname: str) -> str:
    """What setup made for this hostname, to remove by hand once it is no longer served."""
    title = _title(name, hostname)
    target = _Target("", "", hostname, title)
    return (
        f"the tunnel '{title}' (Zero Trust > Networks > Tunnels), the Access application"
        f" '{title}' and the policy '{target.policy_name}' (Zero Trust > Access), and the DNS"
        f" record for {hostname} (your domain > DNS)"
    )


def _title(name: str, hostname: str) -> str:
    return f"{name} {hostname}"


def _find_zone(api: CloudflareAPI, hostname: str) -> dict[str, Any]:
    for zone_name in _zone_candidates(hostname):
        zones = api.call("GET", "/zones", params={"name": zone_name})
        if zones:
            return zones[0]
    raise SetupError(
        f"this token sees no Cloudflare zone for {hostname}",
        you="add the domain to Cloudflare, or give the token access to it",
    )


def _zone_candidates(hostname: str) -> list[str]:
    """The domains that could hold this name, longest first.

    >>> _zone_candidates("hub.home.example.com")
    ['hub.home.example.com', 'home.example.com', 'example.com']
    """
    labels = hostname.split(".")
    return [".".join(labels[start:]) for start in range(len(labels) - 1)]


def _team_domain(api: CloudflareAPI, target: _Target) -> str:
    organization = api.call("GET", f"/accounts/{target.account_id}/access/organizations")
    if not organization or not organization.get("auth_domain"):
        raise SetupError(
            "this account has no Zero Trust team yet",
            you="open Zero Trust once in the Cloudflare dashboard and pick a team name",
        )
    return organization["auth_domain"]


def _our_dns_record(api: CloudflareAPI, target: _Target) -> dict[str, Any] | None:
    """The DNS record setup made for this name, None when the name is free."""
    path = f"/zones/{target.zone_id}/dns_records"
    records = api.every(path, **{"name.exact": target.hostname})
    found = None
    for record in records:
        if record.get("name") != target.hostname:
            continue
        if record.get("type") != "CNAME" or record.get("comment") != DNS_COMMENT:
            raise SetupError(
                f"{target.hostname} already has a DNS record that setup did not make",
                you="pick another hostname, or delete that record in Cloudflare yourself",
            )
        found = record
    return found


def _our_access_app(
    api: CloudflareAPI, target: _Target, made: dict[str, str]
) -> dict[str, Any] | None:
    """The Access app setup made for /mcp, None when the path has none. It is known by its
    recorded id, so a new name in the dashboard changes nothing.
    """
    public_uri = f"{target.hostname}/mcp"
    found = None
    for app in api.every(f"/accounts/{target.account_id}/access/apps"):
        uris = [destination.get("uri") for destination in app.get("destinations") or []]
        if app.get("domain") != public_uri and public_uri not in uris:
            continue
        key = f"app {target.title}"
        if made.get(key) != app["id"] and app.get("name") != target.title:
            raise SetupError(
                f"an Access application for {public_uri} already exists and setup did not make it",
                you="pick another hostname, or delete that application in Zero Trust yourself",
            )
        _require_recorded(made, key, app["id"], "Zero Trust > Access > Applications")
        found = app
    return found


def _our_tunnel_id(api: CloudflareAPI, target: _Target, made: dict[str, str]) -> str:
    """The id of the tunnel setup made for this name, "" when the name is free."""
    path = f"/accounts/{target.account_id}/cfd_tunnel"
    query = {"name": target.title, "is_deleted": "false"}
    for tunnel in api.call("GET", path, params=query):
        if tunnel["name"] == target.title:
            key = f"tunnel {target.title}"
            _require_recorded(made, key, tunnel["id"], "Zero Trust > Networks > Tunnels")
            return tunnel["id"]
    return ""


def _our_policy(api: CloudflareAPI, target: _Target, made: dict[str, str]) -> dict[str, Any] | None:
    """The Access policy setup made for this name, None when the name is free."""
    for policy in api.every(f"/accounts/{target.account_id}/access/policies"):
        if policy["name"] == target.policy_name:
            key = f"policy {target.policy_name}"
            _require_recorded(made, key, policy["id"], "Zero Trust > Access > Policies")
            return policy
    return None


def _require_recorded(made: dict[str, str], key: str, found_id: str, where: str) -> None:
    """Refuses to take over something of our name that setup did not record making.

    shortcut: an intent ("") also outlives a create that Cloudflare refused, so a same-named
    one made by someone else before the rerun is adopted; drop the intent on a refusal if
    one account is ever shared by people who pick the same names.
    """
    if made.get(key) not in ("", found_id):
        raise SetupError(
            f"Cloudflare already has the {key!r} (id {found_id}) and setup did not record"
            " making it",
            you=f"pick another hostname, or delete it in {where} yourself",
        )


def _ensure_tunnel(
    api: CloudflareAPI,
    target: _Target,
    found_id: str,
    made: dict[str, str],
    save_made: Callable[[dict[str, str]], None],
) -> str:
    path = f"/accounts/{target.account_id}/cfd_tunnel"
    key = f"tunnel {target.title}"
    if not found_id:
        made[key] = ""  # said first: a create whose answer is lost is still known as ours
        save_made(made)
        body = {"name": target.title, "config_src": "cloudflare"}
        found_id = api.call("POST", path, json=body)["id"]
    made[key] = found_id
    save_made(made)
    return found_id


def _ensure_policy(
    api: CloudflareAPI,
    target: _Target,
    owner_email: str,
    policy: dict[str, Any] | None,
    made: dict[str, str],
    save_made: Callable[[dict[str, str]], None],
) -> str:
    path = f"/accounts/{target.account_id}/access/policies"
    key = f"policy {target.policy_name}"
    body = {
        "name": target.policy_name,
        "decision": "allow",
        "include": [{"email": {"email": owner_email}}],
    }
    if policy is None:
        made[key] = ""
        save_made(made)
        policy_id = api.call("POST", path, json=body)["id"]
    else:
        policy_id = policy["id"]
        found = {key: value for key, value in policy.items() if key not in POLICY_SERVER_FIELDS}
        # `include` lets in whoever matches any line of it, so ours is the only line. What the
        # owner added elsewhere (session length, `require`, `exclude`) can only narrow it.
        wanted = found | body
        if wanted != found:
            api.call("PUT", f"{path}/{policy_id}", json=wanted)
    made[key] = policy_id
    save_made(made)
    return policy_id


def _ensure_access_app(
    api: CloudflareAPI,
    target: _Target,
    app: dict[str, Any] | None,
    policy_id: str,
    made: dict[str, str],
    save_made: Callable[[dict[str, str]], None],
) -> str:
    """The app's AUD tag, which the hub checks on every token."""
    path = f"/accounts/{target.account_id}/access/apps"
    public_uri = f"{target.hostname}/mcp"
    destination = {"type": "public", "uri": public_uri}
    key = f"app {target.title}"
    if app is None:
        made[key] = ""
        save_made(made)
        body = {
            "name": target.title,
            "type": "self_hosted",
            "domain": public_uri,
            "destinations": [destination],
            "session_duration": "24h",
            "policies": [{"id": policy_id, "precedence": 1}],
            "oauth_configuration": _with_sign_in({}),
        }
        created = api.call("POST", path, json=body)
        made[key] = created["id"]
        save_made(made)
        return created["aud"]
    made[key] = app["id"]
    save_made(made)

    # Cloudflare replaces the whole app on an update, so it is read and sent back in full.
    current = api.call("GET", f"{path}/{app['id']}")
    attached = sorted(current.get("policies") or [], key=lambda policy: policy["precedence"])
    found = {key: value for key, value in current.items() if key not in SERVER_FIELDS}
    found["policies"] = [_policy_link(policy) for policy in attached]
    destinations = current.get("destinations") or []
    if all(entry.get("uri") != public_uri for entry in destinations):
        destinations = [*destinations, destination]
    wanted = found | {
        "destinations": destinations,
        "policies": _policy_links(attached, policy_id),
        "oauth_configuration": _with_sign_in(current.get("oauth_configuration") or {}),
    }
    if wanted != found:
        api.call("PUT", f"{path}/{app['id']}", json=wanted)
    return current["aud"]


def _policy_link(policy: dict[str, Any]) -> dict[str, Any]:
    return {"id": policy["id"], "precedence": policy["precedence"]}


def _policy_links(attached: list[dict[str, Any]], owner_policy_id: str) -> list[dict[str, Any]]:
    """Our policy and the owner's Block policies stay; whatever else lets someone in comes off.

    >>> _policy_links([{"id": "everyone", "precedence": 1, "decision": "bypass"}], "ours")
    [{'id': 'ours', 'precedence': 2}]
    """
    links = [
        _policy_link(policy)
        for policy in attached
        if policy["id"] == owner_policy_id or policy.get("decision") == "deny"
    ]
    if all(link["id"] != owner_policy_id for link in links):
        last = max((policy["precedence"] for policy in attached), default=0)
        links.append({"id": owner_policy_id, "precedence": last + 1})
    return links


def _with_sign_in(oauth: dict[str, Any]) -> dict[str, Any]:
    """Managed OAuth as claude.ai, Claude Code and Codex need it, other settings untouched."""
    registration = oauth.get("dynamic_client_registration") or {}
    allowed = registration.get("allowed_uris") or []
    missing = [uri for uri in CLAUDE_CALLBACKS if uri not in allowed]
    needed = {
        "enabled": True,
        "allow_any_on_localhost": True,
        "allow_any_on_loopback": True,
        "allowed_uris": [*allowed, *missing],
    }
    return oauth | {"enabled": True, "dynamic_client_registration": registration | needed}


def _ensure_ingress(api: CloudflareAPI, target: _Target, tunnel_id: str, hub_port: int) -> None:
    path = f"/accounts/{target.account_id}/cfd_tunnel/{tunnel_id}/configurations"
    config = (api.call("GET", path) or {}).get("config") or {}
    rules = config.get("ingress") or []
    wanted = _routed(rules, target.hostname, f"http://127.0.0.1:{hub_port}")
    if wanted != rules:
        api.call("PUT", path, json={"config": config | {"ingress": wanted}})


def _routed(rules: list[dict[str, Any]], hostname: str, service: str) -> list[dict[str, Any]]:
    """The tunnel's rules with /mcp on `hostname` served by `service`, the 404 catch-all last.

    Our rule is the one with this hostname and MCP_PATH; every other path on the hostname
    falls to later rules or the 404. Any rule that matches every request, a `*` one too, gives
    way to the 404: cloudflared takes such a rule only as the last.

    >>> for rule in _routed([], "hub.example.com", "http://127.0.0.1:8848"):
    ...     print(rule)
    {'hostname': 'hub.example.com', 'path': '^/mcp(/|$)', 'service': 'http://127.0.0.1:8848'}
    {'service': 'http_status:404'}
    """
    routes = [
        rule for rule in rules if rule.get("path") or rule.get("hostname") not in (None, "", "*")
    ]
    catch_alls = [rule for rule in rules if rule not in routes and rule["service"] == NOT_FOUND]
    catch_all = catch_alls[0] if catch_alls else {"service": NOT_FOUND}

    ours = {"hostname": hostname, "path": MCP_PATH}
    for rule in routes:
        if rule.get("hostname") == hostname and rule.get("path") == MCP_PATH:
            ours = rule
            break
    taker = None  # the first rule that would take all of this hostname's traffic
    for rule in routes:
        if _takes_all(rule, hostname):
            taker = rule
            break

    position = routes.index(ours) if ours in routes else len(routes)
    if taker:
        position = min(position, routes.index(taker))
    routes = [rule for rule in routes if rule != ours]
    routes.insert(position, ours | {"service": service})
    return [*routes, catch_all]


def _takes_all(rule: dict[str, Any], hostname: str) -> bool:
    """Whether every request for `hostname` stops at this rule, unless one above it did.

    >>> _takes_all({"hostname": "*.example.com"}, "hub.example.com")
    True
    >>> _takes_all({"hostname": "hub.example.com", "path": "^/x"}, "hub.example.com")
    False
    """
    pattern = rule.get("hostname") or ""
    is_wildcard_match = pattern.startswith("*.") and hostname.endswith(pattern[1:])
    return not rule.get("path") and (pattern == hostname or is_wildcard_match)


def _ensure_dns_record(
    api: CloudflareAPI, target: _Target, record: dict[str, Any] | None, tunnel_id: str
) -> None:
    path = f"/zones/{target.zone_id}/dns_records"
    body = {
        "type": "CNAME",
        "name": target.hostname,
        "content": f"{tunnel_id}.cfargotunnel.com",
        "proxied": True,
        "comment": DNS_COMMENT,
    }
    if record is None:
        api.call("POST", path, json=body)
    elif record.get("content") != body["content"] or not record.get("proxied"):
        api.call("PATCH", f"{path}/{record['id']}", json=body)
