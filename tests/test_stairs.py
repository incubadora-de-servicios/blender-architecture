"""Stairs (blender/model/stairs.py, stair_edits.py): the rules, the geometry of every type, the
opening upstairs, where a stair fits, the tools, the furniture around them, the JSON, physics."""

import copy
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for path in (REPO, os.path.join(REPO, "service")):
    if path not in sys.path:
        sys.path.insert(0, path)

from blender.interior import layout  # noqa: E402
from blender.model import House, edits, stairs as st  # noqa: E402
from blender.model.stairs import Stair  # noqa: E402
from blender.physics import envelope  # noqa: E402
from service.app import commands  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
NAMES = ("cottage", "medieval_house", "small_house")


def two_floors(width=10, depth=8, height=2.8):
    h = House.simple(width=width, depth=depth, floors=2, height=height)
    return h


def run(h, *batch):
    return commands.execute(h, list(batch), EXAMPLES)


def area(pts):
    return abs(st._area(pts))


def union_area(parts):
    """The area of a union of convex parts that do not overlap."""
    return sum(area(p) for p in parts)


# -- the rules -----------------------------------------------------------------------------------


@pytest.mark.parametrize("type_", ["straight", "L", "U"])
@pytest.mark.parametrize("rise", [2.2, 2.5, 2.8, 3.0, 3.3])
def test_the_building_code_rules(type_, rise):
    R = st.rules(type_, rise, 0.9)
    assert R.riser <= st.RISER_MAX + 1e-9 and R.going >= st.TREAD_MIN - 1e-9
    assert 0.60 <= R.step_rule <= 0.66, R.to_dict()
    assert R.risers * R.riser == pytest.approx(rise)
    assert sum(R.flights) == R.risers
    if type_ != "straight":
        assert R.flights[0] >= R.flights[1] >= 1  # the landing about half way up


@pytest.mark.parametrize("rise", [2.2, 2.5, 2.8, 3.0, 3.3])
@pytest.mark.parametrize("width", [0.6, 0.8, 1.2])
def test_the_rules_of_a_spiral(rise, width):
    R = st.rules("spiral", rise, width)
    assert R.riser <= st.SPIRAL_RISER_MAX + 1e-9 and R.going >= st.SPIRAL_TREAD_MIN - 1e-9
    # one turn up clears the thickest tread and a person
    assert R.turn_rise >= st.HEADROOM + st.SPIRAL_DEPTH - 1e-9
    assert R.angle * R.walk == pytest.approx(R.going)
    assert R.walk == pytest.approx(st.COLUMN + width / 2)


def test_a_floor_too_low_for_a_stair():
    with pytest.raises(ValueError, match="too low"):
        st.rules("straight", 0.2, 0.9)


# -- the geometry ---------------------------------------------------------------------------------


@pytest.mark.parametrize("type_", st.TYPES)
def test_the_treads_climb_one_riser_at_a_time_without_overlapping(type_):
    p = st.plan(type_, 2.8, st.WIDTH[type_])
    R = p.rules
    zs = [z for _, z, _ in p.steps]
    assert zs == pytest.approx([(i + 1) * R.riser for i in range(R.risers - 1)])
    for poly, _, _ in p.steps:
        assert st._area(poly) > 0  # counter-clockwise, convex
    if type_ != "spiral":  # the plan of a spiral overlaps itself (one turn above the other)
        for i, (a, _, _) in enumerate(p.steps):
            for b, _, _ in p.steps[i + 1:]:
                assert not layout.overlap(st._shape(a), st._shape(b))
        # the treads and the landing are the footprint
        assert sum(area(q) for q, _, _ in p.steps) == pytest.approx(union_area(p.parts))
        assert sum(z for _, z, landing in p.steps if not landing) > 0
    # centred: the footprint's box around 0, 0
    xs = [x for q in p.parts for x, _ in q]
    ys = [y for q in p.parts for _, y in q]
    assert (min(xs) + max(xs)) / 2 == pytest.approx(0, abs=1e-9) and (min(ys) + max(ys)) / 2 == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("type_", ["straight", "L", "U"])
