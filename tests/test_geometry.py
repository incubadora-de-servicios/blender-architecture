"""Geometry tests. These MUST run inside Blender:

    blender --background --python tests/run_in_blender.py

They are written as plain functions (no pytest dependency inside Blender's
bundled Python) and collected by the runner.
"""

from __future__ import annotations

import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.environment import terrain as terrain_mod  # noqa: E402
from blender.environment import vegetation as vegetation_mod  # noqa: E402
from blender.geometry import common, generator  # noqa: E402
from blender.geometry import roof as roof_mod  # noqa: E402
from blender.geometry import wall as wall_mod  # noqa: E402
from blender.materials import palette  # noqa: E402
from blender.model import Door, Floor, House, Room, Window  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def world_bounds(obj):
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    lo = Vector(tuple(min(c[i] for c in corners) for i in range(3)))
    hi = Vector(tuple(max(c[i] for c in corners) for i in range(3)))
    return lo, hi


def mesh_volume(obj) -> float:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.transform(obj.matrix_world)
    volume = bm.calc_volume(signed=True)
    bm.free()
    return abs(volume)


def objects_of_type(kind):
    return [obj for obj in bpy.data.objects if obj.get("aig_type") == kind]


def approx(a, b, tol=1e-4):
    assert abs(a - b) <= tol, f"expected {b}, got {a} (tol {tol})"


# ---------------------------------------------------------------------------
# walls
# ---------------------------------------------------------------------------


def test_single_room_generates_four_wall_objects():
    reset_scene()
    house = House.simple(width=10, depth=8)
    house.floor(0).doors.clear()
    house.floor(0).windows.clear()
    generator.generate_house(house, environment=False)
    walls = objects_of_type("wall")
    assert len(walls) == 4, f"expected 4 walls, got {len(walls)}"


def test_wall_object_length_matches_model():
    reset_scene()
    house = House.simple(width=10, depth=8)
    house.floor(0).doors.clear()
    house.floor(0).windows.clear()
    generator.generate_house(house, environment=False)

    by_id = {obj["aig_wall_id"]: obj for obj in objects_of_type("wall")}
    for wall in house.all_walls():
        obj = by_id[wall.id]
        lo, hi = world_bounds(obj)
        span = max(hi.x - lo.x, hi.y - lo.y)
        approx(span, wall.length, tol=1e-3)


def test_wall_height_matches_storey():
    reset_scene()
    house = House.simple(width=10, depth=8, height=3.4)
    house.floor(0).doors.clear()
    house.floor(0).windows.clear()
    generator.generate_house(house, environment=False)
    for obj in objects_of_type("wall"):
        lo, hi = world_bounds(obj)
        approx(hi.z - lo.z, 3.4, tol=1e-3)


def test_shared_wall_generates_one_object():
    """Two adjacent rooms must produce ONE wall object between them."""
    reset_scene()
    floor = Floor(level=0, rooms=[Room("a", 0, 0, 6, 5), Room("b", 6, 0, 4, 5)])
    house = House(name="t", width=10, depth=5, floors=[floor])
    generator.generate_house(house, environment=False)
    walls = objects_of_type("wall")
    assert len(walls) == 7, f"expected 7 walls (8 edges - 1 shared), got {len(walls)}"
    shared = [obj for obj in walls if not obj["aig_exterior"]]
    assert len(shared) == 1, f"expected 1 shared wall, got {len(shared)}"


def test_upper_floor_walls_sit_on_lower_ones():
    reset_scene()
    house = House.simple(width=8, depth=6, floors=2, height=2.5)
    for storey in house.floors:
        storey.doors.clear()
        storey.windows.clear()
    generator.generate_house(house, environment=False)

    zs = sorted({round(world_bounds(obj)[0].z, 3) for obj in objects_of_type("wall")})
    assert zs == [0.0, 2.5], f"expected wall bases at 0.0 and 2.5, got {zs}"


# ---------------------------------------------------------------------------
# openings cut real holes
# ---------------------------------------------------------------------------


def test_opening_cut_leaves_a_hole():
    """The boolean must actually remove volume from the wall mesh."""
    reset_scene()
    house = House.simple(width=10, depth=8)
    house.floor(0).doors.clear()
    house.floor(0).windows.clear()
    generator.generate_house(house, environment=False)
    solid = {
        obj["aig_wall_id"]: mesh_volume(obj) for obj in objects_of_type("wall")
    }

    reset_scene()
    house = House.simple(width=10, depth=8)
    ground = house.floor(0)
    ground.doors.clear()
    ground.windows.clear()
    window = Window(wall="L0_main:south", position=0.5, width=1.4, height=1.2)
    ground.windows.append(window)
    generator.generate_house(house, environment=False)
    holed = {
        obj["aig_wall_id"]: mesh_volume(obj) for obj in objects_of_type("wall")
    }

    wall = house.floor(0).wall_map()["L0_main:south"]
    expected_cut = 1.4 * 1.2 * wall.thickness
    actual_cut = solid["L0_main:south"] - holed["L0_main:south"]
    approx(actual_cut, expected_cut, tol=1e-3)

    # walls without openings are untouched
    for wall_id in ("L0_main:north", "L0_main:east", "L0_main:west"):
        approx(holed[wall_id], solid[wall_id], tol=1e-6)


def test_holed_wall_has_more_geometry_than_a_plain_box():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    by_id = {obj["aig_wall_id"]: obj for obj in objects_of_type("wall")}
    # south has the door, west has nothing
    assert len(by_id["L0_main:south"].data.vertices) > 8
    assert len(by_id["L0_main:west"].data.vertices) == 8


