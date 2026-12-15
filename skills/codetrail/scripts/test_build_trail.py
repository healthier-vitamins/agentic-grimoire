"""Run: uv run --with pytest --with pygments pytest <skill>/scripts/test_build_trail.py"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import build_trail

SOURCE = "def run():\n    total = 'x' * 400\n\n    return total\n"
TEXTS = {name: name for name in ("label", "gist", "where", "what", "run", "gave")}


def make_section(root: Path, entry: dict, first_line: int = 2) -> None:
    """A project with src/app.py and a section holding one recorded, walked workflow."""
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text(SOURCE)
    section = root / ".codewalk" / "demo"
    (section / "recordings").mkdir(parents=True)
    (section / "walkthrough").mkdir()
    recording = {
        "version": 1, "language": "python", "entry": entry,
        "exit": {"ok": True, "detail": "exit 0"}, "truncated": False, "staging": None,
        "staged": [],
        "frames": [{"function": "app.run", "path": "src/app.py", "start": 1, "end": 4, "parent": -1, "task": "main"}],
        "steps": [[0, 1, "call", {}], [0, 2, "line", {}], [0, 4, "return", {"total": 0, "(return value)": 0}]],
        "values": ["'x' * 400 printed in full: " + "x" * 400],
    }  # fmt: skip
    step = {"path": "src/app.py", "from": first_line, "to": 4, "title": "Build the total", "key": 4, "why": "Because.", **TEXTS}  # fmt: skip
    walkthrough = {"title": "Demo flow", "summary": "Runs once.", "chapters": [{"title": "Start", "steps": [step]}]}  # fmt: skip
    (section / "recordings" / "01-demo.json").write_text(json.dumps(recording))
    (section / "walkthrough" / "01-demo.json").write_text(json.dumps(walkthrough))


def test_tour_steps_carry_the_texts_and_cut_values(tmp_path: Path) -> None:
    make_section(tmp_path, {"kind": "test", "target": "tests/test_app.py::test_run"})
    assert build_trail.main(["--root", str(tmp_path), "--section", "demo"]) == 0
    tour = json.loads(
        (tmp_path / ".codewalk/demo/trail/tours/01-demo.tour").read_text()
    )
    intro, step = tour["steps"]
    assert intro == {"title": "Demo flow", "description": "Runs once."}
    assert (step["file"], step["line"]) == ("src/app.py", 2)
    assert step["title"] == "Start · Build the total"
    assert (
        "**In this run.** run" in step["description"]
        and "**Why.** Because." in step["description"]
    )
    value_line = next(
        line for line in step["description"].splitlines() if line.startswith("total = ")
    )
    assert len(value_line) == len("total = ") + 300 + 1 and value_line.endswith("…")


def test_a_step_on_a_blank_line_fails_the_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_section(
        tmp_path,
        {"kind": "test", "target": "tests/test_app.py::test_run"},
        first_line=3,
    )
    assert build_trail.main(["--root", str(tmp_path), "--section", "demo"]) == 1
    assert "blank line at src/app.py:3" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"kind": "test", "target": "tests/test_app.py::test_run"}, {"module": "pytest", "args": ["tests/test_app.py::test_run"]}),
        ({"kind": "driver", "target": "scripts/drive.py"}, {"program": "${workspaceFolder}/scripts/drive.py"}),
    ],
)  # fmt: skip
def test_launch_configuration_starts_the_entry(
    tmp_path: Path, entry: dict, expected: dict
) -> None:
    make_section(tmp_path, entry)
    assert build_trail.main(["--root", str(tmp_path), "--section", "demo"]) == 0
    workspace = json.loads(
        (tmp_path / ".codewalk/demo/trail/trail.code-workspace").read_text()
    )
    [configuration] = workspace["launch"]["configurations"]
    assert configuration == {"name": "Debug: Demo flow", "type": "debugpy", "request": "launch", "cwd": "${workspaceFolder}", **expected}  # fmt: skip
    assert workspace["folders"] == [{"path": "../../.."}]
    assert (
        workspace["settings"]["codetour.customTourDirectory"]
        == ".codewalk/demo/trail/tours"
    )
    assert workspace["settings"]["editor.minimap.enabled"] is False
