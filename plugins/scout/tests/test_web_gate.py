"""Direct tests for gate/web_gate.py. Run from the plugin folder: uvx --python 3.12 pytest tests"""

import json
import re
import time
from pathlib import Path

import pytest
import web_gate

PLUGIN = Path(__file__).resolve().parent.parent
REAL_POLICY = PLUGIN / "stack" / "policy.toml"
LONG_PAGE = "A useful paragraph about gardens. " * 20


class FakeClock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now

    def pause(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(tmp_path, monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(web_gate, "_clock", fake)
    monkeypatch.setattr(web_gate, "_pause", fake.pause)
    monkeypatch.setattr(web_gate, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(web_gate, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(web_gate, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(web_gate, "POLICY_FILE", REAL_POLICY)
    monkeypatch.setattr(web_gate, "NEKO_SITES_FILE", tmp_path / "neko-sites.txt")
    fake.notified = []
    monkeypatch.setattr(web_gate, "_notify", lambda *args: fake.notified.append(args))
    return fake


def md_call(url, **extra):
    return web_gate.describe_call(
        "mcp__crawl4ai__md", {"url": url, "f": "fit", **extra}
    )


def test_the_shipped_neko_list_holds_only_well_known_sites(monkeypatch):
    shipped = PLUGIN / "stack" / "neko-sites.txt"
    monkeypatch.setattr(web_gate, "NEKO_SITES_FILE", shipped)
    assert sorted(web_gate._neko_sites()) == [
        "cnn.com",
        "instagram.com",
        "klook.com",
        "naver.com",
        "researchgate.net",
        "reuters.com",
        "tiktok.com",
        "tripadvisor.com",
        "x.ai",
    ]
    assert not re.search(r"learned|\d{4}-\d\d|\b(Oct|Nov|Dec) \d", shipped.read_text())


def test_describe_call_reads_site_and_cache_key():
    call = md_call("https://www.amazon.co.uk/item/1?utm_source=x")
    assert call.kind == "read"
    assert call.sites == ("amazon.co.uk",)
    assert (
        call.cache_key == md_call("https://amazon.co.uk/item/1").cache_key is not None
    )


def test_describe_call_live_copy_skips_cache():
    assert md_call("https://example.com", c="live").cache_key is None


def test_describe_call_ignores_local_and_non_web_calls():
    assert (
        web_gate.describe_call("Bash", {"command": "curl -s http://localhost:8888/x"})
        is None
    )
    assert web_gate.describe_call("Bash", {"command": "which curl"}) is None
    assert web_gate.describe_call("mcp__crawl4ai__ask", {"query": "x"}) is None
    curl = web_gate.describe_call(
        "Bash", {"command": "cd /tmp && curl -sL https://arxiv.org/pdf/1"}
    )
    assert curl.sites == ("arxiv.org",)


def test_describe_call_paces_local_proxies_by_what_they_reach():
    searxng = web_gate.describe_call(
        "Bash", {"command": 'curl -s "http://localhost:8888/search?q=a+b&format=json"'}
    )
    assert searxng.kind == "search"
    crawl = web_gate.describe_call(
        "Bash",
        {"command": "curl -s 127.0.0.1:11235/md?url=https%3A%2F%2Fexample.org%2Fx"},
    )
    assert crawl.sites == ("example.org",)


@pytest.mark.parametrize(
    ("url", "days"),
    [
        ("https://docs.python.org/3/library/re.html", 30),
        ("https://en.wikipedia.org/wiki/Garden_hose", 30),
        ("https://amazon.com/product/1", 0),
        ("https://www.klook.com/activity/1", 0),
        ("https://someblog.com/post", 3),
    ],
)
def test_ttl_days_for_follows_policy(url, days, monkeypatch):
    monkeypatch.setattr(web_gate, "POLICY_FILE", REAL_POLICY)
    assert web_gate.ttl_days_for(url) == days


def test_same_site_calls_are_spaced(clock):
    assert web_gate.before_call(md_call("https://example.com/a"), "t1") is None
    first_started = clock.now
    web_gate.after_call(md_call("https://example.com/a"), "t1", "", failed=True)
    assert web_gate.before_call(md_call("https://example.com/b"), "t2") is None
    assert clock.now - first_started >= web_gate.SITE_GAP_SECONDS[0]


def test_a_site_sees_one_page_at_a_time_while_other_sites_load(clock):
    assert web_gate.before_call(md_call("https://example.com/t1"), "t1") is None
    started = clock.now
    for number in range(web_gate.ALL_READS_IN_FLIGHT - 1):
        other = md_call(f"https://site{number}.example/")
        assert web_gate.before_call(other, f"other{number}") is None
    assert clock.now - started < 10
    web_gate.after_call(md_call("https://site0.example/"), "other0", "", failed=True)
    refusal = web_gate.before_call(md_call("https://example.com/t3"), "t3")
    assert "pace limit" in refusal
    web_gate.after_call(md_call("https://example.com/t1"), "t1", "", failed=True)
    assert web_gate.before_call(md_call("https://example.com/t3"), "t3") is None


def test_cache_serves_fresh_copy_then_expires(clock):
    call = md_call("https://someblog.com/post")
    web_gate.before_call(call, "t1")
    web_gate.after_call(call, "t1", json.dumps({"markdown": LONG_PAGE}), failed=False)
    refusal = web_gate.before_call(call, "t2")
    assert "Served from the web cache" in refusal
    assert LONG_PAGE in (web_gate.CACHE_DIR / f"{call.cache_key}.md").read_text()
    clock.pause(4 * 86400)
    assert web_gate.before_call(call, "t3") is None


def test_live_data_is_never_cached(clock):
    call = md_call("https://amazon.com/product/1")
    web_gate.after_call(call, "t1", LONG_PAGE, failed=False)
    assert not (web_gate.CACHE_DIR / f"{call.cache_key}.md").exists()


def test_block_page_rests_site_and_doubles_on_repeat(clock):
    call = md_call("https://klook.com/a")
    web_gate.after_call(call, "t1", "429 Too Many Requests", failed=False)
    assert "rests it until" in web_gate.before_call(call, "t2")
    clock.pause(15 * 60 + 1)
    assert web_gate.before_call(call, "t3") is None
    web_gate.after_call(call, "t3", "Access denied", failed=False)
    clock.pause(15 * 60 + 1)
    assert "rests it until" in web_gate.before_call(
        call, "t4"
    )  # second trip rests 30 min


def test_long_page_mentioning_429_does_not_trip(clock):
    call = md_call("https://docs.example.com/rate-limits")
    web_gate.after_call(
        call, "t1", "HTTP 429 means too many requests. " * 200, failed=False
    )
    assert web_gate.before_call(md_call("https://docs.example.com/other"), "t2") is None


def neko_event(tool_name, current_title, current_url, result=None, code="() => 1"):
    text = ""
    if result is not None:
        text += f"### Result\n{json.dumps(result)}\n\n"
    text += (
        f"### Ran Playwright code\nawait page.evaluate('{code}');\n\n"
        f"### Open tabs\n- 0: [New Tab](chrome://new-tab-page/)\n"
        f"- 1: (current) [{current_title}]({current_url})\n\n"
        f"### Events\n- [ERROR] Failed to load resource: 403 @ {current_url}\n"
    )
    return {
        "hook_event_name": "PostToolUse",
        "tool_name": f"mcp__neko-browser__browser_{tool_name}",
        "tool_use_id": "t1",
        "tool_input": {"function": code, "url": current_url},
        "tool_response": [{"type": "text", "text": text}],
    }


def run_hook(event, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps(event)))
    web_gate.main()
    printed = capsys.readouterr().out
    return (
        json.loads(printed)["hookSpecificOutput"]["additionalContext"]
        if printed
        else None
    )


def neko_visit(url):
    return web_gate.describe_call("mcp__neko-browser__browser_navigate", {"url": url})


def test_challenge_read_in_neko_is_flagged(clock, monkeypatch, capsys):
    event = neko_event(
        "evaluate",
        "Forum",
        "https://forum.example.com/search/?q=springfield",
        result="Prove your humanity. Complete the challenge below to continue.",
    )
    offer = run_hook(event, monkeypatch, capsys)
    assert "example.com" in offer and web_gate.CHECKBOX_HELPER in offer
    assert (
        web_gate.before_call(
            neko_visit("https://forum.example.com/r/Springfield/"), "t2"
        )
        is None
    )


def test_challenge_title_after_neko_visit_is_handed_to_the_user(
    clock, monkeypatch, capsys
):
    event = neko_event(
        "navigate", "Just a moment...", "https://www.klook.com/activity/1"
    )
    assert "klook.com" in run_hook(event, monkeypatch, capsys)


def test_neko_code_that_looks_for_a_captcha_is_not_a_challenge(
    clock, monkeypatch, capsys
):
    event = neko_event(
        "evaluate",
        "TikTok Search",
        "https://www.tiktok.com/search?q=springfield",
        result="CAPTCHA=false\nVIDEOS=24\nThrowback to last summer",
        code="() => !!document.querySelector('[id*=captcha i]')",
    )
    assert run_hook(event, monkeypatch, capsys) is None


def test_neko_visit_with_a_failed_403_resource_does_not_rest_the_site(
    clock, monkeypatch, capsys
):
    run_hook(
        neko_event("navigate", "Klook", "https://www.klook.com/"), monkeypatch, capsys
    )
    assert web_gate.before_call(md_call("https://klook.com/b"), "t2") is None


def test_resting_site_still_opens_in_neko_and_says_so(clock):
    web_gate.after_call(
        md_call("https://klook.com/a"), "t1", "Verify you are human", False
    )
    refusal = web_gate.before_call(md_call("https://klook.com/b"), "t2")
    assert "rests it until" in refusal and "Neko" in refusal
    assert web_gate.before_call(neko_visit("https://www.klook.com/b"), "t3") is None


def test_neko_only_site_is_sent_to_neko(clock):
    web_gate.NEKO_SITES_FILE.write_text("# challenged before\nklook.com\n")
    refusal = web_gate.before_call(md_call("https://www.klook.com/activity/1"), "t1")
    assert "Neko" in refusal
    assert (
        web_gate.before_call(neko_visit("https://www.klook.com/activity/1"), "t2")
        is None
    )


def test_bot_challenge_adds_site_to_neko_list(clock):
    blocked = '{"detail": "Blocked by anti-bot protection: DataDome captcha"}'
    web_gate.after_call(md_call("https://shop.example.com/a"), "t1", blocked, False)
    clock.pause(24 * 3600)
    assert "Neko" in web_gate.before_call(md_call("https://shop.example.com/b"), "t2")


def test_a_site_the_gate_listed_itself_is_tried_again_after_two_weeks(clock):
    web_gate.NEKO_SITES_FILE.write_text("klook.com  # shows a captcha\n")
    web_gate._add_neko_sites(["code.example.com"])
    clock.pause(13 * 86400)
    assert web_gate._neko_sites() == ["klook.com", "code.example.com"]
    clock.pause(2 * 86400)
    assert web_gate._neko_sites() == ["klook.com"]
    web_gate._add_neko_sites(["code.example.com"])  # it showed a challenge again
    assert web_gate._neko_sites() == ["klook.com", "code.example.com"]


def test_rate_limit_rests_site_but_keeps_crawl4ai(clock):
    web_gate.after_call(
        md_call("https://code.example.com/a"), "t1", "429 Too Many Requests", False
    )
    clock.pause(24 * 3600)
    assert web_gate.before_call(md_call("https://code.example.com/b"), "t2") is None


@pytest.mark.parametrize(
    "answer",
    [
        '{"price": 429, "currency": "EUR"}',
        '{"id": 403, "name": "garden hose"}',
        "The talk is in room 403",
        "# demo\n\nSolves hCaptcha and reCAPTCHA widgets in your own test pages.",
        "ok: the test expects status 403 for an anonymous caller",
        "Blocked by anti-bot protection: Structural: minimal_text (271 bytes)",
        "Press and hold the button. The DataDome and PerimeterX docs explain more.",
    ],
)
def test_a_number_or_a_word_in_ordinary_content_is_not_a_block(answer, clock):
    web_gate.after_call(md_call("https://code.example.com/a"), "t1", answer, False)
    assert web_gate.before_call(md_call("https://code.example.com/b"), "t2") is None
    assert "example.com" not in web_gate._neko_sites()


@pytest.mark.parametrize(
    "answer",
    [
        "\U0001f6ab Website Error (403): Access blocked",
        "The server returned HTTP 403 Forbidden.",
        '{"bytes": 9, "code": 429, "codeText": "Too Many Requests"}',
        "HTTP/2 429 \r\nretry-after: 24",
        "Exit code 22\nThe requested URL returned error: 403",
        "ERROR 429: Too Many Requests.",
        '{"url": "https://code.example.com/a", "status_code": 403}',
        "<title>Access Denied</title>",
        "Error 1015 You are being rate limited",
    ],
)
def test_a_refusing_status_rests_the_site(answer, clock):
    web_gate.after_call(md_call("https://code.example.com/a"), "t1", answer, False)
    refusal = web_gate.before_call(md_call("https://code.example.com/b"), "t2")
    assert "rests it" in refusal
    assert "example.com" not in web_gate._neko_sites()  # a status is not a challenge


@pytest.mark.parametrize(
    "page",
    [
        "Just a moment...",
        "Verifying your browser\nComplete the check below to continue",
        "Verify you are human by completing the action below.",
        "Request unsuccessful. Incapsula incident ID: 123-456",
        "Please complete the security check to access this page.",
        '<script src="https://geo.captcha-delivery.com/c.js"></script>',
    ],
)
def test_a_challenge_page_sends_the_site_to_neko(page, clock):
    web_gate.after_call(md_call("https://code.example.com/a"), "t1", page, False)
    assert "example.com" in web_gate._neko_sites()


def helper_event(title, url, result):
    event = neko_event("run_code", title, url, result=result)
    event["tool_input"] = {"code": "// captcha-helper\nasync (page) => {}"}
    return event


def test_challenge_offers_the_checkbox_helper_before_the_user(
    clock, monkeypatch, capsys
):
    challenged = neko_event("navigate", "Just a moment...", "https://www.klook.com/x")
    offer = run_hook(challenged, monkeypatch, capsys)
    assert web_gate.CHECKBOX_HELPER in offer and "try 1 of 2" in offer
    assert clock.notified == []
    still = {"clicked": True, "widget": "turnstile", "imageGrid": False}
    offer = run_hook(
        helper_event("Just a moment...", "https://www.klook.com/x", still),
        monkeypatch,
        capsys,
    )
    assert "try 2 of 2" in offer
    handover = run_hook(
        helper_event("Just a moment...", "https://www.klook.com/x", still),
        monkeypatch,
        capsys,
    )
    assert "Do not wait" in handover and "new tab" in handover
    assert len(clock.notified) == 1
    run_hook(challenged, monkeypatch, capsys)
    assert len(clock.notified) == 1, "one notification per waiting site"


def test_picture_grid_goes_straight_to_the_user(clock, monkeypatch, capsys):
    grid = {"clicked": True, "widget": "recaptcha", "imageGrid": True}
    handover = run_hook(
        helper_event("Sign up", "https://shop.example.com/join", grid),
        monkeypatch,
        capsys,
    )
    assert "Do not wait" in handover and len(clock.notified) == 1


def test_helper_that_clears_the_challenge_ends_the_wait(clock, monkeypatch, capsys):
    run_hook(
        neko_event("navigate", "Just a moment...", "https://www.klook.com/x"),
        monkeypatch,
        capsys,
    )
    passed = {"clicked": True, "widget": "turnstile", "imageGrid": False}
    assert (
        run_hook(
            helper_event("Klook", "https://www.klook.com/x", passed),
            monkeypatch,
            capsys,
        )
        is None
    )


def test_clean_neko_read_clears_a_solved_challenge(clock, monkeypatch, capsys):
    run_hook(
        neko_event("navigate", "Just a moment...", "https://www.klook.com/x"),
        monkeypatch,
        capsys,
    )
    run_hook(
        neko_event("evaluate", "Klook", "https://www.klook.com/x", result="Tours"),
        monkeypatch,
        capsys,
    )
    later = neko_event("navigate", "Just a moment...", "https://www.reuters.com/a")
    handover = run_hook(later, monkeypatch, capsys)
    assert "klook.com" not in handover


def test_waiting_challenge_is_forgotten_after_a_day(clock, monkeypatch, capsys):
    run_hook(
        neko_event("navigate", "Just a moment...", "https://www.klook.com/x"),
        monkeypatch,
        capsys,
    )
    clock.pause(25 * 3600)
    later = neko_event("navigate", "Just a moment...", "https://www.reuters.com/a")
    assert "klook.com" not in run_hook(later, monkeypatch, capsys)


def test_google_in_neko_is_paced_as_a_search(clock):
    google = neko_visit("https://www.google.com/search?q=tide+tables")
    scholar = neko_visit("https://scholar.google.com/scholar?q=llm+evaluation")
    assert google.kind == scholar.kind == "search" and google.watched
    assert neko_visit("https://www.google.com/maps/place/x").kind == "read"
    assert web_gate._buckets_for(google) == ["search"]


def test_extra_neko_connection_is_gated_like_the_first(clock, monkeypatch, capsys):
    event = neko_event(
        "navigate", "Just a moment...", "https://www.klook.com/activity/1"
    )
    event["tool_name"] = "mcp__neko-browser-2__browser_navigate"
    assert "klook.com" in run_hook(event, monkeypatch, capsys)


def search_call(query):
    return web_gate.describe_call("mcp__searxng__searxng_web_search", {"query": query})


def test_searches_burst_then_settle_to_one_per_refill(clock, monkeypatch):
    monkeypatch.setattr(web_gate, "SEARCH_GAP_SECONDS", (0.0, 0.0))
    started = clock.now
    for number in range(web_gate.SEARCH_BURST):
        assert web_gate.before_call(search_call(f"q{number}"), f"s{number}") is None
        web_gate.after_call(search_call(f"q{number}"), f"s{number}", "", failed=True)
    assert clock.now == started, "the burst ran without waiting"

    for number in range(100):
        tool_use_id = f"late{number}"
        refusal = web_gate.before_call(search_call(tool_use_id), tool_use_id)
        while refusal:  # it names the time to retry, and the agent reads meanwhile
            assert "do other work first" in refusal
            clock.pause(15)
            refusal = web_gate.before_call(search_call(tool_use_id), tool_use_id)
        web_gate.after_call(search_call(tool_use_id), tool_use_id, "", failed=True)
    assert clock.now - started == pytest.approx(100 * web_gate.SEARCH_REFILL_SECONDS)


def captcha_log():
    lines = []
    for log_file in sorted(web_gate.LOG_DIR.glob("web-*.jsonl")):
        lines += [json.loads(line) for line in log_file.read_text().splitlines()]
    return [r for r in lines if r["event"] == "Captcha"]


def test_captcha_lifecycle_is_logged_for_a_postmortem(clock, monkeypatch, capsys):
    url = "https://www.klook.com/x"
    challenged = neko_event("navigate", "Just a moment...", url)
    challenged["session_id"] = "s1"
    run_hook(challenged, monkeypatch, capsys)
    still = {"clicked": True, "widget": "turnstile", "ticked": False}
    for _ in range(2):
        run_hook(helper_event("Just a moment...", url, still), monkeypatch, capsys)
    clock.pause(600)
    run_hook(neko_event("evaluate", "Klook", url, result="Tours"), monkeypatch, capsys)

    stages = [r["stage"] for r in captcha_log()]
    assert stages == [
        "seen",
        "offered",
        "helper",
        "offered",
        "helper",
        "handed_over",
        "cleared",
    ]
    seen, helper, cleared = captcha_log()[0], captcha_log()[2], captcha_log()[-1]
    assert seen["session_id"] == "s1" and seen["tool_use_id"] == "t1"
    assert seen["url"] == url and seen["signal"] == "Just a moment..."
    assert helper["report"] == still and helper["try_number"] == 1
    assert cleared["by"] == "later_read" and cleared["tries"] == 2
    assert cleared["waited_s"] == 600


def test_helper_that_passes_logs_who_cleared_it(clock, monkeypatch, capsys):
    url = "https://www.klook.com/x"
    run_hook(neko_event("navigate", "Just a moment...", url), monkeypatch, capsys)
    passed = {"clicked": True, "widget": "turnstile", "ticked": True}
    run_hook(helper_event("Klook", url, passed), monkeypatch, capsys)
    assert [r["stage"] for r in captcha_log()][-2:] == ["helper", "cleared"]
    assert captcha_log()[-1]["by"] == "helper"


def test_helper_on_an_unflagged_page_logs_only_the_try(clock, monkeypatch, capsys):
    report = {"clicked": False, "reason": "no checkbox found"}
    run_hook(
        helper_event("Sign up", "https://shop.example.com/join", report),
        monkeypatch,
        capsys,
    )
    assert [r["stage"] for r in captcha_log()] == ["seen", "helper", "handed_over"]


def test_unsolved_challenge_is_logged_as_expired(clock, monkeypatch, capsys):
    run_hook(
        neko_event("navigate", "Just a moment...", "https://www.klook.com/x"),
        monkeypatch,
        capsys,
    )
    clock.pause(25 * 3600)
    run_hook(
        neko_event("navigate", "Just a moment...", "https://www.reuters.com/a"),
        monkeypatch,
        capsys,
    )
    expired = [r for r in captcha_log() if r["stage"] == "expired"]
    assert len(expired) == 1 and expired[0]["sites"] == ["klook.com"]


def test_gate_crash_is_logged(clock, monkeypatch, capsys):
    def explode(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(web_gate, "neko_handover", explode)
    monkeypatch.setattr(
        "sys.stdin",
        __import__("io").StringIO(
            json.dumps(neko_event("navigate", "Klook", "https://www.klook.com/x"))
        ),
    )
    web_gate.run()
    lines = (web_gate.LOG_DIR / next(web_gate.LOG_DIR.iterdir()).name).read_text()
    errors = [json.loads(x) for x in lines.splitlines() if '"GateError"' in x]
    assert errors and "boom" in errors[0]["error"]


def test_helper_run_without_a_tab_list_is_still_logged(clock, monkeypatch, capsys):
    """Neko prints its tab list only when tabs change, so a helper reports its own page."""
    url = "https://www.klook.com/x"
    run_hook(neko_event("navigate", "Just a moment...", url), monkeypatch, capsys)
    report = {"dragged": True, "passed": False, "url": url, "title": "Just a moment..."}
    event = helper_event("unused", url, report)
    text = event["tool_response"][0]["text"]
    event["tool_response"][0]["text"] = text.split("### Ran Playwright code")[0]
    offer = run_hook(event, monkeypatch, capsys)
    assert "try 2 of 2" in offer and web_gate.SLIDER_HELPER in offer
    assert [r["stage"] for r in captcha_log()][-2:] == ["helper", "offered"]


# --- page loads inside a browser_run_code script ------------------------------------


def run_code_event(hook_event, code="async (page) => page.goto('https://example.com')"):
    return {
        "hook_event_name": hook_event,
        "tool_name": "mcp__neko-browser-2__browser_run_code",
        "tool_use_id": "t9",
        "tool_input": {"code": code},
        "tool_response": [{"type": "text", "text": "### Result\n1"}],
    }


def pre_tool_answer(event, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps(event)))
    web_gate.main()
    return json.loads(capsys.readouterr().out).get("hookSpecificOutput", {})


def test_allowed_run_code_first_tells_the_warden_its_tab(clock, monkeypatch, capsys):
    monkeypatch.setattr(web_gate, "_start_warden", lambda tool_use_id: 40123)
    answer = pre_tool_answer(run_code_event("PreToolUse"), monkeypatch, capsys)
    assert answer["permissionDecision"] == "allow"
    code = answer["updatedInput"]["code"]
    assert "http://127.0.0.1:40123/own" in code
    assert "http://127.0.0.1:40123/admit" in code
    assert "await (async (page) => page.goto('https://example.com'))(page);" in code
    assert code.endswith("finally { page.goto = webGateGoto; } }")
    monkeypatch.setattr(web_gate, "_start_warden", lambda tool_use_id: None)
    assert pre_tool_answer(run_code_event("PreToolUse"), monkeypatch, capsys) == {}


@pytest.mark.parametrize(
    "code",
    [
        "async (page) => (await page.request.get(url)).text()",
        "async (page) => page.context().request.post('https://maps.google.com/x')",
        "async (page) => page.constructor.constructor('return process')()",
        "async (page) => { const s = await page.context().newCDPSession(page); }",
        "async (page) => page.context().pages()[0].goto('https://example.com')",
        "async (page) => (await page.context().newPage()).goto('https://example.com')",
    ],
)
def test_run_code_that_gets_pages_around_the_browser_is_refused(
    code, clock, monkeypatch, capsys
):
    monkeypatch.setattr(web_gate, "_start_warden", lambda tool_use_id: 40123)
    answer = pre_tool_answer(run_code_event("PreToolUse", code), monkeypatch, capsys)
    assert answer["permissionDecision"] == "deny"


@pytest.mark.parametrize("helper", ["drag-slider.js", "click-checkbox.js"])
def test_captcha_helpers_and_local_queues_pass_the_script_check(helper):
    code = (PLUGIN / "neko" / helper).read_text()
    assert web_gate.script_trick(code) is None
    assert (
        web_gate.script_trick(
            "async (page) => page.request.get(`http://127.0.0.1:8771/q?n=${n}`)"
        )
        is None
    )


def test_page_loads_in_a_script_share_the_site_pace_with_browser_navigate(clock):
    assert (
        web_gate.before_call(neko_visit("https://www.google.com/maps/place/A"), "t1")
        is None
    )
    web_gate.after_call(
        neko_visit("https://www.google.com/maps/place/A"), "t1", "", failed=False
    )
    started = clock.now
    assert (
        web_gate.admit_page_load("https://www.google.com/maps/place/B", "t9#1") is None
    )
    low, high = web_gate.SITE_GAP_SECONDS
    assert low <= clock.now - started <= high


def test_script_page_load_waits_less_than_playwrights_goto_timeout(clock):
    for n in range(3):
        web_gate.before_call(neko_visit(f"https://example.com/{n}"), f"t{n}")
    refusal = web_gate.admit_page_load("https://example.com/3", "t9#1")
    assert refusal and f"over {web_gate.GOTO_MAX_WAIT_SECONDS} s" in refusal


def test_challenge_in_a_script_page_starts_the_captcha_flow(clock):
    web_gate.admit_page_load("https://www.klook.com/activity/1", "t9#1")
    handover = web_gate.page_loaded(
        "https://www.klook.com/activity/1", "Just a moment...", "", "t9#1"
    )
    assert "klook.com" in handover and web_gate.CHECKBOX_HELPER in handover
    with web_gate._locked_state() as state:
        assert "t9#1" not in state["in_flight"]
        assert "klook.com" in state["waiting"]


def test_ending_run_code_stops_the_warden_and_passes_on_its_notes(
    clock, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(web_gate, "WARDEN_DIR", tmp_path)
    (tmp_path / "t9.pid").write_text("999999999")
    (tmp_path / "t9.notes").write_text(
        "klook.com is showing a challenge" + web_gate.WARDEN_NOTE_END
    )
    web_gate.admit_page_load("https://example.com/", "t9#1")
    context = run_hook(run_code_event("PostToolUseFailure"), monkeypatch, capsys)
    assert context == "klook.com is showing a challenge"
    assert not list(tmp_path.glob("t9.*"))
    with web_gate._locked_state() as state:
        assert state["in_flight"] == {}


def searxng_event(**extra):
    return {
        "hook_event_name": "PreToolUse",
        "session_id": "s1",
        "tool_name": "mcp__searxng__searxng_web_search",
        "tool_use_id": "t1",
        "tool_input": {"query": "garden hose"},
        **extra,
    }


def searxng_denial(event, monkeypatch, capsys):
    """Why the hook refuses this SearXNG search, or None when it lets it through."""
    monkeypatch.setattr(web_gate, "HOOK_EVENT", {})
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps(event)))
    web_gate.main()
    printed = capsys.readouterr().out
    if not printed:
        return None
    return json.loads(printed)["hookSpecificOutput"]["permissionDecisionReason"]


def test_searxng_is_sent_to_google_in_neko_while_neko_is_up(clock, monkeypatch, capsys):
    monkeypatch.setattr(web_gate, "_neko_is_up", lambda: True)
    denial = searxng_denial(searxng_event(), monkeypatch, capsys)
    assert "https://www.google.com/search?q=" in denial
    curl = searxng_event(
        tool_name="Bash",
        tool_input={"command": "curl -s 'http://localhost:8888/search?q=garden+hose'"},
    )
    assert "Google in Neko" in searxng_denial(curl, monkeypatch, capsys)


def test_searxng_runs_when_neko_is_down_or_a_subagent_asks(clock, monkeypatch, capsys):
    monkeypatch.setattr(web_gate, "_neko_is_up", lambda: False)
    assert searxng_denial(searxng_event(), monkeypatch, capsys) is None
    monkeypatch.setattr(web_gate, "_neko_is_up", lambda: True)
    web_gate.after_call(search_call("first"), "t1", "", failed=False)
    subagent = searxng_event(agent_id="a1", tool_use_id="t2")
    assert searxng_denial(subagent, monkeypatch, capsys) is None


def test_searxng_runs_while_a_google_challenge_waits(clock, monkeypatch, capsys):
    monkeypatch.setattr(web_gate, "_neko_is_up", lambda: True)
    asked = "https://www.google.com/search?q=garden+hose"
    challenged = neko_event(
        "navigate", asked, f"https://www.google.com/sorry/index?continue={asked}"
    )
    assert "google.com is showing a challenge" in run_hook(
        challenged, monkeypatch, capsys
    )
    assert searxng_denial(searxng_event(), monkeypatch, capsys) is None
    clock.pause(web_gate.WAITING_CHALLENGE_SECONDS + 1)
    assert searxng_denial(searxng_event(), monkeypatch, capsys)


def test_searxng_stands_in_for_a_while_after_a_failed_google_load(
    clock, monkeypatch, capsys
):
    monkeypatch.setattr(web_gate, "_neko_is_up", lambda: True)
    google = neko_visit("https://www.google.com/search?q=garden+hose")
    web_gate.after_call(google, "g1", "Error: Timeout", failed=True)
    assert searxng_denial(searxng_event(), monkeypatch, capsys) is None
    clock.pause(web_gate.GOOGLE_RETRY_SECONDS + 1)
    assert searxng_denial(searxng_event(), monkeypatch, capsys)


@pytest.mark.parametrize(
    "command",
    [
        "cd /tmp\ncurl https://shop.example.com/",
        "timeout 20 curl https://shop.example.com/",
        "timeout -s KILL 20 curl https://shop.example.com/",
        "sudo -E curl https://shop.example.com/",
        "env HTTPS_PROXY=http://127.0.0.1:1 curl https://shop.example.com/",
        "time wget https://shop.example.com/",
        "echo https://shop.example.com/ | xargs -n 1 curl",
        "/usr/bin/curl https://shop.example.com/",
        "for page in a b; do curl https://shop.example.com/$page; done",
        "if curl -sf https://shop.example.com/; then echo up; fi",
        'echo "got $(curl -s "https://shop.example.com/")"',
        "echo it\\'s; curl https://shop.example.com/",
        "cd x && curl https://shop.example.com/",
        "x=$(curl -s https://shop.example.com/)",
        'x="$(curl -s https://shop.example.com/ | jq .)"',
        "sudo -u bob curl https://shop.example.com/",
        "timeout -k 5 20 curl https://shop.example.com/",
        "http_proxy= curl https://shop.example.com/",
        "cat f | xargs -n1 curl https://shop.example.com/",
        "curl \\\n  https://shop.example.com/",
        'for u in a; do\n  curl https://shop.example.com/"$u"\ndone',
        "{ curl https://shop.example.com/; }",
        'echo "$((1+2))"; curl https://shop.example.com/; echo "done"',
    ],
)
def test_a_fetch_command_is_seen_wherever_the_shell_runs_it(command):
    call = web_gate.describe_call("Bash", {"command": command})
    assert call.sites == ("example.com",)


@pytest.mark.parametrize(
    "command",
    [
        'echo "try: curl https://shop.example.com/"',
        "git commit -m 'docs:\ncurl https://shop.example.com/'",
        "ls  # then; curl https://shop.example.com/",
        "cat ./curl-notes.md curl.log && echo https://shop.example.com/",
        "rg curl docs/ && echo https://shop.example.com/",
        "ssh host curl https://shop.example.com/",
        "which curl && echo https://shop.example.com/",
        "brew install curl && echo https://shop.example.com/",
    ],
)
def test_curl_that_is_only_named_is_not_a_fetch(command):
    assert web_gate.describe_call("Bash", {"command": command}) is None


@pytest.mark.parametrize(
    "command",
    ["\n" * 20000, "timeout\n" * 5000, "env" + " -a env" * 22 + " x"],
    ids=["blank lines", "wrapper on every line", "options that read as wrappers"],
)
def test_a_long_command_is_read_quickly(command):
    started = time.process_time()
    web_gate.describe_call("Bash", {"command": command})
    # Each takes milliseconds; the bound leaves room for a slow machine.
    assert time.process_time() - started < 0.5


@pytest.mark.parametrize(
    "code",
    [
        "async (page) => { const r = page.request; return r.get('https://a.example') }",
        "async (page) => page['request'].get('https://a.example')",
        "async (page) => { const { request: r } = page; await r.get(url) }",
        "async (page) => page.context().request\n  .get('https://a.example')",
    ],
)
def test_the_request_client_under_another_name_is_refused(code):
    assert web_gate.script_trick(code)


@pytest.mark.parametrize(
    "code",
    [
        "async (page) => page.on('request', request => console.log(request.url()))",
        "async (page) => page.route('**/*', route => route.request().url())",
        "async (page) => page.waitForRequest(r => r.url().includes('/api/request'))",
        "async (page) => page['request'].get('http://127.0.0.1:8771/q')",
    ],
)
def test_request_events_and_route_handlers_stay_allowed(code):
    assert web_gate.script_trick(code) is None


@pytest.mark.parametrize(
    "tool, tool_input",
    [
        ("mcp__crawl4ai__md", {"url": "https://[example.com/page"}),
        ("mcp__crawl4ai__crawl", {"urls": ["https://example.org/", "https:///a"]}),
        ("mcp__neko-browser__browser_navigate", {"url": "example.com/page"}),
        ("WebFetch", {"url": "https://example.com:80a/"}),
    ],
)
def test_a_malformed_address_is_refused_with_the_way_out(tool, tool_input, clock):
    call = web_gate.describe_call(tool, tool_input)
    refusal = web_gate.before_call(call, "t1")
    assert "not a whole web address" in refusal
    assert "https://example.com/page" in refusal


@pytest.mark.parametrize("url", ["about:blank", "localhost:3000", "http://127.0.0.1/x"])
def test_a_local_or_blank_page_still_passes_the_gate_unpaced(url):
    navigate = "mcp__neko-browser__browser_navigate"
    assert web_gate.describe_call(navigate, {"url": url}) is None


def test_a_pattern_in_a_command_does_not_hide_the_address_it_fetches():
    command = "curl -s https://example.com/a | grep -o 'https://[a-z]*/b'"
    call = web_gate.describe_call("Bash", {"command": command})
    assert call.sites == ("example.com",)


def test_a_closing_dot_on_the_host_does_not_get_round_the_gate(clock):
    web_gate.NEKO_SITES_FILE.write_text("klook.com\n")
    call = md_call("https://www.klook.com./activity/1")
    assert call.sites == ("klook.com",)
    assert call.cache_key == md_call("https://klook.com/activity/1").cache_key
    assert "Neko-only list" in web_gate.before_call(call, "t1")
    assert web_gate._is_private("http://printer.local./")
    assert web_gate._is_malformed("https://./page")


def test_a_feature_crawl4ai_has_switched_off_does_not_rest_the_site(clock):
    # what the MCP bridge returns for execute_js on a stock server
    refusal = json.dumps(
        {
            "error": 403,
            "detail": '{"detail":"execute_js endpoint is disabled. '
            'Set CRAWL4AI_EXECUTE_JS_ENABLED=true to enable."}',
        }
    )
    call = web_gate.describe_call(
        "mcp__crawl4ai__execute_js", {"url": "https://example.com/a"}
    )
    web_gate.after_call(call, "t1", refusal, failed=True)
    clock.pause(60)
    assert web_gate.before_call(call, "t2") is None


ASK_STATUS = "curl -s -w '%{http_code}' https://code.example.com/a"


@pytest.mark.parametrize(
    ("command", "output", "rests"),
    [
        (ASK_STATUS, "429", True),
        (ASK_STATUS, "local_rate_limited\n429", True),
        (ASK_STATUS, "429 text/plain", True),
        (ASK_STATUS, "<html></html>\n403 text/html; charset=utf-8\n", True),
        # a number curl was not asked for, such as a file size from another command
        ("curl -s https://code.example.com/a; wc -c < b", "403", False),
        # two sites: the text does not say which one refused
        (f"{ASK_STATUS} https://docs.example.org/b", "200\n403", False),
    ],
)
def test_a_printed_status_rests_only_the_site_that_sent_it(
    command, output, rests, clock
):
    call = web_gate.describe_call("Bash", {"command": command})
    web_gate.after_call(call, "t1", output, False)
    refusal = web_gate.before_call(md_call("https://code.example.com/b"), "t2")
    assert ("rests it" in (refusal or "")) is rests


def test_the_owners_own_site_is_never_rested(clock, monkeypatch):
    monkeypatch.setattr(
        web_gate,
        "_scout_setting",
        lambda section, key, default: (
            ["app.example.com"] if (section, key) == ("gate", "own_sites") else default
        ),
    )
    web_gate.after_call(
        md_call("https://example.com/a"), "t1", "Just a moment...", False
    )
    assert web_gate.before_call(md_call("https://example.com/b"), "t2") is None


@pytest.mark.parametrize(
    ("address", "sites"),
    [
        ("https://example.com$path", ("example.com",)),
        ("https://example.com/${page}?q=1", ("example.com",)),
        ("$address", None),
        ("https://$host/page", None),
    ],
)
def test_a_shell_variable_is_not_part_of_a_site(address, sites):
    call = web_gate.describe_call("Bash", {"command": f'curl -s "{address}"'})
    assert (call.sites if call else None) == sites
