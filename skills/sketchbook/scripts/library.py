"""The reference library: pictures of real product UIs, shared by every sketchbook run.

    python -I library.py find <words>          rank what is saved against the words
    uv run --with playwright python -I library.py add <list.json>
                                               screenshot each new reference and save it

The library is ~/.sketchbook. Each reference is two files, references/<id>.json and
references/<id>.png, so two chats can add at once. notes/ holds one research note per topic.
library.html shows every picture and is rebuilt by each add.

An entry in list.json, where `shot` is "top", "y=1800", "css=<selector>" or "img=<image URL>":
    {"id": "mercury-flow", "product": "Mercury, cash flow", "page_url": "https://...",
     "shot": "css=main", "shape": "flow in one hue, bands end on thin lines",
     "answers": "where does the money come from and go", "shows": "...", "why": "...",
     "strength": 5}
"""

import datetime
import html
import json
import re
import sys
from pathlib import Path

LIBRARY = Path.home() / ".sketchbook"
TEXT_FIELDS = ["id", "product", "page_url", "shape", "answers", "shows", "why"]
FRESH_DAYS = 365
MAX_RESULTS = 12


def main() -> None:
    command, *arguments = sys.argv[1:] or [""]
    if command == "find" and arguments:
        print(find(LIBRARY, " ".join(arguments)))
    elif command == "add" and len(arguments) == 1:
        entries = json.loads(Path(arguments[0]).read_text(encoding="utf-8"))
        failed = add(LIBRARY, entries, shoot)
        sys.exit(1 if failed else 0)
    else:
        sys.exit(__doc__)


def find(library: Path, query: str) -> str:
    """Rank saved references by how many query words they mention, then by strength.

    find(library, "family tree") lists the reference shaped "tree with one lit path" first,
    then any note that mentions a query word.
    """
    words = stems(query)
    matches = []
    for reference in load(library):
        text = " ".join(str(reference[field]) for field in TEXT_FIELDS)
        hits = len(words & stems(text))
        if hits:
            matches.append((hits, reference["strength"], reference))
    matches.sort(key=lambda match: match[:2], reverse=True)

    lines = [f"{len(matches)} references match, best {MAX_RESULTS} shown"]
    for hits, strength, reference in matches[:MAX_RESULTS]:
        age = "" if is_fresh(reference) else ", OVER A YEAR OLD: add it again"
        lines += [
            f"\n{reference['id']}  ({hits} of {len(words)} words, strength {strength})",
            f"  captured {reference['captured']}{age}",
            f"  {reference['product']}  {reference['page_url']}",
            f"  shape: {reference['shape']}",
            f"  answers: {reference['answers']}",
            f"  why: {reference['why']}",
            f"  picture: {library / 'references' / reference['id']}.png",
        ]
    for note in sorted((library / "notes").glob("*.md")):
        hits = len(words & stems(note.read_text(encoding="utf-8")))
        if hits:
            lines.append(f"\nnote ({hits} of {len(words)} words): {note}")
    return "\n".join(lines)


def add(library: Path, entries: list[dict], take_pictures) -> list[str]:
    """Save every valid entry that is new or over a year old. Returns what failed."""
    folder = library / "references"
    folder.mkdir(parents=True, exist_ok=True)
    (library / "notes").mkdir(exist_ok=True)
    saved = {reference["id"]: reference for reference in load(library)}

    failed = []
    wanted = []
    for entry in entries:
        problem = check_entry(entry)
        if problem:
            failed.append(f"{entry.get('id')}: {problem}")
        elif entry["id"] in saved and is_fresh(saved[entry["id"]]):
            print(f"already saved  {entry['id']}")
        else:
            wanted.append(entry)

    errors = take_pictures(wanted, folder) if wanted else {}
    for entry in wanted:
        if entry["id"] in errors:
            failed.append(f"{entry['id']}: {errors[entry['id']]}")
            continue
        reference = {**entry, "captured": datetime.date.today().isoformat()}
        path = folder / f"{entry['id']}.json"
        path.write_text(json.dumps(reference, indent=2, ensure_ascii=False), "utf-8")
        print(f"saved  {path.with_suffix('.png')}")
    for line in failed:
        print(f"FAILED  {line}")
    (library / "library.html").write_text(render_page(load(library)), encoding="utf-8")
    return failed


