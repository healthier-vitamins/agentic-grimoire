"""Which model answers for scout, against a real local HTTP server and a stand-in `claude`."""

import http.server
import importlib
import json
import os
import subprocess
import threading
from pathlib import Path

import answer_model as module
import pytest


@pytest.fixture
def models(monkeypatch, tmp_path):
    """The module with an empty home, no Ollama and no `claude`."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    (tmp_path / "bin").mkdir()
    importlib.reload(module)
    monkeypatch.setattr(module, "OLLAMA_URL", "http://127.0.0.1:9")
    return module


@pytest.fixture
def ollama(models, monkeypatch):
    """Starts an Ollama that has the given models; returns the chat requests it gets."""
    servers = []

    def start(*names):
        asked = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, body):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                self._send({"models": [{"name": name} for name in names]})

            def do_POST(self):
                size = int(self.headers["content-length"])
                asked.append(json.loads(self.rfile.read(size)))
                self._send({"message": {"content": "local reply"}})

            def log_message(self, *arguments):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        address = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(models, "OLLAMA_URL", address)
        return asked

    yield start
    for server in servers:
        server.shutdown()


@pytest.fixture
def claude(tmp_path):
    """Puts a `claude` on PATH that saves what it is given; returns the folder it saves to."""

    def install(logged_in=True, reply="haiku reply", code=0):
        script = tmp_path / "bin" / "claude"
        script.write_text(
            "#!/bin/sh\n"
            f'if [ "$1" = auth ]; then echo \'{{"loggedIn": {str(logged_in).lower()}}}\'; exit; fi\n'
            f"cat >'{tmp_path}/stdin'; printf '%s\\n' \"$@\" >'{tmp_path}/arguments'\n"
            f"echo '{reply}'; exit {code}\n"
        )
        os.chmod(script, 0o755)
        return tmp_path

    return install


def test_the_default_local_model_answers_when_it_is_there(models, ollama, claude):
    claude()
    asked = ollama("gemma4:12b")
    model = models.pick_model(None)
    assert model == "gemma4:12b"
    assert models.ask_model(model, "rules", "page", as_json=True) == "local reply"
    assert asked[0]["format"] == "json" and asked[0]["messages"][1]["content"] == "page"


@pytest.mark.parametrize("pulled", [None, (), ("gemma4:e2b",)])
def test_with_no_choice_and_no_local_model_haiku_answers(
    models, ollama, claude, pulled
):
    claude()
    if pulled is not None:
        ollama(*pulled)
    assert models.pick_model(None) == "haiku"


def test_a_chosen_local_model_never_turns_into_haiku(models, ollama, claude):
    claude()
    with pytest.raises(models.ModelError, match="Ollama is not running"):
        models.pick_model("gemma4:12b")
    ollama("gemma4:12b")
    with pytest.raises(models.ModelError, match="gemma4:e2b is not pulled"):
        models.pick_model("gemma4:e2b")


def test_text_that_must_stay_here_is_kept_from_haiku(models, ollama, claude):
    claude()
    for choice in (None, "haiku"):
        with pytest.raises(models.ModelError, match="item sets native false"):
            models.pick_model(choice, "item sets native false")
    ollama("gemma4:12b")
    assert models.pick_model(None, "item sets native false") == "gemma4:12b"


def test_nothing_that_can_answer_says_what_to_do(models, claude):
    with pytest.raises(models.ModelError, match="not installed.*scout setup"):
        models.pick_model(None)
    claude(logged_in=False)
    with pytest.raises(models.ModelError, match="not logged in"):
        models.pick_model("haiku")


def test_haiku_gets_the_page_on_stdin_and_no_tools(models, claude):
    folder = claude()
    page = "Luma opens at 8. " * 2_000
    assert models.ask_model("haiku", "rules", page) == "haiku reply"
    assert (folder / "stdin").read_text() == page
    arguments = (folder / "arguments").read_text().split("\n")
    assert arguments[arguments.index("--tools") + 1] == ""
    assert "Luma" not in (folder / "arguments").read_text()


def test_a_failed_reply_is_an_error_with_its_reason(models, claude):
    claude(reply="usage limit reached", code=1)
    with pytest.raises(models.ModelError, match="usage limit reached"):
        models.ask_model("haiku", "rules", "page")
    with pytest.raises(models.ModelError, match="gemma4:12b did not answer"):
        models.ask_model("gemma4:12b", "rules", "page")


@pytest.mark.parametrize(
    "config, choice",
    [
        ('[answers]\nmodel = "haiku"\n', "haiku"),
        ("[answers]\n", None),
        ("[compare]\nenabled = true\n", None),
        ("[answers\n", "gemma4:12b"),  # unreadable: a guess must not send text away
        ('answers = "haiku"\n', "gemma4:12b"),
    ],
)
def test_the_saved_choice(models, config, choice):
    assert models.saved_choice() is None
    models.CONFIG_FILE.parent.mkdir(parents=True)
    models.CONFIG_FILE.write_text(config)
    assert models.saved_choice() == choice


@pytest.mark.parametrize("command", ["condense-url", "web-facts"])
def test_the_installed_commands_stop_before_any_page_load(models, tmp_path, command):
    """As installed: through gate/run, whose Python does not look in tools/ by itself."""
    (tmp_path / "items.json").write_text("[]")
    models.CONFIG_FILE.parent.mkdir(parents=True)
    models.CONFIG_FILE.write_text('[answers]\nmodel = "no-such-model"\n')
    arguments = {
        "condense-url": ["https://example.com"],
        "web-facts": [str(tmp_path / "items.json"), str(tmp_path / "out")],
    }
    run = subprocess.run(
        [Path(module.__file__).parent.parent / "bin" / command, *arguments[command]],
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert run.stderr.startswith(f"{command}: ") and "scout setup" in run.stderr
