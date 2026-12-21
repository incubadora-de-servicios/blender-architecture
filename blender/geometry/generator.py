"""The model -> scene entry point.

    House (pure data)  ->  generate_house()  ->  Blender objects

``generate_house`` always calls :func:`blender.geometry.common.clear_house`
first, so it is idempotent: running it twice with the same model produces the
same scene, and running it with a modified model regenerates everything from
the new parameters instead of patching meshes.

The model itself is stashed as JSON on the scene (``scene["aig_house"]``) so
the .blend round-trips: reopen the file and you still have the parametric
description, not just the mesh.
"""

from __future__ import annotations

import contextlib
import copy
import json
import math
from typing import Dict, List, Optional

import bpy
from mathutils import Euler, Matrix, Vector

from ..environment import assets as assets_mod
from ..environment import layout as layout_mod
from ..environment import lighting
from ..environment import terrain as terrain_mod
from ..environment import vegetation as vegetation_mod
from ..animation import timeline
from ..materials import palette
from ..model import stairs as stairs_model
from . import common, door, roof as roof_mod, room as room_mod, wall as wall_mod

SCENE_KEY = "aig_house"

#: Styles whose walls are stone (the STONE material, or real stones with
#: ``stone_walls``); the others are plaster.
STONE_STYLES = ("medieval", "cottage")
#: Styles with single-pane windows (no glazing bars).
PLAIN_WINDOW_STYLES = ("modern",)


def store_model(house, scene: Optional["bpy.types.Scene"] = None) -> None:
    scene = scene or bpy.context.scene
    scene[SCENE_KEY] = house.to_json()


def load_model(scene: Optional["bpy.types.Scene"] = None):
    """Read back the model stored on the scene, or ``None``; of a site of several buildings
    (docs/MULTI_BUILDING.md), the house of its active building (``load_site``: the site)."""
    site = load_site(scene)
    return None if site is None else site.house


def load_site(scene: Optional["bpy.types.Scene"] = None):
    """The site plan stored on the scene (a house is a site of one building), or ``None``."""
    from ..model.siteplan import SitePlan

    scene = scene or bpy.context.scene
    raw = scene.get(SCENE_KEY)
    if not raw:
        return None
    return SitePlan.from_json(raw)


def generate_house(
    house,
    scene: Optional["bpy.types.Scene"] = None,
    environment: bool = True,
    validate: bool = True,
) -> Dict[str, List["bpy.types.Object"]]:
    """Build the whole house. Returns the created objects grouped by kind."""
    scene = scene or bpy.context.scene
    if validate:
        house.validate()

    # the construction animation lives on the objects, the sun, the sky and the scene
    from ..animation import animate as animate_mod

    animate_mod.clear_animation(scene)
    common.clear_house(scene)

    walls_coll = common.get_subcollection("Walls", scene)
    floors_coll = common.get_subcollection("Floors", scene)
    roof_coll = common.get_subcollection("Roof", scene)
    openings_coll = common.get_subcollection("Openings", scene)
    staging = common.get_subcollection("Staging", scene)

    created: Dict[str, List["bpy.types.Object"]] = {
        "walls": [],
        "floors": [],
        "roof": [],
        "openings": [],
        "furniture": [],
        "stairs": [],
        "environment": [],
    }

    style = house.style
    wall_material = "STONE" if style in STONE_STYLES else "PLASTER"
    stone = bool(house.stone_walls)
    # Stone walls (drawn or real) need a wooden lintel over every opening.
    lintels = stone or wall_material == "STONE"

    for storey in sorted(house.floors, key=lambda f: f.level):
        base_z = house.base_z(storey.level)
        # the construction animation finds each element by its target (animation/timeline.py)
        index = {id(op): i for i, op in enumerate(storey.openings)}

        slabs = room_mod.build_floor_slabs(storey, base_z=base_z, coll=floors_coll,
                                           holes=stairs_model.holes(house, storey.level))
        tag(slabs, timeline.floor_target(storey.level), storey.level)
        created["floors"].extend(slabs)

        storey_walls = storey.walls(base_z=base_z)
        for post in wall_mod.corner_posts(storey, storey_walls, base_z=base_z, coll=walls_coll,
                                          material=wall_material, style=style):
            tag([post], timeline.wall_target(post["aig_wall_id"]), storey.level)
            created["walls"].append(post)
        for w in storey_walls:
            openings = storey.openings_for(w.id)
            created["walls"].append(
                wall_mod.build_wall(
                    w,
                    openings=openings,
                    coll=walls_coll,
                    staging=staging,
                    material=wall_material,
                    stone=stone,
                    style=style,
                    outward=common.outward_axis(w, storey),
                )
            )
            tag(created["walls"][-1:], timeline.wall_target(w.id), storey.level)
            for opening in openings:
                if opening.kind == "door":
                    parts = door.build_door(w, opening, coll=openings_coll, lintel=lintels,
                                            style=style)
                else:
                    from . import window as window_mod

                    parts = window_mod.build_window(
                        w, opening, coll=openings_coll, lintel=lintels,
                        muntins=style not in PLAIN_WINDOW_STYLES, style=style,
                    )
                tag(parts, timeline.opening_target(storey.level, index[id(opening)]),
                    storey.level)
                created["openings"].extend(parts)

    top = max(f.level for f in house.floors)
    for obj in roof_mod.build_roof(house, coll=roof_coll):
        part = str(obj.get("aig_type", "")).replace("roof_", "")
        tag([obj], timeline.roof_target(part), top)
        created["roof"].append(obj)

    # the interior (blender/interior/): it appears with the floor of its storey
    from ..interior import furniture as furniture_mod

    for obj in furniture_mod.build_furniture(house):
        tag([obj], timeline.floor_target(int(obj["aig_level"])), int(obj["aig_level"]))
        created["furniture"].append(obj)

    # the stairs (blender/model/stairs.py): they appear with the floor they start on
    from . import stairs as stairs_mod

    for obj in stairs_mod.build_stairs(house):
        tag([obj], timeline.floor_target(int(obj["aig_level"])), int(obj["aig_level"]))
        created["stairs"].append(obj)

    # the terraces and balconies (blender/model/terrace.py): with the floor they stand at
    from . import terrace as terrace_mod

    created["terraces"] = []
    for obj in terrace_mod.build_terraces(house):
        tag([obj], timeline.floor_target(int(obj["aig_level"])), int(obj["aig_level"]))
        created["terraces"].append(obj)

    if environment:
        created["environment"].extend(build_environment(house, scene))

    # staging is only used for boolean cutters; it should be empty now
    if not staging.objects:
        parent = common.get_house_collection(scene)
        if staging.name in {c.name for c in parent.children}:
            parent.children.unlink(staging)
        bpy.data.collections.remove(staging)

    store_model(house, scene)
    return created


