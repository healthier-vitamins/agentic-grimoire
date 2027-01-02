#!/usr/bin/env python3
"""Web gate: keep every web call from this machine at one person's pace, reuse fresh
copies of pages, and rest any site that starts blocking.

Scout's hooks (hooks/hooks.json, hooks/codex-hooks.json) run it twice per web call:
  PreToolUse (synchronous)         -> before_call: refuse the call (site resting, cache
                                      hit, too busy) or wait for its turn, then let it go.
  PostToolUse / PostToolUseFailure -> after_call: free the call's slot, rest the site if
                                      it answered with a block page, cache a good result.

Patterns: Interceptor (hooks wrap each tool call); a rate limiter by virtual scheduling
(each bucket stores the earliest start of its next call, as in GCRA); a Circuit Breaker
per site; Cache-Aside with per-site lifetimes from ~/.config/web-gate/policy.toml.
State is one JSON file under a file lock, so every session and subagent shares one pace:
they all leave through the same IP. Any error lets the call through (fail open).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import time
import tomllib
import traceback
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

__all__ = ["after_call", "before_call", "describe_call", "main", "ttl_days_for"]

STATE_FILE = Path.home() / ".cache" / "web-gate" / "state.json"
CACHE_DIR = Path.home() / ".cache" / "web-cache"
POLICY_FILE = Path.home() / ".config" / "web-gate" / "policy.toml"
SCOUT_CONFIG = Path.home() / ".config" / "scout" / "config.toml"


def _scout_setting(section, key, default):
    """One value from ~/.config/scout/config.toml, which `scout setup` writes.

    >>> _scout_setting("no-such-section", "viewer_url", "http://localhost:8090")
    'http://localhost:8090'
    """
    try:
        return (
            tomllib.loads(SCOUT_CONFIG.read_text()).get(section, {}).get(key, default)
        )
    except (OSError, tomllib.TOMLDecodeError):
        return default


# Codex sessions log apart from Claude ones; codex-hooks.json sets SCOUT_HOST=codex.
LOG_DIR = (
    Path.home()
    / (".codex" if os.environ.get("SCOUT_HOST") == "codex" else ".claude")
    / "web-logs"
)
NEKO_SITES_FILE = Path.home() / ".config" / "web-gate" / "neko-sites.txt"
# A site the gate listed itself gets another try after this long: one wrong or old challenge must
# not block it for good, and a site that still shows one is listed again on that try.
LEARNED_SITE_DAYS = 14
LEARNED_ON = re.compile(r"# learned (\d{4}-\d\d-\d\d)")

# The pace of one person with a few tabs open, the same in every session: several sites may load at
# once, but each site sees one page at a time.
# Google showed a captcha after some 32 searches in 15 minutes (2027-01-02); this allows about 11.
SEARCH_GAP_SECONDS = (20.0, 45.0)
SEARCH_IN_FLIGHT = 1
SEARCH_BURST = 4
SEARCH_REFILL_SECONDS = 120.0  # over MAX_WAIT_SECONDS: agents get a retry time
SITE_GAP_SECONDS = (6.0, 14.0)
SITE_IN_FLIGHT = 1
ALL_READS_GAP_SECONDS = (2.0, 2.0)
ALL_READS_IN_FLIGHT = 4
MAX_WAIT_SECONDS = 60
STALE_SLOT_SECONDS = 150  # longer than web-facts' slowest page read in Neko

COOLDOWN_FIRST_MINUTES = 15
COOLDOWN_MAX_MINUTES = 240
CALM_DAY_SECONDS = (
    86400  # a site that stayed calm this long starts again at the first cooldown
)

CACHE_MAX_BYTES = 500 * 1024 * 1024
MIN_CACHEABLE_CHARS = 200
BLOCK_PAGE_MAX_CHARS = (
    3000  # real block pages are short; long pages that mention "429" are not
)

# A block is told by the status a tool reports or by the wording of a challenge page. A
# 429 or 403 inside content is as often a price or an id, and "hCaptcha" is any page that
# names one.
# shortcut: a short answer that quotes this wording still counts, since a shell command
# reports no status of its own; read a response field once the hooks give one for every tool.
#
# Anti-bot defences, as opposed to a plain rate limit: a site that shows one to an
# automated reader joins the Neko-only list, where the user can solve it.
BOT_CHALLENGE = re.compile(
    r"verify(ing)? (that )?you are (a )?human|are you a (human|robot)|prove your humanity"
    r"|just a moment\.\.\.|attention required!|sorry, you have been blocked"
    # "Structural" is Crawl4AI's guess about an empty page, which it also says of any PDF.
    r"|request unsuccessful|blocked by anti-bot(?! protection: structural)"
    r"|(verifying|checking) your browser|unusual traffic from your computer"
    r"|press (&|and) hold to confirm|please (complete|solve) (the|this) "
    r"(security check|captcha)"
    # Markers from a challenge page's source.
    r"|cf[-_]chl|captcha-delivery\.com|px-captcha|_incapsula_resource|incapsula incident",
    re.IGNORECASE,
)
BLOCK_SIGNAL = re.compile(
    BOT_CHALLENGE.pattern + r"|too many requests|access denied|403 forbidden"
    r"|\b(HTTP(/[\d.]+)?|error)[\"':\s(]*(403|429)\b"
    r'|"status(_code)?": (403|429)\b'  # Crawl4AI's crawl
    r'|"code": (403|429), "codeText"'  # WebFetch's answer
    r"|you are being rate limited",  # Cloudflare 1015: a rate limit, not a challenge
    re.IGNORECASE,
)
# The status alone on the last line, as `curl -w '%{http_code}'` prints it.
PRINTED_STATUS = re.compile(
    r"(?<![^\n])[ \t]*(403|429)([ \t]+[\w.+-]+/[\w.+-]+(;[^\n]*)?)?\s*\Z"
)
ASKS_FOR_STATUS = re.compile(r"%\{(http|response)_code\}")
# Crawl4AI's 403 for one of its own switched-off features: no site was asked.
CRAWL4AI_SWITCHED_OFF = re.compile(r"\bCRAWL4AI_[A-Z_]+_ENABLED=true\b")
# Neko page text is shaped by the agent's own script, which may print words like
# "CAPTCHA=false", so only whole challenge phrases count there.
CHALLENGE_PHRASE = re.compile(
    r"verify you are human|are you a robot|prove your humanity|just a moment\.\.\."
    r"|attention required|request unsuccessful|access denied|press (&|and) hold"
    r"|unusual traffic from your computer",
    re.IGNORECASE,
)
NAVIGATE_TOOL = "mcp__neko-browser__browser_navigate"
RUN_CODE_TOOL = "mcp__neko-browser__browser_run_code"
WARDEN_SCRIPT = Path(__file__).with_name("neko_warden.mjs")
WARDEN_DIR = STATE_FILE.parent / "wardens"
WARDEN_START_SECONDS = 5
WARDEN_NOTE_END = "\n<<end of note>>\n"  # neko_warden.mjs writes the same
# Playwright's page.goto gives up after 30 s, so a held page load waits less than that.
GOTO_MAX_WAIT_SECONDS = 25
# Prepended to an allowed script: it tells the warden (listening on PORT) the tab's id, and makes
# page.goto ask for its turn before it sends anything. A load held in Chrome would also hold up
# every other driver's tab, since each patchright client waits on requests from all tabs.
OWN_TAB_PREAMBLE = (
    "const webGateCdp = await page.context().newCDPSession(page);"
    " const { targetInfo: webGateTab } = await webGateCdp.send('Target.getTargetInfo');"
    " await webGateCdp.detach();"
    " await page.request.post('http://127.0.0.1:PORT/own', { data: webGateTab.targetId });"
    " const webGateGoto = page.goto;"
    " page.goto = async (url, options) => {"
    " await page.request.post('http://127.0.0.1:PORT/admit', { data: String(url), timeout: 0 });"
    " return webGateGoto.call(page, url, options); };"
)
# Ways a run_code script could reach the web without the browser (see script_trick).
SCRIPT_TRICKS = [
    (
        re.compile(
            r"constructor\s*\.\s*constructor|(?<![\w.$])(process|require|import)\s*[.(]"
            r"|child_process"
        ),
        "leaves the browser to run code on this computer",
    ),
    (
        re.compile(r"newCDPSession|request\s*\.\s*newContext|\bnew\s+WebSocket\b"),
        "opens its own connection to the browser or the web",
    ),
    (
        re.compile(r"\.\s*(pages|contexts|browser|newPage)\s*\(\s*\)"),
        "drives a tab other than its own page, which the gate does not hold",
    ),
]
# page.request and context.request fetch pages on their own, under any name. A
# `.request(` call is a route's or a response's own request and stays allowed.
# shortcut: reads the script as text to catch mistakes, so a computed name
# (page['req' + 'uest']) passes and any property named `request` is refused; parse the
# script if either happens.
PAGE_REQUEST = re.compile(
    r"(?:[\w)\]](?:\n\s*)?\??\.\s*request\b(?!\s*\()"  # page.request
    r"|\[\s*['\"`]request['\"`]\s*\]"  # page['request']
    r"|\{[^{}]*\brequest\b[^{}]*\}\s*=(?![=>]))"  # const { request: client } = page
    r"(?:\s*\??\.\s*(?:get|post|put|patch|delete|head|fetch)\s*\(\s*"
    r"(?:['\"`](?P<url>[^'\"`]*))?)?"  # a direct call to a local address is allowed
)
NEKO_TOOLS = {
    "mcp__neko-browser__browser_navigate",
    "mcp__neko-browser__browser_evaluate",
    "mcp__neko-browser__browser_run_code",
}
# Parallel agents each drive their own Neko connection (neko-browser-2, -3): one
# connection has one current tab, so agents sharing it act in each other's tabs.
# Codex names the servers with underscores (mcp__neko_browser_2__); both map to the first.
NEKO_EXTRA_SERVER = re.compile(r"^mcp__neko[-_]browser(?:[-_]\d)?__")
# A Google results page is a search, whichever tool loads it.
GOOGLE_SEARCH = re.compile(
    r"^https?://(www\.|scholar\.)?google\.[a-z.]+/(search|scholar)\?", re.IGNORECASE
)
# Google's own challenge page; its tab title is only the address that was asked for.
GOOGLE_CHALLENGE_URL = re.compile(
    r"^https?://([a-z0-9-]+\.)*google\.[a-z.]+/sorry/", re.IGNORECASE
)
NEKO_CDP_ADDRESS = ("127.0.0.1", 9222)
GOOGLE_RETRY_SECONDS = 15 * 60  # after a failed Google load, SearXNG may stand in
WAITING_CHALLENGE_SECONDS = 86400
NEKO_VIEWER_URL = os.environ.get("SCOUT_NEKO_VIEWER") or _scout_setting(
    "neko", "viewer_url", "http://localhost:8090"
)
NEKO_HELPERS = Path(__file__).resolve().parent.parent / "neko"
CHECKBOX_HELPER = str(NEKO_HELPERS / "click-checkbox.js")
SLIDER_HELPER = str(NEKO_HELPERS / "drag-slider.js")
CAPTCHA_HELPER_MARKER = "captcha-helper"
CAPTCHA_TRIES_PER_SITE = 2  # a day: failed tries count against the user's accounts
# Filled from the hook event in main, so every log line names its session.
HOOK_EVENT = {}
NEKO_CURRENT_TAB = re.compile(
    r"^- \d+: \(current\) \[(?P<title>.*)\]\((?P<url>https?://[^)\s]+)\)$",
    re.MULTILINE,
)
NEKO_RESULT_SECTION = re.compile(
    r"^### Result\n(.*?)(?=^### |\Z)", re.MULTILINE | re.DOTALL
)
# curl, wget or condense-url where a command starts: a new line, after ; & | ( or a loop
# word, behind a wrapper such as `timeout 20`, or by its full path.
# Each part stays on its line and reads one way only: a second way makes a long command
# take seconds, or forever, to reject.
# shortcut: a pattern, not a shell parser, to catch mistakes: `bash -c 'curl ...'` and
# unlisted wrappers pass, and a heredoc's lines are read as commands; parse the command
# if either matters.
FETCH_COMMAND = re.compile(
    r"(?:^|[;&|(`]|[{!]\s|\b(?:do|then|else|if|elif|while|until)\s)[ \t]*"
    r"(?:(?:\w+=[^\s;&|]*"
    r"|(?:sudo|env|time|timeout|xargs|nohup|nice)"
    # The wrapper's own options. A word after one is its value, unless it is a command.
    r"(?:[ \t]+(?:\d[^\s;&|]*|\{\}|-[^\s;&|]+(?:[ \t]+"
    r"(?!(?:curl|wget|condense-url|sudo|env|time|timeout|xargs|nohup|nice)\b)"
    r"[A-Za-z_]\w*)?))*"
    r")[ \t]+)*"
    r"(?:[^\s;&|(`]*/)?(?:curl|wget|condense-url)(?![\w./-])",
    re.MULTILINE,
)
# Text the shell does not run as written: an escaped character, a quoted string, a comment.
SHELL_TEXT = re.compile(
    r"""\\.|'[^']*'|"(?:\\.|\$\([^()]*\)|\$(?!\([^(])|[^"\\$])*"|(?<![^\s;&|()])#[^\n]*""",
    re.DOTALL,
)
SUBSTITUTION = re.compile(r"\$\([^()]*\)|`[^`]*`")  # runs even inside double quotes
# An address stops at a shell variable, whose value is unknown: https://example.com$path
URL_IN_COMMAND = re.compile(r"https?://[^\s'\"<>|;)$]+")
LOCAL_SEARXNG_SEARCH = re.compile(r"(localhost|127\.0\.0\.1):8888/search\b")
PRIVATE_HOST = re.compile(
    r"^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\."
    r"|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.|::1$)|\.(local|internal|lan)$"
)
SECOND_LEVEL_LABELS = {"co", "com", "net", "org", "gov", "edu", "ac"}  # example.co.uk
TRACKING_PARAM = re.compile(r"^(utm_|fbclid$|gclid$)")
LIVE_COPY_HINT = (
    'If the user needs it live (prices, news), call mcp__crawl4ai__md with c: "live".'
)
# Crawl4AI `c` values that allow a cached copy; any other value asks for a live fetch.
CRAWL4AI_CACHEABLE_C = {None, "0", "1"}

