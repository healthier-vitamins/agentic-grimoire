"""Tests for tools/web_facts.py discovery. Run from the plugin folder: uvx --python 3.12 pytest tests"""

import doctest
import http.server
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

WEB_FACTS_PATH = Path(__file__).resolve().parent.parent / "tools" / "web_facts.py"
loader = importlib.machinery.SourceFileLoader("web_facts", str(WEB_FACTS_PATH))
web_facts = importlib.util.module_from_spec(
    importlib.util.spec_from_loader("web_facts", loader)
)
loader.exec_module(web_facts)

QUERIES = ["luma review", "luma complaints"]
HITS = {
    "yours": {
        "luma review": [
            {
                "title": "Luma guide",
                "url": "https://www.luma.example/guide?utm_source=x",
                "snippet": "local snippet",
            },
            {"title": "Only local", "url": "https://local.example/a", "snippet": ""},
        ],
        "luma complaints": [
            {"title": "Gripes", "url": "https://gripes.example/k", "snippet": "bad"}
        ],
    },
    "claude": {
        "luma review": [
            {"title": "Only claude", "url": "https://claude.example/n"},
            {"title": "Luma Guide!", "url": "https://luma.example/guide"},
        ],
        "luma complaints": [{"title": "Gripes", "url": "https://gripes.example/k"}],
    },
    "codex": {
        "luma review": [
            {
                "title": "Luma guide",
                "url": "https://luma.example/guide?highlight=luma",
                "snippet": "c",
            }
        ],
        "luma complaints": [
            {"title": "Only codex", "url": "https://codex.example/c", "snippet": ""}
        ],
    },
}
ITEM = {"id": "luma", "queries": QUERIES, "ask": "how is it"}


