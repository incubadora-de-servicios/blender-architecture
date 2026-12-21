"""Operations on the house model (README section 18), in pure Python (no bpy).

The tools of the MCP server (rooms, walls, openings, roof, environment) and the
sentences of its natural language parser both call these functions, so there is one copy of every
change. Each one changes a :class:`House` in place and returns a short text of
what it did (``None`` when nothing changed), or raises ``ValueError`` with the
reason. They do not validate the whole house: the caller runs them on a copy
and keeps it only if ``House.validate()`` passes (``service/app/commands.py``).

Walls are derived from the rooms (``Floor.walls``), so the wall operations are
room operations: ``create_wall`` splits a room in two, ``delete_wall`` joins
the two rooms of an interior wall, ``modify_wall`` moves the wall (the rooms on
both sides follow) or changes the thickness / height of its floor.

Doors and windows stay where they were: an opening keeps its wall while the
wall id exists (its position is relative to the wall); when a change renames
the wall (a new neighbour splits it) the opening finds the wall that is now
under it, and when its wall is gone (or a window ends up inside the house) it
is removed and the text says so.
"""

from __future__ import annotations

import copy
import math
import os
import re
from typing import Dict, List, Optional, Tuple

from . import geom2d
from .house import EPS, Door, Floor, House, Roof, Room, Terrain, Tree, ValidationError, Window
from . import construction
# the changes of the construction and the site are tools too (blender/model/construction.py)
from .construction import (set_assembly, set_insulation, set_site, set_structure,  # noqa: F401
                           set_vapour_barrier, set_windows)

#: Limits of the edits (the natural language parser uses the same ones).
MAX_SIDE = 40.0
MIN_ROOM_SIDE = 1.5
MAX_TREES = 60
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}")


def g(value: float) -> str:
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# lookups
# ---------------------------------------------------------------------------


def floor_at(h: House, level: int) -> Floor:
    try:
        return h.floor(int(level))
    except KeyError:
        levels = ", ".join(str(f.level) for f in sorted(h.floors, key=lambda f: f.level))
        raise ValueError("there is no floor %s (floors: %s)" % (level, levels)) from None


def find_room(h: House, name: str, level: Optional[int] = None) -> Tuple[Floor, Room]:
    floors = [floor_at(h, level)] if level is not None else sorted(h.floors, key=lambda f: f.level)
    found = [(f, r) for f in floors for r in f.rooms if r.name == name]
    if not found:
        names = ", ".join("%s (floor %d)" % (r.name, f.level) for f in floors for r in f.rooms)
        raise ValueError("there is no room %r; the rooms are %s" % (name, names))
    if len(found) > 1:
        raise ValueError("room %r is on floors %s: say which level"
                         % (name, ", ".join(str(f.level) for f, _ in found)))
    return found[0]


def find_wall(h: House, wall_id: str):
    """(floor, Wall) of a wall id such as ``L0_living:south`` (see ``walls``)."""
    for f in h.floors:
        wall = f.wall_map(base_z=h.base_z(f.level)).get(wall_id)
        if wall is not None:
            return f, wall
    raise ValueError("there is no wall %r; the walls are listed by get_house (walls)" % wall_id)


def walls(h: House) -> List[Dict]:
    """Every wall with what is on it: what a client needs to name a wall."""
    out = []
    for f in sorted(h.floors, key=lambda f: f.level):
        for wall in f.walls(base_z=h.base_z(f.level)):
            out.append({
                "id": wall.id, "level": f.level, "exterior": wall.exterior,
                "rooms": list(wall.rooms), "length": round(wall.length, 3),
                "start": [round(wall.start[0], 3), round(wall.start[1], 3)],
                "end": [round(wall.end[0], 3), round(wall.end[1], 3)],
                "windows": sum(1 for w in f.windows if w.wall == wall.id),
                "doors": sum(1 for d in f.doors if d.wall == wall.id),
            })
    return out


# ---------------------------------------------------------------------------
# keeping the doors and windows in place
# ---------------------------------------------------------------------------


def _line(wall) -> Tuple[str, float, float, float]:
    """(orientation, fixed coordinate, lo, hi) of a derived wall: "H" / "V" for the axis-aligned
    ones (fixed y / x), "A<angle>" for an angled one (fixed = the offset of its line, lo / hi
    along its direction)."""
    (x0, y0), (x1, y1) = wall.start, wall.end
    if abs(y1 - y0) < EPS:
        return "H", y0, min(x0, x1), max(x0, x1)
    if abs(x1 - x0) < EPS:
        return "V", x0, min(y0, y1), max(y0, y1)
    theta = math.atan2(y1 - y0, x1 - x0) % math.pi
    dx, dy = math.cos(theta), math.sin(theta)
    a, b = dx * x0 + dy * y0, dx * x1 + dy * y1
    return "A%.4f" % theta, -dy * x0 + dx * y0, min(a, b), max(a, b)


def _anchors(h: House) -> Dict[int, Tuple[str, Tuple[str, float, float]]]:
    """Where every opening is now: id(opening) -> (wall id, (orientation, fixed, u))."""
    out = {}
    for f in h.floors:
        walls_by_id = f.wall_map()
        for op in f.openings:
            wall = walls_by_id.get(op.wall)
            if wall is None:
                continue
            orient, fixed, lo, hi = _line(wall)
            out[id(op)] = (op.wall, (orient, fixed, lo + float(op.position) * (hi - lo)))
    return out


def _reattach(h: House, anchors) -> List[str]:
    """Put every opening back on a wall after the rooms changed; return what was removed.

    An opening stays at the same place of the world if a wall still runs there (a room
    that grows or is split keeps its windows where they were); otherwise, if its wall
    still exists (the wall itself moved), at the same relative position on it."""
    removed = []
    for f in h.floors:
        current = f.walls()
        by_id = {w.id: w for w in current}
        for kind, items in (("door", f.doors), ("window", f.windows)):
            kept = []
            for op in items:
                old_id, place = anchors.get(id(op), (op.wall, None))
                wall = None
                if place is not None:
                    orient, fixed, u = place
                    for candidate in current:
                        c_orient, c_fixed, lo, hi = _line(candidate)
                        if c_orient == orient and abs(c_fixed - fixed) < 1e-4 \
                                and lo - EPS <= u <= hi + EPS:
                            wall = candidate
                            op.wall = candidate.id
                            op.position = min(1.0, max(0.0, (u - lo) / (hi - lo)))
                            break
                if wall is None:
                    wall = by_id.get(op.wall)
                if wall is None or (kind == "window" and not wall.exterior):
                    removed.append("%s on %s" % (kind, old_id))
                    continue
                # a shorter wall: slide the opening back inside it, or drop it
                length, half = wall.length, float(op.width) / 2.0 + 0.05
                if 2 * half > length:
                    removed.append("%s on %s" % (kind, old_id))
                    continue
                op.position = min(1.0 - half / length, max(half / length, float(op.position)))
                kept.append(op)
            items[:] = kept
    return removed


def _with_openings(h: House, change) -> List[str]:
    """Run ``change()`` (which moves rooms) and keep the openings on their walls."""
    anchors = _anchors(h)
    change()
    return _reattach(h, anchors)


def _note(text: str, removed: List[str]) -> str:
    if removed:
        text += " (removed: %s)" % ", ".join(removed)
    return text


def shift_to_origin(h: House) -> Tuple[float, float]:
    """The house starts at (0, 0): when a room starts west or south of it (a room drawn or moved
    there), every room of every floor moves east / north by the same amount, as
    ``create_room(side="west")`` does. Doors and windows stay on their walls (the wall ids and
    their relative positions do not change). Return the (dx, dy) it moved."""
    x0 = min(float(r.x) for f in h.floors for r in f.rooms)
    y0 = min(float(r.y) for f in h.floors for r in f.rooms)
    dx, dy = (-x0 if x0 < -EPS else 0.0), (-y0 if y0 < -EPS else 0.0)
    if dx or dy:
        for f in h.floors:
            for r in f.rooms:
                r.x, r.y = float(r.x) + dx, float(r.y) + dy
        _shift_trees(h, dx, dy)
        h.width, h.depth = float(h.width) + dx, float(h.depth) + dy
    return dx, dy


