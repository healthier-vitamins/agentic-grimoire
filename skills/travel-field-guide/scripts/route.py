"""Route every place in a field guide from the stay, on foot and by car.

Usage: python3 route.py GUIDE_DIR

Reads GUIDE_DIR/guide.json, asks the public FOSSGIS Valhalla server for one
walking and one driving route per place (and per leg of each day plan), saves
every response under GUIDE_DIR/research/, and writes the results back:

    place["walk"]  = {"seconds": 111.3, "minutes": 2, "km": 0.16,
                      "route_url": "https://www.openstreetmap.org/directions?...",
                      "evidence_url": "research/route-bunrieu-walk.json"}
    place["drive"] = {...same shape...}
    place["rank"]  = 1          # 1 = shortest walk from the stay
    day["legs"]    = [{"walk": {...}, "drive": {...}}, ...]   # leg i ends at stops[i + 1]

A saved response whose start and end still match is reused, so rerunning after
adding places only routes the new ones.
"""

import collections
import itertools
import json
import math
import re
import sys
import time
import urllib.request
from pathlib import Path

__all__ = ["group_into_areas", "route_guide"]

VALHALLA_ROUTE_URL = "https://valhalla1.openstreetmap.de/route"
OSM_DIRECTIONS_URL = "https://www.openstreetmap.org/directions"
# guide mode -> (Valhalla costing, openstreetmap.org engine name)
ROUTING_BY_MODE = {
    "walk": ("pedestrian", "fossgis_valhalla_foot"),
    "drive": ("auto", "fossgis_valhalla_car"),
}
SECONDS_BETWEEN_REQUESTS = 1.5  # shared volunteer server: stay well under its fair-use pace
REQUEST_TIMEOUT_SECONDS = 30
SAME_COORDINATE_DEGREES = 1e-6
AREA_SPAN_KM = 1.0  # any two places in one area are at most this far apart: roughly a 15-minute walk
SMALLEST_AREA = 3  # fewer places than this is not worth planning a day around
METRES_PER_DEGREE = 111_320
ENGINE_LABEL = "FOSSGIS Valhalla on OpenStreetMap (pedestrian and auto, no live traffic)"


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python3 route.py GUIDE_DIR")
    route_guide(Path(sys.argv[1]))


