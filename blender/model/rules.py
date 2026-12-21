"""Architectural rules (README section 21, Fase 12): what is wrong with a house, and where.

Two layers:

* **Hard rules** refuse an edit. They are :meth:`House.validate` (house.py, stairs.check) and
  run in the executor (service/app/commands.py) after every command: rooms that overlap, rooms
  too small for their walls, openings off their wall / taller than it / overlapping each other,
  rooms outside the footprint, stairs that do not fit (riser, tread, 2R + T, headroom, the
  opening upstairs inside one room, clear of the doors and of the other stairs). A house that
  breaks one of them is never kept, so the 3D view, Blender and the studies never see it.
* **Soft rules** (this module) only warn. A house that breaks them can be built; it is just
  not a good (or not yet a finished) house: a bedroom of 4 m2, a room no door reaches, a
  window 5 cm from a corner, an upper room over nothing. They are often the normal state in
  the middle of a design (draw the room, then its door), so they never refuse an edit.

:func:`check` returns a list of :class:`Problem` (code, severity, where, a sentence in English
and in Spanish); :func:`report` the same as JSON for the MCP tool ``check_house``, the
executor's warnings and the web view's markers. ``severity``:

* ``error``: the house cannot be used as it is (no way in, a room or a floor nobody reaches);
* ``warning``: against the usual building rules (sizes, clearances, a door to the void...);
* ``info``: worth a look (a window in an interior wall, a gap too narrow to use).

Everything is pure Python (no bpy) and read-only: the house is never changed. A house that
does not pass :meth:`House.validate` (a JSON given to ``check_house``) gets one ``invalid``
error with the reason, and the soft rules that can still run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import geom2d as _geom
from . import stairs as _stairs
from . import terrace as _terrace
from ..interior import catalogue as _catalogue

SEVERITIES = ("error", "warning", "info")

#: Smallest room by kind: (area m2, shorter side m) (None: no limit). Usual minimums of the
#: Spanish habitability rules (decretos de habitabilidad) and of the CTE DB-SUA, rounded.
MIN_SIZE: Dict[str, Tuple[Optional[float], Optional[float]]] = {
    "living": (10.0, 2.5),
    "kitchen": (5.0, 1.6),
    "dining": (7.0, 2.2),
    "bedroom": (6.0, 2.0),
    "bathroom": (2.5, 1.2),
    "hall": (None, 0.9),
    "garage": (12.0, 2.4),
    "office": (5.0, 1.8),
    "storage": (None, 0.6),
    "porch": (None, 1.0),
    "other": (None, 0.9),
}
#: The shorter side of a room above which its floor / ceiling needs a beam or pillars.
MAX_SPAN = 8.0
#: An opening's edge at least this far from the end of its wall (the corner, or where a wall
#: meets it), beyond the half thickness of the wall that meets it.
JAMB = 0.10
#: Two openings of a wall at least this far apart.
PIER = 0.20
#: Doors: narrowest and lowest usual door.
DOOR_MIN_WIDTH = 0.70
DOOR_MIN_HEIGHT = 1.90
#: Two rooms of a floor closer than this (and not touching) leave a gap nobody can use.
MIN_GAP = 0.60
#: An upper room with more than this (m2) over nothing.
OVERHANG = 0.25
#: Below this, two rooms touch (their walls are one).
TOUCH = 1e-4

#: Every soft rule: code -> (severity, what it checks). The MCP tool description and the README
#: are made from it.
RULES: Dict[str, Tuple[str, str]] = {
    "invalid": ("error", "the house breaks a hard rule (House.validate): the executor refuses it"),
    "no_entrance": ("error", "the lowest floor has no door in an exterior wall"),
    "room_unreachable": ("error", "no door (or stair) leads to the room from the entrance"),
    "floor_unreachable": ("error", "no stair reaches the floor"),
    "room_too_small": ("warning", "a room smaller than the usual minimum of its kind (MIN_SIZE)"),
    "room_too_narrow": ("warning", "a room narrower than the usual minimum of its kind (MIN_SIZE)"),
    "span_too_long": ("warning", "a room wider than MAX_SPAN in both directions: its ceiling "
                                 "needs a beam or pillars"),
    "walls_overlap": ("warning", "two rooms closer than a wall thickness: their walls overlap"),
    "narrow_gap": ("info", "two rooms closer than MIN_GAP: a gap nobody can use"),
    "opening_near_corner": ("warning", "a door or window too close to the end of its wall"),
    "openings_too_close": ("warning", "two openings of a wall closer than PIER"),
    "door_too_narrow": ("warning", "a door narrower than DOOR_MIN_WIDTH"),
    "door_too_low": ("warning", "a door lower than DOOR_MIN_HEIGHT"),
    "door_to_void": ("warning", "a door in an exterior wall of an upper floor (nothing outside)"),
    "window_interior": ("info", "a window in an interior wall (between two rooms)"),
    "stair_blocked": ("warning", "furniture placed by hand stands on a stair, its free space "
                                 "or its opening upstairs"),
    "overhang": ("warning", "part of an upper room has no floor below it (a cantilever)"),
    "terrace_detached": ("error", "less than terrace.TOUCH metres of a terrace's inner edge lean "
                                  "on an outside wall of its floor"),
    "terrace_no_door": ("warning", "no door of its floor opens onto a terrace or balcony"),
    "terrace_no_steps": ("warning", "a deck higher than terrace.STEP_RISER above the garden has "
                                    "no steps down (steps: none, or no room for them)"),
    # a site of several buildings (docs/MULTI_BUILDING.md; the overlap of two is a hard rule)
    "buildings_too_close": ("warning", "less than siteplan.MIN_GAP between the walls of two "
                                       "buildings"),
    "roofs_overlap": ("error", "the eaves of two buildings overlap (gap < the sum of their "
                               "roof overhangs)"),
}


@dataclass
class Problem:
    code: str
    severity: str
    message: str
    es: str
    level: Optional[int] = None
    room: Optional[str] = None
    wall: Optional[str] = None
    opening: Optional[Dict] = None  # {"kind": "door"|"window", "index": i on its floor}
    stair: Optional[str] = None
    at: Optional[Tuple[float, float]] = None  # where to put a marker (world x, y)
    value: Optional[float] = None  # the number that is wrong (m, m2)
    limit: Optional[float] = None  # the rule's number
    #: in a site of several buildings: the building (its id) and, for a rule between two, the
    #: other one; ``at`` is then in the coordinates of ``building`` (site ones for two)
    building: Optional[str] = None
    other: Optional[str] = None

    @property
    def key(self) -> Tuple:
        """The same problem in two versions of the house (to tell which ones an edit added)."""
        op = (self.opening or {}).get("kind"), (self.opening or {}).get("index")
        return (self.code, self.level, self.room, self.wall, op, self.stair, self.building, self.other)

    def to_dict(self) -> Dict:
        out = {"code": self.code, "severity": self.severity, "message": self.message, "es": self.es}
        for k in ("level", "room", "wall", "opening", "stair", "value", "limit", "building", "other"):
            v = getattr(self, k)
            if v is not None:
                out[k] = round(v, 3) if isinstance(v, float) else v
        if self.at is not None:
            out["at"] = [round(float(self.at[0]), 3), round(float(self.at[1]), 3)]
        return out


def _g(v: float) -> str:
    return ("%.2f" % v).rstrip("0").rstrip(".")


def _p(code: str, en: str, es: str, **kw) -> Problem:
    return Problem(code, RULES[code][0], en, es, **kw)


# ---------------------------------------------------------------------------------------------
# rooms
# ---------------------------------------------------------------------------------------------


def _sides(room) -> Tuple[float, float]:
    """(shorter, longer) side of a room (of its box for a polygon room)."""
    w, d = float(room.width), float(room.depth)
    return min(w, d), max(w, d)


def room_sizes(house) -> List[Problem]:
    out = []
    for f in house.floors:
        for r in f.rooms:
            kind = _catalogue.kind_of(r.name, r.kind)
            area_min, side_min = MIN_SIZE.get(kind, (None, None))
            short, _ = _sides(r)
            where = dict(level=f.level, room=r.name, at=r.centre)
            if area_min is not None and r.area < area_min - 1e-6:
                out.append(_p("room_too_small",
                              "%s (%s) is %s m2: a %s is usually at least %s m2"
                              % (r.name, kind, _g(r.area), kind, _g(area_min)),
                              "%s (%s) mide %s m2: suele tener al menos %s m2"
                              % (r.name, kind, _g(r.area), _g(area_min)),
                              value=r.area, limit=area_min, **where))
            if side_min is not None and short < side_min - 1e-6:
                out.append(_p("room_too_narrow",
                              "%s (%s) is %s m wide: a %s is usually at least %s m"
                              % (r.name, kind, _g(short), kind, _g(side_min)),
                              "%s (%s) tiene %s m de ancho: suele tener al menos %s m"
                              % (r.name, kind, _g(short), _g(side_min)),
                              value=short, limit=side_min, **where))
            if short > MAX_SPAN + 1e-6:
                out.append(_p("span_too_long",
                              "%s spans %s m: its ceiling needs a beam or pillars (or a wall) "
                              "beyond %s m" % (r.name, _g(short), _g(MAX_SPAN)),
                              "%s tiene una luz de %s m: más de %s m necesita una viga o pilares "
                              "(o un tabique)" % (r.name, _g(short), _g(MAX_SPAN)),
                              value=short, limit=MAX_SPAN, **where))
    return out


def _distance(a: Sequence, b: Sequence) -> Tuple[float, Tuple[float, float]]:
    """Distance between two polygons that do not overlap, and the middle of the closest pair."""
    best = (math.inf, (0.0, 0.0))
    for poly, other in ((a, b), (b, a)):
        n = len(other)
        for p in poly:
            for i in range(n):
                q0, q1 = other[i], other[(i + 1) % n]
                dx, dy = q1[0] - q0[0], q1[1] - q0[1]
                ll = dx * dx + dy * dy
                t = 0.0 if ll < 1e-18 else max(0.0, min(1.0, ((p[0] - q0[0]) * dx + (p[1] - q0[1]) * dy) / ll))
                c = (q0[0] + dx * t, q0[1] + dy * t)
                d = math.dist(p, c)
                if d < best[0]:
                    best = (d, ((p[0] + c[0]) / 2, (p[1] + c[1]) / 2))
    return best


def room_gaps(house) -> List[Problem]:
    out = []
    for f in house.floors:
        for i, a in enumerate(f.rooms):
            for b in f.rooms[i + 1:]:
                if a.overlaps(b):
                    continue  # a hard rule
                ax0, ay0, ax1, ay1 = a.bounds
                bx0, by0, bx1, by1 = b.bounds
                if max(bx0 - ax1, ax0 - bx1, by0 - ay1, ay0 - by1) >= MIN_GAP:
                    continue
                d, mid = _distance(a.points, b.points)
                if d <= TOUCH or d >= MIN_GAP - 1e-6:
                    continue
                t = float(f.wall_thickness)
                where = dict(level=f.level, room=a.name, at=mid, value=d)
                if d < t:
                    out.append(_p("walls_overlap",
                                  "%s and %s are %s m apart: their %s m walls overlap (join them or "
                                  "move one at least %s m away)" % (a.name, b.name, _g(d), _g(t), _g(MIN_GAP)),
                                  "%s y %s están a %s m: sus paredes de %s m se solapan (júntalas o "
                                  "sepáralas al menos %s m)" % (a.name, b.name, _g(d), _g(t), _g(MIN_GAP)),
                                  limit=t, **where))
                else:
                    out.append(_p("narrow_gap",
                                  "%s and %s leave a %s m gap: too narrow to use (join them or leave "
                                  "%s m)" % (a.name, b.name, _g(d), _g(MIN_GAP)),
                                  "%s y %s dejan un hueco de %s m: demasiado estrecho (júntalas o deja "
                                  "%s m)" % (a.name, b.name, _g(d), _g(MIN_GAP)),
                                  limit=MIN_GAP, **where))
    return out


# ---------------------------------------------------------------------------------------------
# openings
# ---------------------------------------------------------------------------------------------


def _point_on(wall, u: float) -> Tuple[float, float]:
    length = wall.length or 1.0
    t = u / length
    return (wall.start[0] + (wall.end[0] - wall.start[0]) * t, wall.start[1] + (wall.end[1] - wall.start[1]) * t)


def openings(house) -> List[Problem]:
    out = []
    lowest = min(f.level for f in house.floors)
    onto: Dict[int, set] = {}  # the doors that open onto a balcony: not to the void
    for p in _terrace.placed(house):
        onto.setdefault(int(p.terrace.level), set()).update(_terrace.doors_onto(house, p))
    for f in house.floors:
        walls = f.wall_map(base_z=house.base_z(f.level))
        clear = float(f.wall_thickness) / 2 + JAMB
        names = {"door": ("door", "puerta"), "window": ("window", "ventana")}
        listed = [("door", i, d) for i, d in enumerate(f.doors)] + [("window", i, w) for i, w in enumerate(f.windows)]
        by_wall: Dict[str, List] = {}
        for kind, i, op in listed:
            w = walls.get(op.wall)
            if w is None:
                continue  # a hard rule
            en, es = names[kind]
            u0, u1 = op.span(w.length)
            where = dict(level=f.level, wall=w.id, room=w.rooms[0] if w.rooms else None,
                         opening={"kind": kind, "index": i}, at=_point_on(w, (u0 + u1) / 2))
            by_wall.setdefault(w.id, []).append((u0, u1, kind, i, where))
            edge = min(u0, w.length - u1)
            if edge < clear - 1e-6:
                out.append(_p("opening_near_corner",
                              "the %s on %s is %s m from the end of the wall: keep at least %s m "
                              "(the wall that meets it)" % (en, w.id, _g(max(edge, 0.0)), _g(clear)),
                              "la %s de %s está a %s m del final de la pared: deja al menos %s m "
                              "(la pared que llega)" % (es, w.id, _g(max(edge, 0.0)), _g(clear)),
                              value=max(edge, 0.0), limit=clear, **where))
            if kind == "door":
                if float(op.width) < DOOR_MIN_WIDTH - 1e-6:
                    out.append(_p("door_too_narrow",
                                  "the door on %s is %s m wide (at least %s m)" % (w.id, _g(op.width), _g(DOOR_MIN_WIDTH)),
                                  "la puerta de %s mide %s m de ancho (al menos %s m)" % (w.id, _g(op.width), _g(DOOR_MIN_WIDTH)),
                                  value=float(op.width), limit=DOOR_MIN_WIDTH, **where))
                if float(op.height) < DOOR_MIN_HEIGHT - 1e-6:
                    out.append(_p("door_too_low",
                                  "the door on %s is %s m high (at least %s m)" % (w.id, _g(op.height), _g(DOOR_MIN_HEIGHT)),
                                  "la puerta de %s mide %s m de alto (al menos %s m)" % (w.id, _g(op.height), _g(DOOR_MIN_HEIGHT)),
                                  value=float(op.height), limit=DOOR_MIN_HEIGHT, **where))
                if w.exterior and f.level != lowest and i not in onto.get(f.level, ()):
                    out.append(_p("door_to_void",
                                  "the door on %s (floor %d) opens to the outside, %s m above the "
                                  "ground: there is no balcony" % (w.id, f.level, _g(house.base_z(f.level))),
                                  "la puerta de %s (planta %d) da al exterior a %s m del suelo: no hay "
                                  "balcón" % (w.id, f.level, _g(house.base_z(f.level))), **where))
            elif not w.exterior:
                out.append(_p("window_interior",
                              "the window on %s is in an interior wall (between %s)" % (w.id, " and ".join(w.rooms)),
                              "la ventana de %s está en una pared interior (entre %s)" % (w.id, " y ".join(w.rooms)),
                              **where))
        for wid, items in by_wall.items():
            items.sort(key=lambda t: t[0])
            for (a0, a1, ka, ia, wa), (b0, b1, kb, ib, wb) in zip(items, items[1:]):
                gap = b0 - a1
                if gap < PIER - 1e-6:  # (overlapping: a hard rule)
                    out.append(_p("openings_too_close",
                                  "two openings of %s are %s m apart (at least %s m of wall between them)"
                                  % (wid, _g(max(gap, 0.0)), _g(PIER)),
                                  "dos huecos de %s están a %s m (deja al menos %s m de pared entre ellos)"
                                  % (wid, _g(max(gap, 0.0)), _g(PIER)),
                                  value=max(gap, 0.0), limit=PIER,
                                  **dict(wb, at=_point_on(walls[wid], (a1 + b0) / 2))))
    return out


# ---------------------------------------------------------------------------------------------
# access: doors and stairs
# ---------------------------------------------------------------------------------------------


def graph(house):
    """(entrances, links): the rooms with a door to the outside on the lowest floor, and the
    rooms each room leads to (a door in the wall they share, a stair). Nodes: (level, room)."""
    links: Dict[Tuple[int, str], set] = {}
    lowest = min(f.level for f in house.floors)
    entrances = set()

    def link(a, b):
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)

    for f in house.floors:
        walls = f.wall_map(base_z=house.base_z(f.level))
        for d in f.doors:
            w = walls.get(d.wall)
            if w is None:
                continue
            if len(w.rooms) >= 2:
                link((f.level, w.rooms[0]), (f.level, w.rooms[1]))
            elif f.level == lowest and w.rooms:
                entrances.add((f.level, w.rooms[0]))
    for p in _stairs.placed(house):
        if p.upper is not None:
            link((int(p.stair.from_level), p.stair.room), (p.stair.top, p.upper))
    return entrances, links


def reachable(house) -> Tuple[set, set]:
    """(entrances, the rooms reached from them)."""
    entrances, links = graph(house)
    seen, todo = set(entrances), sorted(entrances)
    while todo:
        for n in sorted(links.get(todo.pop(), ())):
            if n not in seen:
                seen.add(n)
                todo.append(n)
    return entrances, seen


def _floor_centre(f) -> Tuple[float, float]:
    x0, y0, x1, y1 = f.bounds()
    return ((x0 + x1) / 2, (y0 + y1) / 2)


def access(house) -> List[Problem]:
    out = []
    floors = sorted(house.floors, key=lambda f: f.level)
    entrances, seen = reachable(house)
    if not entrances:
        f = floors[0]
        return [_p("no_entrance",
                   "there is no way in: no door in an exterior wall of floor %d" % f.level,
                   "no se puede entrar: ninguna puerta en una pared exterior de la planta %d" % f.level,
                   level=f.level, at=_floor_centre(f))]
    for f in floors:
        lost = [r for r in f.rooms if (f.level, r.name) not in seen]
        if not lost:
            continue
        if len(lost) == len(f.rooms):
            out.append(_p("floor_unreachable",
                          "no stair reaches floor %d (add one: add_stair)" % f.level,
                          "ninguna escalera llega a la planta %d (añade una: add_stair)" % f.level,
                          level=f.level, at=_floor_centre(f)))
            continue
        for r in lost:
            out.append(_p("room_unreachable",
                          "no door leads to %s (floor %d): add a door to a room that can be reached"
                          % (r.name, f.level),
                          "ninguna puerta lleva a %s (planta %d): añade una puerta a una habitación "
                          "a la que se llega" % (r.name, f.level),
                          level=f.level, room=r.name, at=r.centre))
    return out


def stairs(house) -> List[Problem]:
    out = []
    for s in getattr(house, "stairs", None) or []:
        if _stairs.problem(house, s) is not None:
            continue  # a hard rule (validate)
        why = _stairs.problem(house, s, furniture=True)
        if why:
            p = _stairs.place_in_world(house, s)
            at = _geom.centroid([pt for part in p.parts for pt in part]) if p else None
            out.append(_p("stair_blocked",
                          "stair '%s' in %s: %s" % (s.id, s.room, why),
                          "escalera '%s' en %s: %s" % (s.id, s.room, why),
                          level=int(s.from_level), room=s.room, stair=s.id, at=at))
    return out


# ---------------------------------------------------------------------------------------------
# surfaces
# ---------------------------------------------------------------------------------------------


def _unsupported_point(room, below) -> Optional[Tuple[float, float]]:
    """A point of ``room`` over none of ``below`` (a grid of 0.25 m, then its centre)."""
    x0, y0, x1, y1 = room.bounds
    best = None
    steps = 0.25
    nx, ny = max(1, int((x1 - x0) / steps)), max(1, int((y1 - y0) / steps))
    cx, cy = room.centre
    for i in range(nx):
        for j in range(ny):
            p = (x0 + (i + 0.5) * (x1 - x0) / nx, y0 + (j + 0.5) * (y1 - y0) / ny)
            if room.contains(*p) and not any(b.contains(*p) for b in below):
                d = math.dist(p, (cx, cy))
                if best is None or d < best[0]:
                    best = (d, p)
    return best[1] if best else None


def surfaces(house) -> List[Problem]:
    out = []
    by_level = {f.level: f for f in house.floors}
    for f in house.floors:
        lower = by_level.get(f.level - 1)
        if lower is None:
            continue
        for r in f.rooms:
            covered = sum(_geom.overlap_area(r.points, b.points) for b in lower.rooms if _boxes_touch(r, b))
            free = r.area - covered
            if free > OVERHANG:
                at = _unsupported_point(r, lower.rooms) or r.centre
                out.append(_p("overhang",
                              "%s m2 of %s (floor %d) have no floor %d under them: a cantilever "
                              "needs a structure" % (_g(free), r.name, f.level, lower.level),
                              "%s m2 de %s (planta %d) no tienen la planta %d debajo: un voladizo "
                              "necesita estructura" % (_g(free), r.name, f.level, lower.level),
                              level=f.level, room=r.name, at=at, value=free, limit=OVERHANG))
    return out


def _boxes_touch(a, b) -> bool:
    ax0, ay0, ax1, ay1 = a.bounds
    bx0, by0, bx1, by1 = b.bounds
    return min(ax1, bx1) - max(ax0, bx0) > 1e-9 and min(ay1, by1) - max(ay0, by0) > 1e-9


# ---------------------------------------------------------------------------------------------


SIDE_ES = {"south": "sur", "north": "norte", "east": "este", "west": "oeste"}


def terraces(house) -> List[Problem]:
    out = []
    for p in _terrace.placed(house):
        t = p.terrace
        x0, y0, x1, y1 = p.legs[0].rect
        at = ((x0 + x1) / 2, (y0 + y1) / 2)
        name = ("balcony", "balcón") if t.level else ("terrace", "terraza")
        # every leg leans on the house (a plain terrace: one leg, its width)
        touch, need, side = min(((_terrace.leg_touching(house, p, g), min(_terrace.TOUCH, g.length), g.side)
                                 for g in p.legs), key=lambda e: e[0] - e[1])
        where = (" (its %s leg)" % side, " (su tramo %s)" % SIDE_ES.get(side, side)) if len(p.legs) > 1 else ("", "")
        if touch < need - 1e-6:
            out.append(_p("terrace_detached",
                          "%s %s leans on %s m of outside wall%s (at least %s m): move it (position) "
                          "or remove it" % (name[0], t.id, _g(touch), where[0], _g(need)),
                          "la %s %s se apoya en %s m de pared exterior%s (al menos %s m): muévela "
                          "(position) o quítala" % (name[1], t.id, _g(touch), where[1], _g(need)),
                          level=int(t.level), value=touch, limit=need, at=at))
        elif not _terrace.doors_onto(house, p):
            out.append(_p("terrace_no_door",
                          "no door opens onto %s %s: add one (add_door on the wall behind it)"
                          % (name[0], t.id),
                          "ninguna puerta da a la %s %s: añade una (add_door en la pared de "
                          "detrás)" % (name[1], t.id),
                          level=int(t.level), at=at))
        n = _terrace.risers(p.top)
        if not t.level and n >= 2 and p.steps is None:
            out.append(_p("terrace_no_steps",
                          "terrace %s is %s m above the garden with no steps down: set steps (auto or "
                          "a side) or lower it (height)" % (t.id, _g(p.top)),
                          "la terraza %s está a %s m sobre el jardín sin escalones: pon escalones "
                          "(steps: auto o un lado) o bájala (height)" % (t.id, _g(p.top)),
                          level=0, value=p.top, limit=_terrace.STEP_RISER, at=at))
    return out


CHECKS = (room_sizes, room_gaps, openings, access, stairs, surfaces, terraces)


def check(house) -> List[Problem]:
    """Every problem of the house (soft rules), errors first. A house that breaks a hard rule
    gets an ``invalid`` error first; the soft rules that still run on it follow."""
    out: List[Problem] = []
    try:
        house.validate()
    except ValueError as error:  # ValidationError
        out.append(_p("invalid", "the executor refuses this house: %s" % error,
                      "el ejecutor rechaza esta casa: %s" % error))
    if not house.floors or not any(f.rooms for f in house.floors):
        return out
    for rule in CHECKS:
        try:
            out.extend(rule(house))
        except (ValueError, KeyError, ZeroDivisionError, TypeError, AttributeError):
            if not out or out[0].code != "invalid":
                raise
    order = {s: i for i, s in enumerate(SEVERITIES)}
    return sorted(out, key=lambda p: (order[p.severity], p.level if p.level is not None else -1))


def check_site(plan, cache=None) -> List[Problem]:
    """Every problem of a site plan: of one building, exactly :func:`check` of its house; of
    several, each house's problems (with ``building``) and the rules between buildings.
    ``cache``: a dict id(house) -> (house, problems) to reuse the checks of unchanged houses."""
    from . import siteplan

    def one(house):
        if cache is None:
            return check(house)
        hit = cache.get(id(house))
        if hit is None or hit[0] is not house:
            hit = (house, check(house))
            cache[id(house)] = hit
        return hit[1]

    if plan.single:
        return one(plan.buildings[0].house)
    out: List[Problem] = []
    for b in plan.buildings:
        for p in one(b.house):
            q = Problem(**{k: getattr(p, k) for k in p.__dataclass_fields__})
            q.building = b.id
            out.append(q)
    for a, b in siteplan.near_pairs(plan.buildings, siteplan.MIN_GAP + 2.0):
        d = siteplan.gap(a, b)
        if d >= siteplan.MIN_GAP:
            continue
        (ax, ay), (bx, by) = a.centre(), b.centre()
        at = ((ax + bx) / 2.0, (ay + by) / 2.0)
        eaves = max(0.0, float(a.house.roof.overhang)) + max(0.0, float(b.house.roof.overhang))
        if d < eaves:
            out.append(_p("roofs_overlap",
                          "the roofs of %s and %s overlap (%s m between their walls, %s m of eaves)"
                          % (a.name, b.name, _g(max(d, 0.0)), _g(eaves)),
                          "los tejados de %s y %s se solapan (%s m entre sus muros, %s m de aleros)"
                          % (a.name, b.name, _g(max(d, 0.0)), _g(eaves)),
                          at=at, value=round(max(d, 0.0), 3), limit=round(eaves, 3),
                          building=a.id, other=b.id))
        out.append(_p("buildings_too_close",
                      "%s and %s are %s m apart (at least %s m)" % (a.name, b.name, _g(max(d, 0.0)),
                                                                 _g(siteplan.MIN_GAP)),
                      "%s y %s están a %s m (al menos %s m)" % (a.name, b.name, _g(max(d, 0.0)),
                                                             _g(siteplan.MIN_GAP)),
                      at=at, value=round(max(d, 0.0), 3), limit=siteplan.MIN_GAP,
                      building=a.id, other=b.id))
    order = {s: i for i, s in enumerate(SEVERITIES)}
    return sorted(out, key=lambda p: (order[p.severity], p.level if p.level is not None else -1))


def counts(problems: Sequence[Problem]) -> Dict[str, int]:
    return {s: sum(1 for p in problems if p.severity == s) for s in SEVERITIES}


def report(house, problems: Optional[Sequence[Problem]] = None) -> Dict:
    """``check`` as JSON: ``ok`` (no errors), ``counts`` per severity, ``problems``."""
    problems = check(house) if problems is None else problems
    c = counts(problems)
    return {"ok": c["error"] == 0, "counts": c, "problems": [p.to_dict() for p in problems]}


def added(before: Sequence[Problem], after: Sequence[Problem]) -> List[Problem]:
    """The problems of ``after`` that ``before`` did not have (what an edit caused)."""
    old = {p.key for p in before}
    return [p for p in after if p.key not in old]


def summary(problems: Sequence[Problem], lang: int = 0) -> str:
    """One line: "2 errors, 1 warning" / "2 errores, 1 aviso" / "no problems"."""
    c = counts(problems)
    if not any(c.values()):
        return "no problems" if lang == 0 else "sin problemas"
    words = ({"error": ("error", "errors"), "warning": ("warning", "warnings"), "info": ("note", "notes")},
             {"error": ("error", "errores"), "warning": ("aviso", "avisos"), "info": ("nota", "notas")})[lang]
    return ", ".join("%d %s" % (n, words[s][n != 1]) for s, n in c.items() if n)