def _shift_trees(h: House, dx: float, dy: float) -> None:
    """Trees placed by hand stay where they are on the ground when the house coordinates move.
    So does a building of a site (siteplan.Building.absorb_shift; the shift is not saved)."""
    for tree in h.terrain.trees or []:
        tree.x, tree.y = float(tree.x) + dx, float(tree.y) + dy
    sx, sy = h.__dict__.get("_shift", (0.0, 0.0))
    h.__dict__["_shift"] = (sx + dx, sy + dy)


def _fit_footprint(h: House) -> None:
    """Rooms start at (0, 0) (shift_to_origin); the declared footprint grows to hold them all."""
    shift_to_origin(h)
    x1 = max(float(r.x) + float(r.width) for f in h.floors for r in f.rooms)
    y1 = max(float(r.y) + float(r.depth) for f in h.floors for r in f.rooms)
    if x1 > MAX_SIDE + EPS or y1 > MAX_SIDE + EPS:
        raise ValueError("the house would be %s x %s m; a side is at most %g m"
                         % (g(max(x1, h.width)), g(max(y1, h.depth)), MAX_SIDE))
    h.width, h.depth = max(float(h.width), x1), max(float(h.depth), y1)


def _side(value, label: str) -> float:
    value = float(value)
    if not MIN_ROOM_SIDE <= value <= MAX_SIDE:
        raise ValueError("%s must be %g to %g m, not %s" % (label, MIN_ROOM_SIDE, MAX_SIDE, g(value)))
    return value


def _clear_of(f: Floor, room: Room) -> None:
    for other in f.rooms:
        if other is not room and room.overlaps(other):
            raise ValueError("room %r would overlap room %r on floor %d"
                             % (room.name, other.name, f.level))


# ---------------------------------------------------------------------------
# rooms
# ---------------------------------------------------------------------------


SIDES = ("east", "north", "south", "west")


def _polygon_room(name: str, points) -> Room:
    """A room from corners [[x, y], ...] (any winding), checked (docs/FREE_FORM.md)."""
    try:
        pts = [(float(p[0]), float(p[1])) for p in points]
    except (TypeError, ValueError, IndexError):
        raise ValueError("points is a list of [x, y] corners") from None
    if not 3 <= len(pts) <= 40:
        raise ValueError("a room has 3 to 40 corners")
    room = Room(name=name)
    try:
        room.set_polygon(pts)
        room.validate()
    except ValidationError as error:
        raise ValueError(str(error)) from None
    if room.width > MAX_SIDE + EPS or room.depth > MAX_SIDE + EPS:
        raise ValueError("a room side is at most %g m" % MAX_SIDE)
    return room


def create_room(h: House, name: Optional[str] = None, level: int = 0, x: Optional[float] = None,
                y: Optional[float] = None, width: float = 4.0, depth: float = 3.0,
                side: Optional[str] = None, points: Optional[List] = None) -> str:
    """A new rectangular room. Without x/y it is built on to one side of the floor: east
    (default, flush with the south wall), north (flush with the west wall), or south / west:
    then the whole house moves north / east to make room (the house starts at (0, 0)).
    ``points`` [[x, y], ...]: a room of any shape with straight walls at any angle (its corners,
    instead of x, y, width, depth)."""
    f = floor_at(h, level)
    if name is None:
        n = len(f.rooms) + 1
        while any(r.name == "room_%d" % n for r in f.rooms):
            n += 1
        name = "room_%d" % n
    if not NAME.fullmatch(str(name)):
        raise ValueError("a room name is a letter, then up to 39 letters, digits, _ or -")
    if any(r.name == name for r in f.rooms):
        raise ValueError("floor %d already has a room %r" % (f.level, name))
    if points is not None:
        if side is not None or x is not None or y is not None:
            raise ValueError("give points, or x and y (or a side), not both")
        room = _polygon_room(name, points)
        _clear_of(f, room)
        removed = _with_openings(h, lambda: f.rooms.append(room))
        _fit_footprint(h)
        shape = "%d corners" % len(room.points) if room.is_polygon else "%s x %s m" % (g(room.width), g(room.depth))
        return _note("room %s (%s, %s m2) on floor %d" % (name, shape, g(room.area), f.level), removed)
    width, depth = _side(width, "the width of a room"), _side(depth, "the depth of a room")
    if side is not None and side not in SIDES:
        raise ValueError("side is %s, not %s" % (", ".join(SIDES), side))
    if side is not None and (x is not None or y is not None):
        raise ValueError("give a side or x and y, not both")
    if x is None and y is None:
        x0, y0, x1, y1 = f.bounds()
        x, y = {"east": (x1, y0), "north": (x0, y1), "south": (x0, y0), "west": (x0, y0)}[side or "east"]
        if side in ("south", "west"):  # make room: every room of every floor moves by the new one
            dx, dy = (width, 0.0) if side == "west" else (0.0, depth)
            for other in h.floors:
                for r in other.rooms:
                    r.x, r.y = float(r.x) + dx, float(r.y) + dy
            _shift_trees(h, dx, dy)
            h.width, h.depth = float(h.width) + dx, float(h.depth) + dy
    room = Room(name=name, x=float(x or 0.0), y=float(y or 0.0), width=width, depth=depth)
    _clear_of(f, room)
    removed = _with_openings(h, lambda: f.rooms.append(room))
    _fit_footprint(h)
    return _note("room %s %s x %s m at (%s, %s) on floor %d"
                 % (name, g(width), g(depth), g(room.x), g(room.y), f.level), removed)


def delete_room(h: House, name: str, level: Optional[int] = None) -> str:
    f, room = find_room(h, name, level)
    if len(f.rooms) == 1:
        raise ValueError("room %r is the only room of floor %d" % (name, f.level))
    removed = _with_openings(h, lambda: f.rooms.remove(room))
    return _note("deleted room %s" % name, removed)


def resize_room(h: House, name: str, width: Optional[float] = None, depth: Optional[float] = None,
                level: Optional[int] = None, width_delta: Optional[float] = None,
                depth_delta: Optional[float] = None, push: bool = False) -> Optional[str]:
    """New width / depth (or ``width_delta`` / ``depth_delta`` metres more); the south-west
    corner (x, y) stays. ``push``: the rooms of the floor east of the room (for the width)
    or north of it (for the depth) move with its wall instead of being in the way."""
    f, room = find_room(h, name, level)
    for size, delta, label in ((width, width_delta, "width"), (depth, depth_delta, "depth")):
        if size is not None and delta is not None:
            raise ValueError("give %s or %s_delta, not both" % (label, label))
    if width_delta is not None:
        width = float(room.width) + float(width_delta)
    if depth_delta is not None:
        depth = float(room.depth) + float(depth_delta)
    width = float(room.width) if width is None else _side(width, "the width of a room")
    depth = float(room.depth) if depth is None else _side(depth, "the depth of a room")
    if abs(width - float(room.width)) < EPS and abs(depth - float(room.depth)) < EPS:
        return None
    dx, dy = width - float(room.width), depth - float(room.depth)
    x1, y1 = float(room.x) + float(room.width), float(room.y) + float(room.depth)
    pushed = [r for r in f.rooms if r is not room and push and (
        (abs(dx) > EPS and float(r.x) >= x1 - EPS) or (abs(dy) > EPS and float(r.y) >= y1 - EPS))]

    def change():
        if room.is_polygon:  # the polygon is scaled to its new box, from its south-west corner
            fx, fy = width / float(room.width), depth / float(room.depth)
            room.shape = [(px * fx, py * fy) for px, py in room.shape]
        room.width, room.depth = width, depth
        for r in pushed:
            if abs(dx) > EPS and float(r.x) >= x1 - EPS:
                r.x = float(r.x) + dx
            if abs(dy) > EPS and float(r.y) >= y1 - EPS:
                r.y = float(r.y) + dy

    removed = _with_openings(h, change)
    for r in [room] + pushed:
        _clear_of(f, r)
    _fit_footprint(h)
    text = "room %s %s x %s m" % (name, g(width), g(depth))
    if pushed:
        text += " (moved %s)" % ", ".join(r.name for r in pushed)
    return _note(text, removed)


