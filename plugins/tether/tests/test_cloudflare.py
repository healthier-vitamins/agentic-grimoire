import copy
from dataclasses import dataclass, field

import httpx
import pytest

from tether.cloudflare import (
    CLAUDE_CALLBACKS,
    CloudflareAPI,
    open_publication,
    prepare_publication,
)

from .fake_cloudflare import HOSTNAME, SERVER_FIELDS, TOKEN, FakeCloudflare


@pytest.mark.parametrize("is_paged", [True, False], ids=["paged", "ignores page"])
def test_every_page_is_read_when_total_pages_is_missing(is_paged):
    items = [{"id": str(number)} for number in range(250)]

    def answer(request: httpx.Request) -> httpx.Response:
        page, size = int(request.url.params["page"]), int(request.url.params["per_page"])
        result = items[(page - 1) * size : page * size] if is_paged else items
        return httpx.Response(200, json={"success": True, "result": result, "result_info": {}})

    api = CloudflareAPI("token", httpx.MockTransport(answer))

    assert api.every("/accounts/a/access/apps") == items


OWNER = "owner@example.com"
HUB_PORT = 8848
HUB_RULE = {
    "hostname": HOSTNAME,
    "path": "^/mcp(/|$)",
    "service": f"http://127.0.0.1:{HUB_PORT}",
}
NOT_FOUND = {"service": "http_status:404"}
OTHER_RULE = {"hostname": "files.example.com", "service": "http://127.0.0.1:9000"}


@dataclass
class Account:
    """A Cloudflare account where setup has already run once."""

    cloud: FakeCloudflare = field(default_factory=FakeCloudflare)
    made: dict = field(default_factory=dict)

    def run_setup(self, owner: str = OWNER) -> None:
        api = CloudflareAPI(TOKEN, self.cloud.transport)
        publication = prepare_publication(api, "tether", HOSTNAME, owner, self.made, lambda _: None)
        open_publication(publication, HUB_PORT)

    @property
    def app(self) -> dict:
        return self.cloud.apps[0]

    @property
    def policy(self) -> dict:
        return self.cloud.policies[0]

    @property
    def registration(self) -> dict:
        return self.app["oauth_configuration"]["dynamic_client_registration"]

    def attach_policy(self, decision: str, precedence: int = 2) -> str:
        policy_id = f"extra-{decision}"
        self.cloud.policies.append({"id": policy_id, "name": policy_id, "decision": decision})
        self.app["policies"].append({"id": policy_id, "precedence": precedence})
        return policy_id

    def state(self) -> list:
        cloud = self.cloud
        return copy.deepcopy([cloud.policies, cloud.apps, cloud.records, cloud.tunnel_config])

    def break_what_tether_needs(self) -> None:
        self.app["oauth_configuration"]["enabled"] = False
        self.policy["decision"] = "bypass"
        ours = next(rule for rule in self.cloud.ingress if rule.get("hostname") == HOSTNAME)
        ours["service"] = "http://127.0.0.1:1"
        self.cloud.records[0]["content"] = "other.cfargotunnel.com"

    def attached(self) -> list[str]:
        return [link["id"] for link in self.app["policies"]]


@pytest.fixture
def account() -> Account:
    account = Account()
    account.run_setup()
    account.cloud.requests.clear()
    return account


OWNER_EDITS = {
    "session length": lambda a: a.app.update(session_duration="720h"),
    "app name": lambda a: a.app.update(name="My search"),
    "login method": lambda a: a.app.update(allowed_idps=["idp1"], auto_redirect_to_identity=True),
    "another app setting": lambda a: a.app.update(app_launcher_visible=False),
    "added callback": lambda a: a.registration["allowed_uris"].append("https://example.com/cb"),
    "added oauth setting": lambda a: a.app["oauth_configuration"].update(grant={"x": "1h"}),
    "extra destination": lambda a: a.app["destinations"].append(
        {"type": "public", "uri": f"{HOSTNAME}/notes"}
    ),
    "block policy": lambda a: a.attach_policy("deny"),
    "policy session length": lambda a: a.policy.update(session_duration="1h"),
    "policy requirement": lambda a: a.policy.update(require=[{"geo": {"country_code": "SG"}}]),
    "extra hostname rule": lambda a: a.cloud.ingress.insert(0, OTHER_RULE),
    "rule option": lambda a: a.cloud.ingress[0].update(originRequest={"connectTimeout": 60}),
    "tunnel options": lambda a: a.cloud.tunnel_config.update({"warp-routing": {"enabled": True}}),
    "dns ttl": lambda a: a.cloud.records[0].update(ttl=300, tags=["mine"]),
}


@pytest.mark.parametrize("edit", OWNER_EDITS.values(), ids=OWNER_EDITS.keys())
def test_a_rerun_keeps_the_owners_edit(account, edit):
    edit(account)
    edited = account.state()

    account.run_setup()

    assert account.cloud.writes() == []

    account.break_what_tether_needs()
    account.run_setup()

    assert account.state() == edited


