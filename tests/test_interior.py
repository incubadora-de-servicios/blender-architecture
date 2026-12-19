"""The interior layer (blender/interior/): room kinds, the automatic layout, the furniture tools.

Pure Python: no Blender (tests/test_interior_blender.py builds the meshes)."""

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

from blender.interior import catalogue as cat  # noqa: E402
from blender.interior import layout, shapes  # noqa: E402
from blender.model import Door, Floor, Furniture, House, Room, Window, edits  # noqa: E402
from service.app import commands  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
NAMES = ("cottage", "medieval_house", "small_house")


def example(name):
    return House.load(os.path.join(EXAMPLES, name + ".json"))


def run(h, *batch):
    out, changes = commands.execute(h, list(batch), EXAMPLES)
    return out, changes


def furnished(name):
    return run(example(name), {"action": "auto_furnish"})[0]


def one_room(width, depth, kind=None, doors=(), windows=()):
    """A house of one room (kind) with doors / windows on its sides: (side, position)."""
    h = House.simple(width=width, depth=depth)
    f = h.floors[0]
    f.rooms[0].kind = kind
    f.doors, f.windows = [], []
    for side, at in doors:
        f.doors.append(Door(wall="L0_main:%s" % side, position=at))
    for side, at in windows:
        f.windows.append(Window(wall="L0_main:%s" % side, position=at))
    h.furnished = True
    h.validate()
    return h


def check_plan(plan):
    """Every piece where the rules say: inside, not overlapping, no door blocked, windows free."""
    for p in plan.pieces:
        others = [q for q in plan.pieces if q is not p]
        alone = layout.RoomPlan(plan.room, plan.level, plan.kind, plan.base, plan.interior, plan.sides,
                                plan.doors, plan.windows, others)
        assert alone.problem(p) is None, (plan.name, p.id, alone.problem(p))


# -- kinds ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name, kind", [
    ("cocina", "kitchen"), ("Cocina_2", "kitchen"), ("kitchen", "kitchen"), ("dormitorio_3", "bedroom"),
    ("bedroom_1", "bedroom"), ("habitacion", "bedroom"), ("baño", "bathroom"), ("aseo", "bathroom"),
    ("salon", "living"), ("main", "living"), ("hall", "living"), ("solar", "bedroom"),
    ("upper_1", "bedroom"), ("recibidor", "hall"), ("entrance", "hall"), ("garaje", "garage"),
    ("despacho", "office"), ("study", "office"), ("trastero", "storage"), ("despensa", "storage"),
    ("porche", "porch"), ("comedor", "dining"), ("room_3", "living"), ("dormitorio_bano", "bedroom"),
])
def test_kind_from_the_name(name, kind):
    assert cat.kind_of(name) == kind


def test_an_explicit_kind_wins():
    assert cat.kind_of("cocina", "office") == "office"


def test_every_kind_has_rules_and_every_palette_type_exists():
    for kind in cat.KINDS:
        assert kind in layout._RULES and kind in cat.KIND_TYPES
        assert set(cat.KIND_TYPES[kind]) <= set(cat.TYPES)


def test_every_type_has_boxes_inside_its_height():
    for t, s in cat.TYPES.items():
        boxes = shapes.boxes(t, s.width, s.depth, s.height)
        assert boxes, t
        for mat, a, b in boxes:
            assert mat in shapes.MATERIALS, (t, mat)
            assert all(b[i] > a[i] for i in range(3)), (t, a, b)
            assert a[2] >= -1e-9


def test_rotate_turns_the_footprint():
    box = ("wood", (-1.0, -0.5, 0.0), (1.0, 0.5, 1.0))
    assert shapes.rotate(box, 0, 5, 5)[1:] == ((4.0, 4.5, 0.0), (6.0, 5.5, 1.0))
    assert shapes.rotate(box, 90, 5, 5)[1:] == ((4.5, 4.0, 0.0), (5.5, 6.0, 1.0))
    # the front (+y) of a piece turned 90 faces west: its back is against an east wall
    assert layout.turn(0, 1, 90) == (-1, 0) and layout.turn(0, 1, 270) == (1, 0)


# -- the automatic layout ------------------------------------------------------------------


def test_an_unfurnished_house_has_no_furniture():
    for name in NAMES:
        assert layout.furnish(example(name)).pieces() == []


@pytest.mark.parametrize("name", NAMES)
def test_every_example_furnishes_without_breaking_a_rule(name):
    h = furnished(name)
    interior = layout.furnish(h)
    assert interior.pieces()
    for plan in interior.plans:
        check_plan(plan)
    wanted = {"living": {"sofa"}, "kitchen": {"sink", "stove", "fridge"}, "bedroom": {"bed"}}
    for plan in interior.plans:
        types = {p.type for p in plan.pieces} | ({"bed"} if any(p.type == "bed_single" for p in plan.pieces) else set())
        assert wanted.get(plan.kind, set()) <= types, (name, plan.name, types, plan.missing)