def move_room(h: House, name: str, x: Optional[float] = None, y: Optional[float] = None,
              dx: float = 0.0, dy: float = 0.0, level: Optional[int] = None,
              side: Optional[str] = None) -> Optional[str]:
    """To (x, y), or by (dx, dy) metres; or to one ``side`` of the house: the end of its row of
    rooms (program.move_to_side; its windows and its outside door go with it)."""
    if side is not None:
        if x is not None or y is not None or dx or dy:
            raise ValueError("give a side, or x / y / dx / dy, not both")
        return program.move_to_side(h, name, side, level)
    f, room = find_room(h, name, level)
    nx = (float(room.x) if x is None else float(x)) + float(dx or 0.0)
    ny = (float(room.y) if y is None else float(y)) + float(dy or 0.0)
    if abs(nx - float(room.x)) < EPS and abs(ny - float(room.y)) < EPS:
        return None

    def change():
        room.x, room.y = nx, ny

    removed = _with_openings(h, change)
    _clear_of(f, room)
    _fit_footprint(h)
    return _note("room %s at (%s, %s)" % (name, g(nx), g(ny)), removed)


# ---------------------------------------------------------------------------
# walls
# ---------------------------------------------------------------------------


def scale_room(h: House, name: str, factor: float, level: Optional[int] = None) -> Optional[str]:
    """The area of a room times ``factor`` (1.2: 20 % larger), moving one of its walls
    (program.scale_room: the plan keeps its outline)."""
    return program.scale_room(h, name, factor, level)


def create_wall(h: House, room: str, x: Optional[float] = None, y: Optional[float] = None,
                name: Optional[str] = None, level: Optional[int] = None,
                start: Optional[List[float]] = None, end: Optional[List[float]] = None) -> str:
    """A wall across ``room``: at ``x`` (runs north-south) or ``y`` (runs east-west), or along
    the straight line through ``start`` and ``end`` ([x, y], any angle: the line must cut the
    room in two).

    The room is split in two; the new part (east or north of the wall; with start/end, the part
    on the right of start -> end) is ``name``.
    """
    f, r = find_room(h, room, level)
    name = name or "%s_2" % r.name
    if not NAME.fullmatch(str(name)):
        raise ValueError("a room name is a letter, then up to 39 letters, digits, _ or -")
    if any(o.name == name for o in f.rooms):
        raise ValueError("floor %d already has a room %r" % (f.level, name))
    if start is not None or end is not None:
        if start is None or end is None or x is not None or y is not None:
            raise ValueError("give start and end (or x, or y)")
        try:
            a, b = (float(start[0]), float(start[1])), (float(end[0]), float(end[1]))
        except (TypeError, ValueError, IndexError):
            raise ValueError("start and end are [x, y] points") from None
        parts = geom2d.split(r.points, a, b)
        if parts is None:
            raise ValueError("the line from (%s, %s) to (%s, %s) does not cut room %s in two"
                             % (g(a[0]), g(a[1]), g(b[0]), g(b[1]), r.name))
        left, right = parts
        for part in parts:
            if geom2d.area(part) < max(Room.MIN_AREA, MIN_ROOM_SIDE ** 2) - EPS:
                raise ValueError("the wall would leave a part of %s m2 (at least %g m2)"
                                 % (g(geom2d.area(part)), max(Room.MIN_AREA, MIN_ROOM_SIDE ** 2)))
        new = _polygon_room(name, right)
        kept = _polygon_room(r.name, left)

        def change_line():
            r.x, r.y, r.width, r.depth, r.shape = kept.x, kept.y, kept.width, kept.depth, kept.shape
            f.rooms.append(new)

        removed = _with_openings(h, change_line)
        return _note("wall across %s from (%s, %s) to (%s, %s) (new room %s)"
                     % (room, g(a[0]), g(a[1]), g(b[0]), g(b[1]), name), removed)
    if (x is None) == (y is None):
        raise ValueError("give x (a wall from south to north), y (from west to east), or start and end")
    if r.is_polygon:  # a straight cut through a polygon room
        x0, y0, x1, y1 = r.bounds
        line = ((float(x), y0 - 1.0), (float(x), y1 + 1.0)) if x is not None else ((x1 + 1.0, float(y)), (x0 - 1.0, float(y)))
        return create_wall(h, room, name=name, level=f.level, start=list(line[0]), end=list(line[1]))
    x0, y0, x1, y1 = r.bounds
    at, lo, hi = (float(x), x0, x1) if x is not None else (float(y), y0, y1)
    if not lo + MIN_ROOM_SIDE - EPS <= at <= hi - MIN_ROOM_SIDE + EPS:
        raise ValueError("the wall must leave %g m on each side: %s is %s between %s and %s"
                         % (MIN_ROOM_SIDE, "x" if x is not None else "y", g(at),
                            g(lo + MIN_ROOM_SIDE), g(hi - MIN_ROOM_SIDE)))

    def change():
        if x is not None:
            new = Room(name=name, x=at, y=y0, width=x1 - at, depth=y1 - y0)
            r.width = at - x0
        else:
            new = Room(name=name, x=x0, y=at, width=x1 - x0, depth=y1 - at)
            r.depth = at - y0
        f.rooms.append(new)

    removed = _with_openings(h, change)
    return _note("wall across %s at %s = %s (new room %s)"
                 % (room, "x" if x is not None else "y", g(at), name), removed)


def delete_wall(h: House, wall: str) -> str:
    """Take an interior wall away: its two rooms become one (they must make a rectangle)."""
    f, w = find_wall(h, wall)
    if w.exterior:
        raise ValueError("%s is an exterior wall: move it with modify_wall, or delete its room"
                         % wall)
    a, b = (f.room(name) for name in w.rooms)
    ax0, ay0, ax1, ay1 = a.bounds
    bx0, by0, bx1, by1 = b.bounds
    same_x = abs(ax0 - bx0) < EPS and abs(ax1 - bx1) < EPS
    same_y = abs(ay0 - by0) < EPS and abs(ay1 - by1) < EPS
    merged = None
    if not (a.is_polygon or b.is_polygon) and (same_x or same_y):
        pass  # two rectangles that make a rectangle: as always
    else:  # any shapes (docs/FREE_FORM.md): the union of the two rooms, if it is one room
        loops = geom2d.outline([a.points, b.points])
        if len(loops) != 1 or geom2d.area(loops[0]) <= 0:
            raise ValueError("rooms %s and %s do not make one room together, so the wall "
                             "between them cannot go" % (a.name, b.name))
        merged = _polygon_room(a.name, loops[0])

    def change():
        if merged is not None:
            a.x, a.y, a.width, a.depth, a.shape = merged.x, merged.y, merged.width, merged.depth, merged.shape
        else:
            a.x, a.y = min(ax0, bx0), min(ay0, by0)
            a.width, a.depth = max(ax1, bx1) - a.x, max(ay1, by1) - a.y
        f.rooms.remove(b)
        # the openings of the wall that goes have nowhere to stay
        f.doors[:] = [d for d in f.doors if d.wall != wall]
        f.windows[:] = [o for o in f.windows if o.wall != wall]

    gone = [("door on %s" % wall) for d in f.doors if d.wall == wall]
    removed = gone + _with_openings(h, change)
    return _note("deleted wall %s (rooms %s and %s are now %s)" % (wall, a.name, b.name, a.name),
                 removed)


