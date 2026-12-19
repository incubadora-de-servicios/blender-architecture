"""Room generator (README section 10).

A room contributes its floor slab here; its *walls* are produced by
:mod:`blender.geometry.wall` from the derived wall list, because a wall
between two rooms belongs to both of them and must only be built once.
"""

from __future__ import annotations

from typing import List, Optional

import bpy

from ..materials import palette
from ..model import stairs as model_stairs
from . import common

#: Thickness of the floor slab, drawn below floor level.
SLAB = 0.12
#: The boards sit this much above the level: a top face exactly on the flat ground
#: under the house (z 0) renders black in Cycles, which shows while the walls rise.
LIFT = 0.02


def build_room_floor(
    room,
    base_z: float = 0.0,
    coll: Optional["bpy.types.Collection"] = None,
    material: str = "WOOD",
    holes=(),
) -> "bpy.types.Object":
    """One flat slab per room, sitting just under ``base_z``; ``holes`` (world polygons): the
    openings of the stairs that come up through it (blender/model/stairs.py)."""
    coll = coll or common.get_subcollection("Floors")
    cx, cy = room.centre
    if holes:
        bm = holed_slab_bmesh(room.points, holes, -SLAB / 2.0, SLAB / 2.0, origin=(cx, cy))
        obj = common.new_mesh_object(f"AIG_floor_{room.name}", bm, coll)
        obj.location = (cx, cy, base_z + LIFT - SLAB / 2.0)
        obj["aig_holes"] = len(holes)
    elif getattr(room, "is_polygon", False):  # a polygon room: its own outline (docs/FREE_FORM.md)
        bm = common.polygon_prism_bmesh(room.points, -SLAB / 2.0, SLAB / 2.0, origin=(cx, cy))
        obj = common.new_mesh_object(f"AIG_floor_{room.name}", bm, coll)
        obj.location = (cx, cy, base_z + LIFT - SLAB / 2.0)
    else:
        obj = common.make_box(
            f"AIG_floor_{room.name}",
            (float(room.width), float(room.depth), SLAB),
            (cx, cy, base_z + LIFT - SLAB / 2.0),
            coll,
        )
    palette.assign(obj, material)
    common.shade_flat(obj)
    obj["aig_type"] = "floor"
    obj["aig_room"] = room.name
    obj["aig_area"] = room.area - sum(abs(model_stairs._area(h)) for h in holes)
    return obj


def holed_slab_bmesh(points, holes, z0: float, z1: float, origin=(0.0, 0.0)) -> "bmesh.types.BMesh":
    """A slab over a polygon with holes: its top and bottom triangulated (model.stairs
    triangulate, the same as the web view), a side face along the outline and around each hole."""
    import bmesh

    ox, oy = origin[0], origin[1]
    bm = bmesh.new()
    cache = {}

    def vert(p, z):
        key = (round(p[0], 9), round(p[1], 9), z)
        if key not in cache:
            cache[key] = bm.verts.new((p[0] - ox, p[1] - oy, z))
        return cache[key]

    for a, b, c in model_stairs.triangulate(points, holes):
        bm.faces.new((vert(a, z1), vert(b, z1), vert(c, z1)))
        bm.faces.new((vert(c, z0), vert(b, z0), vert(a, z0)))
    for loop in [list(points)] + [list(h) for h in holes]:
        n = len(loop)
        for i in range(n):
            p, q = loop[i], loop[(i + 1) % n]
            try:
                bm.faces.new((vert(p, z0), vert(q, z0), vert(q, z1), vert(p, z1)))
            except ValueError:
                pass
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build_floor_slabs(
    floor,
    base_z: float = 0.0,
    coll: Optional["bpy.types.Collection"] = None,
    material: str = "WOOD",
    holes=None,
) -> List["bpy.types.Object"]:
    """``holes``: room name -> the openings of the stairs in its slab (model.stairs.holes)."""
    coll = coll or common.get_subcollection("Floors")
    holes = holes or {}
    return [
        build_room_floor(room, base_z=base_z, coll=coll, material=material,
                         holes=holes.get(room.name, ()))
        for room in floor.rooms
    ]