_clock = time.time
_pause = time.sleep


@dataclass(frozen=True)
class WebCall:
    kind: str  # "search" or "read"
    sites: tuple[str, ...]  # sites the call reaches, e.g. ("example.com",)
    url: str | None  # the page read, which sets its cache lifetime
    label: str  # what to call it in messages: the URL or the search
    cache_key: str | None  # None: never served from or stored in the cache
    watched: bool = False  # Neko: the user can step in, so challenges go to them
    malformed: bool = (
        False  # the address in `url` names no site, so nothing can pace it
    )
    prints_status: bool = False


@dataclass(frozen=True)
class Refusal:
    decision: (
        str  # "malformed", "google_first", "resting", "cached", "neko_only", or "busy"
    )
    message: str


@dataclass(frozen=True)
class BucketRule:
    gap_seconds: tuple[float, float]
    max_in_flight: int


def main():
    if sys.argv[1:2] in (["admit"], ["loaded"]):
        warden_command(sys.argv[1:])
        return
    event = json.load(sys.stdin)
    HOOK_EVENT.update(
        session_id=event.get("session_id"),
        tool_use_id=event.get("tool_use_id"),
        agent_id=event.get("agent_id"),  # set only inside a subagent
    )
    tool_name = NEKO_EXTRA_SERVER.sub("mcp__neko-browser__", event.get("tool_name", ""))
    hook_event = event.get("hook_event_name")
    # Codex has no PostToolUseFailure event; it reports the error in PostToolUse.
    failed = hook_event == "PostToolUseFailure" or bool(event.get("error"))
    tool_input = event.get("tool_input") or {}
    call = describe_call(tool_name, tool_input)
    tool_use_id = event.get("tool_use_id") or ""
    if hook_event == "PreToolUse":
        if tool_name == RUN_CODE_TOOL:
            print(json.dumps(before_run_code(tool_input, tool_use_id)))
            return
        refusal_message = before_call(call, tool_use_id) if call else None
        if refusal_message:
            print(json.dumps(_deny(refusal_message)))
        return
    result_text = _result_text(event, failed)
    if call:
        after_call(call, tool_use_id, result_text, failed)
    messages = []
    if tool_name == RUN_CODE_TOOL:
        messages += stop_warden(tool_use_id)
    if tool_name in NEKO_TOOLS and not failed:
        messages.append(neko_handover(result_text, tool_input, tool_use_id))
    messages = [message for message in messages if message]
    if messages:
        print(json.dumps(_add_context("\n\n".join(messages), hook_event)))


