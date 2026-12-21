"""Terraces and balconies (README section 29: "Añade una terraza orientada al sur").

A :class:`Terrace` is a platform outside one facade of a floor: on the ground floor a deck a
level with the floor, on an upper floor a balcony (a slab with a railing). It is placed by the
facade it leans on (``side``: the outermost line of the floor on that side), where along it
(``position`` 0..1, its centre, like a door on a wall) and its ``width`` (along the facade) and
``depth`` (out from it), so it follows the house when rooms move or the house is resized.
Optional: a ``railing`` (default: on a balcony, not on a deck) and a ``cover`` (``pergola``:
posts, beams and rafters; ``roof``: posts and a lean-to roof).

``pieces`` gives its solids as (material key, bottom polygon, top polygon), in the materials of
the house's style (blender/interior/shapes.py), the same way the stairs do: Blender meshes them
(blender/geometry/terrace.py) and the 3D view of the web has a copy in JavaScript
(web/builder/terrace.js, the same numbers: web/tests/fixtures/terraces.json).

The rules (blender/model/rules.py): ``terrace_detached`` (error) when less than
``TOUCH`` metres of its inner edge lean on an exterior wall of its floor (a facade with a
recess); ``terrace_no_door`` (warning) when no door of its floor opens onto it. A door of an
upper floor that opens onto a balcony is not ``door_to_void``. The studies of the physics
(energy, daylight, acoustics, condensation) ignore terraces: their covers do not shade the
windows yet.

Pure Python, no bpy.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

SIDES = ("south", "east", "north", "west")
COVERS = ("none", "pergola", "roof")
#: Limits (metres).
WIDTH = (1.0, 20.0)
DEPTH = (0.8, 6.0)
#: Defaults: a deck on the ground, a balcony above.
DECK = (4.0, 2.5)
BALCONY = (3.0, 1.4)
#: Its top is level with the floor of its storey (the floor slabs sit LIFT above base_z: no step
#: at the door); a deck is this thick.
LIFT = 0.02
DECK_THICK = 0.15
SLAB = 0.18  # a balcony slab
#: Railings (CTE DB-SUA 1, 3.2.1): 0.9 m while the drop is under 6 m, 1.1 m above.
RAIL = 0.9
RAIL_HIGH = 1.1
POST = 0.07
POST_STEP = 1.6
#: A pergola / porch roof: its posts and beams.
COVER_POST = 0.12
COVER_STEP = 3.2
BEAM = (0.08, 0.2)
RAFTER = (0.05, 0.14)
RAFTER_STEP = 0.6
ROOF_SLOPE = 10.0  # degrees
ROOF_THICK = 0.08
#: The least length of its inner edge on a wall.
TOUCH = 1.0
ID = re.compile(r"[a-z][a-z0-9_]{0,39}")
Point = Tuple[float, float]
Piece = Tuple[str, List[Tuple[float, float, float]], List[Tuple[float, float, float]]]


def _r(v: float) -> float:
    return round(float(v), 5)


@dataclass
class Terrace:
    id: str = "terrace"
    side: str = "south"
    level: int = 0
    width: float = DECK[0]
    depth: float = DECK[1]
    position: float = 0.5
    #: None: on a balcony (level >= 1), not on a deck.
    railing: Optional[bool] = None
    cover: str = "none"

    def validate(self) -> None:
        from .house import ValidationError
        if not isinstance(self.id, str) or not ID.fullmatch(self.id):
            raise ValidationError("a terrace id is a lower-case letter, then letters, digits or _")
        if self.side not in SIDES:
            raise ValidationError("terrace %s: side is %s, not %s" % (self.id, ", ".join(SIDES), self.side))
        if self.cover not in COVERS:
            raise ValidationError("terrace %s: cover is %s, not %s" % (self.id, ", ".join(COVERS), self.cover))
        for value, (lo, hi), label in ((self.width, WIDTH, "width"), (self.depth, DEPTH, "depth")):
            if not (isinstance(value, (int, float)) and math.isfinite(value) and lo - 1e-9 <= value <= hi + 1e-9):
                raise ValidationError("terrace %s: %s is %g to %g m, not %s" % (self.id, label, lo, hi, value))
        if not (isinstance(self.position, (int, float)) and 0.0 <= self.position <= 1.0):
            raise ValidationError("terrace %s: position is 0 to 1, not %s" % (self.id, self.position))
        if int(self.level) < 0:
            raise ValidationError("terrace %s: level is 0 or more" % self.id)

    @property
    def has_railing(self) -> bool:
        return bool(self.level) if self.railing is None else bool(self.railing)

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"id": self.id, "side": self.side, "level": int(self.level),
                               "width": _r(self.width), "depth": _r(self.depth), "position": _r(self.position)}
        if self.railing is not None:
            out["railing"] = bool(self.railing)
        if self.cover != "none":
            out["cover"] = self.cover
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Terrace":
        if not isinstance(data, dict):
            raise ValueError("a terrace is an object")
        known = {"id", "side", "level", "width", "depth", "position", "railing", "cover"}
        extra = sorted(set(data) - known)
        if extra:
            raise ValueError("unknown terrace field(s): %s" % ", ".join(extra))
        level = int(data.get("level", 0))
        w, d = DECK if level == 0 else BALCONY
        return cls(id=str(data.get("id", "terrace")), side=str(data.get("side", "south")), level=level,
                   width=float(data.get("width", w)), depth=float(data.get("depth", d)),
                   position=float(data.get("position", 0.5)),
                   railing=None if data.get("railing") is None else bool(data["railing"]),
                   cover=str(data.get("cover", "none")))


# ---------------------------------------------------------------------------------------------
# where it is
# ---------------------------------------------------------------------------------------------


@dataclass
class Placed:
    """A terrace in the world: its rectangle [x0, y0, x1, y1], its inner edge (the facade line:
    axis 'x' or 'y' and its coordinate), the outward direction, the top of its floor."""
    terrace: Terrace
    rect: Tuple[float, float, float, float]
    axis: str
    line: float
    out: Tuple[int, int]
    top: float
    drop: float
    span: Tuple[float, float]


OUT = {"south": (0, -1), "north": (0, 1), "east": (1, 0), "west": (-1, 0)}


def place(house, t: Terrace) -> Optional[Placed]:
    """Where a terrace is (None when its floor does not exist)."""
    f = next((f for f in house.floors if f.level == int(t.level)), None)
    if f is None or not f.rooms:
        return None
    x0, y0, x1, y1 = f.bounds()
    w, d = float(t.width), float(t.depth)
    if t.side in ("south", "north"):
        c = x0 + float(t.position) * (x1 - x0)
        line = y0 if t.side == "south" else y1
        a, b = (line - d, line) if t.side == "south" else (line, line + d)
        rect, axis, span = (c - w / 2, a, c + w / 2, b), "y", (c - w / 2, c + w / 2)
    else:
        c = y0 + float(t.position) * (y1 - y0)
        line = x1 if t.side == "east" else x0
        a, b = (line, line + d) if t.side == "east" else (line - d, line)
        rect, axis, span = (a, c - w / 2, b, c + w / 2), "x", (c - w / 2, c + w / 2)
    base = house.base_z(int(t.level))
    top = base + LIFT
    return Placed(t, tuple(_r(v) for v in rect), axis, _r(line), OUT[t.side], _r(top),
                  _r(max(top, 0.0)), (_r(span[0]), _r(span[1])))


def to_dict(house, p: Placed) -> Dict[str, Any]:
    """A placed terrace for the MCP answers: the model, its rectangle, the top of its deck,
    how much of it leans on a wall and the doors onto it."""
    return dict(p.terrace.to_dict(), rect=list(p.rect), top=p.top, railing=p.terrace.has_railing,
                touching=_r(touching(house, p)), doors=doors_onto(house, p))


def placed(house) -> List[Placed]:
    out = []
    for t in getattr(house, "terraces", None) or []:
        p = place(house, t)
        if p is not None:
            out.append(p)
    return out


def facade_walls(house, p: Placed):
    """The exterior walls of its floor on its inner edge that face its way."""
    f = house.floor(int(p.terrace.level))
    out = []
    for w in f.walls(base_z=house.base_z(f.level)):
        if not w.exterior:
            continue
        (ax, ay), (bx, by) = w.start, w.end
        if p.axis == "y" and abs(ay - by) < 1e-6 and abs(ay - p.line) < 1e-4:
            lo, hi = sorted((ax, bx))
        elif p.axis == "x" and abs(ax - bx) < 1e-6 and abs(ax - p.line) < 1e-4:
            lo, hi = sorted((ay, by))
        else:
            continue
        nx, ny = f.outward(w)
        if nx * p.out[0] + ny * p.out[1] <= 0.5:
            continue
        out.append((w, lo, hi))
    return out


def touching(house, p: Placed) -> float:
    """How many metres of its inner edge lean on an exterior wall."""
    return sum(max(0.0, min(hi, p.span[1]) - max(lo, p.span[0])) for _, lo, hi in facade_walls(house, p))


def doors_onto(house, p: Placed) -> List[int]:
    """The indices (in its floor's doors) of the doors that open onto it."""
    f = house.floor(int(p.terrace.level))
    walls = {w.id: (w, lo, hi) for w, lo, hi in facade_walls(house, p)}
    out = []
    for i, d in enumerate(f.doors):
        if d.wall not in walls:
            continue
        w, lo, hi = walls[d.wall]
        a, b = d.span(w.length)
        (sx, sy), (ex, ey) = w.start, w.end
        along = (sx, ex) if p.axis == "y" else (sy, ey)
        u0 = along[0] + (along[1] - along[0]) * a / w.length
        u1 = along[0] + (along[1] - along[0]) * b / w.length
        u0, u1 = sorted((u0, u1))
        if u0 >= p.span[0] - 1e-6 and u1 <= p.span[1] + 1e-6:
            out.append(i)
    return out


def check(house) -> None:
    """The hard rules: each terrace valid, its floor exists, ids unique, no two of a floor overlap."""
    from .house import ValidationError
    seen = set()
    rects: Dict[int, List[Tuple[str, Tuple]]] = {}
    levels = {f.level for f in house.floors}
    for t in getattr(house, "terraces", None) or []:
        t.validate()
        if t.id in seen:
            raise ValidationError("two terraces are called %s" % t.id)
        seen.add(t.id)
        if int(t.level) not in levels:
            raise ValidationError("terrace %s: there is no floor %d" % (t.id, t.level))
        p = place(house, t)
        for other, r in rects.get(int(t.level), []):
            if min(p.rect[2], r[2]) - max(p.rect[0], r[0]) > 1e-4 and min(p.rect[3], r[3]) - max(p.rect[1], r[1]) > 1e-4:
                raise ValidationError("terraces %s and %s overlap" % (other, t.id))
        rects.setdefault(int(t.level), []).append((t.id, p.rect))


# ---------------------------------------------------------------------------------------------
# its solids
# ---------------------------------------------------------------------------------------------

#: The material of each part, by style (shapes.MATERIALS keys, styled by shapes.material).
LOOK = {
    "cottage": {"deck": "wood", "rail": "dark_wood", "glass": None, "post": "dark_wood", "cover": "dark_wood"},
    "medieval": {"deck": "top", "rail": "dark_wood", "glass": None, "post": "dark_wood", "cover": "dark_wood"},
    "modern": {"deck": "top", "rail": "metal", "glass": "glass", "post": "metal", "cover": "metal"},
    "fantasy": {"deck": "wood", "rail": "dark_wood", "glass": None, "post": "dark_wood", "cover": "dark_wood"},
    "scandinavian": {"deck": "wood", "rail": "dark_wood", "glass": None, "post": "dark_wood", "cover": "dark_wood"},
}


def _box(mat: str, x0: float, y0: float, x1: float, y1: float, z0: float, z1: float) -> Piece:
    quad = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return (mat, [(_r(x), _r(y), _r(z0)) for x, y in quad], [(_r(x), _r(y), _r(z1)) for x, y in quad])


def _steps(a: float, b: float, step: float) -> List[float]:
    n = max(1, int(math.ceil((b - a) / step - 1e-9)))
    return [a + (b - a) * i / n for i in range(n + 1)]


def pieces(house, p: Placed, style: str = "cottage") -> List[Piece]:
    """The solids of a placed terrace: deck / slab, railing, cover."""
    from ..interior import shapes
    style = shapes.style_of(style)
    look = LOOK[style]

    def m(part):
        return shapes.material(look[part], style)
    t = p.terrace
    x0, y0, x1, y1 = p.rect
    top = p.top
    thick = DECK_THICK if int(t.level) == 0 else SLAB
    out: List[Piece] = [_box(m("deck"), x0, y0, x1, y1, top - thick, top)]
    # the open sides: every edge but the one on the facade, as (start, end) on the plan
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    edges = list(zip(corners, corners[1:] + corners[:1]))
    inner = {"south": 2, "north": 0, "east": 3, "west": 1}[t.side]
    open_edges = [e for i, e in enumerate(edges) if i != inner]
    if t.has_railing:
        h = RAIL_HIGH if p.drop > 6.0 else RAIL
        q = POST / 2
        for (ax, ay), (bx, by) in open_edges:
            length = math.hypot(bx - ax, by - ay)
            ux, uy = (bx - ax) / length, (by - ay) / length
            # inset so the railing stands on the slab
            nx, ny = -uy, ux  # left of the edge (the corners go counter-clockwise: inwards)
            sx, sy = ax + nx * q, ay + ny * q
            ex, ey = bx + nx * q, by + ny * q
            for s in _steps(0.0, length, POST_STEP):
                cx, cy = sx + ux * s, sy + uy * s
                out.append(_box(m("post"), cx - q, cy - q, cx + q, cy + q, top, top + h))
            lo_x, hi_x = sorted((sx, ex))
            lo_y, hi_y = sorted((sy, ey))
            rail = 0.025
            for z in ([h - 0.05] if look["glass"] else [h - 0.05, h * 0.5, 0.1]):
                out.append(_box(m("rail"), lo_x - rail, lo_y - rail, hi_x + rail, hi_y + rail, top + z, top + z + 0.05))
            if look["glass"]:
                out.append(_box(m("glass"), lo_x - 0.01, lo_y - 0.01, hi_x + 0.01, hi_y + 0.01, top + 0.1, top + h - 0.08))
    if t.cover != "none":
        f = house.floor(int(t.level))
        z_top = house.base_z(int(t.level)) + float(f.height) - 0.12
        q = COVER_POST / 2
        # the posts along the outer edge (the wall carries the other end)
        outer = edges[(inner + 2) % 4]
        (ax, ay), (bx, by) = outer
        length = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / length, (by - ay) / length
        nx, ny = -uy, ux
        drop = math.tan(math.radians(ROOF_SLOPE)) * float(t.depth) if t.cover == "roof" else 0.0
        z_post = z_top - drop - BEAM[1]
        for s in _steps(q, length - q, COVER_STEP):
            cx, cy = ax + ux * s + nx * q, ay + uy * s + ny * q
            out.append(_box(m("post"), cx - q, cy - q, cx + q, cy + q, top, z_post))
        # the beam on the posts
        bq = BEAM[0] / 2
        cx0, cy0 = ax + nx * q, ay + ny * q
        cx1, cy1 = bx + nx * q, by + ny * q
        lo_x, hi_x = sorted((cx0, cx1))
        lo_y, hi_y = sorted((cy0, cy1))
        out.append(_box(m("cover"), lo_x - bq, lo_y - bq, hi_x + bq, hi_y + bq, z_post, z_post + BEAM[1]))
        if t.cover == "pergola":  # rafters from the beam to the facade
            rq = RAFTER[0] / 2
            for s_ in _steps(rq, length - rq, RAFTER_STEP):
                px, py = ax + ux * s_, ay + uy * s_
                if p.axis == "y":
                    out.append(_box(m("cover"), px - rq, y0, px + rq, y1, z_post + BEAM[1], z_post + BEAM[1] + RAFTER[1]))
                else:
                    out.append(_box(m("cover"), x0, py - rq, x1, py + rq, z_post + BEAM[1], z_post + BEAM[1] + RAFTER[1]))
        else:  # a lean-to roof: high on the facade, low over the beam
            quad = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            z_hi = z_post + BEAM[1] + drop
            # each corner: lower the farther it is from the facade line
            zs = [z_hi - drop * abs((c[0] if p.axis == "x" else c[1]) - p.line) / float(t.depth) for c in quad]
            out.append((m("cover"), [(_r(x), _r(y), _r(z)) for (x, y), z in zip(quad, zs)],
                        [(_r(x), _r(y), _r(z + ROOF_THICK)) for (x, y), z in zip(quad, zs)]))
    return out


# ---------------------------------------------------------------------------------------------
# the tools: add_terrace / remove_terrace
# ---------------------------------------------------------------------------------------------


def _new_id(house) -> str:
    ids = {t.id for t in getattr(house, "terraces", None) or []}
    if "terrace" not in ids:
        return "terrace"
    n = 2
    while "terrace_%d" % n in ids:
        n += 1
    return "terrace_%d" % n


def _facing_side(house, f, room) -> Optional[str]:
    """The side of the floor a room has an exterior wall on (south first, then east, west, north)."""
    x0, y0, x1, y1 = f.bounds()
    rx0, ry0 = float(room.x), float(room.y)
    rx1, ry1 = rx0 + float(room.width), ry0 + float(room.depth)
    for side, ok in (("south", abs(ry0 - y0) < 1e-4), ("east", abs(rx1 - x1) < 1e-4),
                     ("west", abs(rx0 - x0) < 1e-4), ("north", abs(ry1 - y1) < 1e-4)):
        if ok:
            return side
    return None


def add_terrace(h, side: Optional[str] = None, level: Optional[int] = None, width: Optional[float] = None,
                depth: Optional[float] = None, position: Optional[float] = None, room: Optional[str] = None,
                railing: Optional[bool] = None, cover: str = "none", door: bool = False,
                id: Optional[str] = None) -> str:
    """A terrace on a facade (``side``, default south), or in front of a ``room`` (its facade
    and centre); on an upper ``level`` a balcony. ``door``: a door from the room behind onto it
    when there is none."""
    from . import edits
    f = None
    if room is not None:
        f, r = edits.find_room(h, room, level)
        level = f.level
        side = side or _facing_side(h, f, r)
        if side is None:
            raise ValueError("room %s has no outside wall for a terrace" % room)
    level = 0 if level is None else int(level)
    f = f or edits.floor_at(h, level)
    side = side or "south"
    if side not in SIDES:
        raise ValueError("side is %s, not %s" % (", ".join(SIDES), side))
    if cover not in COVERS:
        raise ValueError("cover is %s, not %s" % (", ".join(COVERS), cover))
    x0, y0, x1, y1 = f.bounds()
    along = (x0, x1) if side in ("south", "north") else (y0, y1)
    length = along[1] - along[0]
    dw, dd = DECK if level == 0 else BALCONY
    if room is not None and position is None:
        r = f.room(room)
        lo, hi = ((float(r.x), float(r.x) + float(r.width)) if side in ("south", "north")
                  else (float(r.y), float(r.y) + float(r.depth)))
        position = ((lo + hi) / 2 - along[0]) / length
        if width is None:
            width = min(hi - lo, dw + 1.0)
    width = float(min(dw, length) if width is None else width)
    depth = float(dd if depth is None else depth)
    position = 0.5 if position is None else float(position)
    # keep it on the facade: its centre so that it does not run past the ends
    if width <= length:
        half = width / 2 / length
        position = min(max(position, half), 1 - half)
    t = Terrace(id=id or _new_id(h), side=side, level=level, width=round(width, 3), depth=round(depth, 3),
                position=round(position, 4), railing=railing, cover=cover)
    try:
        t.validate()
    except ValueError as error:
        raise ValueError(str(error)) from None
    h.terraces = list(getattr(h, "terraces", None) or []) + [t]
    p = place(h, t)
    if touching(h, p) < min(TOUCH, width) - 1e-6:
        raise ValueError("a terrace there would not touch an outside wall of floor %d (the %s side "
                         "has a recess): choose another place" % (level, side))
    text = "%s %s on the %s side of floor %d (%s x %s m%s%s)" % (
        "balcony" if level else "terrace", t.id, side, level, _g(width), _g(depth),
        ", railing" if t.has_railing else "", "" if cover == "none" else ", " + cover)
    if door and not doors_onto(h, p):
        made = _door_onto(h, p)
        text += "; a door from %s" % made if made else "; no wall behind it has room for a door"
    return text


def _door_onto(h, p: Placed) -> Optional[str]:
    """A door (0.9 m) on a wall behind the terrace, in the free stretch nearest its centre
    (clear of the other doors and windows by 0.2 m, of the wall ends by 0.3 m)."""
    from . import edits
    f = h.floor(int(p.terrace.level))
    c = (p.span[0] + p.span[1]) / 2
    best = None
    for w, lo, hi in facade_walls(h, p):
        (sx, sy), (ex, ey) = w.start, w.end
        s0, s1 = (sx, ex) if p.axis == "y" else (sy, ey)
        taken = []
        for o in f.openings_for(w.id):
            a, b = o.span(w.length)
            taken.append(sorted((s0 + (s1 - s0) * a / w.length - 0.2, s0 + (s1 - s0) * b / w.length + 0.2)))
        free = [(max(lo + 0.3, p.span[0]), min(hi - 0.3, p.span[1]))]
        for t0, t1 in taken:  # minus the other openings
            free = [part for a, b in free for part in ((a, min(b, t0)), (max(a, t1), b)) if part[1] > part[0]]
        for a, b in free:
            if b - a < 0.9 - 1e-9:
                continue
            at = min(max(c, a + 0.45), b - 0.45)
            if best is None or abs(at - c) < best[0]:
                best = (abs(at - c), w, (at - s0) / (s1 - s0))
    if best is None:
        # no free wall: the window nearest its centre becomes the door (a French window)
        found = []
        for w, lo, hi in facade_walls(h, p):
            (sx, sy), (ex, ey) = w.start, w.end
            s0, s1 = (sx, ex) if p.axis == "y" else (sy, ey)
            for win in f.windows:
                if win.wall != w.id:
                    continue
                a, b = win.span(w.length)
                u0, u1 = sorted((s0 + (s1 - s0) * a / w.length, s0 + (s1 - s0) * b / w.length))
                if u0 >= p.span[0] - 1e-6 and u1 <= p.span[1] + 1e-6:
                    found.append((abs((u0 + u1) / 2 - c), w, win))
        if not found:
            return None
        _, w, win = min(found, key=lambda e: e[0])
        f.windows.remove(win)
        edits.add_door(h, wall=w.id, position=float(win.position))
        return "%s (its window is a door now)" % w.rooms[0]
    _, w, u = best
    edits.add_door(h, wall=w.id, position=round(u, 4))
    return w.rooms[0]


def remove_terrace(h, id: Optional[str] = None, side: Optional[str] = None, level: Optional[int] = None) -> str:
    """Take a terrace away: by id, or the one on a side (and level); without either, the last one."""
    ts = list(getattr(h, "terraces", None) or [])
    if not ts:
        raise ValueError("the house has no terrace")
    if id is not None:
        found = [t for t in ts if t.id == id]
    else:
        found = [t for t in ts if (side is None or t.side == side) and (level is None or int(t.level) == int(level))]
        if side is None and level is None:
            found = found[-1:]
    if not found:
        raise ValueError("no terrace %s (the terraces: %s)" % (id or side, ", ".join(t.id for t in ts)))
    if len(found) > 1:
        raise ValueError("%d terraces on the %s side: give the id (%s)" % (len(found), side, ", ".join(t.id for t in found)))
    h.terraces = [t for t in ts if t is not found[0]]
    return "removed %s %s" % ("balcony" if found[0].level else "terrace", found[0].id)


def _g(v: float) -> str:
    return ("%.2f" % float(v)).rstrip("0").rstrip(".")
