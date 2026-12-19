"""Where every piece of furniture stands (pure Python, no bpy).

``furnish(house)`` -> :class:`Interior`: for every room of a ``furnished`` house its pieces in
world coordinates. A room with its own list (``Room.furniture``: pieces placed or moved by
hand) keeps it; a room without one gets the automatic layout of its kind (``Room.kind``, or
from its name: blender/interior/catalogue.py). The automatic layout is deterministic (same
house -> same furniture: no randomness) and is derived like the walls, so it follows the room
when the room is resized or a door moves.

The rules (``_RULES``, one function per kind) place the pieces one by one, each where its
preference says, and only where it *fits*:

* inside the room, between the inner faces of its walls;
* not on another piece, and not in the free space another piece needs in front of it (or all
  around it), nor its own free space on another piece (a nightstand next to its bed, a coffee
  table in front of its sofa and the pieces of a kitchen run are allowed to share it);
* never in the swing of a door (a square as wide as the door, on both sides of an interior
  door);
* nothing taller than the sill in front of a window (a bed, a sofa, a counter or a desk under
  a window is fine; a wardrobe or a fridge is not).

A piece that does not fit is left out and reported (``RoomPlan.missing``): a double bed
becomes a single one first, a small kitchen has no island, a small bathroom a shower instead
of a bath.

A rectangular room has four sides (south, east, north, west) and its pieces turn 0, 90, 180 or
270 degrees: every footprint is an axis-aligned rectangle (``Rect``). A polygon room (an L, a
bay, a room with an angled wall: docs/FREE_FORM.md) has one side per edge (``e0``, ``e1``...,
in the order of ``Room.points``): its inside is the polygon of the inner faces of its walls, a
piece with its back on an edge takes the angle of that edge (any rotation: its footprint is
then a turned rectangle, a list of 4 corners), and "inside", "overlap", door swings and window
fronts work on those polygons (an L room: a piece may not cross its inner corner). The rules
are the same; "the opposite side" of an edge is the one that faces it most.

Groups: a piece and the pieces that go with it (``Piece.parent``: a nightstand's bed, a coffee
table's sofa, an armchair's coffee table) move together. ``group`` is a piece and every piece
whose parent is it, and theirs (a sofa: its coffee table and the table's armchairs);
``moved_group`` moves that group rigidly (the others keep their place and angle relative to
it, turned around its centre) and ``group_problem`` checks the whole group (each piece where it
goes; the pieces of the group are not in each other's way). A piece moved on its own stays in
its parent's group while it is still near it (``stays_with``: within ``GROUP_REACH``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import catalogue as cat
from .catalogue import TYPES

Rect = Tuple[float, float, float, float]  # x0, y0, x1, y1
Point = Tuple[float, float]
#: A Rect, or a polygon (a list of corners, counter-clockwise): the footprint of a piece turned
#: by an angle that is not a right angle, the inside of a polygon room, a zone of an angled wall.
Shape = object

#: The back of a piece against a wall stands this far from the wall.
GAP = 0.02
#: Positions are tried every STEP metres.
STEP = 0.05
#: In front of a window: nothing taller than its sill, this deep.
WINDOW_DEPTH = 0.6
#: The swing of a door reaches its width (+ this) into the room, and this past each side.
DOOR_MARGIN = 0.1
#: A piece moved on its own stays in its parent's group while its footprint is this near the
#: parent's (the automatic layout puts a coffee table 0.45 m in front of its sofa).
GROUP_REACH = 0.6
EPS = 1e-6
#: The pieces of a kitchen run: they may stand in each other's free space (an L corner).
RUN = ("counter", "sink", "stove", "fridge")
#: Sides of a room: where the inside is (inward normal) and the rotation of a piece whose back
#: is against that wall.
SIDES = ("south", "east", "north", "west")
ROTATION = {"south": 0, "east": 90, "north": 180, "west": 270}
OPPOSITE = {"south": "north", "north": "south", "east": "west", "west": "east"}


def _r(v: float) -> float:
    return round(float(v), 4)


def is_rect(a) -> bool:
    return isinstance(a, tuple) and len(a) == 4 and not isinstance(a[0], (tuple, list))


def corners(a) -> List[Point]:
    """The corners of a shape, counter-clockwise."""
    if is_rect(a):
        return [(a[0], a[1]), (a[2], a[1]), (a[2], a[3]), (a[0], a[3])]
    return [(float(x), float(y)) for x, y in a]


def bbox(a) -> Rect:
    if is_rect(a):
        return a
    xs, ys = [p[0] for p in a], [p[1] for p in a]
    return (min(xs), min(ys), max(xs), max(ys))


def area_of(points: Sequence[Point]) -> float:
    n = len(points)
    return sum(points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1]
               for i in range(n)) / 2.0


def _clip(subject: List[Point], convex: List[Point]) -> List[Point]:
    """Sutherland-Hodgman: ``subject`` (any simple polygon) cut by a convex ccw polygon. The area
    of the result is the area of their intersection."""
    out = list(subject)
    n = len(convex)
    for i in range(n):
        if not out:
            break
        (ax, ay), (bx, by) = convex[i], convex[(i + 1) % n]
        side = lambda p: (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)  # noqa: E731
        src, out = out, []
        for j in range(len(src)):
            p, q = src[j], src[(j + 1) % len(src)]
            sp, sq = side(p), side(q)
            if sp >= 0:
                out.append(p)
            if (sp >= 0) != (sq >= 0):
                t = sp / (sp - sq)
                out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def overlap(a, b) -> bool:
    """Do two shapes (Rects or convex polygons) overlap by more than EPS?"""
    if is_rect(a) and is_rect(b):
        return min(a[2], b[2]) - max(a[0], b[0]) > EPS and min(a[3], b[3]) - max(a[1], b[1]) > EPS
    pa, pb = corners(a), corners(b)
    for poly in (pa, pb):  # separating axes: the normals of the edges
        for i in range(len(poly)):
            (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % len(poly)]
            length = math.hypot(x1 - x0, y1 - y0)
            if length < 1e-12:
                continue
            nx, ny = -(y1 - y0) / length, (x1 - x0) / length
            da = [x * nx + y * ny for x, y in pa]
            db = [x * nx + y * ny for x, y in pb]
            if min(max(da), max(db)) - max(min(da), min(db)) <= EPS:
                return False
    return True


def inside(a, b) -> bool:
    """Is the shape ``a`` (a Rect or a convex polygon) inside ``b`` (a Rect or any polygon), to
    0.1 mm?"""
    if is_rect(a) and is_rect(b):
        return a[0] >= b[0] - 1e-4 and a[1] >= b[1] - 1e-4 and a[2] <= b[2] + 1e-4 and a[3] <= b[3] + 1e-4
    pa = corners(a)
    whole = area_of(pa)
    perimeter = sum(math.dist(pa[i], pa[(i + 1) % len(pa)]) for i in range(len(pa)))
    return area_of(_clip(corners(b), pa)) >= whole - 1e-4 * perimeter


def right_angle(rotation) -> bool:
    return float(rotation) % 90.0 == 0.0


def turn(x: float, y: float, rotation) -> Tuple[float, float]:
    """A local vector turned ``rotation`` degrees counter-clockwise (right angles exactly)."""
    if right_angle(rotation):
        r = int(rotation) % 360
        if r == 90:
            return -y, x
        if r == 180:
            return -x, -y
        if r == 270:
            return y, -x
        return x, y
    a = math.radians(float(rotation))
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def local_rect(cx: float, cy: float, rotation, lx0: float, ly0: float, lx1: float, ly1: float):
    """A rectangle of a piece's own frame in the world: a Rect (a right angle) or its 4 corners."""
    if right_angle(rotation):
        (ax, ay), (bx, by) = turn(lx0, ly0, rotation), turn(lx1, ly1, rotation)
        return (cx + min(ax, bx), cy + min(ay, by), cx + max(ax, bx), cy + max(ay, by))
    return [(cx + px, cy + py) for px, py in (turn(lx0, ly0, rotation), turn(lx1, ly0, rotation),
                                              turn(lx1, ly1, rotation), turn(lx0, ly1, rotation))]