def modify_wall(h: House, wall: str, offset: Optional[float] = None,
                thickness: Optional[float] = None, height: Optional[float] = None) -> Optional[str]:
    """Move a wall ``offset`` metres (+ = east for a wall from south to north, north for one
    from west to east): the rooms on both sides follow, and so does the rest of the straight
    wall it is part of. ``thickness`` and ``height`` are the ones of its whole floor (the
    model has one of each per floor)."""
    f, w = find_wall(h, wall)
    done = []
    if offset and (_line(w)[0] not in ("H", "V") or any(r.is_polygon for r in f.rooms)):
        done.append(_move_line(h, f, w, float(offset)))
    elif offset:
        orient, fixed, lo, hi = _line(w)
        offset = float(offset)
        # every room edge on the straight line of the wall that touches it (and so on):
        # the rooms stay rectangles and no gap opens between them
        on_line = []
        for r in f.rooms:
            x0, y0, x1, y1 = r.bounds
            a, b = (x0, x1) if orient == "H" else (y0, y1)
            low_side, high_side = (y0, y1) if orient == "H" else (x0, x1)
            if abs(low_side - fixed) < EPS:
                on_line.append((r, "low", a, b))
            elif abs(high_side - fixed) < EPS:
                on_line.append((r, "high", a, b))
        moved, grown = [], True
        while grown:
            grown = False
            for item in on_line:
                r, side, a, b = item
                if item not in moved and min(b, hi) - max(a, lo) >= -EPS:
                    moved.append(item)
                    lo, hi, grown = min(lo, a), max(hi, b), True
        moved = [(r, side) for r, side, _, _ in moved]

        def change():
            for r, side in moved:
                if orient == "H":
                    if side == "low":
                        r.y, r.depth = float(r.y) + offset, float(r.depth) - offset
                    else:
                        r.depth = float(r.depth) + offset
                else:
                    if side == "low":
                        r.x, r.width = float(r.x) + offset, float(r.width) - offset
                    else:
                        r.width = float(r.width) + offset
            for r, _ in moved:
                if min(float(r.width), float(r.depth)) < MIN_ROOM_SIDE - EPS:
                    raise ValueError("room %s would be %s x %s m (at least %g m a side)"
                                     % (r.name, g(r.width), g(r.depth), MIN_ROOM_SIDE))

        removed = _with_openings(h, change)
        for r, _ in moved:
            _clear_of(f, r)
        _fit_footprint(h)
        done.append(_note("moved wall %s %s m" % (wall, g(offset)), removed))
    if thickness is not None:
        thickness = float(thickness)
        if h.construction is not None:
            # the construction sets the thickness: its main layer takes the difference
            element = "exterior_wall" if w.exterior else "interior_wall"
            if not 0.05 <= thickness <= 1.0:
                raise ValueError("a wall is 0.05 to 1 m thick")
            a = h.construction.assembly(element)
            if abs(thickness - a.thickness) > EPS:
                setattr(h.construction, element, construction.fit(a, thickness))
                construction.apply(h)
                done.append("%s %s m thick (%s)" % (element.replace("_", " ") + "s", g(thickness),
                                                     h.construction.assembly(element).describe()))
        else:
            if not 0.1 <= thickness <= 0.6:
                raise ValueError("a wall is 0.1 to 0.6 m thick")
            if abs(thickness - float(f.wall_thickness)) > EPS:
                f.wall_thickness = thickness
                done.append("walls of floor %d %s m thick" % (f.level, g(thickness)))
    if height is not None:
        height = float(height)
        if not 2.4 <= height <= 4.5:
            raise ValueError("a floor is 2.4 to 4.5 m high")
        if abs(height - float(f.height)) > EPS:
            f.height = height
            done.append("floor %d %s m high" % (f.level, g(height)))
    return "; ".join(done) or None


def _move_line(h: House, f: Floor, w, offset: float) -> str:
    """modify_wall with polygon rooms or an angled wall (docs/FREE_FORM.md): the room corners on
    the straight line of the wall, along the stretch of it that the moved wall is part of, move
    ``offset`` metres along the wall's normal (+ = east of a south -> north wall, north of a
    west -> east one, the right of start -> end for an angled one). Rectangles stay rectangles."""
    orient, fixed, lo, hi = _line(w)
    (x0, y0), (x1, y1) = w.start, w.end
    length = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    if orient == "H":
        normal = (0.0, 1.0)
    elif orient == "V":
        normal = (1.0, 0.0)
    else:
        normal = (uy, -ux)  # the right of start -> end

    def on_line(p) -> Optional[float]:
        """u along the wall's direction if p is on its line."""
        if abs((p[0] - x0) * -uy + (p[1] - y0) * ux) > 1e-5:
            return None
        return (p[0] - x0) * ux + (p[1] - y0) * uy

    # the room edges on the line, grown along it while they touch (as for rectangles)
    edges = []
    for r in f.rooms:
        pts = r.points
        for i in range(len(pts)):
            p, q = pts[i], pts[(i + 1) % len(pts)]
            up, uq = on_line(p), on_line(q)
            if up is not None and uq is not None:
                edges.append((r, i, (i + 1) % len(pts), min(up, uq), max(up, uq)))
    a, b = 0.0, length
    moved, grown = [], True
    while grown:
        grown = False
        for item in edges:
            if item not in moved and min(item[4], b) - max(item[3], a) >= -EPS:
                moved.append(item)
                a, b, grown = min(a, item[3]), max(b, item[4]), True
    corners: Dict[str, set] = {}
    for r, i, j, _, _ in moved:
        corners.setdefault(r.name, set()).update((i, j))
    rooms = {r.name: r for r, *_ in moved}

    def change():
        for name, idx in corners.items():
            r = rooms[name]
            pts = [(px + normal[0] * offset, py + normal[1] * offset) if k in idx else (px, py)
                   for k, (px, py) in enumerate(r.points)]
            moved_room = _polygon_room(r.name, pts)
            if not moved_room.is_polygon and min(moved_room.width, moved_room.depth) < MIN_ROOM_SIDE - EPS:
                raise ValueError("room %s would be %s x %s m (at least %g m a side)"
                                 % (r.name, g(moved_room.width), g(moved_room.depth), MIN_ROOM_SIDE))
            r.x, r.y, r.width, r.depth, r.shape = (moved_room.x, moved_room.y, moved_room.width,
                                                   moved_room.depth, moved_room.shape)

    removed = _with_openings(h, change)
    for r in rooms.values():
        _clear_of(f, r)
    _fit_footprint(h)
    return _note("moved wall %s %s m" % (w.id, g(offset)), removed)


# ---------------------------------------------------------------------------
# doors and windows
# ---------------------------------------------------------------------------


def _gaps(f: Floor, wall, width: float):
    """Free stretches of a wall (centre in metres, length) where ``width`` fits."""
    spans = sorted(op.span(wall.length) for op in f.openings_for(wall.id))
    edges = [0.3] + [x for s in spans for x in s] + [wall.length - 0.3]
    for lo, hi in zip(edges[0::2], edges[1::2]):
        if hi - lo >= width + 0.6:
            yield (lo + hi) / 2.0, hi - lo


#: Window sizes by name (width, height in metres): add_window(size=...).
WINDOW_SIZES = {"small": (0.8, 1.0), "medium": (1.4, 1.2), "large": (2.0, 1.5)}


def _room_walls(h: House, room: str, level: Optional[int], kind: str):
    """(floor, wall) of the exterior walls of a room (a door: also its interior walls)."""
    f, r = find_room(h, room, level)
    return [(f, w) for w in f.walls(base_z=h.base_z(f.level))
            if r.name in w.rooms and (w.exterior or kind == "door")]


