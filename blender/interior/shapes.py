"""The shape of every piece of furniture: a few boxes (pure Python, no bpy).

Low-poly and stylised, like the rest of the house: a bed is a frame, a mattress, a duvet, the
pillows and a headboard. Blender (blender/interior/furniture.py) and the 3D view of the web
(web/builder/furniture.js, the same boxes: web/tests/fixtures/furniture.json keeps both equal)
build them from here.

``boxes(type, width, depth, height)`` -> ``[(material, (x0, y0, z0), (x1, y1, z1)), ...]`` in
the frame of the piece: x along its front (-width/2 .. width/2), y from its back (-depth/2) to
its front (+depth/2), z up from the floor. A few parts stand outside the footprint on purpose
(the chair of a desk, in the free space in front of it).

The materials are keys of ``MATERIALS``: the Blender palette has one material per key
(blender/materials/palette.py) and the web one per key (web/builder/textures.js).

The style of the house (``House.style``) dresses every piece (``boxes(..., style)``): its own
colours (``STYLE_MATERIALS``: a material ``<style>_<key>`` replaces ``<key>``, e.g. the white
lacquer of a modern house instead of the oak) and, where it is cheap, its own shape: the benches
of a medieval table instead of chairs, a trestle under it, a tall headboard with posts; slim
metal legs and an upholstered headboard in a modern house; stepped headboards and crested
chairs in a fantasy one. A cottage keeps the look of always. The footprint of a piece (width,
depth, height) never changes with the style: the layout of a room is the same in every style.
"""

from __future__ import annotations

import math
from typing import List, Tuple

Box = Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]

#: material key -> (Blender palette key, flat colour sRGB hex for the web view)
MATERIALS = {
    "wood": ("FURNITURE", "#a87a50"),
    "dark_wood": ("FRAME", "#5d4532"),
    "fabric": ("FABRIC", "#7d8f9e"),
    "cushion": ("CUSHION", "#c9b48f"),
    "linen": ("LINEN", "#ece6da"),
    "ceramic": ("CERAMIC", "#f1efea"),
    "metal": ("METAL", "#9aa0a6"),
    "top": ("COUNTERTOP", "#d9d3c7"),
    "dark": ("SCREEN", "#2b2d31"),
    "glass": ("GLASS", "#a9cde0"),
    "paint": ("CAR_PAINT", "#9c3b30"),
    "pot": ("POT", "#b5653e"),
    "leaf": ("FOLIAGE", "#4f7a3a"),
    # the styles (STYLE_MATERIALS): "FURNITURE" / "FRAME" = the wood shader in that colour
    "medieval_wood": ("FURNITURE", "#6e4a2c"),  # dark oak
    "medieval_dark_wood": ("FRAME", "#3a281a"),  # bog oak
    "medieval_fabric": ("FABRIC", "#7b3328"),  # red wool
    "medieval_cushion": ("CUSHION", "#9c8460"),  # hide
    "medieval_linen": ("LINEN", "#d8ccb4"),  # flax
    "medieval_metal": ("METAL", "#4b4b4d"),  # wrought iron
    "medieval_top": ("COUNTERTOP", "#8a8478"),  # a stone slab
    "modern_wood": ("COUNTERTOP", "#f3f2ee"),  # white lacquer
    "modern_dark_wood": ("COUNTERTOP", "#2e3033"),  # graphite
    "modern_fabric": ("FABRIC", "#8d9196"),  # grey felt
    "modern_cushion": ("CUSHION", "#d7d6d2"),
    "modern_linen": ("LINEN", "#f6f6f4"),
    "modern_metal": ("METAL", "#c9ccd0"),  # brushed steel
    "modern_top": ("COUNTERTOP", "#ececea"),  # white quartz
    "fantasy_wood": ("FURNITURE", "#a0663f"),  # honey
    "fantasy_dark_wood": ("FRAME", "#5a3b56"),  # plum, the timber of the walls
    "fantasy_fabric": ("FABRIC", "#2f8079"),  # teal velvet, the window frames
    "fantasy_cushion": ("CUSHION", "#d9a441"),  # gold
    "fantasy_linen": ("LINEN", "#f2e1ee"),  # pink
    "fantasy_metal": ("METAL", "#c8a24a"),  # brass
    "fantasy_top": ("COUNTERTOP", "#b9d3c9"),  # sea-green tiles
}

