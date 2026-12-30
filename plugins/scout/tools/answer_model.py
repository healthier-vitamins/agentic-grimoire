"""The model that reads for scout: it answers web-facts questions and shrinks pages for condense-url.

`[answers] model` in ~/.config/scout/config.toml names it: "haiku" for Claude Haiku through the
user's own `claude` login, anything else for a model in Ollama. With no choice saved, DEFAULT_MODEL
answers when Ollama has it, and Haiku otherwise. A saved local choice never turns into Haiku: that
would send page text to Anthropic after the user chose to keep it here.
"""

import json
import shutil
import subprocess
import tempfile
import tomllib
import urllib.request
from pathlib import Path

CONFIG_FILE = Path.home() / ".config" / "scout" / "config.toml"
OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "gemma4:12b"
SMALL_MODEL = "gemma4:e2b"
HAIKU = "haiku"
CONTEXT_TOKENS = 16_384
REPLY_TIMEOUT_SECONDS = 600


class ModelError(Exception):
    """No model can answer, or the one asked did not. The text says why and what to do."""


def saved_choice():
    """The model the user chose, or None."""
    try:
        config = tomllib.loads(CONFIG_FILE.read_text())
        return config.get("answers", {}).get("model") or None
    except OSError:
        return None
    except (ValueError, AttributeError):
        return DEFAULT_MODEL  # the file may hold a local choice, so never guess Haiku


def local_models():
    """The models Ollama has, or None when it is not running."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=3) as response:
            return [model["name"] for model in json.load(response).get("models") or []]
    except (OSError, ValueError):
        return None


def local_problem(model):
    """Why this Ollama model cannot answer, or None when it can."""
    models = local_models()
    if models is None:
        return "Ollama is not running"
    return None if model in models else f"{model} is not pulled into Ollama"


def haiku_problem():
    """Why Claude Haiku cannot answer, or None when it can."""
    if not shutil.which("claude"):
        return "the claude command is not installed"
    try:
        login = subprocess.run(
            ["claude", "auth", "status"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "the claude command did not answer its login check"
    signed_out = login.returncode != 0 or '"loggedIn": false' in login.stdout
    return "the claude command is not logged in" if signed_out else None


def pick_model(choice, stay_local=None):
    """The model to ask, given the saved choice. `stay_local` is why this text must not leave the
    computer, e.g. "item sets native false", or None when it may.
    """
    if choice != HAIKU:
        problem = local_problem(choice or DEFAULT_MODEL)
        if problem is None:
            return choice or DEFAULT_MODEL
        if choice:
            raise ModelError(
                f"{problem}. Run `scout setup`, or `scout setup --model {HAIKU}` to use Claude "
                "Haiku instead"
            )
    if stay_local:
        raise ModelError(
            f"only a local model may answer this ({stay_local}), and none is set up"
        )
    problem = haiku_problem()
    if problem:
        raise ModelError(
            f"no model can answer: {problem}, and no local model is set up. Run `scout setup`"
        )
    return HAIKU


def ask_model(model, instructions, text, as_json=False):
    """The model's reply to `text`, which may hold untrusted page text."""
    if model == HAIKU:
        return _ask_haiku(instructions, text)
    body = {
        "model": model,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": CONTEXT_TOKENS},
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": text},
        ],
    }
    if as_json:
        body["format"] = "json"
    request = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        json.dumps(body).encode(),
        {"content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=REPLY_TIMEOUT_SECONDS) as response:
            return json.load(response)["message"]["content"]
    except (OSError, ValueError, KeyError) as error:
        raise ModelError(f"{model} did not answer: {error}") from None


def _ask_haiku(instructions, text):
    # No tools: page text could otherwise talk it into using one. The text goes in on stdin,
    # since a command line is visible to every user of the computer and has a size limit.
    command = [
        "claude", "-p", "--system-prompt", instructions,
        "--tools", "", "--strict-mcp-config", "--setting-sources", "",
        "--no-session-persistence", "--model", HAIKU, "--output-format", "text",
    ]  # fmt: skip
    try:
        run = subprocess.run(
            command,
            check=False,
            input=text,
            capture_output=True,
            text=True,
            timeout=REPLY_TIMEOUT_SECONDS,
            cwd=tempfile.gettempdir(),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ModelError(
            f"Claude Haiku did not answer: {type(error).__name__}"
        ) from None
    reply = run.stdout.strip()
    if run.returncode != 0 or not reply:
        reason = (run.stderr.strip() or reply or "empty reply")[-300:]
        raise ModelError(f"Claude Haiku did not answer: {reason}")
    return reply