# --- page loads inside a browser_run_code script ----------------------------------
#
# The hook sees one run_code call, not the pages its script opens. So while the script
# runs, neko_warden.mjs holds each top-level page load in the script's tabs over CDP and
# asks this file (`admit`, then `loaded`) about it, as if it were its own
# browser_navigate. It runs in its own process, so the script cannot switch it off. It
# cannot see a page the script downloads outside the browser, or a tab the script did
# not open, so before_run_code refuses scripts that reach for either.


def before_run_code(tool_input, tool_use_id):
    """The PreToolUse answer for a run_code script: deny it, or arm the warden and allow it.

    The allowed script first tells the warden which tab it drives (OWN_TAB_PREAMBLE).
    When the warden fails to start, the answer is empty: the usual permission check runs.
    """
    code = tool_input.get("code", "")
    trick = script_trick(code)
    if trick:
        _write_log(
            {
                "event": "Gate",
                "tool_use_id": tool_use_id,
                "kind": "script",
                "decision": "refused_script",
                "reason": trick,
            }
        )
        return _deny(
            f"This browser_run_code script {trick}, so the web gate cannot see the "
            f"pages it gets. Open pages with page.goto (or browser_navigate) instead: "
            f"the gate paces and checks each one. page.request may only reach local "
            f"addresses such as http://127.0.0.1."
        )
    port = _start_warden(tool_use_id)
    _write_log(
        {
            "event": "Warden",
            "tool_use_id": tool_use_id,
            "stage": "started",
            "armed": port is not None,
        }
    )
    if port is None:
        return {}
    preamble = OWN_TAB_PREAMBLE.replace("PORT", str(port))
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": "The web gate paces and checks every page "
            "this script opens.",
            "updatedInput": {
                **tool_input,
                "code": f"async (page) => {{ {preamble} try {{ return await ({code})(page); }}"
                " finally { page.goto = webGateGoto; } }",
            },
        }
    }


def script_trick(code):
    """How a run_code script gets pages around the gate, or None when it does not.

    >>> script_trick("async (page) => { await page.goto('https://example.com'); }")
    >>> script_trick("async (page) => page.request.get('http://127.0.0.1:8771/q.json')")
    >>> script_trick("async (page) => page.request.get('https://example.com')")
    'downloads https://example.com outside the browser'
    >>> script_trick("async (page) => page.constructor.constructor('return process')()")
    'leaves the browser to run code on this computer'
    """
    for pattern, trick in SCRIPT_TRICKS:
        if pattern.search(code):
            return trick
    # The slider helper fetches its puzzle images this way; its runs count as captcha tries.
    if CAPTCHA_HELPER_MARKER in code:
        return None
    for match in PAGE_REQUEST.finditer(code):
        target = match.group("url")
        if not (target and _is_private(target)):
            return f"downloads {target or 'a page'} outside the browser"
    return None