#: The styles of a house (blender/model/edits.py STYLES); any other: cottage.
STYLES = ("cottage", "medieval", "modern", "fantasy")
#: Roughness and metalness of the materials of a style that differ from their palette key
#: (Blender: the Principled BSDF; the web: MeshStandardMaterial).
FINISH = {
    "modern_wood": (0.25, 0.0), "modern_dark_wood": (0.3, 0.0), "modern_top": (0.2, 0.0),
    "medieval_metal": (0.6, 0.7), "fantasy_metal": (0.3, 0.8),
}


def style_of(style) -> str:
    """The style of the furniture: the style of the house, cottage when unknown."""
    return style if style in STYLES else "cottage"


def material(key: str, style: str) -> str:
    """The material of ``key`` in ``style``: ``<style>_<key>`` when the style has its own."""
    styled = "%s_%s" % (style, key)
    return styled if styled in MATERIALS else key


def _r(v: float) -> float:
    return round(float(v), 4)


def _n(v: float) -> int:
    """floor, the same in JavaScript (Math.floor(v + 1e-9))."""
    return int(math.floor(v + 1e-9))


class _B:
    def __init__(self, style: str = "cottage"):
        self.out: List[Box] = []
        self.style = style

    def box(self, mat, x0, y0, z0, x1, y1, z1):
        if x1 - x0 > 1e-6 and y1 - y0 > 1e-6 and z1 - z0 > 1e-6:
            self.out.append((mat, (_r(x0), _r(y0), _r(z0)), (_r(x1), _r(y1), _r(z1))))

    def legs(self, mat, x0, y0, x1, y1, z1, s=0.05):
        for x in (x0, x1 - s):
            for y in (y0, y1 - s):
                self.box(mat, x, y, 0.0, x + s, y + s, z1)

    def support(self, x0, y0, x1, y1, z1, s=0.05):
        """What a top stands on, in the style: four legs (cottage), two solid ends (medieval),
        slim metal legs (modern), chunky legs (fantasy)."""
        if self.style == "medieval":
            e = min(0.06, (x1 - x0) / 4)
            self.box("dark_wood", x0, y0, 0.0, x0 + e, y1, z1)
            self.box("dark_wood", x1 - e, y0, 0.0, x1, y1, z1)
        elif self.style == "modern":
            self.legs("metal", x0, y0, x1, y1, z1, min(s, 0.03))
        elif self.style == "fantasy":
            t = min(s * 1.4, (x1 - x0) / 3, (y1 - y0) / 3)
            self.legs("dark_wood", x0, y0, x1, y1, z1, t)
        else:
            self.legs("dark_wood", x0, y0, x1, y1, z1, s)

    def chair(self, cx, cy, facing, mat="wood"):
        """A chair centred on (cx, cy) that faces +y (facing 1) or -y (facing -1); in the
        style: a stool (medieval), slim on metal legs (modern), a crest on its back (fantasy)."""
        s = 0.21
        if self.style == "medieval":
            self.box(mat, cx - 0.17, cy - 0.17, 0.42, cx + 0.17, cy + 0.17, 0.46)
            self.box("dark_wood", cx - 0.12, cy - 0.12, 0.0, cx + 0.12, cy + 0.12, 0.42)
            return
        modern = self.style == "modern"
        seat = 0.44 if modern else 0.43
        self.legs("metal" if modern else mat, cx - s, cy - s, cx + s, cy + s, seat,
                  0.025 if modern else 0.04)
        self.box(mat, cx - s, cy - s, seat, cx + s, cy + s, 0.47)
        back = cy - facing * s
        t = 0.025 if modern else 0.05
        top = {"modern": 0.82, "fantasy": 0.82}.get(self.style, 0.9)
        self.box(mat, cx - s, min(back, back + facing * t), 0.47, cx + s, max(back, back + facing * t), top)
        if self.style == "fantasy":  # a rounded crest: a narrower block on top
            self.box(mat, cx - s * 0.55, min(back, back + facing * t), top, cx + s * 0.55,
                     max(back, back + facing * t), top + 0.08)

    def bench(self, x0, y0, x1, y1, z1=0.45):
        """A bench of the style (the seats of a medieval table)."""
        self.box("wood", x0, y0, z1 - 0.05, x1, y1, z1)
        e = 0.06
        self.box("dark_wood", x0 + 0.06, y0 + 0.03, 0.0, x0 + 0.06 + e, y1 - 0.03, z1 - 0.05)
        self.box("dark_wood", x1 - 0.06 - e, y0 + 0.03, 0.0, x1 - 0.06, y1 - 0.03, z1 - 0.05)


