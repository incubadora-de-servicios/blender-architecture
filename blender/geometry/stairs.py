"""The stairs in Blender (blender/model/stairs.py has all the geometry; this only meshes it).

One object per stair, ``AIG_stair_<id>`` in the collection AIG_Stairs, tagged ``aig_type``
"stair", ``aig_stair`` (its type), ``aig_id``, ``aig_room``, ``aig_level`` (the floor it
starts on: it appears with that floor in the construction animation) and ``aig_style``. Its
solids (treads, risers, stringers, landing, the column of a spiral, rails, balusters or glass,
and the guard around its opening upstairs) are lofts of two polygons, in the materials of the
house's style (the furniture's: blender/interior/furniture.material). The opening itself is a
hole in the slab of the room above (blender/geometry/room.py).
"""

from __future__ import annotations

from typing import List, Optional

import bmesh
import bpy

from ..interior import furniture as furniture_mod
from ..interior import shapes
from ..materials import wood
from ..model import stairs as model
from . import common


def mesh_of(name: str, pieces) -> "bpy.types.Mesh":
    """A mesh of lofts (material key, bottom polygon, top polygon)."""
    keys: List[str] = []
    for mat, _, _ in pieces:
        if mat not in keys:
            keys.append(mat)
    bm = bmesh.new()
    tags = []
    for i, (mat, bottom, top) in enumerate(pieces):
        vb = [bm.verts.new(p) for p in bottom]
        vt = [bm.verts.new(p) for p in top]
        n = len(vb)
        faces = [list(reversed(vb)), vt] + [[vb[k], vb[(k + 1) % n], vt[(k + 1) % n], vt[k]] for k in range(n)]
        for loop in faces:
            try:
                face = bm.faces.new(loop)
            except ValueError:  # a degenerate side (a zero-length edge)
                continue
            face.material_index = keys.index(mat)
            tags.append(float(i) * 0.137)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    for key in keys:  # the materials first: bmesh -> mesh clamps material_index to the slots
        mesh.materials.append(furniture_mod.material(key))
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    wood.tag_pieces(mesh, tags)
    mesh.update()
    return mesh


def build_stairs(house, coll: Optional["bpy.types.Collection"] = None) -> List["bpy.types.Object"]:
    placed = model.placed(house)
    if not placed:
        return []
    coll = coll or common.get_subcollection("Stairs")
    style = shapes.style_of(getattr(house, "style", None))
    out = []
    for p in placed:
        s = p.stair
        mesh = mesh_of("AIG_stair_%s" % s.id, p.pieces(style))
        obj = bpy.data.objects.new(mesh.name, mesh)
        coll.objects.link(obj)
        common.shade_flat(obj)
        obj["aig_type"] = "stair"
        obj["aig_stair"] = s.type
        obj["aig_id"] = s.id
        obj["aig_room"] = s.room
        obj["aig_level"] = int(s.from_level)
        obj["aig_style"] = style
        obj["aig_risers"] = p.plan.rules.risers
        out.append(obj)
    return out
