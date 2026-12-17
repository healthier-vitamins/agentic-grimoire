"""Check a field guide's guide.json, then build its offline page and zip.

Usage: python3 build.py GUIDE_DIR [--shared]

    GUIDE_DIR/guide.json  --check-->  GUIDE_DIR/index.html          (private: keeps trip.private_notes)
                                      GUIDE_DIR/<dir>-private.zip   (or <dir>-shared.zip with --shared)

The shared build drops trip.private_notes and refuses to run while any text
still holds a private link (inbox, booking page). Both zips carry only the
images and route files the guide references, so stray downloads stay out.
"""

import json
import re
import sys
import zipfile
from pathlib import Path

__all__ = ["build_guide", "guide_problems"]

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "assets" / "template.html"
GUIDE_MARKER = "/*GUIDE_JSON*/null"
PLACE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
PLACEHOLDER_PATTERN = re.compile(r"\[[A-Z][A-Z /+&-]{2,}\]")  # "[CITY]", "[TRIP DATES]"
PRIVATE_LINK_MARKERS = (
    "mail.google.com",
    "outlook.live.com",
    "airbnb.com/trips",
    "airbnb.com/reservation",
    "booking.com/myreservations",
    "/manage-booking",
)
ROUTE_MODES = ("walk", "drive")


def main() -> None:
    arguments = sys.argv[1:]
    shared = "--shared" in arguments
    folders = [argument for argument in arguments if argument != "--shared"]
    if len(folders) != 1:
        sys.exit("usage: python3 build.py GUIDE_DIR [--shared]")
    problems = build_guide(Path(folders[0]), shared)
    if problems:
        print("\n".join(f"- {problem}" for problem in problems))
        sys.exit(f"{len(problems)} problem(s); nothing built")


def build_guide(guide_dir: Path, shared: bool) -> list[str]:
    """Write index.html and the zip, or return the problems that stopped the build."""
    private_guide = json.loads((guide_dir / "guide.json").read_text(encoding="utf-8"))
    guide = _without_private_notes(private_guide) if shared else private_guide
    problems = guide_problems(guide, guide_dir, shared)
    if problems:
        return problems

    (guide_dir / "index.html").write_text(_page(private_guide), encoding="utf-8")
    zip_path = guide_dir / f"{guide_dir.resolve().name}-{'shared' if shared else 'private'}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", _page(guide))
        for relative_path in sorted(_referenced_files(guide)):
            archive.write(guide_dir / relative_path, relative_path)
    print(f"built {guide_dir / 'index.html'} and {zip_path}")
    return []


def guide_problems(guide: dict, guide_dir: Path, shared: bool) -> list[str]:
    """Every reason the guide is not ready, as one line each; empty means ready.

    Checks ids, source keys, routes, image files and day stops. Facts
    themselves are not checked: whether a source says what the card claims is
    the researcher's job.
    """
    problems = []
    sources = guide["sources"]
    for key, (label, url) in sources.items():
        if not url.startswith("http") or "example.org" in url:
            problems.append(f"source {key!r} ({label}) has no real URL: {url}")

    seen_ids = set()
    for place in guide["places"]:
        place_id = place.get("id", "")
        if not PLACE_ID_PATTERN.match(place_id):
            problems.append(f"place id {place_id!r} must be lowercase letters, digits and hyphens")
        if place_id in seen_ids:
            problems.append(f"place id {place_id!r} is used twice")
        seen_ids.add(place_id)
        for key in _place_source_keys(place):
            if key not in sources:
                problems.append(f"{place_id}: source key {key!r} is not in sources")
        for mode in ROUTE_MODES:
            if "route_url" not in place.get(mode, {}):
                problems.append(f"{place_id}: no {mode} route; run scripts/route.py")
        for picture in place.get("gallery", []):
            if not (guide_dir / picture["image"]).is_file():
                problems.append(f"{place_id}: image file {picture['image']} is missing")
            if not picture.get("page", "").startswith("http"):
                problems.append(f"{place_id}: image {picture['image']} has no original page URL")

    for day in guide.get("days", []):
        for stop in day["stops"]:
            if stop not in seen_ids:
                problems.append(f"day {day['id']!r}: stop {stop!r} is not a place id")
        if len(day.get("legs", [])) != len(day["stops"]) - 1:
            problems.append(f"day {day['id']!r}: legs are out of date; run scripts/route.py")
        if day.get("noteSource") and day["noteSource"] not in sources:
            problems.append(f"day {day['id']!r}: source key {day['noteSource']!r} is not in sources")

    for note in guide["trip"].get("notes", []) + guide["trip"].get("private_notes", []):
        if note.get("source") and note["source"] not in sources:
            problems.append(f"trip note {note['heading']!r}: source key {note['source']!r} is not in sources")

    guide_text = json.dumps(guide, ensure_ascii=False)
    for placeholder in sorted(set(PLACEHOLDER_PATTERN.findall(guide_text))):
        problems.append(f"placeholder {placeholder} is still in guide.json")
    if shared:
        for marker in PRIVATE_LINK_MARKERS:
            if marker in guide_text:
                problems.append(f"shared build still links a private page ({marker}); move it to trip.private_notes")
    return problems


def _place_source_keys(place: dict) -> list[str]:
    keys = [place.get("main"), place.get("whySource"), place.get("noteSource"), place.get("mediaNoteSource")]
    keys.append(place.get("against", {}).get("source"))
    keys += [source for _, source in place.get("chips", [])]
    keys += place.get("sources", [])
    return [key for key in keys if key]


def _without_private_notes(guide: dict) -> dict:
    """The guide minus trip.private_notes and any source only those notes cite."""
    shareable_trip = {field: value for field, value in guide["trip"].items() if field != "private_notes"}
    shareable_guide = {**guide, "trip": shareable_trip}
    private_keys = {note.get("source") for note in guide["trip"].get("private_notes", [])}
    # a source still cited elsewhere stays; the shared check then flags it if it is private
    used_keys = set(json.dumps({**shareable_guide, "sources": {}}, ensure_ascii=False).split('"'))
    private_only_keys = private_keys - used_keys
    shareable_guide["sources"] = {key: entry for key, entry in guide["sources"].items() if key not in private_only_keys}
    return shareable_guide


def _page(guide: dict) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    # "</" inside a string would close the <script> element early
    guide_json = json.dumps(guide, ensure_ascii=False).replace("</", "<\\/")
    return template.replace(GUIDE_MARKER, guide_json)


def _referenced_files(guide: dict) -> set[str]:
    """Relative paths the page links: gallery images and saved route responses."""
    files = set()
    routed_things = guide["places"] + [leg for day in guide.get("days", []) for leg in day.get("legs", [])]
    for routed in routed_things:
        for mode in ROUTE_MODES:
            files.add(routed[mode]["evidence_url"])
    for place in guide["places"]:
        for picture in place.get("gallery", []):
            files.add(picture["image"])
    return files


if __name__ == "__main__":
    main()
