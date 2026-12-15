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


def test_a_key_line_outside_the_step_is_refused(tmp_path):
    source = tmp_path / "a.py"
    source.write_text("def run():\n    x = 1\n    return x\n")
    texts = {name: "t" for name in build._STEP_TEXTS}
    workflow = {
        "key": "w",
        "recording": {"frames": [frame("app.run", 1, 3)]},
        "walkthrough": {"chapters": [{"title": "c", "steps": [
            {"path": "a.py", "from": 1, "to": 2, "key": 2, **texts},
            {"path": "a.py", "from": 1, "to": 2, "key": 3, **texts},
        ]}]},
    }  # fmt: skip
    problems = build._walkthrough_problems({"a.py": source}, workflow)
    assert problems == [
        "w step 1.2 (a.py:1-2): `key` must be a line number inside the step's range"
    ]


def test_values_lose_the_home_folder_and_react_internals():
    import puzzle

    stack = f"Error\n    at render ({puzzle.HOME}/app/node_modules/react.js:1:1)"
    assert (
        puzzle.readable(stack)
        == "Error\n    at render (~/app/node_modules/react.js:1:1)"
    )
    fiber = "{ a: 1,\n  _owner: FiberNode { tag: 0, child: { b: 2 } },\n  c: 3 }"
    assert puzzle.readable(fiber) == "{ a: 1,\n  c: 3 }"


def test_python_facts_name_what_each_line_stores_and_calls():
    import puzzle

    facts = puzzle.python_facts("def run(a):\n    b = len(a)\n    return b\n")
    assert facts["functions"] == [[1, 3, "run"]]
    named = {
        (line, text, kind) for line, _s, _e, text, _base, kind, *_rest in facts["names"]
    }
    assert {(2, "b", 1), (2, "a", 0), (3, "b", 0)} <= named
