"""The parts of Cloudflare's v4 API setup uses, in memory, plus the published hostname.

Response shapes follow the API docs: {"success", "errors", "messages", "result"}, with
"result_info" on lists.
"""

import json
import re
from dataclasses import dataclass, field

import httpx

TOKEN = "test-api-token-value"
TUNNEL_TOKEN = "tunnel-token-value"
ACCOUNT = "account1"
ZONE = "zone1"
TEAM_DOMAIN = "team.cloudflareaccess.com"
HOSTNAME = "hub.example.com"
# what Cloudflare sets itself, so an update leaves it as it was
SERVER_FIELDS = ("id", "aud", "created_at", "updated_at", "reusable", "app_count")
CREATED_AT = "2026-01-01T00:00:00Z"


@dataclass
class FakeCloudflare:
    tunnels: list[dict] = field(default_factory=list)
    policies: list[dict] = field(default_factory=list)
    apps: list[dict] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)
    tunnel_config: dict = field(default_factory=dict)
    requests: list[tuple[str, str, dict, dict | None]] = field(default_factory=list)
    fail_once: str = ""  # "METHOD path-pattern" answered with 500 the first time it matches
    lose_once: str = ""  # like fail_once, but the call takes effect and only its answer is lost
    door_status: int = 0  # forces the published hostname's answer

    @property
    def ingress(self) -> list[dict]:
        return self.tunnel_config.get("ingress", [])

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def writes(self) -> list[tuple[str, str]]:
        return [(method, path) for method, path, _, _ in self.requests if method != "GET"]

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host.endswith(".example.com"):  # a hostname setup published
            return self.door(request)
        path = request.url.path.removeprefix("/client/v4")
        params = dict(request.url.params)
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, path, params, body))
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return _refusal(403, 9109, "Invalid access token")
        if self.fail_once:
            method, pattern = self.fail_once.split(" ", 1)
            if request.method == method and re.fullmatch(pattern, path):
                self.fail_once = ""
                return _refusal(500, 1000, "something broke")
        answer = self.route(request.method, path, params, body or {})
        if self.lose_once:
            method, pattern = self.lose_once.split(" ", 1)
            if request.method == method and re.fullmatch(pattern, path):
                self.lose_once = ""
                raise httpx.ReadError("the connection dropped", request=request)
        return answer

    def door(self, request: httpx.Request) -> httpx.Response:
        if self.door_status:
            return httpx.Response(self.door_status)
        if not self.records or not self.apps:
            raise httpx.ConnectError("no such name", request=request)
        metadata = f"https://{HOSTNAME}/.well-known/oauth-protected-resource"
        return httpx.Response(
            401, headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata}"'}
        )

    def shown(self, item: dict) -> dict:
        """An app is read back with its policies in full, not just the links it was sent."""
        if "destinations" not in item:
            return item
        by_id = {policy["id"]: policy for policy in self.policies}
        return item | {"policies": [by_id[link["id"]] | link for link in item["policies"]]}

    def route(self, method: str, path: str, params: dict, body: dict) -> httpx.Response:
        account = f"/accounts/{ACCOUNT}"
        if path == "/zones":
            zone = {"id": ZONE, "name": "example.com", "account": {"id": ACCOUNT}}
            return _result([zone] if params["name"] == "example.com" else [])
        if path == f"{account}/access/organizations":
            return _result({"auth_domain": TEAM_DOMAIN, "name": "team"})
        if path == f"{account}/cfd_tunnel":
            if method == "GET":
                return _result([t for t in self.tunnels if t["name"] == params["name"]])
            tunnel = {"id": f"tunnel{len(self.tunnels) + 1}", **body}
            self.tunnels.append(tunnel)
            return _result(tunnel | {"token": TUNNEL_TOKEN})
        if re.fullmatch(f"{account}/cfd_tunnel/[^/]+/token", path):
            return _result(TUNNEL_TOKEN)
        if re.fullmatch(f"{account}/cfd_tunnel/[^/]+/configurations", path):
            if method == "PUT":
                self.tunnel_config = body["config"]
            return _result({"config": self.tunnel_config or None})
        for name, items in (("policies", self.policies), ("apps", self.apps)):
            collection = f"{account}/access/{name}"
            if path == collection and method == "GET":
                return _result([self.shown(item) for item in items])
            if path == collection:
                number = len(items) + 1
                item = {"id": f"{name}{number}", "created_at": CREATED_AT, **body}
                if name == "apps":
                    item["aud"] = f"aud{number}"
                else:
                    item |= {"reusable": True, "app_count": 0}
                items.append(item)
                return _result(self.shown(item))
            if path.startswith(f"{collection}/"):
                item = next(i for i in items if i["id"] == path.rsplit("/", 1)[1])
                if method == "PUT":  # the whole object is replaced
                    kept = {key: item[key] for key in SERVER_FIELDS if key in item}
                    item.clear()
                    item.update(body | kept)
                return _result(self.shown(item))
        records = f"/zones/{ZONE}/dns_records"
        if path == records and method == "GET":
            return _result([r for r in self.records if r["name"] == params["name.exact"]])
        if path == records:
            record = {"id": f"record{len(self.records) + 1}", **body}
            self.records.append(record)
            return _result(record)
        if path.startswith(f"{records}/"):
            record = next(r for r in self.records if r["id"] == path.rsplit("/", 1)[1])
            record.update(body)
            return _result(record)
        return _refusal(404, 7003, f"no route {method} {path}")


def _result(result) -> httpx.Response:
    body = {"success": True, "errors": [], "messages": [], "result": result}
    if isinstance(result, list):
        body["result_info"] = {"page": 1, "per_page": 100, "total_pages": 1, "count": len(result)}
    return httpx.Response(200, json=body)


def _refusal(status: int, code: int, message: str) -> httpx.Response:
    errors = [{"code": code, "message": message}]
    return httpx.Response(
        status, json={"success": False, "errors": errors, "messages": [], "result": None}
    )
