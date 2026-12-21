"""The parametric house model.

IMPORTANT: this module must never import ``bpy``. It is the single source of
truth for "what the house is"; the Blender generator is only a renderer of
this data. That is what makes the house regenerable (README section 3) and
unit-testable outside Blender.

Coordinate system
-----------------
* ``x`` grows east, ``y`` grows north, ``z`` grows up (Blender convention).
* The house footprint lives in ``[0, width] x [0, depth]``.
* Rooms are axis-aligned rectangles placed on that footprint. This is the
  simplest reading of README section 10 ("habitaciones rectangulares") and is
  what Milestone 1 implements.

Walls are NOT authored by the user: they are *derived* from the rooms
(see :meth:`Floor.walls`). Openings (doors / windows) reference a wall by id
plus a normalised position in ``[0, 1]`` so they survive a wall resize
(README section 11).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import construction as _construction
from . import geom2d as _geom
from . import stairs as _stairs
from .stairs import Stair
from . import terrace as _terrace
from .terrace import Terrace
from ..interior import catalogue as _catalogue
from .construction import Construction, Site

EPS = 1e-6
#: Coordinates are snapped to this many decimals before being used as dict
#: keys, so that 3.0000000001 and 2.9999999999 are the same wall line.
_ROUND = 5

SCHEMA_VERSION = 1
#: Most trees in a garden (edits.MAX_TREES).
MAX_TREES = 60


class ValidationError(ValueError):
    """Raised when a house model is geometrically or semantically invalid."""


def _round(value: float) -> float:
    return round(float(value), _ROUND)


def _require_positive(value: float, label: str) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValidationError(f"{label} must be a finite number, got {value!r}")
    if value <= 0:
        raise ValidationError(f"{label} must be > 0, got {value}")
    return value


# ---------------------------------------------------------------------------
# Openings
# ---------------------------------------------------------------------------


@dataclass
class Opening:
    """Base class for doors and windows.

    ``position`` is normalised along the wall (0 = start, 1 = end), so moving
    or resizing the wall keeps the opening proportionally in place.
    ``sill`` is the height of the bottom edge above the floor.
    """

    wall: str
    position: float = 0.5
    width: float = 1.0
    height: float = 1.2
    sill: float = 0.9

    kind: str = field(default="opening", init=False, repr=False)

    def validate(self) -> None:
        if not isinstance(self.wall, str) or not self.wall:
            raise ValidationError(f"{self.kind}: 'wall' must be a non-empty wall id")
        _require_positive(self.width, f"{self.kind} '{self.wall}' width")
        _require_positive(self.height, f"{self.kind} '{self.wall}' height")
        if not (0.0 <= float(self.position) <= 1.0):
            raise ValidationError(
                f"{self.kind} on wall '{self.wall}': position must be in [0, 1], "
                f"got {self.position}"
            )
        if float(self.sill) < -EPS:
            raise ValidationError(
                f"{self.kind} on wall '{self.wall}': sill must be >= 0, got {self.sill}"
            )

    # -- geometry helpers ---------------------------------------------------
    def span(self, wall_length: float) -> Tuple[float, float]:
        """Return ``(u_min, u_max)`` of the opening along the wall, in metres."""
        centre = float(self.position) * wall_length
        half = float(self.width) / 2.0
        return centre - half, centre + half

    def z_span(self) -> Tuple[float, float]:
        return float(self.sill), float(self.sill) + float(self.height)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.kind,
            "wall": self.wall,
            "position": _round(self.position),
            "width": _round(self.width),
            "height": _round(self.height),
            "sill": _round(self.sill),
        }


@dataclass
class Window(Opening):
    width: float = 1.4
    height: float = 1.2
    sill: float = 0.9
    kind: str = field(default="window", init=False, repr=False)


@dataclass
class Door(Opening):
    width: float = 0.9
    height: float = 2.1
    #: Doors always start at floor level; the field is kept so that Door and
    #: Window share one code path in the generator.
    sill: float = 0.0
    kind: str = field(default="door", init=False, repr=False)

    def validate(self) -> None:
        super().validate()
        if abs(float(self.sill)) > EPS:
            raise ValidationError(
                f"door on wall '{self.wall}': doors must sit on the floor (sill=0), "
                f"got {self.sill}"
            )


# ---------------------------------------------------------------------------
# Wall (derived, never authored directly)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Wall:
    """A single straight wall segment.

    Instances are produced by :meth:`Floor.walls`; they are a *view* over the
    room layout, not user data, and therefore are never serialised.
    """

    id: str
    start: Tuple[float, float]
    end: Tuple[float, float]
    height: float
    thickness: float
    level: int = 0
    base_z: float = 0.0
    #: Names of the rooms that own this wall. 2 owners => interior wall shared
    #: by two rooms (deduplicated), 1 owner => exterior wall.
    rooms: Tuple[str, ...] = ()

    @property
    def exterior(self) -> bool:
        return len(self.rooms) < 2

    @property
    def length(self) -> float:
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        return math.hypot(dx, dy)

    @property
    def angle(self) -> float:
        """Rotation around Z, in radians, of the wall's local +X axis."""
        return math.atan2(self.end[1] - self.start[1], self.end[0] - self.start[0])

    @property
    def centre(self) -> Tuple[float, float]:
        return (
            (self.start[0] + self.end[0]) / 2.0,
            (self.start[1] + self.end[1]) / 2.0,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "start": [_round(self.start[0]), _round(self.start[1])],
            "end": [_round(self.end[0]), _round(self.end[1])],
            "height": _round(self.height),
            "thickness": _round(self.thickness),
            "level": self.level,
            "exterior": self.exterior,
            "rooms": list(self.rooms),
        }


# ---------------------------------------------------------------------------
# Furniture (the interior layer: blender/interior/)
# ---------------------------------------------------------------------------


def _rotation_of(value):
    try:
        return _catalogue.rotation(value)
    except (TypeError, ValueError):
        raise ValidationError(f"furniture rotation must be a number of degrees, got {value!r}") from None