def test_two_openings_on_one_wall_cut_both():
    reset_scene()
    house = House.simple(width=12, depth=8)
    ground = house.floor(0)
    ground.doors.clear()
    ground.windows.clear()
    generator.generate_house(house, environment=False)
    solid = mesh_volume(
        {o["aig_wall_id"]: o for o in objects_of_type("wall")}["L0_main:south"]
    )

    reset_scene()
    house = House.simple(width=12, depth=8)
    ground = house.floor(0)
    ground.doors.clear()
    ground.windows.clear()
    ground.windows.append(Window(wall="L0_main:south", position=0.25, width=1.4, height=1.2))
    ground.windows.append(Window(wall="L0_main:south", position=0.75, width=1.4, height=1.2))
    generator.generate_house(house, environment=False)
    holed = mesh_volume(
        {o["aig_wall_id"]: o for o in objects_of_type("wall")}["L0_main:south"]
    )
    wall = house.floor(0).wall_map()["L0_main:south"]
    approx(solid - holed, 2 * 1.4 * 1.2 * wall.thickness, tol=1e-3)


def test_window_produces_frame_and_glass():
    reset_scene()
    house = House.simple(width=10, depth=8)
    ground = house.floor(0)
    ground.doors.clear()
    ground.windows.clear()
    ground.windows.append(Window(wall="L0_main:south", position=0.5))
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("window_frame")) == 4
    assert len(objects_of_type("window_glass")) == 1


def test_door_produces_jambs_and_leaf():
    reset_scene()
    house = House.simple(width=10, depth=8)
    ground = house.floor(0)
    ground.doors.clear()
    ground.windows.clear()
    ground.doors.append(Door(wall="L0_main:south", position=0.5))
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("door_frame")) == 3
    assert len(objects_of_type("door_leaf")) == 1


def test_opening_is_positioned_from_normalised_position():
    """Section 11: the same model at two sizes puts the window proportionally."""
    for width, expected_x in ((10.0, 2.5), (20.0, 5.0)):
        reset_scene()
        house = House.simple(width=width, depth=8)
        ground = house.floor(0)
        ground.doors.clear()
        ground.windows.clear()
        ground.windows.append(Window(wall="L0_main:south", position=0.25, width=1.2))
        generator.generate_house(house, environment=False)
        glass = objects_of_type("window_glass")[0]
        # Measure the bounding-box centre, NOT matrix_world.translation: the
        # offset within the wall is baked into the mesh vertices, so the
        # object's origin sits at the wall centre for every opening.
        lo, hi = world_bounds(glass)
        approx((lo.x + hi.x) / 2.0, expected_x, tol=1e-3)


def test_door_sits_on_the_floor():
    reset_scene()
    house = House.simple(width=10, depth=8)
    ground = house.floor(0)
    ground.doors.clear()
    ground.windows.clear()
    ground.doors.append(Door(wall="L0_main:south", position=0.5, height=2.1))
    generator.generate_house(house, environment=False)
    leaf = objects_of_type("door_leaf")[0]
    lo, _ = world_bounds(leaf)
    assert lo.z < 0.15, f"door leaf should start near z=0, got {lo.z}"


# ---------------------------------------------------------------------------
# roof
# ---------------------------------------------------------------------------


def test_roof_height_follows_pitch():
    """Ridge height = (span / 2) * tan(pitch), measured on the rafter plane.

    The slab is extruded along its normal, so its TOP surface at the ridge is
    a further ``thickness * cos(pitch)`` above that plane - accounted for here
    rather than fudged with a loose tolerance.
    """
    heights = []
    for pitch in (20.0, 35.0, 50.0):
        reset_scene()
        house = House.simple(width=10, depth=8, pitch=pitch)
        generator.generate_house(house, environment=False)
        top = max(world_bounds(obj)[1].z for obj in objects_of_type("roof_slab"))
        rafter_ridge = house.total_height + 4.0 * math.tan(math.radians(pitch))
        expected = rafter_ridge + house.roof.thickness * math.cos(math.radians(pitch))
        approx(top, expected, tol=1e-3)
        heights.append(top)
    assert heights == sorted(heights), f"steeper pitch must be taller: {heights}"


def test_roof_generates_two_slabs_and_two_gables():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("roof_slab")) == 2
    assert len(objects_of_type("roof_gable")) == 2


def test_roof_slabs_meet_at_the_ridge():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    tops = [world_bounds(obj)[1].z for obj in objects_of_type("roof_slab")]
    approx(tops[0], tops[1], tol=1e-3)


def test_roof_overhang_extends_past_the_walls():
    reset_scene()
    house = House.simple(width=10, depth=8)
    house.roof.overhang = 0.8
    generator.generate_house(house, environment=False)
    wall_hi = max(world_bounds(obj)[1].y for obj in objects_of_type("wall"))
    roof_hi = max(world_bounds(obj)[1].y for obj in objects_of_type("roof_slab"))
    assert roof_hi > wall_hi + 0.5, f"roof {roof_hi} should overhang walls {wall_hi}"


def test_roof_sits_on_top_of_the_walls():
    reset_scene()
    house = House.simple(width=10, depth=8, floors=2, height=2.6)
    generator.generate_house(house, environment=False)
    wall_top = max(world_bounds(obj)[1].z for obj in objects_of_type("wall"))
    roof_bottom = min(world_bounds(obj)[0].z for obj in objects_of_type("roof_gable"))
    approx(roof_bottom, wall_top, tol=0.05)


def test_ridge_runs_along_the_longer_side():
    reset_scene()
    house = House.simple(width=14, depth=7)
    generator.generate_house(house, environment=False)
    slab = objects_of_type("roof_slab")[0]
    lo, hi = world_bounds(slab)
    assert (hi.x - lo.x) > (hi.y - lo.y), "ridge should run along X for a wide house"

    reset_scene()
    house = House.simple(width=7, depth=14)
    generator.generate_house(house, environment=False)
    slab = objects_of_type("roof_slab")[0]
    lo, hi = world_bounds(slab)
    assert (hi.y - lo.y) > (hi.x - lo.x), "ridge should run along Y for a deep house"