def test_the_layout_is_deterministic_and_survives_the_json_round_trip():
    h = furnished("cottage")
    a = layout.furnish(h).to_dict()
    assert layout.furnish(copy.deepcopy(h)).to_dict() == a
    assert layout.furnish(House.from_json(h.to_json())).to_dict() == a


def test_bedroom_bed_against_the_wall_opposite_the_door_with_nightstands_and_wardrobe():
    h = one_room(4.0, 3.6, "bedroom", doors=[("south", 0.2)], windows=[("east", 0.5)])
    plan = layout.furnish(h).plans[0]
    bed = next(p for p in plan.pieces if p.type == "bed")
    assert bed.rotation == 180 and bed.footprint()[3] == pytest.approx(plan.interior[3] - layout.GAP)
    assert sum(p.type == "nightstand" for p in plan.pieces) == 2
    assert any(p.type == "wardrobe" for p in plan.pieces)
    assert not plan.missing


def test_a_small_bedroom_gets_a_single_bed():
    plan = layout.furnish(one_room(2.6, 3.0, "bedroom", doors=[("south", 0.3)])).plans[0]
    assert [p.type for p in plan.pieces][0] == "bed_single"
    tiny = layout.furnish(one_room(2.4, 2.6, "bedroom", doors=[("south", 0.3)])).plans[0]
    assert "bed" in tiny.missing  # 2 m of bed and 0.6 m in front of it do not fit


def test_what_does_not_fit_is_reported():
    plan = layout.furnish(one_room(2.0, 2.0, "garage", doors=[("south", 0.5)])).plans[0]
    assert "car" in plan.missing and not any(p.type == "car" for p in plan.pieces)


def test_a_small_bathroom_gets_a_shower_and_a_large_one_a_bath():
    small = layout.furnish(one_room(2.2, 2.4, "bathroom", doors=[("south", 0.25)])).plans[0]
    assert {"shower", "toilet", "washbasin"} <= {p.type for p in small.pieces}, small.missing
    cramped = layout.furnish(one_room(1.8, 2.0, "bathroom", doors=[("south", 0.5)])).plans[0]
    assert "shower" in cramped.missing  # the swing of the door takes the middle of the room
    large = layout.furnish(one_room(2.6, 2.4, "bathroom", doors=[("south", 0.3)])).plans[0]
    assert "bathtub" in {p.type for p in large.pieces}


def test_kitchen_sink_under_the_window_and_an_island_only_when_big():
    plan = layout.furnish(one_room(5.0, 4.4, "kitchen", doors=[("south", 0.2)], windows=[("north", 0.5)])).plans[0]
    sink = next(p for p in plan.pieces if p.type == "sink")
    assert sink.rotation == 180 and abs(sink.x - 2.5) < 0.3  # centred on the window, north wall
    assert any(p.type == "island" for p in plan.pieces)
    assert any(p.type == "counter" for p in plan.pieces)
    small = layout.furnish(one_room(2.8, 2.6, "kitchen", doors=[("south", 0.3)])).plans[0]
    assert not any(p.type == "island" for p in small.pieces)


def test_living_sofa_faces_the_window_with_a_table_in_front():
    plan = layout.furnish(one_room(5.0, 4.5, "living", doors=[("east", 0.3)], windows=[("south", 0.5)])).plans[0]
    sofa = next(p for p in plan.pieces if p.type == "sofa")
    table = next(p for p in plan.pieces if p.type == "coffee_table")
    assert sofa.rotation == 180  # against the north wall, its front to the south window
    assert table.y < sofa.y and abs(table.x - sofa.x) < 1e-6
    assert any(p.type == "tv_unit" and p.rotation == 0 for p in plan.pieces)


def test_door_swings_and_window_fronts_stay_clear():
    h = one_room(3.0, 3.0, "storage", doors=[("south", 0.5)], windows=[("north", 0.5)])
    plan = layout.furnish(h).plans[0]
    door = plan.doors[0][0]
    window = plan.windows[0][0]
    for p in plan.pieces:
        assert not layout.overlap(p.footprint(), door)
        assert p.height <= 0.91 or not layout.overlap(p.footprint(), window)


def test_room_kind_other_has_no_furniture():
    plan = layout.furnish(one_room(4, 4, "other")).plans[0]
    assert plan.pieces == [] and plan.missing == []


def test_the_layout_follows_a_resized_room():
    h = furnished("cottage")
    before = {p.id: (p.x, p.y) for p in layout.furnish(h).plan("cocina").pieces}
    h2, _ = run(h, {"action": "resize_room", "name": "cocina", "width_delta": 1.0, "push": True})
    after = layout.furnish(h2).plan("cocina")
    check_plan(after)
    assert {p.id: (p.x, p.y) for p in after.pieces} != before