def boxes(type_: str, w: float, d: float, h: float, style: str = "cottage") -> List[Box]:
    """The boxes of a piece in a style (``style_of``): the materials of the style."""
    style = style_of(style)
    out = _boxes(type_, float(w), float(d), float(h), style)
    if style == "cottage":
        return out
    return [(material(m, style), a, c) for m, a, c in out]


def _boxes(type_: str, w: float, d: float, h: float, style: str) -> List[Box]:
    x0, x1, y0, y1 = -w / 2, w / 2, -d / 2, d / 2
    b = _B(style)
    if type_ in ("bed", "bed_single"):
        frame = min(0.3, h * 0.55)
        if style == "modern":  # a platform on a recessed plinth
            frame = min(0.24, h * 0.45)
            b.box("dark_wood", x0 + 0.08, y0 + 0.08, 0.0, x1 - 0.08, y1 - 0.08, 0.08)
            b.box("wood", x0, y0, 0.08, x1, y1, frame)
        else:
            b.box("wood", x0, y0, 0.0, x1, y1, frame)
        b.box("linen", x0 + 0.04, y0 + 0.06, frame, x1 - 0.04, y1 - 0.04, h - 0.04)
        b.box("fabric", x0 + 0.02, y0 + min(0.62, d * 0.32), h - 0.12, x1 - 0.02, y1 - 0.02, h)
        n = 2 if w >= 1.2 else 1
        pw = (w - 0.2 - 0.1 * (n - 1)) / n
        for i in range(n):
            px = x0 + 0.1 + i * (pw + 0.1)
            b.box("cushion", px, y0 + 0.12, h - 0.04, px + pw, y0 + 0.5, h + 0.1)
        _headboard(b, x0, x1, y0, y1, h)
    elif type_ in ("nightstand", "sideboard"):
        b.box("wood", x0 + 0.02, y0, 0.08, x1 - 0.02, y1 - 0.02, h - 0.03)
        b.support(x0 + 0.02, y0, x1 - 0.02, y1 - 0.02, 0.08, 0.04)
        b.box("dark_wood", x0, y0, h - 0.03, x1, y1, h)
        if style != "modern":  # (modern: handleless)
            b.box("metal", -0.06, y1 - 0.02, h - 0.16, 0.06, y1, h - 0.13)
    elif type_ == "wardrobe":
        b.box("wood", x0, y0, 0.0, x1, y1 - 0.02, h)
        b.box("dark_wood", x0 + 0.03, y1 - 0.02, 0.05, -0.005, y1, h - 0.05)
        b.box("dark_wood", 0.005, y1 - 0.02, 0.05, x1 - 0.03, y1, h - 0.05)
        if style == "modern":  # handleless: a recessed grip along the top
            b.box("dark", x0 + 0.03, y1 - 0.021, h - 0.09, x1 - 0.03, y1 - 0.001, h - 0.06)
        else:
            b.box("metal", -0.05, y1, h * 0.45, -0.03, y1 + 0.02, h * 0.6)
            b.box("metal", 0.03, y1, h * 0.45, 0.05, y1 + 0.02, h * 0.6)
        if style == "medieval":  # iron straps across the doors
            for z in (h * 0.2, h * 0.8):
                b.box("metal", x0 + 0.05, y1, z, x1 - 0.05, y1 + 0.01, z + 0.05)
    elif type_ == "desk":
        b.box("wood", x0, y0, h - 0.04, x1, y1, h)
        b.support(x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.04)
        b.box("wood", x1 - 0.42, y0 + 0.02, h - 0.2, x1 - 0.04, y1 - 0.04, h - 0.04)
        b.chair(0.0, y1 + 0.18, -1)
    elif type_ in ("bookshelf", "shelf"):
        side = "wood" if type_ == "bookshelf" else "metal"
        b.box(side, x0, y0, 0.0, x0 + 0.03, y1, h)
        b.box(side, x1 - 0.03, y0, 0.0, x1, y1, h)
        b.box("dark_wood" if type_ == "bookshelf" else "metal", x0 + 0.03, y0, 0.0, x1 - 0.03, y0 + 0.02, h)
        n = 5
        for i in range(n + 1):
            z = 0.05 + i * (h - 0.08) / n
            b.box("wood", x0 + 0.03, y0, z, x1 - 0.03, y1, z + 0.025)
            if i < n:
                # books (or boxes on a shelf) on every board, of a few widths
                gap = (h - 0.08) / n
                fill = x0 + 0.05
                k = 0
                while fill < x1 - 0.12:
                    bw = (0.05, 0.09, 0.07, 0.12)[(i + k) % 4] * (3.0 if type_ == "shelf" else 1.0)
                    top = z + 0.025 + gap * (0.72 if (i + k) % 3 else 0.6)
                    b.box("fabric" if (i + k) % 2 else "cushion", fill, y0 + 0.04, z + 0.025,
                          min(fill + bw, x1 - 0.05), y1 - 0.03, min(top, z + gap - 0.02))
                    fill += bw + (0.01 if type_ == "bookshelf" else 0.08)
                    k += 1
    elif type_ in ("sofa", "armchair"):
        arm = min(0.18, w * 0.2)
        if style == "medieval":  # a wooden settle with cushions
            arm = min(0.08, w * 0.1)
            b.box("wood", x0, y0, 0.0, x1, y1, 0.42)
            b.box("wood", x0, y0, 0.42, x1, y0 + 0.08, h)
            b.box("dark_wood", x0, y0, 0.42, x0 + arm, y1, 0.66)
            b.box("dark_wood", x1 - arm, y0, 0.42, x1, y1, 0.66)
            b.box("fabric", x0 + arm, y0 + 0.08, 0.42, x1 - arm, y0 + 0.2, h - 0.05)
        else:
            if style == "modern":  # thin arms, on slim metal legs
                arm = min(0.1, w * 0.12)
                b.legs("metal", x0 + 0.06, y0 + 0.06, x1 - 0.06, y1 - 0.06, 0.1, 0.03)
            else:
                b.box("dark_wood", x0 + 0.05, y0 + 0.05, 0.0, x1 - 0.05, y1 - 0.05, 0.1)
            b.box("fabric", x0, y0, 0.1, x1, y1, 0.42)
            b.box("fabric", x0, y0, 0.42, x1, y0 + 0.22, h)
            b.box("fabric", x0, y0, 0.42, x0 + arm, y1, 0.62)
            b.box("fabric", x1 - arm, y0, 0.42, x1, y1, 0.62)
            if style == "fantasy":  # a bolster along the back
                b.box("cushion", x0 + arm, y0 + 0.22, h - 0.12, x1 - arm, y0 + 0.36, h)
        n = max(1, _n((w - 2 * arm) / 0.62))
        cw = (w - 2 * arm) / n
        for i in range(n):
            cx = x0 + arm + i * cw
            b.box("cushion", cx + 0.01, y0 + 0.22, 0.42, cx + cw - 0.01, y1 - 0.02, 0.5)
    elif type_ == "coffee_table":
        b.box("wood", x0, y0, h - 0.04, x1, y1, h)
        b.support(x0 + 0.03, y0 + 0.03, x1 - 0.03, y1 - 0.03, h - 0.04)
        if style != "modern":
            b.box("dark_wood", x0 + 0.05, y0 + 0.05, 0.1, x1 - 0.05, y1 - 0.05, 0.12)
    elif type_ == "tv_unit":
        b.box("wood", x0, y0, 0.0, x1, y1, h)
        sw = min(1.2, w * 0.75)
        b.box("dark", -0.12, -0.08, h, 0.12, 0.08, h + 0.08)
        b.box("dark", -sw / 2, -0.04, h + 0.08, sw / 2, 0.0, h + 0.08 + sw * 0.56)
    elif type_ == "dining_table":
        seats = 0.55 if d > 1.4 else 0.0
        td = d - 2 * seats
        if style == "medieval":  # a thick board on trestles, benches on both sides
            b.box("wood", x0, -td / 2, h - 0.06, x1, td / 2, h)
            for tx in (x0 + 0.15, x1 - 0.23):
                b.box("dark_wood", tx, -td / 2 + 0.08, 0.0, tx + 0.08, td / 2 - 0.08, h - 0.06)
            b.box("dark_wood", x0 + 0.23, -0.04, 0.25, x1 - 0.23, 0.04, 0.33)
            if seats:
                b.bench(x0 + 0.05, -td / 2 - 0.45, x1 - 0.05, -td / 2 - 0.12)
                b.bench(x0 + 0.05, td / 2 + 0.12, x1 - 0.05, td / 2 + 0.45)
            return b.out
        b.box("wood", x0, -td / 2, h - (0.03 if style == "modern" else 0.04), x1, td / 2, h)
        b.support(x0 + 0.05, -td / 2 + 0.05, x1 - 0.05, td / 2 - 0.05, h - 0.04, 0.07)
        if seats:
            n = max(1, _n(w / 0.6))
            for i in range(n):
                cx = x0 + (i + 0.5) * w / n
                b.chair(cx, -td / 2 - 0.27, 1)
                b.chair(cx, td / 2 + 0.27, -1)
    elif type_ in ("counter", "sink", "stove", "island"):
        body = "metal" if type_ == "stove" else "wood"
        b.box("dark", x0 + 0.02, y0, 0.0, x1 - 0.02, y1 - 0.06, 0.1)
        b.box(body, x0, y0, 0.1, x1, y1 - 0.02, h - 0.04)
        over = 0.25 if type_ == "island" else 0.02
        b.box("top", x0, y0, h - 0.04, x1, y1 + over, h)
        if type_ != "stove":  # the doors of the cabinets: a seam every 0.6 m
            n = max(1, _n(w / 0.6 + 0.5))
            for i in range(1, n):
                sx = x0 + i * w / n
                b.box("dark_wood", sx - 0.004, y1 - 0.025, 0.14, sx + 0.004, y1 - 0.015, h - 0.08)
        if type_ == "sink":
            b.box("metal", -0.3, -0.18, h, 0.3, 0.2, h + 0.006)
            b.box("metal", -0.02, y0 + 0.04, h, 0.02, y0 + 0.08, h + 0.3)
            b.box("metal", -0.02, y0 + 0.04, h + 0.26, 0.02, y0 + 0.24, h + 0.3)
        if type_ == "stove":
            for bx in (-0.13, 0.13):
                for by in (-0.12, 0.12):
                    b.box("dark", bx - 0.09, by - 0.09, h, bx + 0.09, by + 0.09, h + 0.012)
            b.box("dark", x0 + 0.06, y1 - 0.02, 0.18, x1 - 0.06, y1, h - 0.14)
    elif type_ == "fridge":
        b.box("ceramic", x0, y0, 0.0, x1, y1 - 0.02, h)
        b.box("metal", x0 + 0.02, y1 - 0.02, h * 0.62, x1 - 0.02, y1 - 0.01, h * 0.62 + 0.01)
        b.box("metal", x1 - 0.1, y1 - 0.01, h * 0.66, x1 - 0.07, y1 + 0.03, h * 0.9)
        b.box("metal", x1 - 0.1, y1 - 0.01, h * 0.35, x1 - 0.07, y1 + 0.03, h * 0.55)
    elif type_ == "toilet":
        b.box("ceramic", x0, y0, 0.3, x1, y0 + 0.18, h)
        b.box("ceramic", x0 + 0.04, y0 + 0.15, 0.0, x1 - 0.04, y1 - 0.08, 0.38)
        b.box("ceramic", x0 + 0.02, y0 + 0.16, 0.38, x1 - 0.02, y1, 0.42)
    elif type_ == "washbasin":
        b.box("wood", x0 + 0.03, y0, 0.0, x1 - 0.03, y1 - 0.04, h - 0.08)
        b.box("ceramic", x0, y0, h - 0.08, x1, y1, h)
        b.box("metal", -0.02, y0 + 0.03, h, 0.02, y0 + 0.07, h + 0.2)
        b.box("glass", x0 + 0.05, y0, h + 0.3, x1 - 0.05, y0 + 0.02, min(h + 1.0, 2.0))
    elif type_ == "shower":
        b.box("ceramic", x0, y0, 0.0, x1, y1, 0.06)
        b.box("glass", x0, y1 - 0.02, 0.06, x1, y1, h)
        b.box("glass", x1 - 0.02, y0, 0.06, x1, y1, h)
        b.box("metal", -0.02, y0, h - 0.25, 0.02, y0 + 0.25, h - 0.21)
        b.box("metal", -0.1, y0 + 0.16, h - 0.27, 0.1, y0 + 0.3, h - 0.25)
    elif type_ == "bathtub":
        r = 0.08
        b.box("ceramic", x0, y0, 0.0, x1, y1, 0.12)
        b.box("ceramic", x0, y0, 0.12, x1, y0 + r, h)
        b.box("ceramic", x0, y1 - r, 0.12, x1, y1, h)
        b.box("ceramic", x0, y0 + r, 0.12, x0 + r, y1 - r, h)
        b.box("ceramic", x1 - r, y0 + r, 0.12, x1, y1 - r, h)
        b.box("glass", x0 + r, y0 + r, 0.12, x1 - r, y1 - r, h * 0.7)
        b.box("metal", x0 + r, -0.02, h - 0.02, x0 + r + 0.15, 0.02, h + 0.06)
    elif type_ == "bench":
        b.box("wood", x0, y0, h - 0.05, x1, y1, h)
        b.support(x0 + 0.04, y0 + 0.03, x1 - 0.04, y1 - 0.03, h - 0.05)
    elif type_ == "coat_rack":
        b.box("dark_wood", x0, y0, h - 0.6, x1, y0 + 0.03, h - 0.5)
        b.box("wood", x0, y0, h - 0.62, x1, y0 + 0.02, h - 0.02)
        n = max(2, _n(w / 0.15))
        for i in range(n):
            hx = x0 + (i + 0.5) * w / n
            b.box("metal", hx - 0.01, y0 + 0.02, h - 0.48, hx + 0.01, y0 + 0.1, h - 0.46)
        b.box("dark_wood", x0 + 0.02, y0, 0.0, x1 - 0.02, y1, 0.04)
        b.box("fabric", x0 + 0.08, y0 + 0.04, h - 1.1, x0 + 0.08 + min(0.3, w * 0.4), y0 + 0.2, h - 0.48)
    elif type_ == "plant":
        pr = min(w, d) * 0.32
        b.box("pot", -pr, -pr, 0.0, pr, pr, h * 0.32)
        b.box("leaf", -w / 2, -d / 2, h * 0.32, w / 2, d / 2, h * 0.75)
        b.box("leaf", -w * 0.32, -d * 0.32, h * 0.75, w * 0.32, d * 0.32, h)
    elif type_ == "car":
        wheel = 0.33
        b.box("paint", x0, y0 + 0.05, wheel * 0.7, x1, y1 - 0.05, h * 0.55)
        b.box("paint", x0 + 0.12, -d * 0.24, h * 0.55, x1 - 0.12, d * 0.18, h)
        b.box("dark", x0 + 0.1, -d * 0.24 + 0.05, h * 0.58, x1 - 0.1, d * 0.18 - 0.05, h * 0.94)
        for wy in (y0 + 0.75, y1 - 0.8):
            for wx in (x0, x1 - 0.22):
                b.box("dark", wx, wy - wheel, 0.0, wx + 0.22, wy + wheel, wheel * 2)
        b.box("ceramic", x0 + 0.15, y1 - 0.06, h * 0.4, x0 + 0.45, y1 - 0.02, h * 0.5)
        b.box("ceramic", x1 - 0.45, y1 - 0.06, h * 0.4, x1 - 0.15, y1 - 0.02, h * 0.5)
    elif type_ == "workbench":
        b.box("wood", x0, y0, h - 0.05, x1, y1, h)
        b.legs("dark_wood", x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.05, 0.06)
        b.box("wood", x0 + 0.05, y0 + 0.05, 0.15, x1 - 0.05, y1 - 0.05, 0.18)
        b.box("dark_wood", x0, y0, h, x1, y0 + 0.02, h + 0.7)
        for i, tx in enumerate((x0 + 0.2, x0 + 0.45, x0 + 0.7)):
            b.box("metal", tx, y0 + 0.02, h + 0.3 + 0.08 * i, tx + 0.04, y0 + 0.05, h + 0.55)
    else:  # an unknown type: a plain block
        b.box("wood", x0, y0, 0.0, x1, y1, h)
    return b.out


