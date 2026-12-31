"""Set up, check and sign in to scout's local web stack.

Usage:
  scout setup [--plan] [--platform NAME] [--no-compare | --compare] [--model NAME]
  scout setup signin [--sites NAME,NAME] [--plan]
  scout doctor

`setup` runs every step below in order and skips the ones already done, so running it again
is safe. `--plan` prints what it would do and changes nothing. `--platform` (with --plan)
shows the plan for another machine: linux-amd64, linux-arm64, darwin-arm64 or darwin-amd64.
`--model` chooses what answers web-facts and shrinks pages: gemma4:12b or gemma4:e2b in Ollama, or
haiku through your Claude login. Without it, setup asks when the first is not there.
`doctor` runs only the checks and prints how to fix each failure.

Scout never edits a file you made: config files are written only when missing, and the
commands it adds go in ~/.local/bin.
"""

import argparse
import json
import os
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# gate/run starts Python with -I, which leaves this folder out
sys.path.append(str(ROOT / "tools"))
import answer_model

HOME = Path.home()
SCOUT_CONFIG_DIR = HOME / ".config" / "scout"
CONFIG_FILE = SCOUT_CONFIG_DIR / "config.toml"
STACK_ENV = SCOUT_CONFIG_DIR / "stack.env"
NEKO_ENV = SCOUT_CONFIG_DIR / "neko.env"
SEARXNG_SETTINGS = SCOUT_CONFIG_DIR / "searxng" / "settings.yml"
PYTHON_RECORD = SCOUT_CONFIG_DIR / "python"
SIGNIN_RECORD = SCOUT_CONFIG_DIR / "signins.toml"
LOCAL_CATALOG = SCOUT_CONFIG_DIR / "signin.local.toml"
CRAWL4AI_ENV = HOME / ".config" / "crawl4ai" / ".llm.env"
GATE_CONFIG_DIR = HOME / ".config" / "web-gate"
COMMANDS_DIR = HOME / ".local" / "bin"
CURRENT_LINK = HOME / ".local" / "share" / "scout" / "current"
RULE_LINK = HOME / ".claude" / "rules" / "scout-web-access.md"
CODEX_AGENT = HOME / ".codex" / "agents" / "web-researcher.toml"
COMMANDS = (
    "scout",
    "web-facts",
    "condense-url",
    "web-log-note",
    "web-weekly-review",
    "analyze-web-logs",
)
PLATFORMS = (
    "linux-amd64",
    "linux-arm64",
    "darwin-arm64",
    "darwin-amd64",
    "windows-amd64",
)
HAIKU_COST = "sends page text to Anthropic and uses your Claude allowance"
MODEL_CHOICES = {  # the first is what setup recommends
    answer_model.DEFAULT_MODEL: "about an 8 GB download; free, and nothing leaves this computer",
    answer_model.HAIKU: f"Claude Haiku, nothing to download; {HAIKU_COST}",
    answer_model.SMALL_MODEL: "from a 4.6 GB download; free and local, but probably less accurate",
}
ENGINE_FAILING_PERCENT = 90  # share of an engine's searches that ended in an error
STACK_TIMEOUT_SECONDS = 300  # the first Neko build downloads about 1 GB
COMPARE_COST = (
    "Comparison is on: every web-facts query also runs one Claude search (Haiku, about $0.01 of your "
    "Claude usage) and one Codex search (about 37k tokens of your Codex plan). A repeat query within "
    "a day reuses the saved result. Turn it off per run with --no-compare, or for good with "
    "`scout setup --no-compare`."
)

# What Docker Engine, Docker Desktop and OrbStack say when a published port is already in use.
PORT_TAKEN = "port is already allocated|address already in use|ports are not available"

URLS = {
    "searxng": "http://127.0.0.1:8888/healthz",  # asking a search would send one
    "crawl4ai": "http://127.0.0.1:11235/health",
    "cdp": "http://127.0.0.1:9222/json/version",
    "viewer": "http://127.0.0.1:8090/",
}
NEKO_MCP = [
    str(CURRENT_LINK / "bin" / "neko-mcp"),
    "--cdp-endpoint",
    "http://127.0.0.1:9222",
    "--snapshot-mode",
    "none",
]
CONNECTOR_TIMEOUT_SECONDS = 60  # the first start downloads patchright-mcp
# What an app sends a neko-browser server to list the tabs, which opens and changes none.
LIST_TABS = [
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "scout-doctor", "version": "0"},
        },
    },
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "browser_tabs", "arguments": {"action": "list"}},
    },
]
MCP_SERVERS = {
    # name: (Claude `mcp add` arguments, Codex `mcp add` arguments)
    "searxng": (
        [
            "searxng",
            "-e",
            "SEARXNG_URL=http://localhost:8888",
            "--",
            "npx",
            "-y",
            "mcp-searxng@2.16.0",
        ],
        [
            "searxng",
            "--env",
            "SEARXNG_URL=http://localhost:8888",
            "--",
            "npx",
            "-y",
            "mcp-searxng@2.16.0",
        ],
    ),
    # Crawl4AI's MCP endpoint answers 401 without the token in ~/.config/crawl4ai/.llm.env;
    # CRAWL4AI_TOKEN stands in for it until crawl4ai_token() fills it in.
    "crawl4ai": (
        [
            "--transport",
            "sse",
            "crawl4ai",
            "http://localhost:11235/mcp/sse",
            "--header",
            "Authorization: Bearer CRAWL4AI_TOKEN",
        ],
        [
            "crawl4ai",
            "--",
            "npx",
            "-y",
            "mcp-remote@0.21.1",
            "http://localhost:11235/mcp/sse",
            "--transport",
            "sse-only",
            "--header",
            "Authorization:Bearer CRAWL4AI_TOKEN",
        ],
    ),
    **{
        name: ([name, "--", *NEKO_MCP], [name, "--", *NEKO_MCP])
        for name in ("neko-browser", "neko-browser-2", "neko-browser-3")
    },
}


# ---- the machine -------------------------------------------------------------------------


def detect_platform():
    """This machine as os-arch, the key every install hint is looked up by.

    >>> detect_platform() in {"linux-amd64", "linux-arm64", "darwin-arm64", "darwin-amd64", "windows-amd64"}
    True
    """
    system = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}.get(
        platform.system(), "linux"
    )
    arch = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "amd64"
    return f"{system}-{arch}"


