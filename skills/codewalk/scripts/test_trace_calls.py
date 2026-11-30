"""Run: uv run --with pytest pytest <skill>/scripts/test_trace.py  (needs npx and npm access)"""

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import trace_calls

pytestmark = pytest.mark.skipif(
    shutil.which("npx") is None, reason="trace runs servers via npx"
)

PYTHON_FILES = {
    "app/__init__.py": "",
    "app/base.py": "class Repo:\n    def save(self, row):\n        return clean(row)\n\n\ndef clean(row):\n    return row\n",
    "app/jobs.py": (
        "import json\n"
        "from .base import Repo\n\n\n"
        "class JobRepo(Repo):\n    pass\n\n\n"
        "class Runner:\n"
        "    def __init__(self):\n        self.repo = JobRepo()\n\n"
        "    def run(self, job):\n"
        "        self.repo.save(job)\n"
        "        json.dumps(job)\n"
        "        return self.run(job)\n"
    ),
}

TYPESCRIPT_FILES = {
    "src/store.ts": "export function save(row: string) {\n  return clean(row);\n}\n\nfunction clean(row: string) {\n  return row;\n}\n",
    "src/index.ts": "export { save } from './store';\n",
    "src/jobs.ts": (
        "import { save } from './index';\n\n"
        "export class Runner {\n"
        "  run(job: string) {\n"
        "    save(job);\n"
        "    return JSON.stringify(job);\n"
        "  }\n"
        "}\n"
    ),
}


def write_project(root: Path, files: dict[str, str]) -> Path:
    for relative_path, text in files.items():
        (root / relative_path).parent.mkdir(parents=True, exist_ok=True)
        (root / relative_path).write_text(text)
    return root


def trace_lines(root: Path, entry: str) -> list[str]:
    servers = trace_calls.ServerPool(root)
    try:
        return trace_calls.trace_entry(servers, root, entry, depth=4)
    finally:
        servers.close()


def test_python_resolves_inherited_method_and_skips_library_calls(
    tmp_path: Path,
) -> None:
    root = write_project(tmp_path, PYTHON_FILES)

    assert trace_lines(root, "app/jobs.py::Runner.run") == [
        "app/jobs.py::Runner.run  (line 13)",
        "  14: app/base.py::Repo.save  (line 2)",
        "    3: app/base.py::clean  (line 6)",
        "  16: app/jobs.py::Runner.run  (seen)",
    ]


def test_typescript_follows_a_re_export_to_its_definition(tmp_path: Path) -> None:
    root = write_project(tmp_path, TYPESCRIPT_FILES)

    assert trace_lines(root, "src/jobs.ts::Runner.run") == [
        "src/jobs.ts::Runner.run  (line 4)",
        "  5: src/store.ts::save  (line 1)",
        "    2: src/store.ts::clean  (line 5)",
    ]


def test_unknown_symbol_exits_2_and_names_the_entry(tmp_path: Path, capsys) -> None:
    root = write_project(tmp_path, PYTHON_FILES)

    exit_code = trace_calls.main(
        ["--root", str(root), "--entry", "app/jobs.py::Runner.missing"]
    )

    assert exit_code == 2
    assert "app/jobs.py::Runner.missing" in capsys.readouterr().err