def _add_opening(h: House, kind: str, wall: Optional[str], position: Optional[float],
                 room: Optional[str] = None, level: Optional[int] = None, **size) -> str:
    cls = Door if kind == "door" else Window
    probe = cls(wall="probe", **{k: float(v) for k, v in size.items() if v is not None})
    if wall is not None and room is not None:
        raise ValueError("give a wall or a room, not both")
    if wall is not None:
        f, w = find_wall(h, wall)
        candidates = [(f, w)]
    elif position is not None:
        raise ValueError("a position is along a wall: give the wall too")
    elif room is not None:
        candidates = _room_walls(h, room, level, kind)
        # a door of a room: to the outside first, then to a neighbour
        if kind == "door" and any(w.exterior for _, w in candidates):
            candidates = [(f, w) for f, w in candidates if w.exterior]
    else:
        floors = sorted(h.floors, key=lambda f: f.level)
        if kind == "door":
            floors = floors[:1]  # a door to the outside is on the ground floor
        candidates = [(f, w) for f in floors for w in f.walls(base_z=h.base_z(f.level))
                      if w.exterior]
    best = None
    for f, w in candidates:
        if position is not None:
            best = (0.0, f, w, float(position))
            break
        for centre, gap in _gaps(f, w, float(probe.width)):
            if best is None or gap > best[0]:
                best = (gap, f, w, centre / w.length)
    if best is None:
        where = ("room %s" % room if room is not None else "wall") if wall is None \
            else "free part of " + wall
        raise ValueError("no %s has room for one more %s" % (where, kind))
    _, f, w, at = best
    if not 0.0 <= at <= 1.0:
        raise ValueError("position is 0 (start of the wall) to 1 (end), not %s" % g(at))
    probe.wall, probe.position = w.id, round(at, 4)
    (f.doors if kind == "door" else f.windows).append(probe)
    return "a %s on %s" % (kind, w.id)


def _count(count) -> int:
    count = int(count)
    if not 1 <= count <= 12:
        raise ValueError("1 to 12 at a time")
    return count


def add_window(h: House, wall: Optional[str] = None, position: Optional[float] = None,
               width: Optional[float] = None, height: Optional[float] = None,
               sill: Optional[float] = None, room: Optional[str] = None,
               level: Optional[int] = None, count: int = 1, size: Optional[str] = None) -> str:
    """A window; without a wall, in the largest free part of an exterior wall (of ``room``
    if given); without a position, in the largest free part of the wall. ``count`` windows
    one after the other; ``size`` small / medium / large instead of width and height."""
    if size is not None:
        if size not in WINDOW_SIZES:
            raise ValueError("a window is %s, not %s" % (", ".join(WINDOW_SIZES), size))
        width = WINDOW_SIZES[size][0] if width is None else width
        height = WINDOW_SIZES[size][1] if height is None else height
    count = _count(count)
    if count > 1 and position is not None:
        raise ValueError("one position is one window: give count 1")
    done = [_add_opening(h, "window", wall, position, room, level, width=width, height=height,
                         sill=sill) for _ in range(count)]
    return done[0] if count == 1 else "%d windows (%s)" % (
        count, ", ".join(sorted(set(d.split(" on ")[1] for d in done))))


def add_door(h: House, wall: Optional[str] = None, position: Optional[float] = None,
             width: Optional[float] = None, height: Optional[float] = None,
             room: Optional[str] = None, level: Optional[int] = None) -> str:
    """A door; without a wall, on the largest free part of an exterior wall of the ground
    floor (or of ``room``: outside if it has an exterior wall, else to a neighbour)."""
    return _add_opening(h, "door", wall, position, room, level, width=width, height=height)


def _remove_opening(h: House, kind: str, wall: Optional[str], position: Optional[float],
                    room: Optional[str] = None, level: Optional[int] = None):
    pools = [(f, f.doors if kind == "door" else f.windows)
             for f in sorted(h.floors, key=lambda f: -f.level)]
    if wall is not None and room is not None:
        raise ValueError("give a wall or a room, not both")
    if room is not None:
        f, _ = find_room(h, room, level)
        ids = {w.id for _, w in _room_walls(h, room, level, "door")}
        items = f.doors if kind == "door" else f.windows
        on = [op for op in items if op.wall in ids]
        if not on:
            raise ValueError("room %s has no %s" % (room, kind))
        items.remove(on[-1])
        return "one %s less in %s" % (kind, room)
    if wall is None:
        for f, items in pools:
            if items:
                items.pop()
                return "one %s less" % kind
        return None
    find_wall(h, wall)
    on = [(items, op) for _, items in pools for op in items if op.wall == wall]
    if not on:
        raise ValueError("wall %s has no %s" % (wall, kind))
    target = 0.5 if position is None else float(position)
    items, op = min(on, key=lambda item: abs(float(item[1].position) - target))
    items.remove(op)
    return "removed the %s at %s of %s" % (kind, g(op.position), wall)


def remove_window(h: House, wall: Optional[str] = None, position: Optional[float] = None,
                  room: Optional[str] = None, level: Optional[int] = None, count: int = 1):
    """The window of ``wall`` nearest to ``position``; of ``room``, its last one; without a
    wall or a room, the last window of the house. ``count``: that many."""
    done = [_remove_opening(h, "window", wall, position, room, level) for _ in range(_count(count))]
    done = [d for d in done if d]
    return None if not done else done[0] if len(done) == 1 else "%d windows less" % len(done)


def remove_door(h: House, wall: Optional[str] = None, position: Optional[float] = None,
                room: Optional[str] = None, level: Optional[int] = None):
    """The door of ``wall`` nearest to ``position``; of ``room``, its last one; without a
    wall or a room, the last door of the house."""
    return _remove_opening(h, "door", wall, position, room, level)


# ---------------------------------------------------------------------------
# roof
# ---------------------------------------------------------------------------


def _roof_values(pitch=None, overhang=None, thickness=None, ridge_axis=None) -> Dict:
    values = {}
    if pitch is not None:
        if not 10 <= float(pitch) <= 60:
            raise ValueError("the roof pitch is 10 to 60 degrees")
        values["pitch"] = float(pitch)
    if overhang is not None:
        if not 0 <= float(overhang) <= 2:
            raise ValueError("the overhang is 0 to 2 m")
        values["overhang"] = float(overhang)
    if thickness is not None:
        if not 0.05 <= float(thickness) <= 0.5:
            raise ValueError("the roof is 0.05 to 0.5 m thick")
        values["thickness"] = float(thickness)
    if ridge_axis is not None:
        if ridge_axis not in ("auto", "x", "y"):
            raise ValueError("ridge_axis is auto, x or y")
        values["ridge_axis"] = ridge_axis
    return values


def _roof_text(roof: Roof) -> str:
    return "%s roof, pitch %s, overhang %s m, ridge %s" % (
        roof.type, g(roof.pitch), g(roof.overhang), roof.ridge_axis)


def create_roof(h: House, type: str = "gable", pitch: float = 35.0, overhang: float = 0.5,
                thickness: float = 0.15, ridge_axis: str = "auto") -> str:
    """A new roof over the whole house: gable (a gable per wing; the classic one on a rectangle),
    hip or flat, over any plan (blender/model/roofs.py)."""
    if type not in Roof.SUPPORTED:
        raise ValueError("the roofs are %s, not %s" % (", ".join(Roof.SUPPORTED), type))
    values = _roof_values(pitch, overhang, thickness, ridge_axis)
    h.roof = Roof(type=type, material=h.roof.material, **values)
    return _roof_text(h.roof)