def extent(width: float, depth: float, rotation) -> Tuple[float, float]:
    """The size along x and y of the box of a footprint turned ``rotation``."""
    if right_angle(rotation):
        return (width, depth) if int(rotation) % 180 == 0 else (depth, width)
    a = math.radians(float(rotation))
    c, s = abs(math.cos(a)), abs(math.sin(a))
    return width * c + depth * s, width * s + depth * c


# ---------------------------------------------------------------------------
# a placed piece
# ---------------------------------------------------------------------------


@dataclass
class Piece:
    """A piece of furniture in the world: centre (x, y), floor at ``z``, size in its frame."""
    room: str
    level: int
    id: str
    type: str
    x: float
    y: float
    rotation: float
    width: float
    depth: float
    height: float
    z: float = 0.0
    auto: bool = True
    #: The piece it goes with (a nightstand: its bed): they may share free space.
    parent: str = ""
    #: The side of the room its back is against (automatic layout; not in its JSON).
    side: str = ""

    def footprint(self):
        return local_rect(self.x, self.y, self.rotation, -self.width / 2, -self.depth / 2,
                          self.width / 2, self.depth / 2)

    def clearance(self) -> List[Rect]:
        """The free space it needs: in front of it, or all around it."""
        s = TYPES.get(self.type)
        if s is None:
            return []
        out = []
        if s.front > 0:
            out.append(local_rect(self.x, self.y, self.rotation, -self.width / 2, self.depth / 2,
                                  self.width / 2, self.depth / 2 + s.front))
        if s.around > 0:
            if right_angle(self.rotation):
                x0, y0, x1, y1 = self.footprint()
                out.append((x0 - s.around, y0 - s.around, x1 + s.around, y1 + s.around))
            else:
                a = s.around
                out.append(local_rect(self.x, self.y, self.rotation, -self.width / 2 - a,
                                      -self.depth / 2 - a, self.width / 2 + a, self.depth / 2 + a))
        return out

    def related(self, other: "Piece") -> bool:
        return (self.parent and self.parent == other.id) or (other.parent and other.parent == self.id) \
            or (self.type in RUN and other.type in RUN)

    def to_dict(self) -> Dict:
        return {"room": self.room, "level": self.level, "id": self.id, "type": self.type,
                "x": _r(self.x), "y": _r(self.y), "z": _r(self.z), "rotation": cat.rotation(self.rotation),
                "width": _r(self.width), "depth": _r(self.depth), "height": _r(self.height),
                "auto": self.auto, "parent": self.parent}


# ---------------------------------------------------------------------------
# a room: its inside, its doors and windows, its pieces
# ---------------------------------------------------------------------------