def warden_command(arguments):
    """`admit URL TICKET SESSION` or `loaded URL TICKET SESSION TITLE` (page text on stdin).

    Prints the answer as JSON for neko_warden.mjs: {"refusal": ...} or {"handover": ...}.
    """
    command, url, ticket, session_id = arguments[:4]
    HOOK_EVENT.update(session_id=session_id, tool_use_id=ticket)
    if command == "admit":
        print(json.dumps({"refusal": admit_page_load(url, ticket)}))
    else:
        title = arguments[4] if len(arguments) > 4 else ""
        print(
            json.dumps({"handover": page_loaded(url, title, sys.stdin.read(), ticket)})
        )


def admit_page_load(url, ticket):
    """Pace a page load inside a run_code script like a browser_navigate to the same URL.

    Returns the refusal message, or None once the load may go.
    """
    call = describe_call(NAVIGATE_TOOL, {"url": url})
    if call is None:
        return None
    refusal = before_call(call, ticket, max_wait=GOTO_MAX_WAIT_SECONDS)
    # A tab loads one page at a time, so the site gap alone paces it. Redirects and
    # aborted loads never report back, so holding the slot until `loaded` would leak it.
    with _locked_state() as state:
        state["in_flight"].pop(ticket, None)
    return refusal


def page_loaded(url, title, page_text, ticket):
    """Free the load's slot and run the captcha flow on what it showed."""
    call = describe_call(NAVIGATE_TOOL, {"url": url})
    if call is None:
        return None
    after_call(call, ticket, "", failed=False)
    return challenge_handover(url, title, page_text, None, ticket)


