"""Terraces and balconies in Blender (README section 29; the model: blender/model/terrace.py).

Each terrace is one object of lofts (deck or slab, railing, pergola or porch roof) in the
materials of the house's style, meshed like the stairs (blender/geometry/stairs.mesh_of)."""

from __future__ import annotations

from typing import List, Optional

from ..interior import shapes
from ..model import terrace as model
from . import common
from .stairs import mesh_of


def build_terraces(house, coll: Optional["bpy.types.Collection"] = None) -> List["bpy.types.Object"]:
    import bpy

    placed = model.placed(house)
    if not placed:
        return []
    coll = coll or common.get_subcollection("Terraces")
    style = shapes.style_of(getattr(house, "style", None))
    out = []
    for p in placed:
        t = p.terrace
        mesh = mesh_of("AIG_terrace_%s" % t.id, model.pieces(house, p, style))
        obj = bpy.data.objects.new(mesh.name, mesh)
        coll.objects.link(obj)
        common.shade_flat(obj)
        obj["aig_type"] = "terrace"
        obj["aig_id"] = t.id
        obj["aig_side"] = t.side
        obj["aig_level"] = int(t.level)
        obj["aig_cover"] = t.cover
        obj["aig_railing"] = bool(t.has_railing)
        obj["aig_sides"] = ",".join(t.sides)  # more than one: it turns the corner (mitred)
        obj["aig_steps"] = (p.steps.risers - 1) if p.steps is not None else 0
        obj["aig_top"] = float(p.top)
        obj["aig_style"] = style
        out.append(obj)
    return out
