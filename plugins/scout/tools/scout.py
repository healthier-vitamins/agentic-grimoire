"""Set up, check and sign in to scout's local web stack.

Usage:
  scout setup [--plan] [--platform NAME] [--no-compare | --compare]
  scout setup signin [--sites NAME,NAME] [--plan]
  scout doctor

`setup` runs every step below in order and skips the ones already done, so running it again
is safe. `--plan` prints what it would do and changes nothing. `--platform` (with --plan)
shows the plan for another machine: linux-amd64, linux-arm64, darwin-arm64 or darwin-amd64.
`doctor` runs only the checks and prints how to fix each failure.

Scout never edits a file you made: config files are written only when missing, and the
commands it adds go in ~/.local/bin.
"""

import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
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
LOCAL_MODEL = "gemma4:12b"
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
    "searxng": "http://127.0.0.1:8888/search?q=scout&format=json",
    "crawl4ai": "http://127.0.0.1:11235/health",
    "cdp": "http://127.0.0.1:9222/json/version",
    "viewer": "http://127.0.0.1:8090/",
    "ollama": "http://127.0.0.1:11434/api/tags",
}
NEKO_MCP = [
    "npx",
    "-y",
    "patchright-mcp@latest",
    "--cdp-endpoint",
    "http://127.0.0.1:9222",
    "--snapshot-mode",
    "none",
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
            "mcp-searxng",
        ],
        [
            "searxng",
            "--env",
            "SEARXNG_URL=http://localhost:8888",
            "--",
            "npx",
            "-y",
            "mcp-searxng",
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
            "mcp-remote",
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
    except (OSError, tomllib.TOMLDecodeError):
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
        return (
            True,
            f"Python {platform.python_version()} at {PYTHON_RECORD.read_text().strip()}",
        )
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
        'viewer_url = "http://localhost:8090"\n'
    ),
    STACK_ENV: lambda: (
        "# Read by stack/compose.yaml. Change a port only if it clashes; the tools expect these.\n"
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


def check_config():
    missing = [str(path) for path in CONFIG_FILES if not path.exists()]
    return (not missing), (
        "all present" if not missing else f"missing: {', '.join(missing)}"
    )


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


def apply_stack():
    # Pull Neko's base by name first, so the daily update check finds it tagged locally.
    neko_base = stack_setting(
        "SCOUT_NEKO_BASE", "ghcr.io/m1k1o/neko/google-chrome:latest"
    )
    code, output = run(["docker", "pull", "-q", neko_base], timeout=1800)
    if code == 0:
        code, output = run(compose("up", "-d", "--build"), timeout=1800)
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
            return "running with the current config"
        time.sleep(3)
    raise RuntimeError(
        f"the stack started but is {detail} after {STACK_TIMEOUT_SECONDS}s; see `{' '.join(compose('logs'))}`"
    )


def check_ollama():
    try:
        with urllib.request.urlopen(URLS["ollama"], timeout=3) as response:
            models = [model["name"] for model in json.load(response).get("models", [])]
    except (OSError, ValueError):
        return (
            False,
            "Ollama is not running (web-facts answers and condense-url need it)",
        )
    if LOCAL_MODEL in models:
        return True, f"{LOCAL_MODEL} ready"
    return False, f"{LOCAL_MODEL} not pulled"


def ollama_missing():
    return not answers(URLS["ollama"], timeout=3)


def apply_ollama():
    code, output = run(["ollama", "pull", LOCAL_MODEL], timeout=3600)
    if code != 0:
        raise RuntimeError(output[-500:])
    return f"pulled {LOCAL_MODEL}"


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
        return (not missing), detail

    return check


def apply_mcp(cli):
    def apply():
        present = registered_mcp(cli)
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
                raise RuntimeError(f"{cli} mcp add {name} failed: {output[-300:]}")
            added.append(name)
        return f"added {', '.join(added)}"

    return apply


def command_wrapper(name):
    """The ~/.local/bin script for one command: it runs the plugin copy the last session used."""
    return f'#!/bin/sh\n# Added by scout setup; runs scout\'s {name}.\nexec "{CURRENT_LINK}/bin/{name}" "$@"\n'


def check_commands():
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
        if path.exists() and "scout" not in path.read_text(errors="replace"):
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


def steps():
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
        Step(
            f"Local model ({LOCAL_MODEL})",
            check_ollama,
            apply_ollama,
            f"pull {LOCAL_MODEL} into Ollama (about 8 GB)",
            {
                "darwin": "install Ollama (brew install ollama, then `ollama serve`, or the app from ollama.com)",
                "linux": "install Ollama: curl -fsSL https://ollama.com/install.sh | sh",
            },
            optional=True,
            needs_user=ollama_missing,
        ),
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


def hint(step, platform_name):
    if step.name == "Docker" and platform_name.startswith("darwin"):
        return mac_docker_hint()
    return hint_for(step.hints, platform_name)


def setup(arguments):
    plan_only = "--plan" in arguments
    platform_name = (
        arguments[arguments.index("--platform") + 1]
        if "--platform" in arguments
        else detect_platform()
    )
    if platform_name != detect_platform() and not plan_only:
        sys.exit(
            "--platform only works with --plan: setup installs for the machine it runs on."
        )
    print(
        f"scout setup for {platform_name}{' (plan only, nothing changes)' if plan_only else ''}\n"
    )
    if platform_name.startswith("windows"):
        sys.exit(
            "Windows is not supported yet. Run scout inside WSL2, with Docker Desktop's WSL backend."
        )
    other_machine = platform_name != detect_platform()
    blocked = []
    for step in steps():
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
                f"you: {hint(step, platform_name)}"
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
    if "--no-compare" in arguments or "--compare" in arguments:
        set_compare("--compare" in arguments, plan_only)
    print_compare_status()
    print_next_steps(blocked, plan_only)


def set_compare(enabled, plan_only):
    if plan_only or not CONFIG_FILE.exists():
        print(f"\n  would set [compare] enabled = {str(enabled).lower()}")
        return
    setting = f"enabled = {str(enabled).lower()}"
    lines = CONFIG_FILE.read_text().splitlines()
    in_compare = found = False
    for number, line in enumerate(lines):
        if line.strip().startswith("["):
            in_compare = line.strip() == "[compare]"
        elif in_compare and line.split("=")[0].strip() == "enabled":
            lines[number] = setting
            found = True
    if not found and "[compare]" in lines:
        lines.insert(lines.index("[compare]") + 1, setting)
    elif not found:
        lines += ["", "[compare]", setting]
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
        if path.exists():
            sites += [
                {**site, "local": path == LOCAL_CATALOG}
                for site in tomllib.loads(path.read_text()).get("site", [])
            ]
    return sites


def signed_in_before():
    try:
        return tomllib.loads(SIGNIN_RECORD.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def pick_sites(sites, arguments):
    """The catalog entries the user picked, by --sites or by answering the prompt.

    >>> sites = [{"name": "Google"}, {"name": "GitHub"}, {"name": "Booking.com"}]
    >>> [s["name"] for s in pick_sites(sites, ["--sites", "github,booking.com"])]
    ['GitHub', 'Booking.com']
    """
    if "--sites" in arguments:
        wanted = arguments[arguments.index("--sites") + 1].lower().split(",")
    elif not sys.stdin.isatty():
        return []  # listed only; an agent asks the user, then passes --sites
    else:
        answer = input(
            "\nWhich sites? Numbers or names, comma-separated (blank for none): "
        )
        wanted = [part.strip().lower() for part in answer.split(",") if part.strip()]
    picked = []
    for choice in wanted:
        for number, site in enumerate(sites, start=1):
            if choice in {str(number), site["name"].lower()} and site not in picked:
                picked.append(site)
    return picked


def open_in_neko(url):
    request = urllib.request.Request(
        # The whole address is DevTools' query string, so a bare & or # would cut it short.
        f"http://127.0.0.1:9222/json/new?{urllib.parse.quote(url, safe='')}",
        method="PUT",
    )
    with urllib.request.urlopen(request, timeout=10):
        pass


def signin(arguments):
    sites = catalog()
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
    picked = pick_sites(sites, arguments)
    if not picked:
        return
    viewer = read_config().get("neko", {}).get("viewer_url", "http://localhost:8090")
    if "--plan" in arguments:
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
    for step in steps():
        done, detail = step.check()
        if done:
            print(f"  ok    {step.name}: {detail}")
            continue
        failures += not step.optional
        fix = "run `scout setup`" if step.apply else hint(step, platform_name)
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


def main():
    arguments = sys.argv[1:]
    if arguments[:2] == ["setup", "signin"]:
        signin(arguments[2:])
    elif arguments[:1] == ["setup"]:
        setup(arguments[1:])
    elif arguments[:1] == ["doctor"]:
        doctor()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