def test_a_rerun_switches_managed_oauth_back_on(account):
    account.app["session_duration"] = "720h"
    account.app["oauth_configuration"] = {"enabled": False}

    account.run_setup()

    assert account.app["oauth_configuration"]["enabled"] is True
    assert account.registration["enabled"] is True
    assert account.registration["allow_any_on_localhost"] is True
    assert account.registration["allow_any_on_loopback"] is True
    assert account.registration["allowed_uris"] == CLAUDE_CALLBACKS
    assert account.app["session_duration"] == "720h"


def test_a_rerun_adds_claudes_missing_callbacks(account):
    account.registration["allowed_uris"] = ["https://example.com/cb"]

    account.run_setup()

    assert account.registration["allowed_uris"] == ["https://example.com/cb", *CLAUDE_CALLBACKS]


def test_a_rerun_puts_our_policy_back_behind_the_block_policies(account):
    account.app["policies"] = []
    blocked = account.attach_policy("deny", precedence=1)

    account.run_setup()

    assert account.app["policies"] == [
        {"id": blocked, "precedence": 1},
        {"id": account.policy["id"], "precedence": 2},
    ]


@pytest.mark.parametrize("decision", ["bypass", "allow", "non_identity"])
def test_a_rerun_takes_off_a_policy_that_lets_someone_else_in(account, decision):
    account.attach_policy(decision)

    account.run_setup()

    assert account.attached() == [account.policy["id"]]


def test_a_new_owner_email_is_the_only_one_let_in(account):
    account.policy["include"].append({"email": {"email": "friend@example.com"}})
    account.policy["session_duration"] = "1h"

    account.run_setup("new@example.com")

    assert account.policy["include"] == [{"email": {"email": "new@example.com"}}]
    assert account.policy["session_duration"] == "1h"


def test_a_rerun_turns_our_policy_back_into_an_allow(account):
    account.policy["decision"] = "bypass"

    account.run_setup()

    assert account.policy["decision"] == "allow"


def test_an_update_sends_no_field_cloudflare_sets_itself(account):
    account.app["oauth_configuration"] = {"enabled": False}
    account.policy["decision"] = "bypass"

    account.run_setup()

    sent = [body for method, _, _, body in account.cloud.requests if method == "PUT"]
    assert len(sent) == 2
    assert not any(set(SERVER_FIELDS) & body.keys() for body in sent)


BROKEN_INGRESS = {
    "our rule missing": [OTHER_RULE, NOT_FOUND],
    "wrong port": [OTHER_RULE, HUB_RULE | {"service": "http://127.0.0.1:1"}, NOT_FOUND],
    "catch-all missing": [OTHER_RULE, HUB_RULE],
    "catch-all not last": [OTHER_RULE, NOT_FOUND, HUB_RULE],
    "catch-all open": [OTHER_RULE, HUB_RULE, {"service": "http://127.0.0.1:9000"}],
    "a * rule before ours": [
        {"hostname": "*", "service": "http://127.0.0.1:9000"},
        OTHER_RULE,
        HUB_RULE,
        NOT_FOUND,
    ],
}


@pytest.mark.parametrize("ingress", BROKEN_INGRESS.values(), ids=BROKEN_INGRESS.keys())
def test_a_rerun_repairs_the_tunnel_rules_and_keeps_the_rest(account, ingress):
    account.cloud.tunnel_config = {"ingress": ingress, "originRequest": {"noTLSVerify": True}}

    account.run_setup()

    assert account.cloud.ingress[-1] == NOT_FOUND
    assert sorted(account.cloud.ingress[:-1], key=str) == sorted([OTHER_RULE, HUB_RULE], key=str)
    assert account.cloud.tunnel_config["originRequest"] == {"noTLSVerify": True}


def test_a_rerun_moves_our_rule_ahead_of_a_wildcard_that_takes_its_traffic(account):
    catching = {"hostname": "*.example.com", "service": "http://127.0.0.1:9000"}
    ours = HUB_RULE | {"originRequest": {"connectTimeout": 60}}
    account.cloud.tunnel_config = {"ingress": [catching, ours, NOT_FOUND]}

    account.run_setup()

    assert account.cloud.ingress == [ours, catching, NOT_FOUND]


def test_the_owners_rules_for_our_hostname_stay_off_our_path(account):
    everything = {"hostname": HOSTNAME, "service": "http://127.0.0.1:9000"}
    notes = {"hostname": HOSTNAME, "path": "^/agent(/|$)", "service": "http://127.0.0.1:9001"}
    account.cloud.tunnel_config = {"ingress": [notes, everything, NOT_FOUND]}

    account.run_setup()

    assert account.cloud.ingress == [notes, HUB_RULE, everything, NOT_FOUND]


def test_a_rerun_points_the_dns_record_back_at_our_tunnel(account):
    record = account.cloud.records[0]
    right = record["content"]
    record |= {"content": "other.cfargotunnel.com", "proxied": False, "ttl": 300}

    account.run_setup()

    assert [record["content"], record["proxied"], record["ttl"]] == [right, True, 300]
