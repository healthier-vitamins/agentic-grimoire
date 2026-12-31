"""`web_search` on nexus: the owner's three searches at once, one labelled section each.

    query ──▶ web-facts discover ──┬─▶ Google in Neko (SearXNG when Neko is down or challenged)
                                   ├─▶ Claude's native WebSearch
                                   └─▶ Codex's native web search

Scout's `web_facts.py` (the plugin behind the `web-facts` command) is loaded by path and its
`discover` does the searching, so this tool returns what `web-facts --compare --live` finds, and
scout's web gate paces the local search there. A query repeated within 10 minutes gets the same
results again, without a new search.
Each new search also writes web-facts' "SearchUnion" line to the web log for the weekly review.
"""

import asyncio
import importlib.machinery
import importlib.util
import sys
import time
from pathlib import Path
from typing import Any

from tether.install import one_line

__all__ = ["format_sections", "owners_search"]

WEB_FACTS_MODULE_NAME = "tether_web_facts"
# scout keeps `current` on its newest installed copy; plugin updates delete the older ones
DEFAULT_WEB_FACTS_PATH = Path.home() / ".local/share/scout/current/tools/web_facts.py"
SEARCH_TITLES = {"claude": "Claude (native WebSearch)", "codex": "Codex (native web search)"}
LOCAL_TIER_TITLES = {"neko": "Google in Neko", "searxng": "SearXNG"}
HITS_PER_SEARCH = 10  # the hub's max_results cap; the web-facts CLI keeps its own 5
REPEAT_SECONDS = 10 * 60  # long enough for an app's retry, short enough for news and prices


def owners_search(web_facts_path: Path = DEFAULT_WEB_FACTS_PATH):
    """Returns the search function nexus serves."""
    web_facts = load_web_facts(web_facts_path)
    web_facts.HITS_PER_QUERY = HITS_PER_SEARCH  # this private copy only, not the CLI
    recent_searches: dict[str, tuple[float, dict]] = {}  # query -> (when it was searched, results)

    async def search(query: str, max_results: int) -> str:
        now = time.monotonic()
        for old_query, (searched_at, _) in list(recent_searches.items()):
            if now - searched_at >= REPEAT_SECONDS:
                del recent_searches[old_query]
        if query in recent_searches:
            return format_sections(recent_searches[query][1], query, max_results)

        item = {"id": f"tether:{query}", "queries": [query], "ask": None}
        discovery = await asyncio.to_thread(web_facts.discover, item, live=True)
        await asyncio.to_thread(web_facts.log_union, item, discovery, "tether")
        statuses = {state["status"] for state in discovery["providers"].values()}
        if "unavailable" in statuses:
            # scout asks once per process whether Claude and Codex are signed in, and nexus runs
            # for weeks: forget a "no", so that signing in counts from the next search on
            web_facts.native_unavailable.cache_clear()
        # shortcut: where Claude or Codex is never signed in, no search is kept; keep those too
        # once such a machine repeats searches often
        if not statuses & {"failed", "unavailable"}:
            recent_searches[query] = (time.monotonic(), discovery)
        return format_sections(discovery, query, max_results)

    return search


def format_sections(discovery: dict, query: str, max_results: int) -> str:
    """One section per search, in web-facts' order: yours, Claude, Codex. Claude's search gives no
    text per page, only one summary of them all, which goes above its links.

    >>> hits = {
    ...     "yours": {"q": [{"title": "Kopi", "url": "https://w.org/Kopi", "snippet": "Coffee."}]},
    ...     "claude": {"q": [{"title": "Kopi", "url": "https://w.org/Kopi", "summary": "Strong."}]},
    ...     "codex": {"q": []},
    ... }
    >>> providers = {
    ...     "yours": {"status": "ok", "queries": [{"query": "q", "status": "ok", "tier": "neko"}]},
    ...     "claude": {"status": "ok", "queries": [{"query": "q", "status": "ok"}]},
    ...     "codex": {"status": "failed", "queries": [{"query": "q", "reason": "failed: slow"}]},
    ... }
    >>> print(format_sections({"hits": hits, "providers": providers}, "q", 5))
    ## Google in Neko
    1. Kopi
    https://w.org/Kopi
    Coffee.
    <BLANKLINE>
    ## Claude (native WebSearch)
    Strong.
    <BLANKLINE>
    1. Kopi
    https://w.org/Kopi
    <BLANKLINE>
    ## Codex (native web search)
    failed: slow
    """
    sections = []
    for search_name, state in discovery["providers"].items():
        run = state["queries"][0]  # one query per call
        title = SEARCH_TITLES.get(search_name) or LOCAL_TIER_TITLES.get(run.get("tier"), "Local")
        if run.get("tier") == "searxng" and "reason" in run:
            title += f" (fallback: {run['reason']})"
        hits = discovery["hits"][search_name][query][:max_results]
        summary = one_line(next((hit["summary"] for hit in hits if hit.get("summary")), ""))
        if state["status"] != "ok":
            reason = run.get("reason", "no reason given").removeprefix(f"{state['status']}: ")
            body = f"{state['status']}: {one_line(reason)}"
        elif not hits:
            body = "No results."
        else:
            blocks = [_hit_block(number, hit) for number, hit in enumerate(hits, start=1)]
            body = "\n\n".join([summary, *blocks] if summary else blocks)
        sections.append(f"## {title}\n{body}")
    return "\n\n".join(sections)


def _hit_block(number: int, hit: dict) -> str:
    # a page writes its own title and snippet; a line break there would fake a heading
    lines = [f"{number}. {one_line(hit.get('title', ''))}", one_line(hit["url"])]
    if hit.get("snippet"):
        lines.append(one_line(hit["snippet"]))
    return "\n".join(lines)


def load_web_facts(path: Path) -> Any:  # a script module, typed by nothing
    loader = importlib.machinery.SourceFileLoader(WEB_FACTS_MODULE_NAME, str(path))
    spec = importlib.util.spec_from_loader(WEB_FACTS_MODULE_NAME, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[WEB_FACTS_MODULE_NAME] = module  # dataclasses look their module up here
    loader.exec_module(module)
    return module