def _start_warden(tool_use_id):
    """Start neko_warden.mjs for this run_code call; its port once it listens, else None."""
    WARDEN_DIR.mkdir(parents=True, exist_ok=True)
    ready = WARDEN_DIR / f"{tool_use_id}.ready"
    with (WARDEN_DIR / f"{tool_use_id}.err").open("w") as errors:
        warden = subprocess.Popen(
            [
                "node",
                str(WARDEN_SCRIPT),
                tool_use_id,
                HOOK_EVENT.get("session_id") or "",
                str(WARDEN_DIR),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            start_new_session=True,
        )
    (WARDEN_DIR / f"{tool_use_id}.pid").write_text(str(warden.pid))
    give_up_at = time.monotonic() + WARDEN_START_SECONDS
    while not (ready.exists() and ready.read_text()):
        if warden.poll() is not None or time.monotonic() > give_up_at:
            return None
        time.sleep(0.05)
    return int(ready.read_text())


def stop_warden(tool_use_id):
    """Stop this call's warden; the messages it left (refusals, challenges)."""
    pid_file = WARDEN_DIR / f"{tool_use_id}.pid"
    if not pid_file.exists():
        return []
    with contextlib.suppress(ProcessLookupError, ValueError):
        os.kill(int(pid_file.read_text()), signal.SIGTERM)
    notes = WARDEN_DIR / f"{tool_use_id}.notes"
    messages = notes.read_text().split(WARDEN_NOTE_END) if notes.exists() else []
    for suffix in (".pid", ".ready", ".notes", ".err"):
        (WARDEN_DIR / f"{tool_use_id}{suffix}").unlink(missing_ok=True)
    with _locked_state() as state:
        for ticket in [
            t for t in state["in_flight"] if t.startswith(f"{tool_use_id}#")
        ]:
            state["in_flight"].pop(ticket)
    _write_log({"event": "Warden", "tool_use_id": tool_use_id, "stage": "stopped"})
    return [message.strip() for message in messages if message.strip()]


def neko_handover(result_text, tool_input, tool_use_id=""):
    """The message for a challenge in Neko, or None when there is none.

    A checkbox or slider challenge gets a helper first (CAPTCHA_TRIES_PER_SITE tries a
    day); anything else, or a challenge still there after those tries, goes to the
    user. The user may be away, so a challenge never stops the task: its tab waits for
    them, they get one desktop notification per site, and the agent carries on
    elsewhere. A later Neko read of that site without a challenge means it was solved.

    Every step is logged as a Captcha event with a stage (seen, offered, helper,
    handed_over, cleared, expired), so a postmortem can follow each challenge.

    browser_navigate returns only the tab title; evaluate and run_code return the text
    the agent's script read. Only whole challenge phrases count, because that script
    may print words like "CAPTCHA=false" itself.
    """
    section = NEKO_RESULT_SECTION.search(result_text)
    page_text = section.group(1) if section else ""
    helper_ran = CAPTCHA_HELPER_MARKER in tool_input.get("code", "")
    report = _helper_report(page_text) if helper_ran else None
    tab = NEKO_CURRENT_TAB.search(result_text)
    # Neko lists tabs only when they change, so a helper names its own page.
    url, title = (
        (tab.group("url"), tab.group("title"))
        if tab
        else ((report or {}).get("url", ""), (report or {}).get("title", ""))
    )
    return challenge_handover(url, title, page_text, report, tool_use_id)


def challenge_handover(url, title, page_text, report, tool_use_id):
    """The captcha flow for one Neko page: the message for its challenge, or None.

    `report` is a captcha helper's report when this page is a helper's result, else None.
    """
    helper_ran = report is not None
    call = url and _read_call([url], None, watched=True)
    if not call:
        return None
    helper_gave_up = helper_ran and _helper_gave_up(report)
    looks_challenged = (
        helper_gave_up
        or CHALLENGE_PHRASE.search(title)
        or GOOGLE_CHALLENGE_URL.search(url)
    )
    if not helper_ran and not looks_challenged:
        looks_challenged = len(page_text) <= BLOCK_PAGE_MAX_CHARS and bool(
            CHALLENGE_PHRASE.search(page_text)
        )
    site = call.sites[0]
    expired = []
    with _locked_state() as state:
        waiting = state.setdefault("waiting", {})
        for stale in [
            w
            for w, e in waiting.items()
            if _clock() - e["since"] > WAITING_CHALLENGE_SECONDS
        ]:
            expired.append((stale, waiting.pop(stale)))
        was_waiting = site in waiting
        entry = waiting.setdefault(
            site, {"url": call.url, "since": _clock(), "tries": 0, "notified": False}
        )
        if helper_ran:
            entry["tries"] = entry.get("tries", 0) + 1
            if helper_gave_up:
                entry["tries"] = CAPTCHA_TRIES_PER_SITE
        if not looks_challenged:
            waiting.pop(site)
        tries = entry.get("tries", 0)
        for_user = tries >= CAPTCHA_TRIES_PER_SITE
        newly_notified = looks_challenged and for_user and not entry.get("notified")
        entry["notified"] = entry.get("notified") or newly_notified
        others = [e["url"] for other, e in waiting.items() if other != site]

    def log_stage(stage, **fields):
        _log(
            "Captcha", tool_use_id, call, **{"stage": stage, "url": call.url, **fields}
        )

    for stale_site, stale in expired:
        log_stage(
            "expired",
            sites=[stale_site],
            url=stale["url"],
            tries=stale.get("tries", 0),
            waited_s=round(_clock() - stale["since"], 1),
        )
    if looks_challenged and not was_waiting:
        log_stage("seen", signal=(title or page_text)[:200])
    if helper_ran:
        log_stage("helper", try_number=tries, gave_up=helper_gave_up, report=report)
    if not looks_challenged:
        if was_waiting:
            log_stage(
                "cleared",
                by="helper" if helper_ran else "later_read",
                tries=tries,
                waited_s=round(_clock() - entry["since"], 1),
            )
        return None
    if not for_user:
        log_stage("offered", next_try=tries + 1)
        return (
            f"{site} is showing a challenge in Neko. If it is a checkbox, a 'Verify "
            f"you are human' button or a slide-the-piece puzzle, try a helper once "
            f"(try {tries + 1} of {CAPTCHA_TRIES_PER_SITE}): Read {CHECKBOX_HELPER} "
            f"(checkbox or button) or {SLIDER_HELPER} (slider) and pass its whole "
            f"text as the code of browser_run_code in this tab. Never type into a "
            f"challenge or solve picture puzzles. If it is anything else, or the "
            f"helper reports clicked false, dragged false or imageGrid true, the gate "
            f"hands the page to the user."
        )
    log_stage("handed_over", tries=tries, notified=newly_notified, others=others)
    if newly_notified:
        _notify("Captcha waiting in Neko", f"{site}: solve it at {NEKO_VIEWER_URL}")
    also_waiting = f" Also still waiting: {', '.join(others)}." if others else ""
    return (
        f"{site} is showing a challenge page in Neko. Do not wait for the user, and "
        f"do not solve, click through or reload it yourself. Leave this tab open for "
        f"them: open a new tab (browser_tabs new) for any further Neko work, and carry "
        f"on with other sources. The user has a desktop notification and solves it in "
        f"the viewer at {NEKO_VIEWER_URL} when they can. Before you finish, select this "
        f"tab once more: if the challenge is gone, read the page and use it; if not, "
        f"tell the user it is still waiting ({call.url}).{also_waiting} A subagent "
        f"reports the waiting page to its parent instead."
    )


def _helper_report(page_text):
    """A helper's JSON report, or its raw text when it printed something else.

    >>> _helper_report('{"clicked": true}')
    {'clicked': True}
    >>> _helper_report('Error: timeout')
    {'raw': 'Error: timeout'}
    """
    with contextlib.suppress(ValueError):
        report = json.loads(page_text)
        if isinstance(report, dict):
            return report
    return {"raw": page_text[:500]}


def _helper_gave_up(report):
    """True when a helper found nothing to act on, or met a picture grid.

    >>> _helper_gave_up({"clicked": True, "imageGrid": True})
    True
    >>> _helper_gave_up({"dragged": False, "reason": "no slider found"})
    True
    """
    return (
        report.get("clicked") is False
        or report.get("dragged") is False
        or report.get("imageGrid") is True
    )


def describe_call(tool_name, tool_input):
    """What a tool call does on the network, or None when it reaches no outside site."""
    if (
        tool_name != "Bash"
    ):  # a command may hold a pattern that only looks like an address
        for url in [tool_input.get("url"), *(tool_input.get("urls") or [])]:
            if url and _is_malformed(url):
                return WebCall("read", (), url, url, None, malformed=True)
    if tool_name == "mcp__searxng__searxng_web_search":
        label = f'search "{tool_input.get("query", "")}"'
        return WebCall("search", (), None, label, _cache_key(tool_name, tool_input))
    if tool_name in ("mcp__crawl4ai__md", "mcp__searxng__web_url_read"):
        live_requested = tool_input.get("c") not in CRAWL4AI_CACHEABLE_C
        cache_key = None if live_requested else _cache_key(tool_name, tool_input)
        return _read_call([tool_input.get("url")], cache_key)
    if tool_name.startswith("mcp__crawl4ai__") and tool_name != "mcp__crawl4ai__ask":
        return _read_call(tool_input.get("urls") or [tool_input.get("url")], None)
    if tool_name == "mcp__neko-browser__browser_navigate":
        url = tool_input.get("url") or ""
        if GOOGLE_SEARCH.search(url):
            return WebCall(
                "search", (), url, f"Google search {url}", None, watched=True
            )
        return _read_call([url], None, watched=True)
    if tool_name == "WebFetch":
        return _read_call([tool_input.get("url")], None)
    command = tool_input.get("command", "") if tool_name == "Bash" else ""
    if _runs_a_fetch(command):
        if LOCAL_SEARXNG_SEARCH.search(command):
            return WebCall("search", (), None, "SearXNG search via curl", None)
        # Decoding finds a target URL passed to a local proxy, e.g. Crawl4AI's ?url=.
        urls = URL_IN_COMMAND.findall(unquote(command))
        return _read_call(
            [url for url in urls if not _is_malformed(url)],
            None,
            prints_status=bool(ASKS_FOR_STATUS.search(command)),
        )
    return None


def _runs_a_fetch(command):
    """Whether the shell would run curl, wget or condense-url, as opposed to naming one.

    >>> _runs_a_fetch("for page in a b; do timeout 20 /usr/bin/curl $page; done")
    True
    >>> _runs_a_fetch('echo "then run curl"  # or: wget')
    False
    """
    return bool(FETCH_COMMAND.search(SHELL_TEXT.sub(_what_the_shell_runs, command)))


def _what_the_shell_runs(match):
    """What is left of one piece of SHELL_TEXT: a double-quoted string keeps its $(...)."""
    text = match.group()
    if text.startswith("\\"):
        return " " if text[1] in "'\"\n" else text[1]
    if text.startswith('"'):
        return " ".join(SUBSTITUTION.findall(text))
    return " "


def before_call(call, tool_use_id, max_wait=MAX_WAIT_SECONDS):
    """Refuse the call with a message, or wait until it may start and return None."""
    asked_at = _clock()
    refusal = (
        _malformed_refusal(call)
        or _google_first_refusal(call)
        or _resting_refusal(call)
        or _cache_refusal(call)
        or _neko_only_refusal(call)
        or _wait_for_turn(call, tool_use_id, max_wait)
    )
    _log(
        "Gate",
        tool_use_id,
        call,
        decision=refusal.decision if refusal else "passed",
        waited_s=round(_clock() - asked_at, 1),
        url=call.url,
    )
    return refusal.message if refusal else None


def after_call(call, tool_use_id, result_text, failed):
    """Free the call's slot, rest a site that sent a block page, cache a good result.

    A Neko visit never rests a site: its challenges go to the user instead (main).
    """
    blocked = not call.watched and _looks_blocked(call, result_text)
    with _locked_state() as state:
        state["in_flight"].pop(tool_use_id, None)
        if call.kind == "search" and call.watched:
            state["google_failed_at"] = _clock() if failed else 0
        if blocked:
            for site in call.sites:
                _trip_breaker(state, site)
    if blocked:
        _log("Breaker", tool_use_id, call, signal=result_text[:120])
        if BOT_CHALLENGE.search(result_text):
            _add_neko_sites(call.sites)
    elif not failed and call.cache_key:
        _store_in_cache(call, result_text)


def ttl_days_for(url):
    """Days a copy of this page stays fresh: the first matching policy rule, else the default."""
    policy = _load_policy()
    parts = urlsplit(url)
    host_and_path = f"{_host_of(url).removeprefix('www.')}{parts.path or '/'}"
    for rule in policy.get("rule", []):
        if re.search(rule["match"], host_and_path, re.IGNORECASE):
            return rule["days"]
    return policy.get("default_days", 3)


# --- describing a call ------------------------------------------------------------


def _read_call(urls, cache_key, watched=False, prints_status=False):
    public_urls = [url for url in urls if url and not _is_private(url)]
    if not public_urls:
        return None
    sites = tuple(sorted({_site_of(url) for url in public_urls}))
    return WebCall(
        "read",
        sites,
        public_urls[0],
        public_urls[0],
        cache_key,
        watched,
        prints_status=prints_status,
    )


def _is_malformed(url):
    """Whether a web address names no site, though a browser may repair it and go there.

    An address of another kind, such as about:blank or file:, is not a web address.

    >>> _is_malformed("https://[example.com/page"), _is_malformed("https:///example.com")
    (True, True)
    >>> _is_malformed("example.com/page"), _is_malformed("example.com:443/page")
    (True, True)
    >>> _is_malformed("https://example.com:80a/"), _is_malformed("[example.com")
    (True, True)
    >>> _is_malformed("https://example.com/page"), _is_malformed("about:blank")
    (False, False)
    >>> _is_malformed("localhost/page"), _is_malformed("http://[::1]:8000/")
    (False, False)
    """
    try:
        parts = urlsplit(url.strip())
        _ = parts.port  # raises when it is not a number
        if parts.scheme in ("http", "https"):
            return not _host_of(url.strip())
        # "example.com:443/page" reads as a scheme, but no real scheme here holds a dot
        if parts.scheme and "." not in parts.scheme:
            return False
        return not _is_private(f"http://{url.strip().lstrip('/')}")
    except ValueError:
        return True


def _host_of(url):
    """The host without a closing dot, which DNS allows and which reaches the same site.

    >>> _host_of("https://www.Example.com./page")
    'www.example.com'
    """
    return (urlsplit(url).hostname or "").rstrip(".")


def _is_private(url):
    return bool(PRIVATE_HOST.search(_host_of(url) or "localhost"))


def _site_of(url):
    host = _host_of(url).removeprefix("www.")
    labels = host.split(".")
    has_second_level = (
        len(labels) >= 3 and labels[-2] in SECOND_LEVEL_LABELS and len(labels[-1]) == 2
    )
    return ".".join(labels[-3:] if has_second_level else labels[-2:])


def _cache_key(tool_name, tool_input):
    fields = {name: value for name, value in tool_input.items() if name != "c"}
    if "url" in fields:
        fields["url"] = _normalize_url(fields["url"])
    canonical = json.dumps([tool_name, fields], sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()[:24]


def _normalize_url(url):
    """One spelling per page, for the cache.

    >>> _normalize_url("https://www.Example.com.:443/page?utm_source=x&id=1#top")
    'https://example.com:443/page?id=1'
    """
    parts = urlsplit(url)
    netloc = re.sub(r"\.+(?=(:\d*)?$)", "", parts.netloc.lower())
    kept_params = [
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if not TRACKING_PARAM.match(name)
    ]
    return urlunsplit(
        (
            parts.scheme.lower(),
            netloc.removeprefix("www."),
            parts.path,
            urlencode(kept_params),
            "",
        )
    )


# --- before the call: Google first, resting sites, cache hits, pacing ---------------


def _malformed_refusal(call):
    if not call.malformed:
        return None
    return Refusal(
        "malformed",
        f"{call.url} is not a whole web address, so the web gate cannot tell which site "
        f"it reaches. Give the full address, such as https://example.com/page.",
    )


def _google_first_refusal(call):
    """Send the main session's SearXNG search to Google in Neko, the first choice.

    SearXNG still runs when Google in Neko is down, failing or challenged. Two callers are
    not checked: a subagent, because the hook cannot see whether it was given a Neko
    connection, and web-facts, which tries Google itself and has no hook event.
    """
    is_searxng = call.kind == "search" and not call.watched
    is_main_session = HOOK_EVENT.get("session_id") and not HOOK_EVENT.get("agent_id")
    if not is_searxng or not is_main_session:
        return None
    if _google_is_blocked() or not _neko_is_up():
        return None
    return Refusal(
        "google_first",
        "Search with Google in Neko instead: it is up and SearXNG is only its fallback. "
        "In your own tab (browser_tabs new), call browser_navigate with "
        "https://www.google.com/search?q=<query>, then read the results with "
        "browser_evaluate, as the web rule's Searching section shows. Load the mcp__neko-browser__ tools with "
        "ToolSearch if they are deferred. If Google fails or shows a challenge there, "
        "this gate lets SearXNG through. If this session has no Neko tools at all, use "
        "the built-in WebSearch and tell the user.",
    )


def _google_is_blocked():
    """True while a Google challenge waits for the user, or just after a failed load."""
    with _locked_state() as state:
        failed_at = state.get("google_failed_at", 0)
        waiting = state.get("waiting", {})
    if _clock() - failed_at < GOOGLE_RETRY_SECONDS:
        return True
    for site, challenge in waiting.items():
        is_recent = _clock() - challenge["since"] < WAITING_CHALLENGE_SECONDS
        if site.startswith("google.") and is_recent:
            return True
    return False


def _neko_is_up():
    try:
        socket.create_connection(NEKO_CDP_ADDRESS, timeout=1).close()
    except OSError:
        return False
    return True


def _resting_refusal(call):
    with _locked_state() as state:
        breakers = state["breakers"]
    for site in call.sites:
        resting_until = breakers.get(site, {}).get("until", 0)
        if resting_until > _clock() and not call.watched:
            return Refusal(
                "resting",
                f"{site} answered a recent request with a block page (captcha, challenge "
                f"or 429), so the web gate rests it until {_clock_time(resting_until)}. "
                f"Do not retry {site} with automated tools before then. If the page is "
                f"needed, open it in Neko instead: if a challenge shows there, the user "
                f"solves it. Otherwise use a cached copy or another source.",
            )
    return None


def _neko_only_refusal(call):
    neko_sites = set(_neko_sites())
    site = next((site for site in call.sites if site in neko_sites), None)
    if call.watched or site is None:
        return None
    return Refusal(
        "neko_only",
        f"{site} is on the Neko-only list ({NEKO_SITES_FILE}): it has shown bot "
        f"challenges to automated readers. Open it in Neko instead; if a challenge "
        f"shows there, the user solves it. An agent with no Neko connection of its own reports "
        f"this to its parent.",
    )


def _neko_sites():
    """The listed sites. A line the user or scout wrote stays until it is deleted; a line the
    gate added ("klook.com  # learned 2026-12-01") counts for LEARNED_SITE_DAYS."""
    try:
        lines = NEKO_SITES_FILE.read_text().splitlines()
    except FileNotFoundError:
        return []
    oldest_day = datetime.fromtimestamp(_clock() - LEARNED_SITE_DAYS * 86400)
    sites = []
    for line in lines:
        site = line.split("#")[0].strip()
        learned = LEARNED_ON.search(line)
        if not site:
            continue
        if learned and learned[1] < f"{oldest_day:%Y-%m-%d}":
            continue  # due another try
        sites.append(site)
    return sites


def _add_neko_sites(sites):
    new_sites = [site for site in sites if site not in _neko_sites()]
    if new_sites:
        today = datetime.fromtimestamp(_clock())
        NEKO_SITES_FILE.parent.mkdir(parents=True, exist_ok=True)
        with NEKO_SITES_FILE.open("a") as neko_list:
            neko_list.writelines(
                f"{site}  # learned {today:%Y-%m-%d}\n" for site in new_sites
            )


def _cache_refusal(call):
    entry = _cache_entry(call.cache_key)
    if entry is None:
        return None
    lifetime_days = _lifetime_days(call)
    age_seconds = _clock() - entry["fetched_at"]
    if age_seconds > lifetime_days * 86400:
        return None
    cached_page = CACHE_DIR / f"{call.cache_key}.md"
    refresh_hint = (
        "For fresh results, rephrase the query."
        if call.kind == "search"
        else LIVE_COPY_HINT
    )
    return Refusal(
        "cached",
        f"Served from the web cache: {call.label} was fetched {_age_words(age_seconds)} "
        f"ago and is kept {lifetime_days} days. Read {cached_page} instead of fetching "
        f"it again. {refresh_hint}",
    )


def _wait_for_turn(call, tool_use_id, max_wait):
    buckets = _buckets_for(call)
    give_up_at = _clock() + max_wait
    while True:
        with _locked_state() as state:
            _drop_stale_entries(state)
            if _has_free_slot(state, buckets):
                start_at = max(
                    [_clock()]
                    + [state["next_start"].get(bucket, 0) for bucket in buckets]
                    + ([_search_ready_at(state)] if call.kind == "search" else [])
                )
                if start_at > give_up_at:
                    return _busy_refusal(start_at, max_wait)
                _book_slot(state, call, buckets, start_at, tool_use_id)
                break
        if _clock() >= give_up_at:
            return _busy_refusal(_clock() + 5, max_wait)
        _pause(1)
    _pause(max(0.0, start_at - _clock()))
    return None


def _buckets_for(call):
    if call.kind == "search":
        return ["search"]
    return ["reads"] + [f"site:{site}" for site in call.sites]


def _bucket_rule(bucket):
    if bucket == "search":
        return BucketRule(SEARCH_GAP_SECONDS, SEARCH_IN_FLIGHT)
    if bucket == "reads":
        return BucketRule(ALL_READS_GAP_SECONDS, ALL_READS_IN_FLIGHT)
    return BucketRule(SITE_GAP_SECONDS, SITE_IN_FLIGHT)  # "site:<domain>"


def _drop_stale_entries(state):
    now = _clock()
    state["in_flight"] = {
        tool_use_id: slot
        for tool_use_id, slot in state["in_flight"].items()
        if slot["started"] > now - STALE_SLOT_SECONDS
    }
    state["next_start"] = {
        bucket: start
        for bucket, start in state["next_start"].items()
        if start > now - 3600
    }


def _has_free_slot(state, buckets):
    for bucket in buckets:
        calls_running = sum(
            bucket in slot["buckets"] for slot in state["in_flight"].values()
        )
        if calls_running >= _bucket_rule(bucket).max_in_flight:
            return False
    return True


def _book_slot(state, call, buckets, start_at, tool_use_id):
    for bucket in buckets:
        gap = random.uniform(*_bucket_rule(bucket).gap_seconds)
        state["next_start"][bucket] = start_at + gap
    state["in_flight"][tool_use_id] = {"buckets": buckets, "started": start_at}
    if call.kind == "search":
        tokens, counted_at = _search_tokens(state, start_at)
        state["search_budget"] = {"tokens": tokens - 1, "at": counted_at}


def _search_ready_at(state):
    """When the search budget next holds a whole search.

    The budget starts full at SEARCH_BURST and refills one search every
    SEARCH_REFILL_SECONDS, so a burst runs at the SEARCH_GAP_SECONDS pace and a long run
    settles to one search per refill instead of stopping when an hourly count
    fills. Example: {"tokens": 0.25, "at": 100.0} is ready at 190.0.
    """
    tokens, counted_at = _search_tokens(state, _clock())
    return counted_at + max(0.0, 1 - tokens) * SEARCH_REFILL_SECONDS


def _search_tokens(state, at):
    """(searches in the budget at `at`, the time they are counted at).

    A booked search can sit in the future, so counting never goes back
    before the budget's own timestamp.
    """
    budget = state.get("search_budget") or {"tokens": SEARCH_BURST, "at": at}
    counted_at = max(at, budget["at"])
    refilled = budget["tokens"] + (counted_at - budget["at"]) / SEARCH_REFILL_SECONDS
    return min(SEARCH_BURST, refilled), counted_at


def _busy_refusal(retry_at, max_wait):
    return Refusal(
        "busy",
        f"The web gate is at its pace limit for this site or search; this call would wait "
        f"over {max_wait} s. Retry after {_clock_time(retry_at)}, or do other work "
        f"first.",
    )


# --- after the call: breaker and cache ---------------------------------------------


def _looks_blocked(call, result_text):
    """Whether the one site this call reached refused it. With several sites, the text does
    not say which one did, so none of them is rested; nor is a site of the owner's own."""
    if call.kind != "read" or len(call.sites) != 1 or call.sites[0] in _own_sites():
        return False
    if len(result_text) > BLOCK_PAGE_MAX_CHARS:
        return False
    if CRAWL4AI_SWITCHED_OFF.search(result_text):
        return False
    return bool(
        BLOCK_SIGNAL.search(result_text)
        or (call.prints_status and PRINTED_STATUS.search(result_text))
    )


def _own_sites():
    """The user's own sites, from `[gate] own_sites` in config.toml."""
    return {
        _site_of(f"https://{site}") for site in _scout_setting("gate", "own_sites", [])
    }


def _trip_breaker(state, site):
    now = _clock()
    breaker = state["breakers"].get(site, {"level": -1, "tripped_at": 0})
    calm_since_last_trip = now - breaker["tripped_at"] > CALM_DAY_SECONDS
    level = 0 if calm_since_last_trip else breaker["level"] + 1
    rest_minutes = min(COOLDOWN_FIRST_MINUTES * 2**level, COOLDOWN_MAX_MINUTES)
    state["breakers"][site] = {
        "level": level,
        "tripped_at": now,
        "until": now + rest_minutes * 60,
    }


def _store_in_cache(call, result_text):
    page_text = _page_text_of(result_text)
    if len(page_text) < MIN_CACHEABLE_CHARS or _lifetime_days(call) <= 0:
        return
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    fetched = datetime.fromtimestamp(_clock(), UTC).isoformat(timespec="seconds")
    header = f"<!-- web cache: {call.label}, fetched {fetched} -->\n"
    (CACHE_DIR / f"{call.cache_key}.md").write_text(header + page_text)
    (CACHE_DIR / f"{call.cache_key}.json").write_text(
        json.dumps({"label": call.label, "fetched_at": _clock()})
    )
    _evict_oldest_over_budget()


def _page_text_of(result_text):
    """Crawl4AI's md tool answers with JSON around the markdown; keep only the markdown."""
    with contextlib.suppress(ValueError):
        parsed = json.loads(result_text)
        if isinstance(parsed, dict) and isinstance(parsed.get("markdown"), str):
            return parsed["markdown"]
    return result_text


def _evict_oldest_over_budget():
    pages = sorted(CACHE_DIR.glob("*.md"), key=lambda page: page.stat().st_mtime)
    total_bytes = sum(page.stat().st_size for page in pages)
    for page in pages:
        if total_bytes <= CACHE_MAX_BYTES:
            return
        total_bytes -= page.stat().st_size
        page.unlink()
        page.with_suffix(".json").unlink(missing_ok=True)


# --- shared plumbing ---------------------------------------------------------------


def _lifetime_days(call):
    if call.kind == "search":
        return _load_policy().get("search_days", 1)
    return ttl_days_for(call.url)


def _cache_entry(cache_key):
    if cache_key is None:
        return None
    meta_file = CACHE_DIR / f"{cache_key}.json"
    if not meta_file.exists() or not meta_file.with_suffix(".md").exists():
        return None
    return json.loads(meta_file.read_text())


def _load_policy():
    if not POLICY_FILE.exists():
        return {}
    return tomllib.loads(POLICY_FILE.read_text())


@contextlib.contextmanager
def _locked_state():
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with STATE_FILE.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = _read_state()
        yield state
        temporary = STATE_FILE.with_suffix(".tmp")
        temporary.write_text(json.dumps(state))
        temporary.replace(STATE_FILE)


def _read_state():
    state = {"next_start": {}, "in_flight": {}, "breakers": {}}
    if STATE_FILE.exists():
        with contextlib.suppress(ValueError):
            state.update(json.loads(STATE_FILE.read_text()))
    state.pop("searches", None)  # the hourly list the search budget replaced
    return state


def _result_text(event, failed):
    if failed:
        return str(event.get("error") or event.get("tool_response") or "")
    return _flatten(event.get("tool_response"))


def _flatten(response):
    if isinstance(response, str):
        return response
    if isinstance(response, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in response
        )
    if isinstance(response, dict):
        if "content" in response:
            return _flatten(response["content"])
        if "stdout" in response:  # Bash
            return str(response.get("stdout", "")) + str(response.get("stderr", ""))
        return json.dumps(response)
    return str(response or "")


def _notify(title, body):
    if sys.platform == "darwin":
        script = f"display notification {json.dumps(body, ensure_ascii=False)} with title {json.dumps(title, ensure_ascii=False)}"
        command = ["osascript", "-e", script]
    else:
        command = ["notify-send", "--app-name=web gate", title, body]
    with contextlib.suppress(OSError):
        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def _add_context(message, hook_event="PostToolUse"):
    return {
        "hookSpecificOutput": {
            "hookEventName": hook_event,
            "additionalContext": message,
        }
    }


def _deny(message):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": message,
        }
    }