# -- interior doors ------------------------------------------------------------------------


def test_auto_furnish_adds_the_interior_doors_a_room_needs():
    h, changes = run(example("cottage"), {"action": "auto_furnish"})
    assert "interior doors" in changes[0][0]
    f = h.floors[0]
    walls = {w.id: w for w in f.walls()}
    inner = [d for d in f.doors if not walls[d.wall].exterior]
    assert len(inner) == 2
    linked = {r for d in inner for r in walls[d.wall].rooms}
    assert linked == {"salon", "cocina", "dormitorio"}
    # again: nothing more to connect
    h2, changes = run(h, {"action": "auto_furnish"})
    assert len(h2.floors[0].doors) == len(f.doors) and "interior doors" not in changes[0][0]


def test_auto_furnish_without_doors():
    h, _ = run(example("cottage"), {"action": "auto_furnish", "doors": False})
    assert len(h.floors[0].doors) == 1


def test_an_upper_floor_starts_from_its_largest_room():
    h = example("medieval_house")
    edits.create_wall(h, "solar", x=5.0, name="chamber")
    edits.snap(h)
    h2, _ = run(h, {"action": "auto_furnish"})
    upper = h2.floor(1)
    assert len(upper.doors) == 1


# -- the tools -----------------------------------------------------------------------------


def test_add_furniture_where_it_fits_best_and_keeps_the_other_pieces():
    h = furnished("cottage")
    auto = [p.id for p in layout.furnish(h).plan("salon").pieces]
    h2, changes = run(h, {"action": "add_furniture", "type": "armchair", "room": "salon"})
    room = h2.floors[0].room("salon")
    assert room.furniture is not None and [p.id for p in room.furniture][:len(auto)] == auto
    assert room.furniture[-1].type == "armchair" and "armchair" in changes[0][0]
    assert h2.floors[0].room("cocina").furniture is None  # the other rooms stay automatic
    check_plan(layout.furnish(h2).plan("salon"))


def test_add_furniture_without_a_room_finds_one_of_its_kind():
    h2, changes = run(furnished("cottage"), {"action": "add_furniture", "type": "desk"})
    assert "dormitorio" in changes[0][0]


def test_add_furniture_at_a_place_is_checked():
    h = furnished("cottage")
    with pytest.raises(commands.CommandError, match="does not fit there"):
        run(h, {"action": "add_furniture", "type": "wardrobe", "room": "salon", "x": 0.1, "y": 3.0})
    with pytest.raises(commands.CommandError, match="no room for a car"):
        run(h, {"action": "add_furniture", "type": "car", "room": "dormitorio"})


def test_add_furniture_to_an_unfurnished_house_furnishes_only_that_room():
    h2, _ = run(example("cottage"), {"action": "add_furniture", "type": "bed", "room": "dormitorio"})
    assert h2.furnished
    rooms = {r.name: r.furniture for r in h2.floors[0].rooms}
    assert rooms["salon"] == [] and rooms["cocina"] == [] and [p.type for p in rooms["dormitorio"]] == ["bed"]


def test_move_furniture_by_id_or_type_and_turn_it():
    h = furnished("cottage")
    wardrobe = next(p for p in layout.furnish(h).plan("dormitorio").pieces if p.type == "wardrobe")
    h2, changes = run(h, {"action": "move_furniture", "item": "wardrobe", "dy": 0.5})
    moved = next(p for p in layout.furnish(h2).plan("dormitorio").pieces if p.id == "wardrobe")
    assert moved.y == pytest.approx(wardrobe.y + 0.5) and moved.x == pytest.approx(wardrobe.x)
    h3, _ = run(h, {"action": "move_furniture", "item": "plant", "room": "salon", "rotation": 90})
    assert next(p for p in h3.floors[0].room("salon").furniture if p.id == "plant").rotation == 90


def test_move_furniture_refuses_a_place_where_it_does_not_fit():
    h = furnished("cottage")
    bed = next(p for p in layout.furnish(h).plan("dormitorio").pieces if p.type == "bed")
    room = h.floors[0].room("dormitorio")
    # a nightstand moved on its own (its bed stays): onto its bed
    with pytest.raises(commands.CommandError, match="does not fit there: it would overlap the double bed"):
        run(h, {"action": "move_furniture", "item": "nightstand", "room": "dormitorio",
                "x": round(bed.x - room.x, 3), "y": round(bed.y - room.y, 3)})
    with pytest.raises(commands.CommandError, match="double bed does not fit there"):
        run(h, {"action": "move_furniture", "item": "bed", "dx": -30.0})
    with pytest.raises(commands.CommandError, match="inside the room"):
        run(h, {"action": "move_furniture", "item": "wardrobe", "dx": 2.0})