@dataclass
class Side:
    """A side of a room: the inner face of its wall(s), a line ``{p: p . n == c}`` (``n`` the
    unit normal into the room, ``u`` along it); a piece with its back on it stands at ``t``
    along it (``t = p . u``), between ``a`` and ``b`` (where the inner faces of the walls at its
    ends are). A rectangle's sides: south / north along x (``t`` = x), west / east along y."""
    name: str
    a: float
    b: float
    #: the inner face: n . p (south: its y; north: -y; west: x; east: -x)
    c: float
    u: Point = (1.0, 0.0)
    n: Point = (0.0, 1.0)
    #: the rotation of a piece whose back is against it
    rotation: float = 0

    @property
    def length(self) -> float:
        return self.b - self.a

    @property
    def mid(self) -> float:
        return (self.a + self.b) / 2.0

    def point(self, t: float, off: float) -> Point:
        """The point ``t`` along the side, ``off`` metres into the room from its face."""
        (ux, uy), (nx, ny), k = self.u, self.n, self.c + off
        return t * ux + k * nx, t * uy + k * ny

    def centre(self, t: float, depth: float) -> Point:
        """Centre of a piece of ``depth`` with its back on this wall, at ``t`` along it."""
        return self.point(t, GAP + depth / 2.0)

    def along(self, x: float, y: float) -> float:
        return x * self.u[0] + y * self.u[1]

    def zone(self, t0: float, t1: float, reach: float):
        """The strip from ``t0`` to ``t1`` along the side, ``reach`` into the room: a Rect when
        the side is axis-aligned."""
        pts = [self.point(t0, 0.0), self.point(t1, 0.0), self.point(t1, reach), self.point(t0, reach)]
        if self.u[0] * self.u[1] == 0.0:
            return bbox(pts)
        return pts if area_of(pts) > 0 else pts[::-1]

    def distance(self, x: float, y: float) -> float:
        """How far a point is from this side (from its face, within a..b; else from its ends)."""
        t = min(max(self.along(x, y), self.a), self.b)
        px, py = self.point(t, 0.0)
        return math.hypot(x - px, y - py)


def _side(name: str, a: float, b: float, face: float) -> Side:
    """A side of a rectangle (``face``: the x or y of its inner face)."""
    if name == "south":
        return Side(name, a, b, face, (1.0, 0.0), (0.0, 1.0), 0)
    if name == "north":
        return Side(name, a, b, -face, (1.0, 0.0), (0.0, -1.0), 180)
    if name == "west":
        return Side(name, a, b, face, (0.0, 1.0), (1.0, 0.0), 270)
    return Side(name, a, b, -face, (0.0, 1.0), (-1.0, 0.0), 90)


@dataclass
class RoomPlan:
    room: object
    level: int
    kind: str
    base: float
    #: between the inner faces of its walls: a Rect, or a polygon (a polygon room)
    interior: Shape
    sides: Dict[str, Side]
    #: (zone, side, centre along the side) of the swing of each door
    doors: List[Tuple[Shape, str, float]] = field(default_factory=list)
    #: (zone, sill, side, centre along the side) in front of each window
    windows: List[Tuple[Shape, float, str, float]] = field(default_factory=list)
    pieces: List[Piece] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    auto: bool = True
    #: (zone, stair id): a stair standing here and the free space in front of its first step,
    #: an opening in this floor and the free space where its stair arrives (model/stairs.zones)
    blocked: List[Tuple[Shape, str]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.room.name

    @property
    def polygon(self) -> bool:
        return not is_rect(self.interior)

    @property
    def width(self) -> float:
        x0, _, x1, _ = bbox(self.interior)
        return x1 - x0

    @property
    def depth(self) -> float:
        _, y0, _, y1 = bbox(self.interior)
        return y1 - y0

    @property
    def area(self) -> float:
        if self.polygon:
            return max(0.0, area_of(self.interior))
        return max(0.0, self.width) * max(0.0, self.depth)

    @property
    def centre(self) -> Tuple[float, float]:
        if self.polygon:
            pts, a = self.interior, area_of(self.interior)
            if abs(a) > 1e-9:
                n = len(pts)
                cross = [pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)]
                return (sum((pts[i][0] + pts[(i + 1) % n][0]) * cross[i] for i in range(n)) / (6 * a),
                        sum((pts[i][1] + pts[(i + 1) % n][1]) * cross[i] for i in range(n)) / (6 * a))
        x0, y0, x1, y1 = bbox(self.interior)
        return (x0 + x1) / 2.0, (y0 + y1) / 2.0

    @property
    def names(self) -> List[str]:
        """Its sides in order (a rectangle: south, east, north, west; a polygon: e0, e1...)."""
        return list(self.sides)

    def order(self, side: str) -> int:
        return self.names.index(side)

    def opposite(self, side: str) -> str:
        """The side facing ``side`` (a polygon: the one whose wall faces it most, the longest)."""
        if side in OPPOSITE and OPPOSITE[side] in self.sides:
            return OPPOSITE[side]
        n = self.sides[side].n
        others = [s for s in self.names if s != side]
        return min(others, key=lambda s: (round(self.sides[s].n[0] * n[0] + self.sides[s].n[1] * n[1], 6),
                                          -self.sides[s].length, self.order(s)))

    def door_sides(self) -> List[str]:
        return sorted({side for _, side, _ in self.doors}, key=self.order if self.polygon else None)

    def window_width(self, side: str) -> float:
        out = 0.0
        for r, _, s, _ in self.windows:
            if s == side:
                ts = [self.sides[s].along(x, y) for x, y in corners(r)]
                out += max(ts) - min(ts)
        return out

    def new_id(self, type_: str) -> str:
        ids = {p.id for p in self.pieces}
        if type_ not in ids:
            return type_
        n = 2
        while "%s_%d" % (type_, n) in ids:
            n += 1
        return "%s_%d" % (type_, n)

    def piece(self, type_: str, x: float, y: float, rotation, size=None, parent: str = "",
              id_: Optional[str] = None, auto: bool = True, side: str = "") -> Piece:
        s = TYPES[type_]
        w, d, h = size or (s.width, s.depth, s.height)
        return Piece(self.name, self.level, id_ or self.new_id(type_), type_, _r(x), _r(y),
                     cat.rotation(rotation), float(w), float(d), float(h), self.base, auto, parent, side)

    def problem(self, p: Piece, skip: Iterable[str] = ()) -> Optional[str]:
        """Why ``p`` does not fit here (None: it fits). ``skip``: ids not in the way."""
        foot = p.footprint()
        if not inside(foot, self.interior):
            return "it does not fit inside the room"
        for clear in p.clearance():
            if not inside(clear, self.interior):
                return "there is no free space in front of it"
        for rect, _, _ in self.doors:
            if overlap(foot, rect):
                return "it would block a door"
        for rect, sill, _, _ in self.windows:
            if p.height > sill + 0.01 and overlap(foot, rect):
                return "it would stand in front of a window"
        for zone, _ in self.blocked:
            if overlap(foot, zone):
                return "it would be in the way of the stairs"
            if any(overlap(c, zone) for c in p.clearance()):
                return "the stairs are in its free space"
        skip = set(skip)
        for q in self.pieces:
            if q.id == p.id or q.id in skip:
                continue
            what = cat.name(q.type)
            if overlap(foot, q.footprint()):
                return "it would overlap the %s" % what
            if p.related(q):
                continue
            if any(overlap(foot, c) for c in q.clearance()):
                return "it would stand in the free space of the %s" % what
            if any(overlap(c, q.footprint()) for c in p.clearance()):
                return "the %s is in its free space" % what
        return None

    def add(self, p: Optional[Piece]) -> Optional[Piece]:
        if p is not None:
            self.pieces.append(p)
        return p

    def to_dict(self) -> Dict:
        return {"room": self.name, "level": self.level, "kind": self.kind, "auto": self.auto,
                "pieces": [p.to_dict() for p in self.pieces], "missing": list(self.missing)}