# ---------------------------------------------------------------------------
# floors, materials, environment
# ---------------------------------------------------------------------------


def test_each_room_gets_a_floor_slab():
    reset_scene()
    floor = Floor(level=0, rooms=[Room("a", 0, 0, 6, 5), Room("b", 6, 0, 4, 5)])
    house = House(name="t", width=10, depth=5, floors=[floor])
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("floor")) == 2


def test_materials_are_reused_not_duplicated():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    generator.generate_house(house, environment=False)
    names = [m.name for m in bpy.data.materials if m.name.startswith(palette.PREFIX)]
    assert len(names) == len(set(names)), f"duplicate materials: {names}"
    assert not any(".001" in name for name in names), names


def test_every_generated_mesh_has_a_material():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=True)
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.name.startswith("AIG_"):
            if not obj.data.polygons:
                continue  # a cloud of points: its instances carry the materials
            assert obj.data.materials, f"{obj.name} has no material"


def test_terrain_covers_the_house_with_margin():
    reset_scene()
    house = House.simple(width=10, depth=8)
    house.terrain_margin = 5.0
    generator.generate_house(house, environment=True)
    ground = objects_of_type("terrain")[0]
    lo, hi = world_bounds(ground)
    assert lo.x < 0 and lo.y < 0
    assert hi.x > 10 and hi.y > 8


def test_terrain_is_flat_under_the_house():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=True)
    ground = objects_of_type("terrain")[0]
    for vert in ground.data.vertices:
        world = ground.matrix_world @ vert.co
        if 1.0 < world.x < 9.0 and 1.0 < world.y < 7.0:
            assert abs(world.z) < 1e-5, f"pad not flat at {world}"


def test_trees_are_instanced_points_of_one_object():
    """README 15: vegetation instanced with Geometry Nodes, not one object per tree."""
    reset_scene()
    house = House.simple(width=10, depth=8)
    house.tree_count = 8
    generator.generate_house(house, environment=True)
    veg = objects_of_type("vegetation")
    assert len(veg) == 1, "one object for every prop"
    kinds = vegetation_mod.prop_kinds(veg[0])
    assert sum(1 for k in kinds if k.startswith("tree")) == 8, kinds
    mods = [m for m in veg[0].modifiers if m.type == "NODES"]
    assert mods and mods[0].node_group.name == "AIG_Props"
    _, mats, _, faces = evaluated(veg[0])
    assert faces > 8 * 100 and {"AIG_FOLIAGE", "AIG_BARK"} <= mats, (faces, mats)


def test_tree_placement_is_deterministic():
    positions = []
    for _ in range(2):
        reset_scene()
        house = House.simple(width=10, depth=8)
        house.seed = 42
        generator.generate_house(house, environment=True)
        veg = objects_of_type("vegetation")[0]
        positions.append(sorted(tuple(round(c, 4) for c in v.co) for v in veg.data.vertices))
    assert positions[0] == positions[1]


# ---------------------------------------------------------------------------
# regeneration / idempotency
# ---------------------------------------------------------------------------


def test_regeneration_is_idempotent():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=True)
    first = sorted(obj.name for obj in bpy.data.objects)
    generator.generate_house(house, environment=True)
    second = sorted(obj.name for obj in bpy.data.objects)
    generator.generate_house(house, environment=True)
    third = sorted(obj.name for obj in bpy.data.objects)
    assert first == second == third, "object set changed across regenerations"
    assert not any(".001" in name for name in third), "leaked duplicate objects"


def test_json_round_trip_regenerates_identical_object_set():
    reset_scene()
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    generator.generate_house(house, environment=True)
    before = sorted(obj.name for obj in bpy.data.objects)

    reset_scene()
    reloaded = House.from_json(house.to_json())
    generator.generate_house(reloaded, environment=True)
    after = sorted(obj.name for obj in bpy.data.objects)
    assert before == after, "JSON round-trip changed the generated scene"


def test_clear_removes_everything():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=True)
    assert len(bpy.data.objects) > 0
    common.clear_house()
    assert len(bpy.data.objects) == 0
    assert common.HOUSE_COLLECTION not in bpy.data.collections


def test_model_is_stored_on_the_scene():
    reset_scene()
    house = House.simple(width=11, depth=9, pitch=40)
    generator.generate_house(house, environment=False)
    restored = generator.load_model()
    assert restored is not None
    assert restored.to_dict() == house.to_dict()


def test_resize_regenerates_the_whole_house():
    """README section 26 'segundo paso'."""
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    before = max(world_bounds(obj)[1].x for obj in objects_of_type("wall"))

    house.resize(16, 12)
    generator.generate_house(house, environment=False)
    after = max(world_bounds(obj)[1].x for obj in objects_of_type("wall"))
    approx(before, 10.0, tol=0.2)
    approx(after, 16.0, tol=0.2)


# ---------------------------------------------------------------------------
# examples + camera
# ---------------------------------------------------------------------------


def test_all_examples_generate():
    for filename in ("small_house.json", "cottage.json", "medieval_house.json"):
        reset_scene()
        house = House.load(os.path.join(EXAMPLES, filename))
        created = generator.generate_house(house, environment=True)
        assert created["walls"], f"{filename} produced no walls"
        assert created["roof"], f"{filename} produced no roof"
        expected_walls = len(house.all_walls())
        assert len(created["walls"]) == expected_walls, (
            f"{filename}: {len(created['walls'])} wall objects "
            f"vs {expected_walls} model walls"
        )


def test_camera_and_sun_are_created_and_frame_the_house():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=True)
    rig = generator.setup_camera_and_light(house)
    assert bpy.context.scene.camera is rig["camera"]
    assert rig["sun"].data.type == "SUN"
    # camera must be outside the house and above ground
    assert rig["camera"].location.z > 0
    assert rig["camera"].location.length > 5