def test_companions_may_share_their_free_space_after_an_edit():
    h = furnished("cottage")
    h2, _ = run(h, {"action": "move_furniture", "item": "coffee_table", "room": "salon", "dx": 0.1})
    table = next(p for p in h2.floors[0].room("salon").furniture if p.id == "coffee_table")
    assert table.parent == "sofa"


# -- groups: a piece and the pieces that go with it (parent) -----------------------------------


def grouped():
    """One room 7 x 6 (inside 0.125..6.875 x 0.125..5.875) placed by hand: a bed (footprint
    1.7..3.3 x 1.5..3.5) with two nightstands, a small plant on the west nightstand (a
    grandchild), and a wardrobe on its own (footprint 4.9..6.1 x 0.3..0.9, free space to 1.6)."""
    h = one_room(7, 6, "other")
    h.floors[0].rooms[0].furniture = [
        Furniture(type="bed", id="bed", x=2.5, y=2.5),
        Furniture(type="nightstand", id="nightstand", x=1.45, y=1.7, parent="bed"),
        Furniture(type="nightstand", id="nightstand_2", x=3.55, y=1.7, parent="bed"),
        Furniture(type="plant", id="plant", x=1.45, y=1.1, width=0.3, depth=0.3, height=0.3, parent="nightstand"),
        Furniture(type="wardrobe", id="wardrobe", x=5.5, y=0.6),
    ]
    h.validate()
    for p in layout.furnish(h).pieces():  # it is a valid room to begin with
        assert layout.furnish(h).plans[0].problem(p) is None, p.id
    return h


def places(h):
    return {p.id: (p.x, p.y, p.rotation, p.parent) for p in h.floors[0].rooms[0].furniture}


def test_a_group_is_a_piece_its_children_and_theirs():
    pieces = layout.furnish(grouped()).plans[0].pieces
    assert [p.id for p in layout.group(pieces, "bed")] == ["bed", "nightstand", "nightstand_2", "plant"]
    assert [p.id for p in layout.group(pieces, "nightstand")] == ["nightstand", "plant"]
    assert [p.id for p in layout.group(pieces, "wardrobe")] == ["wardrobe"]
    assert layout.group(pieces, "nope") == []
    a, b = (layout.Piece("r", 0, i, "plant", 1, 1, 0, 0.3, 0.3, 0.3, parent=o) for i, o in (("a", "b"), ("b", "a")))
    assert [p.id for p in layout.group([a, b], "a")] == ["a", "b"]  # a loop of parents ends


def test_moving_a_piece_moves_its_group():
    h = grouped()
    h2, changes = run(h, {"action": "move_furniture", "item": "bed", "dx": 0.5, "dy": 0.3})
    assert changes == [["bed of main at (3, 2.8) with its nightstand, nightstand, plant"]]  # one change: one undo
    got = places(h2)
    assert got["bed"][:2] == (3.0, 2.8)
    assert got["nightstand"][:2] == pytest.approx((1.95, 2.0))
    assert got["nightstand_2"][:2] == pytest.approx((4.05, 2.0))
    assert got["plant"][:2] == pytest.approx((1.95, 1.4))
    assert got["wardrobe"] == places(h)["wardrobe"]  # not in the group
    assert [got[i][3] for i in ("nightstand", "nightstand_2", "plant")] == ["bed", "bed", "nightstand"]
    # the parser's "mueve la cama 50 cm al oeste" is this same command (service/tests/test_intents.py)
    h3, _ = run(h, {"action": "move_furniture", "item": "bed", "dx": -0.5, "dy": 0})
    assert places(h3)["nightstand"][:2] == pytest.approx((0.95, 1.7))


def test_turning_a_piece_turns_its_group_around_its_centre():
    h = grouped()
    h2, changes = run(h, {"action": "move_furniture", "item": "bed", "rotation": 90})
    got = places(h2)
    assert got["bed"] == (2.5, 2.5, 90, None)
    # (-1.05, -0.8) from the bed's centre turned 90 degrees: (0.8, -1.05)
    assert got["nightstand"][:3] == pytest.approx((3.3, 1.45, 90))
    assert got["nightstand_2"][:3] == pytest.approx((3.3, 3.55, 90))
    assert got["plant"][:3] == pytest.approx((3.9, 1.45, 90))
    assert "turned 90" in changes[0][0]
    # any angle: every piece of the group keeps its distance from the bed's centre
    h3, _ = run(h, {"action": "move_furniture", "item": "bed", "rotation": 30})
    got = places(h3)
    assert {got[i][2] for i in ("bed", "nightstand", "nightstand_2", "plant")} == {30}
    assert math.hypot(got["nightstand"][0] - 2.5, got["nightstand"][1] - 2.5) == pytest.approx(math.hypot(1.05, 0.8), abs=2e-3)