def _side_of(wall, room) -> Optional[str]:
    x0, y0, x1, y1 = room.bounds
    (ax, ay), (bx, by) = wall.start, wall.end
    if abs(ay - by) < 1e-6:
        if abs(ay - y0) < 1e-4:
            return "south"
        if abs(ay - y1) < 1e-4:
            return "north"
    else:
        if abs(ax - x0) < 1e-4:
            return "west"
        if abs(ax - x1) < 1e-4:
            return "east"
    return None


def _edge_of(wall, pts: Sequence[Point]) -> Optional[int]:
    """The edge of a polygon (its index) the wall lies on."""
    for i in range(len(pts)):
        (px, py), (qx, qy) = pts[i], pts[(i + 1) % len(pts)]
        length = math.hypot(qx - px, qy - py)
        if length < 1e-9:
            continue
        ux, uy = (qx - px) / length, (qy - py) / length
        ok = True
        for x, y in (wall.start, wall.end):
            t, d = (x - px) * ux + (y - py) * uy, -(x - px) * uy + (y - py) * ux
            if abs(d) > 1e-4 or t < -1e-4 or t > length + 1e-4:
                ok = False
                break
        if ok:
            return i
    return None


def _cross_lines(p: Point, d: Point, q: Point, e: Point) -> Optional[Point]:
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-9:
        return None
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return p[0] + d[0] * t, p[1] + d[1] * t


def _side_rotation(nx: float, ny: float):
    """The rotation of a piece whose front faces (nx, ny) (0: north)."""
    deg = math.degrees(math.atan2(ny, nx)) - 90.0
    near = round(deg / 90.0) * 90.0
    return cat.rotation(near if abs(deg - near) < 1e-6 else deg)


def plan_polygon(house, floor, room, walls) -> RoomPlan:
    """The plan of a polygon room: its inside is the polygon of the inner faces (each edge moved
    in by half the thickness of its wall), one side per edge (``e<i>``), zones of door swings and
    window fronts along any edge (turned rectangles on angled edges)."""
    pts = [(float(x), float(y)) for x, y in room.points]
    n = len(pts)
    default = float(floor.wall_thickness) / 2.0
    half: List[Optional[float]] = [None] * n
    on: List[list] = [[] for _ in range(n)]
    for w in walls:
        if room.name not in w.rooms:
            continue
        i = _edge_of(w, pts)
        if i is None:
            continue
        on[i].append(w)
        half[i] = float(w.thickness) / 2.0 if half[i] is None else max(half[i], float(w.thickness) / 2.0)
    half = [default if h is None else h for h in half]
    dirs, norms = [], []
    for i in range(n):
        (px, py), (qx, qy) = pts[i], pts[(i + 1) % n]
        length = math.hypot(qx - px, qy - py) or 1.0
        ux, uy = (qx - px) / length, (qy - py) / length
        dirs.append((ux, uy))
        norms.append((-uy, ux))  # counter-clockwise: the inside is on the left
    inner = []
    for i in range(n):
        j = (i - 1) % n
        a = (pts[j][0] + norms[j][0] * half[j], pts[j][1] + norms[j][1] * half[j])
        b = (pts[i][0] + norms[i][0] * half[i], pts[i][1] + norms[i][1] * half[i])
        inner.append(_cross_lines(a, dirs[j], b, dirs[i]) or b)
    sides = {}
    for i in range(n):
        (ux, uy), (nx, ny) = dirs[i], norms[i]
        p, q = inner[i], inner[(i + 1) % n]
        sides["e%d" % i] = Side("e%d" % i, p[0] * ux + p[1] * uy, q[0] * ux + q[1] * uy,
                                p[0] * nx + p[1] * ny, (ux, uy), (nx, ny), _side_rotation(nx, ny))
    plan = RoomPlan(room, floor.level, cat.kind_of(room.name, room.kind), house.base_z(floor.level),
                    inner, sides)
    for i in range(n):
        side = sides["e%d" % i]
        for w in on[i]:
            (sx, sy), (ex, ey) = w.start, w.end
            wu = ((ex - sx) / w.length, (ey - sy) / w.length)
            for op in floor.openings_for(w.id):
                u0, u1 = op.span(w.length)
                ends = [(sx + wu[0] * u, sy + wu[1] * u) for u in (u0 - DOOR_MARGIN, u1 + DOOR_MARGIN)]
                t0, t1 = sorted(side.along(x, y) for x, y in ends)
                reach = (float(op.width) + DOOR_MARGIN) if op.kind == "door" else WINDOW_DEPTH
                zone = side.zone(t0, t1, reach)
                if op.kind == "door":
                    plan.doors.append((zone, side.name, (t0 + t1) / 2.0))
                else:
                    plan.windows.append((zone, float(op.sill), side.name, (t0 + t1) / 2.0))
    return plan


