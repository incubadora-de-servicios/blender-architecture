"""Wood (README section 13): grain, irregularity, pieces that are slightly different.

One shader for every wooden part (floors, door planks, frames, lintels, the roof
soffit, trunks). It reads two optional face attributes the generators write:

* ``aig_piece`` - a number per piece (plank, beam): each piece gets its own shade
  and its own grain, so a door reads as planks and not as one board;
* ``aig_grain`` - 1 when the grain runs along Z (vertical planks, posts), 0 along
  the local X of the object (the default: floor boards, beams, lintels).

Without them (other objects) the grain runs along X and the shade comes from the
object, so two beams never look identical either.
"""

from __future__ import annotations

from typing import Iterable, Optional, Sequence

import bpy

from . import nodes as nd

#: dark, light per key
WOOD_COLORS = {
    "WOOD": ((0.20, 0.11, 0.055, 1.0), (0.42, 0.26, 0.14, 1.0)),
    "FRAME": ((0.12, 0.07, 0.04, 1.0), (0.27, 0.16, 0.09, 1.0)),
    "BEAM": ((0.16, 0.10, 0.06, 1.0), (0.34, 0.22, 0.13, 1.0)),
    # furniture: a lighter oak
    "FURNITURE": ((0.30, 0.17, 0.08, 1.0), (0.58, 0.38, 0.20, 1.0)),
}


#: Painted wood per style: (dark, light) of the door leaves (WOOD) and the frames (FRAME).
STYLE_COLORS = {
    # fantasy: a red door and teal window frames
    "fantasy": {"WOOD": ((0.26, 0.035, 0.03, 1.0), (0.48, 0.08, 0.06, 1.0)),
                "FRAME": ((0.02, 0.15, 0.14, 1.0), (0.05, 0.30, 0.27, 1.0))},
}


def build(mat, key: str = "WOOD", style: Optional[str] = None, colors=None) -> None:
    """``colors``: (dark, light) of this material (the furniture of a style), else the colours
    of ``key`` in ``style``."""
    dark, light = colors or STYLE_COLORS.get(style or "", {}).get(key) or WOOD_COLORS.get(key, WOOD_COLORS["WOOD"])
    g = nd.Graph(mat.node_tree)
    coords = g.out(g.node("ShaderNodeTexCoord"), "Object")
    attribute = lambda name: g.out(  # noqa: E731
        g.node("ShaderNodeAttribute", {"attribute_name": name, "attribute_type": "GEOMETRY"}),
        "Factor")
    piece = g.math("ADD", attribute("aig_piece"),
                   g.out(g.node("ShaderNodeObjectInfo"), "Random"))
    grain_z = attribute("aig_grain")

    # Grain along X, or along Z (swap X and Z), offset per piece.
    x, y, z = g.split(coords)
    swapped = g.xyz(z, y, x)
    mix = g.node("ShaderNodeMix", {"data_type": "VECTOR"})
    g.set(mix, "Factor", grain_z, "float")
    g.set(mix, "A", coords, "vector")
    g.set(mix, "B", swapped, "vector")
    along = g.vmath("ADD", g.out(mix, "Result", "vector"),
                    g.vmath("SCALE", g.xyz(3.7, 1.3, 2.9), scale=piece))
    streaks = g.out(g.node("ShaderNodeMapping", Vector=along, Scale=(0.7, 16.0, 16.0)))
    fibre = g.node("ShaderNodeTexNoise", Vector=streaks, Scale=2.2, Detail=3.0, Roughness=0.6,
                   Distortion=0.8)
    bands = g.node("ShaderNodeTexWave", {"wave_type": "BANDS", "bands_direction": "Y"},
                   Vector=along, Scale=3.5, Distortion=6.0, Detail=2.0)
    grain = g.math("ADD", g.math("MULTIPLY", g.out(fibre, "Factor"), 0.7),
                   g.math("MULTIPLY", g.out(bands, "Factor"), 0.3))
    color = g.ramp(grain, [(0.3, dark), (0.72, light)])
    # each piece slightly lighter or darker, a touch warmer or colder
    shade = g.math("FRACT", g.math("MULTIPLY", piece, 7.31))
    hsv = g.node("ShaderNodeHueSaturation", Color=color,
                 Hue=g.math("ADD", 0.49, g.math("MULTIPLY", shade, 0.02)),
                 Value=g.math("ADD", 0.86, g.math("MULTIPLY", shade, 0.28)))
    nd.principled(g, g.out(hsv), roughness=0.72,
                  normal=nd.bump(g, g.out(fibre, "Factor"), strength=0.18, distance=0.01))


def tag_pieces(mesh: "bpy.types.Mesh", pieces: Sequence[float], grain_z: Iterable[bool] = ()) -> None:
    """Write ``aig_piece`` (and ``aig_grain``) per face of ``mesh``."""
    attr = mesh.attributes.get("aig_piece") or mesh.attributes.new("aig_piece", "FLOAT", "FACE")
    attr.data.foreach_set("value", [float(p) for p in pieces])
    grain = list(grain_z)
    if grain:
        attr = mesh.attributes.get("aig_grain") or mesh.attributes.new("aig_grain", "FLOAT", "FACE")
        attr.data.foreach_set("value", [1.0 if v else 0.0 for v in grain])
