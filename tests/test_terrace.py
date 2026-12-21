"""Terraces and balconies (blender/model/terrace.py, README section 29)."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

from blender.model import House, ValidationError, edits, rules, terrace  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def cottage():
    return House.load(os.path.join(EXAMPLES, "cottage.json"))  # 12 x 10: salon, cocina, dormitorio


def codes(h):
    return [p.code for p in rules.check(h)]


def test_a_terrace_on_the_south_facade_with_a_door_onto_it():
    h = cottage()
    text = edits.add_terrace(h, side="south", door=True)
    h.validate()
    assert "terrace terrace on the south side" in text and "door from salon" in text
    (p,) = terrace.placed(h)
    assert p.rect == (4.0, -2.5, 8.0, 0.0) and p.top == pytest.approx(terrace.LIFT)
    assert terrace.touching(h, p) == pytest.approx(4.0)
    assert terrace.doors_onto(h, p)
    assert not {"terrace_detached", "terrace_no_door"} & set(codes(h))
    assert House.from_dict(h.to_dict()).to_dict() == h.to_dict()


def test_every_side_cover_and_railing_and_the_defaults():
    h = cottage()
    for side, cover in zip(terrace.SIDES, terrace.COVERS + ("none",)):
        edits.add_terrace(h, side=side, cover=cover, width=3, depth=2)
    h.validate()
    assert [t.id for t in h.terraces] == ["terrace", "terrace_2", "terrace_3", "terrace_4"]
    data = h.to_dict()["terraces"]
    assert data[1]["cover"] == "pergola" and "cover" not in data[0] and "railing" not in data[0]
    for p in terrace.placed(h):
        x0, y0, x1, y1 = p.rect
        assert (x1 - x0) * (y1 - y0) == pytest.approx(6.0)
        assert not p.terrace.has_railing  # a deck: no railing unless asked
    railed = [m for m, _, _ in terrace.pieces(h, terrace.placed(h)[0], "cottage")]
    assert railed == ["wood"]  # just the deck
    h.terraces[0].railing = True
    assert "dark_wood" in [m for m, _, _ in terrace.pieces(h, terrace.placed(h)[0], "cottage")]


def test_a_balcony_upstairs_has_a_railing_and_its_door_is_not_to_the_void():
    h = House.simple(width=10, depth=8, floors=2)
    text = edits.add_terrace(h, side="north", level=1, door=True)
    assert text.startswith("balcony") and "a door from upper_1" in text
    (p,) = terrace.placed(h)
    assert p.terrace.has_railing and p.top == pytest.approx(h.base_z(1) + terrace.LIFT)
    assert "door_to_void" not in codes(h)
    edits.add_door(h, wall="L1_upper_1:south")  # a door upstairs with nothing outside
    assert "door_to_void" in codes(h)


def test_the_rules_detached_and_no_door():
    h = cottage()
    edits.add_terrace(h, side="east", door=False)
    assert "terrace_no_door" in codes(h)
    edits.create_room(h, name="ala", x=0, y=10, width=5, depth=4)  # an L: the north facade has a recess
    h.terraces = [terrace.Terrace(id="t", side="north", position=0.8, width=4, depth=2)]
    h.validate()  # valid (a soft rule): it hangs off the recess
    assert "terrace_detached" in codes(h)
    with pytest.raises(ValueError, match="would not touch"):
        edits.add_terrace(h, side="north", position=0.8, width=4)


def test_hard_rules():
    h = cottage()
    edits.add_terrace(h, side="south", width=4)
    h.terraces.append(terrace.Terrace(id="terrace_2", side="south", width=4, position=0.6))
    with pytest.raises(ValidationError, match="overlap"):
        h.validate()
    h.terraces[1].position = 0.9
    h.terraces[1].id = "terrace"
    with pytest.raises(ValidationError, match="two terraces"):
        h.validate()
    for bad in ({"width": 0.5}, {"depth": 9}, {"side": "up"}, {"cover": "tent"}, {"level": 3}):
        h = cottage()
        h.terraces = [terrace.Terrace(**dict({"id": "t"}, **bad))]
        with pytest.raises(ValidationError):
            h.validate()
    with pytest.raises(ValueError, match="unknown terrace"):
        terrace.Terrace.from_dict({"colour": "red"})


def test_it_follows_the_house_and_goes_with_its_floor():
    h = House.simple(width=10, depth=8, floors=2)
    edits.add_terrace(h, side="south", level=1)
    edits.change_house(h, EXAMPLES, width=14, depth=9)
    (p,) = terrace.placed(h)
    assert p.rect[0] + p.rect[2] == pytest.approx(14.0)  # still centred on the facade
    edits.create_room(h, name="sur", side="south", width=4, depth=3)  # the house moves north
    h.validate()
    edits.change_house(h, EXAMPLES, floors=1)
    edits.snap(h)
    assert h.terraces == []


def test_add_terrace_in_front_of_a_room_and_remove():
    h = cottage()
    text = edits.add_terrace(h, room="cocina", cover="roof", door=True)
    (p,) = terrace.placed(h)
    assert p.terrace.side == "south" and p.rect[0] >= 7.0 - 1e-3 and p.rect[2] <= 12.0 + 1e-3
    assert "door from cocina" in text
    edits.add_terrace(h, side="west")
    with pytest.raises(ValueError, match="no terrace"):
        edits.remove_terrace(h, id="nope")
    assert edits.remove_terrace(h, side="west") == "removed terrace terrace_2"
    assert edits.remove_terrace(h) == "removed terrace terrace"
    with pytest.raises(ValueError, match="no terrace"):
        edits.remove_terrace(h)


def test_pieces_in_every_style_and_a_covered_porch():
    h = cottage()
    edits.add_terrace(h, side="south", cover="roof", railing=True)
    edits.add_terrace(h, side="east", cover="pergola")
    for style in ("cottage", "medieval", "modern", "fantasy", "scandinavian"):
        for p in terrace.placed(h):
            ps = terrace.pieces(h, p, style)
            assert ps and all(len(b) == len(t) == 4 for _, b, t in ps)
            mats = {m for m, _, _ in ps}
            if style == "modern" and p.terrace.has_railing:
                assert {"glass", "modern_metal"} <= mats
    porch = terrace.pieces(h, terrace.placed(h)[0], "cottage")
    roof = porch[-1]
    zs = sorted({round(z, 3) for _, _, z in roof[1]})
    assert len(zs) == 2 and zs[1] - zs[0] == pytest.approx(2.5 * 0.1763, abs=0.01)  # a 10 degree lean-to
    top = max(z for _, b, t in porch for _, _, z in t)
    assert top < h.base_z(0) + h.floor(0).height  # under the eaves


def test_the_garden_path_starts_past_a_deck_in_front_of_the_door():
    from blender.environment.layout import Layout
    h = cottage()
    before = Layout(h).path[0]
    edits.add_terrace(h, side="south", position=0.3)  # in front of the salon's entrance
    (p,) = terrace.placed(h)
    start = Layout(h).path[0]
    assert start[1] < p.rect[1] and start[1] == pytest.approx(before[1] - p.terrace.depth)