def hint_for(hints, platform_name):
    """The install hint for this platform: an exact key, then the OS alone, then "any".

    >>> hint_for({"darwin": "brew install node", "any": "see nodejs.org"}, "darwin-arm64")
    'brew install node'
    >>> hint_for({"darwin": "brew install node", "any": "see nodejs.org"}, "linux-amd64")
    'see nodejs.org'
    """
    return (
        hints.get(platform_name)
        or hints.get(platform_name.split("-")[0])
        or hints.get("any", "")
    )


def run(command, timeout=60):
    """Run a command; return (exit code, stdout plus stderr). A missing program is code 127."""
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        return 127, f"{command[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{command[0]}: timed out after {timeout}s"
    return done.returncode, (done.stdout + done.stderr).strip()


def answers(url, timeout=5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 400
    except (OSError, ValueError):
        return False


def version_at_least(text, minimum):
    """Whether the first dotted number in `text` is at least `minimum`.

    >>> version_at_least("v24.20.0", (22,))
    True
    >>> version_at_least("Python 3.9.6", (3, 11))
    False
    """
    digits = "".join(c if c.isdigit() or c == "." else " " for c in text).split()
    if not digits:
        return False
    parts = tuple(int(p) for p in digits[0].split(".") if p)
    return parts >= minimum


def read_config():
    try:
        return tomllib.loads(CONFIG_FILE.read_text())
    except (OSError, ValueError):  # ValueError: bad TOML, or not UTF-8
        return {}


# ---- steps ------------------------------------------------------------------------------


@dataclass
class Step:
    """One piece of the stack: how to tell it is done, and how to do it.

    `check` returns (done, detail). `apply` does the step and returns a detail line, or is None
    when only the user can do it; then `hints` (by platform) say how. An optional step that
    fails leaves setup going; a required one stops it, since later steps need it.
    """

    name: str
    check: object
    apply: object = None
    plan: str = ""
    hints: dict = field(default_factory=dict)
    optional: bool = False
    done_on_fresh_machine: bool = False
    reapply: bool = (
        False  # setup runs `apply` even when the check passes (it is idempotent)
    )
    needs_user: object = (
        None  # returns True when only the user can do the step right now
    )


def check_python():
    if version_at_least(sys.version, (3, 11)) and PYTHON_RECORD.exists():
        recorded = PYTHON_RECORD.read_text().strip()
        if not os.access(recorded, os.X_OK):
            return False, f"the recorded Python {recorded} is gone"
        return True, f"Python {platform.python_version()} at {recorded}"
    return False, "the hooks need Python 3.11 or newer recorded"


def apply_python():
    PYTHON_RECORD.parent.mkdir(parents=True, exist_ok=True)
    PYTHON_RECORD.write_text(sys.executable + "\n")
    return f"recorded {sys.executable}"


def check_node():
    code, output = run(["node", "--version"])
    if code == 0 and version_at_least(output, (22,)) and shutil.which("npx"):
        return True, f"node {output}"
    return (
        False,
        "Node.js 22 or newer (with npx) is missing"
        if code
        else f"node {output} is older than 22",
    )


def check_pdftotext():
    if not shutil.which("pdftotext"):
        return False, "pdftotext is missing, so PDFs are skipped"
    return True, "reads PDFs"


def check_docker():
    code, output = run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=20)
    if code != 0:
        return False, "Docker is not running" if shutil.which(
            "docker"
        ) else "Docker is not installed"
    compose_code, _ = run(["docker", "compose", "version"])
    if compose_code != 0:
        return False, "docker compose is missing"
    return True, f"Docker {output}"


def docker_missing():
    return not check_docker()[0]


def mac_docker_hint():
    for app, start in (("OrbStack", "open -a OrbStack"), ("Docker", "open -a Docker")):
        if Path(f"/Applications/{app}.app").exists():
            return f"{app} is installed but not running: {start}, wait for it to start, then rerun."
    return "Install OrbStack (brew install --cask orbstack) or Docker Desktop, open it once, then rerun."


CONFIG_FILES = {
    CONFIG_FILE: lambda: (
        "# Scout's settings. `scout setup` wrote this; edit freely and rerun `scout setup`.\n"
        "[compare]\n"
        "# Run Claude's and Codex's native search next to yours in web-facts (costs your usage).\n"
        "enabled = true\n\n"
        "[neko]\n"
        "# Where you watch Neko and sign in. Change it if you publish the viewer elsewhere\n"
        "# (for example over Tailscale: tailscale serve --bg --tcp 8090 tcp://127.0.0.1:8090).\n"
        'viewer_url = "http://localhost:8090"\n\n'
        "[gate]\n"
        "# Sites you run yourself: the web gate never rests these after a 403, 429 or challenge.\n"
        '# own_sites = ["example.com"]\n\n'
        "[answers]\n"
        "# What answers web-facts and shrinks pages for condense-url. A model in Ollama, or haiku for\n"
        "# Claude Haiku. Without a line here: gemma4:12b if Ollama has it, else haiku.\n"
        '# model = "gemma4:12b"\n'
    ),
    STACK_ENV: lambda: (
        "# Read by stack/compose.yaml. The ports are fixed there, since the tools expect them.\n"
        f"SCOUT_TZ={local_timezone()}\n"
        "SCOUT_NEKO_BASE=ghcr.io/m1k1o/neko/google-chrome:latest\n"
        "# The address your viewer's browser reaches Neko's video on, and the address to publish\n"
        "# it on. Keep both 127.0.0.1 to watch on this machine only. These move only the video;\n"
        "# for the viewer page too, see 'Watching from another device' in the main README.\n"
        "SCOUT_NEKO_IP=127.0.0.1\n"
        "SCOUT_NEKO_BIND_IP=127.0.0.1\n"
        "# Already run SearXNG, Crawl4AI and Neko from a compose folder of your own? Name it here\n"
        "# (full path), and setup and the daily update use it instead of scout's containers.\n"
        "# SCOUT_COMPOSE_DIR=/home/you/web-stack\n"
    ),
    NEKO_ENV: lambda: (
        "# Neko viewer passwords: log in with any name and the admin password.\n"
        f"NEKO_MEMBER_MULTIUSER_ADMIN_PASSWORD={secrets.token_urlsafe(18)}\n"
        f"NEKO_MEMBER_MULTIUSER_USER_PASSWORD={secrets.token_urlsafe(18)}\n"
    ),
    SEARXNG_SETTINGS: lambda: (
        (ROOT / "stack" / "searxng-settings.yml")
        .read_text()
        .replace("__SECRET_KEY__", secrets.token_hex(32))
    ),
    CRAWL4AI_ENV: lambda: (
        f"CRAWL4AI_API_TOKEN={secrets.token_urlsafe(24)}\nCRAWL4AI_NO_CLOUD_NOTICE=1\n"
    ),
    GATE_CONFIG_DIR / "policy.toml": lambda: (
        ROOT / "stack" / "policy.toml"
    ).read_text(),
    GATE_CONFIG_DIR / "neko-sites.txt": lambda: (
        ROOT / "stack" / "neko-sites.txt"
    ).read_text(),
}
SECRET_FILES = {NEKO_ENV, SEARXNG_SETTINGS, CRAWL4AI_ENV}