def _headboard(b: _B, x0, x1, y0, y1, h):
    """The headboard of a bed, in the style of the house."""
    top = max(h + 0.35, 0.95)
    if b.style == "medieval":  # tall, between two posts; a low footboard
        p = 0.08
        b.box("dark_wood", x0 + p, y0, 0.0, x1 - p, y0 + 0.06, top - 0.08)
        for px in (x0, x1 - p):
            b.box("dark_wood", px, y0, 0.0, px + p, y0 + p, top)
        b.box("dark_wood", x0, y1 - 0.06, 0.0, x1, y1, h + 0.12)
    elif b.style == "modern":  # low, wide and upholstered
        b.box("fabric", x0, y0, 0.08, x1, y0 + 0.1, top - 0.1)
    elif b.style == "fantasy":  # stepped like an arch
        b.box("dark_wood", x0, y0, 0.0, x1, y0 + 0.06, top - 0.3)
        b.box("dark_wood", x0 + (x1 - x0) * 0.2, y0, top - 0.3, x1 - (x1 - x0) * 0.2, y0 + 0.06, top - 0.12)
        b.box("fabric", x0 + (x1 - x0) * 0.38, y0, top - 0.12, x1 - (x1 - x0) * 0.38, y0 + 0.06, top)
    else:
        b.box("dark_wood", x0, y0, 0.0, x1, y0 + 0.06, top)


def rotate(box: Box, rotation: int, cx: float, cy: float, base: float = 0.0) -> Box:
    """A box of a piece in the world: turned ``rotation`` degrees (a multiple of 90)
    counter-clockwise about its centre, the centre at (cx, cy), the floor at ``base``."""
    mat, (x0, y0, z0), (x1, y1, z1) = box
    r = int(rotation) % 360
    corners = [(x0, y0), (x1, y1)]
    if r == 90:
        corners = [(-y, x) for x, y in corners]
    elif r == 180:
        corners = [(-x, -y) for x, y in corners]
    elif r == 270:
        corners = [(y, -x) for x, y in corners]
    (ax, ay), (bx, by) = corners
    return (mat, (_r(cx + min(ax, bx)), _r(cy + min(ay, by)), _r(base + z0)),
            (_r(cx + max(ax, bx)), _r(cy + max(ay, by)), _r(base + z1)))
