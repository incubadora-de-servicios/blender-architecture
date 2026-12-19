"""The stairs in Blender (blender/geometry/stairs.py, the holes of room.py). These MUST run inside
Blender:

    blender --background --python tests/run_in_blender.py

Plain functions (no pytest in Blender's Python), collected by the runner.
"""

from __future__ import annotations

import os
import sys
import tempfile

import bmesh
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.geometry import generator  # noqa: E402
from blender.interior import furniture as furniture_mod  # noqa: E402
from blender.model import House, edits  # noqa: E402
from blender.model import stairs as model  # noqa: E402

TYPES = ("straight", "L", "U", "spiral")


def with_stair(type_="straight", style="cottage", environment=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    house = House.simple(width=10, depth=8, floors=2)
    house.style = style
    edits.add_stair(house, type=type_)
    edits.snap(house)
    house.validate()
    created = generator.generate_house(house, environment=environment)
    return house, created


def stair_objects():
    return sorted((o for o in bpy.data.objects if o.get("aig_type") == "stair"), key=lambda o: o.name)


def top_area(obj):
    """The area of the faces of a mesh that look up."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    total = sum(f.calc_area() for f in bm.faces if f.normal.z > 0.99)
    bm.free()
    return total


def test_one_object_per_stair_of_every_type():
    for t in TYPES:
        house, created = with_stair(t)
        objs = stair_objects()
        assert len(objs) == len(created["stairs"]) == 1, t
        obj = objs[0]
        assert obj["aig_stair"] == t and obj["aig_id"] == "stair" and obj["aig_level"] == 0
        assert obj["aig_target"] == "floor:0"  # it appears with the ground floor
        p = model.placed(house)[0]
        assert obj["aig_risers"] == p.plan.rules.risers
        assert len(obj.data.polygons) > 6 * p.plan.rules.risers, t
        # inside its room, from the floor up to the guard of the floor above
        xs = [v.co.x for v in obj.data.vertices]
        ys = [v.co.y for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        assert min(zs) >= -1e-6 and abs(max(zs) - (2.8 + model.LIFT + model.GUARD + (0.0 if t == "spiral" else 0.04))) < 0.06, (t, max(zs))
        # inside the room (its inner faces at 0.125 m): a post of the guard upstairs may end in the
        # wall it meets, never more than 5 cm
        inner = (0.125 - 0.05, 0.125 - 0.05, 9.875 + 0.05, 7.875 + 0.05)
        assert min(xs) > inner[0] and min(ys) > inner[1] and max(xs) < inner[2] and max(ys) < inner[3], t


def test_the_floor_above_has_the_opening():
    for t in TYPES:
        house, created = with_stair(t)
        upper = next(o for o in created["floors"] if o.get("aig_room") == "upper_1")
        ground = next(o for o in created["floors"] if o.get("aig_room") == "main")
        hole = model.opening_area(house, 1)
        assert upper["aig_holes"] == 1 and "aig_holes" not in ground, t
        assert abs(top_area(upper) - (80.0 - hole)) < 1e-3, (t, top_area(upper), hole)
        assert abs(top_area(ground) - 80.0) < 1e-3
        assert abs(upper["aig_area"] - (80.0 - hole)) < 1e-6


def test_the_stairs_take_the_style_of_the_house():
    looks = {"cottage": "AIG_LINEN", "medieval": "AIG_FURNITURE_medieval_top", "modern": "AIG_GLASS",
             "fantasy": "AIG_FURNITURE_fantasy_fabric"}
    for style, wanted in looks.items():
        with_stair("U", style)
        (obj,) = stair_objects()
        names = {m.name for m in obj.data.materials}
        assert any(n.startswith(wanted) for n in names), (style, names)
        assert obj["aig_style"] == style
        assert len(obj.data.materials) == len({p.material_index for p in obj.data.polygons}), style


def test_the_cutaway_shows_the_stairs_of_its_floor():
    house, _ = with_stair("spiral")
    hidden = furniture_mod.cutaway(house, level=0)
    (obj,) = stair_objects()
    assert not obj.hide_render and obj not in hidden
    upper = [o for o in bpy.data.objects if o.get("aig_room") == "upper_1"]
    assert upper and all(o.hide_render for o in upper)


def test_the_gltf_has_the_stairs():
    house, _ = with_stair("L")
    path = os.path.join(tempfile.mkdtemp(), "house.glb")
    with generator.prepared_for_gltf(house):
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_apply=True, use_visible=True)
    data = open(path, "rb").read()
    assert b"AIG_stair_stair" in data


def test_the_live_scene_counts_the_stairs():
    from blender import live

    with_stair("U")
    counts = live.scene_counts(bpy.context.scene)
    assert counts["stairs"] == 1 and counts["stair_types"] == ["U"]


def test_render_smoke_of_the_four_types():
    """A tiny Cycles render of each type in the cutaway (the materials compile)."""
    for t in TYPES:
        house, _ = with_stair(t, "modern" if t == "spiral" else "cottage")
        furniture_mod.cutaway(house, level=0)
        scene = bpy.context.scene
        generator.setup_camera_and_light(house, scene)
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 1
        scene.render.resolution_x, scene.render.resolution_y = 48, 36
        path = os.path.join(tempfile.mkdtemp(), "stair_%s.png" % t)
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        assert os.path.getsize(path) > 0, t