def local_timezone():
    """The IANA name of this machine's time zone, from /etc/localtime, else UTC."""
    target = os.path.realpath("/etc/localtime")
    return target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else "UTC"


def config_problem(path):
    """Why a config file that is there cannot be used, or None."""
    if path == SEARXNG_SETTINGS:
        # The SearXNG container takes this file over (mode 600), so only its size can be read.
        return None if path.stat().st_size else "is empty"
    try:
        text = path.read_text()
        # An empty sign-in list of your own only means you have added no sites.
        if not text.strip() and path != LOCAL_CATALOG:
            return "is empty"
        if path.suffix == ".toml":
            tomllib.loads(text)
    except OSError as error:
        return f"cannot be read: {error.strerror}"
    except UnicodeDecodeError as error:
        line = error.object.count(b"\n", 0, error.start) + 1
        return f"cannot be read: not UTF-8 text at line {line}"
    except tomllib.TOMLDecodeError as error:
        last_line = f"at line {len(text.splitlines())}, end of document"
        return f"cannot be read: {str(error).replace('at end of document', last_line)}"
    if path == CRAWL4AI_ENV and not re.search(r"(?m)^CRAWL4AI_API_TOKEN=\S", text):
        return "has no CRAWL4AI_API_TOKEN line"
    return None


def unusable_config():
    """Every config file that is there but cannot be used, with why and what to do."""
    faults = []
    for path in [*CONFIG_FILES, LOCAL_CATALOG]:
        problem = config_problem(path) if path.exists() else None
        if problem:
            faults.append(f"{path} {problem}")
    if faults:
        faults.append("fix it, or delete it and rerun `scout setup`")
    return "; ".join(faults)


def check_config():
    missing = [str(path) for path in CONFIG_FILES if not path.exists()]
    faults = [f"missing: {', '.join(missing)}"] if missing else []
    unusable = unusable_config()
    if unusable:
        faults.append(unusable)
    return (not faults), "; ".join(faults) or "all present"


def apply_config():
    written = []
    for path, content in CONFIG_FILES.items():
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = 0o600 if path in SECRET_FILES else 0o644
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w"
        ) as file:
            file.write(content())
        written.append(path.name)
    unusable = unusable_config()
    if unusable:
        raise RuntimeError(unusable)  # a file of yours is never written over
    return f"wrote {', '.join(written)}"


def stack_setting(name, default=""):
    for line in STACK_ENV.read_text().splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip()
    return default


def compose(*arguments):
    own_folder = stack_setting("SCOUT_COMPOSE_DIR")
    if own_folder:
        return ["docker", "compose", "--project-directory", own_folder, *arguments]
    return [
        "docker", "compose", "--project-name", "scout", "--env-file", str(STACK_ENV),
        "-f", str(ROOT / "stack" / "compose.yaml"), *arguments,
    ]  # fmt: skip


def check_stack():
    down = [
        name
        for name in ("searxng", "crawl4ai", "cdp", "viewer")
        if not answers(URLS[name])
    ]
    return (not down), (
        "SearXNG, Crawl4AI and Neko answer"
        if not down
        else f"not answering: {', '.join(down)}"
    )


def searxng_json(address):
    with urllib.request.urlopen(
        urllib.parse.urljoin(URLS["searxng"], address), timeout=5
    ) as response:
        return json.load(response)


def check_engines():
    """Fail when SearXNG's own record shows every web engine failing. Sends no search.

    shortcut: the record covers every search since SearXNG started, so an engine that broke
    after many good ones still reads as working; only a search can tell, so send one if that bites.
    """
    try:
        engines = searxng_json("/config")["engines"]
        errors = searxng_json("/stats/errors")
    except (OSError, ValueError):
        return True, "not known while SearXNG is down"
    web = [
        engine["name"]
        for engine in engines
        if engine["enabled"]
        and "general" in engine["categories"]
        and not {"translate", "currency"} & set(engine["categories"])
    ]
    failing = []
    for name in web:
        percentages = [
            record["percentage"]
            for record in errors.get(name, [])
            if not record["secondary"]
        ]
        if sum(percentages) >= ENGINE_FAILING_PERCENT:
            failing.append(name)
    if web and failing == web:
        return False, f"every web engine is failing: {', '.join(web)}"
    return True, "no record of every web engine failing"


def broken_services():
    """The services whose container can never work as it is, to be made anew.

    A container that lost a port clash keeps no network or no ports, and `compose up` starts
    that same container again, so it never answers.
    """
    _, listed = run(compose("config", "--services"))
    defined = set(listed.splitlines())
    _, listed = run(compose("ps", "--all", "--quiet"))
    ids = re.findall(r"^[0-9a-f]{64}$", listed, re.MULTILINE)
    if not ids:
        return []
    code, inspected = run(["docker", "inspect", *ids])
    if code != 0:
        return []
    broken = []
    for container in json.loads(inspected):
        labels = container["Config"]["Labels"]
        service = labels.get("com.docker.compose.service")
        if labels.get("com.docker.compose.oneoff") == "True" or service not in defined:
            continue  # a `compose run` leftover, or a service no longer in the file
        if is_broken(container):
            broken.append(service)
    return broken


