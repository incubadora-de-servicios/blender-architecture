"""The furniture in the style of the house (blender/interior/shapes.py ``boxes(..., style)``).

Pure Python: no Blender (tests/test_interior_blender.py builds the meshes of every style)."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for path in (REPO, os.path.join(REPO, "service")):
    if path not in sys.path:
        sys.path.insert(0, path)

from blender.interior import catalogue as cat  # noqa: E402
from blender.interior import layout, shapes  # noqa: E402
from blender.model import House, edits  # noqa: E402
from service.app import commands  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
OTHERS = ("medieval", "modern", "fantasy")


def sizes(t):
    s = cat.TYPES[t]
    return [(s.width, s.depth, s.height), (round(s.width * 1.3, 3), round(s.depth * 0.9, 3), round(s.height * 1.1, 3))]


def bbox(boxes):
    return ([min(b[1][i] for b in boxes) for i in range(3)], [max(b[2][i] for b in boxes) for i in range(3)])


def test_the_styles_are_the_styles_of_the_house():
    assert set(shapes.STYLES) == set(edits.STYLES.values())
    assert shapes.style_of(None) == shapes.style_of("nonsense") == "cottage"
    for style in shapes.STYLES:
        assert shapes.style_of(style) == style


def test_a_cottage_keeps_the_look_of_always():
    for t in cat.TYPES:
        for size in sizes(t):
            plain = shapes.boxes(t, *size)
            assert shapes.boxes(t, *size, "cottage") == plain == shapes.boxes(t, *size, "nonsense")
            assert all("_" not in m or m == "dark_wood" for m, _, _ in plain), t


def test_every_style_material_has_a_palette_key_and_a_colour():
    for key, (blender_key, colour) in shapes.MATERIALS.items():
        assert blender_key.isupper() and colour.startswith("#") and len(colour) == 7, key
        style = key.split("_")[0]
        if style in shapes.STYLES:
            base = key[len(style) + 1:]
            assert base in shapes.MATERIALS and base.split("_")[0] not in shapes.STYLES, key
    for key, (rough, metal) in shapes.FINISH.items():
        assert key in shapes.MATERIALS and 0 <= rough <= 1 and 0 <= metal <= 1
    # every style has its own wood, fabric and metal
    for style in OTHERS:
        for base in ("wood", "dark_wood", "fabric", "cushion", "linen", "metal", "top"):
            assert shapes.material(base, style) == "%s_%s" % (style, base)
        assert shapes.material("glass", style) == "glass"  # glass, ceramic... are the same in every style


@pytest.mark.parametrize("style", OTHERS)
def test_a_style_dresses_every_piece_in_its_materials(style):
    for t in cat.TYPES:
        for size in sizes(t):
            for m, a, b in shapes.boxes(t, *size, style):
                assert m in shapes.MATERIALS, (t, m)
                assert m == shapes.material(m.split(style + "_")[-1], style), (t, m)
                assert all(b[i] - a[i] > 1e-6 for i in range(3))
    bed = {m for m, _, _ in shapes.boxes("bed", 1.6, 2.0, 0.55, style)}
    assert {style + "_wood", style + "_linen"} <= bed and "wood" not in bed


@pytest.mark.parametrize("style", OTHERS)
def test_a_style_never_changes_the_size_of_a_piece(style):
    """The boxes of a style stay inside the boxes of the cottage piece (width, depth and height):
    the layout of a room (sizes, clearances, the window rule) is the same in every style."""
    for t in cat.TYPES:
        for size in sizes(t):
            (c0, c1), (o0, o1) = bbox(shapes.boxes(t, *size)), bbox(shapes.boxes(t, *size, style))
            assert all(o0[i] >= c0[i] - 1e-6 and o1[i] <= c1[i] + 1e-6 for i in range(3)), (t, size, o0, o1, c0, c1)


def seats(boxes, top):
    """Seats of a dining table at height ``top``: (count, longest)."""
    found = [b[0] - a[0] for m, a, b in boxes if abs(b[2] - top) < 1e-6 and m.endswith("wood")]
    return len(found), max(found, default=0)


def test_the_shapes_of_each_style():
    table = {s: shapes.boxes("dining_table", 1.6, 2.0, 0.75, s) for s in shapes.STYLES}
    # cottage: 2 x 2 chairs; medieval: a bench on each side, as long as the table
    assert seats(table["cottage"], 0.47) == (4, pytest.approx(0.42))
    assert seats(table["medieval"], 0.45) == (2, pytest.approx(1.5))
    assert seats(table["medieval"], 0.47)[0] == 0
    # modern: slim metal legs and chairs; fantasy: a crest on every chair back
    assert any(m == "modern_metal" and b[0] - a[0] <= 0.03 + 1e-6 for m, a, b in table["modern"])
    assert sum(1 for m, a, b in table["fantasy"] if abs(b[2] - 0.9) < 1e-6) == 4
    # beds: medieval posts + footboard, modern upholstered headboard on a plinth
    bed = {s: shapes.boxes("bed", 1.6, 2.0, 0.55, s) for s in shapes.STYLES}
    assert sum(1 for m, a, b in bed["medieval"] if m == "medieval_dark_wood") == 4
    assert any(m == "modern_fabric" and a[1] == -1.0 for m, a, b in bed["modern"])
    assert len([m for m, _, _ in bed["fantasy"] if m in ("fantasy_dark_wood", "fantasy_fabric")]) >= 3
    # a medieval sofa is a wooden settle; a modern one stands on 4 metal legs
    assert sum(1 for m, _, _ in shapes.boxes("sofa", 2, 0.9, 0.8, "medieval") if m == "medieval_wood") == 2
    assert sum(1 for m, _, _ in shapes.boxes("sofa", 2, 0.9, 0.8, "modern") if m == "modern_metal") == 4
    # a modern wardrobe has no handles; a medieval one has iron straps
    assert not any(m == "modern_metal" for m, _, _ in shapes.boxes("wardrobe", 1.2, 0.6, 2.0, "modern"))
    assert sum(1 for m, _, _ in shapes.boxes("wardrobe", 1.2, 0.6, 2.0, "medieval") if m == "medieval_metal") == 4


def furnished_cottage():
    h = House.load(os.path.join(EXAMPLES, "cottage.json"))
    h, _ = commands.execute(h, [{"action": "auto_furnish"}, {"action": "move_furniture", "item": "coffee_table",
                                                             "room": "salon", "dx": 0.2}], EXAMPLES)
    return h


def test_the_layout_is_the_same_in_every_style_and_one_undo_brings_the_style_back():
    h = furnished_cottage()
    before = layout.furnish(h).to_dict()
    history = commands.History()
    for style in OTHERS:
        h2, changes = commands.execute(h, [{"action": "modify_house", "style": style}], EXAMPLES)
        assert h2.style == style and changes
        assert layout.furnish(h2).to_dict() == before, style  # the same pieces, same places
        assert [r.furniture for f in h2.floors for r in f.rooms] == [r.furniture for f in h.floors for r in f.rooms]
        history.push(h, "modify_house")
        back, names = history.back(h2)
        assert names == ["modify_house"] and back.style == h.style and back.to_dict() == h.to_dict()


def test_a_house_in_any_style_round_trips_with_its_furniture():
    h = furnished_cottage()
    for style in OTHERS:
        h2, _ = commands.execute(h, [{"action": "modify_house", "style": style}], EXAMPLES)
        data = h2.to_dict()
        assert "style" not in str([r.get("furniture") for f in data["floors"] for r in f["rooms"]])
        again = House.from_dict(data)
        again.validate()
        assert again.to_dict() == data