def modify_roof(h: House, type: Optional[str] = None, pitch=None, overhang=None, thickness=None,
                ridge_axis=None) -> Optional[str]:
    if type is not None and type not in Roof.SUPPORTED:
        raise ValueError("the roofs are %s, not %s" % (", ".join(Roof.SUPPORTED), type))
    values = _roof_values(pitch, overhang, thickness, ridge_axis)
    if type is not None:
        values["type"] = type
    changed = {k: v for k, v in values.items() if getattr(h.roof, k) != v}
    if not changed:
        return None
    for key, value in changed.items():
        setattr(h.roof, key, value)
    return _roof_text(h.roof)


# ---------------------------------------------------------------------------
# environment
# ---------------------------------------------------------------------------


def create_terrain(h: House, size: float = 50.0, resolution: int = 64, relief: float = 0.8,
                   path: bool = True, grass: bool = True, rocks: int = 10,
                   garden: Optional[float] = None) -> str:
    """A new terrain (README section 14); ``garden`` is the margin of trees and grass."""
    terrain = Terrain(size=float(size), resolution=int(resolution), relief=float(relief),
                      path=bool(path), grass=bool(grass), rocks=int(rocks),
                      trees=h.terrain.trees)  # trees placed by hand stay
    terrain.validate()
    if garden is not None:
        if not 0 <= float(garden) <= 30:
            raise ValueError("the garden is 0 to 30 m around the house")
        h.terrain_margin = float(garden)
    h.terrain = terrain
    return "terrain %s m, relief %s m, %s, %s, %d rocks" % (
        g(size), g(relief), "path" if path else "no path", "grass" if grass else "no grass",
        int(rocks))


def _layout(h: House):
    if hasattr(h, "layout"):  # the shared ground of a site of many buildings (siteplan.Ground)
        return h.layout()
    from ..environment import layout  # pure Python; imported late (it reads the model)
    return layout.Layout(h)


def _materialise_trees(h: House) -> List[Tree]:
    """The automatic trees become trees placed by hand, where they stand now (so that adding,
    moving or removing one tree does not move the others)."""
    if h.terrain.trees is None:
        h.terrain.trees = [Tree(x=round(t["x"], 3), y=round(t["y"], 3), kind=t["kind"],
                                scale=round(t["scale"], 3)) for t in _layout(h).trees()]
    return h.terrain.trees


def _tree_place(h: House, x: float, y: float) -> Tuple[float, float]:
    x, y = float(x), float(y)
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("a tree needs a finite x and y")
    lay = _layout(h)
    if lay.inside_house(x, y, margin=0.5):
        raise ValueError("a tree cannot stand on the house (%s, %s)" % (g(x), g(y)))
    if max(abs(x - lay.centre[0]), abs(y - lay.centre[1])) > lay.half:
        raise ValueError("(%s, %s) is outside the terrain (%s m around the house)"
                         % (g(x), g(y), g(2 * lay.half)))
    return round(x, 3), round(y, 3)


def add_tree(h: House, count: int = 1, x: Optional[float] = None, y: Optional[float] = None,
             kind: Optional[str] = None) -> str:
    """More trees in the garden. With ``x`` and ``y`` (house coordinates, metres) one tree exactly
    there: the trees become a list of placed trees (``terrain.trees``; the automatic ones stay
    where they were). Without them, where the garden puts them (the seed)."""
    count = int(count)
    if count < 1:
        raise ValueError("add 1 or more trees")
    if int(h.tree_count) + count > MAX_TREES:
        raise ValueError("the garden has %d trees; at most %d" % (int(h.tree_count), MAX_TREES))
    if (x is None) != (y is None):
        raise ValueError("give both x and y (or neither)")
    if kind is not None and kind not in Tree.KINDS:
        raise ValueError("a tree is %s, not %r" % (", ".join(Tree.KINDS), kind))
    if x is not None:
        if count != 1:
            raise ValueError("one tree at a time at a place (x, y)")
        x, y = _tree_place(h, x, y)
        _materialise_trees(h).append(Tree(x=x, y=y, kind=kind))
        h.tree_count = len(h.terrain.trees)
        return "a tree at (%s, %s); %d trees" % (g(x), g(y), h.tree_count)
    if h.terrain.trees is not None:  # placed trees: the new ones where the garden has room
        taken = [(float(t.x), float(t.y)) for t in h.terrain.trees]
        for t in _layout(h).auto_trees(count, taken):
            h.terrain.trees.append(Tree(x=round(t["x"], 3), y=round(t["y"], 3), kind=kind or t["kind"],
                                        scale=round(t["scale"], 3)))
        h.tree_count = len(h.terrain.trees)
        return "%d trees" % h.tree_count
    h.tree_count = int(h.tree_count) + count
    return "%d trees" % h.tree_count


def _nearest_tree(h: House, x: float, y: float, reach: float) -> int:
    trees = _materialise_trees(h)
    if not trees:
        raise ValueError("there are no trees")
    best = min(range(len(trees)), key=lambda i: math.hypot(trees[i].x - x, trees[i].y - y))
    d = math.hypot(trees[best].x - float(x), trees[best].y - float(y))
    if d > reach:
        raise ValueError("no tree within %s m of (%s, %s) (the nearest is %s m away)"
                         % (g(reach), g(x), g(y), g(d)))
    return best


def remove_tree(h: House, x: Optional[float] = None, y: Optional[float] = None,
                reach: float = 1.5, count: int = 1) -> str:
    """Take away the tree nearest to (x, y) (within ``reach`` metres), or, without x and y, the
    last ``count`` trees."""
    if (x is None) != (y is None):
        raise ValueError("give both x and y (or neither)")
    if x is None:
        count = int(count)
        if not 1 <= count <= int(h.tree_count):
            raise ValueError("the garden has %d trees" % int(h.tree_count))
        if h.terrain.trees is None:
            h.tree_count = int(h.tree_count) - count
        else:
            del h.terrain.trees[len(h.terrain.trees) - count:]
            h.tree_count = len(h.terrain.trees)
        return "%d trees" % h.tree_count
    index = _nearest_tree(h, float(x), float(y), float(reach))
    tree = h.terrain.trees.pop(index)
    h.tree_count = len(h.terrain.trees)
    return "tree at (%s, %s) removed; %d trees" % (g(tree.x), g(tree.y), h.tree_count)


def move_tree(h: House, x: float, y: float, to_x: float, to_y: float, reach: float = 1.5) -> str:
    """Move the tree nearest to (x, y) to (to_x, to_y)."""
    index = _nearest_tree(h, float(x), float(y), float(reach))
    tx, ty = _tree_place(h, to_x, to_y)
    tree = h.terrain.trees[index]
    tree.x, tree.y = tx, ty
    return "tree moved to (%s, %s)" % (g(tx), g(ty))


def set_tree_count(h: House, n: int) -> None:
    """``n`` trees: placed trees are kept (the first n, or more where the garden has room)."""
    n = int(n)
    if h.terrain.trees is None:
        h.tree_count = n
    elif n < len(h.terrain.trees):
        del h.terrain.trees[n:]
    elif n > len(h.terrain.trees):
        add_tree(h, n - len(h.terrain.trees))
    h.tree_count = n if h.terrain.trees is None else len(h.terrain.trees)


def add_vegetation(h: House, grass: Optional[bool] = None, rocks: Optional[int] = None,
                   trees: Optional[int] = None) -> Optional[str]:
    """Grass and flowers on or off, how many rocks and trees (what is not given stays)."""
    done = []
    if grass is not None and bool(grass) != bool(h.terrain.grass):
        h.terrain.grass = bool(grass)
        done.append("grass" if grass else "no grass")
    if rocks is not None:
        if not 0 <= int(rocks) <= 500:
            raise ValueError("0 to 500 rocks")
        if int(rocks) != int(h.terrain.rocks):
            h.terrain.rocks = int(rocks)
            done.append("%d rocks" % int(rocks))
    if trees is not None:
        if not 0 <= int(trees) <= MAX_TREES:
            raise ValueError("0 to %d trees" % MAX_TREES)
        if int(trees) != int(h.tree_count):
            set_tree_count(h, int(trees))
            done.append("%d trees" % int(trees))
    return ", ".join(done) or None


