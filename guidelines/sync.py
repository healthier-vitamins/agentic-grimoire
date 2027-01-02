"""SessionStart hook: keep the guidelines installed and up to date on every machine with the plugin.

A plugin's own CLAUDE.md is never loaded, so the text has to live in the user's own file. The hook
writes it between two marker lines, the same ones the README's install prompts use, and leaves the
rest of the file alone. Claude Code runs this for Codex too: Codex skips a plugin's hooks until the
user trusts them. Set GRIMOIRE_GUIDELINES=off to keep the files as they are.

A cloud session starts from an empty home folder, so it would never reach the "next session" that
loads the file. After writing, the hook therefore tells Claude to read it now. It names the file
because Claude Code cuts hook text over 10,000 characters to a preview.
"""

import json
import os
import shutil
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
START = "<!-- AGENTIC-GRIMOIRE: MANAGED FILE -->"
END = "<!-- END AGENTIC-GRIMOIRE: MANAGED FILE -->"
READ_THE_GUIDELINES = (
    "The user's own guidelines in {file} changed as this session started, so the copy in your "
    "context is missing or old. Read the whole file before your first reply, and follow it for "
    "the rest of the session."
)


def main():
    if os.environ.get("GRIMOIRE_GUIDELINES") == "off":
        return
    # A chat begun on a since-retired version reruns that copy on resume and would undo an update.
    if (PLUGIN_ROOT / ".orphaned_at").exists():
        return
    home = Path.home()
    claude_file = home / ".claude/CLAUDE.md"
    if sync_guidelines(PLUGIN_ROOT / "guidelines/claude.md", claude_file):
        tell_claude(READ_THE_GUIDELINES.format(file=claude_file))
    codex_home = Path(os.environ.get("CODEX_HOME", home / ".codex"))
    if codex_home.is_dir():
        sync_guidelines(PLUGIN_ROOT / "guidelines/codex.md", codex_home / "AGENTS.md")
        copy_codex_agents(codex_home / "agents")


def tell_claude(context):
    output = {"hookEventName": "SessionStart", "additionalContext": context}
    print(json.dumps({"hookSpecificOutput": output}))


def sync_guidelines(source, target):
    """Bring the target file up to date. Return whether it changed."""
    target = target.resolve()  # a dotfiles symlink stays a symlink
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    updated = with_guidelines(current, source.read_text(encoding="utf-8"))
    if updated == current:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    # Replaced in one step, so a session starting at the same moment never reads half a file.
    temporary = target.with_name(f"{target.name}.{os.getpid()}.new")
    temporary.write_text(updated, encoding="utf-8")
    os.replace(temporary, target)
    return True


def with_guidelines(current, guidelines):
    """Return the file's text with the guidelines between the markers, appended when absent.

    >>> with_guidelines("my rule\\n", "be brief\\n") == f"my rule\\n\\n{START}\\nbe brief\\n{END}\\n"
    True
    >>> with_guidelines(f"a\\n{START}\\nold\\n{END}\\nb\\n", "new\\n") == f"a\\n{START}\\nnew\\n{END}\\nb\\n"
    True

    With one marker missing or repeated, the user's own text could sit inside the block, so the
    file stays as it is:

    >>> with_guidelines(f"{START}\\nmine\\n", "new\\n") == f"{START}\\nmine\\n"
    True
    """
    block = f"{START}\n{guidelines.strip()}\n{END}"
    if START not in current and END not in current:
        own_text = current.rstrip("\n")
        return f"{own_text}\n\n{block}\n" if own_text else f"{block}\n"
    if current.count(START) != 1 or current.count(END) != 1:
        return current
    before, rest = current.split(START)
    if END not in rest:
        return current
    after = rest.split(END)[1]
    return f"{before}{block}{after}"


def copy_codex_agents(agents_folder):
    agents_folder.mkdir(exist_ok=True)
    for agent in (PLUGIN_ROOT / "agents/codex").glob("*.toml"):
        shutil.copyfile(agent, agents_folder / agent.name)


if __name__ == "__main__":
    main()