def test_stone_scatter_flag_adds_a_modifier_without_extra_objects():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    plain = len(bpy.data.objects)

    reset_scene()
    house = House.simple(width=10, depth=8)
    house.stone_walls = True
    generator.generate_house(house, environment=False)
    assert len(bpy.data.objects) == plain, "stone scatter must not add objects"
    walls = objects_of_type("wall")
    assert all(
        any(mod.type == "NODES" for mod in obj.modifiers) for obj in walls
    ), "expected a Geometry Nodes modifier on every wall"


# ---------------------------------------------------------------------------
# Milestone 2 - materials: stone walls, wood, roof tiles (README section 13)
# ---------------------------------------------------------------------------


def evaluated(obj):
    """(vertex positions in local space, material names, attribute names) after modifiers."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    try:
        verts = [v.co.copy() for v in mesh.vertices]
        used = {p.material_index for p in mesh.polygons}
        mats = {mesh.materials[i].name for i in used if i < len(mesh.materials) and mesh.materials[i]}
        attrs = {a.name for a in mesh.attributes}
        return verts, mats, attrs, len(mesh.polygons)
    finally:
        ev.to_mesh_clear()


def stone_cottage(**changes):
    reset_scene()
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    house.stone_walls = True
    for key, value in changes.items():
        setattr(house, key, value)
    generator.generate_house(house, environment=False)
    return house


def test_stone_walls_are_one_mesh_per_wall_with_real_stones():
    house = stone_cottage()
    walls = objects_of_type("wall")
    assert len(walls) == len(house.all_walls()), "stones must not add wall objects"
    exterior = [w for w in walls if w["aig_exterior"]]
    assert exterior
    for obj in exterior:
        mods = [m for m in obj.modifiers if m.type == "NODES"]
        assert len(mods) == 1 and mods[0].node_group.name == "AIG_StoneWall", obj.name
        _, mats, attrs, faces = evaluated(obj)
        assert faces > 50 * len(obj.data.polygons), f"{obj.name}: {faces} faces, no stones?"
        assert {"AIG_STONE_BLOCK", "AIG_MORTAR"} <= mats, mats
        assert "aig_tint" in attrs
    # interior walls keep a plain material, without stones
    for obj in walls:
        if not obj["aig_exterior"]:
            assert not obj.modifiers, obj.name


def test_stones_are_on_the_outward_face_only():
    stone_cottage()
    for obj in objects_of_type("wall"):
        if not obj["aig_exterior"]:
            continue
        half = max(abs(v.co.y) for v in obj.data.vertices)
        end = max(abs(v.co.x) for v in obj.data.vertices) - 0.5
        verts, _, _, _ = evaluated(obj)
        # away from the ends: the corner stones there go through the whole wall
        outside = [v.y for v in verts if abs(v.y) > half + 0.01 and abs(v.x) < end]
        assert outside, obj.name
        signs = {v > 0 for v in outside}
        assert len(signs) == 1, f"{obj.name}: stones on both faces"
        # and on the side away from the room
        room_side = obj.matrix_world.inverted() @ Vector((6.0, 5.0, 0.0))
        assert (outside[0] > 0) != (room_side.y > 0), f"{obj.name}: stones face the room"


def test_no_stones_in_the_openings():
    house = stone_cottage()
    ground = house.floor(0)
    walls = ground.wall_map()
    for opening in ground.openings:
        wall = walls[opening.wall]
        obj = {o["aig_wall_id"]: o for o in objects_of_type("wall")}[wall.id]
        u0, u1 = opening.span(wall.length)
        z0, z1 = opening.z_span()
        # the middle of the hole (stones may reach a little over the edges)
        lo_u, hi_u = u0 + 0.2 - wall.length / 2.0, u1 - 0.2 - wall.length / 2.0
        verts, _, _, _ = evaluated(obj)
        inside = [v for v in verts if lo_u < v.x < hi_u and z0 + 0.2 < v.z < z1 - 0.2]
        assert not inside, f"{len(inside)} stone vertices inside {opening.kind} of {wall.id}"


def test_stone_walls_regenerate_identically():
    def snapshot():
        stone_cottage()
        out = {}
        for obj in objects_of_type("wall"):
            verts, _, _, faces = evaluated(obj)
            out[obj.name] = (faces, round(sum(v.x + 2 * v.y + 3 * v.z for v in verts), 3))
        return out

    first = snapshot()
    second = snapshot()
    assert first == second


def test_stone_wall_follows_a_resize():
    house = stone_cottage()
    before = evaluated({o["aig_wall_id"]: o for o in objects_of_type("wall")}["L0_dormitorio:north"])[3]
    house.resize(18.0, 10.0)
    generator.generate_house(house, environment=False)
    after = evaluated({o["aig_wall_id"]: o for o in objects_of_type("wall")}["L0_dormitorio:north"])[3]
    assert after > before * 1.2, (before, after)


def test_stone_materials_follow_the_style():
    stone_cottage(style="medieval")
    names = {m.name for m in bpy.data.materials}
    assert "AIG_STONE_BLOCK_medieval" in names and "AIG_ROOF_medieval" in names, names


def test_roof_tiles_are_laid_on_each_slab():
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    reset_scene()
    generator.generate_house(house, environment=False)
    slabs = objects_of_type("roof_slab")
    assert len(slabs) == 2
    for slab in slabs:
        mods = [m for m in slab.modifiers if m.type == "NODES"]
        assert len(mods) == 1 and mods[0].node_group.name == "AIG_RoofTiles"
        verts, mats, attrs, faces = evaluated(slab)
        assert "AIG_ROOF" in mats and "aig_tint" in attrs, (mats, attrs)
        # tiles: rows x columns of a 13 x 7 m slab, far more than the 6 faces of the deck
        assert faces > 500 * 6, faces
        # every tile sits on the slab: above the rafter plane of its side
        top = max(v.z for v in verts)
        assert top < house.total_height + house.roof_height() + 0.5
    assert len(objects_of_type("roof_ridge")) == 1


def test_roof_tiles_stop_at_the_ridge_and_the_eave():
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    reset_scene()
    generator.generate_house(house, environment=False)
    ridge = objects_of_type("roof_ridge")[0]
    ridge_top = world_bounds(ridge)[1].z
    for slab in objects_of_type("roof_slab"):
        verts, _, _, _ = evaluated(slab)
        assert max(v.z for v in verts) < ridge_top, "tiles stick out above the ridge cap"
        lo, hi = world_bounds(slab)  # the deck
        assert min(v.z for v in verts) > lo.z - 0.1


def test_door_leaf_is_made_of_planks():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    leaf = objects_of_type("door_leaf")[0]
    pieces = {round(d.value, 4) for d in leaf.data.attributes["aig_piece"].data}
    assert len(pieces) >= 4, pieces
    assert leaf.data.materials[0].name == "AIG_WOOD"
    assert len(leaf.data.polygons) > 6 * 4


def test_wood_shader_has_grain_and_pieces():
    reset_scene()
    house = House.simple(width=10, depth=8)
    generator.generate_house(house, environment=False)
    tree = bpy.data.materials["AIG_WOOD"].node_tree
    kinds = {node.bl_idname for node in tree.nodes}
    assert {"ShaderNodeTexWave", "ShaderNodeTexNoise", "ShaderNodeAttribute"} <= kinds, kinds
    attributes = {n.attribute_name for n in tree.nodes if n.bl_idname == "ShaderNodeAttribute"}
    assert {"aig_piece", "aig_grain"} <= attributes


def test_lintels_only_on_stone_walls_and_muntins_not_in_modern():
    for style, lintels, muntins in (("cottage", True, True), ("modern", False, False)):
        reset_scene()
        house = House.load(os.path.join(EXAMPLES, "cottage.json"))
        house.style = style
        house.stone_walls = False  # real stones would need lintels in any style
        generator.generate_house(house, environment=False)
        assert bool(objects_of_type("lintel")) == lintels, style
        assert bool(objects_of_type("window_muntin")) == muntins, style
        assert len(objects_of_type("window_sill")) == len(house.floor(0).windows)


def test_timber_gables_in_cottage_style():
    for style, beams in (("cottage", True), ("modern", False)):
        reset_scene()
        house = House.simple(width=10, depth=8)
        house.style = style
        generator.generate_house(house, environment=False)
        for gable in objects_of_type("roof_gable"):
            names = [m.name for m in gable.data.materials]
            assert ("AIG_BEAM" in names) == beams, (style, names)


def test_fantasy_style_palette_and_shape():
    """PR #22 review point 8: fantasy = pastel plaster, blue tiles, red door, teal frames, timber gables."""
    reset_scene()
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    house.style = "fantasy"
    house.stone_walls = False
    generator.generate_house(house, environment=False)
    names = {m.name for m in bpy.data.materials}  # the tiles' material is on the GN modifier
    for key in ("AIG_PLASTER_fantasy", "AIG_ROOF_fantasy", "AIG_WOOD_fantasy", "AIG_FRAME_fantasy"):
        assert key in names, (key, sorted(names))
    leaf = objects_of_type("door_leaf")[0]
    assert leaf.data.materials[0].name == "AIG_WOOD_fantasy"
    red = bpy.data.materials["AIG_WOOD_fantasy"].diffuse_color
    assert red[0] > 3 * red[2], tuple(red)
    assert objects_of_type("window_muntin")
    for gable in objects_of_type("roof_gable"):
        assert "AIG_BEAM" in [m.name for m in gable.data.materials]
    # the other styles keep their materials (no suffix for plaster / wood)
    reset_scene()
    house.style = "modern"
    generator.generate_house(house, environment=False)
    names = {m.name for obj in bpy.data.objects for m in getattr(obj.data, "materials", []) if m}
    assert "AIG_PLASTER" in names and not any(n.endswith("_fantasy") for n in names), sorted(names)