def add_path(h: House, path: bool = True) -> Optional[str]:
    """The path from the front door to the edge of the terrain (``False`` takes it away)."""
    if bool(path) == bool(h.terrain.path):
        return None
    h.terrain.path = bool(path)
    return "path" if path else "no path"


# ---------------------------------------------------------------------------
# the house: create_house / modify_house (README section 18)
# ---------------------------------------------------------------------------

#: The changes of create_house / modify_house (``change_house``).
OPS = ("example", "new", "name", "floors", "width", "depth", "area", "rooms", "bedrooms",
       "language", "floor_height", "roof_pitch", "style", "stone_walls", "trees", "seed",
       "add_windows", "remove_windows", "layout", "windows")
EXAMPLES = ["cottage", "medieval_house", "small_house"]
STYLES = {"cottage": "cottage", "rustic": "cottage", "rustico": "cottage", "rustica": "cottage",
          "medieval": "medieval", "modern": "modern", "moderno": "modern", "moderna": "modern",
          "fantasy": "fantasy", "fantasia": "fantasy", "fantastica": "fantasy", "fantastico": "fantasy",
          "fairy tale": "fantasy", "de cuento": "fantasy",
          "scandinavian": "scandinavian", "escandinavo": "scandinavian", "escandinava": "scandinavian",
          "nordic": "scandinavian", "nordico": "scandinavian", "nordica": "scandinavian"}
#: The roof of a fantasy house is at least this steep (degrees): set_style raises it.
FANTASY_PITCH = 50.0
MIN_ROOM = 2.6  # a room narrower than this has no room for a 1.4 m window
MAX_FLOORS = 4
LANGUAGES = ("en", "es")


def change_house(h: House, examples: str, **ops) -> List[str]:
    """The changes of create_house / modify_house, in a fixed order (floors before the area,
    so "2 floors and 120 m2" shares the area out). Return the list of what changed."""
    unknown = sorted(set(ops) - set(OPS))
    if unknown:
        raise ValueError("unknown change: %s" % ", ".join(unknown))
    ops = {k: v for k, v in ops.items() if v is not None}
    lang = ops.get("language", "en")
    if lang not in LANGUAGES:
        raise ValueError("language is en or es")
    done = []
    if ops.get("example"):
        done.append(load_example(h, examples, ops["example"]))
    elif ops.get("new"):
        done.append(new_house(h))
    if ops.get("name"):
        done.append(set_name(h, ops["name"]))
    if "floors" in ops:
        done.append(set_floor_count(h, ops["floors"]))
    if "width" in ops or "depth" in ops:
        done.append(set_size(h, ops.get("width", h.width), ops.get("depth", h.depth)))
    elif "area" in ops:
        done.append(set_area(h, ops["area"]))
    if "rooms" in ops or "bedrooms" in ops:
        bedrooms = "bedrooms" in ops
        done.append(set_room_count(h, ops["bedrooms" if bedrooms else "rooms"], bedrooms,
                                   LANGUAGES.index(lang)))
    if "layout" in ops:
        done.append(program.lay_out(h, ops["layout"], ops.get("windows"), LANGUAGES.index(lang)))
    elif "windows" in ops:
        done.append(set_window_count(h, ops["windows"]))
    if "floor_height" in ops:
        done.append(set_floor_height(h, ops["floor_height"]))
    if "roof_pitch" in ops:
        done.append(set_pitch(h, ops["roof_pitch"]))
    if "style" in ops:
        done.append(set_style(h, ops["style"]))
    if "stone_walls" in ops:
        done.append(set_stone(h, ops["stone_walls"]))
    if "trees" in ops:
        done.append(set_trees(h, ops["trees"]))
    if "seed" in ops:
        done.append(set_seed(h, ops["seed"]))
    for _ in range(int(ops.get("add_windows", 0))):
        done.append(add_window(h))
    for _ in range(int(ops.get("remove_windows", 0))):
        done.append(remove_window(h))
    return [c for c in done if c]


# Each change below checks its value, changes the house and returns the text of the change
# for the answer, or None when nothing changed. A value out of range is a ValueError.

def load_example(h, examples, name):
    if name not in EXAMPLES:
        raise ValueError("the examples are %s" % ", ".join(EXAMPLES))
    loaded = House.load(os.path.join(examples, name + ".json"))
    h.__dict__.update(copy.deepcopy(loaded.__dict__))
    return "example " + name


def new_house(h):
    h.__dict__.update(House.simple(width=10.0, depth=8.0).__dict__)
    return "new house"


def set_name(h, name):
    name = str(name).strip().replace(" ", "_")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name):
        raise ValueError("a name is 1 to 40 letters, digits, _ or -")
    h.name = name
    return "name " + h.name


def set_floor_count(h, floors):
    floors = int(floors)
    if floors == len(h.floors):
        return None
    if not 1 <= floors <= MAX_FLOORS:
        raise ValueError("a house has 1 to %d floors" % MAX_FLOORS)
    set_floors(h, floors)
    return "%d floor(s)" % floors


def set_size(h, width, depth):
    h.resize(check_side(width), check_side(depth))
    return "%s x %s m" % (g(h.width), g(h.depth))


def set_area(h, total):
    """The built area, shared by the floors; the footprint keeps its proportion."""
    total = float(total)
    if not 20 <= total <= 1200:
        raise ValueError("the area must be 20 to 1200 m2")
    footprint = total / len(h.floors)
    ratio = float(h.width) / float(h.depth)
    width = round((footprint * ratio) ** 0.5, 1)  # 0.1 m: the step of the sliders
    h.resize(check_side(width), check_side(round(footprint / width, 1)))
    return "%s m2 (%s x %s m)" % (g(total), g(h.width), g(h.depth))


def set_room_count(h, n, bedrooms, lang=0):
    set_rooms(h, int(n), bool(bedrooms), lang)
    return "%d %s" % (int(n), "bedrooms" if bedrooms else "rooms")


def set_window_count(h, n):
    """Exactly n windows in the house (README section 27, "tres ventanas"): the windows go
    again, the rooms of each floor in program.WINDOW_ORDER (bedrooms first), the floors
    sharing them out from the ground floor up."""
    n = int(n)
    if not 0 <= n <= 30:
        raise ValueError("windows is 0 to 30")
    floors = sorted(h.floors, key=lambda f: f.level)
    for f in floors:
        f.windows = []
    placed = []
    for i, f in enumerate(floors):
        share = n // len(floors) + (1 if i < n % len(floors) else 0)
        placed += program.place_windows(h, f, share)
    return "%d windows (%s)" % (n, ", ".join(placed) or "none")


def set_floor_height(h, height):
    height = float(height)
    if not 2.4 <= height <= 4.5:
        raise ValueError("a floor is 2.4 to 4.5 m high")
    for f in h.floors:
        f.height = height
    return "floor height %s m" % g(height)


def set_pitch(h, pitch):
    pitch = float(pitch)
    if not 10 <= pitch <= 60:
        raise ValueError("the roof pitch is 10 to 60 degrees")
    h.roof.pitch = pitch
    return "pitch %s" % g(pitch)


def set_style(h, style):
    style = STYLES.get(str(style).lower())
    if style is None:
        raise ValueError("the styles are cottage, medieval, modern, fantasy and scandinavian")
    if style == h.style:
        return None
    h.style = style
    if style == "scandinavian" and h.stone_walls:
        h.stone_walls = False  # painted timber, not stone (undo brings the stones back)
        return "style scandinavian (no stone walls)"
    if style == "fantasy" and float(h.roof.pitch) < FANTASY_PITCH:
        h.roof.pitch = FANTASY_PITCH  # its shape: a steep roof (undo brings the old pitch back)
        return "style fantasy (roof %g°)" % FANTASY_PITCH
    return "style " + h.style


