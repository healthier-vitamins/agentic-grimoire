import doctest
import os
import subprocess
import sys
from pathlib import Path

import sync


def run_hook(home, **extra):
    environment = {"PATH": os.environ["PATH"], "HOME": str(home), **extra}
    subprocess.run(
        [sys.executable, sync.__file__],
        env=environment,
        check=True,
        input="",
        text=True,
    )


def test_docstring_examples():
    assert doctest.testmod(sync).failed == 0


def test_new_machine_gets_claude_guidelines_and_no_codex_folder(tmp_path):
    run_hook(tmp_path)
    assert "## Keeping the User Posted" in (tmp_path / ".claude/CLAUDE.md").read_text()
    assert not (tmp_path / ".codex").exists()


def test_existing_install_is_updated_once_and_own_text_is_kept(tmp_path):
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".claude").mkdir()
    dotfile = tmp_path / "dotfiles.md"
    dotfile.write_text(f"mine\n{sync.START}\nold rule\n{sync.END}\nalso mine\n")
    claude_file = tmp_path / ".claude/CLAUDE.md"
    claude_file.symlink_to(dotfile)

    run_hook(tmp_path)
    first = claude_file.read_text()
    run_hook(tmp_path)

    assert claude_file.is_symlink()
    assert claude_file.read_text() == first
    assert first.startswith("mine\n") and first.endswith("also mine\n")
    assert "old rule" not in first
    assert "## Keeping the User Posted" in (tmp_path / ".codex/AGENTS.md").read_text()
    assert (tmp_path / ".codex/agents/researcher.toml").exists()


def test_switched_off_writes_nothing(tmp_path):
    run_hook(tmp_path, GRIMOIRE_GUIDELINES="off")
    assert list(Path(tmp_path).iterdir()) == []
