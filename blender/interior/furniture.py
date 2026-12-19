"""The furniture in Blender: one low-poly mesh per piece (blender/interior/shapes.py boxes).

``build_furniture(house)`` places every piece of ``layout.furnish(house)``: an object
``AIG_furniture_<room>_<id>`` in the collection AIG_Furniture, tagged ``aig_type`` "furniture",
``aig_room``, ``aig_furniture`` (its type), ``aig_id`` and ``aig_level``, with the materials of
the palette (FURNITURE is the wood shader of the floors in a lighter oak; every box is a piece
of its own for the grain). Flat shaded boxes, a few hundred faces a room: light in the glTF.

The style of the house dresses the pieces (shapes.boxes style): the materials of a style
(``medieval_wood``...) are ``AIG_FURNITURE_<key>``, the wood shader in the colour of the style
(the keys FURNITURE and FRAME of shapes.MATERIALS) or a plain one (shapes.FINISH).
"""

from __future__ import annotations

from typing import List, Optional

import bmesh
import bpy

from ..geometry import common
from ..materials import palette, wood
from . import layout, shapes


def _linear(hex_: str, alpha: float = 1.0):
    """sRGB hex -> linear RGBA (the colours of the web view are sRGB)."""
    out = []
    for i in (1, 3, 5):
        c = int(hex_[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], alpha)


def material(key: str) -> "bpy.types.Material":
    """The Blender material of a key of shapes.MATERIALS."""
    base, hex_ = shapes.MATERIALS[key]
    if key.split("_")[0] not in shapes.STYLES:  # the palette of always (a cottage)
        return palette.get_or_create(base)
    name = palette.PREFIX + "FURNITURE_" + key
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    color = _linear(hex_)
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.diffuse_color = color
    if base in ("FURNITURE", "FRAME"):  # the wood shader, in the colour of the style
        mat.node_tree.nodes.clear()
        wood.build(mat, base, colors=(tuple(c * 0.5 for c in color[:3]) + (1.0,), color))
        return mat
    spec = palette.PALETTE[base]
    rough, metal = shapes.FINISH.get(key, (spec.roughness, spec.metallic))
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    return mat


def _mesh(piece: layout.Piece, style: str = "cottage") -> "bpy.types.Mesh":
    right = layout.right_angle(piece.rotation)
    # a right angle: the boxes turned exactly; any other angle (against an angled wall): the boxes
    # in the piece's own frame, every vertex turned about its centre
    parts = [shapes.rotate(b, piece.rotation if right else 0, piece.x if right else 0.0,
                           piece.y if right else 0.0, piece.z + 0.02)
             for b in shapes.boxes(piece.type, piece.width, piece.depth, piece.height, style)]

    def place(x, y, z):
        if right:
            return x, y, z
        tx, ty = layout.turn(x, y, piece.rotation)
        return piece.x + tx, piece.y + ty, z

    keys = []
    for mat, _, _ in parts:
        if mat not in keys:
            keys.append(mat)
    bm = bmesh.new()
    pieces = []
    for i, (mat, (x0, y0, z0), (x1, y1, z1)) in enumerate(parts):
        verts = [bm.verts.new(place(*v)) for v in ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                                                   (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
        for a, b, c, d in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            face = bm.faces.new((verts[a], verts[b], verts[c], verts[d]))
            face.material_index = keys.index(mat)
            pieces.append(float(i) * 0.137)
    mesh = bpy.data.meshes.new("AIG_furniture_%s_%s" % (piece.room, piece.id))
    # the materials first: bmesh -> mesh clamps material_index to the existing slots
    for key in keys:
        mesh.materials.append(material(key))
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    wood.tag_pieces(mesh, pieces)
    mesh.update()
    return mesh


def build_furniture(house, coll: Optional["bpy.types.Collection"] = None) -> List["bpy.types.Object"]:
    interior = layout.furnish(house)
    if not interior.plans:
        return []
    coll = coll or common.get_subcollection("Furniture")
    style = shapes.style_of(getattr(house, "style", None))
    out = []
    for piece in interior.pieces():
        mesh = _mesh(piece, style)
        obj = bpy.data.objects.new(mesh.name, mesh)
        coll.objects.link(obj)
        common.shade_flat(obj)
        obj["aig_type"] = "furniture"
        obj["aig_room"] = piece.room
        obj["aig_furniture"] = piece.type
        obj["aig_id"] = piece.id
        obj["aig_level"] = int(piece.level)
        obj["aig_style"] = style
        out.append(obj)
    return out


def cutaway(house, scene: Optional["bpy.types.Scene"] = None, level: int = 0) -> List["bpy.types.Object"]:
    """Hide the roof and the floors above ``level`` from the render (not from the viewport or
    the glTF): the rooms of that floor and their furniture are seen from above. Return what
    it hid."""
    coll = bpy.data.collections.get(common.HOUSE_COLLECTION)
    hidden = []
    if coll is None:
        return hidden
    for obj in coll.all_objects:
        kind = str(obj.get("aig_type", ""))
        if kind.startswith("roof") or ("aig_level" in obj and int(obj["aig_level"]) > level
                                       and kind not in ("terrain", "vegetation")):
            obj.hide_render = True
            hidden.append(obj)
    return hidden