def set_stone(h, on):
    on = bool(on)
    if on == h.stone_walls:
        return None
    h.stone_walls = on
    return "stone walls " + ("on" if on else "off")


def set_trees(h, n):
    n = int(n)
    if not 0 <= n <= 60:
        raise ValueError("0 to 60 trees")
    set_tree_count(h, n)
    return "%d trees" % n


def set_seed(h, seed):
    h.seed = int(seed)
    return "seed %d" % h.seed


def snap(h, grid=1000.0):
    """Put every room edge on a 1 mm grid. Two rooms that touch keep the same edge, so the
    rounding of `to_dict` (5 decimals) cannot make them overlap by 0.00001 m."""
    for f in h.floors:
        for r in f.rooms:
            if r.is_polygon:  # every corner on the grid
                r.set_polygon([(round(px * grid) / grid, round(py * grid) / grid) for px, py in r.points])
                continue
            x0, y0 = round(float(r.x) * grid) / grid, round(float(r.y) * grid) / grid
            x1 = round((float(r.x) + float(r.width)) * grid) / grid
            y1 = round((float(r.y) + float(r.depth)) * grid) / grid
            r.x, r.y, r.width, r.depth = x0, y0, round(x1 - x0, 3), round(y1 - y0, 3)
    h.width = round(float(h.width) * grid) / grid
    h.depth = round(float(h.depth) * grid) / grid
    levels = {f.level for f in h.floors}  # a terrace of a floor that is gone goes too
    h.terraces = [t for t in h.terraces if int(t.level) in levels]
    construction.apply(h)  # new floors too: the walls are as thick as their assemblies
    interior_edits.fit(h)  # the furniture placed by hand stays inside its room
    stair_edits.fit(h)  # a stair whose room or floors are gone goes too


def check_side(value):
    value = float(value)
    if not 5.0 <= value <= MAX_SIDE:
        raise ValueError("a side of the house is 5 to %g m, not %s" % (MAX_SIDE, g(value)))
    return round(value, 2)


def set_floors(h, n):
    """Add copies of the top floor (no doors) or remove the top floors."""
    h.floors.sort(key=lambda f: f.level)
    while len(h.floors) > n:
        h.floors.pop()
    while len(h.floors) < n:
        top = h.floors[-1]
        level = top.level + 1
        rename = lambda wall: re.sub(r"^L\d+_", "L%d_" % level, wall)  # noqa: E731
        floor = Floor(level=level, height=top.height, wall_thickness=top.wall_thickness,
                      interior_wall_thickness=top.interior_wall_thickness,
                      rooms=[Room(name=r.name if top.level else "upper_%s" % r.name, x=r.x, y=r.y,
                                  width=r.width, depth=r.depth,
                                  shape=None if r.shape is None else list(r.shape)) for r in top.rooms])
        names = {r.name: floor.rooms[i].name for i, r in enumerate(top.rooms)}
        for w in top.windows:
            wall = rename(w.wall)
            for old, new in names.items():
                wall = wall.replace("_%s:" % old, "_%s:" % new)
            floor.windows.append(Window(wall=wall, position=w.position, width=w.width, height=w.height, sill=w.sill))
        # A door of the ground floor becomes a window above it.
        for d in top.doors:
            wall = rename(d.wall)
            for old, new in names.items():
                wall = wall.replace("_%s:" % old, "_%s:" % new)
            floor.windows.append(Window(wall=wall, position=d.position))
        walls = floor.wall_map()
        kept = []
        for w in floor.windows:  # drop a copy whose wall is gone or that overlaps a kept one
            wall = walls.get(w.wall)
            if wall is None:
                continue
            lo, hi = w.span(wall.length)
            if lo < 0 or hi > wall.length or any(
                    k.wall == w.wall and min(hi, k.span(wall.length)[1]) > max(lo, k.span(wall.length)[0])
                    for k in kept):
                continue
            kept.append(w)
        floor.windows = kept
        h.floors.append(floor)


def set_rooms(h, n, bedrooms, lang):
    """Lay out every floor again as a row of rooms along the longer side.

    Bedrooms: one floor gets a living room and n bedrooms; more floors get a living room and a
    kitchen on the ground floor and the bedrooms shared out above."""
    if not 1 <= n <= 8:
        raise ValueError("1 to 8 rooms")
    names = {}
    living, kitchen, bed, room = (("living", "kitchen", "bedroom", "room"),
                                  ("salon", "cocina", "dormitorio", "habitacion"))[lang]
    floors = sorted(h.floors, key=lambda f: f.level)
    if not bedrooms:
        for f in floors:
            names[f.level] = ["%s_%d" % (room, i + 1) for i in range(n)] if n > 1 else ["main" if f.level == 0 else "upper_%d" % f.level]
    elif len(floors) == 1:
        names[0] = [living] + ["%s_%d" % (bed, i + 1) for i in range(n)]
    else:
        names[floors[0].level] = [living, kitchen]
        upper = floors[1:]
        for i, f in enumerate(upper):
            share = n // len(upper) + (1 if i < n % len(upper) else 0)
            first = sum(n // len(upper) + (1 if j < n % len(upper) else 0) for j in range(i))
            names[f.level] = ["%s_%d" % (bed, first + k + 1) for k in range(max(1, share))]
    along_x = float(h.width) >= float(h.depth)
    side = float(h.width if along_x else h.depth)
    if bedrooms and len(floors) == 1 and side / (n + 1) < MIN_ROOM:
        # a living room and n bedrooms do not fit in a row: two bands (program.py)
        program.lay_out(h, ["living"] + ["bedroom"] * n, None, lang)
        return
    for f in floors:
        row = names[f.level]
        if side / len(row) < MIN_ROOM:
            raise ValueError("%d rooms do not fit on a %s m side (each room needs %.1f m)"
                             % (len(row), g(side), MIN_ROOM))
        step = side / len(row)
        f.rooms = [Room(name=name, x=i * step if along_x else 0.0, y=0.0 if along_x else i * step,
                        width=step if along_x else float(h.width), depth=float(h.depth) if along_x else step)
                   for i, name in enumerate(row)]
        f.doors, f.windows = [], []
        level = "L%d_" % f.level
        front, back = ("south", "north") if along_x else ("west", "east")
        if f.level == floors[0].level:
            f.doors.append(Door(wall=level + row[0] + ":" + front, position=0.5))
        for i, name in enumerate(row):
            f.windows.append(Window(wall=level + name + ":" + back, position=0.5))
            if i or f.level != floors[0].level:
                f.windows.append(Window(wall=level + name + ":" + front, position=0.5))
        ends = (("west", row[0]), ("east", row[-1])) if along_x else (("south", row[0]), ("north", row[-1]))
        for end, name in ends:
            f.windows.append(Window(wall=level + name + ":" + end, position=0.5))
        program.connect(h, f)  # a door between each room and the next: every room is reached


# the interior (blender/interior/edits.py): room kinds and furniture are tools too
from ..interior import edits as interior_edits  # noqa: E402
from ..interior.edits import (add_furniture, auto_furnish, clear_furniture,  # noqa: E402,F401
                              move_furniture, remove_furniture, set_room_kind)

# the layout of a programme of rooms (blender/model/program.py)
from . import program  # noqa: E402
# terraces and balconies (blender/model/terrace.py)
from .terrace import add_terrace, remove_terrace  # noqa: E402,F401

# the stairs (blender/model/stair_edits.py)
from . import stair_edits  # noqa: E402
from .stair_edits import add_stair, move_stair, remove_stair, set_stair_type  # noqa: E402,F401