@dataclass
class Furniture:
    """A piece of furniture placed by hand (or kept after an edit) in a room.

    ``x``, ``y`` is the centre of its footprint in the room's own coordinates (from the room's
    south-west corner ``(room.x, room.y)``; the corner of the box of a polygon room), ``rotation``
    how far it is turned counter-clockwise in degrees (0: its front faces north; 90, 180, 270
    against the walls of a rectangle, any angle against an angled wall), ``width`` / ``depth`` / ``height`` override the
    default size of its type (blender/interior/catalogue.py).
    """

    type: str
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0
    id: str = ""
    width: Optional[float] = None
    depth: Optional[float] = None
    height: Optional[float] = None
    #: The id of the piece it goes with (a nightstand: its bed): they may share free space.
    parent: Optional[str] = None

    def validate(self, room: str) -> None:
        if self.type not in _catalogue.TYPES:
            raise ValidationError(f"room '{room}': unknown furniture type {self.type!r} "
                                  f"(types: {', '.join(sorted(_catalogue.TYPES))})")
        if not isinstance(self.id, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", self.id):
            raise ValidationError(f"room '{room}': furniture id {self.id!r} must be a-z, 0-9 or _")
        for label, value in (("x", self.x), ("y", self.y)):
            if not math.isfinite(float(value)):
                raise ValidationError(f"room '{room}': {self.id} {label} must be finite")
        try:
            ok = _catalogue.rotation(self.rotation) == self.rotation
        except (TypeError, ValueError):
            ok = False
        if not ok:
            raise ValidationError(f"room '{room}': {self.id} rotation must be degrees in [0, 360), "
                                  f"got {self.rotation}")
        for label in ("width", "depth", "height"):
            value = getattr(self, label)
            if value is not None and not (_catalogue.MIN_SIZE <= float(value) <= _catalogue.MAX_SIZE):
                raise ValidationError(f"room '{room}': {self.id} {label} must be "
                                      f"{_catalogue.MIN_SIZE} to {_catalogue.MAX_SIZE} m, got {value}")

    def size(self) -> Tuple[float, float, float]:
        """(width, depth, height): its own or the default of its type."""
        spec = _catalogue.TYPES.get(self.type) or _catalogue.Spec(0.5, 0.5, 0.5)
        return (float(self.width if self.width is not None else spec.width),
                float(self.depth if self.depth is not None else spec.depth),
                float(self.height if self.height is not None else spec.height))

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"id": self.id, "type": self.type, "x": _round(self.x),
                                "y": _round(self.y),
                                "rotation": _catalogue.rotation(self.rotation)}
        for label in ("width", "depth", "height"):
            if getattr(self, label) is not None:
                data[label] = _round(getattr(self, label))
        if self.parent:
            data["parent"] = self.parent
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Furniture":
        return cls(type=str(data.get("type", "")), x=float(data.get("x", 0.0)),
                   y=float(data.get("y", 0.0)),
                   rotation=_rotation_of(data.get("rotation", 0)),
                   id=str(data.get("id") or data.get("type", "")),
                   width=None if data.get("width") is None else float(data["width"]),
                   depth=None if data.get("depth") is None else float(data["depth"]),
                   height=None if data.get("height") is None else float(data["height"]),
                   parent=data.get("parent") or None)


# ---------------------------------------------------------------------------
# Room
# ---------------------------------------------------------------------------


