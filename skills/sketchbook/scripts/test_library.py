"""Direct tests for library.py: what is saved, what is skipped and what is found.

uv run --with pytest python -I -m pytest test_library.py
"""

import json

from library import add, find

FLOW = {
    "id": "mercury-flow",
    "product": "Mercury, cash flow",
    "page_url": "https://example.com/flow",
    "shot": "top",
    "shape": "flow in one hue",
    "answers": "where does the money go",
    "shows": "Bands run left to right.",
    "why": "One hue <leads>.",
    "strength": 5,
}
TREE = {**FLOW, "id": "tree", "shape": "tree with one lit path", "strength": 3}


class Camera:
    """Stands in for the browser. Remembers which ids it was asked to shoot."""

    def __init__(self, errors=None):
        self.asked = []
        self.errors = errors or {}

    def __call__(self, entries, folder):
        self.asked += [entry["id"] for entry in entries]
        for entry in entries:
            if entry["id"] not in self.errors:
                (folder / f"{entry['id']}.png").write_bytes(b"png")
        return self.errors


def test_a_saved_reference_is_not_fetched_again(tmp_path):
    camera = Camera()
    assert add(tmp_path, [FLOW], camera) == []
    assert add(tmp_path, [FLOW, TREE], camera) == []
    assert camera.asked == ["mercury-flow", "tree"]


def test_a_reference_over_a_year_old_is_fetched_again(tmp_path):
    camera = Camera()
    add(tmp_path, [FLOW], camera)
    path = tmp_path / "references" / "mercury-flow.json"
    path.write_text(json.dumps({**FLOW, "captured": "2020-01-01"}))
    assert "OVER A YEAR OLD" in find(tmp_path, "money")
    add(tmp_path, [FLOW], camera)
    assert camera.asked == ["mercury-flow", "mercury-flow"]
    assert "OVER A YEAR OLD" not in find(tmp_path, "money")


def test_a_failed_picture_or_bad_entry_is_reported_and_not_saved(tmp_path):
    camera = Camera(errors={"tree": "the page answered 404"})
    escaping = {**FLOW, "id": "../outside"}
    script = {**FLOW, "id": "script", "page_url": "javascript:alert(1)"}
    failed = add(tmp_path, [TREE, escaping, script, {"id": "thin"}, FLOW], camera)
    assert len(failed) == 4
    assert [p.name for p in tmp_path.glob("references/*.json")] == ["mercury-flow.json"]


def test_find_ranks_by_matching_words_and_lists_notes(tmp_path):
    add(tmp_path, [FLOW, TREE], Camera())
    (tmp_path / "notes" / "ownership.md").write_text("Trees of owners")
    found = find(tmp_path, "company trees path")
    assert found.index("tree  (") < found.index("ownership.md")
    assert "mercury-flow" not in found
    assert find(tmp_path, "calendar").startswith("0 references match")


def test_the_page_escapes_text_from_the_web(tmp_path):
    add(tmp_path, [FLOW], Camera())
    page = (tmp_path / "library.html").read_text()
    assert "&lt;leads&gt;" in page and "<leads>" not in page
