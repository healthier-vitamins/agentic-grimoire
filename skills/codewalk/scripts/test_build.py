"""Run: uv run --with pytest --with pygments pytest <skill>/scripts/test_build.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import build

VALUES = ["'2026-11-30'", "5", "undefined", "'a'", "'b'", "Promise { undefined }"]


def frame(function: str, start: int, end: int, parent: int = -1) -> dict:
    return {"function": function, "path": "a.py", "start": start, "end": end, "parent": parent}  # fmt: skip


def child(index: int, line: int, returned: int) -> list[list]:
    return [
        [index, line, "call", {}],
        [index, line + 1, "return", {"(return value)": returned}],
    ]


def results(
    frames: list[dict], steps: list[list], to: int = 2
) -> list[tuple[str, str]]:
    workflow = {
        "key": "w",
        "recording": {"frames": frames, "steps": steps, "values": VALUES},
        "walkthrough": {"chapters": [{"steps": [
            {"title": "t", "path": "a.py", "from": 2, "to": to}
        ]}]},
    }  # fmt: skip
    build._anchor_steps(workflow)
    return workflow["walkthrough"]["chapters"][0]["steps"][0]["values"]


def test_only_named_children_with_a_value_become_rows():
    frames = [
        frame("app.run", 1, 9),
        frame("app.Repo.freshCutoff", 10, 11, 0),
        frame("app.(anonymous)", 20, 21, 0),
        frame("app.voided", 30, 31, 0),
        frame("app.<listcomp>", 40, 41, 0),
        frame("app.promised", 50, 51, 0),
    ]
    steps = [
        [0, 1, "call", {}],
        [0, 2, "line", {}],
        *child(1, 10, 0),
        *child(2, 20, 1),
        *child(3, 30, 2),
        *child(4, 40, 1),
        *child(5, 50, 5),
        [0, 3, "return", {}],
    ]
    assert results(frames, steps) == [("freshCutoff()", "'2026-11-30'")]


def test_repeated_names_are_numbered_and_calls_off_the_lines_are_left_out():
    frames = [
        frame("app.run", 1, 9),
        frame("app.strip", 10, 11, 0),
        frame("app.strip", 10, 11, 0),
        frame("app.strip", 10, 11, 0),
    ]
    steps = [
        [0, 1, "call", {}],
        [0, 2, "line", {}],
        *child(1, 10, 3),
        *child(2, 10, 4),
        [0, 3, "line", {}],
        *child(3, 10, 1),
        [0, 4, "return", {}],
    ]
    assert results(frames, steps) == [("strip()", "'a'"), ("strip() #2", "'b'")]
    assert results(frames, steps, to=3)[-1] == ("strip() #3", "5")