def test_a_group_fits_as_a_whole_or_nothing_moves():
    h = grouped()
    # the bed itself fits at (4, 1.4); its east nightstand would stand on the wardrobe
    plan = layout.furnish(h).plans[0]
    bed = next(p for p in plan.pieces if p.id == "bed")
    room = h.floors[0].rooms[0]
    alone = layout.Piece(bed.room, bed.level, "bed", "bed", room.x + 4.0, room.y + 1.4, 0, bed.width, bed.depth,
                         bed.height)
    assert plan.problem(alone, skip=["nightstand", "nightstand_2", "plant"]) is None
    with pytest.raises(commands.CommandError,
                       match="the double bed does not fit there: its nightstand: it would overlap the wardrobe"):
        run(h, {"action": "move_furniture", "item": "bed", "x": 4.0, "y": 1.4})
    # all or nothing in the edit itself too (not only in the batch's copy)
    before = places(h)
    with pytest.raises(ValueError):
        edits.move_furniture(h, "bed", x=4.0, y=1.4)
    assert places(h) == before
    # the west nightstand would leave the room
    with pytest.raises(commands.CommandError, match="its nightstand: it does not fit inside the room"):
        run(h, {"action": "move_furniture", "item": "bed", "x": 1.0, "y": 2.5})


def test_a_child_moves_on_its_own_and_leaves_the_group_when_far():
    h = grouped()
    h2, changes = run(h, {"action": "move_furniture", "item": "nightstand", "dx": -0.1})
    got = places(h2)
    assert got["nightstand"] == (1.35, 1.7, 0, "bed")  # nudged: still with its bed
    assert got["plant"][:2] == pytest.approx((1.35, 1.1))  # its own group goes with it
    assert got["bed"] == places(h)["bed"] and got["nightstand_2"] == places(h)["nightstand_2"]
    assert changes == [["nightstand of main at (1.35, 1.7) with its plant"]]
    h3, changes = run(h, {"action": "move_furniture", "item": "nightstand", "x": 0.5, "y": 5.0})
    got = places(h3)
    assert got["nightstand"] == (0.5, 5.0, 0, None) and got["plant"][3] == "nightstand"
    assert changes[0][0].endswith("; no longer with the double bed")
    h4, _ = run(h3, {"action": "move_furniture", "item": "bed", "dx": 0.2})  # it stays where it is
    assert places(h4)["nightstand"][:2] == (0.5, 5.0) and places(h4)["nightstand_2"][:2] == pytest.approx((3.75, 1.7))
    # a child onto its parent (the parent is not in the child's group)
    with pytest.raises(commands.CommandError, match="it would overlap the double bed"):
        run(h, {"action": "move_furniture", "item": "nightstand", "x": 2.5, "y": 2.5})


def test_removing_a_piece_removes_its_group():
    h = grouped()
    h2, changes = run(h, {"action": "remove_furniture", "item": "bed"})
    assert list(places(h2)) == ["wardrobe"]
    assert changes == [["removed the double bed of main with its nightstand, nightstand, plant"]]
    h3, changes = run(h, {"action": "remove_furniture", "item": "nightstand"})  # a child: with its own
    assert list(places(h3)) == ["bed", "nightstand_2", "wardrobe"]
    h4, changes = run(h, {"action": "remove_furniture", "item": "wardrobe"})
    assert changes == [["removed the wardrobe of main"]]


def test_the_automatic_groups_move_together():
    """The automatic layout of a bedroom: the nightstands go with the bed (layout.bedroom)."""
    h = furnished("cottage")
    plan = layout.furnish(h).plan("dormitorio")
    bed = next(p for p in plan.pieces if p.type == "bed")
    group = layout.group(plan.pieces, bed.id)
    assert {p.type for p in group[1:]} == {"nightstand"}
    for dx, dy, rotation in ((0.05, 0, None), (-0.05, 0, None), (0, 0.05, None), (0, -0.05, None),
                             (0, 0, cat.rotation(bed.rotation + 180))):
        moved = layout.moved_group(plan.pieces, bed, round(bed.x + dx, 4), round(bed.y + dy, 4),
                                   bed.rotation if rotation is None else rotation)
        if layout.group_problem(plan, moved) is None:  # one small move that fits: all of it moves
            step = {"dx": dx, "dy": dy} if rotation is None else {"rotation": rotation}
            h2, _ = run(h, dict({"action": "move_furniture", "item": bed.id, "room": "dormitorio"}, **step))
            after = {p.id: p for p in layout.furnish(h2).plan("dormitorio").pieces}
            for m in moved:
                assert (after[m.id].x, after[m.id].y) == pytest.approx((m.x, m.y), abs=2e-3), m.id
            break
    else:
        pytest.fail("the bed's group cannot move 5 cm anywhere")