def test_the_google_helper_gets_the_result_count_through_the_link_it_was_loaded_by(
    monkeypatch, tmp_path
):
    """Tether loads web-facts through scout's `current` link and asks for 10 results."""
    link = tmp_path / "current"
    link.symlink_to(WEB_FACTS_PATH.parent.parent)
    linked_loader = importlib.machinery.SourceFileLoader(
        "linked_web_facts", str(link / "tools" / "web_facts.py")
    )
    linked = importlib.util.module_from_spec(
        importlib.util.spec_from_loader("linked_web_facts", linked_loader)
    )
    monkeypatch.setitem(sys.modules, "linked_web_facts", linked)
    monkeypatch.setattr(sys, "path", sys.path[:])
    linked_loader.exec_module(linked)
    linked.HITS_PER_QUERY = 10
    commands = []
    monkeypatch.setattr(
        linked.subprocess,
        "run",
        lambda command, **options: (
            commands.append(command) or subprocess.CompletedProcess(command, 0, "{}")
        ),
    )
    linked._run_google_helper("https://www.google.com/search?q=luma")
    assert commands == [
        [
            "node",
            str(link / "neko" / "google-search.mjs"),
            "https://www.google.com/search?q=luma",
            "10",
        ]
    ]


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Runs research_item with fake searches and returns (report, the one web-log record)."""
    monkeypatch.setattr(web_facts, "NATIVE_CACHE", tmp_path / "native")
    monkeypatch.setattr(web_facts.web_gate, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(web_facts.web_gate, "_notify", lambda *args: None)
    logged = []
    started = {"claude": threading.Event(), "codex": threading.Event()}
    monkeypatch.setattr(web_facts.web_gate, "_write_log", logged.append)
    monkeypatch.setattr(web_facts.web_gate, "_neko_sites", list)
    monkeypatch.setattr(web_facts, "read_page", lambda url: ("page text " * 30, None))
    readers = {
        name: lambda url, ask, name=name: (f"{name} notes", None)
        for name in ("claude", "codex")
    }
    monkeypatch.setattr(web_facts, "NATIVE_READERS", readers)
    monkeypatch.setattr(
        web_facts,
        "extract_answer",
        lambda ask, results, pages, stay_local: {"answer": "ok"},
    )
    monkeypatch.setattr(web_facts, "native_unavailable", lambda name: None)

    def google(query):
        assert all(event.wait(5) for event in started.values()), (
            "native searches should already be running"
        )
        return HITS["yours"][query], None

    def searxng(query):
        raise AssertionError("SearXNG runs only when Google in Neko is off")

    def native(name):
        def fake(query):
            started[name].set()
            return HITS[name][query]

        return fake

    searches = {"claude": native("claude"), "codex": native("codex")}
    monkeypatch.setattr(web_facts, "NATIVE_SEARCHES", searches)
    monkeypatch.setattr(web_facts, "google_search", google)
    monkeypatch.setattr(web_facts, "search", searxng)

    def go(item=ITEM, native_off=None, **overrides):
        """overrides: google_search=..., search=..., claude=..., codex=..., native_unavailable=..."""
        for name, fake in overrides.items():
            if name in searches:
                searches[name] = fake
            else:
                monkeypatch.setattr(web_facts, name, fake)
        if native_off or overrides:
            for event in started.values():
                event.set()  # these cases don't all run the started-flag fakes
        report = web_facts.research_item(item, 2, native_off)
        return report, logged[-1]

    return go


def statuses(report):
    return {
        name: state["status"]
        for name, state in report["discovery"]["providers"].items()
    }


def test_docstring_examples():
    assert doctest.testmod(web_facts).failed == 0


def test_three_searches_overlap_and_unique_hits_keep_every_hit(run):
    report, _ = run()
    results = {r["url"]: r for r in report["discovery"]["results"]}
    # Two searches found the gripes page, so it passes Claude's first hit.
    assert list(results) == [
        "https://www.luma.example/guide?utm_source=x",
        "https://gripes.example/k",
        "https://claude.example/n",
        "https://codex.example/c",
        "https://local.example/a",
    ]
    guide = results["https://www.luma.example/guide?utm_source=x"]
    assert guide["found_by"] == ["yours", "codex", "claude"]
    assert [(h["provider"], h["rank"], h["url"]) for h in guide["hits"]] == [
        ("yours", 1, "https://www.luma.example/guide?utm_source=x"),
        ("codex", 1, "https://luma.example/guide?highlight=luma"),
        ("claude", 2, "https://luma.example/guide"),
    ]
    assert web_facts.coverage(report["discovery"]) == {
        "yours": {"pages": 3, "only_here": 1, "missed": 2},
        "claude": {"pages": 3, "only_here": 1, "missed": 2},
        "codex": {"pages": 2, "only_here": 1, "missed": 3},
    }
    assert report["read_found_by"]["https://gripes.example/k"] == ["yours", "claude"]
    assert statuses(report) == {"yours": "ok", "claude": "ok", "codex": "ok"}


def test_chart_shows_each_search_rank_and_verdicts(run):
    report, _ = run()
    chart = web_facts.comparison_chart(report["discovery"])
    assert "Different pages found: 5. Found by every working search: 1." in chart
    assert (
        "| [Luma guide](https://www.luma.example/guide?utm_source=x) | Yours #1, Claude #2, Codex #1 |"
        in chart
    )
    assert "| [Only codex](https://codex.example/c) | Codex #1 |" in chart
    assert "- **Codex**: 2 found, 1 of them by no other search." in chart


def test_native_switched_off_keeps_local_results_and_reading_order(run):
    report, record = run(native_off="--no-native")
    assert [r["found_by"] for r in report["discovery"]["results"]] == [["yours"]] * 3
    assert statuses(report) == {
        "yours": "ok",
        "claude": "unavailable",
        "codex": "unavailable",
    }
    assert report["pages_read"] == [
        "https://www.luma.example/guide?utm_source=x",
        "https://gripes.example/k",
    ]
    assert record["providers"]["codex"]["queries"][0]["reason"] == "--no-native"


def test_missing_cli_marks_only_that_search_unavailable(run):
    report, _ = run(
        native_unavailable=lambda name: (
            "codex CLI not on PATH" if name == "codex" else None
        )
    )
    assert statuses(report) == {"yours": "ok", "claude": "ok", "codex": "unavailable"}
    assert (
        "- **Codex**: unavailable (codex CLI not on PATH)."
        in web_facts.comparison_chart(report["discovery"])
    )


def test_native_failure_is_recorded_and_other_hits_carry_on(run):
    def broken(query):
        raise RuntimeError(f"claude exited 1 while searching {query}")

    report, record = run(
        claude=broken, google_search=lambda q: (HITS["yours"][q], None)
    )
    assert statuses(report)["claude"] == "failed"
    assert len(report["discovery"]["results"]) == 4
    reason = record["providers"]["claude"]["queries"][0]["reason"]
    assert "luma review" not in reason and reason.startswith("failed: claude exited 1")


def test_google_in_neko_answers_first(run):
    report, _ = run()
    tiers = [q["tier"] for q in report["discovery"]["providers"]["yours"]["queries"]]
    assert tiers == ["neko", "neko"]
    assert "- **Yours** via Google in Neko ×2: 3 found" in web_facts.comparison_chart(
        report["discovery"]
    )


def test_a_google_challenge_falls_back_to_searxng_for_the_rest_of_the_run(run):
    google_calls, searxng_calls = [], []
    challenged = lambda q: (
        google_calls.append(q) or ([], "showed a challenge (tab left open in Neko)")
    )
    searxng = lambda q: searxng_calls.append(q) or (HITS["yours"][q], None)
    report, record = run(google_search=challenged, search=searxng)
    assert google_calls == ["luma review"] and searxng_calls == QUERIES
    yours = report["discovery"]["providers"]["yours"]
    assert yours["status"] == "ok" and [q["tier"] for q in yours["queries"]] == [
        "searxng",
        "searxng",
    ]
    assert (
        yours["queries"][0]["reason"]
        == "Google in Neko showed a challenge (tab left open in Neko)"
    )
    assert record["providers"]["yours"]["queries"][0]["tier"] == "searxng"
    chart = web_facts.comparison_chart(report["discovery"])
    assert (
        "- **Yours** via SearXNG ×2 (Google in Neko showed a challenge (tab left open in Neko)): 3 found"
        in chart
    )


def test_both_of_your_tiers_failing_keeps_native_results(run):
    report, record = run(
        google_search=lambda q: ([], "fetch failed: Neko unreachable"),
        search=lambda q: ([], "fetch failed: refused"),
    )
    assert statuses(report)["yours"] == "failed"
    assert all("yours" not in r["found_by"] for r in report["discovery"]["results"])
    assert record["coverage"]["yours"] == {"pages": 0, "only_here": 0, "missed": 4}


def test_private_queries_and_opted_out_items_skip_native(run):
    item = {"id": "p", "queries": ["luma review", "call +1 555 010 0100"], "ask": "?"}
    calls = []
    record_call = lambda q: calls.append(q) or []
    report, _ = run(
        item=item,
        google_search=lambda q: ([], None),
        claude=record_call,
        codex=record_call,
    )
    assert calls == ["luma review", "luma review"]
    claude = report["discovery"]["providers"]["claude"]
    assert claude["status"] == "partial" and claude["queries"][1]["status"] == "skipped"
    report, _ = run(
        item={**item, "native": False},
        google_search=lambda q: ([], None),
        claude=lambda q: 1 / 0,
    )
    assert statuses(report)["claude"] == "skipped"


def test_log_line_holds_the_mapping_without_query_text_or_url_queries(run):
    _, record = run()
    text = json.dumps(record)
    assert record["event"] == "SearchUnion" and record["mode"] == "items"
    assert (
        "luma review" not in text
        and "utm_source" not in text
        and "highlight" not in text
        and '"luma"' not in text
    )
    guide = record["results"][0]
    assert guide["url"] == "https://www.luma.example/guide" and guide["read"] is True
    assert [rank[0::2] for rank in guide["ranks"]] == [
        ["yours", 1],
        ["codex", 1],
        ["claude", 2],
    ]
    assert record["dedup"][0]["rule"] == "same after normalising"


def test_native_stream_errors_are_failures():
    error = json.dumps(
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "is_error": True, "content": "rate limited"}
                ]
            },
        }
    )
    with pytest.raises(RuntimeError, match="rate limited"):
        web_facts.parse_claude_stream(error)
    with pytest.raises(RuntimeError, match="no WebSearch call"):
        web_facts.parse_claude_stream(json.dumps({"type": "result"}))
    with pytest.raises(RuntimeError, match="turn.failed"):
        web_facts.parse_codex_stream(
            json.dumps({"type": "turn.failed", "error": {"message": "quota"}})
        )
    with pytest.raises(RuntimeError, match="no web search call"):
        web_facts.parse_codex_stream(json.dumps({"type": "turn.completed"}))


def test_a_repeat_native_search_within_a_day_comes_from_the_cache(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(web_facts, "NATIVE_CACHE", tmp_path)
    calls = []

    def fake(query):
        calls.append(query)
        return [{"title": "Luma", "url": "https://luma.example/"}]

    monkeypatch.setattr(web_facts, "NATIVE_SEARCHES", {"claude": fake})
    assert web_facts.cached_native("claude", "luma", live=False) == (
        [{"title": "Luma", "url": "https://luma.example/"}],
        None,
    )
    hits, age_hours = web_facts.cached_native("claude", "luma", live=False)
    assert (
        hits[0]["url"] == "https://luma.example/"
        and age_hours < 1
        and calls == ["luma"]
    )
    web_facts.cached_native("claude", "luma", live=True)
    assert calls == ["luma", "luma"]


def test_no_compare_and_the_config_switch_turn_native_search_off(monkeypatch):
    assert (
        web_facts.native_switch(["web-facts", "--compare", "q", "--no-compare"])
        == "--no-compare"
    )
    monkeypatch.setattr(
        web_facts.web_gate, "_scout_setting", lambda section, key, default: False
    )
    assert "config.toml" in web_facts.native_switch(["web-facts", "--compare", "q"])


@pytest.mark.parametrize("callers_path", ["/nonexistent", ""])
def test_a_service_without_local_bin_on_path_still_finds_the_commands(
    tmp_path, callers_path
):
    commands = tmp_path / ".local" / "bin"
    commands.mkdir(parents=True)
    for name in ("node", "claude", "codex"):
        (commands / name).write_text("#!/bin/sh\n")
        (commands / name).chmod(0o755)
    # An empty PATH entry means the current folder, so a file there must not be picked.
    current_folder = tmp_path / "current"
    current_folder.mkdir()
    (current_folder / "codex").write_text("#!/bin/sh\n")
    (current_folder / "codex").chmod(0o755)
    lookup = (
        "import sys; sys.path.insert(0, sys.argv[1]); import web_facts, shutil;"
        "print(*map(shutil.which, ['node', 'claude', 'codex']), sep='\\n')"
    )
    found = subprocess.run(
        [sys.executable, "-c", lookup, str(WEB_FACTS_PATH.parent)],
        env={"HOME": str(tmp_path), "PATH": callers_path},
        cwd=current_folder,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert found == [str(commands / name) for name in ("node", "claude", "codex")]


def test_a_native_search_does_not_wait_on_the_callers_open_stdin():
    run_cat = "import sys; sys.path.insert(0, sys.argv[1]); import web_facts; web_facts._run_cli(['cat'])"
    with subprocess.Popen(
        [sys.executable, "-c", run_cat, str(WEB_FACTS_PATH.parent)],
        stdin=subprocess.PIPE,
    ) as caller:
        try:
            assert caller.wait(timeout=10) == 0
        finally:
            caller.stdin.close()


def test_each_search_reads_its_own_finds_and_all_three_read_at_once(run, monkeypatch):
    all_open = threading.Barrier(3, timeout=5)

    def reader(name):
        def read(url, ask=None):
            all_open.wait()
            return f"{name} read it", None

        return read

    monkeypatch.setattr(web_facts, "read_page", reader("neko"))
    monkeypatch.setattr(
        web_facts,
        "NATIVE_READERS",
        {name: reader(name) for name in ("codex", "claude")},
    )
    results = [
        {"url": "shared", "found_by": ["yours", "codex", "claude"]},
        {"url": "both", "found_by": ["codex", "claude"]},
        {"url": "second codex page", "found_by": ["codex"]},
        {"url": "claude's", "found_by": ["claude"]},
    ]
    assert web_facts.read_in_pipelines(results, "how", wanted=1) == (
        {
            "shared": "neko read it",
            "both": "codex read it",
            "claude's": "claude read it",
        },
        [],
    )


def test_neko_reads_a_page_its_finder_could_not_open(monkeypatch):
    def closed(url, ask):
        raise RuntimeError("the page did not open")

    monkeypatch.setattr(web_facts, "NATIVE_READERS", {"codex": closed})
    monkeypatch.setattr(web_facts, "read_page", lambda url: ("in neko", None))
    result = {"url": "https://a.example", "found_by": ["codex"]}
    assert web_facts.read_result(result, "how") == ("in neko", None)
    monkeypatch.setattr(web_facts, "read_page", lambda url: (None, "empty page"))
    text, reason = web_facts.read_result(result, "how")
    assert text is None and "did not open" in reason and "empty page" in reason


def test_pages_open_together_and_a_later_one_replaces_a_failure(monkeypatch):
    both_open = threading.Barrier(2, timeout=5)

    def read_page(url):
        if url != "c":
            both_open.wait()
        return (None, "empty page") if url == "a" else (f"text of {url}", None)

    monkeypatch.setattr(web_facts, "read_page", read_page)
    results = [{"url": url, "found_by": ["yours"]} for url in "abcd"]
    assert web_facts.read_first_pages(results, "how", wanted=2) == (
        {"b": "text of b", "c": "text of c"},
        [{"url": "a", "reason": "empty page"}],
    )


def test_a_private_question_is_never_sent_to_codex_or_claude(run):
    notes, reason = web_facts.read_natively(
        "codex", "https://a.example", "is a@b.com ok"
    )
    assert notes is None and "email" in reason


def test_an_answer_without_an_opened_page_is_a_failure():
    reply = {"type": "agent_message", "text": "From memory, $5."}
    codex = json.dumps({"type": "item.completed", "item": reply})
    with pytest.raises(RuntimeError, match="did not open"):
        web_facts.parse_codex_page(codex)
    claude = json.dumps({"type": "result", "result": "From memory, $5."})
    with pytest.raises(RuntimeError, match="did not open"):
        web_facts.parse_claude_page(claude)


def test_a_down_engine_is_named_in_one_line(monkeypatch):
    dump = (
        "node:internal/modules/run_main:107\n    triggerUncaughtException(\n    ^\n\n"
        "[TypeError: fetch failed] {\n"
        "  [cause]: Error: connect ECONNREFUSED 127.0.0.1:9222\n"
        "      at makeNetworkError (node:internal/deps/undici/undici:11806:35) {\n"
        "    errno: -111,\n  }\n}\n\nNode.js v24.20.0\n"
    )
    monkeypatch.setattr(
        web_facts.subprocess,
        "run",
        lambda command, **options: subprocess.CompletedProcess(command, 1, "", dump),
    )
    with pytest.raises(RuntimeError) as failure:
        web_facts._run_google_helper("https://www.google.com/search?q=luma")
    assert str(failure.value) == (
        "Neko unreachable or slow: [cause]: Error: connect ECONNREFUSED 127.0.0.1:9222"
    )


def test_with_no_text_read_the_answer_says_so(monkeypatch):
    def model(*arguments, **options):
        raise AssertionError("there is nothing to ask the model about")

    monkeypatch.setattr(web_facts.answer_model, "ask_model", model)
    extract = web_facts.extract_answer("how is it", [], {})
    assert extract["answer"].startswith("Nothing could be read")
    assert extract["found"] is False and extract["facts"] == []


def test_a_query_without_hits_leaves_the_other_snippets_to_answer_from(monkeypatch):
    asked = []
    monkeypatch.setattr(
        web_facts.answer_model,
        "pick_model",
        lambda choice, stay_local: "gemma4:12b",
    )
    monkeypatch.setattr(
        web_facts.answer_model,
        "ask_model",
        lambda model, instructions, text, as_json: asked.append(text) or "{}",
    )
    hit = {"title": "Luma", "url": "https://luma.example/", "snippet": "Opens at 8."}
    nothing = web_facts.extract_answer("how is it", [{"hits": []}], {})
    assert nothing["answer"].startswith("Nothing could be read") and not asked
    web_facts.extract_answer("how is it", [{"hits": []}, {"hits": [hit]}], {})
    assert "Opens at 8." in asked[0]


def test_claudes_summary_reaches_the_answering_model(monkeypatch):
    text = (
        'Web search results for query: "luma"\n\n'
        'Links: [{"title":"Luma","url":"https://luma.example/"}]\n\n'
        "Luma opens at 8.\n\nREMINDER: You MUST include the sources"
    )
    block = {"type": "tool_result", "content": text}
    stream = json.dumps({"type": "user", "message": {"content": [block]}})
    hits = web_facts.parse_claude_stream(stream)
    assert hits[0]["summary"] == "Luma opens at 8."
    asked = []

    def model(model, instructions, text, as_json):
        asked.append(text)
        return "{}"

    monkeypatch.setattr(web_facts.answer_model, "pick_model", lambda *_: "gemma4:12b")
    monkeypatch.setattr(web_facts.answer_model, "ask_model", model)
    results, _ = web_facts.merge_hits({"claude": {"q": hits}}, ["q"])
    web_facts.extract_answer("when does it open", results, {})
    assert "Luma opens at 8." in asked[0]


@pytest.mark.parametrize(
    "query, is_private",
    [
        ("tax brackets 2025 2026", False),
        ("population 1990-2020", False),
        ("top 10 2024 2025 films", False),
        ("weather 30-12-2026", False),
        ("who called from 6123 4567", True),
        ("9800 2025", True),
        ("202-555-0143 2025", True),
        ("20252026 123", True),
    ],
)
def test_years_are_not_a_phone_number(query, is_private):
    assert web_facts.looks_private(query) is is_private


@pytest.mark.parametrize(
    "item, native_off, reason",
    [
        (ITEM, None, None),
        (ITEM, "comparison off in ~/.config/scout/config.toml", None),
        (ITEM, "--no-native", "--no-native"),
        ({**ITEM, "native": False}, None, "item sets native false"),
        ({**ITEM, "ask": "is a@b.com theirs"}, None, "email"),
    ],
)
def test_what_must_stay_local_is_kept_from_claude_haiku(run, item, native_off, reason):
    asked = []

    def extract(ask, results, pages, stay_local):
        asked.append(stay_local)
        return {}

    run(item=item, native_off=native_off, extract_answer=extract)
    assert (asked[0] is None) if reason is None else (reason in asked[0])


def test_a_model_that_cannot_answer_leaves_the_pages_and_says_why(monkeypatch):
    def none_there(choice, stay_local):
        raise web_facts.answer_model.ModelError("Ollama is not running")

    monkeypatch.setattr(web_facts.answer_model, "pick_model", none_there)
    extract = web_facts.extract_answer("how is it", [], {"https://a.example": "text"})
    assert extract["answer"] is None and extract["error"] == "Ollama is not running"


def test_a_missing_model_stops_the_run_before_any_search(monkeypatch, tmp_path):
    def none_there(choice, stay_local=None):
        raise web_facts.answer_model.ModelError("Ollama is not running")

    def search(*arguments):
        raise AssertionError("it searched")

    monkeypatch.setattr(web_facts.answer_model, "pick_model", none_there)
    monkeypatch.setattr(web_facts, "research_item", search)
    items = tmp_path / "items.json"
    items.write_text("[{}]")
    monkeypatch.setattr(sys, "argv", ["web-facts", str(items), str(tmp_path / "out")])
    with pytest.raises(SystemExit, match="Ollama is not running"):
        web_facts.main()


def test_haikus_fenced_reply_is_read_and_named(monkeypatch):
    models = web_facts.answer_model
    reply = '```json\n{"answer": "At 8.", "found": true}\n```'
    monkeypatch.setattr(models, "pick_model", lambda *_: "haiku")
    monkeypatch.setattr(models, "ask_model", lambda *_, **__: reply)
    extract = web_facts.extract_answer("when", [], {"https://a.example": "text"})
    assert extract == {"answer": "At 8.", "found": True, "answered_by": "haiku"}


@pytest.mark.parametrize("url", ["about:blank", "http://127.0.0.1/x", ""])
def test_a_page_with_no_public_address_is_skipped_with_a_reason(url):
    assert web_facts.read_page(url) == (None, "not a public web address")


@pytest.mark.parametrize("queries", [[""], ["luma", " \0 "], []])
def test_an_empty_query_ends_the_run_before_any_search(queries):
    with pytest.raises(SystemExit, match="empty search query"):
        web_facts.with_clean_text({"id": "luma", "queries": queries, "ask": "how"})


def test_a_claude_link_loses_the_leftover_of_an_escaped_ampersand():
    links = [{"title": "A", "url": "https://a.example/p?x=1&amp"}]
    content = f"Links: {json.dumps(links)}"
    message = {"content": [{"type": "tool_result", "content": content}]}
    stream = json.dumps({"type": "user", "message": message})
    assert web_facts.parse_claude_stream(stream)[0]["url"] == "https://a.example/p?x=1"


CODEX_LIMIT = "\n".join(
    [
        json.dumps({"type": "turn.started"}),
        json.dumps({"type": "error", "message": "You've hit your usage limit."}),
        json.dumps(
            {
                "type": "turn.failed",
                "error": {"message": "You've hit your usage limit."},
            }
        ),
    ]
)


def test_codex_at_its_usage_limit_says_so_and_is_left_alone_for_an_hour(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(web_facts.web_gate, "STATE_FILE", tmp_path / "state.json")
    now = [1_800_000_000.0]
    monkeypatch.setattr(web_facts.time, "time", lambda: now[0])
    started = []

    def refuse(command, **options):
        started.append(command[0])
        return subprocess.CompletedProcess(command, 1, CODEX_LIMIT, "Reading stdin")

    monkeypatch.setattr(web_facts.subprocess, "run", refuse)
    with pytest.raises(RuntimeError, match="exited 1: You've hit your usage limit"):
        web_facts.codex_search("luma")
    with pytest.raises(RuntimeError, match="paused until"):
        web_facts.codex_search("luma")
    assert started == ["codex"]
    with pytest.raises(RuntimeError, match="claude exited"):  # only Codex is paused
        web_facts.claude_search("luma")
    now[0] += 3601
    with pytest.raises(RuntimeError, match="exited 1"):
        web_facts.codex_search("luma")
    assert started == ["codex", "claude", "codex"]


def test_a_search_that_keeps_failing_sends_one_notice(run, monkeypatch):
    notices = []
    monkeypatch.setattr(
        web_facts.web_gate, "_notify", lambda *args: notices.append(args)
    )

    def broken(query):
        raise RuntimeError("quota")

    for _ in range(4):
        _, record = run(codex=broken)
        assert record["degraded"] == ["codex"]
    assert [title for title, _ in notices] == ["Codex's search keeps failing"]
    assert "quota" in notices[0][1]

    _, record = run(codex=lambda query: [])
    assert record["degraded"] == []
    run(codex=broken)
    assert len(notices) == 1  # one good run starts the count again


def test_a_searxng_fallback_is_logged_as_degraded(run):
    _, record = run(
        google_search=lambda query: ([], "unreachable"),
        search=lambda query: (HITS["yours"][query], None),
    )
    assert record["degraded"] == ["yours"]
    assert record["providers"]["yours"]["status"] == "ok"


def test_a_searxng_hit_with_no_site_in_its_address_is_dropped(monkeypatch):
    urls = ["http:///url?opi=8", "https://a.example/kettle"]
    answer = json.dumps({"results": [{"url": url} for url in urls]})
    monkeypatch.setattr(web_facts, "_through_gate", lambda *_: (answer, None))
    hits, _ = web_facts.search("kettle")
    assert [hit["url"] for hit in hits] == ["https://a.example/kettle"]


def test_copies_of_one_arxiv_paper_count_once():
    copies = [
        "https://arxiv.org/abs/2210.03629",
        "https://arxiv.org/pdf/2210.03629v3.pdf",
        "https://export.arxiv.org/abs/2210.03629?context=cs",
        "https://www.alphaxiv.org/overview/2210.03629",
        "https://huggingface.co/papers/2210.03629",
        "https://ar5iv.labs.arxiv.org/html/2210.03629",
    ]
    assert {web_facts._page_key(url) for url in copies} == {"arxiv:2210.03629"}
    assert web_facts._page_key("https://arxiv.org/abs/hep-th/9901001v2") == (
        "arxiv:hep-th/9901001"
    )
    for other in (
        "https://arxiv.org/list/cs.CL/recent",
        "https://notarxiv.org/abs/2210.03629",
    ):
        assert not web_facts._page_key(other).startswith("arxiv:")


@pytest.fixture
def pages(monkeypatch):
    """Runs read_page over fake fetches; returns (web pages, PDF texts, addresses fetched)."""
    fetched = []
    web, pdfs = {}, {}

    def through_gate(tool_name, tool_input, fetch):
        try:
            return fetch(), None
        except Exception as error:  # noqa: BLE001  as the real one does
            return None, f"fetch failed: {error}"

    def crawl(url, mode):
        fetched.append(url)
        return web[url]

    def pdf_text(url):
        fetched.append(url)
        if url not in pdfs:
            raise RuntimeError(web_facts.NOT_A_PDF)
        return pdfs[url]

    def neko(url):
        raise RuntimeError("could not connect to Neko")

    monkeypatch.setattr(web_facts, "_through_gate", through_gate)
    monkeypatch.setattr(web_facts, "_run_page_helper", neko)
    monkeypatch.setattr(web_facts, "_crawl", crawl)
    monkeypatch.setattr(web_facts, "_pdf_text", pdf_text)
    return web, pdfs, fetched


def test_a_pdf_is_downloaded_and_a_page_that_only_looks_like_one_is_crawled(pages):
    web, pdfs, fetched = pages
    pdfs["https://a.example/r.pdf"] = "report " * 50
    web["https://a.example/pdf/viewer"] = "viewer " * 50
    assert web_facts.read_page("https://a.example/r.pdf") == ("report " * 50, None)
    assert web_facts.read_page("https://a.example/pdf/viewer")[0] == "viewer " * 50
    assert fetched == [
        "https://a.example/r.pdf",
        "https://a.example/pdf/viewer",
        "https://a.example/pdf/viewer",
    ]


def test_neko_reads_every_page_first_and_both_reasons_show_when_nothing_can(
    pages, monkeypatch
):
    web, _, fetched = pages
    web["https://a.example/empty"] = ""
    text, reason = web_facts.read_page("https://a.example/empty")
    assert text is None
    assert reason.startswith("empty page; in Neko: ") and "could not connect" in reason
    fetched.clear()
    monkeypatch.setattr(web_facts, "_run_page_helper", lambda url: f"neko read {url}")
    for address in ("https://a.example/empty", "https://a.example/refused.pdf"):
        assert web_facts.read_page(address) == (f"neko read {address}", None)
    assert fetched == []


def test_a_shop_page_is_read_in_neko_and_says_so_when_only_crawl4ai_could(
    pages, monkeypatch
):
    web, _, fetched = pages
    shop = "https://shopee.com.my/kettle-i.1.2"
    web[shop] = "kettle " * 50
    text, reason = web_facts.read_page(shop)
    assert reason is None
    assert text == f"{web_facts.READ_WITHOUT_SCROLLING}\n\n{'kettle ' * 50}"
    fetched.clear()
    monkeypatch.setattr(web_facts, "_run_page_helper", lambda url: f"neko read {url}")
    assert web_facts.read_page(shop) == (f"neko read {shop}", None)
    assert fetched == []


def test_a_neko_only_page_that_was_read_is_not_handed_back(run, monkeypatch):
    monkeypatch.setattr(
        web_facts.web_gate, "_neko_sites", lambda: ["luma.example", "local.example"]
    )
    report, _ = run()
    assert "https://www.luma.example/guide?utm_source=x" in report["pages_read"]
    assert report["neko_only"] == ["https://local.example/a"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:1/", "http://[::1]/", "http://100.100.1.1/", "file:///x"]
)
def test_the_neko_reader_refuses_a_private_address_before_it_opens_a_window(url):
    with pytest.raises(RuntimeError, match="private address"):
        web_facts._run_page_helper(url)


@pytest.mark.skipif(os.environ.get("SCOUT_LIVE") != "1", reason="drives the real Neko")
def test_neko_reads_a_page():
    assert "documentation examples" in web_facts._run_page_helper("https://example.com")


@pytest.mark.skipif(os.environ.get("SCOUT_LIVE") != "1", reason="drives the real Neko")
def test_neko_reads_what_loads_only_on_scroll():
    text = web_facts._run_page_helper("https://quotes.toscrape.com/scroll")
    assert text.count("Tags:") > 10  # the page opens with its first 10 quotes


def test_an_arxiv_pdf_is_read_from_its_web_page_then_the_pdf_then_the_abstract(pages):
    web, pdfs, _ = pages
    address = "https://arxiv.org/pdf/2210.03629v3"
    web["https://arxiv.org/html/2210.03629"] = "paper " * 1000
    assert web_facts.read_page(address)[0] == "paper " * 1000
    web["https://arxiv.org/html/2210.03629"] = "licence " * 50
    pdfs[address] = "from the pdf " * 50
    assert web_facts.read_page(address)[0] == "from the pdf " * 50
    pdfs.clear()
    web["https://arxiv.org/abs/2210.03629"] = "abstract " * 50
    assert web_facts.read_page(address)[0] == "abstract " * 50


def test_a_pdf_on_this_network_is_refused_before_it_is_asked_for(monkeypatch):
    monkeypatch.setattr(web_facts.shutil, "which", lambda name: name)
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    with pytest.raises(RuntimeError, match="private address"):
        web_facts._pdf_text(f"http://127.0.0.1:{server.server_port}/a.pdf")
    server.server_close()
    assert asked == []