def check_entry(entry: dict) -> str | None:
    """Say what is wrong with an entry, or None when it can be saved."""
    for field in [*TEXT_FIELDS, "shot"]:
        if not isinstance(entry.get(field), str) or not entry[field].strip():
            return f"`{field}` is missing"
    if not re.fullmatch(r"[a-z0-9-]+", entry["id"]):
        return "`id` takes lowercase letters, digits and dashes"
    if not entry["page_url"].startswith(("https://", "http://")):
        return "`page_url` must be a web address"
    if entry.get("strength") not in (1, 2, 3, 4, 5):
        return "`strength` is a number from 1 to 5"
    return None


def shoot(entries: list[dict], folder: Path) -> dict[str, str]:
    """Screenshot the entries in parallel. Returns {id: error} for those that failed."""
    import asyncio

    from playwright.async_api import Error, async_playwright

    errors = {}

    async def shoot_one(browser, gate, entry):
        async with gate:
            page = await browser.new_page(
                viewport={"width": 1440, "height": 900}, device_scale_factor=1.5
            )
            try:
                await capture(page, entry, folder / f"{entry['id']}.png")
            except (Error, RuntimeError, ValueError) as error:
                errors[entry["id"]] = str(error).partition("\n")[0][:160]
            finally:
                await page.close()

    async def shoot_all():
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel="chrome")
            gate = asyncio.Semaphore(6)
            await asyncio.gather(*(shoot_one(browser, gate, e) for e in entries))
            await browser.close()

    asyncio.run(shoot_all())
    return errors


async def capture(page, entry: dict, path: Path) -> None:
    """Take the one picture that entry["shot"] names."""
    reply = await page.goto(
        entry["page_url"], wait_until="domcontentloaded", timeout=30_000
    )
    if reply and reply.status >= 400:
        raise RuntimeError(f"the page answered {reply.status}")
    await page.wait_for_timeout(2500)
    kind, _, value = entry["shot"].partition("=")
    if kind == "img":
        # Set through the DOM: the address comes from a web page, so it is never parsed as HTML.
        await page.set_content("<body style='margin:0'><img style='max-width:1440px'>")
        await page.evaluate("url => { document.images[0].src = url }", value)
        await page.wait_for_function(
            "document.images[0].naturalWidth > 0", timeout=20_000
        )
        await page.locator("img").screenshot(path=path)
    elif kind == "css":
        await page.locator(value).first.screenshot(path=path, timeout=10_000)
    elif kind == "y":
        await page.mouse.move(700, 450)
        await page.mouse.wheel(0, int(value))
        await page.wait_for_timeout(1800)
        await page.screenshot(path=path)
    elif kind == "top":
        await page.screenshot(path=path)
    else:
        raise ValueError(f"unknown shot {entry['shot']}")


def load(library: Path) -> list[dict]:
    paths = sorted((library / "references").glob("*.json"))
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def is_fresh(reference: dict) -> bool:
    captured = datetime.date.fromisoformat(reference["captured"])
    return (datetime.date.today() - captured).days <= FRESH_DAYS


def stems(text: str) -> set[str]:
    """Words of four letters or more, cut to five, so "timelines" matches "timeline"."""
    return {word[:5] for word in re.findall(r"[a-z]{4,}", text.lower())}


def render_page(references: list[dict]) -> str:
    """One page to browse the whole library, strongest first."""
    articles = []
    for reference in sorted(references, key=lambda r: -r["strength"]):
        safe = {field: html.escape(reference[field]) for field in TEXT_FIELDS}
        articles.append(
            f"<article><a href='references/{safe['id']}.png'>"
            f"<img loading=lazy src='references/{safe['id']}.png' alt=\"{safe['shows']}\"></a>"
            f"<h2>{safe['shape']}</h2><p><b>Answers:</b> {safe['answers']}</p>"
            f'<p>{safe["why"]}</p><p><a href="{safe["page_url"]}">{safe["product"]}</a>, '
            f"{reference['captured']}, strength {reference['strength']}, {safe['id']}</p></article>"
        )
    return (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Sketchbook reference library</title><style>"
        "body{font:15px/1.5 system-ui;margin:32px;color:#16181d}"
        "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,420px),1fr));gap:40px 28px}"
        "img{width:100%;height:260px;object-fit:contain;object-position:left top;background:#f3f4f6}"
        "h2{font-size:18px;line-height:1.3;margin:12px 0 6px}p{margin:0 0 6px}</style>"
        f"<h1>{len(references)} references</h1><main>{''.join(articles)}</main></html>"
    )


if __name__ == "__main__":
    main()