def test_remove_furniture_the_last_of_its_type_and_ambiguity():
    h = furnished("cottage")
    h2, changes = run(h, {"action": "remove_furniture", "item": "nightstand"})  # the id first
    assert [p.id for p in h2.floors[0].room("dormitorio").furniture if p.type == "nightstand"] == ["nightstand_2"]
    h2, changes = run(h2, {"action": "remove_furniture", "item": "nightstand"})  # then the type
    assert not any(p.type == "nightstand" for p in h2.floors[0].room("dormitorio").furniture)
    h3, _ = run(h, {"action": "add_furniture", "type": "plant", "room": "dormitorio"})
    with pytest.raises(commands.CommandError, match="say which room"):
        run(h3, {"action": "remove_furniture", "item": "plant"})
    with pytest.raises(commands.CommandError, match="there is no car"):
        run(h, {"action": "remove_furniture", "item": "car"})


def test_clear_furniture_of_a_room_and_of_the_house():
    h = furnished("cottage")
    h2, _ = run(h, {"action": "clear_furniture", "room": "salon"})
    assert h2.floors[0].room("salon").furniture == [] and layout.furnish(h2).plan("salon").pieces == []
    h3, changes = run(h2, {"action": "clear_furniture"})
    assert not h3.furnished and changes == [["no furniture"]]
    assert all(r.furniture is None for r in h3.floors[0].rooms)
    _, changes = run(h3, {"action": "clear_furniture"})
    assert changes == [[]]
    _, changes = run(h3, {"action": "clear_furniture", "room": "salon"})
    assert changes == [[]]


def test_set_room_kind_changes_the_automatic_furniture():
    h = furnished("cottage")
    h2, changes = run(h, {"action": "set_room_kind", "room": "cocina", "kind": "office"})
    assert changes == [["cocina: office"]]
    assert {p.type for p in layout.furnish(h2).plan("cocina").pieces} >= {"desk"}
    h3, changes = run(h2, {"action": "set_room_kind", "room": "cocina", "kind": "auto"})
    assert h3.floors[0].room("cocina").kind is None and "from its name" in changes[0][0]
    with pytest.raises(commands.CommandError):
        run(h, {"action": "set_room_kind", "room": "cocina", "kind": "ballroom"})


def test_auto_furnish_a_room_forgets_its_own_list():
    h = furnished("cottage")
    h2, _ = run(h, {"action": "remove_furniture", "item": "sofa"})
    assert h2.floors[0].room("salon").furniture is not None
    h3, changes = run(h2, {"action": "auto_furnish", "room": "salon"})
    assert h3.floors[0].room("salon").furniture is None
    assert any(p.type == "sofa" for p in layout.furnish(h3).plan("salon").pieces)


def test_pieces_placed_by_hand_stay_inside_a_smaller_room():
    h = furnished("cottage")
    h, _ = run(h, {"action": "move_furniture", "item": "wardrobe", "dy": 0.5})  # dormitorio: own list
    h2, _ = run(h, {"action": "resize_room", "name": "dormitorio", "depth": 3.0})
    room = h2.floors[0].room("dormitorio")
    for p in room.furniture:
        w, d, _ = p.size()
        fw, fd = (w, d) if p.rotation % 180 == 0 else (d, w)
        assert fw / 2 - 1e-6 <= p.x <= room.width - fw / 2 + 1e-6
        assert fd / 2 - 1e-6 <= p.y <= room.depth - fd / 2 + 1e-6


def test_undo_of_furniture_through_the_history():
    h = example("cottage")
    history = commands.History()
    h2, _ = run(h, {"action": "auto_furnish"})
    history.push(h, "auto_furnish")
    back, names = history.back(h2)
    assert names == ["auto_furnish"] and not back.furnished


# -- the model and its schema --------------------------------------------------------------


def test_furniture_round_trips_and_validates():
    h = furnished("cottage")
    h, _ = run(h, {"action": "add_furniture", "type": "plant", "room": "salon", "x": 3.5, "y": 3.0},
               {"action": "set_room_kind", "room": "cocina", "kind": "kitchen"})
    data = h.to_dict()
    assert data["house"]["furnished"] is True
    salon = data["floors"][0]["rooms"][0]
    assert salon["furniture"][-1] == {"id": "plant_2", "type": "plant", "x": 3.5, "y": 3.0, "rotation": 0}
    again = House.from_dict(json.loads(json.dumps(data)))
    assert again.to_dict() == data
    again.validate()


@pytest.mark.parametrize("bad, match", [
    ({"type": "spaceship", "x": 1, "y": 1}, "unknown furniture"),
    ({"type": "bed", "x": 1, "y": 1, "rotation": "north"}, "rotation"),
    ({"type": "bed", "x": 50, "y": 1}, "outside the room"),
    ({"type": "bed", "x": 1, "y": 1, "width": 9}, "width"),
])
def test_invalid_furniture_is_refused(bad, match):
    data = example("small_house").to_dict()
    data["floors"][0]["rooms"][0]["furniture"] = [bad]
    with pytest.raises(ValueError, match=match):
        House.from_dict(data).validate()