@dataclass
class Room:
    """A room on a floor: an axis-aligned rectangle, or a polygon (docs/FREE_FORM.md).

    ``x, y, width, depth`` are the rectangle, or the bounding box of the polygon. A polygon
    room keeps its corners relative to ``(x, y)`` (``shape``), so moving the room (``x``, ``y``)
    moves the polygon; :meth:`set_polygon` sets it from absolute corners and :attr:`points`
    gives them back. The JSON has absolute ``points``.

    ``kind`` (living, kitchen, bedroom... blender/interior/catalogue.py) chooses its automatic
    furniture; None = from its name. ``furniture`` None = the automatic layout of its kind
    (when the house is ``furnished``), a list = the pieces placed or moved by hand ([] = empty);
    their ``x, y`` are relative to ``(x, y)`` too (the box corner of a polygon room).
    """

    name: str
    x: float = 0.0
    y: float = 0.0
    width: float = 4.0
    depth: float = 3.0
    #: Corners relative to (x, y), counter-clockwise; None = the rectangle.
    shape: Optional[List[Tuple[float, float]]] = None
    kind: Optional[str] = None
    furniture: Optional[List[Furniture]] = None

    #: Shortest edge of a polygon room, and its smallest area.
    MIN_EDGE = 0.3
    MIN_AREA = 2.0

    # -- polygon -------------------------------------------------------------
    @property
    def is_polygon(self) -> bool:
        return self.shape is not None

    @property
    def points(self) -> List[Tuple[float, float]]:
        """The corners, absolute, counter-clockwise (4 for a rectangle, from the south-west)."""
        x, y = float(self.x), float(self.y)
        if self.shape is None:
            return _geom.rectangle(x, y, x + float(self.width), y + float(self.depth))
        return [(x + px, y + py) for px, py in self.shape]

    def set_polygon(self, points: Sequence[Sequence[float]]) -> "Room":
        """Make the room this polygon (absolute corners, any winding); a polygon that is an
        axis-aligned rectangle becomes a plain rectangle."""
        pts = _geom.simplify(_geom.ccw(points))
        if len(pts) < 3:
            raise ValidationError(f"room '{self.name}': a polygon needs 3 or more distinct corners")
        x0, y0, x1, y1 = _geom.bounds(pts)
        # the furniture of its own list stays where it is in the world (its x, y are relative)
        dx, dy = float(self.x) - x0, float(self.y) - y0
        for piece in self.furniture or [] if abs(dx) > 1e-9 or abs(dy) > 1e-9 else []:
            piece.x, piece.y = round(float(piece.x) + dx, 6), round(float(piece.y) + dy, 6)
        self.x, self.y, self.width, self.depth = x0, y0, x1 - x0, y1 - y0
        if _geom.is_rectangle(pts):
            self.shape = None
        else:
            # start from the south-west-most corner, so the edge indices are stable
            start = min(range(len(pts)), key=lambda i: (round(pts[i][1], 6), round(pts[i][0], 6)))
            pts = pts[start:] + pts[:start]
            self.shape = [(px - x0, py - y0) for px, py in pts]
        return self

    def scale(self, fx: float, fy: float) -> None:
        """Scale the room from the house origin (House.resize)."""
        self.x, self.y = float(self.x) * fx, float(self.y) * fy
        self.width, self.depth = float(self.width) * fx, float(self.depth) * fy
        if self.shape is not None:
            self.shape = [(px * fx, py * fy) for px, py in self.shape]

    def validate(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValidationError("room name must be a non-empty string")
        _require_positive(self.width, f"room '{self.name}' width")
        _require_positive(self.depth, f"room '{self.name}' depth")
        for label, value in (("x", self.x), ("y", self.y)):
            if not math.isfinite(float(value)):
                raise ValidationError(f"room '{self.name}' {label} must be finite")
        if self.shape is not None:
            pts = self.points
            if len(pts) < 3 or any(not all(math.isfinite(v) for v in p) for p in pts):
                raise ValidationError(f"room '{self.name}': a polygon needs 3 or more finite corners")
            if _geom.self_intersects(pts):
                raise ValidationError(f"room '{self.name}': its edges cross")
            if _geom.area(pts) <= 0:
                raise ValidationError(f"room '{self.name}': its corners must go counter-clockwise")
            if _geom.area(pts) < self.MIN_AREA - EPS:
                raise ValidationError(f"room '{self.name}' is {_geom.area(pts):.2f} m2 (at least {self.MIN_AREA} m2)")
            for i in range(len(pts)):
                if math.dist(pts[i], pts[(i + 1) % len(pts)]) < self.MIN_EDGE - EPS:
                    raise ValidationError(f"room '{self.name}': edge {i} is shorter than {self.MIN_EDGE} m")
            if _geom.self_intersects(pts):
                raise ValidationError(f"room '{self.name}': its edges cross")
            x0, y0, x1, y1 = _geom.bounds(pts)
            if abs(x0 - float(self.x)) > 1e-6 or abs(y0 - float(self.y)) > 1e-6 \
                    or abs(x1 - x0 - float(self.width)) > 1e-6 or abs(y1 - y0 - float(self.depth)) > 1e-6:
                raise ValidationError(f"room '{self.name}': x, y, width, depth must be the box of its points")
        if self.kind is not None and self.kind not in _catalogue.KINDS:
            raise ValidationError(f"room '{self.name}': kind must be one of "
                                  f"{', '.join(_catalogue.KINDS)}, got {self.kind!r}")
        if self.furniture is not None:
            if len(self.furniture) > _catalogue.MAX_PIECES:
                raise ValidationError(f"room '{self.name}' has more than "
                                      f"{_catalogue.MAX_PIECES} pieces of furniture")
            ids = set()
            for piece in self.furniture:
                piece.validate(self.name)
                if piece.id in ids:
                    raise ValidationError(f"room '{self.name}': duplicate furniture id '{piece.id}'")
                ids.add(piece.id)
                if not self.contains(float(self.x) + float(piece.x), float(self.y) + float(piece.y), EPS):
                    raise ValidationError(f"room '{self.name}': {piece.id} at ({piece.x}, {piece.y}) "
                                          f"is outside the room")

    @property
    def area(self) -> float:
        if self.shape is not None:
            return _geom.area(self.points)
        return float(self.width) * float(self.depth)

    @property
    def bounds(self) -> Tuple[float, float, float, float]:
        """``(x_min, y_min, x_max, y_max)``."""
        return (
            float(self.x),
            float(self.y),
            float(self.x) + float(self.width),
            float(self.y) + float(self.depth),
        )

    @property
    def centre(self) -> Tuple[float, float]:
        """The centre of the room (the centroid of a polygon: inside it when it is convex)."""
        if self.shape is not None:
            return _geom.centroid(self.points)
        x0, y0, x1, y1 = self.bounds
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        """Is the point inside the room (grown by ``margin``)?"""
        if self.shape is not None:
            return _geom.contains(self.points, (x, y), margin)
        x0, y0, x1, y1 = self.bounds
        return x0 - margin < x < x1 + margin and y0 - margin < y < y1 + margin

    def overlaps(self, other: "Room") -> bool:
        ax0, ay0, ax1, ay1 = self.bounds
        bx0, by0, bx1, by1 = other.bounds
        boxes = min(ax1, bx1) - max(ax0, bx0) > EPS and min(ay1, by1) - max(ay0, by0) > EPS
        if not boxes or (self.shape is None and other.shape is None):
            return boxes
        return _geom.overlap_area(self.points, other.points) > 1e-4

    # -- edges --------------------------------------------------------------
    def edges(self) -> List[Tuple[str, str, float, float, float]]:
        """Return the 4 edges of a rectangle as ``(side, orientation, fixed, a, b)``.

        ``orientation`` is ``"H"`` (runs along x, fixed y) or ``"V"``
        (runs along y, fixed x). (Rectangles only: see :meth:`segments`.)
        """
        x0, y0, x1, y1 = self.bounds
        return [
            ("south", "H", y0, x0, x1),
            ("north", "H", y1, x0, x1),
            ("west", "V", x0, y0, y1),
            ("east", "V", x1, y0, y1),
        ]

    def segments(self) -> List[Tuple[str, Tuple[float, float], Tuple[float, float]]]:
        """Every edge as ``(side, start, end)``: a rectangle's 4 sides by compass name; a
        polygon's edges in order, an axis-aligned one by the compass side it is (its room is
        on its left), an angled one ``e<i>`` (its index in :attr:`points`)."""
        if self.shape is None:
            out = []
            for side, orient, fixed, a, b in self.edges():
                out.append((side, (a, fixed), (b, fixed)) if orient == "H" else (side, (fixed, a), (fixed, b)))
            return out
        pts = self.points
        out = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            if abs(dy) <= 1e-9:
                side = "south" if dx > 0 else "north"
            elif abs(dx) <= 1e-9:
                side = "east" if dy > 0 else "west"
            else:
                side = f"e{i}"
            out.append((side, a, b))
        return out

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "name": self.name,
            "x": _round(self.x),
            "y": _round(self.y),
            "width": _round(self.width),
            "depth": _round(self.depth),
        }
        if self.shape is not None:
            data["points"] = [[_round(px), _round(py)] for px, py in self.points]
        if self.kind is not None:
            data["kind"] = self.kind
        if self.furniture is not None:
            data["furniture"] = [piece.to_dict() for piece in self.furniture]
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Room":
        furniture = data.get("furniture")
        room = cls(
            name=data["name"],
            x=float(data.get("x", 0.0)),
            y=float(data.get("y", 0.0)),
            width=float(data.get("width", 4.0)),
            depth=float(data.get("depth", 3.0)),
            kind=data.get("kind"),
            furniture=None if furniture is None else [Furniture.from_dict(item) for item in furniture],
        )
        if data.get("points") is not None:
            try:
                room.set_polygon([(float(p[0]), float(p[1])) for p in data["points"]])
            except (TypeError, ValueError, IndexError) as error:
                raise ValidationError(f"room '{room.name}': bad points ({error})") from None
        return room


