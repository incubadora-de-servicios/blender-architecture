"""Terraces and balconies (README section 29: "Añade una terraza orientada al sur").

A :class:`Terrace` is a platform outside one facade of a floor: on the ground floor a deck a
level with the floor, on an upper floor a balcony (a slab with a railing). It is placed by the
facade it leans on (``side``: the outermost line of the floor on that side), where along it
(``position`` 0..1, its centre, like a door on a wall) and its ``width`` (along the facade) and
``depth`` (out from it), so it follows the house when rooms move or the house is resized.
Optional: a ``railing`` (default: on a balcony or a deck higher than ``RAIL_FROM``, not on a
deck at the floor), a ``cover`` (``pergola``: posts, beams and rafters; ``roof``: posts and a
lean-to roof), ``wrap`` (it turns the corner: legs on the next facades, an L or a U, mitred at
each corner), ``height`` (a ground deck raised above the garden) and ``steps`` (``auto``: a
raised deck gets steps down to the garden, toward the front door and its path; ``none``; or the
side they face). Balconies never have steps.

``pieces`` gives its solids as (material key, bottom polygon, top polygon), in the materials of
the house's style (blender/interior/shapes.py), the same way the stairs do: Blender meshes them
(blender/geometry/terrace.py) and the 3D view of the web has a copy in JavaScript
(web/builder/terrace.js, the same numbers: web/tests/fixtures/terraces.json).

The rules (blender/model/rules.py): ``terrace_detached`` (error) when less than
``TOUCH`` metres of its inner edge lean on an exterior wall of its floor (a facade with a
recess); ``terrace_no_door`` (warning) when no door of its floor opens onto it. A door of an
upper floor that opens onto a balcony is not ``door_to_void``; ``terrace_no_steps`` (warning)
when a raised deck has no steps down. The studies of the physics (energy, daylight, acoustics,
condensation) ignore terraces by design (Josemi, PR #35): their covers do not shade the windows.

Pure Python, no bpy.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

SIDES = ("south", "east", "north", "west")
COVERS = ("none", "pergola", "roof")
#: ``steps``: automatic, none, or the side they face (they go down that way).
STEPS = ("auto", "none") + SIDES
#: Limits (metres).
WIDTH = (1.0, 20.0)
DEPTH = (0.8, 6.0)
#: A ground deck raised above the garden (its top, metres).
HEIGHT = (0.0, 2.0)
#: At most this many legs round the corners after the first (an L: 1, a U: 2).
WRAPS = 2
#: Defaults: a deck on the ground, a balcony above.
DECK = (4.0, 2.5)
BALCONY = (3.0, 1.4)
#: Its top is level with the floor of its storey (the floor slabs sit LIFT above base_z: no step
#: at the door); a deck is this thick.
LIFT = 0.02
DECK_THICK = 0.15
SLAB = 0.18  # a balcony slab
#: A raised deck stands on a skirting down to just below the garden.
GROUND = -0.05
#: Railings (CTE DB-SUA 1, 3.2.1): 0.9 m while the drop is under 6 m, 1.1 m above; a deck gets
#: one by default when its drop is more than RAIL_FROM (CTE: 0.55 m).
RAIL = 0.9
RAIL_HIGH = 1.1
RAIL_FROM = 0.55
POST = 0.07
POST_STEP = 1.6
#: Steps down to the garden (outdoor steps, CTE DB-SUA 1 4.2.1 like the stairs of
#: blender/model/stairs.py): risers up to STEP_RISER, treads of 2R + T = STEP_RULE but at least
#: STEP_TREAD, STEP_WIDTH wide. A deck lower than STEP_RISER is one step: none needed.
STEP_RISER = 0.17
STEP_TREAD = 0.30
STEP_RULE = 0.63
STEP_WIDTH = 1.2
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

#: The next side counter-clockwise; two sides are adjacent when one follows the other.
_ORDER = {s: i for i, s in enumerate(SIDES)}


def adjacent(a: str, b: str) -> bool:
    return a in _ORDER and b in _ORDER and (_ORDER[a] - _ORDER[b]) % 2 == 1


def _r(v: float) -> float:
    return round(float(v), 5)


@dataclass
class Wrap:
    """A leg round a corner: the next facade (``side``) and how far along it (``width``, from the
    corner; a leg between two corners runs the whole facade)."""
    side: str
    width: Optional[float] = DECK[0]

    def to_dict(self) -> Dict[str, Any]:
        return {"side": self.side, "width": _r(self.width)}

    @classmethod
    def from_any(cls, data, default: float = DECK[0]) -> "Wrap":
        if isinstance(data, str):
            return cls(side=data, width=default)
        if not isinstance(data, dict):
            raise ValueError("a wrap is a side or {side, width}")
        extra = sorted(set(data) - {"side", "width"})
        if extra:
            raise ValueError("unknown wrap field(s): %s" % ", ".join(extra))
        w = data.get("width", default)
        return cls(side=str(data.get("side")), width=None if w is None else float(w))


@dataclass
class Terrace:
    id: str = "terrace"
    side: str = "south"
    level: int = 0
    width: float = DECK[0]
    depth: float = DECK[1]
    position: float = 0.5
    #: None: on a balcony (level >= 1) or a deck higher than RAIL_FROM, not on a low deck.
    railing: Optional[bool] = None
    cover: str = "none"
    #: The legs round the corners (an L, a U); empty: a plain rectangle.
    wrap: List[Wrap] = field(default_factory=list)
    #: A ground deck: its top above the garden (None: level with the floor).
    height: Optional[float] = None
    steps: str = "auto"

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
        if len(self.wrap) > WRAPS:
            raise ValidationError("terrace %s: it turns at most %d corners (an L or a U)" % (self.id, WRAPS))
        prev = self.side
        seen = {self.side}
        for leg in self.wrap:
            if leg.side not in SIDES:
                raise ValidationError("terrace %s: wrap side is %s, not %s" % (self.id, ", ".join(SIDES), leg.side))
            if leg.side in seen or not adjacent(prev, leg.side):
                raise ValidationError("terrace %s: it wraps round a corner from %s to the next facade (%s), not %s"
                                      % (self.id, prev, " or ".join(s for s in SIDES if adjacent(prev, s)
                                                                    and s not in seen), leg.side))
            if not (isinstance(leg.width, (int, float)) and math.isfinite(leg.width)
                    and WIDTH[0] - 1e-9 <= leg.width <= WIDTH[1] + 1e-9):
                raise ValidationError("terrace %s: width of the %s leg is %g to %g m, not %s"
                                      % (self.id, leg.side, WIDTH[0], WIDTH[1], leg.width))
            seen.add(leg.side)
            prev = leg.side
        if self.height is not None:
            if int(self.level) != 0:
                raise ValidationError("terrace %s: only a ground deck has a height (a balcony is its floor's)" % self.id)
            if not (isinstance(self.height, (int, float)) and math.isfinite(self.height)
                    and HEIGHT[0] <= self.height <= HEIGHT[1]):
                raise ValidationError("terrace %s: height is %g to %g m, not %s" % (self.id, HEIGHT[0], HEIGHT[1], self.height))
        if self.steps not in STEPS:
            raise ValidationError("terrace %s: steps is %s, not %s" % (self.id, ", ".join(STEPS), self.steps))
        if int(self.level) and self.steps in SIDES:
            raise ValidationError("terrace %s: a balcony has no steps down" % self.id)

    @property
    def has_railing(self) -> bool:
        if self.railing is not None:
            return bool(self.railing)
        return bool(self.level) or (self.height is not None and float(self.height) > RAIL_FROM)

    @property
    def sides(self) -> List[str]:
        return [self.side] + [leg.side for leg in self.wrap]

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"id": self.id, "side": self.side, "level": int(self.level),
                               "width": _r(self.width), "depth": _r(self.depth), "position": _r(self.position)}
        if self.railing is not None:
            out["railing"] = bool(self.railing)
        if self.cover != "none":
            out["cover"] = self.cover
        if self.wrap:
            out["wrap"] = [leg.to_dict() for leg in self.wrap]
        if self.height is not None:
            out["height"] = _r(self.height)
        if self.steps != "auto":
            out["steps"] = self.steps
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Terrace":
        if not isinstance(data, dict):
            raise ValueError("a terrace is an object")
        known = {"id", "side", "level", "width", "depth", "position", "railing", "cover", "wrap", "height", "steps"}
        extra = sorted(set(data) - known)
        if extra:
            raise ValueError("unknown terrace field(s): %s" % ", ".join(extra))
        level = int(data.get("level", 0))
        w, d = DECK if level == 0 else BALCONY
        wrap = data.get("wrap") or []
        if not isinstance(wrap, list):
            wrap = [wrap]
        return cls(id=str(data.get("id", "terrace")), side=str(data.get("side", "south")), level=level,
                   width=float(data.get("width", w)), depth=float(data.get("depth", d)),
                   position=float(data.get("position", 0.5)),
                   railing=None if data.get("railing") is None else bool(data["railing"]),
                   cover=str(data.get("cover", "none")),
                   wrap=[Wrap.from_any(item, w) for item in wrap],
                   height=None if data.get("height") is None else float(data["height"]),
                   steps=str(data.get("steps", "auto")))


# ---------------------------------------------------------------------------------------------
# where it is
# ---------------------------------------------------------------------------------------------


OUT = {"south": (0, -1), "north": (0, 1), "east": (1, 0), "west": (-1, 0)}


@dataclass
class Leg:
    """One straight part of a terrace along one facade: its inner edge on the facade line (axis
    'x' or 'y' and its coordinate) from ``span[0]`` to ``span[1]``, outward ``out``; ``ends``:
    which ends turn a corner (there the outer edge runs ``depth`` further, mitred at 45°);
    ``quad``: its floor counter-clockwise (a rectangle, or a trapezoid at a corner)."""
    side: str
    axis: str
    line: float
    out: Tuple[int, int]
    span: Tuple[float, float]
    ends: Tuple[bool, bool]
    quad: List[Point]
    rect: Tuple[float, float, float, float]

    def xy(self, u: float, off: float) -> Point:
        """A point ``u`` along the facade, ``off`` out from it."""
        if self.axis == "y":
            return (u, self.line + self.out[1] * off)
        return (self.line + self.out[0] * off, u)

    def u_of(self, x: float, y: float) -> float:
        return x if self.axis == "y" else y

    @property
    def length(self) -> float:
        return self.span[1] - self.span[0]


@dataclass
class Steps:
    """Steps down from a raised deck: centred ``at`` on an open edge, going down ``out`` (the side
    they face), ``width`` wide, ``risers`` risers of ``riser`` (the deck is the top one: risers - 1
    treads of ``tread``), reaching the garden at ``foot``; ``door``: in line with the front door
    (the garden path starts at their foot)."""
    side: str
    at: Point
    out: Tuple[int, int]
    along: Tuple[int, int]
    width: float
    risers: int
    riser: float
    tread: float
    foot: Point
    door: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"side": self.side, "at": [_r(v) for v in self.at], "width": _r(self.width),
                "risers": self.risers, "riser": _r(self.riser), "tread": _r(self.tread),
                "foot": [_r(v) for v in self.foot], "door": self.door}


@dataclass
class Placed:
    """A terrace in the world: its box [x0, y0, x1, y1] (of all its legs), its first leg's inner
    edge (the facade line: axis 'x' or 'y' and its coordinate, ``span`` along it), the outward
    direction, the top of its deck, the drop below it, its legs and its steps."""
    terrace: Terrace
    rect: Tuple[float, float, float, float]
    axis: str
    line: float
    out: Tuple[int, int]
    top: float
    drop: float
    span: Tuple[float, float]
    legs: List[Leg] = field(default_factory=list)
    steps: Optional[Steps] = None


def _facade(bounds, side: str) -> Tuple[str, float, Tuple[float, float]]:
    """(axis, line, (lo, hi) along it) of the outermost line of a floor on a side."""
    x0, y0, x1, y1 = bounds
    if side in ("south", "north"):
        return "y", (y0 if side == "south" else y1), (x0, x1)
    return "x", (x1 if side == "east" else x0), (y0, y1)


def _corner_u(bounds, side: str, other: str) -> float:
    """Where along the ``side`` facade its corner with the ``other`` (adjacent) facade is."""
    x0, y0, x1, y1 = bounds
    return {"east": x1, "west": x0, "south": y0, "north": y1}[other]


def _leg(side: str, line: float, axis: str, span, ends, depth: float) -> Leg:
    out = OUT[side]
    u0, u1 = span
    leg = Leg(side, axis, _r(line), out, (_r(u0), _r(u1)), ends, [], (0, 0, 0, 0))
    if not any(ends):  # a rectangle: its corners as a box (x0, y0), (x1, y0), (x1, y1), (x0, y1)
        a, b = leg.xy(u0, 0.0), leg.xy(u1, depth)
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        leg.quad = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        pts = [leg.xy(u0, 0.0), leg.xy(u1, 0.0), leg.xy(u1 + (depth if ends[1] else 0.0), depth),
               leg.xy(u0 - (depth if ends[0] else 0.0), depth)]
        area = sum(pts[i][0] * pts[(i + 1) % 4][1] - pts[(i + 1) % 4][0] * pts[i][1] for i in range(4))
        leg.quad = pts if area > 0 else pts[::-1]
    leg.quad = [(_r(x), _r(y)) for x, y in leg.quad]
    xs, ys = [p[0] for p in leg.quad], [p[1] for p in leg.quad]
    leg.rect = (min(xs), min(ys), max(xs), max(ys))
    return leg


def legs_of(bounds, t: Terrace) -> List[Leg]:
    """The legs of a terrace on a floor of these bounds."""
    sides = t.sides
    widths = [float(t.width)] + [float(leg.width) for leg in t.wrap]
    d = float(t.depth)
    out = []
    for i, side in enumerate(sides):
        axis, line, (lo, hi) = _facade(bounds, side)
        prev = sides[i - 1] if i > 0 else None
        nxt = sides[i + 1] if i + 1 < len(sides) else None
        w = widths[i]
        if prev is not None and nxt is not None:  # between two corners: the whole facade
            span = (lo, hi)
            ends = (True, True)
        elif prev is not None or nxt is not None:  # from a corner
            c = _corner_u(bounds, side, prev or nxt)
            if abs(c - lo) < abs(c - hi):
                span, ends = (lo, min(hi, lo + w)), (True, False)
            else:
                span, ends = (max(lo, hi - w), hi), (False, True)
        else:  # by its position, like a door on its wall
            c = lo + float(t.position) * (hi - lo)
            span, ends = (c - w / 2, c + w / 2), (False, False)
        out.append(_leg(side, line, axis, span, ends, d))
    return out


def place(house, t: Terrace) -> Optional[Placed]:
    """Where a terrace is (None when its floor does not exist)."""
    f = next((f for f in house.floors if f.level == int(t.level)), None)
    if f is None or not f.rooms:
        return None
    legs = legs_of(f.bounds(), t)
    first = legs[0]
    rect = (min(g.rect[0] for g in legs), min(g.rect[1] for g in legs),
            max(g.rect[2] for g in legs), max(g.rect[3] for g in legs))
    base = house.base_z(int(t.level))
    top = base + LIFT if t.height is None or int(t.level) else float(t.height)
    p = Placed(t, tuple(_r(v) for v in rect), first.axis, first.line, OUT[t.side], _r(top),
               _r(max(top, 0.0)), first.span, legs)
    p.steps = _steps_of(house, p)
    return p


def to_dict(house, p: Placed) -> Dict[str, Any]:
    """A placed terrace for the MCP answers: the model, its box, the top of its deck, how much of
    it leans on a wall and the doors onto it; its legs (when it turns a corner) and its steps."""
    out = dict(p.terrace.to_dict(), rect=list(p.rect), top=p.top, railing=p.terrace.has_railing,
               touching=_r(touching(house, p)), doors=doors_onto(house, p))
    if len(p.legs) > 1:
        out["legs"] = [{"side": g.side, "rect": list(g.rect), "floor": [list(q) for q in g.quad]} for g in p.legs]
    if p.steps is not None:
        out["steps_down"] = p.steps.to_dict()
    return out


def placed(house) -> List[Placed]:
    out = []
    for t in getattr(house, "terraces", None) or []:
        p = place(house, t)
        if p is not None:
            out.append(p)
    return out


def facade_walls(house, p: Placed, leg: Optional[Leg] = None):
    """The exterior walls of its floor on the inner edge of a leg (default: every leg) that face
    its way, as (wall, lo, hi) along the facade."""
    f = house.floor(int(p.terrace.level))
    out = []
    for g in ([leg] if leg is not None else p.legs):
        for w in f.walls(base_z=house.base_z(f.level)):
            if not w.exterior:
                continue
            (ax, ay), (bx, by) = w.start, w.end
            if g.axis == "y" and abs(ay - by) < 1e-6 and abs(ay - g.line) < 1e-4:
                lo, hi = sorted((ax, bx))
            elif g.axis == "x" and abs(ax - bx) < 1e-6 and abs(ax - g.line) < 1e-4:
                lo, hi = sorted((ay, by))
            else:
                continue
            nx, ny = f.outward(w)
            if nx * g.out[0] + ny * g.out[1] <= 0.5:
                continue
            out.append((w, lo, hi))
    return out


def leg_touching(house, p: Placed, leg: Leg) -> float:
    """How many metres of the inner edge of a leg lean on an exterior wall."""
    return sum(max(0.0, min(hi, leg.span[1]) - max(lo, leg.span[0])) for _, lo, hi in facade_walls(house, p, leg))


def touching(house, p: Placed) -> float:
    """How many metres of its inner edges lean on an exterior wall."""
    return sum(leg_touching(house, p, g) for g in p.legs)


def _door_u(w, d, leg: Leg) -> Tuple[float, float]:
    a, b = d.span(w.length)
    (sx, sy), (ex, ey) = w.start, w.end
    along = (sx, ex) if leg.axis == "y" else (sy, ey)
    u0 = along[0] + (along[1] - along[0]) * a / w.length
    u1 = along[0] + (along[1] - along[0]) * b / w.length
    return tuple(sorted((u0, u1)))


def doors_onto(house, p: Placed, legs: bool = False):
    """The indices (in its floor's doors) of the doors that open onto it (``legs``: as (index,
    leg) pairs)."""
    f = house.floor(int(p.terrace.level))
    out = []
    for g in p.legs:
        walls = {w.id: w for w, lo, hi in facade_walls(house, p, g)}
        for i, d in enumerate(f.doors):
            if d.wall not in walls or any(i == j for j, _ in out):
                continue
            u0, u1 = _door_u(walls[d.wall], d, g)
            if u0 >= g.span[0] - 1e-6 and u1 <= g.span[1] + 1e-6:
                out.append((i, g))
    out.sort(key=lambda e: e[0])
    return out if legs else [i for i, _ in out]


def front_door(house):
    """The first door of the ground floor in an outside wall (where the garden path starts,
    blender/environment/layout.py): (its index, its wall)."""
    if not house.floors:
        return None
    ground = min(house.floors, key=lambda f: f.level)
    walls = ground.wall_map()
    for i, d in enumerate(ground.doors):
        w = walls.get(d.wall)
        if w is not None and w.exterior:
            return i, w
    return None


def risers(top: float) -> int:
    """How many risers from a deck this high down to the garden (1: none needed)."""
    return max(1, int(math.ceil(max(top, 0.0) / STEP_RISER - 1e-9)))


def open_edges(p: Placed):
    """The edges of its floor that are not on a facade nor a mitre, as (leg, start, end, facing):
    counter-clockwise (the deck on the left), ``facing`` the side they look to."""
    out = []
    for g in p.legs:
        q = g.quad
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            ua, ub = g.u_of(*a), g.u_of(*b)
            oa = abs((a[0] if g.axis == "x" else a[1]) - g.line)
            ob = abs((b[0] if g.axis == "x" else b[1]) - g.line)
            if oa < 1e-6 and ob < 1e-6:
                continue  # the inner edge, on the facade
            if (oa < 1e-6 or ob < 1e-6) and abs(ua - ub) > 1e-6:
                continue  # a mitre (from the house corner to the outer one)
            dx, dy = b[0] - a[0], b[1] - a[1]
            nx, ny = dy, -dx  # right of a counter-clockwise edge: outwards
            facing = ("east" if nx > 0 else "west") if abs(nx) > abs(ny) else ("north" if ny > 0 else "south")
            out.append((g, a, b, facing))
    return out


def _steps_of(house, p: Placed) -> Optional[Steps]:
    """The steps down from a raised ground deck (None: a balcony, steps none, low enough, no
    room on the edge asked for)."""
    t = p.terrace
    n = risers(p.top)
    if int(t.level) or t.steps == "none" or n < 2:
        return None
    edges = [e for e in open_edges(p) if math.hypot(e[2][0] - e[1][0], e[2][1] - e[1][1]) >= 0.8 - 1e-9]
    if t.steps in SIDES:
        edges = [e for e in edges if e[3] == t.steps]
    if not edges:
        return None
    length = lambda e: math.hypot(e[2][0] - e[1][0], e[2][1] - e[1][1])  # noqa: E731
    target = None
    door = False
    fd = front_door(house)
    if fd is not None and min(f.level for f in house.floors) == int(t.level):
        i, w = fd
        a, b = house.floor(int(t.level)).doors[i].span(w.length)
        u = (a + b) / 2 / w.length
        (sx, sy), (ex, ey) = w.start, w.end
        dp = (sx + (ex - sx) * u, sy + (ey - sy) * u)
        onto = dict(doors_onto(house, p, legs=True))
        if i in onto:  # in line with the front door, on the outer edge of its leg
            g = onto[i]
            mine = [e for e in edges if e[0] is g and e[3] == g.side]
            if mine:
                edges, target, door = mine, dp, True
        if target is None and t.steps == "auto" and getattr(getattr(house, "terrain", None), "path", True):
            # toward the path: the edge nearest the front door
            def dist(e):
                (ax, ay), (bx, by) = e[1], e[2]
                L = length(e)
                s = max(0.0, min(L, ((dp[0] - ax) * (bx - ax) + (dp[1] - ay) * (by - ay)) / L))
                return math.hypot(ax + (bx - ax) * s / L - dp[0], ay + (by - ay) * s / L - dp[1])
            best = min(dist(e) for e in edges)
            edges = [e for e in edges if dist(e) <= best + 1e-6]
            target = dp
    g, a, b, facing = max(edges, key=length)  # the longest (the first of equals)
    L = length((g, a, b, facing))
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    width = min(STEP_WIDTH, L - 0.1)
    half = width / 2
    if target is not None:
        s = (target[0] - a[0]) * ux + (target[1] - a[1]) * uy
    else:
        s = L / 2
    s = min(max(s, half + 0.05), L - half - 0.05) if L - 0.1 >= width else L / 2
    riser = p.top / n
    tread = max(STEP_TREAD, STEP_RULE - 2 * riser)
    out = OUT[facing]
    at = (a[0] + ux * s, a[1] + uy * s)
    run = (n - 1) * tread
    foot = (at[0] + out[0] * run, at[1] + out[1] * run)
    return Steps(facing, (_r(at[0]), _r(at[1])), out, (int(round(ux)), int(round(uy))), _r(width), n,
                 _r(riser), _r(tread), (_r(foot[0]), _r(foot[1])), door)


def check(house) -> None:
    """The hard rules: each terrace valid, its floor exists, ids unique, no two of a floor
    overlap, the steps asked for have an edge."""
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
        if p is None:
            continue
        mine = [g.rect for g in p.legs]
        for other, r in rects.get(int(t.level), []):
            for m in mine:
                if min(m[2], r[2]) - max(m[0], r[0]) > 1e-4 and min(m[3], r[3]) - max(m[1], r[1]) > 1e-4:
                    raise ValidationError("terraces %s and %s overlap" % (other, t.id))
        if t.steps in SIDES and p.steps is None and risers(p.top) >= 2:
            raise ValidationError("terrace %s: no open edge of it faces %s for its steps (%s)"
                                  % (t.id, t.steps, ", ".join(sorted({e[3] for e in open_edges(p)}))))
        rects.setdefault(int(t.level), []).extend((t.id, m) for m in mine)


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


def _prism(mat: str, poly: Sequence[Point], z0, z1) -> Piece:
    """A prism on a convex polygon: z0 / z1 a number or one per corner."""
    z0s = z0 if isinstance(z0, (list, tuple)) else [z0] * len(poly)
    z1s = z1 if isinstance(z1, (list, tuple)) else [z1] * len(poly)
    return (mat, [(_r(x), _r(y), _r(z)) for (x, y), z in zip(poly, z0s)],
            [(_r(x), _r(y), _r(z)) for (x, y), z in zip(poly, z1s)])


def _steps(a: float, b: float, step: float) -> List[float]:
    n = max(1, int(math.ceil((b - a) / step - 1e-9)))
    return [a + (b - a) * i / n for i in range(n + 1)]


def _rail_run(out: List[Piece], m, look, a: Point, b: Point, top: float, h: float) -> None:
    """Posts and rails (or a glass panel) along one counter-clockwise edge, inset onto the deck."""
    (ax, ay), (bx, by) = a, b
    q = POST / 2
    length = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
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


def pieces(house, p: Placed, style: str = "cottage") -> List[Piece]:
    """The solids of a placed terrace: deck / slab (one per leg, mitred at a corner), railing,
    cover, steps."""
    from ..interior import shapes
    style = shapes.style_of(style)
    look = LOOK[style]

    def m(part):
        return shapes.material(look[part], style)
    t = p.terrace
    top = p.top
    thick = DECK_THICK if int(t.level) == 0 else SLAB
    bottom = top - thick if int(t.level) else min(top - thick, GROUND)
    out: List[Piece] = []
    for g in p.legs:
        if not any(g.ends):
            x0, y0, x1, y1 = g.rect
            out.append(_box(m("deck"), x0, y0, x1, y1, bottom, top))
        else:
            out.append(_prism(m("deck"), g.quad, bottom, top))
    st = p.steps
    if t.has_railing:
        h = RAIL_HIGH if p.drop > 6.0 else RAIL
        for g, a, b, facing in open_edges(p):
            runs = [(a, b)]
            if st is not None and facing == st.side and _on_edge(st, a, b):
                # a gap for the steps
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                s = (st.at[0] - a[0]) * dx + (st.at[1] - a[1]) * dy
                s0, s1 = s - st.width / 2, s + st.width / 2
                runs = [(a, (a[0] + dx * s0, a[1] + dy * s0)), ((a[0] + dx * s1, a[1] + dy * s1), b)]
                runs = [(c, d) for c, d in runs if math.hypot(d[0] - c[0], d[1] - c[1]) > 0.1]
            for c, d in runs:
                _rail_run(out, m, look, c, d, top, h)
    if t.cover != "none":
        _cover(out, house, p, m)
    if st is not None:
        mat = m("deck")
        ox, oy = st.out
        ax, ay = st.along
        for k in range(1, st.risers):
            z = top - k * st.riser
            c0 = (st.at[0] + ox * (k - 1) * st.tread, st.at[1] + oy * (k - 1) * st.tread)
            c1 = (st.at[0] + ox * k * st.tread, st.at[1] + oy * k * st.tread)
            pts = [(c[0] + ax * w, c[1] + ay * w) for c in (c0, c1) for w in (-st.width / 2, st.width / 2)]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            out.append(_box(mat, min(xs), min(ys), max(xs), max(ys), GROUND, z))
    return out


def _on_edge(st: Steps, a: Point, b: Point) -> bool:
    """Are the steps on this edge (their centre on its segment)?"""
    (ax, ay), (bx, by) = a, b
    L = math.hypot(bx - ax, by - ay)
    cross = ((bx - ax) * (st.at[1] - ay) - (by - ay) * (st.at[0] - ax)) / L
    s = ((st.at[0] - ax) * (bx - ax) + (st.at[1] - ay) * (by - ay)) / L
    return abs(cross) < 1e-4 and -1e-6 <= s <= L + 1e-6


def _cover(out: List[Piece], house, p: Placed, m) -> None:
    """A pergola or a lean-to roof over every leg; at a corner the posts meet on one, a hip beam
    runs from the house corner to it (a pergola) or the roofs meet on a hip (the same slope)."""
    t = p.terrace
    top = p.top
    f = house.floor(int(t.level))
    z_top = house.base_z(int(t.level)) + float(f.height) - 0.12
    q = COVER_POST / 2
    depth = float(t.depth)
    drop = math.tan(math.radians(ROOF_SLOPE)) * depth if t.cover == "roof" else 0.0
    z_post = z_top - drop - BEAM[1]
    posts: List[Point] = []
    for g in p.legs:
        # the outer edge (the wall carries the other end), counter-clockwise
        q4 = g.quad
        outer = None
        for i in range(4):
            a, b = q4[i], q4[(i + 1) % 4]
            if all(abs(abs((c[0] if g.axis == "x" else c[1]) - g.line) - depth) < 1e-4 for c in (a, b)):
                outer = (a, b)
        (ax, ay), (bx, by) = outer
        length = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / length, (by - ay) / length
        nx, ny = -uy, ux
        for s in _steps(q, length - q, COVER_STEP):
            cx, cy = ax + ux * s + nx * q, ay + uy * s + ny * q
            if any(math.hypot(cx - px, cy - py) < COVER_POST for px, py in posts):
                continue  # the corner post, already there
            posts.append((cx, cy))
            out.append(_box(m("post"), cx - q, cy - q, cx + q, cy + q, top, z_post))
        # the beam on the posts
        bq = BEAM[0] / 2
        cx0, cy0 = ax + nx * q, ay + ny * q
        cx1, cy1 = bx + nx * q, by + ny * q
        lo_x, hi_x = sorted((cx0, cx1))
        lo_y, hi_y = sorted((cy0, cy1))
        out.append(_box(m("cover"), lo_x - bq, lo_y - bq, hi_x + bq, hi_y + bq, z_post, z_post + BEAM[1]))
        z_r = z_post + BEAM[1]
        if t.cover == "pergola":  # rafters from the beam to the facade (to the hip at a corner)
            rq = RAFTER[0] / 2
            x0, y0, x1, y1 = g.rect
            for s_ in _steps(rq, length - rq, RAFTER_STEP):
                px, py = ax + ux * s_, ay + uy * s_
                if not any(g.ends):
                    if g.axis == "y":
                        out.append(_box(m("cover"), px - rq, y0, px + rq, y1, z_r, z_r + RAFTER[1]))
                    else:
                        out.append(_box(m("cover"), x0, py - rq, x1, py + rq, z_r, z_r + RAFTER[1]))
                    continue
                u = g.u_of(px, py)
                beyond = max(g.span[0] - u, u - g.span[1], 0.0)  # into the corner square
                if beyond >= depth - 1e-6:
                    continue
                a2, b2 = g.xy(u - rq, beyond), g.xy(u + rq, depth)
                out.append(_box(m("cover"), min(a2[0], b2[0]), min(a2[1], b2[1]), max(a2[0], b2[0]),
                                max(a2[1], b2[1]), z_r, z_r + RAFTER[1]))
        else:  # a lean-to roof: high on the facade, low over the beam
            z_hi = z_r + drop
            # each corner: lower the farther it is from the facade line
            zs = [z_hi - drop * abs((c[0] if g.axis == "x" else c[1]) - g.line) / depth for c in q4]
            out.append((m("cover"), [(_r(x), _r(y), _r(z)) for (x, y), z in zip(q4, zs)],
                        [(_r(x), _r(y), _r(z + ROOF_THICK)) for (x, y), z in zip(q4, zs)]))
    if t.cover == "pergola":  # a hip beam on each corner: from the house corner to the outer one
        for g, h in zip(p.legs, p.legs[1:]):
            a = (h.line, g.line) if g.axis == "y" else (g.line, h.line)
            b = (a[0] + (g.out[0] + h.out[0]) * depth, a[1] + (g.out[1] + h.out[1]) * depth)
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            nx, ny = -(b[1] - a[1]) / L * BEAM[0] / 2, (b[0] - a[0]) / L * BEAM[0] / 2
            quad = [(a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny), (b[0] + nx, b[1] + ny), (a[0] + nx, a[1] + ny)]
            area = sum(quad[i][0] * quad[(i + 1) % 4][1] - quad[(i + 1) % 4][0] * quad[i][1] for i in range(4))
            out.append(_prism(m("cover"), quad if area > 0 else quad[::-1], z_post, z_post + BEAM[1]))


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
                id: Optional[str] = None, wrap=None, height: Optional[float] = None,
                steps: str = "auto") -> str:
    """A terrace on a facade (``side``, default south), or in front of a ``room`` (its facade
    and centre); on an upper ``level`` a balcony. ``wrap``: the next facades it turns onto (a
    side, or a list of sides or {side, width}: an L, a U); ``height``: a ground deck raised above
    the garden; ``steps``: auto / none / the side they face. ``door``: a door from the room behind
    onto it when there is none."""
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
    bounds = f.bounds()
    x0, y0, x1, y1 = bounds
    along = (x0, x1) if side in ("south", "north") else (y0, y1)
    length = along[1] - along[0]
    dw, dd = DECK if level == 0 else BALCONY
    if wrap is None or wrap == []:
        wrap = []
    elif isinstance(wrap, (str, dict)):
        wrap = [wrap]
    legs = []
    for i, item in enumerate(wrap):
        leg = Wrap.from_any(item, None)
        _, _, (lo, hi) = _facade(bounds, leg.side) if leg.side in SIDES else ("", 0, (0.0, 1.0))
        if i + 1 < len(wrap) or leg.width is None:  # between two corners: the whole facade
            leg.width = min(dw, hi - lo) if i + 1 == len(wrap) else hi - lo
        legs.append(Wrap(leg.side, round(float(leg.width), 3)))
    if room is not None and position is None and not legs:
        r = f.room(room)
        lo, hi = ((float(r.x), float(r.x) + float(r.width)) if side in ("south", "north")
                  else (float(r.y), float(r.y) + float(r.depth)))
        position = ((lo + hi) / 2 - along[0]) / length
        if width is None:
            width = min(hi - lo, dw + 1.0)
    width = float(min(dw, length) if width is None else width)
    depth = float(dd if depth is None else depth)
    position = 0.5 if position is None else float(position)
    if legs and legs[0].side in SIDES:  # from the corner: its centre where the leg reaches
        c = _corner_u(bounds, side, legs[0].side) if adjacent(side, legs[0].side) else along[1]
        mid = c - width / 2 if abs(c - along[1]) < abs(c - along[0]) else c + width / 2
        position = (mid - along[0]) / length
    # keep it on the facade: its centre so that it does not run past the ends
    if width <= length:
        half = width / 2 / length
        position = min(max(position, half), 1 - half)
    t = Terrace(id=id or _new_id(h), side=side, level=level, width=round(width, 3), depth=round(depth, 3),
                position=round(position, 4), railing=railing, cover=cover, wrap=legs,
                height=None if height is None else round(float(height), 3), steps=steps or "auto")
    try:
        t.validate()
    except ValueError as error:
        raise ValueError(str(error)) from None
    before = list(getattr(h, "terraces", None) or [])
    h.terraces = before + [t]
    p = place(h, t)
    try:
        for g in p.legs:
            if leg_touching(h, p, g) < min(TOUCH, g.length) - 1e-6:
                raise ValueError("a terrace there would not touch an outside wall of floor %d (the %s side "
                                 "has a recess): choose another place" % (level, g.side))
        check(h)  # its floor, no overlap, the steps asked for
    except ValueError:
        h.terraces = before
        raise
    text = "%s %s on the %s side of floor %d (%s x %s m%s%s)" % (
        "balcony" if level else "terrace", t.id, side, level, _g(width), _g(depth),
        ", railing" if t.has_railing else "", "" if cover == "none" else ", " + cover)
    for leg in t.wrap:
        text += ", round the corner on the %s side (%s m)" % (leg.side, _g(leg.width))
    if t.height is not None:
        text += ", %s m above the garden" % _g(t.height)
    if p.steps is not None:
        text += "; %d steps down to the %s" % (p.steps.risers - 1, p.steps.side)
    if door and not doors_onto(h, p):
        made = _door_onto(h, p)
        text += "; a door from %s" % made if made else "; no wall behind it has room for a door"
        p = place(h, t)
        if p.steps is not None and p.steps.door:
            text += " (the steps in line with it)"
    return text


def _door_onto(h, p: Placed) -> Optional[str]:
    """A door (0.9 m) on a wall behind the terrace, in the free stretch nearest the centre of its
    first leg (then the next legs; clear of the other doors and windows by 0.2 m, of the wall
    ends by 0.3 m)."""
    from . import edits
    f = h.floor(int(p.terrace.level))
    best = None
    for k, g in enumerate(p.legs):
        c = (g.span[0] + g.span[1]) / 2
        for w, lo, hi in facade_walls(h, p, g):
            (sx, sy), (ex, ey) = w.start, w.end
            s0, s1 = (sx, ex) if g.axis == "y" else (sy, ey)
            taken = []
            for o in f.openings_for(w.id):
                a, b = o.span(w.length)
                taken.append(sorted((s0 + (s1 - s0) * a / w.length - 0.2, s0 + (s1 - s0) * b / w.length + 0.2)))
            free = [(max(lo + 0.3, g.span[0]), min(hi - 0.3, g.span[1]))]
            for t0, t1 in taken:  # minus the other openings
                free = [part for a, b in free for part in ((a, min(b, t0)), (max(a, t1), b)) if part[1] > part[0]]
            for a, b in free:
                if b - a < 0.9 - 1e-9:
                    continue
                at = min(max(c, a + 0.45), b - 0.45)
                key = (k, abs(at - c))
                if best is None or key < best[0]:
                    best = (key, w, (at - s0) / (s1 - s0))
    if best is None:
        # no free wall: the window nearest its centre becomes the door (a French window)
        found = []
        for k, g in enumerate(p.legs):
            c = (g.span[0] + g.span[1]) / 2
            for w, lo, hi in facade_walls(h, p, g):
                (sx, sy), (ex, ey) = w.start, w.end
                s0, s1 = (sx, ex) if g.axis == "y" else (sy, ey)
                for win in f.windows:
                    if win.wall != w.id:
                        continue
                    a, b = win.span(w.length)
                    u0, u1 = sorted((s0 + (s1 - s0) * a / w.length, s0 + (s1 - s0) * b / w.length))
                    if u0 >= g.span[0] - 1e-6 and u1 <= g.span[1] + 1e-6:
                        found.append(((k, abs((u0 + u1) / 2 - c)), w, win))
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