def is_broken(container):
    """Whether `docker inspect` shows a container never started, or without its network or ports.

    A healthy one is never broken, since remaking it would close the tabs Neko is signed in to.

    >>> clash = {
    ...     "State": {"Status": "running"},
    ...     "HostConfig": {"NetworkMode": "scout_default", "PortBindings": {"8080/tcp": [{}]}},
    ...     "NetworkSettings": {"Networks": {}, "Ports": {}},
    ... }
    >>> is_broken(clash)
    True
    """
    status = container["State"]["Status"]
    host, network = container["HostConfig"], container["NetworkSettings"]
    never_started = status == "created"
    borrows_a_network = host["NetworkMode"].startswith("container:")
    without_network = not network["Networks"] and not borrows_a_network
    published = any((network["Ports"] or {}).values())
    without_ports = status == "running" and host["PortBindings"] and not published
    return bool(never_started or without_network or without_ports)


def apply_stack():
    # Pull Neko's base by name first, so the daily update check finds it tagged locally.
    neko_base = stack_setting(
        "SCOUT_NEKO_BASE", "ghcr.io/m1k1o/neko/google-chrome:latest"
    )
    code, output = run(["docker", "pull", "-q", neko_base], timeout=1800)
    # The viewer comes from the same container, so there Chrome has stopped by itself: `compose up`
    # sees a running container and leaves it as it is.
    is_chrome_stopped = answers(URLS["viewer"]) and not answers(URLS["cdp"])
    broken = broken_services() if code == 0 else []
    if broken:
        remake = ["up", "-d", "--build", "--force-recreate", "--no-deps", *broken]
        code, output = run(compose(*remake), timeout=1800)
    if code == 0:
        code, output = run(compose("up", "-d", "--build"), timeout=1800)
    is_restarting = code == 0 and is_chrome_stopped and not answers(URLS["cdp"])
    if is_restarting:
        restart_code, output = run(compose("restart", "neko"), timeout=120)
        if restart_code != 0:
            raise RuntimeError(
                f"Chrome has stopped inside Neko, and restarting it failed:\n{output[-1500:]}"
            )
    if code != 0:
        cause = ""
        if re.search(PORT_TAKEN, output):
            cause = (
                "\nSomething else holds one of scout's ports, often a SearXNG, Crawl4AI or Neko you "
                "run yourself, or a Chrome with remote debugging on. Stop it, or if it is your own "
                f"compose stack, set SCOUT_COMPOSE_DIR=<its folder> in {STACK_ENV} and rerun "
                f"(see {ROOT / 'README.md'}, 'Moving from a hand-wired gate')."
            )
        raise RuntimeError(f"docker compose up failed:\n{output[-1500:]}{cause}")
    deadline = time.time() + STACK_TIMEOUT_SECONDS
    while time.time() < deadline:
        done, detail = check_stack()
        if done:
            remade = f"remade {', '.join(broken)}; " if broken else ""
            restarted = (
                "restarted Neko, whose Chrome had stopped; " if is_restarting else ""
            )
            return f"{remade}{restarted}running with the current config"
        time.sleep(3)
    raise RuntimeError(
        f"the stack started but is {detail} after {STACK_TIMEOUT_SECONDS}s; see `{' '.join(compose('logs'))}`"
    )


def check_model(choice):
    def check():
        try:
            model = answer_model.pick_model(choice)
        except answer_model.ModelError as error:
            return False, str(error)
        if model != answer_model.HAIKU:
            return True, f"{model}, on this computer"
        if choice:
            return True, f"Claude Haiku ({HAIKU_COST})"
        problem = answer_model.local_problem(answer_model.DEFAULT_MODEL)
        return False, f"{problem}, so Claude Haiku answers for now ({HAIKU_COST})"

    return check


def ollama_missing():
    return answer_model.local_models() is None


def apply_ollama(model):
    def apply():
        code, output = run(["ollama", "pull", model], timeout=3600)
        if code != 0:
            raise RuntimeError(output[-500:])
        return f"pulled {model}"

    return apply


def model_step(choice):
    """The step for the chosen answer model, or for the default one when none is chosen."""
    if choice == answer_model.HAIKU:
        return Step(
            "Answer model (Claude Haiku)",
            check_model(choice),
            hints={
                "any": "run `claude` and sign in, or use a local model: "
                f"`scout setup --model {answer_model.DEFAULT_MODEL}`"
            },
            optional=True,
        )
    model = choice or answer_model.DEFAULT_MODEL
    size = MODEL_CHOICES.get(model, "its download size is on ollama.com")
    instead = (
        f". Or use Claude Haiku ({HAIKU_COST}): `scout setup --model "
        f"{answer_model.HAIKU}`"
    )
    return Step(
        f"Answer model ({model})",
        check_model(choice),
        apply_ollama(model),
        f"pull {model} into Ollama ({size})",
        {
            "darwin": "install Ollama (brew install ollama, then `ollama serve`, or the app from ollama.com)"
            + instead,
            "linux": "install Ollama: curl -fsSL https://ollama.com/install.sh | sh"
            + instead,
        },
        optional=True,
        needs_user=ollama_missing,
    )


