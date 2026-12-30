import socket

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from tether import page_reader
from tether.page_reader import MAX_PAGE_CHARACTERS, owners_page_reader

WEB_FACTS = """
def read_page(url):
    if url.endswith("/blocked"):
        return None, "neko-only"
    return ("x" * 30_000 if url.endswith("/long") else "Kopi\\n\\x1b[2J" + url), None
"""


@pytest.fixture
def read_page(tmp_path, monkeypatch):
    """The reader over a fake scout, on a network where every name but some is public."""
    addresses = {"router.example": "192.168.1.1", "box.ts.net": "100.100.1.1"}

    def look_up(host, port, **options):
        if host == "gone.example":
            raise OSError("no such name")
        address = addresses.get(host, host if host[0].isdigit() or ":" in host else "93.184.216.34")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]

    monkeypatch.setattr(page_reader.socket, "getaddrinfo", look_up)
    path = tmp_path / "web_facts.py"
    path.write_text(WEB_FACTS)
    return owners_page_reader(path)


async def test_a_page_comes_back_as_lines_without_controls(read_page):
    url = "https://example.com/a"
    assert await read_page(url) == f"Kopi\n[2J{url}"


async def test_a_long_page_says_where_it_was_cut(read_page):
    text = await read_page("https://example.com/long")
    assert text.startswith("x" * MAX_PAGE_CHARACTERS + "\n\n[cut here: 20,000 of 30,000")


@pytest.mark.parametrize(
    "url, reason",
    [
        ("https://example.com/blocked", "neko-only"),
        ("http://127.0.0.1:8098/", "private address"),
        ("http://[::1]/", "private address"),
        ("http://169.254.169.254/latest", "private address"),
        ("http://router.example/", "private address"),
        ("http://box.ts.net:8099/", "private address"),
        ("https://gone.example/", "does not resolve"),
        ("https://[bad", "not a whole web address"),
        ("https://example.com:80a/", "not a whole web address"),
        ("file:///etc/passwd", "not a whole web address"),
    ],
)
async def test_only_public_pages_are_read(read_page, url, reason):
    with pytest.raises(ToolError, match=reason):
        await read_page(url)
