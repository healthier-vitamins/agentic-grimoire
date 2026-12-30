#!/usr/bin/env python3
"""Crawl a URL with the local Crawl4AI server, then condense it with scout's answer model:
the local one in Ollama, or Claude Haiku (see answer_model.py).

Usage: condense-url URL ["what to keep"]

Crawl4AI's built-in LLM filter (f=llm) drops content on many pages in 0.9.5, so this
asks Crawl4AI only for its clean "fit" markdown and does the LLM pass here.
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

# gate/run starts Python with -I, which leaves this folder out
sys.path.append(str(Path(__file__).resolve().parent))
from answer_model import ModelError, ask_model, pick_model, saved_choice

CRAWL4AI_URL = "http://localhost:11235/md"
ENV_FILE = os.path.expanduser("~/.config/crawl4ai/.llm.env")
CHUNK_CHARS = 24_000  # ~6K tokens, leaves room in the 16K context for the reply

SYSTEM_PROMPT = (
    "You condense web pages for another AI to read. Output only the main content as clean "
    "markdown. Remove cookie notices, navigation, footers, and reference lists. Keep facts, "
    "numbers, dates, tables, and links exactly as written. Never invent anything."
)


def post_json(url, body, headers=None):
    request = urllib.request.Request(
        url,
        json.dumps(body).encode(),
        {"content-type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.load(response)


def read_crawl4ai_token():
    with open(ENV_FILE) as env:
        for line in env:
            if line.startswith("CRAWL4AI_API_TOKEN="):
                return line.split("=", 1)[1].strip()
    sys.exit(f"CRAWL4AI_API_TOKEN not found in {ENV_FILE}")


def fetch_fit_markdown(url):
    token = read_crawl4ai_token()
    result = post_json(
        CRAWL4AI_URL, {"url": url, "f": "fit"}, {"Authorization": f"Bearer {token}"}
    )
    if not result.get("success"):
        sys.exit(f"Crawl4AI failed: {result}")
    return result["markdown"]


def condense(markdown, focus, model):
    instruction = f"Focus on: {focus}\n\n" if focus else ""
    chunks = [
        markdown[i : i + CHUNK_CHARS] for i in range(0, len(markdown), CHUNK_CHARS)
    ]
    return "\n\n".join(
        ask_model(model, SYSTEM_PROMPT, instruction + chunk) for chunk in chunks
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    page_url = sys.argv[1]
    focus = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        # before the page is fetched, so a missing model costs no page load
        model = pick_model(os.environ.get("CONDENSE_MODEL") or saved_choice())
        print(condense(fetch_fit_markdown(page_url), focus, model))
    except ModelError as error:
        sys.exit(f"condense-url: {error}")