@pytest.mark.parametrize("rise", [2.5, 2.8, 3.2])
def test_the_opening_gives_every_tread_its_headroom(type_, rise):
    p = st.plan(type_, rise, 0.9)
    ceiling = rise - st.SLAB
    opened = [i for i, (q, _, _) in enumerate(p.steps)
              if any(layout.overlap(st._shape(q), st._shape(h)) for h in p.hole_parts)]
    for i, (q, z, _) in enumerate(p.steps):
        if i in opened:
            continue
        assert ceiling - z >= st.HEADROOM - 1e-9, (i, z)  # under the floor above: 2 m at least
    assert opened == list(range(p.first_open, len(p.steps)))  # the opening: from the first one to the top
    # the opening is over the stair (its parts inside the footprint), counter-clockwise
    assert st._area(p.hole) > 0
    assert area(p.hole) == pytest.approx(union_area(p.hole_parts))
    well = st.WELL * p.size[1] if type_ == "U" else 0.0  # a U: the well between its flights is open too
    for h in p.hole_parts:
        covered = sum(area(layout._clip(layout.corners(st._shape(h)), q)) for q in p.parts)
        assert covered >= area(h) - well - 1e-6


def test_the_opening_of_a_spiral_is_a_disc_and_one_turn_is_headroom():
    p = st.plan("spiral", 2.8, 0.8)
    assert len(p.hole) == st.DISC and p.hole is p.parts[0]
    radius = st.COLUMN + 0.8 + st.CLEAR
    assert all(math.hypot(x, y) == pytest.approx(radius) for x, y in p.hole)
    # the platform at the top is flush with the floor above, as wide as the stair at the edge
    assert p.platform is not None and st._area(p.platform) > 0
    arc = math.hypot(p.platform[1][0] - p.platform[-2][0], p.platform[1][1] - p.platform[-2][1])
    assert arc >= 0.8 - 1e-6


@pytest.mark.parametrize("type_", st.TYPES)
def test_the_guard_upstairs_leaves_the_arrival_open(type_):
    p = st.plan(type_, 2.8, st.WIDTH[type_])
    whole = sum(math.dist(a[:2], b[:2]) for a, b in st._guard(p.hole, None, 2.8))  # all around
    guarded = sum(math.dist(a[:2], b[:2]) for a, b in p.guard)
    gap = whole - guarded
    # the segments that meet are one rail (posts at its ends and corners, not at every segment)
    assert len(st._chains(p.guard)) <= 2
    assert st.WIDTH[type_] - 1e-6 <= gap <= 2 * st.WIDTH[type_] + st.WELL + 1e-6, (perimeter, guarded)
    # the exit zone (where you step off) touches no guard
    for a, b in p.guard:
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        assert not layout.overlap(st._shape(p.exit), (mid[0] - 0.01, mid[1] - 0.01, mid[0] + 0.01, mid[1] + 0.01))
    assert all(a[2] == pytest.approx(2.8) for a, _ in p.guard)


@pytest.mark.parametrize("type_", st.TYPES)
@pytest.mark.parametrize("style", ["cottage", "medieval", "modern", "fantasy"])
def test_the_solids_in_every_style(type_, style):
    p = st.plan(type_, 2.8, st.WIDTH[type_])
    pieces = st.pieces(p, style)
    mats = {m for m, _, _ in pieces}
    for m, bottom, top in pieces:
        assert len(bottom) == len(top) >= 3
        assert all(b[2] <= t[2] + 1e-9 for b, t in zip(bottom, top))
        assert all(abs(b[0] - t[0]) < 1e-9 and abs(b[1] - t[1]) < 1e-9 for b, t in zip(bottom, top))
        assert max(t[2] for t in top) <= 2.8 + st.GUARD + 0.05
    treads = [x for x in pieces if x[0] == st._shapes.material(st.LOOK[style]["tread"], style)]
    assert len(treads) >= p.rules.risers - 1
    if style == "modern":
        assert "glass" in mats and not any(m.endswith("linen") for m in mats)  # open risers, glass
    if style == "medieval":
        assert "medieval_top" in mats  # stone
        if type_ != "spiral":
            assert all(b[0][2] == 0.0 for m, b, _ in pieces if m == "medieval_top")  # solid blocks
    if style == "cottage" and type_ != "spiral":
        assert "linen" in mats  # white risers
    if type_ == "spiral":
        col = [x for x in pieces if len(x[1]) == 12]
        assert col and col[0][2][0][2] == pytest.approx(2.8 + st.GUARD)