def tag(objects, target: str, level: int) -> None:
    """Mark generated objects with the timeline target they belong to (and their storey)."""
    for obj in objects:
        obj["aig_target"] = target
        obj["aig_level"] = int(level)


def build_environment(house, scene: Optional["bpy.types.Scene"] = None) -> List["bpy.types.Object"]:
    """Terrain, path, vegetation and grass (README sections 14-15), from the model."""
    scene = scene or bpy.context.scene
    coll = common.get_subcollection("Environment", scene)
    layout = layout_mod.Layout(house)
    protos = assets_mod.build_assets()
    terrain = terrain_mod.build_terrain(house, coll=coll, layout=layout)
    objects = [terrain, terrain_mod.build_far_ground(house, coll=coll, layout=layout)]
    path = terrain_mod.build_path(house, coll=coll, layout=layout) if house.terrain.path else None
    if path is not None:
        objects.append(path)
    objects.append(vegetation_mod.build_props(house, protos["props"], coll=coll, layout=layout))
    objects.append(vegetation_mod.build_forest(house, protos["props"], coll=coll, layout=layout))
    if house.terrain.grass:
        vegetation_mod.add_grass(terrain, protos, path=path, layout=layout, seed=house.seed)
    return objects


def generate_environment(house, scene: Optional["bpy.types.Scene"] = None) -> List["bpy.types.Object"]:
    """Rebuild only the environment: the terrain changes, the house is not touched (README 14)."""
    scene = scene or bpy.context.scene
    house.validate()
    coll = bpy.data.collections.get("AIG_Environment")
    if coll is not None:
        for obj in list(coll.objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if isinstance(data, bpy.types.Mesh) and data.users == 0:
                bpy.data.meshes.remove(data)
    assets_mod.remove_assets()
    objects = build_environment(house, scene)
    store_model(house, scene)
    return objects


@contextlib.contextmanager
def prepared_for_gltf(house, scene: Optional["bpy.types.Scene"] = None):
    """The scene as the glTF of the web viewer should see it, restored afterwards.

    * stones and tiles without subdivision (``Detail`` 0): a small file;
    * every procedural material with its flat colour (glTF has no node textures);
    * the ground (and the path) cropped to the garden: the far ground reaches the
      horizon and the 50 m terrain would make the viewer frame a tiny house; the
      woods (instances) stay out, like the grass.

    Export with ``use_visible=True`` inside the block.
    """
    scene = scene or bpy.context.scene
    detail = set_detail(0, scene)
    hidden = [o for o in scene.objects
              if o.get("aig_type") in ("terrain", "terrain_far", "forest", "path", "camera_orbit")]
    crops = []
    if any(o.get("aig_type") == "terrain" for o in hidden):
        small = copy.deepcopy(house)
        layout = layout_mod.Layout(house)
        small.terrain.size = max(10.0, min(2.0 * layout.half, 2.0 * (layout.garden + 1.0)))
        small.terrain.resolution = max(8, int(house.terrain.resolution * small.terrain.size
                                              / (2.0 * layout.half)))
        coll = common.get_subcollection("Environment", scene)
        small_layout = layout_mod.Layout(small)
        crops.append(terrain_mod.build_terrain(small, coll=coll, layout=small_layout))
        crops[-1].name = "AIG_terrain_gltf"
        crops[-1]["aig_type"] = "terrain_gltf"
        if small.terrain.path:
            path = terrain_mod.build_path(small, coll=coll, layout=small_layout)
            if path is not None:
                path.name = "AIG_path_gltf"
                path["aig_type"] = "path_gltf"
                crops.append(path)
    for obj in hidden:
        obj.hide_set(True)
    try:
        with palette.flat_for_export():
            yield
    finally:
        restore_detail(detail)
        for obj in hidden:
            obj.hide_set(False)
        for crop in crops:
            mesh = crop.data
            bpy.data.objects.remove(crop, do_unlink=True)
            bpy.data.meshes.remove(mesh)


def set_detail(level: int, scene: Optional["bpy.types.Scene"] = None) -> Dict[str, int]:
    """Set the ``Detail`` (subdivision of stones and tiles) of every generated modifier.

    Returns the previous levels by object name, to restore them. Used to export a
    light glTF for the web viewer: the render keeps the rounded stones.
    """
    previous: Dict[str, int] = {}
    coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
    if coll is None:
        return previous
    from ..materials import nodes as nd

    for obj in coll.all_objects:
        for mod in obj.modifiers:
            if mod.type == "NODES" and mod.node_group and mod.node_group.name.startswith("AIG_"):
                try:
                    previous[obj.name] = int(nd.get_modifier_input(mod, "Detail"))
                except KeyError:
                    continue
                nd.set_modifier_input(mod, "Detail", int(level))
                obj.update_tag()
    return previous


def restore_detail(previous: Dict[str, int]) -> None:
    from ..materials import nodes as nd

    for name, level in previous.items():
        obj = bpy.data.objects.get(name)
        if obj is None:
            continue
        for mod in obj.modifiers:
            if mod.type == "NODES":
                nd.set_modifier_input(mod, "Detail", int(level))
        obj.update_tag()


# ---------------------------------------------------------------------------
# camera + light, so a render is one call away
# ---------------------------------------------------------------------------


def setup_camera_and_light(
    house,
    scene: Optional["bpy.types.Scene"] = None,
    angle_deg: float = layout_mod.CAMERA_ELEVATION,
    zoom: float = 1.0,
) -> Dict[str, "bpy.types.Object"]:
    """Diorama-ish 3/4 view framing the whole house, plus a sun.

    The camera is pushed back along the view direction until the house's
    bounding sphere fits inside the (narrower) vertical FOV, with a margin.
    """
    scene = scene or bpy.context.scene
    coll = common.get_subcollection("Rig", scene)

    house_coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
    objects = []
    if house_coll is not None:
        for sub in house_coll.children:
            if sub.name.endswith(("Environment", "Rig")):
                continue  # frame the building, not the terrain
            objects.extend(o for o in sub.objects if not o.hide_render)  # (a cutaway hides some)
    lo, hi, centre = common.frame_scene(objects)
    radius = max((hi - lo).length / 2.0, 1.0)

    # -- camera -------------------------------------------------------------
    cam_data = bpy.data.cameras.get("AIG_Camera") or bpy.data.cameras.new("AIG_Camera")
    cam_data.lens = layout_mod.CAMERA_LENS
    cam_data.sensor_width = layout_mod.CAMERA_SENSOR
    cam = bpy.data.objects.get("AIG_Camera")
    if cam is None:
        cam = bpy.data.objects.new("AIG_Camera", cam_data)
    common.link(cam, coll)
    cam.parent = None  # an orbit of a previous animation (animate.orbit) is gone
    cam.matrix_parent_inverse = Matrix.Identity(4)

    aspect = scene.render.resolution_y / max(1, scene.render.resolution_x)
    distance = layout_mod.camera_distance(radius, aspect, zoom)

    # from the south-west, the side the layout keeps free of trees
    azimuth = math.atan2(layout_mod.VIEW[1], layout_mod.VIEW[0])
    elevation = math.radians(angle_deg)
    direction = Vector(
        (
            math.cos(elevation) * math.cos(azimuth),
            math.cos(elevation) * math.sin(azimuth),
            math.sin(elevation),
        )
    )
    cam.location = centre + direction * distance
    # point the camera's -Z at the centre
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam["aig_centre"] = tuple(centre)  # what the animation orbits around
    scene.camera = cam

    # -- sun, sky and render settings (README 25, Milestone 2 "Lighting") -----
    sun = lighting.setup_lighting(scene, centre, radius, coll)

    return {"camera": cam, "sun": sun}
