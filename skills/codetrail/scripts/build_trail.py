# /// script
# requires-python = ">=3.11"
# dependencies = ["pygments>=2.17"]
# ///
"""Turn one codewalk section into a VS Code trail: a CodeTour tour per workflow, and one
`.code-workspace` holding the narrow-screen settings and a debug configuration per workflow.

    uv run build_trail.py --root <project> --section <slug>

Reads  <root>/.codewalk/<slug>/walkthrough/<workflow>.json and recordings/<workflow>.json
       (codewalk's inputs, anchored by codewalk's own build.py), and references/settings.md.
Writes <root>/.codewalk/<slug>/trail/tours/<workflow>.tour and trail/trail.code-workspace.
Prints every step as `file:line  code on that line`; exits 1 when a line is blank.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "codewalk" / "scripts"))
import build  # codewalk's build.py: loading, checks, secret hiding, anchoring

SETTINGS = Path(__file__).resolve().parents[1] / "references" / "settings.md"
TOUR_SCHEMA = "https://aka.ms/codetour-schema"
_VALUE_LIMIT = 300  # characters of one recorded value in a step's note
_PYTHON_EXTENSIONS = ["ms-python.debugpy", "ms-python.python"]


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    root = Path(args.root).resolve()
    section = root / ".codewalk" / args.section
    try:
        workflows = build._load_workflows(section)
        files = build._source_files(root, workflows)
        problems = [
            problem
            for workflow in workflows
            for problem in build._walkthrough_problems(files, workflow)
        ]
        if problems:
            raise build.BuildError("\n".join(problems))
        build._hide_secrets(workflows)
        for workflow in workflows:
            build._anchor_steps(workflow)
    except build.BuildError as error:
        print(f"build failed:\n{error}", file=sys.stderr)
        return 1

    trail = section / "trail"
    (trail / "tours").mkdir(parents=True, exist_ok=True)
    blank = []
    for workflow in workflows:
        tour, shown, empty = _tour(root, files, workflow)
        (trail / "tours" / f"{workflow['key']}.tour").write_text(
            json.dumps(tour, indent=2)
        )
        print(f"{workflow['key']}: {workflow['walkthrough']['title']}")
        for line in shown:
            print(f"  {line}")
        blank += empty
    workspace = _workspace(root, trail, workflows)
    (trail / "trail.code-workspace").write_text(json.dumps(workspace, indent=2))
    print(f"wrote {trail}: {len(workflows)} tour(s), {len(workspace['launch']['configurations'])} debug configuration(s)")  # fmt: skip
    if blank:
        print(f"build failed: blank line at {', '.join(blank)}; fix the step's `from`", file=sys.stderr)  # fmt: skip
        return 1
    return 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--root", required=True, help="the project root holding .codewalk/"
    )
    parser.add_argument(
        "--section", required=True, help="the section slug: .codewalk/<slug>/"
    )
    return parser.parse_args(argv)


# ---- tours ---------------------------------------------------------------------------------------


def _tour(
    root: Path, files: dict[str, Path], workflow: dict[str, Any]
) -> tuple[dict[str, Any], list[str], list[str]]:
    """The CodeTour for one workflow, one `file:line  code` line per step for printing, and the
    `file:line` of each step that starts on a blank line."""
    walkthrough = workflow["walkthrough"]
    steps = [
        {"title": walkthrough["title"], "description": walkthrough.get("summary", "")}
    ]
    shown, empty = [], []
    for chapter in walkthrough["chapters"]:
        for step in chapter["steps"]:
            file = os.path.relpath(files[step["path"]], root)
            code = (
                files[step["path"]].read_text().splitlines()[step["from"] - 1].strip()
            )
            shown.append(f"{file}:{step['from']}  {code}")
            if not code:
                empty.append(f"{file}:{step['from']}")
            steps.append(
                {
                    "file": file,
                    "line": step["from"],
                    "title": f"{chapter['title']} · {step['title']}",
                    "description": _note(step),
                }
            )
    return (
        {"$schema": TOUR_SCHEMA, "title": walkthrough["title"], "steps": steps},
        shown,
        empty,
    )


def _note(step: dict[str, Any]) -> str:
    """A step's note: its texts, then the recorded values, one per line, each cut."""
    parts = [step["what"], f"**In this run.** {step['run']}"]
    if step.get("why"):
        parts.append(f"**Why.** {step['why']}")
    if step["values"]:
        rows = [f"{name} = {_cut(value)}" for name, value in step["values"]]
        parts.append("```\n" + "\n".join(rows) + "\n```")
    return "\n\n".join(parts)


def _cut(value: str) -> str:
    """One printed value on one line, at most _VALUE_LIMIT characters."""
    flat = " ".join(value.split())
    return flat if len(flat) <= _VALUE_LIMIT else flat[:_VALUE_LIMIT] + "…"


# ---- workspace -----------------------------------------------------------------------------------


def _workspace(
    root: Path, trail: Path, workflows: list[dict[str, Any]]
) -> dict[str, Any]:
    settings = {
        **_narrow_screen_settings(),
        "codetour.customTourDirectory": os.path.relpath(trail / "tours", root),
    }
    python = root / ".venv" / "bin" / "python"
    if python.is_file():
        settings["python.defaultInterpreterPath"] = str(python)
    configurations = [
        {"name": f"Debug: {workflow['walkthrough']['title']}", **configuration}
        for workflow in workflows
        if (configuration := _debug_configuration(workflow["recording"]))
    ]
    languages = {workflow["recording"]["language"] for workflow in workflows}
    return {
        "folders": [{"path": os.path.relpath(root, trail)}],
        "settings": settings,
        "launch": {"version": "0.2.0", "configurations": configurations},
        "extensions": {
            "recommendations": [
                "vsls-contrib.codetour",
                *(_PYTHON_EXTENSIONS if "python" in languages else []),
            ]
        },
    }


def _narrow_screen_settings() -> dict[str, Any]:
    """The rows of references/settings.md: | `setting` | `json value` | why |"""
    rows = re.findall(
        r"^\| `([\w.]+)` \| `(.+?)` \|", SETTINGS.read_text(), re.MULTILINE
    )
    if not rows:
        raise SystemExit(f"no settings rows in {SETTINGS}")
    return {name: json.loads(value) for name, value in rows}


def _debug_configuration(recording: dict[str, Any]) -> dict[str, Any] | None:
    """The debug configuration that starts the recording's entry, or None for a JS or TS test:
    its runner (vitest, jest) decides the command, so the user starts it from the Testing view."""
    kind, target = recording["entry"]["kind"], recording["entry"]["target"]
    if recording["language"] == "python":
        start = {"module": "pytest", "args": [target]} if kind == "test" else {"program": f"${{workspaceFolder}}/{target}"}  # fmt: skip
        return {
            "type": "debugpy",
            "request": "launch",
            "cwd": "${workspaceFolder}",
            **start,
        }
    if kind == "driver":
        return {
            "type": "node",
            "request": "launch",
            "program": f"${{workspaceFolder}}/{target}",
        }
    return None


if __name__ == "__main__":
    sys.exit(main())
