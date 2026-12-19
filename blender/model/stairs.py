"""Stairs between two floors (pure Python, no bpy): straight, L, U and spiral.

A :class:`Stair` stands in a room of a floor (``room``, ``from_level``) and climbs to the next
floor (``to_level`` = ``from_level`` + 1). Like a piece of furniture it has a centre ``x``,
``y`` in the room's own coordinates (from the room's south-west corner; the corner of the box
of a polygon room) and a ``rotation`` (degrees counter-clockwise; 0: the first flight climbs
north), plus a ``type`` and a ``width`` (the clear width of the flights; of the treads of a
spiral). Everything else is derived from the height between the two floors:

* :func:`rules` - how many risers, how high, how deep the treads, by building-code rules:
  riser <= ``RISER_MAX`` (0.19 m), tread >= ``TREAD_MIN`` (0.25 m), ``2R + T`` = ``STEP_RULE``
  (0.63 m, Blondel); a spiral: riser <= 0.22 m, tread >= 0.20 m on its walk line (the middle of
  the tread), and every turn at least ``HEADROOM`` + a tread over the one below.
* :func:`plan` - the geometry in the stair's own frame: the walking surfaces (treads, landing),
  the footprint (convex parts), the free space in front of the first step and of the arrival
  (``entry`` / ``exit``), the opening in the floor above (``hole``: over every tread whose
  headroom under that floor would be less than ``HEADROOM``, 2.0 m) and the rails.
* :func:`pieces` - the solids (a loft of two polygons each) in the style of the house, the
  same in Blender (blender/geometry/stairs.py) and in the web view (web/builder/stairs.js).
* :func:`problem` - why a stair does not fit (None: it fits): inside its room, clear of the
  door swings and of the other stairs, its opening inside one room of the floor above (it
  never cuts a wall) and clear of that room's door swings, room to step off upstairs.
* :func:`place` - where a stair fits best in a room (against the walls, in a corner, away from
  the doors); :func:`zones` - what the furniture layout keeps clear (the stair and its free
  space below; the opening and the arrival above); :func:`holes` - the openings of a floor,
  per room (the slab of that room has holes).

Geometry of each type in its own frame (before centring; the flights climb along ``d``):

* straight: one flight of ``n - 1`` treads along +y.
* L: a flight along +y, a square landing, a flight along -x (turning left).
* U: a flight along +y, a landing across both flights, a flight back along -y beside the
  first (``WELL`` between them).
* spiral: wedge treads around a column (radius ``COLUMN``), climbing counter-clockwise from
  the east (so its first step also climbs north), a platform at the top that joins the floor
  above; its opening is a disc (``DISC`` sides).

The JavaScript port (web/builder/stairs.js) is tested against fixtures made from this module
(web/tests/make_fixtures.py: web/tests/fixtures/stairs.json).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..interior import catalogue as _catalogue
from ..interior import layout as _layout
from ..interior import shapes as _shapes

Point = Tuple[float, float]
Point3 = Tuple[float, float, float]
#: (material key, bottom polygon, top polygon): a solid with the side faces between them.
Piece = Tuple[str, List[Point3], List[Point3]]

TYPES = ("straight", "L", "U", "spiral")
#: Building-code rules (Spanish CTE DB-SUA 4 / most codes): the highest riser, the shallowest
#: tread, the step rule 2R + T (Blondel: 0.60 to 0.65 m) and the headroom over the nosings.
RISER_MAX = 0.19
TREAD_MIN = 0.25
STEP_RULE = 0.63
HEADROOM = 2.0
#: A spiral stair (a private house): higher risers, the tread measured on the walk line.
SPIRAL_RISER_MAX = 0.22
SPIRAL_TREAD_MIN = 0.20
#: The thickest tread of a spiral (a medieval stone block): one turn must clear it + HEADROOM.
SPIRAL_DEPTH = 0.12
#: The central column of a spiral (radius) and the gap between the flights of a U.
COLUMN = 0.08
WELL = 0.10
#: Default clear width per type, and the range.
WIDTH = {"straight": 0.9, "L": 0.9, "U": 0.9, "spiral": 0.8}
MIN_WIDTH = 0.6
MAX_WIDTH = 1.6
#: Free space in front of the first step and of the arrival upstairs (as deep as this).
APPROACH = 0.8
#: The floor's slab under its surface (blender/geometry/room.py SLAB): the headroom of a tread
#: is measured to the underside of the floor above. Both surfaces are LIFT over their level.
SLAB = 0.12
LIFT = 0.02
#: Rails: height over the nosings / the floor, spacing of the balusters (a 10 cm gap), inset.
GUARD = 0.9
SPACING = 0.12
EDGE = 0.04
#: Thickness of a tread (a modern one: 0.06), of a riser board, depth of a stringer.
TREAD = 0.04
RISER = 0.02
STRINGER = 0.3
#: The opening of a spiral: a disc of DISC sides, CLEAR wider than the treads.
DISC = 24
CLEAR = 0.03
#: At most this many stairs in a house.
MAX_STAIRS = 8

#: The look of each style: the material key (blender/interior/shapes.py MATERIALS, turned into
#: the style's own by shapes.material) of each part; None: the style has no such part.
LOOK = {
    "cottage": {"tread": "wood", "riser": "linen", "stringer": "dark_wood", "baluster": "linen",
                "rail": "dark_wood", "post": "dark_wood", "column": "dark_wood"},
    # solid stone steps (no stringers, no risers), wrought iron balusters
    "medieval": {"tread": "top", "riser": None, "stringer": None, "baluster": "metal",
                 "rail": "dark_wood", "post": "dark_wood", "column": "top"},
    # open risers, thick treads on graphite stringers, a glass balustrade
    "modern": {"tread": "wood", "riser": None, "stringer": "dark_wood", "baluster": "glass",
               "rail": "metal", "post": "metal", "column": "metal"},
    "fantasy": {"tread": "wood", "riser": "fabric", "stringer": "dark_wood", "baluster": "metal",
                "rail": "dark_wood", "post": "dark_wood", "column": "dark_wood"},
}
SOLID = ("medieval",)
GLASS = ("modern",)

NAMES = {"straight": ("straight stair", "escalera recta"), "L": ("L-shaped stair", "escalera en L"),
         "U": ("U-shaped stair", "escalera en U"), "spiral": ("spiral stair", "escalera de caracol")}


def _r(v: float) -> float:
    return round(float(v), 4)


def name(type_: str, lang: int = 0) -> str:
    return NAMES.get(type_, (type_, type_))[1 if lang else 0]


# ---------------------------------------------------------------------------
# the model
# ---------------------------------------------------------------------------


@dataclass
class Stair:
    """A stair from a room of floor ``from_level`` up to floor ``to_level`` (the next one)."""

    type: str = "straight"
    room: str = ""
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0
    width: Optional[float] = None
    from_level: int = 0
    to_level: Optional[int] = None
    id: str = "stair"

    @property
    def top(self) -> int:
        return int(self.from_level) + 1 if self.to_level is None else int(self.to_level)

    @property
    def clear_width(self) -> float:
        return float(self.width) if self.width is not None else WIDTH.get(self.type, 0.9)

    def validate(self) -> None:
        """The fields alone (:func:`problem` checks it in its house)."""
        if self.type not in TYPES:
            raise ValueError("stair %r: unknown type %r (types: %s)" % (self.id, self.type, ", ".join(TYPES)))
        if not isinstance(self.id, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", self.id):
            raise ValueError("stair id %r must be a-z, 0-9 or _" % (self.id,))
        if not self.room:
            raise ValueError("stair %r has no room" % self.id)
        for label, value in (("x", self.x), ("y", self.y)):
            if not math.isfinite(float(value)):
                raise ValueError("stair %r: %s must be finite" % (self.id, label))
        if _catalogue.rotation(self.rotation) != self.rotation:
            raise ValueError("stair %r: rotation must be degrees in [0, 360), got %s" % (self.id, self.rotation))
        if not MIN_WIDTH - 1e-9 <= self.clear_width <= MAX_WIDTH + 1e-9:
            raise ValueError("stair %r: width must be %g to %g m, got %s" % (self.id, MIN_WIDTH, MAX_WIDTH, self.width))
        if self.top != int(self.from_level) + 1:
            raise ValueError("stair %r: a stair goes from a floor to the next one (%d -> %d)"
                             % (self.id, self.from_level, self.top))

    def to_dict(self) -> Dict:
        data = {"id": self.id, "type": self.type, "room": self.room, "from_level": int(self.from_level),
                "to_level": self.top, "x": round(float(self.x), 5), "y": round(float(self.y), 5),
                "rotation": _catalogue.rotation(self.rotation)}
        if self.width is not None:
            data["width"] = round(float(self.width), 5)
        return data

    @classmethod
    def from_dict(cls, data: Dict) -> "Stair":
        try:
            rotation = _catalogue.rotation(data.get("rotation", 0))
        except (TypeError, ValueError):
            raise ValueError("stair rotation must be a number of degrees, got %r" % (data.get("rotation"),)) from None
        level = int(data.get("from_level", data.get("level", 0)))
        return cls(type=str(data.get("type", "straight")), room=str(data.get("room", "")),
                   x=float(data.get("x", 0.0)), y=float(data.get("y", 0.0)), rotation=rotation,
                   width=None if data.get("width") is None else float(data["width"]),
                   from_level=level,
                   to_level=None if data.get("to_level") is None else int(data["to_level"]),
                   id=str(data.get("id") or "stair"))


# ---------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------


@dataclass
class Rules:
    type: str
    rise: float
    #: risers, their height, the depth of a tread (of a spiral: on its walk line)
    risers: int
    riser: float
    going: float
    #: risers per flight (the landing is the last step of the first flight)
    flights: Tuple[int, ...]
    #: a spiral: the angle of a step (radians), the radius of the walk line, one turn's rise
    angle: float = 0.0
    walk: float = 0.0
    turn_rise: float = 0.0

    @property
    def step_rule(self) -> float:
        return 2.0 * self.riser + self.going

    def to_dict(self) -> Dict:
        data = {"type": self.type, "rise": _r(self.rise), "risers": self.risers, "riser": _r(self.riser),
                "going": _r(self.going), "step_rule": _r(self.step_rule), "flights": list(self.flights)}
        if self.type == "spiral":
            data.update(angle=_r(math.degrees(self.angle)), walk=_r(self.walk), turn_rise=_r(self.turn_rise))
        return data


def rules(type_: str, rise: float, width: float) -> Rules:
    """The steps of a stair of ``type_`` climbing ``rise`` metres, ``width`` wide (ValueError
    when no stair of that type can be built: a spiral too narrow for its headroom)."""
    rise = float(rise)
    if rise <= 0.3:
        raise ValueError("the floor is too low for a stair (%.2f m)" % rise)
    if type_ == "spiral":
        n = int(math.ceil(rise / SPIRAL_RISER_MAX - 1e-9))
        r = rise / n
        walk = COLUMN + float(width) / 2.0
        going = max(SPIRAL_TREAD_MIN, STEP_RULE - 2.0 * r)
        angle = going / walk
        most = 2.0 * math.pi * r / (HEADROOM + SPIRAL_DEPTH)  # one turn clears the tread above
        if angle > most:
            angle = most
            going = angle * walk
        if going < SPIRAL_TREAD_MIN - 1e-9:
            raise ValueError("a spiral stair %.2f m wide has no headroom: make it wider" % float(width))
        return Rules(type_, rise, n, r, going, (n,), angle, walk, 2.0 * math.pi / angle * r)
    n = int(math.ceil(rise / RISER_MAX - 1e-9))
    r = rise / n
    going = round(max(TREAD_MIN, STEP_RULE - 2.0 * r), 3)
    if type_ == "straight":
        flights: Tuple[int, ...] = (n,)
    else:
        if n < 3:
            raise ValueError("the floor is too low for a stair with a landing")
        flights = (n - n // 2, n // 2)
    return Rules(type_, rise, n, r, going, flights)


# ---------------------------------------------------------------------------
# the geometry in the stair's own frame
# ---------------------------------------------------------------------------


def _rect(x0: float, y0: float, x1: float, y1: float) -> List[Point]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _area(pts: Sequence[Point]) -> float:
    n = len(pts)
    return sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) / 2.0


def _clean(pts: Sequence[Point]) -> List[Point]:
    """No repeated corner, no corner on a straight line."""
    out: List[Point] = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > 1e-9 or abs(p[1] - out[-1][1]) > 1e-9:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-9 and abs(out[0][1] - out[-1][1]) < 1e-9:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            if abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) < 1e-12:
                out.pop(i)
                changed = True
                break
    return out


def _circle(cx: float, cy: float, radius: float, sides: int, start: float = 0.0) -> List[Point]:
    return [(cx + radius * math.cos(start + 2.0 * math.pi * k / sides),
             cy + radius * math.sin(start + 2.0 * math.pi * k / sides)) for k in range(sides)]


@dataclass
class Flight:
    """A straight flight: its first nosing at ``o``, climbing along ``d``, its width along
    ``side`` (from ``o`` to ``o + side * width``), ``treads`` treads, starting at ``z0``."""
    o: Point
    d: Point
    side: Point
    treads: int
    z0: float

    def point(self, u: float, v: float) -> Point:
        return (self.o[0] + self.d[0] * u + self.side[0] * v, self.o[1] + self.d[1] * u + self.side[1] * v)

    def quad(self, u0: float, u1: float, v0: float, v1: float) -> List[Point]:
        pts = [self.point(u0, v0), self.point(u1, v0), self.point(u1, v1), self.point(u0, v1)]
        return pts if _area(pts) > 0 else pts[::-1]


@dataclass
class Plan:
    """A stair in its own frame (the centre of its footprint's box at 0, 0; climbing north)."""
    rules: Rules
    width: float
    #: size of the box of the footprint along x and y
    size: Tuple[float, float]
    #: the walking surfaces in order: (convex polygon, top z over the lower floor, landing?)
    steps: List[Tuple[List[Point], float, bool]]
    flights: List[Flight]
    #: the footprint (convex parts) and the free space in front of the first step / arrival
    parts: List[List[Point]]
    entry: List[Point]
    exit: List[Point]
    #: the opening in the floor above (counter-clockwise) and its convex parts
    hole: List[Point]
    hole_parts: List[List[Point]]
    #: the rails of the stair (polylines over the nosings: x, y, z of the walking line) and the
    #: guard around the opening upstairs (segments at the floor above, z = rise)
    rails: List[List[Point3]]
    guard: List[List[Point3]]
    #: a spiral: the platform at the top (convex, flush with the floor above)
    platform: Optional[List[Point]] = None
    #: the first walking surface under the floor above with less than HEADROOM
    first_open: int = 0

    def to_dict(self) -> Dict:
        rp = lambda pts: [[_r(x), _r(y)] for x, y in pts]  # noqa: E731
        rp3 = lambda pts: [[_r(x), _r(y), _r(z)] for x, y, z in pts]  # noqa: E731
        return {"rules": self.rules.to_dict(), "width": _r(self.width), "size": [_r(v) for v in self.size],
                "steps": [{"poly": rp(p), "z": _r(z), "landing": bool(landing)} for p, z, landing in self.steps],
                "parts": [rp(p) for p in self.parts], "entry": rp(self.entry), "exit": rp(self.exit),
                "hole": rp(self.hole), "hole_parts": [rp(p) for p in self.hole_parts],
                "rails": [rp3(p) for p in self.rails], "guard": [rp3(p) for p in self.guard],
                "platform": rp(self.platform) if self.platform else None, "first_open": self.first_open}


def _first_open(steps, rise: float) -> int:
    """The first walking surface whose headroom under the floor above is less than HEADROOM."""
    for i, (_, z, _) in enumerate(steps):
        if z + HEADROOM > rise - SLAB + 1e-9:
            return i
    return len(steps) - 1


def _guard(outline: List[Point], cut: Optional[Tuple[Point, Point]], rise: float,
           skip: Sequence[int] = ()) -> List[List[Point3]]:
    """The guard around the opening, segment by segment in order: the outline moved out by EDGE
    (onto the floor; mitred corners, so the segments meet), without the stretch where the stair
    arrives (``cut``, on one edge) or the edges ``skip``. :func:`pieces` joins the segments that
    meet into one rail."""
    n = len(outline)
    dirs, outs = [], []
    for i in range(n):
        a, b = outline[i], outline[(i + 1) % n]
        length = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        dirs.append((ux, uy))
        outs.append((uy, -ux))  # outward (the outline is counter-clockwise)
    corners = []
    for i in range(n):
        j = i - 1
        pa = (outline[j][0] + outs[j][0] * EDGE, outline[j][1] + outs[j][1] * EDGE)
        pb = (outline[i][0] + outs[i][0] * EDGE, outline[i][1] + outs[i][1] * EDGE)
        den = dirs[j][0] * dirs[i][1] - dirs[j][1] * dirs[i][0]
        if abs(den) < 1e-9:
            corners.append(pb)
            continue
        t = ((pb[0] - pa[0]) * dirs[i][1] - (pb[1] - pa[1]) * dirs[i][0]) / den
        corners.append((pa[0] + dirs[j][0] * t, pa[1] + dirs[j][1] * t))
    out: List[List[Point3]] = []
    for i in range(n):
        if i in skip:
            continue
        P, Q = corners[i], corners[(i + 1) % n]
        length = math.hypot(Q[0] - P[0], Q[1] - P[1])
        if length < 1e-9:
            continue
        ux, uy = (Q[0] - P[0]) / length, (Q[1] - P[1]) / length
        keep = [(0.0, length)]
        if cut is not None:
            a = outline[i]
            off = lambda c: (c[0] - a[0]) * dirs[i][1] - (c[1] - a[1]) * dirs[i][0]  # noqa: E731
            if abs(off(cut[0])) < 1e-6 and abs(off(cut[1])) < 1e-6:
                ox, oy = outs[i][0] * EDGE, outs[i][1] * EDGE
                t0, t1 = sorted(((c[0] + ox - P[0]) * ux + (c[1] + oy - P[1]) * uy) for c in cut)
                keep = [(s, e) for s, e in ((0.0, min(length, t0)), (max(0.0, t1), length)) if e - s > 0.05]
        for s_, e_ in keep:
            out.append([(P[0] + ux * s_, P[1] + uy * s_, rise), (P[0] + ux * e_, P[1] + uy * e_, rise)])
    return out


def _chains(segments: Sequence[Sequence[Point3]], skip: Sequence[int] = ()) -> List[List[Point3]]:
    """The segments of the guard (not ``skip``) joined where one ends at the start of the next
    (also the last to the first): one polyline per stretch of rail."""
    kept = [(k, seg) for k, seg in enumerate(segments) if k not in skip]
    chains: List[Tuple[List[Point3], int]] = []
    for k, seg in kept:
        if chains and chains[-1][1] == k - 1 and _same(chains[-1][0][-1][:2], seg[0][:2]):
            chains[-1][0].append(seg[1])
            chains[-1] = (chains[-1][0], k)
        else:
            chains.append(([seg[0], seg[1]], k))
    out = []
    for chain, last in chains:
        n_ = len(chain) - 1
        out.append((chain, last - n_ + 1, last))
    if len(out) > 1 and kept[0][0] == 0 and out[-1][2] == len(segments) - 1 and \
            _same(out[-1][0][-1][:2], out[0][0][0][:2]):
        tail = out.pop()
        out[0] = (tail[0] + out[0][0][1:], tail[1], out[0][2])
    n = len(segments)
    lines = []
    for chain, k0, k1 in out:
        # an end next to an edge against a wall (skipped): its post on the floor at the wall face
        chain = [tuple(p) for p in chain]
        for end, nxt, idx in ((0, 1, (k0 - 1) % n), (-1, -2, (k1 + 1) % n)):
            if idx in skip:
                p, q = chain[end], chain[nxt]
                length = math.hypot(q[0] - p[0], q[1] - p[1])
                cut = EDGE + 0.04
                if length > cut + 0.05:
                    chain[end] = (p[0] + (q[0] - p[0]) * cut / length, p[1] + (q[1] - p[1]) * cut / length, p[2])
        lines.append(chain)
    return lines


def plan(type_: str, rise: float, width: float) -> Plan:
    """The geometry of a stair in its own frame (see the module docstring)."""
    R = rules(type_, rise, width)
    w, n, r, t, e = float(width), R.risers, R.riser, R.going, EDGE
    A = APPROACH
    if type_ == "spiral":
        return _spiral(R, w)
    if type_ == "straight":
        m = n - 1
        L = m * t
        steps = [(_rect(0, i * t, w, (i + 1) * t), (i + 1) * r, False) for i in range(m)]
        flights = [Flight((0.0, 0.0), (0.0, 1.0), (1.0, 0.0), m, 0.0)]
        parts = [_rect(0, 0, w, L)]
        entry, exit_ = _rect(0, -A, w, 0), _rect(0, L, w, L + A)
        s = _first_open(steps, rise)
        hole = _rect(0, s * t, w, L)
        hole_parts = [hole]
        cut = ((w, L), (0.0, L))
        rails = [[(e, 0.0, r), (e, L, rise)], [(w - e, 0.0, r), (w - e, L, rise)]]
        box = (0.0, 0.0, w, L)
    elif type_ == "L":
        k1, k2 = R.flights
        m1, m2 = k1 - 1, k2 - 1
        Y1, X2 = m1 * t, m2 * t
        steps = [(_rect(0, i * t, w, (i + 1) * t), (i + 1) * r, False) for i in range(m1)]
        steps.append((_rect(0, Y1, w, Y1 + w), k1 * r, True))
        steps += [(_rect(-(j + 1) * t, Y1, -j * t, Y1 + w), (k1 + 1 + j) * r, False) for j in range(m2)]
        flights = [Flight((0.0, 0.0), (0.0, 1.0), (1.0, 0.0), m1, 0.0),
                   Flight((0.0, Y1), (-1.0, 0.0), (0.0, 1.0), m2, k1 * r)]
        parts = [_rect(0, 0, w, Y1 + w)] + ([_rect(-X2, Y1, 0, Y1 + w)] if m2 else [])
        entry, exit_ = _rect(0, -A, w, 0), _rect(-X2 - A, Y1, -X2, Y1 + w)
        s = _first_open(steps, rise)
        if s < m1:
            st = s * t
            hole = _clean([(0, st), (w, st), (w, Y1 + w), (-X2, Y1 + w), (-X2, Y1), (0, Y1)])
            hole_parts = [_rect(0, st, w, Y1 + w)] + ([_rect(-X2, Y1, 0, Y1 + w)] if m2 else [])
        elif s == m1:
            hole = _rect(-X2, Y1, w, Y1 + w)
            hole_parts = [hole]
        else:
            j = s - m1 - 1
            hole = _rect(-X2, Y1, -j * t, Y1 + w)
            hole_parts = [hole]
        cut = ((-X2, Y1 + w), (-X2, Y1))
        rails = [[(e, 0.0, r), (e, Y1 + e, k1 * r), (e, Y1 + e, (k1 + 1) * r), (-X2, Y1 + e, rise)],
                 [(w - e, 0.0, r), (w - e, Y1, k1 * r), (w - e, Y1 + w - e, k1 * r), (0.0, Y1 + w - e, k1 * r),
                  (0.0, Y1 + w - e, (k1 + 1) * r), (-X2, Y1 + w - e, rise)]]
        box = (-X2, 0.0, w, Y1 + w)
    elif type_ == "U":
        g = WELL
        k1, k2 = R.flights
        m1, m2 = k1 - 1, k2 - 1
        Y1, X2 = m1 * t, m2 * t
        yb = Y1 - X2
        W = 2 * w + g
        steps = [(_rect(0, i * t, w, (i + 1) * t), (i + 1) * r, False) for i in range(m1)]
        steps.append((_rect(0, Y1, W, Y1 + w), k1 * r, True))
        steps += [(_rect(w + g, Y1 - (j + 1) * t, W, Y1 - j * t), (k1 + 1 + j) * r, False) for j in range(m2)]
        flights = [Flight((0.0, 0.0), (0.0, 1.0), (1.0, 0.0), m1, 0.0),
                   Flight((w + g, Y1), (0.0, -1.0), (1.0, 0.0), m2, k1 * r)]
        parts = ([_rect(0, 0, w, Y1)] if m1 else []) + [_rect(0, Y1, W, Y1 + w)] + \
                ([_rect(w + g, yb, W, Y1)] if m2 else [])
        entry, exit_ = _rect(0, -A, w, 0), _rect(w + g, yb - A, W, yb)
        s = _first_open(steps, rise)
        if s < m1:
            st = s * t
            hole = _clean([(0, st), (w, st), (w, yb), (W, yb), (W, Y1 + w), (0, Y1 + w)])
            hole_parts = [_rect(0, st, w, Y1 + w), _rect(w, yb, W, Y1 + w)]
        elif s == m1:
            hole = _clean([(0, Y1), (w + g, Y1), (w + g, yb), (W, yb), (W, Y1 + w), (0, Y1 + w)])
            hole_parts = [_rect(0, Y1, W, Y1 + w)] + ([_rect(w + g, yb, W, Y1)] if m2 else [])
        else:
            j = s - m1 - 1
            hole = _rect(w + g, yb, W, Y1 - j * t)
            hole_parts = [hole]
        cut = ((w + g, yb), (W, yb))
        rails = [[(e, 0.0, r), (e, Y1, k1 * r), (e, Y1 + w - e, k1 * r), (W - e, Y1 + w - e, k1 * r),
                  (W - e, Y1, k1 * r), (W - e, Y1, (k1 + 1) * r), (W - e, yb, rise)],
                 [(w - e, 0.0, r), (w - e, Y1, k1 * r), (w + g + e, Y1, (k1 + 1) * r), (w + g + e, yb, rise)]]
        box = (0.0, 0.0, W, Y1 + w)
    else:
        raise ValueError("unknown stair type %r (types: %s)" % (type_, ", ".join(TYPES)))
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    mv = lambda pts: [(x - cx, y - cy) for x, y in pts]  # noqa: E731
    mv3 = lambda pts: [(x - cx, y - cy, z) for x, y, z in pts]  # noqa: E731
    hole = mv(hole)
    return Plan(R, w, (box[2] - box[0], box[3] - box[1]),
                [(mv(p), z, landing) for p, z, landing in steps],
                [Flight((f.o[0] - cx, f.o[1] - cy), f.d, f.side, f.treads, f.z0) for f in flights],
                [mv(p) for p in parts], mv(entry), mv(exit_), hole, [mv(p) for p in hole_parts],
                [mv3(p) for p in rails], _guard(hole, (mv(cut[:1])[0], mv(cut[1:])[0]), rise),
                None, s)


def _spiral(R: Rules, w: float) -> Plan:
    n, r, th = R.risers, R.riser, R.angle
    rc, ro = COLUMN, COLUMN + w
    rh = ro + CLEAR
    A = APPROACH
    pol = lambda rad, a: (rad * math.cos(a), rad * math.sin(a))  # noqa: E731
    steps = [([pol(rc, i * th), pol(ro, i * th), pol(ro, (i + 1) * th), pol(rc, (i + 1) * th)], (i + 1) * r, False)
             for i in range(n - 1)]
    end = (n - 1) * th
    disc = _circle(0.0, 0.0, rh, DISC, end)
    seg = 2.0 * math.pi / DISC
    mp = int(math.ceil(max(th, w / rh) / seg - 1e-9))
    platform = [pol(rc, end)] + [disc[k % DISC] for k in range(mp + 1)] + [pol(rc, end + mp * seg)]
    am = end + mp * seg / 2.0
    c, s_ = math.cos(am), math.sin(am)
    exit_ = [(c * p - s_ * q, s_ * p + c * q) for p, q in ((rh, -w / 2), (rh + A, -w / 2), (rh + A, w / 2), (rh, w / 2))]
    entry = _rect(rc, -(ro + A), ro, 0.0)
    rail = [(*pol(ro - EDGE, k * th / 2.0), r + k * r / 2.0) for k in range(2 * (n - 1) + 1)]
    return Plan(R, w, (2 * rh, 2 * rh), steps, [], [disc], entry, exit_, disc, [disc], [rail],
                _guard(disc, None, R.rise, skip=range(mp)), platform, 0)


# ---------------------------------------------------------------------------
# the solids
# ---------------------------------------------------------------------------


def _prism(mat: str, pts: Sequence[Point], z0: float, z1: float) -> Piece:
    return (mat, [(x, y, z0) for x, y in pts], [(x, y, z1) for x, y in pts])


def _square(p: Point, h: float) -> List[Point]:
    return _rect(p[0] - h, p[1] - h, p[0] + h, p[1] + h)


def _rail(out: List[Piece], points: Sequence[Point3], look: Dict, glass: bool, style: str) -> None:
    """A handrail GUARD over the polyline, balusters (or glass panels) under it, a post at each
    end; a jump of the walking line (a landing to the next flight) is a post."""
    m = lambda part: _shapes.material(look[part], style)  # noqa: E731
    for p in (points[0], points[-1]):
        out.append(_prism(m("post"), _square(p[:2], 0.035), p[2], p[2] + GUARD + 0.04))
    for i in range(1, len(points) - 1):  # a post at a corner (a turn of more than 30 degrees)
        a, p, b = points[i - 1], points[i], points[i + 1]
        la, lb = math.hypot(p[0] - a[0], p[1] - a[1]), math.hypot(b[0] - p[0], b[1] - p[1])
        if la > 1e-6 and lb > 1e-6:
            cos = ((p[0] - a[0]) * (b[0] - p[0]) + (p[1] - a[1]) * (b[1] - p[1])) / (la * lb)
            if cos < math.cos(math.radians(30)):
                out.append(_prism(m("post"), _square(p[:2], 0.035), p[2], p[2] + GUARD + 0.04))
    for a, b in zip(points, points[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 1e-6:
            out.append(_prism(m("post"), _square(a[:2], 0.03), min(a[2], b[2]) + GUARD - 0.05,
                              max(a[2], b[2]) + GUARD))
            continue
        dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        nx, ny = -dy, dx

        def side(p, along, off, z):
            return (p[0] + dx * along + nx * off, p[1] + dy * along + ny * off, z)

        h = 0.025
        out.append((m("rail"), [side(a, 0, -h, a[2] + GUARD - 0.05), side(b, 0, -h, b[2] + GUARD - 0.05),
                                side(b, 0, h, b[2] + GUARD - 0.05), side(a, 0, h, a[2] + GUARD - 0.05)],
                    [side(a, 0, -h, a[2] + GUARD), side(b, 0, -h, b[2] + GUARD),
                     side(b, 0, h, b[2] + GUARD), side(a, 0, h, a[2] + GUARD)]))
        if glass:
            g, k = 0.006, min(0.02, length / 4)
            za, zb = a[2] + 0.08, b[2] + 0.08
            out.append((m("baluster"), [side(a, k, -g, za), side(b, -k, -g, zb), side(b, -k, g, zb), side(a, k, g, za)],
                        [side(a, k, -g, za + GUARD - 0.16), side(b, -k, -g, zb + GUARD - 0.16),
                         side(b, -k, g, zb + GUARD - 0.16), side(a, k, g, za + GUARD - 0.16)]))
            continue
        count = max(1, int(math.floor(length / SPACING + 1e-9)))
        for i in range(count):
            u = (i + 0.5) * length / count
            z = a[2] + (b[2] - a[2]) * u / length
            out.append(_prism(m("baluster"), _square((a[0] + dx * u, a[1] + dy * u), 0.0125), z, z + GUARD - 0.05))


def pieces(p: Plan, style: str = "cottage", skip: Sequence[int] = ()) -> List[Piece]:
    """The solids of a stair (its own frame, z from the lower floor's surface) in a style;
    ``skip``: guard segments not built (against a wall upstairs: :func:`guard_skip`)."""
    style = _shapes.style_of(style)
    look = LOOK[style]
    m = lambda part: _shapes.material(look[part], style)  # noqa: E731
    solid, glass, spiral = style in SOLID, style in GLASS, p.rules.type == "spiral"
    thick = TREAD * 1.5 if style == "modern" else TREAD
    out: List[Piece] = []
    r = p.rules.riser
    for poly, z, landing in p.steps:
        if spiral:
            out.append(_prism(m("tread"), poly, z - (SPIRAL_DEPTH if solid else thick), z))
        elif solid or landing:
            out.append(_prism(m("tread"), poly, 0.0, z))
        else:
            out.append(_prism(m("tread"), poly, z - thick, z))
    if spiral:
        out.append(_prism(m("column"), _circle(0.0, 0.0, COLUMN, 12), 0.0, p.rules.rise + GUARD))
        out.append(_prism(m("tread"), p.platform, p.rules.rise - 0.1, p.rules.rise))
    elif not solid:
        t, w = p.rules.going, p.width
        for f in p.flights:
            if look["riser"]:
                for i in range(f.treads):
                    z0, z1 = f.z0 + i * r, f.z0 + (i + 1) * r - thick
                    out.append(_prism(m("riser"), f.quad(i * t, i * t + RISER, 0.0, w), z0, z1))
            if look["stringer"] and f.treads:
                u1 = f.treads * t
                zt0, zt1 = f.z0 + r, f.z0 + r + f.treads * r
                zb0, zb1 = max(f.z0, zt0 - STRINGER), max(f.z0, zt1 - STRINGER)
                for v0, v1 in ((0.0, EDGE), (w - EDGE, w)):
                    quad = [f.point(0, v0), f.point(u1, v0), f.point(u1, v1), f.point(0, v1)]
                    zs = [(zb0, zt0), (zb1, zt1), (zb1, zt1), (zb0, zt0)]
                    if _area(quad) < 0:
                        quad, zs = quad[::-1], zs[::-1]
                    out.append((m("stringer"), [(x, y, b) for (x, y), (b, _) in zip(quad, zs)],
                                [(x, y, tz) for (x, y), (_, tz) in zip(quad, zs)]))
    for line in p.rails + _chains(p.guard, skip):
        _rail(out, line, look, glass, style)
    return out


# ---------------------------------------------------------------------------
# in the house
# ---------------------------------------------------------------------------


def _floor(house, level: int):
    for f in house.floors:
        if f.level == level:
            return f
    return None


def _room(floor, name_: str):
    for r in floor.rooms if floor is not None else []:
        if r.name == name_:
            return r
    return None


def rise_of(house, stair: Stair) -> float:
    """Floor to floor: the height of the lower floor."""
    f = _floor(house, int(stair.from_level))
    return float(f.height) if f is not None else 0.0


def plan_of(house, stair: Stair) -> Plan:
    return plan(stair.type, rise_of(house, stair), stair.clear_width)


def transform(house, stair: Stair, room=None):
    """(local x, y) -> world x, y of the stair (room-local centre + rotation)."""
    if room is None:
        room = _room(_floor(house, int(stair.from_level)), stair.room)
    ox, oy = float(room.x) + float(stair.x), float(room.y) + float(stair.y)
    rot = stair.rotation

    def to_world(x: float, y: float) -> Point:
        tx, ty = _layout.turn(x, y, rot)
        return ox + tx, oy + ty

    return to_world


def base(house, stair: Stair) -> float:
    """World z of the lower floor's surface (the stair's z 0)."""
    return house.base_z(int(stair.from_level)) + LIFT


@dataclass
class Placed:
    """A stair in the world: everything of :class:`Plan` moved to where it stands."""
    stair: Stair
    plan: Plan
    z: float
    parts: List[List[Point]]
    entry: List[Point]
    exit: List[Point]
    hole: List[Point]
    hole_parts: List[List[Point]]
    #: the room of the floor above the opening is in (None: not inside one room)
    upper: Optional[str] = None
    #: (local x, y) -> world x, y
    tw: object = field(default=None, repr=False)
    house: object = field(default=None, repr=False)

    def pieces(self, style: str) -> List[Piece]:
        """The solids in the world (no guard where the opening is against a wall upstairs)."""
        tw = self.tw
        return [(mat, [(*tw(x, y), z + self.z) for x, y, z in bottom], [(*tw(x, y), z + self.z) for x, y, z in top])
                for mat, bottom, top in pieces(self.plan, style, guard_skip(self))]

    def to_dict(self, style: str = "cottage") -> Dict:
        rp = lambda pts: [[_r(x), _r(y)] for x, y in pts]  # noqa: E731
        return {"id": self.stair.id, "type": self.stair.type, "room": self.stair.room,
                "from_level": int(self.stair.from_level), "to_level": self.stair.top, "upper": self.upper,
                "rules": self.plan.rules.to_dict(), "z": _r(self.z), "parts": [rp(p) for p in self.parts],
                "entry": rp(self.entry), "exit": rp(self.exit), "hole": rp(self.hole),
                "hole_area": _r(abs(_area(self.hole)))}


def _turned(pts: Sequence[Point], tw) -> List[Point]:
    out = [tw(x, y) for x, y in pts]
    return out if _area(out) >= 0 else out[::-1]


def place_in_world(house, stair: Stair) -> Optional[Placed]:
    """The stair where it stands (None: its floor or room is missing, or no stair fits the
    height)."""
    room = _room(_floor(house, int(stair.from_level)), stair.room)
    if room is None or _floor(house, stair.top) is None:
        return None
    try:
        p = plan_of(house, stair)
    except ValueError:
        return None
    tw = transform(house, stair, room)
    placed = Placed(stair, p, base(house, stair), [_turned(q, tw) for q in p.parts], _turned(p.entry, tw),
                    _turned(p.exit, tw), _turned(p.hole, tw), [_turned(q, tw) for q in p.hole_parts], tw=tw, house=house)
    upper = _floor(house, stair.top)
    cx = sum(x for x, _ in placed.hole) / len(placed.hole)
    cy = sum(y for _, y in placed.hole) / len(placed.hole)
    for r in upper.rooms:
        if all(r.contains(x, y) for q in placed.hole_parts for x, y in q) and r.contains(cx, cy):
            placed.upper = r.name
            break
    return placed


def _segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 < 1e-18 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t)


def guard_skip(pl: "Placed") -> List[int]:
    """The guard segments upstairs that would stand against (in) a wall: the wall guards that
    edge of the opening (the middle of the segment nearer than EDGE + 5 cm to the inner face of
    the room above)."""
    if pl.upper is None or pl.house is None:
        return []
    upper = _floor(pl.house, pl.stair.top)
    room = _room(upper, pl.upper)
    inner = _layout.corners(_layout._plan_room(pl.house, upper, room).interior)
    n = len(inner)
    out = []
    for k, (a, b) in enumerate(pl.plan.guard):
        mid = pl.tw((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        if min(_segment_distance(mid, inner[i], inner[(i + 1) % n]) for i in range(n)) < EDGE + 0.05:
            out.append(k)
    return out


def placed(house) -> List[Placed]:
    out = []
    for s in getattr(house, "stairs", None) or []:
        p = place_in_world(house, s)
        if p is not None:
            out.append(p)
    return out


def _shape(pts: Sequence[Point]):
    """A polygon for layout.overlap / inside: a Rect when it is an axis-aligned rectangle."""
    if len(pts) == 4:
        xs, ys = sorted({round(x, 9) for x, _ in pts}), sorted({round(y, 9) for _, y in pts})
        if len(xs) == 2 and len(ys) == 2:
            return (xs[0], ys[0], xs[1], ys[1])
    return [tuple(p) for p in pts]


def _hits(a: Sequence[Sequence[Point]], b: Sequence[Sequence[Point]]) -> bool:
    return any(_layout.overlap(_shape(p), _shape(q)) for p in a for q in b)


def _inside(parts: Sequence[Sequence[Point]], interior) -> bool:
    return all(_layout.inside(_shape(p), interior) for p in parts)


def _hand_pieces(house, floor, room) -> List[Tuple[str, object]]:
    """The footprints (world) of the pieces of a room's own furniture list."""
    out = []
    if not getattr(house, "furnished", False) or room.furniture is None:
        return out
    for f in room.furniture:
        w, d, _ = f.size()
        foot = _layout.local_rect(float(room.x) + float(f.x), float(room.y) + float(f.y), f.rotation,
                                  -w / 2, -d / 2, w / 2, d / 2)
        out.append((_catalogue.name(f.type), foot))
    return out


def problem(house, stair: Stair, furniture: bool = False, skip: Sequence[str] = ()) -> Optional[str]:
    """Why ``stair`` does not fit in ``house`` (None: it fits). ``furniture``: the pieces placed
    by hand are in the way too (the automatic layout moves away from the stairs by itself);
    ``skip``: ids of stairs not in the way (the stair itself when it moves)."""
    try:
        stair.validate()
    except ValueError as error:
        return str(error)
    lower = _floor(house, int(stair.from_level))
    if lower is None:
        return "there is no floor %d" % stair.from_level
    if _floor(house, stair.top) is None:
        return "there is no floor above floor %d to climb to" % stair.from_level
    room = _room(lower, stair.room)
    if room is None:
        return "there is no room '%s' on floor %d" % (stair.room, stair.from_level)
    try:
        p = plan_of(house, stair)
    except ValueError as error:
        return str(error)
    me = place_in_world(house, stair)
    walls = lower.walls(base_z=house.base_z(lower.level))
    below = _layout._plan_room(house, lower, room, walls)
    if not _inside(me.parts, below.interior):
        return "it does not fit inside the %s" % room.name
    if not _inside([me.entry], below.interior):
        return "there is no room in front of its first step"
    for zone, _, _ in below.doors:
        if any(_layout.overlap(_shape(q), zone) for q in me.parts):
            return "it would block a door"
    if me.upper is None:
        return "its opening in floor %d must be inside one room (it would cut a wall)" % stair.top
    upper_floor = _floor(house, stair.top)
    up_room = _room(upper_floor, me.upper)
    above = _layout._plan_room(house, upper_floor, up_room,
                              upper_floor.walls(base_z=house.base_z(upper_floor.level)))
    if not _inside(me.hole_parts, above.interior):
        return "its opening in floor %d must be inside one room (it would cut a wall)" % stair.top
    if not _inside([me.exit], above.interior):
        return "there is no room to step off it on floor %d" % stair.top
    for zone, _, _ in above.doors:
        if any(_layout.overlap(_shape(q), zone) for q in me.hole_parts):
            return "its opening would be in the swing of a door on floor %d" % stair.top
    skip = set(skip) | {stair.id}
    for other in placed(house):
        o = other.stair
        if o.id in skip:
            continue
        if int(o.from_level) == int(stair.from_level) and (
                _hits(me.parts, other.parts + [other.entry]) or _hits([me.entry], other.parts)):
            return "it would overlap the stair '%s'" % o.id
        if int(o.from_level) == stair.top and _hits(me.hole_parts + [me.exit], other.parts):
            return "its opening would be under the stair '%s'" % o.id
        if o.top == int(stair.from_level) and _hits(me.parts + [me.entry], other.hole_parts):
            return "it would stand under the opening of the stair '%s'" % o.id
        if o.top == stair.top and _hits(me.hole_parts, other.hole_parts):
            return "its opening would overlap the opening of the stair '%s'" % o.id
    if furniture:
        for what, foot in _hand_pieces(house, lower, room):
            if any(_layout.overlap(_shape(q), foot) for q in me.parts + [me.entry]):
                return "the %s is in the way" % what
        for what, foot in _hand_pieces(house, upper_floor, up_room):
            if any(_layout.overlap(_shape(q), foot) for q in me.hole_parts + [me.exit]):
                return "the %s upstairs is in the way" % what
    return None


def zones(house, level: int, room: str) -> List[Tuple[object, str]]:
    """What the furniture of a room keeps clear of: (shape, stair id) for every part of a stair
    standing in it (and the free space in front of its first step), and for every opening in
    its floor (and the free space where the stair arrives)."""
    out: List[Tuple[object, str]] = []
    for p in placed(house):
        s = p.stair
        if int(s.from_level) == int(level) and s.room == room:
            out += [(_shape(q), s.id) for q in p.parts + [p.entry]]
        if s.top == int(level) and p.upper == room:
            out += [(_shape(q), s.id) for q in p.hole_parts + [p.exit]]
    return out


def holes(house, level: int) -> Dict[str, List[List[Point]]]:
    """The openings in floor ``level``: room name -> its holes (world, counter-clockwise)."""
    out: Dict[str, List[List[Point]]] = {}
    for p in placed(house):
        if p.stair.top == int(level) and p.upper is not None:
            out.setdefault(p.upper, []).append(p.hole)
    return out


def opening_area(house, level: int) -> float:
    """The area of the openings in floor ``level`` (m2: not floor any more)."""
    return sum(abs(_area(h)) for hs in holes(house, level).values() for h in hs)


def candidates(house, stair: Stair, rotations: Sequence[float]) -> List[Tuple[float, float, float]]:
    """Positions (x, y room-local, rotation) to try: the box of the stair against a side of the
    room, every 0.1 m along it."""
    lower = _floor(house, int(stair.from_level))
    room = _room(lower, stair.room)
    plan_ = _layout._plan_room(house, lower, room)
    x0, y0, x1, y1 = _layout.bbox(plan_.interior)
    try:
        p = plan_of(house, stair)
    except ValueError:
        return []
    out = []
    step = 0.1
    for rot in rotations:
        fw, fd = _layout.extent(p.size[0], p.size[1], rot)
        if fw > x1 - x0 + 1e-9 or fd > y1 - y0 + 1e-9:
            continue
        xs = [x0 + fw / 2 + i * step for i in range(int((x1 - x0 - fw) / step + 1e-9) + 1)] + [x1 - fw / 2]
        ys = [y0 + fd / 2 + i * step for i in range(int((y1 - y0 - fd) / step + 1e-9) + 1)] + [y1 - fd / 2]
        seen = set()
        for cx in xs:
            for cy in ys:
                at_wall = min(abs(cx - fw / 2 - x0), abs(x1 - cx - fw / 2)) < 1e-6 or \
                    min(abs(cy - fd / 2 - y0), abs(y1 - cy - fd / 2)) < 1e-6
                key = (round(cx, 4), round(cy, 4))
                if not at_wall or key in seen:
                    continue
                seen.add(key)
                out.append((round(cx - float(room.x), 3), round(cy - float(room.y), 3), rot))
    return out


def place(house, stair: Stair, rotations: Optional[Sequence[float]] = None) -> Optional[Stair]:
    """``stair`` moved where it fits best in its room (None: nowhere): against the walls (a
    corner first), the farthest from the doors, then south-west first."""
    import copy

    rotations = [stair.rotation] if rotations is None else list(rotations)
    lower = _floor(house, int(stair.from_level))
    room = _room(lower, stair.room)
    if room is None:
        return None
    plan_ = _layout._plan_room(house, lower, room)
    x0, y0, x1, y1 = _layout.bbox(plan_.interior)
    doors = [_layout.bbox(z) for z, _, _ in plan_.doors]
    best = None
    for x, y, rot in candidates(house, stair, rotations):
        trial = copy.copy(stair)
        trial.x, trial.y, trial.rotation = x, y, _catalogue.rotation(rot)
        if problem(house, trial, furniture=True) is not None:
            continue
        p = place_in_world(house, trial)
        bx0 = min(px for q in p.parts for px, _ in q)
        by0 = min(py for q in p.parts for _, py in q)
        bx1 = max(px for q in p.parts for px, _ in q)
        by1 = max(py for q in p.parts for _, py in q)
        touching = sum(1 for gap in (bx0 - x0, by0 - y0, x1 - bx1, y1 - by1) if gap < 1e-3)
        cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        far = min((math.hypot(cx - (d[0] + d[2]) / 2, cy - (d[1] + d[3]) / 2) for d in doors), default=99.0)
        key = (-touching, -round(far, 1), rotations.index(rot), round(cy, 3), round(cx, 3))
        if best is None or key < best[0]:
            best = (key, trial)
    return best[1] if best else None


def new_id(house) -> str:
    ids = {s.id for s in getattr(house, "stairs", None) or []}
    if "stair" not in ids:
        return "stair"
    n = 2
    while "stair_%d" % n in ids:
        n += 1
    return "stair_%d" % n


def check(house) -> None:
    """ValueError when a stair of the house does not fit (House.validate)."""
    stairs = getattr(house, "stairs", None) or []
    if len(stairs) > MAX_STAIRS:
        raise ValueError("at most %d stairs in a house" % MAX_STAIRS)
    ids = set()
    for s in stairs:
        if s.id in ids:
            raise ValueError("duplicate stair id '%s'" % s.id)
        ids.add(s.id)
        why = problem(house, s)
        if why:
            raise ValueError("stair '%s' (%s in %s): %s" % (s.id, name(s.type), s.room, why))


# ---------------------------------------------------------------------------
# a floor with holes (Blender and the web view triangulate the slab the same way)
# ---------------------------------------------------------------------------


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _same(a: Point, b: Point) -> bool:
    return abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9


def _crosses(p: Point, q: Point, a: Point, b: Point) -> bool:
    """Do the segments p-q and a-b cross (not at a shared end)?"""
    if _same(p, a) or _same(p, b) or _same(q, a) or _same(q, b):
        return False
    d1, d2 = _cross(p, q, a), _cross(p, q, b)
    d3, d4 = _cross(a, b, p), _cross(a, b, q)
    if ((d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12)) and \
            ((d3 > 1e-12 and d4 < -1e-12) or (d3 < -1e-12 and d4 > 1e-12)):
        return True
    # touching an edge in its middle (collinear or a corner on the segment) blocks it too
    for c, (s, e) in ((a, (p, q)), (b, (p, q)), (p, (a, b)), (q, (a, b))):
        if abs(_cross(s, e, c)) < 1e-12 and min(s[0], e[0]) - 1e-12 <= c[0] <= max(s[0], e[0]) + 1e-12 and \
                min(s[1], e[1]) - 1e-12 <= c[1] <= max(s[1], e[1]) + 1e-12 and not (_same(c, s) or _same(c, e)):
            return True
    return False


def bridge(outer: Sequence[Point], holes_: Sequence[Sequence[Point]]) -> List[Point]:
    """One polygon of ``outer`` (counter-clockwise) with its ``holes`` joined by bridges (each
    hole clockwise, from its right-most corner to the nearest corner it can see), for ear
    clipping."""
    poly = [tuple(p) for p in outer]
    if _area(poly) < 0:
        poly.reverse()
    rings = []
    for h in holes_:
        ring = [tuple(p) for p in h]
        if _area(ring) > 0:
            ring.reverse()
        rings.append(ring)
    rings.sort(key=lambda ring: -max(x for x, _ in ring))
    for k, ring in enumerate(rings):
        hi = max(range(len(ring)), key=lambda i: (ring[i][0], -ring[i][1], -i))
        H = ring[hi]
        edges = [(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))]
        for other in rings[k:]:
            edges += [(other[i], other[(i + 1) % len(other)]) for i in range(len(other))]
        order = sorted(range(len(poly)), key=lambda j: ((poly[j][0] - H[0]) ** 2 + (poly[j][1] - H[1]) ** 2, j))
        best = order[0]
        for j in order:
            if not any(_crosses(H, poly[j], a, b) for a, b in edges):
                best = j
                break
        loop = ring[hi:] + ring[:hi] + [H]
        poly = poly[:best + 1] + loop + [poly[best]] + poly[best + 1:]
    return poly


def _in_tri(p: Point, a: Point, b: Point, c: Point) -> bool:
    return _cross(a, b, p) > 1e-12 and _cross(b, c, p) > 1e-12 and _cross(c, a, p) > 1e-12


def triangulate(outer: Sequence[Point], holes_: Sequence[Sequence[Point]] = ()) -> List[Tuple[Point, Point, Point]]:
    """Ear clipping of ``outer`` minus ``holes`` (the same in web/builder/stairs.js)."""
    pts = bridge(outer, holes_)
    idx = list(range(len(pts)))
    tris: List[Tuple[Point, Point, Point]] = []
    guard = 0
    while len(idx) > 3 and guard < 20000:
        guard += 1
        n = len(idx)
        cut = False
        for k in range(n):
            a, b, c = pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % n]]
            if _cross(a, b, c) <= 1e-12:
                continue
            if any(_in_tri(pts[j], a, b, c) for j in idx
                   if not (_same(pts[j], a) or _same(pts[j], b) or _same(pts[j], c))):
                continue
            tris.append((a, b, c))
            idx.pop(k)
            cut = True
            break
        if not cut:
            tris.append((pts[idx[-1]], pts[idx[0]], pts[idx[1]]))
            idx.pop(0)
    if len(idx) == 3:
        tris.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return [t for t in tris if abs(_cross(*t)) > 1e-12]