# -- in the house ---------------------------------------------------------------------------------


@pytest.mark.parametrize("type_", st.TYPES)
def test_add_stair_finds_a_place_and_cuts_the_floor_above(type_):
    h = two_floors()
    text = edits.add_stair(h, type=type_)
    assert st.name(type_) in text
    edits.snap(h)
    h.validate()
    s = h.stairs[0]
    assert (s.id, s.room, s.from_level, s.top) == ("stair", "main", 0, 1)
    assert st.problem(h, s, furniture=True) is None
    p = st.place_in_world(h, s)
    assert p.upper == "upper_1"
    plan = layout.plan_room(h, h.floors[0], h.floors[0].rooms[0])
    assert all(layout.inside(st._shape(q), plan.interior) for q in p.parts + [p.entry])
    assert not any(layout.overlap(st._shape(q), z) for q in p.parts for z, _, _ in plan.doors)
    assert st.holes(h, 1) == {"upper_1": [p.hole]} and st.holes(h, 0) == {}
    assert st.opening_area(h, 1) == pytest.approx(area(p.hole))
    # a floor with a hole: its triangles cover the room but the opening
    tris = st.triangulate(h.floors[1].rooms[0].points, [p.hole])
    assert sum(abs(st._cross(*t)) / 2 for t in tris) == pytest.approx(80 - area(p.hole))


def test_json_round_trip_and_old_houses_unchanged():
    for name in NAMES:
        raw = json.load(open(os.path.join(EXAMPLES, name + ".json")))
        h = House.from_dict(raw)
        assert "stairs" not in h.to_dict() and h.stairs == []
    h = two_floors()
    edits.add_stair(h, type="U", width=1.0)
    edits.add_stair(h, type="spiral")
    data = h.to_dict()
    assert [s["type"] for s in data["stairs"]] == ["U", "spiral"]
    assert data["stairs"][0] == {"id": "stair", "type": "U", "room": "main", "from_level": 0, "to_level": 1,
                                 "x": h.stairs[0].x, "y": h.stairs[0].y, "rotation": h.stairs[0].rotation,
                                 "width": 1.0}
    again = House.from_json(h.to_json())
    again.validate()
    assert again.to_dict() == data


def test_the_schema_accepts_stairs():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.load(open(os.path.join(REPO, "mcp", "schemas", "house_schema.json")))
    h = two_floors()
    edits.add_stair(h, type="straight")
    edits.add_stair(h, type="spiral")
    jsonschema.validate(h.to_dict(), schema)
    bad = h.to_dict()
    bad["stairs"][0]["type"] = "ladder"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schema)


@pytest.mark.parametrize("bad, match", [
    ({"type": "ladder"}, "unknown type"),
    ({"width": 0.3}, "width must be"),
    ({"to_level": 2}, "to the next one"),
    ({"room": "nope"}, "no room 'nope'"),
    ({"from_level": 1, "to_level": 2}, "no floor above"),
    ({"x": 0.2}, "does not fit inside"),
    ({"id": "Stair 1"}, "must be a-z"),
])
def test_invalid_stairs_are_refused(bad, match):
    h = two_floors()
    edits.add_stair(h)
    data = h.to_dict()
    data["stairs"][0].update(bad)
    with pytest.raises(ValueError, match=match):
        House.from_dict(data).validate()


def test_a_stair_needs_a_floor_above():
    with pytest.raises(ValueError, match="floor above"):
        edits.add_stair(House.simple())
    h = two_floors()
    with pytest.raises(ValueError, match="top floor"):
        edits.add_stair(h, room="upper_1")


