"""`read_page` on nexus: the text of one public page, read by scout through its web gate:
Crawl4AI first, then a signed-out window in Neko for a page Crawl4AI cannot open. Shops, booking,
map and review sites go to Neko first.

Only public addresses are read. The caller may be a Claude that a web page has misled, and nexus
sits in the owner's home network, beside the router and other private pages. Crawl4AI, scout's
own PDF download and its Neko reader check the address again, and after each redirect.
"""

import asyncio
import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlsplit

from mcp.server.mcpserver.exceptions import ToolError

from tether.web_search import DEFAULT_WEB_FACTS_PATH, load_web_facts

__all__ = ["owners_page_reader"]

MAX_PAGE_CHARACTERS = 20_000


def owners_page_reader(web_facts_path: Path = DEFAULT_WEB_FACTS_PATH):
    """Returns the page-reading function nexus serves."""
    web_facts = load_web_facts(web_facts_path)

    async def read_page(url: str) -> str:
        await asyncio.to_thread(_require_public, url)
        text, reason = await asyncio.to_thread(web_facts.read_page, url)
        if text is None:
            raise ToolError(f"{url} was not read: {reason}")
        text = _without_controls(text)
        if len(text) <= MAX_PAGE_CHARACTERS:
            return text
        kept = text[:MAX_PAGE_CHARACTERS]
        return f"{kept}\n\n[cut here: {MAX_PAGE_CHARACTERS:,} of {len(text):,} characters]"

    return read_page


def _require_public(url: str) -> None:
    """Raises unless this is a web address and every address behind its name is a public one."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
        is_web = parts.scheme in ("http", "https")
    except ValueError:
        host, port, is_web = None, None, False
    if not host or not is_web:
        raise ToolError(f"{url} is not a whole web address, such as https://example.com/page")
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ToolError(f"{host} does not resolve") from None
    for entry in found:
        address = str(entry[4][0]).split("%")[0]  # a link-local one names its interface after %
        if not ipaddress.ip_address(address).is_global:
            raise ToolError(f"{host} is a private address, and only public pages are read")


def _without_controls(text: str) -> str:
    """Keeps the page's lines and drops characters that could steer a terminal.

    >>> _without_controls("Kopi\\n\\x1b[2JO")
    'Kopi\\n[2JO'
    """
    return "".join(letter for letter in text if letter.isprintable() or letter in "\n\t")