def route_guide(guide_dir: Path) -> None:
    """Fill walk, drive and rank on every place, and legs on every day."""
    guide_path = guide_dir / "guide.json"
    guide = json.loads(guide_path.read_text(encoding="utf-8"))
    research_dir = guide_dir / "research"
    research_dir.mkdir(exist_ok=True)
    stay = guide["origin"]

    for place in guide["places"]:
        for mode in ROUTING_BY_MODE:
            evidence_name = f"route-{place['id']}-{mode}.json"
            place[mode] = _route(stay, place, mode, research_dir / evidence_name)
    _rank_by_walking_time(guide["places"])
    guide["areas"] = group_into_areas(guide["places"])

    place_by_id = {place["id"]: place for place in guide["places"]}
    for day in guide.get("days", []):
        day["legs"] = _route_day_legs(day, place_by_id, research_dir)

    guide["method"] = {"engine": ENGINE_LABEL, "retrieved": time.strftime("%Y-%m-%d %H:%M %Z")}
    guide_path.write_text(json.dumps(guide, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"routed {len(guide['places'])} places and {len(guide.get('days', []))} days")


def _route_day_legs(day: dict, place_by_id: dict, research_dir: Path) -> list[dict]:
    """One {walk, drive} leg per consecutive pair of stops: A->B, B->C for stops [A, B, C]."""
    legs = []
    for start_id, end_id in itertools.pairwise(day["stops"]):
        start, end = place_by_id[start_id], place_by_id[end_id]
        leg = {}
        for mode in ROUTING_BY_MODE:
            evidence_name = f"leg-{start_id}--{end_id}-{mode}.json"
            leg[mode] = _route(start, end, mode, research_dir / evidence_name)
        legs.append(leg)
    return legs


def _rank_by_walking_time(places: list[dict]) -> None:
    """Sort places in place by exact walking seconds and number them from 1."""
    places.sort(key=lambda place: place["walk"]["seconds"])
    for position, place in enumerate(places, start=1):
        place["rank"] = position


def group_into_areas(places: list[dict]) -> list[dict]:
    """Group places that sit close together, so a day can be planned around one area.

    Complete-linkage clustering: two groups merge only while every pair of places in the
    result stays within AREA_SPAN_KM in a straight line. Each place in a group of at least
    SMALLEST_AREA gets place["area_id"]; the rest get none. Returns, largest first:

        [{"id": "area-1", "name": "Around Bến Thành Market", "count": 23}, ...]

    An area is named after the curated place (not one imported from a saved list) nearest
    its middle. Walking routes are not used: straight lines are enough to say "near each other".
    """
    groups = [[place] for place in places]
    while True:
        best_pair, best_span = None, AREA_SPAN_KM
        for i, first in enumerate(groups):
            for j in range(i + 1, len(groups)):
                span = max(_km(a, b) for a in first for b in groups[j])
                if span <= best_span:
                    best_pair, best_span = (i, j), span
        if best_pair is None:
            break
        i, j = best_pair
        groups[i] += groups.pop(j)

    for place in places:
        place.pop("area_id", None)
    areas = []
    big_groups = sorted((group for group in groups if len(group) >= SMALLEST_AREA), key=len, reverse=True)
    for number, group in enumerate(big_groups, start=1):
        area_id = f"area-{number}"
        for place in group:
            place["area_id"] = area_id
        name = _area_name(group)
        if any(area["name"] == name for area in areas):  # a long street can hold two areas
            name = f"{name}, near {_middle_place(group)['name']}"
        areas.append({"id": area_id, "name": name, "count": len(group)})
    return areas


def _area_name(group: list[dict]) -> str:
    """ "Trần Quang Diệu street" when a third or more of the places share a street, else "Around <landmark>"."""
    street_counts = collections.Counter(_street(place.get("area", "")) for place in group)
    street_counts.pop("", None)
    if street_counts:
        street, count = street_counts.most_common(1)[0]
        if count >= max(SMALLEST_AREA, len(group) / 3):
            return f"{street} street"
    return f"Around {_middle_place(group)['name']}"


def _street(area: str) -> str:
    """ "118/12 Trần Quang Diệu, Nhiêu Lộc" -> "Trần Quang Diệu"; "" when the text starts with no house number."""
    match = re.match(r"\s*\d[\w/-]*\s+(?:Đ\.\s*|Đường\s+)?([^,·(]+)", area)
    return match.group(1).strip() if match else ""


def _middle_place(group: list[dict]) -> dict:
    middle = {"lat": sum(p["lat"] for p in group) / len(group), "lon": sum(p["lon"] for p in group) / len(group)}
    curated = [place for place in group if not place.get("light")] or group
    return min(curated, key=lambda place: _km(place, middle))


def _km(a: dict, b: dict) -> float:
    north_metres = (a["lat"] - b["lat"]) * METRES_PER_DEGREE
    east_metres = (a["lon"] - b["lon"]) * METRES_PER_DEGREE * math.cos(math.radians(a["lat"]))
    return math.hypot(north_metres, east_metres) / 1000


def _route(start: dict, end: dict, mode: str, evidence_path: Path) -> dict:
    """Return the guide's summary of one route, fetching it only if no matching response is saved.

    start and end are anything with "lat" and "lon". Minutes round up, so a
    111-second walk shows as 2 min; km rounds to two decimals.
    """
    response = _saved_response(evidence_path, start, end)
    if response is None:
        response = _fetch_route(start, end, mode)
        evidence_path.write_text(json.dumps(response, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(SECONDS_BETWEEN_REQUESTS)
    summary = response["trip"]["summary"]
    return {
        "seconds": summary["time"],
        "minutes": math.ceil(summary["time"] / 60),
        "km": round(summary["length"], 2),
        "route_url": _osm_directions_url(start, end, mode),
        "evidence_url": f"{evidence_path.parent.name}/{evidence_path.name}",
    }


def _saved_response(evidence_path: Path, start: dict, end: dict) -> dict | None:
    """The saved response, or None when it is missing or was routed between other points.

    Valhalla echoes the requested coordinates in trip.locations, so a moved pin
    or a moved stay invalidates the saved file.
    """
    if not evidence_path.exists():
        return None
    response = json.loads(evidence_path.read_text(encoding="utf-8"))
    saved_start, saved_end = response["trip"]["locations"][0], response["trip"]["locations"][-1]
    for saved, wanted in ((saved_start, start), (saved_end, end)):
        if abs(saved["lat"] - wanted["lat"]) > SAME_COORDINATE_DEGREES:
            return None
        if abs(saved["lon"] - wanted["lon"]) > SAME_COORDINATE_DEGREES:
            return None
    return response


def _fetch_route(start: dict, end: dict, mode: str) -> dict:
    costing, _ = ROUTING_BY_MODE[mode]
    body = {
        "locations": [{"lat": start["lat"], "lon": start["lon"]}, {"lat": end["lat"], "lon": end["lon"]}],
        "costing": costing,
        "units": "kilometers",
    }
    request = urllib.request.Request(
        VALHALLA_ROUTE_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "travel-field-guide/1.0"},
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as reply:
        return json.load(reply)


def _osm_directions_url(start: dict, end: dict, mode: str) -> str:
    """A link that redraws the same route on openstreetmap.org, e.g.
    https://www.openstreetmap.org/directions?engine=fossgis_valhalla_foot&route=10.77%2C106.69%3B10.78%2C106.70
    """
    _, engine = ROUTING_BY_MODE[mode]
    route = f"{start['lat']}%2C{start['lon']}%3B{end['lat']}%2C{end['lon']}"
    return f"{OSM_DIRECTIONS_URL}?engine={engine}&route={route}"


if __name__ == "__main__":
    main()