def test_the_schema_accepts_a_furnished_house():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.load(open(os.path.join(REPO, "mcp", "schemas", "house_schema.json")))
    h = furnished("medieval_house")
    h, _ = run(h, {"action": "remove_furniture", "item": "sofa"},
               {"action": "set_room_kind", "room": "solar", "kind": "office"})
    jsonschema.validate(h.to_dict(), schema)
    room = h.to_dict()["floors"][0]["rooms"][0]
    room["furniture"][0]["rotation"] = 360  # [0, 360): any angle, 360 is 0
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**h.to_dict(), "floors": [{**h.to_dict()["floors"][0], "rooms": [room]}]}, schema)


def test_old_houses_load_unchanged():
    for name in NAMES:
        raw = json.load(open(os.path.join(EXAMPLES, name + ".json")))
        h = House.from_dict(raw)
        assert "furnished" not in h.to_dict()["house"]
        assert all("kind" not in r and "furniture" not in r for f in h.to_dict()["floors"] for r in f["rooms"])


# -- polygon rooms (docs/FREE_FORM.md): an L, a cut corner, an angled wall ---------------------------


def polygon_house():
    """The polygon_rooms fixture of web/tests/make_fixtures.py, unfurnished."""
    h = House.simple(width=10, depth=8)
    edits.create_room(h, name="dormitorio", points=[[10, 0], [16, 0], [16, 3], [13, 3], [13, 7], [10, 7]])
    edits.create_room(h, name="cocina", points=[[0, 8], [6, 8], [6, 12], [2, 12], [0, 10]])
    edits.create_room(h, name="despacho", points=[[6, 8], [11, 8], [11, 9], [6, 13]])
    edits.add_window(h, wall="L0_cocina:e3", position=0.5, size="small")
    edits.snap(h)
    return h


def _no_overlaps(plan):
    for i, p in enumerate(plan.pieces):
        assert layout.inside(p.footprint(), plan.interior), (plan.name, p.id)
        for q in plan.pieces[i + 1:]:
            assert not layout.overlap(p.footprint(), q.footprint()), (plan.name, p.id, q.id)


def test_furniture_in_an_l_shaped_room():
    h, changes = run(polygon_house(), {"action": "auto_furnish"})
    plan = layout.furnish(h).plan("dormitorio")
    assert plan.polygon and len(plan.interior) == 6 and plan.names == ["e%d" % i for i in range(6)]
    assert {"bed", "wardrobe"} <= {p.type for p in plan.pieces}, plan.missing
    _no_overlaps(plan)
    # the inner corner (13, 3) of the L: nothing may cross it, though it is inside the box
    across = plan.piece("wardrobe", 13.2, 3.2, 0)
    assert plan.problem(across) == "it does not fit inside the room"
    # a free corner (0.3 m from both walls of a corner of the L): a plant fits there
    free = [(x, y) for x, y in layout._corners_in(plan, 0.3) if plan.problem(plan.piece("plant", x, y, 0)) is None]
    assert free
    room = h.floors[0].room("dormitorio")
    x, y = round(free[0][0] - room.x, 3), round(free[0][1] - room.y, 3)
    # placed by hand, it is kept; the JSON keeps it relative to the box
    h2, _ = run(h, {"action": "add_furniture", "type": "plant", "room": "dormitorio", "x": x, "y": y})
    room = h2.floors[0].room("dormitorio")
    assert room.furniture[-1].x == x and House.from_dict(json.loads(json.dumps(h2.to_dict()))).to_dict() == h2.to_dict()
    with pytest.raises(ValueError, match="does not fit"):  # in the cut-off corner of its box
        run(h2, {"action": "add_furniture", "type": "plant", "room": "dormitorio", "x": 5.0, "y": 6.0})


def test_furniture_against_an_angled_wall_takes_its_angle():
    h, _ = run(polygon_house(), {"action": "auto_furnish"})
    plan = layout.furnish(h).plan("despacho")
    side = plan.sides["e2"]  # (11, 9) -> (6, 13): angled, the longest wall, no door
    assert side.rotation == pytest.approx(cat.rotation(math.degrees(math.atan2(-5, -4)) - 90))
    desk = next(p for p in plan.pieces if p.type == "desk")
    assert desk.side == "e2" and desk.rotation == side.rotation and not layout.right_angle(desk.rotation)
    back = min(x * side.n[0] + y * side.n[1] - side.c for x, y in layout.corners(desk.footprint()))
    assert back == pytest.approx(layout.GAP, abs=1e-6)  # its back on the inner face of the wall
    _no_overlaps(plan)
    # a piece put by hand near the angled wall turns to it; the rotation is kept in the JSON
    t = (side.a + side.b) / 2 + 1.3
    x, y = side.point(t, 0.4)
    room = h.floors[0].room("despacho")
    h2, _ = run(h, {"action": "add_furniture", "type": "bookshelf", "room": "despacho",
                    "x": round(x - room.x, 3), "y": round(y - room.y, 3)})
    mine = h2.floors[0].room("despacho").furniture[-1]
    assert mine.rotation == side.rotation and h2.to_dict()["floors"][0]["rooms"][-1]["furniture"][-1]["rotation"] == side.rotation
    h2.validate()
    # turned 90 degrees more: it would stand with its side to the wall and stick out of the room
    with pytest.raises(ValueError, match="does not fit"):
        run(h2, {"action": "move_furniture", "item": mine.id, "room": "despacho", "rotation": mine.rotation + 90})