def test_scandinavian_style_palette_and_shape():
    """README section 23: scandinavian = Falu red plaster, near-black tiles, white frames, a grey-blue
    door, plain gables (no timber frame), glazing bars."""
    reset_scene()
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    house.style = "scandinavian"
    generator.generate_house(house, environment=False)
    names = {m.name for m in bpy.data.materials}
    for key in ("AIG_PLASTER_scandinavian", "AIG_ROOF_scandinavian", "AIG_WOOD_scandinavian", "AIG_FRAME_scandinavian"):
        assert key in names, (key, sorted(names))
    red = bpy.data.materials["AIG_PLASTER_scandinavian"].diffuse_color
    assert red[0] > 5 * red[2] and red[0] > 5 * red[1], tuple(red)
    white = bpy.data.materials["AIG_FRAME_scandinavian"].diffuse_color
    assert min(white[:3]) > 0.5, tuple(white)
    walls = [m.name for o in objects_of_type("wall") for m in o.data.materials]
    assert "AIG_PLASTER_scandinavian" in walls and not any(n.startswith("AIG_STONE") for n in walls), set(walls)
    assert objects_of_type("window_muntin")
    for gable in objects_of_type("roof_gable"):
        assert "AIG_BEAM" not in [m.name for m in gable.data.materials]


def test_placed_trees_stand_where_the_model_says():
    """PR #22 review point 5: terrain.trees -> the trees exactly there."""
    from blender.model.house import Tree

    reset_scene()
    house = House.simple(width=10, depth=8)
    house.terrain.trees = [Tree(-4.0, -5.0), Tree(15.5, 3.25, kind="tree_pine")]
    house.tree_count = 2
    generator.generate_house(house, environment=True)
    veg = objects_of_type("vegetation")[0]
    kinds = vegetation_mod.prop_kinds(veg)
    trees = [(round(v.co.x, 3), round(v.co.y, 3)) for v, k in zip(veg.data.vertices, kinds)
             if k.startswith("tree")]
    assert sorted(trees) == [(-4.0, -5.0), (15.5, 3.25)], trees