def plan_room(house, floor, room, walls=None) -> RoomPlan:
    """The inside of a room (between the inner faces of its walls), its sides, door swings,
    window fronts and the stairs it keeps clear of, with no pieces yet."""
    plan = _plan_room(house, floor, room, walls)
    if getattr(house, "stairs", None):
        from ..model import stairs  # (stairs imports this module)

        plan.blocked = stairs.zones(house, floor.level, room.name)
    return plan


def _plan_room(house, floor, room, walls=None) -> RoomPlan:
    walls = walls if walls is not None else floor.walls(base_z=house.base_z(floor.level))
    if getattr(room, "shape", None) is not None:
        return plan_polygon(house, floor, room, walls)
    mine = [(w, _side_of(w, room)) for w in walls if room.name in w.rooms]
    half = {s: float(floor.wall_thickness) / 2.0 for s in SIDES}
    seen = set()
    for w, side in mine:
        if side is None:
            continue
        half[side] = (max(half[side], float(w.thickness) / 2.0) if side in seen
                      else float(w.thickness) / 2.0)
        seen.add(side)
    x0, y0, x1, y1 = room.bounds
    inner = (x0 + half["west"], y0 + half["south"], x1 - half["east"], y1 - half["north"])
    sides = {"south": _side("south", inner[0], inner[2], inner[1]),
             "east": _side("east", inner[1], inner[3], inner[2]),
             "north": _side("north", inner[0], inner[2], inner[3]),
             "west": _side("west", inner[1], inner[3], inner[0])}
    plan = RoomPlan(room, floor.level, cat.kind_of(room.name, room.kind), house.base_z(floor.level),
                    inner, sides)
    for w, side in mine:
        if side is None:
            continue
        s = sides[side]
        lo = min(w.start[0], w.end[0]) if side in ("south", "north") else min(w.start[1], w.end[1])
        inward = 1.0 if side in ("south", "west") else -1.0
        for op in floor.openings_for(w.id):
            u0, u1 = op.span(w.length)
            a, b = lo + u0 - DOOR_MARGIN, lo + u1 + DOOR_MARGIN
            reach = (float(op.width) + DOOR_MARGIN) if op.kind == "door" else WINDOW_DEPTH
            near = {"south": inner[1], "north": inner[3], "west": inner[0], "east": inner[2]}[side]
            far = near + inward * reach
            if side in ("south", "north"):
                rect = (a, min(near, far), b, max(near, far))
            else:
                rect = (min(near, far), a, max(near, far), b)
            if op.kind == "door":
                plan.doors.append((rect, side, (a + b) / 2.0))
            else:
                plan.windows.append((rect, float(op.sill), side, (a + b) / 2.0))
    return plan


# ---------------------------------------------------------------------------
# placing
# ---------------------------------------------------------------------------


def _steps(a: float, b: float) -> List[float]:
    if b < a - EPS:
        return []
    n = int(math.floor((b - a) / STEP + 1e-9))
    out = [a + i * STEP for i in range(n + 1)]
    if b - out[-1] > 1e-6:
        out.append(b)
    return out


def against(plan: RoomPlan, type_: str, sides: Sequence[str], key: Callable[[Side, float], float],
            size=None, parent: str = "", margin: float = 0.0) -> Optional[Piece]:
    """The first place along ``sides`` (in that order; along each side by ``key``) where a piece
    with its back on the wall fits."""
    s = TYPES[type_]
    w, d, h = size or (s.width, s.depth, s.height)
    for name in sides:
        side = plan.sides[name]
        ts = _steps(side.a + w / 2 + margin, side.b - w / 2 - margin)
        for t in sorted(ts, key=lambda t: (round(key(side, t), 6), t)):
            x, y = side.centre(t, d)
            p = plan.piece(type_, x, y, side.rotation, (w, d, h), parent, side=name)
            if plan.problem(p) is None:
                return p
    return None


def free(plan: RoomPlan, type_: str, target: Tuple[float, float], rotations: Sequence[int],
         size=None, parent: str = "", key=None) -> Optional[Piece]:
    """A free-standing piece: the place nearest to ``target`` (or by ``key``) where it fits."""
    s = TYPES[type_]
    w, d, h = size or (s.width, s.depth, s.height)
    x0, y0, x1, y1 = bbox(plan.interior)
    tx, ty = target
    best = None
    for rot in rotations:
        fw, fd = extent(w, d, rot)
        for x in _steps(x0 + fw / 2, x1 - fw / 2)[::2] or [(x0 + x1) / 2]:
            for y in _steps(y0 + fd / 2, y1 - fd / 2)[::2] or [(y0 + y1) / 2]:
                score = key(x, y) if key else math.hypot(x - tx, y - ty)
                if best is not None and (round(score, 6), rotations.index(rot)) >= best[0]:
                    continue
                p = plan.piece(type_, x, y, rot, (w, d, h), parent)
                if plan.problem(p) is None:
                    best = ((round(score, 6), rotations.index(rot)), p)
    return best[1] if best else None