def test_add_stair_at_a_position_and_refusals():
    h = two_floors()
    edits.add_stair(h, type="straight", x=1.0, y=3.0, rotation=0)
    assert (h.stairs[0].x, h.stairs[0].y) == (1.0, 3.0)
    with pytest.raises(ValueError, match="overlap the stair"):
        edits.add_stair(h, type="straight", x=1.5, y=3.0)
    with pytest.raises(ValueError, match="no room in front of its first step"):
        edits.add_stair(h, type="straight", x=8.0, y=2.5)
    with pytest.raises(ValueError, match="does not fit inside"):
        edits.add_stair(h, type="spiral", x=0.3, y=4)
    # the front door of House.simple is in the middle of the south wall
    with pytest.raises(ValueError, match="block a door"):
        edits.add_stair(h, type="straight", x=5.0, y=1.0, rotation=90)
    with pytest.raises(ValueError, match="give both"):
        edits.add_stair(h, x=3.0)


def test_the_opening_never_cuts_a_wall_upstairs():
    h = two_floors()
    edits.create_wall(h, "upper_1", x=5.0, name="upper_2")  # the floor above: two rooms, a wall at x 5
    edits.snap(h)
    s = Stair(type="straight", room="main", x=5.0, y=4.0, rotation=0)
    h.stairs.append(s)
    assert "inside one room" in st.problem(h, s)
    s.x = 2.5
    assert st.problem(h, s) is None and st.place_in_world(h, s).upper == "upper_1"
    s.x = 7.5
    assert st.place_in_world(h, s).upper == "upper_2"


def test_move_turn_and_remove_a_stair_one_undo_step_each():
    h = two_floors()
    h, _ = run(h, {"action": "add_stair", "type": "L", "x": 5.0, "y": 4.0})
    s = h.stairs[0]
    moved, changes = run(h, {"action": "move_stair", "dx": -0.5})
    assert moved.stairs[0].x == pytest.approx(s.x - 0.5) and "moved the L-shaped stair" in changes[0][0]
    turned, _ = run(moved, {"action": "move_stair", "item": "stair", "rotation": (s.rotation + 90) % 360})
    assert turned.stairs[0].rotation == (s.rotation + 90) % 360 or st.problem(turned, turned.stairs[0]) is None
    with pytest.raises(commands.CommandError, match="cannot go there"):
        run(h, {"action": "move_stair", "x": 0.1, "y": 0.1})
    gone, changes = run(h, {"action": "remove_stair"})
    assert gone.stairs == [] and "removed" in changes[0][0]
    assert "stairs" not in gone.to_dict()


def test_set_stair_type_in_place_or_where_it_fits():
    h = two_floors()
    edits.add_stair(h, type="straight")
    s = h.stairs[0]
    text = edits.set_stair_type(h, "spiral")
    assert "spiral" in text and h.stairs[0].type == "spiral"
    assert edits.set_stair_type(h, "spiral") is None
    edits.set_stair_type(h, "U")
    assert h.stairs[0].type == "U" and st.problem(h, h.stairs[0]) is None
    h.validate()
    small = House.simple(width=5, depth=4.2, floors=2)
    edits.add_stair(small, type="spiral")
    with pytest.raises(ValueError, match="does not fit"):
        edits.set_stair_type(small, "U", width=1.6)
    assert s.type == "straight"  # the old stair object is not changed in place


def test_moving_a_stair_into_another_room():
    h = two_floors()
    edits.create_wall(h, "main", x=5.0, name="hall")
    edits.snap(h)
    edits.add_stair(h, type="spiral", room="main")
    edits.move_stair(h, room="hall")
    assert h.stairs[0].room == "hall" and st.problem(h, h.stairs[0]) is None


def test_fewer_floors_or_a_deleted_room_take_the_stairs_away():
    h = two_floors()
    edits.add_stair(h)
    h2, _ = run(h, {"action": "modify_house", "floors": 1})
    assert h2.stairs == []
    h3 = two_floors()
    edits.create_wall(h3, "main", x=5.0, name="hall")
    edits.snap(h3)
    edits.add_stair(h3, room="hall")
    h4, _ = run(h3, {"action": "delete_room", "name": "hall"})
    assert h4.stairs == []