def test_doors_and_windows_of_angled_walls_keep_their_free_space():
    h, changes = run(polygon_house(), {"action": "auto_furnish"})
    plan = layout.furnish(h).plan("cocina")
    zone, sill, side, _ = plan.windows[0]
    assert side == "e3" and not layout.is_rect(zone)  # the window front of the cut corner: turned
    for p in plan.pieces:
        if p.height > sill + 0.01:
            assert not layout.overlap(p.footprint(), zone), p.id
    for zone, _, _ in plan.doors:
        assert not any(layout.overlap(p.footprint(), zone) for p in plan.pieces)
    fridge = plan.piece("fridge", *plan.sides["e3"].centre((plan.sides["e3"].a + plan.sides["e3"].b) / 2, 0.7),
                        plan.sides["e3"].rotation)
    assert plan.problem(fridge) == "it would stand in front of a window"


def test_an_interior_door_on_an_angled_shared_wall():
    h = House.simple(width=10, depth=8)
    edits.create_wall(h, "main", start=[4, 0], end=[6, 8], name="estudio")  # an angled partition
    edits.snap(h)
    walls = h.floors[0].walls()
    angled = [w for w in walls if not w.exterior]
    assert len(angled) == 1 and abs(angled[0].start[0] - angled[0].end[0]) > 1
    assert not any(d.wall == angled[0].id for d in h.floors[0].doors)
    h2, _ = run(h, {"action": "auto_furnish"})
    door = [d for d in h2.floors[0].doors if d.wall == angled[0].id]
    assert len(door) == 1
    interior = layout.furnish(h2)
    for plan in interior.plans:  # its swing on both sides, nothing in it
        assert any(s.startswith("e") for _, s, _ in plan.doors) or plan.doors
        _no_overlaps(plan)
        for zone, _, _ in plan.doors:
            assert not any(layout.overlap(p.footprint(), zone) for p in plan.pieces)


def test_reshaping_a_polygon_room_keeps_or_drops_its_pieces():
    h, _ = run(polygon_house(), {"action": "auto_furnish"},
               {"action": "clear_furniture", "room": "dormitorio"},
               {"action": "add_furniture", "type": "plant", "room": "dormitorio", "x": 5.5, "y": 0.5},
               {"action": "add_furniture", "type": "wardrobe", "room": "dormitorio", "x": 2.0, "y": 6.555,
                "rotation": 180})
    room = h.floors[0].room("dormitorio")
    before = {p.id: (room.x + p.x, room.y + p.y) for p in room.furniture}
    # the L made shorter from the west: its box moves, the pieces stay where they are in the world
    room.set_polygon([(11, 0), (16, 0), (16, 3), (13, 3), (13, 7), (11, 7)])
    edits.snap(h)
    room = h.floors[0].room("dormitorio")
    for p in room.furniture:
        assert (room.x + p.x, room.y + p.y) == pytest.approx(before[p.id], abs=2e-3)
    # its foot cut off and a corner cut: the plant, slid back into the box, would stand in the cut
    # corner (its centre outside the room): it is dropped
    room.set_polygon([(11, 0), (12, 0), (13, 1), (13, 7), (11, 7)])
    edits.snap(h)
    assert {p.id for p in h.floors[0].room("dormitorio").furniture} == {"wardrobe"}
    h.validate()


def test_any_rotation_is_a_number_of_degrees():
    assert cat.rotation(-90) == 270 and cat.rotation(450) == 90 and isinstance(cat.rotation(90.0), int)
    assert cat.rotation(26.56505117707799) == 26.565 and cat.rotation(359.9999) == 0
    with pytest.raises(ValueError):
        cat.rotation(float("nan"))
    p = layout.Piece("r", 0, "desk", "desk", 0, 0, 30, 1.2, 0.6, 0.75)
    assert len(p.footprint()) == 4 and not layout.is_rect(p.footprint())
    assert layout.extent(1.2, 0.6, 90) == (0.6, 1.2)
    assert layout.extent(1.0, 1.0, 45) == pytest.approx((2 ** 0.5, 2 ** 0.5))
    assert layout.overlap(p.footprint(), (0.5, 0.0, 1.0, 0.1)) and not layout.overlap(p.footprint(), (0.7, 0.4, 1.0, 0.6))
