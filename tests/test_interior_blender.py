"""The furniture in Blender (blender/interior/furniture.py). These MUST run inside Blender:

    blender --background --python tests/run_in_blender.py

Plain functions (no pytest in Blender's Python), collected by the runner.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import tempfile

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.geometry import generator  # noqa: E402
from blender.interior import edits as interior_edits  # noqa: E402
from blender.interior import furniture as furniture_mod  # noqa: E402
from blender.interior import layout  # noqa: E402
from blender.materials import palette  # noqa: E402
from blender.model import House, edits  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def furnished(name="cottage", environment=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    house = House.load(os.path.join(EXAMPLES, name + ".json"))
    interior_edits.auto_furnish(house)
    edits.snap(house)
    house.validate()
    created = generator.generate_house(house, environment=environment)
    return house, created


def pieces_in_scene():
    return sorted((o for o in bpy.data.objects if o.get("aig_type") == "furniture"), key=lambda o: o.name)


def test_one_object_per_piece_of_the_layout():
    house, created = furnished()
    expected = layout.furnish(house).pieces()
    objects = pieces_in_scene()
    assert len(objects) == len(expected) == len(created["furniture"]) > 10
    names = {"AIG_furniture_%s_%s" % (p.room, p.id) for p in expected}
    assert {o.name for o in objects} == names
    for obj in objects:
        assert obj["aig_room"] and obj["aig_furniture"] and obj.data.materials
        assert all(m.name.startswith("AIG_") for m in obj.data.materials)
        assert obj.get("aig_target") == "floor:0"
        assert len(obj.data.polygons) >= 6
    # every piece stands inside the house, on its floor
    for obj in objects:
        xs = [v.co.x for v in obj.data.vertices]
        ys = [v.co.y for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        assert -0.01 <= min(xs) and max(xs) <= house.width + 0.01, obj.name
        assert -0.01 <= min(ys) and max(ys) <= house.depth + 0.6, obj.name  # (a desk chair stands in front)
        assert min(zs) >= 0.0


def test_material_slots_match_the_boxes():
    furnished()
    bed = bpy.data.objects["AIG_furniture_dormitorio_bed"]
    used = {bed.data.materials[p.material_index].name for p in bed.data.polygons}
    assert {"AIG_FURNITURE", "AIG_LINEN", "AIG_FABRIC", "AIG_CUSHION", "AIG_FRAME"} <= used, used
    wood = bpy.data.materials["AIG_FURNITURE"]
    assert any(n.bl_idname == "ShaderNodeAttribute" for n in wood.node_tree.nodes), "the wood shader"
    assert bed.data.attributes.get("aig_piece") is not None


def test_an_unfurnished_house_has_no_furniture():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    created = generator.generate_house(House.load(os.path.join(EXAMPLES, "cottage.json")), environment=False)
    assert created["furniture"] == [] and not pieces_in_scene()


def test_furniture_regenerates_identically():
    house, _ = furnished()
    first = [(o.name, len(o.data.vertices)) for o in pieces_in_scene()]
    generator.generate_house(house, environment=False)
    assert [(o.name, len(o.data.vertices)) for o in pieces_in_scene()] == first


def test_the_cutaway_hides_the_roof_and_the_upper_floors_from_the_render():
    furnished("medieval_house")
    hidden = furniture_mod.cutaway(None)
    kinds = {str(o.get("aig_type")) for o in hidden}
    assert any(k.startswith("roof") for k in kinds)
    assert all(int(o.get("aig_level", 0)) > 0 or str(o.get("aig_type")).startswith("roof") for o in hidden)
    ground = [o for o in pieces_in_scene() if int(o["aig_level"]) == 0]
    upper = [o for o in pieces_in_scene() if int(o["aig_level"]) == 1]
    assert ground and upper
    assert not any(o.hide_render for o in ground) and all(o.hide_render for o in upper)
    assert not any(o.hide_get() for o in hidden), "the viewport and the glTF keep them"


def test_the_gltf_has_the_furniture_with_its_colours():
    house, _ = furnished()
    path = os.path.join(tempfile.mkdtemp(), "house.glb")
    with generator.prepared_for_gltf(house):
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_apply=True, use_visible=True)
    with open(path, "rb") as handle:
        data = handle.read()
    length = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + length])
    names = {n["name"] for n in doc["nodes"]}
    assert "AIG_furniture_dormitorio_bed" in names
    colours = {m["name"]: m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])
               for m in doc["materials"]}
    for name in ("AIG_FURNITURE", "AIG_FABRIC", "AIG_CERAMIC" if "AIG_CERAMIC" in colours else "AIG_LINEN"):
        assert name in colours and colours[name][:3] != [1, 1, 1], (name, colours.get(name))


def test_render_smoke_of_the_interior():
    """A tiny Cycles render of the cutaway of the furnished cottage (the materials compile)."""
    house, _ = furnished()
    furniture_mod.cutaway(house)
    generator.setup_camera_and_light(house, angle_deg=62.0, zoom=1.2)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 64, 48
    path = os.path.join(tempfile.mkdtemp(), "interior.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    assert os.path.getsize(path) > 0
    palette.reset_cache()


def test_a_piece_against_an_angled_wall_is_turned_in_blender():
    """Polygon rooms: the desk of an office whose longest wall is angled is built turned to that
    wall (its vertices are the layout's footprint, not an axis-aligned box)."""
    import math
    bpy.ops.wm.read_factory_settings(use_empty=True)
    house = House.simple(width=10, depth=8)
    edits.create_room(house, name="despacho", points=[[6, 8], [11, 8], [11, 9], [6, 13]])
    edits.snap(house)
    interior_edits.auto_furnish(house)
    edits.snap(house)
    house.validate()
    generator.generate_house(house, environment=False)
    desk = next(p for p in layout.furnish(house).pieces() if p.room == "despacho" and p.type == "desk")
    assert not layout.right_angle(desk.rotation)
    obj = bpy.data.objects["AIG_furniture_despacho_desk"]
    a = math.radians(desk.rotation)
    # in the desk's own frame every vertex is inside its box (+ the chair in front)
    local = [((v.co.x - desk.x) * math.cos(a) + (v.co.y - desk.y) * math.sin(a),
              -(v.co.x - desk.x) * math.sin(a) + (v.co.y - desk.y) * math.cos(a)) for v in obj.data.vertices]
    assert max(abs(x) for x, _ in local) <= desk.width / 2 + 1e-4
    assert min(y for _, y in local) >= -desk.depth / 2 - 1e-4
    # and the world box is wider than the desk: it is turned
    xs = [v.co.x for v in obj.data.vertices]
    assert max(xs) - min(xs) > desk.width + 0.05


def test_the_furniture_takes_the_style_of_the_house():
    """Every style (shapes.boxes style): the materials of the style on every piece, its own
    shapes (six faces per shape box), the same pieces as the layout."""
    from blender import live
    from blender.interior import shapes

    for style in shapes.STYLES:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        house = House.load(os.path.join(EXAMPLES, "cottage.json"))
        house.style = style
        interior_edits.auto_furnish(house)
        edits.snap(house)
        house.validate()
        generator.generate_house(house, environment=False)
        objects = pieces_in_scene()
        expected = {("AIG_furniture_%s_%s" % (p.room, p.id)): p for p in layout.furnish(house).pieces()}
        assert {o.name for o in objects} == set(expected), style
        for obj in objects:
            p = expected[obj.name]
            assert obj["aig_style"] == style
            assert len(obj.data.polygons) == 6 * len(shapes.boxes(p.type, p.width, p.depth, p.height, style)), obj.name
            for mat in obj.data.materials:
                key = mat.name[len("AIG_FURNITURE_"):] if mat.name.startswith("AIG_FURNITURE_") else None
                if style == "cottage":
                    assert key is None, mat.name
                elif key is not None:
                    assert key.startswith(style + "_"), mat.name
        bed = bpy.data.objects["AIG_furniture_dormitorio_bed"]
        used = {bed.data.materials[poly.material_index].name for poly in bed.data.polygons}
        if style == "cottage":
            assert "AIG_FURNITURE" in used, used
        else:
            assert {"AIG_FURNITURE_%s_wood" % style, "AIG_FURNITURE_%s_linen" % style} <= used, used
            assert "AIG_FURNITURE" not in used
        assert live.scene_counts(bpy.context.scene)["furniture_style"] == style
    wood = bpy.data.materials["AIG_FURNITURE_fantasy_wood"]
    assert any(n.bl_idname == "ShaderNodeAttribute" for n in wood.node_tree.nodes), "the wood shader in honey"


def test_a_modern_house_has_white_lacquer():
    from blender.interior import furniture

    bpy.ops.wm.read_factory_settings(use_empty=True)
    lacquer = furniture.material("modern_wood")
    bsdf = lacquer.node_tree.nodes["Principled BSDF"]
    assert abs(bsdf.inputs["Roughness"].default_value - 0.25) < 1e-6
    assert min(bsdf.inputs["Base Color"].default_value[:3]) > 0.85  # white
    assert furniture.material("modern_wood") is lacquer  # one material per key
    assert furniture.material("wood").name == "AIG_FURNITURE"  # the palette of always