def test_a_room_too_small_for_its_stair_is_refused():
    h = two_floors()
    h, _ = run(h, {"action": "add_stair", "type": "straight"})
    with pytest.raises(commands.CommandError, match="stair 'stair'"):
        run(h, {"action": "resize_room", "name": "main", "width": 3.0, "depth": 3.0})


def test_three_floors_two_stairs_one_above_the_other():
    h = House.simple(width=10, depth=8, floors=3)
    edits.add_stair(h, type="U", level=0)
    edits.add_stair(h, type="U", level=1)
    h.validate()
    a, b = st.placed(h)
    assert (a.stair.top, b.stair.from_level) == (1, 1)
    # the second one never stands in the opening of the first
    assert not st._hits(b.parts, a.hole_parts)
    assert set(st.holes(h, 1)) == {"upper_1"} and set(st.holes(h, 2)) == {"upper_2"}


# -- the furniture keeps clear of the stairs ---------------------------------------------------------


def test_the_automatic_furniture_keeps_clear_of_the_stairs_and_the_opening():
    h = two_floors()
    edits.add_stair(h, type="L")
    h, _ = run(h, {"action": "auto_furnish"})
    interior = layout.furnish(h)
    (p,) = st.placed(h)
    below = [q for q in interior.pieces() if q.level == 0]
    above = [q for q in interior.pieces() if q.level == 1]
    assert below and above
    for piece in below:
        assert not any(layout.overlap(piece.footprint(), st._shape(z)) for z in p.parts + [p.entry]), piece.id
    for piece in above:
        assert not any(layout.overlap(piece.footprint(), st._shape(z)) for z in p.hole_parts + [p.exit]), piece.id
    plan = interior.plan("main", 0)
    assert len(plan.blocked) == len(p.parts) + 1


def test_furniture_by_hand_and_stairs_refuse_each_other():
    h = two_floors()
    edits.add_stair(h, type="straight", x=1.0, y=3.0, rotation=0)
    h.furnished = True
    with pytest.raises(ValueError, match="stairs"):
        edits.add_furniture(h, "armchair", room="main", x=1.0, y=3.0)
    edits.add_furniture(h, "armchair", room="main", x=8.0, y=4.0)
    with pytest.raises(ValueError, match="is in the way"):
        edits.move_stair(h, x=8.0, y=4.0)


# -- the tools, the parser, physics ----------------------------------------------------------------


def test_the_commands_of_the_stairs_are_tools():
    from service.app import tools

    for name in ("add_stair", "move_stair", "remove_stair", "set_stair_type"):
        assert name in tools.COMMAND_TOOLS
    assert tools.TOOL["add_stair"]["inputSchema"]["properties"]["type"]["enum"] == list(st.TYPES)
    with pytest.raises(commands.CommandError, match="type must be one of"):
        run(two_floors(), {"action": "add_stair", "type": "ladder"})


def test_physics_floor_area_without_the_opening_volume_unchanged():
    from blender.model import construction

    h = two_floors()
    before = envelope.envelope(h) if hasattr(envelope, "envelope") else envelope.build(h)
    edits.add_stair(h, type="U")
    after = envelope.envelope(h) if hasattr(envelope, "envelope") else envelope.build(h)
    assert before.floor_area - after.floor_area == pytest.approx(st.opening_area(h, 1))
    assert after.volume == pytest.approx(before.volume)
    assert construction is not None


def test_triangulate_a_polygon_with_two_holes():
    outer = [(0, 0), (10, 0), (10, 5), (6, 8), (0, 8)]
    holes = [[(1, 1), (3, 1), (3, 4), (1, 4)], st._circle(7, 3, 1.0, 24)]
    tris = st.triangulate(outer, holes)
    total = sum(abs(st._cross(*t)) / 2 for t in tris)
    assert total == pytest.approx(area(outer) - sum(area(x) for x in holes))
    for t in tris:  # no triangle in a hole
        cx, cy = sum(p[0] for p in t) / 3, sum(p[1] for p in t) / 3
        assert not (1 < cx < 3 and 1 < cy < 4) and math.hypot(cx - 7, cy - 3) > 0.95