def _bay_house(roof="gable"):
    from blender.model import edits

    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    edits.create_room(house, name="mirador", points=[[12, 0], [14, 1.5], [14, 4.5], [12, 6]])
    edits.add_window(house, wall="L0_mirador:e0", position=0.5, size="small")
    edits.modify_roof(house, type=roof)
    edits.snap(house)
    house.validate()
    return house


def test_polygon_room_walls_floor_and_corner_posts():
    """PR #22 review point 2: an angled wall is one wall object along its edge, the room's floor
    is its polygon, the angled joints are closed by posts, the window is cut in the angled wall."""
    reset_scene()
    house = _bay_house()
    generator.generate_house(house, environment=False)
    walls = {o["aig_wall_id"]: o for o in objects_of_type("wall")}
    e0 = walls["L0_mirador:e0"]
    approx(e0["aig_length"], 2.5)
    assert abs(e0.matrix_world.to_euler().z - math.atan2(1.5, 2.0)) < 1e-4
    floor = next(o for o in objects_of_type("floor") if o["aig_room"] == "mirador")
    approx(floor["aig_area"], 9.0)
    lo, hi = world_bounds(floor)
    approx(lo.x, 12.0, 1e-3)
    approx(hi.x, 14.0, 1e-3)
    assert len(objects_of_type("wall_corner")) >= 3
    assert len([o for o in objects_of_type("window_glass") if o.get("aig_wall_id") == "L0_mirador:e0"]) == 1


def test_any_roof_over_a_polygon_plan():
    """PR #22 review point 6: gable per wing / hip / flat over a non-rectangular plan."""
    from blender.model import roofs

    for kind in ("gable", "hip", "flat"):
        reset_scene()
        house = _bay_house(kind)
        geo = roofs.geometry(house)
        assert not geo.legacy
        generator.generate_house(house, environment=False)
        slabs = objects_of_type("roof_slab")
        gables = objects_of_type("roof_gable")
        assert len(slabs) == len(geo.slopes), (kind, len(slabs))
        assert len(gables) == len(geo.gables), kind
        if kind == "hip":
            assert not gables
        if kind == "gable":
            assert gables
        if kind == "flat":
            assert len(slabs) == 1 and not gables
        else:  # tiles on every plane, clipped to it
            assert all(any(m.type == "NODES" for m in s.modifiers) for s in slabs), kind
        top = max(world_bounds(o)[1].z for o in slabs)
        assert abs(top - geo.top) < 0.6, (kind, top, geo.top)


def test_l_shaped_plan_gets_an_l_roof():
    """An L plan: a hip roof with one face per outline edge (6), no big box roof."""
    from blender.model import edits, roofs

    reset_scene()
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    wall = next(w["id"] for w in edits.walls(house) if set(w["rooms"]) == {"dormitorio", "salon"})
    edits.delete_room(house, "cocina")
    edits.modify_roof(house, type="hip")
    house.validate()
    geo = roofs.geometry(house)
    assert len(geo.outline) == 6 and len(geo.slopes) == 6, (geo.outline, wall)
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("roof_slab")) == 6


def test_every_material_is_procedural():
    stone_cottage()
    for key in ("STONE_BLOCK", "MORTAR", "WOOD", "FRAME", "BEAM", "ROOF", "PLASTER"):
        mat = bpy.data.materials.get(palette.material_name(key))
        if mat is None:
            continue
        textures = [n for n in mat.node_tree.nodes if n.bl_idname.startswith("ShaderNodeTex")
                    or n.bl_idname == "ShaderNodeAttribute"]
        assert textures, f"{mat.name} is a flat colour"


def test_detail_level_for_gltf_is_restored():
    stone_cottage()
    walls = [o for o in objects_of_type("wall") if o.modifiers]
    full = evaluated(walls[0])[3]
    previous = generator.set_detail(0)
    assert previous and set(previous.values()) <= {1, 2}
    light = evaluated(walls[0])[3]
    generator.restore_detail(previous)
    assert light * 3 < full, (light, full)
    assert evaluated(walls[0])[3] == full


def test_render_smoke_with_stone_walls():
    """A tiny Cycles render of the stone cottage writes a PNG (materials compile)."""
    import tempfile

    house = stone_cottage()
    generator.setup_camera_and_light(house)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 64, 48
    path = os.path.join(tempfile.mkdtemp(), "smoke.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    assert os.path.getsize(path) > 0


def test_gltf_export_keeps_the_colours_of_the_procedural_materials():
    """glTF has no procedural textures: every material goes out with its flat colour."""
    import json
    import struct
    import tempfile

    stone_cottage()
    path = os.path.join(tempfile.mkdtemp(), "house.glb")
    with palette.flat_for_export():
        bsdf = bpy.data.materials["AIG_ROOF"].node_tree.nodes["Principled BSDF"]
        assert not bsdf.inputs["Base Color"].is_linked
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_apply=True)
    assert bsdf.inputs["Base Color"].is_linked, "the shader was not restored"
    with open(path, "rb") as handle:
        data = handle.read()
    length = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + length])
    colours = {m["name"]: m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])
               for m in doc["materials"]}
    for name in ("AIG_ROOF", "AIG_STONE_BLOCK", "AIG_WOOD"):
        assert name in colours and colours[name][:3] != [1, 1, 1], (name, colours.get(name))


# ---------------------------------------------------------------------------
# Milestone 2 - terrain, vegetation, lighting (README sections 14, 15, 25)
# ---------------------------------------------------------------------------


def env_cottage(**terrain):
    reset_scene()
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    for key, value in terrain.items():
        setattr(house.terrain, key, value)
    generator.generate_house(house, environment=True)
    return house