def _line_key(p, q):
    """The line of the edge p -> q and the edge's interval on it: ``(key, a, b)``, ``a < b``."""
    (px, py), (qx, qy) = p, q
    if math.hypot(qx - px, qy - py) <= EPS:
        return None, 0.0, 0.0
    if abs(qy - py) <= 1e-9:
        return ("H", _round(py)), min(px, qx), max(px, qx)
    if abs(qx - px) <= 1e-9:
        return ("V", _round(px)), min(py, qy), max(py, qy)
    theta = math.atan2(qy - py, qx - px) % math.pi
    theta = round(theta, 6) % round(math.pi, 6)
    dx, dy = math.cos(theta), math.sin(theta)
    offset = -dy * px + dx * py  # n . p with n = (-dy, dx)
    a, b = dx * px + dy * py, dx * qx + dy * qy
    return ("A", theta, _round(offset)), min(a, b), max(a, b)


def _edge_frame(p, q):
    """Origin (the foot of the normal from (0, 0)) and unit direction (angle in [0, pi)) of the
    line through p and q."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = math.hypot(dx, dy)
    dx, dy = dx / length, dy / length
    if dy < 0 or (abs(dy) <= 1e-12 and dx < 0):
        dx, dy = -dx, -dy
    along = p[0] * dx + p[1] * dy
    return (p[0] - along * dx, p[1] - along * dy), (dx, dy)


def _near(points, p, eps: float = 1e-4):
    """``p``, or the corner of a room it is (rounding of the interval ends)."""
    best = min(points, key=lambda c: math.dist(c, p))
    return best if math.dist(best, p) <= eps else p


# ---------------------------------------------------------------------------
# Floor
# ---------------------------------------------------------------------------


@dataclass
class Floor:
    """One storey: a set of rooms plus the openings cut into its walls."""

    level: int = 0
    height: float = 2.8
    wall_thickness: float = 0.25
    rooms: List[Room] = field(default_factory=list)
    doors: List[Door] = field(default_factory=list)
    windows: List[Window] = field(default_factory=list)
    #: Thickness of the interior walls (shared by two rooms); None = ``wall_thickness``.
    #: A house with a construction sets it from its interior wall assembly.
    interior_wall_thickness: Optional[float] = None

    def thickness_of(self, owners: int) -> float:
        """Thickness of a wall with that many owner rooms (2 = interior)."""
        if owners >= 2 and self.interior_wall_thickness is not None:
            return float(self.interior_wall_thickness)
        return float(self.wall_thickness)

    # -- basic validation ---------------------------------------------------
    def validate(self) -> None:
        _require_positive(self.height, f"floor {self.level} height")
        _require_positive(self.wall_thickness, f"floor {self.level} wall_thickness")
        if self.interior_wall_thickness is not None:
            _require_positive(self.interior_wall_thickness, f"floor {self.level} interior_wall_thickness")
        if not self.rooms:
            raise ValidationError(f"floor {self.level} has no rooms")

        seen: set = set()
        for room in self.rooms:
            room.validate()
            if room.name in seen:
                raise ValidationError(
                    f"floor {self.level}: duplicate room name '{room.name}'"
                )
            seen.add(room.name)
            smallest = min(float(room.width), float(room.depth))
            if smallest <= float(self.wall_thickness) * 2:
                raise ValidationError(
                    f"room '{room.name}' ({room.width} x {room.depth}) is too small "
                    f"for wall thickness {self.wall_thickness}"
                )

        for i, a in enumerate(self.rooms):
            for b in self.rooms[i + 1 :]:
                if a.overlaps(b):
                    raise ValidationError(
                        f"floor {self.level}: rooms '{a.name}' and '{b.name}' overlap"
                    )

    @property
    def openings(self) -> List[Opening]:
        return [*self.doors, *self.windows]

    @property
    def area(self) -> float:
        return sum(room.area for room in self.rooms)

    def bounds(self) -> Tuple[float, float, float, float]:
        if not self.rooms:
            return (0.0, 0.0, 0.0, 0.0)
        xs0, ys0, xs1, ys1 = zip(*(room.bounds for room in self.rooms))
        return (min(xs0), min(ys0), max(xs1), max(ys1))

    def room(self, name: str) -> Room:
        for room in self.rooms:
            if room.name == name:
                return room
        raise KeyError(f"no room named '{name}' on floor {self.level}")

    # -- wall derivation ----------------------------------------------------
    def walls(self, base_z: float = 0.0) -> List[Wall]:
        """Derive the wall segments of this floor from its rooms.

        Algorithm (README section 10, "conexiones con otras habitaciones"):

        1. Every room contributes its 4 edges.
        2. Edges are grouped by (orientation, fixed coordinate) - i.e. all the
           edges that sit on the same infinite line.
        3. Inside a group, every segment is split at *all* endpoints found in
           that group. This turns partially overlapping edges (rooms of
           different sizes sharing part of a wall) into atomic intervals.
        4. Identical atomic intervals are merged: a single :class:`Wall` with
           two owner rooms. That is the shared-wall deduplication - two
           adjacent rooms produce ONE wall, not two touching walls.

        Wall ids are derived from the alphabetically-first owning room plus the
        side of that room, so they stay stable when the house is resized
        (which is what lets normalised opening positions survive - section 11).
        """
        # step 1 + 2: the line of an edge is ("H", y) or ("V", x) when it is axis-aligned (the
        # keys of the rectangles, so their walls and ids are as they always were), else
        # ("A", angle in [0, pi), signed offset): any angle (polygon rooms, docs/FREE_FORM.md)
        groups: Dict[Tuple, List[Tuple[str, str, float, float]]] = {}
        frames: Dict[Tuple, Tuple[Tuple[float, float], Tuple[float, float]]] = {}
        corners: Dict[Tuple, List[Tuple[float, float]]] = {}
        for room in self.rooms:
            for side, p, q in room.segments():
                key, a, b = _line_key(p, q)
                if key is None:
                    continue
                if key[0] == "A":
                    # an angled line: the exact frame of its first edge, so that the walls end
                    # exactly on the corners of the rooms
                    frame = frames.setdefault(key, _edge_frame(p, q))
                    (ox, oy), (dx, dy) = frame
                    a, b = sorted(((p[0] - ox) * dx + (p[1] - oy) * dy, (q[0] - ox) * dx + (q[1] - oy) * dy))
                    corners.setdefault(key, []).extend((p, q))
                groups.setdefault(key, []).append((room.name, side, _round(a), _round(b)))

        atomic: Dict[Tuple, List[Tuple[str, str]]] = {}
        for key, segments in groups.items():
            breaks = sorted({value for _, _, a, b in segments for value in (a, b)})
            for room_name, side, a, b in segments:
                inner = [v for v in breaks if a - EPS <= v <= b + EPS]
                for lo, hi in zip(inner, inner[1:]):
                    if hi - lo <= EPS:
                        continue
                    # step 3 + 4: same key => same physical wall
                    atomic.setdefault(key + (lo, hi), []).append((room_name, side))

        walls: List[Wall] = []
        # Deterministic ordering so that regeneration is reproducible.
        for akey in sorted(atomic):
            owners = sorted(atomic[akey])
            primary_room, primary_side = owners[0]
            lo, hi = akey[-2], akey[-1]
            if akey[0] == "H":
                start, end = (lo, akey[1]), (hi, akey[1])
            elif akey[0] == "V":
                start, end = (akey[1], lo), (akey[1], hi)
            else:
                (ox, oy), (dx, dy) = frames[akey[:3]]
                start = _near(corners[akey[:3]], (ox + dx * lo, oy + dy * lo))
                end = _near(corners[akey[:3]], (ox + dx * hi, oy + dy * hi))
            walls.append(
                Wall(
                    id=f"{primary_room}:{primary_side}",
                    start=start,
                    end=end,
                    height=float(self.height),
                    thickness=self.thickness_of(len(owners)),
                    level=self.level,
                    base_z=float(base_z),
                    rooms=tuple(name for name, _ in owners),
                )
            )

        # Disambiguate: one room side may have been split into several atomic
        # walls by a neighbour. Append an index in that case (stable order).
        counts: Dict[str, int] = {}
        for wall in walls:
            counts[wall.id] = counts.get(wall.id, 0) + 1
        running: Dict[str, int] = {}
        final: List[Wall] = []
        for wall in walls:
            if counts[wall.id] > 1:
                index = running.get(wall.id, 0)
                running[wall.id] = index + 1
                final.append(replace(wall, id=f"L{self.level}_{wall.id}_{index}"))
            else:
                final.append(replace(wall, id=f"L{self.level}_{wall.id}"))
        return final

    def outward(self, wall: Wall) -> Tuple[float, float]:
        """Unit normal (x, y) of a wall pointing out of its (first) room: for an exterior wall,
        outside. Any room shape (a point just beside the middle of the wall is tested)."""
        length = wall.length or 1.0
        ux, uy = (wall.end[0] - wall.start[0]) / length, (wall.end[1] - wall.start[1]) / length
        left = (-uy, ux)
        cx, cy = wall.centre
        probe = min(0.01, float(wall.thickness) / 4 or 0.01)
        try:
            room = self.room(wall.rooms[0])
        except (KeyError, IndexError):
            return (uy, -ux)
        if room.contains(cx + left[0] * probe, cy + left[1] * probe):
            return (uy, -ux)
        return left

    def wall_map(self, base_z: float = 0.0) -> Dict[str, Wall]:
        return {wall.id: wall for wall in self.walls(base_z=base_z)}

    def openings_for(self, wall_id: str) -> List[Opening]:
        return [op for op in self.openings if op.wall == wall_id]

    # -- serialisation ------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        data = {
            "level": self.level,
            "height": _round(self.height),
            "wall_thickness": _round(self.wall_thickness),
            "rooms": [room.to_dict() for room in self.rooms],
            "doors": [door.to_dict() for door in self.doors],
            "windows": [window.to_dict() for window in self.windows],
        }
        if self.interior_wall_thickness is not None:
            data["interior_wall_thickness"] = _round(self.interior_wall_thickness)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Floor":
        return cls(
            level=int(data.get("level", 0)),
            height=float(data.get("height", 2.8)),
            wall_thickness=float(data.get("wall_thickness", 0.25)),
            interior_wall_thickness=(None if data.get("interior_wall_thickness") is None
                                     else float(data["interior_wall_thickness"])),
            rooms=[Room.from_dict(item) for item in data.get("rooms", [])],
            doors=[
                Door(
                    wall=item["wall"],
                    position=float(item.get("position", 0.5)),
                    width=float(item.get("width", 0.9)),
                    height=float(item.get("height", 2.1)),
                    sill=float(item.get("sill", 0.0)),
                )
                for item in data.get("doors", [])
            ],
            windows=[
                Window(
                    wall=item["wall"],
                    position=float(item.get("position", 0.5)),
                    width=float(item.get("width", 1.4)),
                    height=float(item.get("height", 1.2)),
                    sill=float(item.get("sill", 0.9)),
                )
                for item in data.get("windows", [])
            ],
        )


# ---------------------------------------------------------------------------
# Roof
# ---------------------------------------------------------------------------


@dataclass
class Roof:
    """The roof (README section 12): ``gable`` (default: the classic gable roof on a rectangle, a
    gable per wing on any other plan), ``hip`` or ``flat``, over any plan: its faces come from
    the straight skeleton of the house outline (blender/model/roofs.py, docs/FREE_FORM.md)."""

    type: str = "gable"
    pitch: float = 35.0
    overhang: float = 0.5
    thickness: float = 0.15
    #: Axis the ridge runs along: ``"auto"`` picks the longer side of the
    #: footprint, which is what a real gable roof does.
    ridge_axis: str = "auto"
    material: str = "ROOF"

    SUPPORTED = ("gable", "hip", "flat")

    def validate(self) -> None:
        if self.type not in self.SUPPORTED:
            raise ValidationError(
                f"roof type '{self.type}' is not supported "
                f"(the roofs are: {', '.join(self.SUPPORTED)})"
            )
        if not (0.0 < float(self.pitch) < 90.0):
            raise ValidationError(
                f"roof pitch must be in (0, 90) degrees, got {self.pitch}"
            )
        if float(self.overhang) < -EPS:
            raise ValidationError(f"roof overhang must be >= 0, got {self.overhang}")
        _require_positive(self.thickness, "roof thickness")
        if self.ridge_axis not in ("auto", "x", "y"):
            raise ValidationError(
                f"roof ridge_axis must be 'auto', 'x' or 'y', got {self.ridge_axis!r}"
            )

    def resolved_ridge_axis(self, width: float, depth: float) -> str:
        """Ridge runs along the longer footprint side when set to ``auto``."""
        if self.ridge_axis != "auto":
            return self.ridge_axis
        return "x" if float(width) >= float(depth) else "y"

    def span_for(self, width: float, depth: float) -> float:
        """Footprint side perpendicular to the ridge (the side the roof slopes down)."""
        axis = self.resolved_ridge_axis(width, depth)
        return float(depth) if axis == "x" else float(width)

    def height_for(self, width: float, depth: float) -> float:
        """Ridge height above the top of the walls.

        ``h = (span / 2) * tan(pitch)``.

        The roof plane is anchored at the wall top: rafters sit *on* the wall
        plate and continue outwards, so the overhang hangs BELOW the wall top
        (see :meth:`eave_drop`) instead of lifting the ridge. Folding the
        overhang into the ridge height would leave a triangular gap between
        the wall top and the roof at the gable ends.
        """
        span = self.span_for(width, depth)
        return (span / 2.0) * math.tan(math.radians(self.pitch))

    def eave_drop(self) -> float:
        """How far the overhang edge hangs below the wall top."""
        return float(self.overhang) * math.tan(math.radians(self.pitch))

    def slope_run(self, width: float, depth: float) -> float:
        """Horizontal run of one roof plane, ridge -> overhang edge."""
        return self.span_for(width, depth) / 2.0 + float(self.overhang)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "pitch": _round(self.pitch),
            "overhang": _round(self.overhang),
            "thickness": _round(self.thickness),
            "ridge_axis": self.ridge_axis,
            "material": self.material,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Roof":
        return cls(
            type=data.get("type", "gable"),
            pitch=float(data.get("pitch", 35.0)),
            overhang=float(data.get("overhang", 0.5)),
            thickness=float(data.get("thickness", 0.15)),
            ridge_axis=data.get("ridge_axis", "auto"),
            material=data.get("material", "ROOF"),
        )


# ---------------------------------------------------------------------------
# Terrain
# ---------------------------------------------------------------------------


@dataclass
class Tree:
    """One tree placed by hand, at ``(x, y)`` in house coordinates (metres, like the rooms).

    ``kind`` (``tree_round``, ``tree_round_b``, ``tree_pine``) and ``scale`` are optional: None =
    chosen from the house seed and the tree's index, as for the automatic trees.
    """

    x: float
    y: float
    kind: Optional[str] = None
    scale: Optional[float] = None

    KINDS = ("tree_round", "tree_round_b", "tree_pine")

    def validate(self) -> None:
        for label, value in (("x", self.x), ("y", self.y)):
            if not math.isfinite(float(value)):
                raise ValidationError(f"tree {label} must be finite")
        if self.kind is not None and self.kind not in self.KINDS:
            raise ValidationError(f"tree kind is {', '.join(self.KINDS)}, not {self.kind!r}")
        if self.scale is not None and not (0.3 <= float(self.scale) <= 3.0):
            raise ValidationError(f"tree scale must be 0.3 to 3, got {self.scale}")

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"x": _round(self.x), "y": _round(self.y)}
        if self.kind is not None:
            data["kind"] = self.kind
        if self.scale is not None:
            data["scale"] = _round(self.scale)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Tree":
        if isinstance(data, (list, tuple)):
            return cls(x=float(data[0]), y=float(data[1]))
        return cls(x=float(data["x"]), y=float(data["y"]), kind=data.get("kind"),
                   scale=None if data.get("scale") is None else float(data["scale"]))


@dataclass
class Terrain:
    """The ground around the house (README section 14): ``Terrain(size=50, resolution=64)``.

    Procedural and regenerable like the house: hills, a path from the front
    door, zones of grass, rocks and trees all come from these numbers plus the
    house ``seed``. Changing it rebuilds only the environment, never the house.
    """

    #: Side of the square of detailed terrain, in metres (the house is in the middle).
    size: float = 50.0
    #: Grid cells per side.
    resolution: int = 64
    #: Height of the hills, in metres (0 = flat). The pad under the house stays flat.
    relief: float = 0.8
    #: A path from the front door to the edge of the terrain.
    path: bool = True
    #: Grass blades and flowers (Geometry Nodes); off, the ground is only its material.
    grass: bool = True
    #: Rocks on the terrain (more of them in the rocky zones).
    rocks: int = 10
    #: Trees placed by hand (:class:`Tree`). None = automatic: ``House.tree_count`` trees where
    #: the layout puts them (blender/environment/layout.py); a list = exactly these trees, and
    #: ``tree_count`` is its length. Only serialised when not None (old JSON stays the same).
    trees: Optional[List["Tree"]] = None

    def validate(self) -> None:
        if not (10.0 <= float(self.size) <= 400.0):
            raise ValidationError(f"terrain size must be 10 to 400 m, got {self.size}")
        if not (8 <= int(self.resolution) <= 256):
            raise ValidationError(f"terrain resolution must be 8 to 256, got {self.resolution}")
        if not (0.0 <= float(self.relief) <= 10.0):
            raise ValidationError(f"terrain relief must be 0 to 10 m, got {self.relief}")
        if not (0 <= int(self.rocks) <= 500):
            raise ValidationError(f"terrain rocks must be 0 to 500, got {self.rocks}")
        if self.trees is not None:
            if len(self.trees) > MAX_TREES:
                raise ValidationError(f"at most {MAX_TREES} trees, got {len(self.trees)}")
            for tree in self.trees:
                tree.validate()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "size": _round(self.size),
            "resolution": int(self.resolution),
            "relief": _round(self.relief),
            "path": bool(self.path),
            "grass": bool(self.grass),
            "rocks": int(self.rocks),
            **({"trees": [tree.to_dict() for tree in self.trees]} if self.trees is not None else {}),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Terrain":
        return cls(
            size=float(data.get("size", 50.0)),
            resolution=int(data.get("resolution", 64)),
            relief=float(data.get("relief", 0.8)),
            path=bool(data.get("path", True)),
            grass=bool(data.get("grass", True)),
            rocks=int(data.get("rocks", 10)),
            trees=(None if data.get("trees") is None
                   else [Tree.from_dict(item) for item in data["trees"]]),
        )


# ---------------------------------------------------------------------------
# House
# ---------------------------------------------------------------------------


@dataclass
class House:
    """Top level parametric house.

    >>> house = House.simple(width=10, depth=8)
    >>> house.validate()
    >>> House.from_dict(house.to_dict()).to_dict() == house.to_dict()
    True
    """

    name: str = "house"
    width: float = 10.0
    depth: float = 8.0
    floors: List[Floor] = field(default_factory=list)
    roof: Roof = field(default_factory=Roof)
    style: str = "cottage"
    #: Real stones on the exterior walls, laid by Geometry Nodes (README
    #: sections 9 and 13); off by default: the walls only have their material.
    stone_walls: bool = False
    terrain_margin: float = 6.0
    tree_count: int = 6
    seed: int = 0
    terrain: Terrain = field(default_factory=Terrain)
    #: What the walls, roof, floors and windows are made of (blender/model/construction.py);
    #: None = the default of the style, fitted to the wall thickness (construction.effective).
    construction: Optional[Construction] = None
    #: Where the house is: climate zone, north, airtightness; None = the default site.
    site: Optional[Site] = None
    #: The interior layer (blender/interior/): furniture in the rooms, the automatic layout of
    #: each room's kind unless the room has its own list. False: empty rooms.
    furnished: bool = False
    #: Stairs from a room of one floor up to the next (blender/model/stairs.py); the floor above
    #: gets an opening over each one. Only in the JSON when there are some.
    stairs: List[Stair] = field(default_factory=list)
    #: Terraces and balconies outside a facade (blender/model/terrace.py). Only in the JSON
    #: when there are some.
    terraces: List[Terrace] = field(default_factory=list)

    # -- construction helpers ----------------------------------------------
    @classmethod
    def simple(
        cls,
        width: float = 10.0,
        depth: float = 8.0,
        floors: int = 1,
        height: float = 2.8,
        roof: str = "gable",
        pitch: float = 35.0,
        name: str = "house",
    ) -> "House":
        """``create_house({"width": 10, "depth": 8})`` from README section 7.

        Produces a one-room-per-floor house that fills the footprint, with a
        door on the south wall of the ground floor and a window on the north
        and east walls.
        """
        width = _require_positive(width, "house width")
        depth = _require_positive(depth, "house depth")
        if int(floors) < 1:
            raise ValidationError(f"house must have at least 1 floor, got {floors}")

        storeys: List[Floor] = []
        for level in range(int(floors)):
            room = Room(
                name="main" if level == 0 else f"upper_{level}",
                x=0.0,
                y=0.0,
                width=width,
                depth=depth,
            )
            storeys.append(Floor(level=level, height=height, rooms=[room]))

        house = cls(
            name=name,
            width=width,
            depth=depth,
            floors=storeys,
            roof=Roof(type=roof, pitch=pitch),
        )

        ground = storeys[0]
        wall_ids = {wall.id for wall in ground.walls()}
        south = f"L0_{ground.rooms[0].name}:south"
        north = f"L0_{ground.rooms[0].name}:north"
        east = f"L0_{ground.rooms[0].name}:east"
        if south in wall_ids:
            ground.doors.append(Door(wall=south, position=0.5))
        for wall_id in (north, east):
            if wall_id in wall_ids:
                ground.windows.append(Window(wall=wall_id, position=0.5))
        return house

    # -- derived ------------------------------------------------------------
    @property
    def total_height(self) -> float:
        """Top of the highest wall (eave line)."""
        return sum(float(floor.height) for floor in self.floors)

    @property
    def area(self) -> float:
        """Total built area over all floors, in m^2."""
        return sum(floor.area for floor in self.floors)

    def base_z(self, level: int) -> float:
        return sum(float(f.height) for f in self.floors if f.level < level)

    def floor(self, level: int) -> Floor:
        for storey in self.floors:
            if storey.level == level:
                return storey
        raise KeyError(f"no floor at level {level}")

    def all_walls(self) -> List[Wall]:
        walls: List[Wall] = []
        for storey in sorted(self.floors, key=lambda f: f.level):
            walls.extend(storey.walls(base_z=self.base_z(storey.level)))
        return walls

    def footprint(self) -> Tuple[float, float, float, float]:
        """Bounding box actually occupied by rooms (not the declared footprint)."""
        boxes = [floor.bounds() for floor in self.floors if floor.rooms]
        if not boxes:
            return (0.0, 0.0, float(self.width), float(self.depth))
        xs0, ys0, xs1, ys1 = zip(*boxes)
        return (min(xs0), min(ys0), max(xs1), max(ys1))

    def roof_height(self) -> float:
        """Height of the roof over the top of the walls (its highest ridge)."""
        from . import roofs  # the roof of any plan (straight skeleton)

        poly = roofs.outline(self)
        if roofs.is_legacy(self, poly):
            x0, y0, x1, y1 = self.footprint()
            return self.roof.height_for(x1 - x0, y1 - y0)
        geo = roofs.geometry(self, overhang=0.0)
        return max(0.0, geo.top - float(self.roof.thickness) - geo.eave)

    # -- validation ---------------------------------------------------------
    def validate(self) -> None:
        """Raise :class:`ValidationError` if the model could not be built."""
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValidationError("house name must be a non-empty string")
        _require_positive(self.width, "house width")
        _require_positive(self.depth, "house depth")
        if not self.floors:
            raise ValidationError("house has no floors")

        levels = [floor.level for floor in self.floors]
        if len(set(levels)) != len(levels):
            raise ValidationError(f"duplicate floor levels: {sorted(levels)}")

        self.roof.validate()
        self.terrain.validate()
        try:
            _construction.check(self)
        except ValidationError:
            raise
        except ValueError as error:
            raise ValidationError(str(error)) from None

        for storey in self.floors:
            storey.validate()

            # rooms must stay inside the declared footprint
            for room in storey.rooms:
                x0, y0, x1, y1 = room.bounds
                if (
                    x0 < -EPS
                    or y0 < -EPS
                    or x1 > float(self.width) + EPS
                    or y1 > float(self.depth) + EPS
                ):
                    raise ValidationError(
                        f"room '{room.name}' ({x0}, {y0})-({x1}, {y1}) lies outside "
                        f"the house footprint {self.width} x {self.depth}"
                    )

            walls = storey.wall_map(base_z=self.base_z(storey.level))
            for opening in storey.openings:
                opening.validate()
                wall = walls.get(opening.wall)
                if wall is None:
                    raise ValidationError(
                        f"{opening.kind} references unknown wall '{opening.wall}'. "
                        f"Known walls on floor {storey.level}: "
                        f"{', '.join(sorted(walls)) or '(none)'}"
                    )
                u_min, u_max = opening.span(wall.length)
                if u_min < -EPS or u_max > wall.length + EPS:
                    raise ValidationError(
                        f"{opening.kind} on wall '{wall.id}' sticks out of the wall: "
                        f"span [{u_min:.3f}, {u_max:.3f}] vs length {wall.length:.3f}"
                    )
                z_min, z_max = opening.z_span()
                if z_max > float(storey.height) - EPS:
                    raise ValidationError(
                        f"{opening.kind} on wall '{wall.id}' is taller than the wall: "
                        f"top {z_max:.3f} vs height {storey.height:.3f}"
                    )

            # openings on the same wall must not overlap each other
            by_wall: Dict[str, List[Opening]] = {}
            for opening in storey.openings:
                by_wall.setdefault(opening.wall, []).append(opening)
            for wall_id, items in by_wall.items():
                wall = walls[wall_id]
                spans = sorted(item.span(wall.length) for item in items)
                for (_, a_max), (b_min, _) in zip(spans, spans[1:]):
                    if b_min < a_max - EPS:
                        raise ValidationError(
                            f"overlapping openings on wall '{wall_id}'"
                        )

        # the stairs: inside their room, their opening inside a room of the floor above
        try:
            _stairs.check(self)
        except ValidationError:
            raise
        except ValueError as error:
            raise ValidationError(str(error)) from None
        _terrace.check(self)

    def is_valid(self) -> bool:
        try:
            self.validate()
        except ValidationError:
            return False
        return True

    # -- parametric edits (the point of the whole exercise) -----------------
    def resize(self, width: float, depth: float) -> "House":
        """Scale the whole layout to a new footprint, in place.

        Rooms keep their relative position/size, openings keep their normalised
        position, so the house regenerates coherently (README section 26,
        "segundo paso").
        """
        width = _require_positive(width, "house width")
        depth = _require_positive(depth, "house depth")
        fx = width / float(self.width)
        fy = depth / float(self.depth)
        for storey in self.floors:
            for room in storey.rooms:
                room.scale(fx, fy)
        self.width = width
        self.depth = depth
        return self

    # -- serialisation ------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        data = {
            "schema_version": SCHEMA_VERSION,
            "house": {
                "name": self.name,
                "width": _round(self.width),
                "depth": _round(self.depth),
                "floors": len(self.floors),
                "style": self.style,
                "stone_walls": bool(self.stone_walls),
                "terrain_margin": _round(self.terrain_margin),
                "tree_count": int(self.tree_count),
                "seed": int(self.seed),
            },
            "floors": [floor.to_dict() for floor in self.floors],
            "roof": self.roof.to_dict(),
            "terrain": self.terrain.to_dict(),
        }
        if self.furnished:
            data["house"]["furnished"] = True
        if self.construction is not None:
            data["construction"] = self.construction.to_dict()
        if self.site is not None:
            data["site"] = self.site.to_dict()
        if self.stairs:
            data["stairs"] = [stair.to_dict() for stair in self.stairs]
        if self.terraces:
            data["terraces"] = [t.to_dict() for t in self.terraces]
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "House":
        if not isinstance(data, dict):
            raise ValidationError("house JSON must be an object")
        if isinstance(data.get("buildings"), list):
            raise ValidationError("this is a site plan of %d buildings, not a house: load it with "
                                  "siteplan.SitePlan (docs/MULTI_BUILDING.md)" % len(data["buildings"]))
        version = int(data.get("schema_version", SCHEMA_VERSION))
        if version > SCHEMA_VERSION:
            raise ValidationError(
                f"unsupported schema_version {version} (this build understands "
                f"up to {SCHEMA_VERSION})"
            )
        head = data.get("house", {})
        floors_data = data.get("floors")
        if floors_data is None:
            # Minimal form from README section 3: {"house": {...}, "rooms": [...]}
            rooms = [Room.from_dict(item) for item in data.get("rooms", [])]
            count = int(head.get("floors", 1))
            floors_data = [
                {"level": level, "rooms": [room.to_dict() for room in rooms] if level == 0 else []}
                for level in range(count)
            ]
            floors = [Floor.from_dict(item) for item in floors_data if item["rooms"]]
            if not floors:
                width = float(head.get("width", 10.0))
                depth = float(head.get("depth", 8.0))
                return cls.simple(width=width, depth=depth, floors=count)
        else:
            floors = [Floor.from_dict(item) for item in floors_data]

        try:
            built = Construction.from_dict(data["construction"]) if data.get("construction") else None
            site = Site.from_dict(data["site"]) if data.get("site") else None
            stairs = [Stair.from_dict(item) for item in data.get("stairs") or []]
            terraces = [Terrace.from_dict(item) for item in data.get("terraces") or []]
        except (TypeError, ValueError) as error:
            raise ValidationError(str(error)) from None
        house = cls(
            name=head.get("name", "house"),
            width=float(head.get("width", 10.0)),
            depth=float(head.get("depth", 8.0)),
            floors=floors,
            roof=Roof.from_dict(data.get("roof", {})),
            style=head.get("style", "cottage"),
            stone_walls=bool(head.get("stone_walls", False)),
            terrain_margin=float(head.get("terrain_margin", 6.0)),
            tree_count=int(head.get("tree_count", 6)),
            seed=int(head.get("seed", 0)),
            terrain=Terrain.from_dict(data.get("terrain") or {}),
            construction=built,
            site=site,
            furnished=bool(head.get("furnished", False)),
            stairs=stairs,
            terraces=terraces,
        )
        if house.terrain.trees is not None:
            house.tree_count = len(house.terrain.trees)
        _construction.apply(house)  # the walls are as thick as their assemblies
        return house

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "House":
        return cls.from_dict(json.loads(text))

    @classmethod
    def load(cls, path: str) -> "House":
        with open(path, "r", encoding="utf-8") as handle:
            return cls.from_dict(json.load(handle))

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.to_json())
            handle.write("\n")

    # -- misc ---------------------------------------------------------------
    def summary(self) -> str:
        walls = self.all_walls()
        openings = sum(len(floor.openings) for floor in self.floors)
        return (
            f"{self.name}: {self.width:g} x {self.depth:g} m, "
            f"{len(self.floors)} floor(s), {sum(len(f.rooms) for f in self.floors)} room(s), "
            f"{len(walls)} wall(s) ({sum(1 for w in walls if not w.exterior)} shared), "
            f"{openings} opening(s), {self.roof.type} roof at {self.roof.pitch:g} deg, "
            f"{self.area:.1f} m^2"
        )


def create_house(params: Dict[str, Any] | None = None, **kwargs: Any) -> House:
    """README section 7 entry point: ``create_house({"width": 10, "depth": 8})``."""
    merged: Dict[str, Any] = dict(params or {})
    merged.update(kwargs)
    house = House.simple(
        width=float(merged.get("width", 10.0)),
        depth=float(merged.get("depth", 8.0)),
        floors=int(merged.get("floors", 1)),
        height=float(merged.get("height", 2.8)),
        roof=str(merged.get("roof", "gable")),
        pitch=float(merged.get("pitch", 35.0)),
        name=str(merged.get("name", "house")),
    )
    house.validate()
    return house