def beside(plan: RoomPlan, type_: str, of: Piece, offsets: Sequence[float], forward: float = 0.0,
           rotation: Optional[int] = None, size=None) -> Optional[Piece]:
    """A piece next to ``of``: along its width by each offset (in order), ``forward`` metres in
    front of its centre; the same rotation unless given."""
    s = TYPES[type_]
    w, d, h = size or (s.width, s.depth, s.height)
    rot = of.rotation if rotation is None else rotation
    for off in offsets:
        dx, dy = turn(off, forward, of.rotation)
        p = plan.piece(type_, of.x + dx, of.y + dy, rot, (w, d, h), of.id)
        if plan.problem(p) is None:
            return p
    return None


def centred(target: Optional[float] = None):
    return lambda side, t: abs(t - (side.mid if target is None else target))


def corner(side: Side, t: float) -> float:
    return min(t - side.a, side.b - t)


def far_from_doors(plan: RoomPlan):
    def key(side: Side, t: float) -> float:
        x, y = side.centre(t, 0.5)
        if not plan.doors:
            return corner(side, t)
        boxes = [bbox(r) for r, _, _ in plan.doors]
        return -min(math.hypot(x - (r[0] + r[2]) / 2, y - (r[1] + r[3]) / 2) for r in boxes)
    return key


def by_doors(plan: RoomPlan, sides: Optional[Iterable[str]] = None, longest: bool = True) -> List[str]:
    """Sides without a door first, then the longer ones."""
    doors = set(plan.door_sides())
    return sorted(plan.names if sides is None else sides,
                  key=lambda s: (s in doors, -plan.sides[s].length if longest else 0, plan.order(s)))


def run(plan: RoomPlan, side_name: str, total: float = 99.0, start: Optional[float] = None) -> float:
    """Counters along a side, in every free stretch (widths 0.4 to 2.4 m); return the length."""
    side = plan.sides[side_name]
    pos, laid = side.a if start is None else start, 0.0
    while pos <= side.b - 0.4 + EPS and laid < total - 0.4 + EPS:
        placed = None
        top = min(2.4, side.b - pos, total - laid)
        for wd in reversed(_steps(0.4, top)):
            x, y = side.centre(pos + wd / 2, 0.6)
            p = plan.piece("counter", x, y, side.rotation, (wd, 0.6, 0.9), side=side_name)
            if plan.problem(p) is None:
                placed = p
                break
        if placed is None:
            pos += STEP
            continue
        plan.add(placed)
        pos += placed.width
        laid += placed.width
    return laid


# ---------------------------------------------------------------------------
# the rules of each kind of room
# ---------------------------------------------------------------------------


def _want(plan: RoomPlan, piece: Optional[Piece], what: str) -> Optional[Piece]:
    if piece is None:
        plan.missing.append(what)
        return None
    return plan.add(piece)


def bedroom(plan: RoomPlan) -> None:
    doors = plan.door_sides()
    facing = plan.opposite(doors[0]) if doors else None
    sides = sorted(plan.names, key=lambda s: (s in doors, s != facing, -plan.sides[s].length, plan.order(s)))
    bed = against(plan, "bed", sides, centred()) if min(plan.width, plan.depth) >= 2.6 else None
    bed = bed or against(plan, "bed_single", sides, centred()) or \
        against(plan, "bed_single", sides, corner)
    if _want(plan, bed, "bed"):
        for off in (-1, 1):
            plan.add(beside(plan, "nightstand", bed, [off * (bed.width / 2 + 0.25)],
                            forward=0.2 - bed.depth / 2))
    bed_side = bed.side if bed else None
    others = by_doors(plan, [s for s in plan.names if s != bed_side]) + ([bed_side] if bed_side else [])
    plan.add(against(plan, "wardrobe", others, corner))
    if plan.area >= 11:
        windows = sorted({s for _, _, s, _ in plan.windows}, key=lambda s: -plan.window_width(s))
        desk = None
        for s in windows:
            centre = max((c for _, _, side, c in plan.windows if side == s), key=lambda c: c)
            desk = desk or against(plan, "desk", [s], centred(centre))
        plan.add(desk or against(plan, "desk", by_doors(plan), corner))


def kitchen(plan: RoomPlan) -> None:
    windows = sorted({s for _, _, s, _ in plan.windows},
                     key=lambda s: (-plan.window_width(s), plan.order(s)))
    sink = None
    for s in windows:
        for _, _, side, c in plan.windows:
            if side == s and sink is None:
                sink = against(plan, "sink", [s], centred(c))
    sink = sink or against(plan, "sink", by_doors(plan), centred())
    main = None
    if _want(plan, sink, "sink"):
        main = sink.side
        t = plan.sides[main].along(sink.x, sink.y)
        plan.add(against(plan, "stove", [main], lambda side, u: abs(abs(u - t) - 1.1))) or \
            _want(plan, against(plan, "stove", by_doors(plan), corner), "stove")
    else:
        _want(plan, against(plan, "stove", by_doors(plan), centred()), "stove")
    main = main or by_doors(plan)[0]
    adjacent = [s for s in plan.names if s not in (main, plan.opposite(main))]
    _want(plan, against(plan, "fridge", [main] + by_doors(plan, adjacent) + [plan.opposite(main)], corner),
          "fridge")
    run(plan, main)
    if min(plan.width, plan.depth) >= 2.4 and plan.area >= 8:
        for s in by_doors(plan, adjacent):
            if run(plan, s, total=2.4) > 0:
                break
    if min(plan.width, plan.depth) >= 3.4 and plan.area >= 12:
        turned = plan.sides[main].rotation
        island = free(plan, "island", plan.centre, [turned, cat.rotation(turned + 90)])
        if plan.add(island):
            return
    if plan.area >= 8:
        plan.add(free(plan, "dining_table", plan.centre, [0, 90], size=(1.2, 1.9, 0.75)))