def crawl4ai_token():
    for line in CRAWL4AI_ENV.read_text().splitlines():
        if line.startswith("CRAWL4AI_API_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError(f"no CRAWL4AI_API_TOKEN in {CRAWL4AI_ENV}")


def registered_mcp(cli):
    """The scout server names this CLI already has, each with what `mcp get` prints about it."""
    entries = {}
    # Codex masks env values, SearXNG's address among them, unless asked for JSON.
    as_json = ["--json"] if cli == "codex" else []
    for name in MCP_SERVERS:
        code, output = run([cli, "mcp", "get", name, *as_json], timeout=30)
        if code == 0:
            entries[name] = output
    return entries


def points_elsewhere(name, entry):
    """Whether a registered server's `mcp get` text lacks the port scout's own would use."""
    service = name if name in URLS else "cdp"  # the three neko-browser servers
    return f":{urllib.parse.urlsplit(URLS[service]).port}" not in entry


def holds_stale_token(cli, entry):
    """Whether this machine's Crawl4AI is registered with a token other than the current one.

    `entry` is what `mcp get` printed. Claude redacts the header there, so for Claude the
    token is read from its user config instead.
    """
    if cli == "claude":
        folder = os.environ.get("CLAUDE_CONFIG_DIR")
        config = Path(folder or HOME) / ".claude.json"
        try:
            servers = json.loads(config.read_text()).get("mcpServers", {})
        except (OSError, ValueError):
            return False
        entry = json.dumps(servers.get("crawl4ai", {}))
    port = urllib.parse.urlsplit(URLS["crawl4ai"]).port
    held = re.search(r"Bearer ([^\s\"\\$]+)", entry)  # a ${VARIABLE} is left alone
    if not held or not re.search(rf"//(localhost|127\.0\.0\.1):{port}/", entry):
        return False
    try:
        return held[1] != crawl4ai_token()
    except (OSError, ValueError, RuntimeError):
        return False  # the Config files step says what is wrong with the token file


def skips_the_connector_fix(name, entry):
    """Whether a neko-browser server is registered without bin/neko-mcp, as scout once did.

    `entry` is what `mcp get` printed. One set up for another browser is left alone.

    >>> skips_the_connector_fix("neko-browser", "npx patchright-mcp@0.0.68 http://127.0.0.1:9222")
    True
    >>> skips_the_connector_fix("neko-browser", "scout/current/bin/neko-mcp http://127.0.0.1:9222")
    False
    """
    return "patchright-mcp" in entry and not points_elsewhere(name, entry)


def outdated_mcp(cli, present):
    """The registered servers scout must add again: an old Crawl4AI token, or no connector fix."""
    outdated = []
    for name, entry in present.items():
        if name == "crawl4ai":
            is_outdated = holds_stale_token(cli, entry)
        else:
            is_outdated = skips_the_connector_fix(name, entry)
        if is_outdated:
            outdated.append(name)
    return outdated


def check_mcp(cli):
    def check():
        if not shutil.which(cli):
            return True, f"{cli} CLI not installed; nothing to register"
        present = registered_mcp(cli)
        missing = [name for name in MCP_SERVERS if name not in present]
        detail = (
            "all five registered" if not missing else f"missing: {', '.join(missing)}"
        )
        elsewhere = [name for name in present if points_elsewhere(name, present[name])]
        if elsewhere:
            detail += (
                f"; {', '.join(elsewhere)} points elsewhere and is left as it is "
                f"(for scout's, `{cli} mcp remove <name>`, then `scout setup`)"
            )
        outdated = outdated_mcp(cli, present)
        if "crawl4ai" in outdated:
            detail += f"; crawl4ai holds a different token from {CRAWL4AI_ENV}"
        without_fix = [name for name in outdated if name != "crawl4ai"]
        if without_fix:
            detail += f"; {', '.join(without_fix)} runs without scout's crash fix"
        return (not missing and not outdated), detail

    return check


def apply_mcp(cli):
    def apply():
        present = registered_mcp(cli)
        for name in outdated_mcp(cli, present):
            scope = ["--scope", "user"] if cli == "claude" else []
            code, output = run([cli, "mcp", "remove", *scope, name])
            if code != 0:
                raise RuntimeError(f"{cli} mcp remove {name} failed: {output[-300:]}")
            del present[name]
        added = []
        for name, (claude_arguments, codex_arguments) in MCP_SERVERS.items():
            if name in present:
                continue
            arguments = claude_arguments if cli == "claude" else codex_arguments
            if name == "crawl4ai":
                arguments = [
                    argument.replace("CRAWL4AI_TOKEN", crawl4ai_token())
                    for argument in arguments
                ]
            command = [
                cli,
                "mcp",
                "add",
                *(["--scope", "user"] if cli == "claude" else []),
                *arguments,
            ]
            code, output = run(command, timeout=60)
            if code != 0:
                output = re.sub(r"Bearer \S+", "Bearer <token>", output)
                raise RuntimeError(f"{cli} mcp add {name} failed: {output[-300:]}")
            added.append(name)
        return f"added {', '.join(added)}"

    return apply


def command_wrapper(name):
    """The ~/.local/bin script for one command: it runs the plugin copy the last session used."""
    return f'#!/bin/sh\n# Added by scout setup; runs scout\'s {name}.\nexec "{CURRENT_LINK}/bin/{name}" "$@"\n'


def someone_elses(path):
    """Whether a file sits where scout's command goes and is not scout's."""
    return path.exists() and "scout" not in path.read_text(errors="replace")


def check_connector():
    """Whether the server behind neko-browser can really drive Neko, by listing its tabs.

    Chrome can answer on its port while every new connection crashes, so check_stack misses it.
    With Chrome down, check_stack already fails, so this adds no second failure.
    """
    if not answers(URLS["cdp"]):
        return True, "not tried, since Neko's Chrome does not answer"
    if not Path(NEKO_MCP[0]).exists():
        return False, f"{NEKO_MCP[0]} is missing; run `scout setup`"
    reply, errors = ask_connector()
    if reply is None:
        # Node prints one error over many lines, and a stack trace after it.
        reason = re.search(r"\w*Error: .*?(?=\n\s+at |\Z)", errors, re.DOTALL)
        said = " ".join((reason[0] if reason else errors).split())[:300]
        return False, f"the connector gave no answer: {said or 'it printed no error'}"
    result = reply.get("result", {})
    if "error" in reply or result.get("isError"):
        return False, f"the connector could not list tabs: {json.dumps(reply)[:300]}"
    return True, "a new connection can list Neko's tabs"


def ask_connector():
    """Start a neko-browser server and send LIST_TABS: (the tab list's reply or None, its errors)."""
    with tempfile.TemporaryFile("w+") as errors:
        connector = subprocess.Popen(
            NEKO_MCP,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            start_new_session=True,  # so stopping it also stops the node that npx starts
        )
        stop = threading.Timer(
            CONNECTOR_TIMEOUT_SECONDS, stop_group, args=[connector.pid]
        )
        stop.start()
        reply = None
        try:
            connector.stdin.write("".join(json.dumps(m) + "\n" for m in LIST_TABS))
            connector.stdin.flush()
            for line in connector.stdout:
                message = json.loads(line)
                if message.get("id") == LIST_TABS[-1]["id"]:
                    reply = message
                    break
        except (BrokenPipeError, ValueError):
            pass  # it crashed, or printed something else: `errors` says why
        finally:
            stop.cancel()
            stop_group(connector.pid)
            connector.communicate()
        errors.seek(0)
        return reply, errors.read()


def stop_group(leader):
    try:
        os.killpg(leader, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass  # it has already ended (macOS says PermissionError)


def check_commands():
    foreign = [name for name in COMMANDS if someone_elses(COMMANDS_DIR / name)]
    if foreign:
        return False, (
            f"not scout's: {', '.join(foreign)} in {COMMANDS_DIR} (move it aside)"
        )
    stale = [name for name in COMMANDS if not (COMMANDS_DIR / name).exists()]
    if not CURRENT_LINK.exists():
        stale.append(str(CURRENT_LINK))
    if stale:
        return False, f"missing: {', '.join(stale)}"
    on_path = str(COMMANDS_DIR) in os.environ.get("PATH", "").split(os.pathsep)
    return True, "installed" + (
        "" if on_path else f"; add {COMMANDS_DIR} to PATH to use them in a terminal"
    )


def apply_commands():
    if not CURRENT_LINK.exists():
        CURRENT_LINK.parent.mkdir(parents=True, exist_ok=True)
        CURRENT_LINK.unlink(missing_ok=True)
        CURRENT_LINK.symlink_to(ROOT)
    COMMANDS_DIR.mkdir(parents=True, exist_ok=True)
    added = []
    for name in COMMANDS:
        path = COMMANDS_DIR / name
        if someone_elses(path):
            raise RuntimeError(
                f"{path} exists and is not scout's; move it aside and rerun"
            )
        if not path.exists():
            path.write_text(command_wrapper(name))
            path.chmod(0o755)
            added.append(name)
    return f"added {', '.join(added) or 'nothing'} to {COMMANDS_DIR}"


def check_rule():
    if not shutil.which("claude"):
        return True, "claude CLI not installed; nothing to link"
    return RULE_LINK.exists(), (
        "loaded from ~/.claude/rules" if RULE_LINK.exists() else f"{RULE_LINK} missing"
    )


def apply_rule():
    """Link the rule where Claude loads it whole; a hook's text is cut to a 2 KB preview."""
    RULE_LINK.parent.mkdir(parents=True, exist_ok=True)
    RULE_LINK.unlink(missing_ok=True)  # a link whose target is gone
    RULE_LINK.symlink_to(CURRENT_LINK / "rules" / "web-access.md")
    return f"linked {RULE_LINK}"


def check_codex_agent():
    if not shutil.which("codex"):
        return True, "codex CLI not installed; nothing to add"
    return CODEX_AGENT.exists(), (
        "present" if CODEX_AGENT.exists() else f"{CODEX_AGENT} missing"
    )


def apply_codex_agent():
    text = (ROOT / "agents" / "web-researcher.md").read_text()
    _, front, body = text.split("---", 2)
    description = next(
        line.split(":", 1)[1].strip()
        for line in front.splitlines()
        if line.startswith("description:")
    )
    CODEX_AGENT.parent.mkdir(parents=True, exist_ok=True)
    CODEX_AGENT.write_text(
        f'name = "web-researcher"\ndescription = {json.dumps(description)}\n'
        f"developer_instructions = {json.dumps(body.strip())}\n"
    )
    return f"wrote {CODEX_AGENT}"


def check_duplicate_hooks():
    """Scout's hooks plus an older hand-wired gate would pace and log every call twice."""
    for settings in (
        HOME / ".claude" / "settings.json",
        HOME / ".codex" / "hooks.json",
    ):
        try:
            hooks = json.loads(settings.read_text()).get("hooks", {})
        except (OSError, ValueError):
            hooks = {}
        if "web_gate.py" in json.dumps(hooks):
            return (
                False,
                f"{settings} already runs a web_gate.py of its own; remove those hook entries so the gate runs once",
            )
    return True, "no second copy of the gate"


def steps(choice):
    return [
        Step(
            "Python 3.11+",
            check_python,
            apply_python,
            "record this Python for the hooks",
            {
                "darwin": "brew install python@3.13, then run scout with it",
                "any": "install Python 3.11 or newer",
            },
        ),
        Step(
            "Node.js 22+",
            check_node,
            None,
            "",
            {
                "darwin": "brew install node",
                "linux": "install Node.js 22+ (nodejs.org, or nvm)",
                "any": "install Node.js 22+",
            },
        ),
        Step(
            "pdftotext",
            check_pdftotext,
            hints={
                "darwin": "brew install poppler",
                "linux": "sudo apt install poppler-utils (Fedora: poppler-utils, Arch: poppler)",
                "any": "install poppler",
            },
            optional=True,
        ),
        Step(
            "Docker",
            check_docker,
            None,
            "",
            {
                "darwin": "",
                "linux": "install Docker Engine (docs.docker.com/engine/install) and add yourself to the docker group",
                "windows": "scout does not support Windows yet; use WSL2 with Docker",
            },
        ),
        Step(
            "Config files",
            check_config,
            apply_config,
            "write config, ports and fresh secrets under ~/.config",
        ),
        Step(
            "Web stack (SearXNG, Crawl4AI, Neko)",
            check_stack,
            apply_stack,
            "build Neko and start the three containers (about 3.5 GB of images the first time)",
            {"any": "get Docker working as its line above says, then rerun"},
            reapply=True,
            needs_user=docker_missing,
        ),
        Step(
            "Search engines (SearXNG)",
            check_engines,
            hints={
                "any": "http://127.0.0.1:8888/stats shows why; engines are set in "
                f"{SEARXNG_SETTINGS}, and restarting SearXNG clears the record"
            },
            optional=True,
            done_on_fresh_machine=True,
        ),
        Step(
            "MCP servers in Claude",
            check_mcp("claude"),
            apply_mcp("claude"),
            "register searxng, crawl4ai and neko-browser 1-3 in Claude (user scope)",
        ),
        Step(
            "MCP servers in Codex",
            check_mcp("codex"),
            apply_mcp("codex"),
            "register the same five in Codex",
            optional=True,
        ),
        Step(
            "Commands in ~/.local/bin",
            check_commands,
            apply_commands,
            "add scout, web-facts, condense-url and the log tools",
        ),
        Step(
            "Neko connection",
            check_connector,
            hints={
                "any": "if Neko answers above, restart its container when nobody is using it, "
                "since that closes the pages open there; if it still fails, the connector "
                "itself (bin/neko-mcp) needs a fix"
            },
            done_on_fresh_machine=True,
        ),
        Step(
            "Web rule in Claude",
            check_rule,
            apply_rule,
            "link the rule into ~/.claude/rules, so sessions and subagents load it whole",
        ),
        Step(
            "Codex web-researcher agent",
            check_codex_agent,
            apply_codex_agent,
            "add ~/.codex/agents/web-researcher.toml",
            optional=True,
        ),
        model_step(choice),
        Step(
            "One copy of the gate",
            check_duplicate_hooks,
            None,
            "",
            {"any": "see the README's 'Moving from a hand-wired gate'"},
            done_on_fresh_machine=True,
        ),
    ]


# ---- commands -------------------------------------------------------------------------------


def hint(step, platform_name, detail):
    if step.name == "Docker" and platform_name.startswith("darwin"):
        return mac_docker_hint()
    if step.name == "Docker" and detail == "Docker is not running":
        return (
            "start it (`sudo systemctl start docker`, or open Docker Desktop); "
            "if it is running, add yourself to the docker group"
        )
    return hint_for(step.hints, platform_name)


def setup(plan_only=False, platform_name=None, compare=None, model=None):
    platform_name = platform_name or detect_platform()
    print(
        f"scout setup for {platform_name}{' (plan only, nothing changes)' if plan_only else ''}\n"
    )
    if platform_name.startswith("windows"):
        sys.exit(
            "Windows is not supported yet. Run scout inside WSL2, with Docker Desktop's WSL backend."
        )
    other_machine = platform_name != detect_platform()
    model = model or (None if other_machine else choose_model(plan_only))
    if model and not plan_only:
        save_model(model)
    elif model:
        set_setting("answers", "model", json.dumps(model), plan_only)
    blocked = []
    for step in steps(model or answer_model.saved_choice()):
        # A plan for another machine shows every step as on a fresh one: this machine's state says nothing about it.
        done, detail = (
            (step.done_on_fresh_machine, "(fresh machine)")
            if other_machine
            else step.check()
        )
        if done and not (step.reapply and not plan_only):
            print(f"  ok    {step.name}: {detail}")
            continue
        user_only = not step.apply or (
            step.needs_user is not None and not other_machine and step.needs_user()
        )
        if plan_only or user_only:
            action = (
                f"you: {hint(step, platform_name, detail)}"
                if user_only
                else f"would {step.plan}"
            )
            print(f"  todo  {step.name}: {detail}\n        {action}")
            if not step.optional and user_only:
                blocked.append(step.name)
            continue
        try:
            result = step.apply()
        except RuntimeError as error:
            print(f"  FAIL  {step.name}: {error}")
            if step.optional:
                continue
            sys.exit(
                "\nSetup stopped here; fix this and rerun `scout setup` (finished steps are skipped)."
            )
        print(f"  done  {step.name}: {result}")
    if compare is not None:
        set_setting("compare", "enabled", str(compare).lower(), plan_only)
    print_compare_status()
    print_next_steps(blocked, plan_only)


def choose_model(plan_only):
    """Asks which model answers, when nobody has chosen and the default one is not there. None
    when there is nothing to ask or nobody to ask."""
    is_settled = (
        answer_model.saved_choice()
        or answer_model.local_problem(answer_model.DEFAULT_MODEL) is None
    )
    if plan_only or is_settled or not sys.stdin.isatty():
        return None
    print("Which model should answer web-facts questions and shrink long pages?\n")
    names = list(MODEL_CHOICES)
    for number, name in enumerate(names, start=1):
        print(f"  {number}. {name}: {MODEL_CHOICES[name]}")
    while True:
        answer = input("\nNumber (blank for 1): ").strip() or "1"
        if answer in {str(number) for number in range(1, len(names) + 1)}:
            print()
            return names[int(answer) - 1]


def save_model(model):
    """Before the steps run, since one of them pulls the chosen model."""
    if not CONFIG_FILE.exists():
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(CONFIG_FILES[CONFIG_FILE]())
    if config_problem(CONFIG_FILE):
        return  # the Config files step says what is wrong with it
    set_setting("answers", "model", json.dumps(model), plan_only=False)


def set_setting(section, key, value, plan_only):
    """Sets one line of config.toml and leaves the rest as the user wrote it. `value` is TOML."""
    setting = f"{key} = {value}"
    if plan_only or not CONFIG_FILE.exists():
        print(f"\n  would set [{section}] {setting}")
        return
    header = f"[{section}]"
    lines = CONFIG_FILE.read_text().splitlines()
    in_section = found = False
    for number, line in enumerate(lines):
        if line.strip().startswith("["):
            in_section = line.strip() == header
        elif in_section and line.split("=")[0].strip() == key:
            lines[number] = setting
            found = True
    if not found and header in lines:
        lines.insert(lines.index(header) + 1, setting)
    elif not found:
        lines += ["", header, setting]
    CONFIG_FILE.write_text("\n".join(lines) + "\n")


def logged_in():
    """Which native searches can run here: {"claude": bool, "codex": bool}."""
    claude_code, claude_output = run(["claude", "auth", "status"], timeout=30)
    codex_code, _ = run(["codex", "login", "status"], timeout=30)
    try:
        claude_ok = claude_code == 0 and json.loads(claude_output).get(
            "loggedIn", False
        )
    except ValueError:
        claude_ok = claude_code == 0
    return {"claude": claude_ok, "codex": codex_code == 0}


def print_compare_status():
    enabled = read_config().get("compare", {}).get("enabled", True)
    status = logged_in()
    ready = [name.capitalize() for name, ok in status.items() if ok]
    print()
    if not enabled:
        print(
            "Comparison is off ([compare] enabled = false). `scout setup --compare` turns it on."
        )
    elif not ready:
        print(
            "Comparison is on, but neither the claude nor the codex CLI is logged in, so web-facts runs your search alone."
        )
    else:
        missing = [name.capitalize() for name, ok in status.items() if not ok]
        print(
            COMPARE_COST
            + (f" Not logged in, so skipped: {', '.join(missing)}." if missing else "")
        )


def print_next_steps(blocked, plan_only):
    print()
    if blocked:
        print(
            f"Waiting on you: {', '.join(blocked)}. Do the 'you:' lines above, then rerun `scout setup`."
        )
    elif not plan_only:
        print(
            "Setup is done. Restart Claude Code (and Codex) so they load the MCP servers."
        )
        if shutil.which("codex"):
            print(
                "In Codex, run /hooks once and trust scout's hooks; Codex runs no plugin hook until you do."
            )
        print(viewer_line())
    names = ", ".join(site["name"] for site in catalog())
    print(
        f"\nSign in to sites in Neko (optional): `scout setup signin` opens the login pages for {names}."
    )
    print(f"Add your own sites: {ROOT / 'signin' / 'README.md'}")


def viewer_line():
    """Where to watch Neko and where its password is kept; never the password itself."""
    viewer = read_config().get("neko", {}).get("viewer_url", "http://localhost:8090")
    return f"Neko viewer: {viewer} (any name, admin password in {NEKO_ENV})"


def catalog():
    sites = []
    for path in (ROOT / "signin" / "catalog.toml", LOCAL_CATALOG):
        if not path.exists():
            continue
        try:
            listed = tomllib.loads(path.read_text()).get("site", [])
        except (OSError, ValueError) as error:
            print(f"skipping {path}: {error}", file=sys.stderr)
            continue
        sites += [{**site, "local": path == LOCAL_CATALOG} for site in listed]
    return sites


def signed_in_before():
    try:
        return tomllib.loads(SIGNIN_RECORD.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def pick_sites(sites, answer):
    """The catalog entries a comma-separated answer names, each by number or by name.

    A name the catalog lacks ends the program with exit 2.

    >>> sites = [{"name": "Google"}, {"name": "GitHub"}, {"name": "Booking.com"}]
    >>> [s["name"] for s in pick_sites(sites, "github, 3")]
    ['GitHub', 'Booking.com']
    """
    by_choice = {}
    for number, site in enumerate(sites, start=1):
        by_choice[str(number)] = by_choice[site["name"].lower()] = site
    picked = []
    for choice in [part.strip().lower() for part in answer.split(",") if part.strip()]:
        if choice not in by_choice:
            print(
                f"scout: unknown site: {choice} (`scout setup signin` lists them)",
                file=sys.stderr,
            )
            sys.exit(2)
        if by_choice[choice] not in picked:
            picked.append(by_choice[choice])
    return picked


def open_in_neko(url):
    request = urllib.request.Request(
        # The whole address is DevTools' query string, so a bare & or # would cut it short.
        f"http://127.0.0.1:9222/json/new?{urllib.parse.quote(url, safe='')}",
        method="PUT",
    )
    with urllib.request.urlopen(request, timeout=10):
        pass


def signin(sites_wanted=None, plan_only=False):
    sites = catalog()
    # Before the list is printed, so a mistyped name gets its one line alone.
    picked = pick_sites(sites, sites_wanted or "")
    before = signed_in_before()
    print(
        "Sites you can sign in to in Neko, so agents can read pages behind a login:\n"
    )
    for number, site in enumerate(sites, start=1):
        opened = before.get(site["name"], {}).get("opened")
        mark = f" (opened {opened})" if opened else ""
        print(
            f"  {number:>2}. {site['name']}{' [yours]' if site['local'] else ''}{mark}: {site['why']}"
        )
    print(f"\nAdd a site to this list: {ROOT / 'signin' / 'README.md'}")
    if sites_wanted is None and sys.stdin.isatty():  # else an agent passes --sites
        answer = input(
            "\nWhich sites? Numbers or names, comma-separated (blank for none): "
        )
        picked = pick_sites(sites, answer)
    if not picked:
        return
    viewer = read_config().get("neko", {}).get("viewer_url", "http://localhost:8090")
    if plan_only:
        print(
            f"\nwould open in Neko: {', '.join(site['login'] for site in picked)}, then the viewer at {viewer}"
        )
        return
    if not answers(URLS["cdp"]):
        sys.exit("Neko is not running; run `scout setup` first.")
    for site in picked:
        open_in_neko(site["login"])
        before[site["name"]] = {"opened": date.today().isoformat()}
    SIGNIN_RECORD.write_text(
        "".join(
            f"[{json.dumps(name)}]\nopened = {json.dumps(entry['opened'])}\n\n"
            for name, entry in before.items()
        )
    )
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    if shutil.which(opener):
        subprocess.Popen(
            [opener, viewer], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    print(
        f"\nOpened {len(picked)} login page(s) in Neko, one tab each. Sign in at {viewer}"
    )
    print(
        f"(any name, and the admin password in {NEKO_ENV}). Close each tab when you are done."
    )


def doctor():
    platform_name = detect_platform()
    print(f"scout doctor on {platform_name}\n")
    failures = 0
    for step in steps(answer_model.saved_choice()):
        done, detail = step.check()
        if done:
            print(f"  ok    {step.name}: {detail}")
            continue
        failures += not step.optional
        fix = "run `scout setup`" if step.apply else hint(step, platform_name, detail)
        print(
            f"  {'warn' if step.optional else 'FAIL'}  {step.name}: {detail}\n        fix: {fix}"
        )
    print(f"\n{viewer_line()}")
    if not LOCAL_CATALOG.exists():
        print(
            f"Your own sign-in sites: none yet. Add them as described in {ROOT / 'signin' / 'README.md'}"
        )
    print_compare_status()
    sys.exit(1 if failures else 0)


def parse_arguments(argv):
    """The command line as a namespace. Anything unknown ends the program before it acts.

    >>> parse_arguments(["setup", "--plan", "--no-compare"]).compare
    False
    """
    parser = argparse.ArgumentParser(
        prog="scout",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    setup_parser = commands.add_parser("setup", allow_abbrev=False)
    setup_parser.add_argument("--plan", action="store_true", help="change nothing")
    setup_parser.add_argument("--platform", choices=PLATFORMS, help="with --plan")
    setup_parser.add_argument("--compare", action=argparse.BooleanOptionalAction)
    setup_parser.add_argument("--model", choices=MODEL_CHOICES)
    signin_parser = setup_parser.add_subparsers(dest="what").add_parser(
        "signin", allow_abbrev=False
    )
    signin_parser.add_argument("--sites", metavar="NAME,NAME")
    # SUPPRESS keeps a --plan given before `signin`.
    signin_parser.add_argument("--plan", action="store_true", default=argparse.SUPPRESS)
    commands.add_parser("doctor", allow_abbrev=False)
    arguments = parser.parse_args(argv)
    if arguments.command == "setup":
        other_machine = arguments.platform not in (None, detect_platform())
        if other_machine and not arguments.plan:
            setup_parser.error(
                "--platform only works with --plan: setup installs for the machine it runs on"
            )
        if arguments.what == "signin" and (
            arguments.platform or arguments.compare is not None or arguments.model
        ):
            setup_parser.error(
                "--platform, --compare and --model do not go with signin"
            )
    return arguments


def main(argv=None):
    arguments = parse_arguments(argv)
    if arguments.command == "doctor":
        doctor()
    elif arguments.what == "signin":
        signin(arguments.sites, arguments.plan)
    else:
        setup(arguments.plan, arguments.platform, arguments.compare, arguments.model)


if __name__ == "__main__":
    main()