def test_terrain_is_built_from_the_model():
    house = env_cottage(size=40.0, resolution=32, relief=1.0)
    ground = objects_of_type("terrain")[0]
    assert len(ground.data.vertices) == 33 * 33
    lo, hi = world_bounds(ground)
    approx(hi.x - lo.x, 40.0, tol=1e-3)
    assert 0.1 < hi.z <= 1.0 * 1.4 and lo.z >= -1e-6
    names = {a.name for a in ground.data.attributes}
    assert {"aig_grass", "aig_near", "aig_path", "aig_rocky", "aig_forest"} <= names
    assert objects_of_type("terrain_far"), "no ground up to the horizon"
    env_cottage(relief=0.0)
    assert max(v.co.z for v in objects_of_type("terrain")[0].data.vertices) == 0.0


def test_path_from_the_front_door():
    from blender.environment.layout import Layout

    house = env_cottage()
    path = objects_of_type("path")
    assert len(path) == 1 and path[0].data.materials[0].name == "AIG_GROUND"
    (dx, dy), _ = Layout(house).door
    start = min(path[0].data.vertices, key=lambda v: (v.co.x - dx) ** 2 + (v.co.y - dy) ** 2)
    assert math.hypot(start.co.x - dx, start.co.y - dy) < 1.0
    kinds = vegetation_mod.prop_kinds(objects_of_type("vegetation")[0])
    assert kinds.count("path_stone") > 10
    env_cottage(path=False)
    assert not objects_of_type("path")
    assert "path_stone" not in vegetation_mod.prop_kinds(objects_of_type("vegetation")[0])


def _grass_instances():
    depsgraph = bpy.context.evaluated_depsgraph_get()
    out = []
    for inst in depsgraph.object_instances:
        if inst.is_instance and inst.parent and inst.parent.original.get("aig_type") == "terrain":
            out.append((inst.object.original.name, inst.matrix_world.translation.copy()))
    return out


def test_grass_and_flowers_avoid_the_house_and_the_path():
    house = env_cottage()
    ground = objects_of_type("terrain")[0]
    mods = [m for m in ground.modifiers if m.type == "NODES"]
    assert mods and mods[0].node_group.name == "AIG_Grass"
    instances = _grass_instances()
    names = {name for name, _ in instances}
    assert any("tuft" in n for n in names) and any("flower" in n for n in names), names
    assert len(instances) > 5000, len(instances)
    x0, y0, x1, y1 = house.footprint()
    inside = [p for _, p in instances if x0 + 0.1 < p.x < x1 - 0.1 and y0 + 0.1 < p.y < y1 - 0.1]
    assert not inside, f"{len(inside)} tufts inside the house"
    from blender.environment.layout import Layout

    layout = Layout(house)
    on_path = [p for _, p in instances[::7] if layout.path_distance(p.x, p.y) < 0.3]
    assert not on_path, f"{len(on_path)} tufts on the path"
    env_cottage(grass=False)
    assert not objects_of_type("terrain")[0].modifiers
    assert not _grass_instances()


def test_props_follow_the_model():
    house = env_cottage(rocks=0)
    kinds = vegetation_mod.prop_kinds(objects_of_type("vegetation")[0])
    assert not {"rock", "rock_b"} & set(kinds)
    assert sum(1 for k in kinds if k.startswith("tree")) == house.tree_count
    assert "bush" in kinds
    env_cottage(rocks=12)
    kinds = vegetation_mod.prop_kinds(objects_of_type("vegetation")[0])
    assert sum(1 for k in kinds if k in ("rock", "rock_b")) == 12


def test_the_woods_are_instances_out_of_the_garden():
    env_cottage()
    forest = objects_of_type("forest")
    assert len(forest) == 1 and len(forest[0].data.vertices) > 10
    mod = forest[0].modifiers[0]
    from blender.materials import nodes as nd

    assert nd.get_modifier_input(mod, "Realize") is False or nd.get_modifier_input(mod, "Realize") == 0


def test_prototypes_never_render_by_themselves():
    env_cottage()
    assets = bpy.data.collections[common.ASSETS_COLLECTION]
    scene_colls = {c.name for c in bpy.context.scene.collection.children_recursive}
    assert assets.name not in scene_colls
    protos = [o for o in assets.all_objects]
    assert len(protos) >= 12
    assert not any(o.name in bpy.context.scene.objects for o in protos)
    # canopies are foliage, trunks bark
    tree = bpy.data.objects["AIG_asset_0_tree_round"]
    used = {tree.data.materials[p.material_index].name for p in tree.data.polygons}
    assert used == {"AIG_BARK", "AIG_FOLIAGE"}, used


def test_environment_regenerates_without_touching_the_house():
    """README 14: the terrain can change without destroying the house."""
    house = env_cottage()
    walls = {o.name: o.as_pointer() for o in objects_of_type("wall")}
    roof = {o.name: o.as_pointer() for o in objects_of_type("roof_slab")}
    before = max(v.co.z for v in objects_of_type("terrain")[0].data.vertices)
    house.terrain.relief = 2.5
    house.seed = 99
    generator.generate_environment(house)
    assert {o.name: o.as_pointer() for o in objects_of_type("wall")} == walls
    assert {o.name: o.as_pointer() for o in objects_of_type("roof_slab")} == roof
    after = max(v.co.z for v in objects_of_type("terrain")[0].data.vertices)
    assert after > before
    assert len(objects_of_type("terrain")) == 1 and len(objects_of_type("vegetation")) == 1
    assert generator.load_model().terrain.relief == 2.5
    names = sorted(o.name for o in bpy.data.objects)
    generator.generate_environment(house)
    assert sorted(o.name for o in bpy.data.objects) == names, "environment not idempotent"


