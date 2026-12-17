"""Offline tests for route.py and build.py: python3 -m unittest discover -s tests"""

import itertools
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import build
import route


def _saved_route(start: dict, end: dict, seconds: float, km: float) -> dict:
    """A minimal Valhalla response, shaped like the ones route.py saves."""
    locations = [{"lat": start["lat"], "lon": start["lon"]}, {"lat": end["lat"], "lon": end["lon"]}]
    return {"trip": {"locations": locations, "summary": {"time": seconds, "length": km}}}


def _write_example_with_saved_routes(guide_dir: Path) -> None:
    """Copy the example guide and pre-save every route, so route.py never goes online."""
    guide = json.loads((SKILL_DIR / "assets" / "example-guide.json").read_text(encoding="utf-8"))
    (guide_dir / "guide.json").write_text(json.dumps(guide, ensure_ascii=False), encoding="utf-8")
    research = guide_dir / "research"
    research.mkdir()
    walk_seconds_by_id = {"market": 600, "palace": 300, "post": 900}
    for place in guide["places"]:
        seconds = walk_seconds_by_id[place["id"]]
        for mode, factor in (("walk", 1), ("drive", 0.3)):
            response = _saved_route(guide["origin"], place, seconds * factor, 1.234)
            (research / f"route-{place['id']}-{mode}.json").write_text(json.dumps(response))
    place_by_id = {place["id"]: place for place in guide["places"]}
    stops = guide["days"][0]["stops"]
    for start_id, end_id in itertools.pairwise(stops):
        for mode in ("walk", "drive"):
            response = _saved_route(place_by_id[start_id], place_by_id[end_id], 61, 0.5)
            (research / f"leg-{start_id}--{end_id}-{mode}.json").write_text(json.dumps(response))


class RouteGuideTest(unittest.TestCase):
    def test_ranks_by_walking_time_and_rounds_minutes_up(self):
        with tempfile.TemporaryDirectory() as folder:
            guide_dir = Path(folder)
            _write_example_with_saved_routes(guide_dir)
            route.route_guide(guide_dir)
            guide = json.loads((guide_dir / "guide.json").read_text(encoding="utf-8"))

        self.assertEqual([place["id"] for place in guide["places"]], ["palace", "market", "post"])
        self.assertEqual([place["rank"] for place in guide["places"]], [1, 2, 3])
        palace = guide["places"][0]
        self.assertEqual((palace["walk"]["minutes"], palace["walk"]["km"]), (5, 1.23))
        self.assertIn("fossgis_valhalla_car", palace["drive"]["route_url"])
        self.assertEqual(guide["days"][0]["legs"][0]["walk"]["minutes"], 2)  # 61 s rounds up

    def test_moved_pin_discards_saved_route(self):
        with tempfile.TemporaryDirectory() as folder:
            evidence = Path(folder) / "route.json"
            stay, old_pin = {"lat": 1.0, "lon": 2.0}, {"lat": 1.1, "lon": 2.1}
            evidence.write_text(json.dumps(_saved_route(stay, old_pin, 60, 0.1)))
            moved_pin = {"lat": 1.2, "lon": 2.1}

            self.assertIsNotNone(route._saved_response(evidence, stay, old_pin))
            self.assertIsNone(route._saved_response(evidence, stay, moved_pin))


class GroupIntoAreasTest(unittest.TestCase):
    def test_nearby_places_share_an_area_and_far_ones_stay_out(self):
        # A, B, C sit within 300 m of each other; D is 5 km away; 0.001 degree is about 111 m
        a, b, c = ({"name": n, "lat": 10.77 + k * 0.001, "lon": 106.69} for k, n in enumerate("ABC"))
        d = {"name": "D", "lat": 10.815, "lon": 106.69}
        c["light"] = True

        areas = route.group_into_areas([a, b, c, d])

        self.assertEqual(areas, [{"id": "area-1", "name": "Around B", "count": 3}])
        self.assertEqual({a["area_id"], b["area_id"], c["area_id"]}, {"area-1"})
        self.assertNotIn("area_id", d)

    def test_area_shared_by_one_street_is_named_after_it(self):
        shops = [
            {"name": f"Shop {k}", "area": f"{k}0 Trần Quang Diệu, Nhiêu Lộc", "lat": 10.79, "lon": 106.678}
            for k in range(3)
        ]

        self.assertEqual(route.group_into_areas(shops)[0]["name"], "Trần Quang Diệu street")


class BuildGuideTest(unittest.TestCase):
    def test_shared_zip_drops_private_notes_and_their_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            guide_dir = Path(folder) / "saigon"
            guide_dir.mkdir()
            _write_example_with_saved_routes(guide_dir)
            route.route_guide(guide_dir)

            self.assertEqual(build.build_guide(guide_dir, shared=True), [])
            with zipfile.ZipFile(guide_dir / "saigon-shared.zip") as archive:
                shared_page = archive.read("index.html").decode()
                names = archive.namelist()

        self.assertNotIn("mail.google.com", shared_page)
        self.assertNotIn("Flights", shared_page)
        self.assertIn("research/leg-market--palace-drive.json", names)

    def test_reports_unrouted_places_unknown_keys_and_private_links(self):
        guide = json.loads((SKILL_DIR / "assets" / "example-guide.json").read_text(encoding="utf-8"))
        guide["places"][0]["chips"].append(["Night market", "noSuchSource"])
        guide["trip"]["notes"].append({"heading": "Inbox", "text": "see email", "source": "flightEmail"})

        problems = build.guide_problems(build._without_private_notes(guide), Path("."), shared=True)

        self.assertIn("market: source key 'noSuchSource' is not in sources", problems)
        self.assertIn("market: no walk route; run scripts/route.py", problems)
        self.assertTrue(any("mail.google.com" in problem for problem in problems))


if __name__ == "__main__":
    unittest.main()
