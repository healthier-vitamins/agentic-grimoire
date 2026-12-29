"""Tests for web_result_cap.py and web_spend_warning.py.

Run from the plugin folder: uvx --python 3.12 pytest tests
"""

import json

import context_size
import pytest
import web_result_cap
import web_spend_warning


@pytest.fixture(autouse=True)
def temp_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(web_result_cap, "SPILL_DIR", tmp_path / "spill")
    monkeypatch.setattr(web_spend_warning, "STATE_DIR", tmp_path / "spend")


def test_small_result_passes_untouched():
    assert (
        web_result_cap.capped_output([{"type": "text", "text": "short"}], "t1") is None
    )


def test_large_result_keeps_head_and_spills_full_text():
    page = "x" * 52_000
    screenshot = {"type": "image", "data": "AAAA", "mimeType": "image/png"}
    capped = web_result_cap.capped_output(
        [{"type": "text", "text": page}, screenshot], "t2"
    )
    kept_text = capped[0]["text"]
    assert "Result was 52,000 chars" in kept_text
    assert kept_text.endswith("x" * web_result_cap.KEEP_CHARS)
    assert capped[1] == screenshot, "image parts are kept"
    spill_file = web_result_cap.SPILL_DIR / "t2.txt"
    assert spill_file.read_text() == page, "no text is lost"


def test_dict_shape_with_content_is_kept():
    capped = web_result_cap.capped_output(
        {"content": "y" * 40_000, "isError": False}, "t3"
    )
    assert capped["isError"] is False
    assert capped["content"].startswith("[Result was 40,000 chars")


def test_unknown_shape_is_left_alone():
    assert web_result_cap.capped_output({"rows": 1}, "t4") is None


def test_warns_once_per_step_of_reread_tokens():
    warnings = [
        web_spend_warning.record_call("s-main", 400_000, "session") for _ in range(25)
    ]
    warned_at = [call for call, text in enumerate(warnings, start=1) if text]
    assert warned_at == [13, 25], "5M / 400k = 12.5 calls per step"
    assert "13 calls" in warnings[12]


def test_small_context_does_not_warn_early():
    for _ in range(100):
        assert web_spend_warning.record_call("s-agent", 20_000, "subagent") is None


def test_agents_count_apart():
    for _ in range(12):
        web_spend_warning.record_call("s-main", 400_000, "session")
    assert web_spend_warning.record_call("s-a1", 400_000, "subagent") is None


def test_context_tokens_reads_last_usage(tmp_path):
    transcript = tmp_path / "session.jsonl"
    lines = [
        {"type": "assistant", "message": {"usage": {"input_tokens": 1}}},
        {"type": "user", "message": {"content": "hi"}},
        {
            "type": "assistant",
            "message": {
                "usage": {
                    "input_tokens": 5,
                    "cache_read_input_tokens": 300_000,
                    "cache_creation_input_tokens": 2_000,
                }
            },
        },
    ]
    transcript.write_text("\n".join(json.dumps(line) for line in lines))
    assert context_size.context_tokens(transcript) == 302_005


def test_context_tokens_reads_codex_last_call_not_the_running_total(tmp_path):
    def token_count(info):
        return {"type": "event_msg", "payload": {"type": "token_count", "info": info}}

    usage = {"input_tokens": 27_000, "cached_input_tokens": 26_000}
    lines = [
        token_count(
            {"total_token_usage": {"input_tokens": 900_000}, "last_token_usage": usage}
        ),
        token_count(None),
        token_count({"total_token_usage": {"input_tokens": 900_000}}),
        {"type": "response_item", "payload": {"type": "message", "usage": {}}},
    ]
    transcript = tmp_path / "rollout.jsonl"
    text = "\n".join(json.dumps(line) for line in lines)
    transcript.write_text(text + '\n{"payload": {"type": "token_count", "in')
    assert context_size.context_tokens(transcript) == 27_000


def test_subagent_reads_its_own_transcript(tmp_path):
    main_transcript = tmp_path / "abc.jsonl"
    assert context_size.transcript_of(str(main_transcript), "a9") == (
        tmp_path / "abc" / "subagents" / "agent-a9.jsonl"
    )


def test_codex_subagent_is_handed_its_own_transcript(monkeypatch, tmp_path):
    monkeypatch.setenv("SCOUT_HOST", "codex")
    rollout = tmp_path / "rollout-a9.jsonl"
    assert context_size.transcript_of(str(rollout), "a9") == rollout


def test_spill_folder_keeps_newest_under_limit(monkeypatch):
    monkeypatch.setattr(web_result_cap, "MAX_SPILL_BYTES", 100_000)
    for number in range(5):
        web_result_cap.capped_output("z" * 40_000, f"page{number}")
    kept = sorted(path.name for path in web_result_cap.SPILL_DIR.glob("*.txt"))
    assert kept == ["page3.txt", "page4.txt"], "oldest pages deleted first"