def dining(plan: RoomPlan) -> None:
    long_x = plan.width >= plan.depth
    length = 1.8 if max(plan.width, plan.depth) >= 3.6 else 1.2
    table = free(plan, "dining_table", plan.centre, [0, 90] if long_x else [90, 0], size=(length, 2.0, 0.75)) \
        or free(plan, "dining_table", plan.centre, [0, 90], size=(1.0, 1.9, 0.75))
    _want(plan, table, "dining_table")
    plan.add(against(plan, "sideboard", by_doors(plan), centred()))
    plan.add(free(plan, "plant", plan.centre, [0], key=lambda x, y: -math.hypot(x - plan.centre[0],
                                                                               y - plan.centre[1])))


def living(plan: RoomPlan) -> None:
    windows = sorted({s for _, _, s, _ in plan.windows}, key=lambda s: (-plan.window_width(s), plan.order(s)))
    view = windows[0] if windows else None
    doors = plan.door_sides()
    back = plan.opposite(view) if view else None
    order = ([back] if back else []) + sorted(
        [s for s in plan.names if s != back],
        key=lambda s: (s in doors, s == view, -plan.sides[s].length, plan.order(s)))
    sofa = against(plan, "sofa", order, centred()) or against(plan, "sofa", order, corner) or \
        against(plan, "sofa", order, centred(), size=(1.5, 0.85, 0.8))
    if _want(plan, sofa, "sofa"):
        table = beside(plan, "coffee_table", sofa, [0.0], forward=sofa.depth / 2 + 0.45 + 0.275)
        if plan.add(table):
            for sign in (1, -1):
                arm = beside(plan, "armchair", table, [sign * (table.width / 2 + 0.3 + 0.425)],
                             rotation=cat.rotation(sofa.rotation + (90 if sign > 0 else 270)))
                if plan.add(arm):
                    break
        facing = plan.opposite(sofa.side)
        t = plan.sides[facing].along(sofa.x, sofa.y)
        plan.add(against(plan, "tv_unit", [facing], centred(t)))
    plan.add(against(plan, "bookshelf", by_doors(plan), corner))
    if plan.area >= 30:
        sx, sy = (sofa.x, sofa.y) if sofa else plan.centre
        plan.add(free(plan, "dining_table", plan.centre, [0, 90], size=(1.6, 2.0, 0.75),
                      key=lambda x, y: -math.hypot(x - sx, y - sy)))
        plan.add(against(plan, "sideboard", by_doors(plan), far_from_doors(plan)))
    plan.add(_plant(plan))


def _corners_in(plan: RoomPlan, off: float) -> List[Point]:
    """Points ``off`` from both walls of each corner (a rectangle: SW, NE, SE, NW)."""
    if not plan.polygon:
        x0, y0, x1, y1 = plan.interior
        return [(x0 + off, y0 + off), (x1 - off, y1 - off), (x1 - off, y0 + off), (x0 + off, y1 - off)]
    out = []
    names = plan.names
    for i, (x, y) in enumerate(plan.interior):
        a, b = plan.sides[names[i - 1]].n, plan.sides[names[i]].n
        p = _cross_lines((x + a[0] * off, y + a[1] * off), plan.sides[names[i - 1]].u,
                         (x + b[0] * off, y + b[1] * off), plan.sides[names[i]].u)
        if p is not None:
            out.append(p)
    return out


def _plant(plan: RoomPlan) -> Optional[Piece]:
    for cx, cy in _corners_in(plan, 0.3):
        p = plan.piece("plant", cx, cy, 0)
        if plan.problem(p) is None:
            return p
    return None


def bathroom(plan: RoomPlan) -> None:
    doors = plan.door_sides()
    facing = plan.opposite(doors[0]) if doors else None
    sides = sorted(plan.names, key=lambda s: (s in doors, s != facing, -plan.sides[s].length, plan.order(s)))
    wet = None
    if min(plan.width, plan.depth) >= 1.65 and max(plan.width, plan.depth) >= 2.2:
        wet = against(plan, "bathtub", sides, corner)
    wet = wet or against(plan, "shower", sides, corner)
    _want(plan, wet, "shower")
    _want(plan, against(plan, "toilet", by_doors(plan), corner, margin=0.15), "toilet")
    _want(plan, against(plan, "washbasin", by_doors(plan), centred(), margin=0.05), "washbasin")


def hall(plan: RoomPlan) -> None:
    plan.add(against(plan, "coat_rack", by_doors(plan), corner))
    plan.add(against(plan, "bench", by_doors(plan), centred()) or
             against(plan, "bench", by_doors(plan), centred(), size=(0.8, 0.35, 0.45)))
    plan.add(_plant(plan))


def garage(plan: RoomPlan) -> None:
    rot = [0, 180] if plan.depth >= plan.width else [90, 270]
    _want(plan, free(plan, "car", plan.centre, rot), "car")
    plan.add(against(plan, "workbench", by_doors(plan), centred()))
    plan.add(against(plan, "shelf", by_doors(plan), corner))


def office(plan: RoomPlan) -> None:
    desk = None
    def size(zone) -> float:
        x0, y0, x1, y1 = bbox(zone)
        return x1 - x0 + y1 - y0
    for _, _, side, c in sorted(plan.windows, key=lambda w: (-size(w[0]), plan.order(w[2]))):
        desk = desk or against(plan, "desk", [side], centred(c))
    _want(plan, desk or against(plan, "desk", by_doors(plan), centred()), "desk")
    plan.add(against(plan, "bookshelf", by_doors(plan), corner))
    plan.add(against(plan, "armchair", by_doors(plan), corner))


def storage(plan: RoomPlan) -> None:
    for s in by_doors(plan):
        for _ in range(3):
            if len(plan.pieces) >= 6 or not plan.add(against(plan, "shelf", [s], corner)):
                break
    if not plan.pieces:
        _want(plan, against(plan, "shelf", by_doors(plan), corner, size=(0.6, 0.35, 1.8)), "shelf")