def _log(event_name, tool_use_id, call, **fields):
    _write_log(
        {
            "event": event_name,
            "tool_use_id": tool_use_id,
            "kind": call.kind,
            "sites": list(call.sites),
            **fields,
        }
    )


def _write_log(fields):
    record = {
        "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "session_id": HOOK_EVENT.get("session_id"),
        # set by tools/run_log.py during a web-facts run
        **({"run_id": HOOK_EVENT["run_id"]} if HOOK_EVENT.get("run_id") else {}),
        **fields,
    }
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / f"web-{datetime.now():%Y-%m}.jsonl").open("a") as log:
        log.write(json.dumps(record) + "\n")


def _clock_time(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")


def _age_words(seconds):
    if seconds < 3600:
        return f"{int(seconds // 60)} min"
    if seconds < 86400:
        return f"{seconds / 3600:.0f} h"
    return f"{seconds / 86400:.1f} days"


def run():
    """main, but a crash is logged and reported instead of breaking the tool call."""
    try:
        main()
    except Exception as error:  # noqa: BLE001 - the gate must never break a tool call
        print(f"web-gate: {error}", file=sys.stderr)
        with contextlib.suppress(Exception):
            _write_log(
                {
                    "event": "GateError",
                    "tool_use_id": HOOK_EVENT.get("tool_use_id"),
                    "error": f"{type(error).__name__}: {error}",
                    "where": traceback.format_exc().strip().splitlines()[-3][:200],
                }
            )


if __name__ == "__main__":
    run()