def test_lighting_sky_sun_and_render_settings():
    house = env_cottage()
    rig = generator.setup_camera_and_light(house)
    scene = bpy.context.scene
    sun = rig["sun"]
    assert sun.data.type == "SUN" and sun.data.energy > 1.0 and sun.data.angle > 0.0
    # the sun shines down onto the scene
    direction = sun.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))
    assert direction.z < -0.4
    nodes = {n.bl_idname for n in scene.world.node_tree.nodes}
    assert {"ShaderNodeBackground", "ShaderNodeValToRGB"} <= nodes
    assert scene.view_settings.view_transform in ("AgX", "Filmic")
    assert scene.cycles.diffuse_bounces <= 3 and scene.cycles.use_denoising
    generator.setup_camera_and_light(house)
    assert len([o for o in bpy.data.objects if o.type == "LIGHT"]) == 1


def test_render_smoke_with_the_environment():
    import tempfile

    house = env_cottage()
    generator.setup_camera_and_light(house)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 64, 48
    path = os.path.join(tempfile.mkdtemp(), "env.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    assert os.path.getsize(path) > 0


def test_gltf_gets_a_light_scene_and_the_scene_comes_back():
    house = env_cottage()
    ground = objects_of_type("terrain")[0]
    before = sorted(o.name for o in bpy.data.objects)
    with generator.prepared_for_gltf(house):
        crop = objects_of_type("terrain_gltf")
        assert len(crop) == 1 and not ground.visible_get()
        assert not objects_of_type("terrain_far")[0].visible_get()
        assert not objects_of_type("forest")[0].visible_get()
        assert world_bounds(crop[0])[1].x - world_bounds(crop[0])[0].x < 40.0
        assert not bpy.data.materials["AIG_ROOF"].node_tree.nodes["Principled BSDF"] \
            .inputs["Base Color"].is_linked
    assert ground.visible_get() and not objects_of_type("terrain_gltf")
    assert sorted(o.name for o in bpy.data.objects) == before


# ---------------------------------------------------------------------------
# README section 27: the MVP house from its sentence (blender/model/program.py)
# ---------------------------------------------------------------------------


def test_mvp_programme_house_builds_its_rooms_doors_and_three_windows():
    from blender.model import edits

    reset_scene()
    house = House.simple(width=10, depth=8)
    edits.change_house(house, EXAMPLES, new=True, width=12, depth=10,
                       layout=["bedroom", "bedroom", "living", "kitchen"], windows=3, language="es")
    edits.snap(house)
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("window_glass")) == 3
    assert len(objects_of_type("door_leaf")) == len(house.floor(0).doors) == 4
    assert {obj["aig_wall_id"] for obj in objects_of_type("wall")} == {w.id for w in house.all_walls()}
    assert objects_of_type("roof_slab") or objects_of_type("roof_gable")
    # then "Haz el salón un 20% más grande y mueve la cocina al lado este": the scene again
    edits.scale_room(house, "salon", 1.2)
    edits.move_room(house, "cocina", side="east")
    edits.snap(house)
    reset_scene()
    generator.generate_house(house, environment=False)
    assert len(objects_of_type("window_glass")) == 3
    lo, hi = world_bounds(max(objects_of_type("wall"), key=lambda o: world_bounds(o)[1].y))
    assert hi.y >= 11.0  # the house is deeper now (the living room grew north)


# ---------------------------------------------------------------------------
# terraces and balconies (blender/model/terrace.py, README section 29)
# ---------------------------------------------------------------------------


def test_terraces_build_one_object_each_in_their_place():
    from blender.model import edits, terrace

    reset_scene()
    house = House.simple(width=10, depth=8, floors=2)
    edits.add_terrace(house, side="south", cover="pergola", door=True)
    edits.add_terrace(house, side="north", level=1, door=True)
    house.style = "modern"
    created = generator.generate_house(house, environment=False)
    objs = objects_of_type("terrace")
    assert len(objs) == 2 and created["terraces"] == objs
    by_id = {o["aig_id"]: o for o in objs}
    for p in terrace.placed(house):
        lo, hi = world_bounds(by_id[p.terrace.id])
        x0, y0, x1, y1 = p.rect
        approx(lo.x, x0 - 0.03, tol=0.06)
        approx(hi.x, x1 + 0.03, tol=0.06)
        assert lo.y <= y0 + 0.05 and hi.y >= y1 - 0.05
    balcony = by_id["terrace_2"]
    assert balcony["aig_railing"] and world_bounds(balcony)[1].z >= house.base_z(1) + 0.85
    names = {s.material.name for s in balcony.material_slots if s.material}
    assert any("GLASS" in n.upper() for n in names)  # the modern railing is glass
    assert len(objects_of_type("door_leaf")) == sum(len(f.doors) for f in house.floors)


def test_an_l_terrace_mitred_with_steps_down_to_the_garden():
    """Josemi's answer 3 on #35: a deck round the south-east corner, raised, with its steps."""
    from blender.model import edits, terrace

    reset_scene()
    house = House.simple(width=10, depth=8)
    edits.add_terrace(house, side="south", wrap=["east"], height=0.6, cover="pergola", door=True)
    house.style = "scandinavian"
    generator.generate_house(house, environment=False)
    (obj,) = objects_of_type("terrace")
    (p,) = terrace.placed(house)
    assert obj["aig_sides"] == "south,east" and obj["aig_steps"] == p.steps.risers - 1 == 3
    lo, hi = world_bounds(obj)
    x0, y0, x1, y1 = p.rect
    assert lo.x <= min(x0, p.steps.foot[0]) + 0.1 and hi.x >= x1 - 0.1  # both legs, round the corner
    assert lo.y <= min(y0, p.steps.foot[1]) + 0.1 and hi.y >= y1 - 0.1
    assert lo.z <= terrace.GROUND + 0.01  # down to the garden (the skirting, the steps)
    assert hi.z >= house.base_z(0) + house.floor(0).height - 0.5  # the pergola