def porch(plan: RoomPlan) -> None:
    plan.add(against(plan, "bench", by_doors(plan), centred()))
    plan.add(_plant(plan))
    plan.add(_plant(plan))


_RULES: Dict[str, Callable[[RoomPlan], None]] = {
    "living": living, "kitchen": kitchen, "dining": dining, "bedroom": bedroom,
    "bathroom": bathroom, "hall": hall, "garage": garage, "office": office, "storage": storage,
    "porch": porch, "other": lambda plan: None,
}


def auto(plan: RoomPlan) -> RoomPlan:
    """The automatic layout of the plan's kind (the plan has no pieces yet)."""
    plan.auto = True
    if plan.width > 0.5 and plan.depth > 0.5:
        _RULES.get(plan.kind, lambda p: None)(plan)
    return plan


def explicit(plan: RoomPlan) -> RoomPlan:
    """The pieces of the room's own list, where they are."""
    plan.auto = False
    room = plan.room
    for f in room.furniture or []:
        w, d, h = f.size()
        plan.pieces.append(Piece(room.name, plan.level, f.id, f.type, _r(float(room.x) + float(f.x)),
                                 _r(float(room.y) + float(f.y)), cat.rotation(f.rotation), w, d, h,
                                 plan.base, False, f.parent or ""))
    return plan


# ---------------------------------------------------------------------------
# groups: a piece and the pieces that go with it (web/builder/furniture.js has the same)
# ---------------------------------------------------------------------------


def group(pieces: Sequence[Piece], piece_id: str) -> List[Piece]:
    """The piece ``piece_id`` of ``pieces`` (the pieces of one room) and the pieces that go with
    it: those whose parent is it, and theirs. The piece first, then the others in the order of
    ``pieces``. A loop of parents (a hand-edited JSON) ends where it comes back."""
    head = next((p for p in pieces if p.id == piece_id), None)
    if head is None:
        return []
    ids, todo = {head.id}, [head.id]
    while todo:
        parent = todo.pop()
        for p in pieces:
            if p.parent and p.parent == parent and p.id not in ids:
                ids.add(p.id)
                todo.append(p.id)
    return [head] + [p for p in pieces if p.id in ids and p.id != head.id]


def moved_group(pieces: Sequence[Piece], piece: Piece, x: float, y: float, rotation) -> List[Piece]:
    """The group of ``piece`` moved together: ``piece`` to (x, y) turned to ``rotation``; the
    others keep their place and angle relative to it (turned around its new centre by the turn
    of ``piece``). New Pieces (placed by hand), the moved piece first."""
    rotation = cat.rotation(rotation)
    by = cat.rotation(rotation - piece.rotation)
    out = []
    for q in group(pieces, piece.id):
        if q.id == piece.id:
            nx, ny, nr = x, y, rotation
        else:
            ox, oy = turn(q.x - piece.x, q.y - piece.y, by)
            nx, ny, nr = x + ox, y + oy, cat.rotation(q.rotation + by)
        out.append(replace(q, x=_r(nx), y=_r(ny), rotation=nr, auto=False))
    return out


def group_problem(plan: RoomPlan, moved: Sequence[Piece]) -> Optional[str]:
    """Why a group moved together (``moved_group``) does not fit (None: it fits): every piece
    of it must fit where it goes; the pieces of the group are not in each other's way (they
    keep their places among themselves). All or nothing: the first problem."""
    ids = [p.id for p in moved]
    for i, p in enumerate(moved):
        why = plan.problem(p, skip=ids)
        if why:
            return why if i == 0 else "its %s: %s" % (cat.name(p.type), why)
    return None


def stays_with(parent: Piece, child: Piece) -> bool:
    """Is ``child`` (moved on its own) still near enough to ``parent`` to stay in its group:
    its footprint within GROUP_REACH of the parent's."""
    a = GROUP_REACH
    zone = local_rect(parent.x, parent.y, parent.rotation, -parent.width / 2 - a, -parent.depth / 2 - a,
                      parent.width / 2 + a, parent.depth / 2 + a)
    return overlap(child.footprint(), zone)


# ---------------------------------------------------------------------------
# the whole house
# ---------------------------------------------------------------------------


@dataclass
class Interior:
    plans: List[RoomPlan] = field(default_factory=list)

    def pieces(self) -> List[Piece]:
        return [p for plan in self.plans for p in plan.pieces]

    def plan(self, room: str, level: Optional[int] = None) -> Optional[RoomPlan]:
        for p in self.plans:
            if p.name == room and (level is None or p.level == level):
                return p
        return None

    def missing(self) -> List[Tuple[str, str]]:
        return [(plan.name, t) for plan in self.plans for t in plan.missing]

    def to_dict(self) -> Dict:
        return {"rooms": [p.to_dict() for p in self.plans],
                "pieces": sum(len(p.pieces) for p in self.plans),
                "missing": [{"room": r, "type": t} for r, t in self.missing()]}


def room_plan(house, floor, room, walls=None) -> RoomPlan:
    """The plan of one room with its pieces (automatic, or its own list)."""
    plan = plan_room(house, floor, room, walls)
    return explicit(plan) if room.furniture is not None else auto(plan)


def furnish(house) -> Interior:
    """Every piece of furniture of the house (none when it is not ``furnished``)."""
    out = Interior()
    if not getattr(house, "furnished", False):
        return out
    for floor in sorted(house.floors, key=lambda f: f.level):
        walls = floor.walls(base_z=house.base_z(floor.level))
        for room in floor.rooms:
            out.plans.append(room_plan(house, floor, room, walls))
    return out
