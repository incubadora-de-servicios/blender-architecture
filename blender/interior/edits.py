"""The tools of the interior (pure Python): room kinds and furniture.

Like blender/model/edits.py (which re-exports them, so the executor of the commands finds them
there): each one changes a House in place and returns a short text of what it did (None: nothing
changed), or raises ValueError with the reason.

* ``set_room_kind`` - what a room is for (kitchen, bedroom...): its automatic furniture follows.
* ``auto_furnish`` - the automatic furniture of a room or of the whole house (and the interior
  doors a room needs to be reached: a door to the neighbour it shares the longest wall with).
* ``add_furniture`` / ``move_furniture`` / ``remove_furniture`` - one piece. The first edit of
  a room keeps its automatic pieces as its own list (``Room.furniture``), so the others stay
  where they were; ``auto_furnish`` gives the room its automatic layout again. Moving, turning
  or removing a piece does the same to its group (layout.group: the pieces whose ``parent`` is
  it, and theirs), all or nothing.
* ``clear_furniture`` - an empty room, or no furniture in the house.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from ..model.house import EPS, Door, Furniture, House
from . import catalogue as cat
from . import layout

#: The kinds that set_room_kind accepts ("auto": from the room name again).
KIND_CHOICES = cat.KINDS + ("auto",)


def _rooms(h: House, room: Optional[str], level: Optional[int]):
    from ..model import edits

    if room is not None:
        return [edits.find_room(h, room, level)]
    floors = [edits.floor_at(h, level)] if level is not None else sorted(h.floors, key=lambda f: f.level)
    return [(f, r) for f in floors for r in f.rooms]


def _plan(h: House, f, r) -> layout.RoomPlan:
    return layout.room_plan(h, f, r)


def _furnish_on(h: House) -> None:
    """The house becomes furnished by an edit of one room: the other rooms stay empty (they get
    their automatic furniture with auto_furnish)."""
    if not h.furnished:
        h.furnished = True
        for f in h.floors:
            for r in f.rooms:
                r.furniture = []


def _keep(h: House, f, r) -> layout.RoomPlan:
    """The room's pieces as its own list (the automatic ones the first time); its plan."""
    _furnish_on(h)
    plan = _plan(h, f, r)
    if r.furniture is None:
        r.furniture = [_piece_of(r, p) for p in plan.pieces]
        plan.auto = False
        for p in plan.pieces:
            p.auto = False
    return plan


def _piece_of(room, p: layout.Piece) -> Furniture:
    s = cat.TYPES[p.type]
    piece = Furniture(type=p.type, x=round(p.x - float(room.x), 3), y=round(p.y - float(room.y), 3),
                      rotation=cat.rotation(p.rotation), id=p.id, parent=p.parent or None)
    for label, value, default in (("width", p.width, s.width), ("depth", p.depth, s.depth),
                                  ("height", p.height, s.height)):
        if abs(value - default) > 1e-6:
            setattr(piece, label, round(value, 3))
    return piece


def _find(h: House, item: str, room: Optional[str], level: Optional[int]):
    """(floor, room, plan, piece) of a piece: by id, else by type (the last of that type in
    the room); without a room, the only room that has it."""
    found = []
    for f, r in _rooms(h, room, level):
        plan = _plan(h, f, r) if h.furnished else None
        pieces = plan.pieces if plan else []
        exact = [p for p in pieces if p.id == item]
        typed = [p for p in pieces if p.type == item]
        if exact:
            found.append((f, r, plan, exact[0], True))
        elif typed:
            found.append((f, r, plan, typed[-1], False))
    exact = [x for x in found if x[4]]
    found = exact or found
    if not found:
        where = "room %s" % room if room else "the house"
        raise ValueError("there is no %s in %s" % (item.replace("_", " "), where))
    if len(found) > 1:
        raise ValueError("there is a %s in %s: say which room" % (
            item.replace("_", " "), ", ".join(r.name for _, r, _, _, _ in found)))
    return found[0][:4]


def _rotation(value):
    """Degrees counter-clockwise, any angle (0, 90, 180, 270 against the walls of a rectangle;
    the angle of an angled wall against it)."""
    if value is None:
        return None
    return cat.rotation(value)


def _size(spec: cat.Spec, width, depth, height) -> Tuple[float, float, float]:
    out = []
    for value, default, label in ((width, spec.width, "width"), (depth, spec.depth, "depth"),
                                  (height, spec.height, "height")):
        value = default if value is None else float(value)
        if not cat.MIN_SIZE <= value <= cat.MAX_SIZE:
            raise ValueError("the %s of a piece is %g to %g m" % (label, cat.MIN_SIZE, cat.MAX_SIZE))
        out.append(value)
    return tuple(out)


def _nearest_side(plan: layout.RoomPlan, x: float, y: float) -> str:
    if not plan.polygon:
        x0, y0, x1, y1 = plan.interior
        d = {"south": y - y0, "north": y1 - y, "west": x - x0, "east": x1 - x}
        return min(layout.SIDES, key=lambda s: (d[s], layout.SIDES.index(s)))
    return min(plan.names, key=lambda s: (round(plan.sides[s].distance(x, y), 9), plan.order(s)))


# ---------------------------------------------------------------------------
# the tools
# ---------------------------------------------------------------------------


def set_room_kind(h: House, room: str, kind: str, level: Optional[int] = None) -> Optional[str]:
    """What a room is for: living, kitchen, dining, bedroom, bathroom, hall, garage, office,
    storage, porch or other (no furniture); auto: from its name again."""
    if kind not in KIND_CHOICES:
        raise ValueError("a room is %s, not %s" % (", ".join(KIND_CHOICES), kind))
    f, r = _rooms(h, room, level)[0]
    new = None if kind == "auto" else kind
    if new == r.kind:
        return None
    r.kind = new
    return "%s: %s%s" % (r.name, cat.KIND_NAMES[cat.kind_of(r.name, r.kind)][0],
                             " (from its name)" if new is None else "")


def connect(h: House, rooms: Optional[List[Tuple[object, object]]] = None) -> List[str]:
    """Interior doors so that every room (of ``rooms``, default all) can be reached: from the
    rooms with a door to the outside (on an upper floor: its largest room, where the stairs
    would arrive), a door to each room that has none, on the longest wall it shares with a room
    that can be reached. Return the doors made ("salon-cocina")."""
    from ..model import edits

    made = []
    wanted = {(f.level, r.name) for f, r in rooms} if rooms is not None else None
    for f in sorted(h.floors, key=lambda f: f.level):
        if len(f.rooms) < 2:
            continue
        for _ in range(len(f.rooms)):
            walls = f.walls(base_z=h.base_z(f.level))
            inner = [w for w in walls if not w.exterior]
            linked = {}
            for w in inner:
                if any(d.wall == w.id for d in f.doors):
                    a, b = w.rooms
                    linked.setdefault(a, set()).add(b)
                    linked.setdefault(b, set()).add(a)
            start = {n for w in walls if w.exterior and any(d.wall == w.id for d in f.doors)
                     for n in w.rooms}
            if not start:
                start = {max(f.rooms, key=lambda r: (r.area, r.name)).name}
            reached, todo = set(start), list(start)
            while todo:
                for n in sorted(linked.get(todo.pop(), ())):
                    if n not in reached:
                        reached.add(n)
                        todo.append(n)
            lonely = [r.name for r in f.rooms if r.name not in reached
                      and (wanted is None or (f.level, r.name) in wanted)]
            best = None
            for w in inner:
                a, b = w.rooms
                if (a in reached) == (b in reached) or not ({a, b} & set(lonely)):
                    continue
                gaps = list(edits._gaps(f, w, 0.9))
                if gaps and (best is None or (w.length, w.id) > (best.length, best.id)):
                    best = w
            if best is None:
                break
            edits.add_door(h, wall=best.id)
            made.append("%s-%s" % best.rooms)
    return made


def auto_furnish(h: House, room: Optional[str] = None, level: Optional[int] = None,
                 doors: bool = True) -> str:
    """The automatic furniture of a room (or of every room): what its kind needs, where it fits
    (blender/interior/layout.py). It replaces the pieces placed by hand in those rooms. doors:
    first the interior doors a room needs to be reached."""
    targets = _rooms(h, room, level)
    if room is None:
        h.furnished = True
        for _, r in targets:
            r.furniture = None
    else:
        _furnish_on(h)
        targets[0][1].furniture = None
    made = connect(h, targets if room is not None else None) if doors else []
    plans = [_plan(h, f, r) for f, r in targets]
    pieces = sum(len(p.pieces) for p in plans)
    text = "furnished %s (%d pieces)" % (", ".join(p.name for p in plans), pieces)
    if made:
        text += "; interior doors %s" % ", ".join(made)
    missing = ["%s in %s" % (cat.name(t), p.name) for p in plans for t in p.missing]
    if missing:
        text += "; no room for: %s" % ", ".join(missing)
    return text


def clear_furniture(h: House, room: Optional[str] = None, level: Optional[int] = None) -> Optional[str]:
    """An empty room; without a room, no furniture in the house."""
    if room is None:
        if not h.furnished:
            return None
        h.furnished = False
        for f in h.floors:
            for r in f.rooms:
                r.furniture = None
        return "no furniture"
    f, r = _rooms(h, room, level)[0]
    if not h.furnished or r.furniture == []:
        return None  # (an unfurnished house has empty rooms already)
    _furnish_on(h)
    r.furniture = []
    return "%s is empty" % r.name


def _room_for(h: House, type_: str, level: Optional[int]):
    """The room of a piece given without one: the first room whose kind has that type."""
    for f, r in _rooms(h, None, level):
        if type_ in cat.KIND_TYPES.get(cat.kind_of(r.name, r.kind), ()):
            return f, r
    raise ValueError("say the room of the %s" % cat.name(type_))


def add_furniture(h: House, type: str, room: Optional[str] = None, level: Optional[int] = None,
                  x: Optional[float] = None, y: Optional[float] = None,
                  rotation: Optional[float] = None, width: Optional[float] = None,
                  depth: Optional[float] = None, height: Optional[float] = None) -> str:
    """A piece of furniture in a room: at (x, y) (its centre, in the room: from its south-west
    corner), or where it fits best (against a wall, or in the middle for a table, an island or a
    car). Without a room: the first room of a kind that has that piece (a bed: a bedroom)."""
    spec = cat.spec(type)
    size = _size(spec, width, depth, height)
    rot = _rotation(rotation)
    f, r = _rooms(h, room, level)[0] if room is not None else _room_for(h, type, level)
    plan = _keep(h, f, r)
    if len(r.furniture) >= cat.MAX_PIECES:
        raise ValueError("room %s has %d pieces already" % (r.name, len(r.furniture)))
    if (x is None) != (y is None):
        raise ValueError("give x and y, or neither")
    if x is not None:
        wx, wy = float(r.x) + float(x), float(r.y) + float(y)
        if rot is None:
            rot = plan.sides[_nearest_side(plan, wx, wy)].rotation if spec.wall else 0
        piece = plan.piece(type, wx, wy, rot, size, auto=False)
        why = plan.problem(piece)
        if why:
            raise ValueError("the %s does not fit there: %s" % (cat.name(type), why))
    else:
        piece = None
        if spec.wall:
            sides = layout.by_doors(plan)
            if rot is not None:
                sides = [s for s in plan.names if abs(plan.sides[s].rotation - rot) < 1e-6]
            piece = layout.against(plan, type, sides, layout.centred(), size=size) or \
                layout.against(plan, type, sides, layout.corner, size=size)
        if piece is None:
            rots = [rot] if rot is not None else ([0, 90] if plan.width >= plan.depth else [90, 0])
            piece = layout.free(plan, type, plan.centre, rots, size=size)
        if piece is None:
            raise ValueError("there is no room for a %s in %s" % (cat.name(type), r.name))
        piece.auto = False
    r.furniture.append(_piece_of(r, piece))
    return "a %s in %s (%s)" % (cat.name(type), r.name, piece.id)


def move_furniture(h: House, item: str, room: Optional[str] = None, level: Optional[int] = None,
                   x: Optional[float] = None, y: Optional[float] = None,
                   dx: Optional[float] = None, dy: Optional[float] = None,
                   rotation: Optional[float] = None) -> Optional[str]:
    """Move a piece (its id, or its type) to (x, y) in its room (from the room's south-west
    corner) or by (dx, dy) metres, and/or turn it to ``rotation`` degrees. Its group goes with
    it (layout.group: a bed's nightstands, a sofa's coffee table and armchairs), keeping their
    places around it (turned around its centre). The whole group must fit there, or nothing
    moves. A piece of a group moved on its own leaves the group when it ends up away from the
    piece it goes with (layout.stays_with)."""
    f, r, _, _ = _find(h, item, room, level)
    plan = _keep(h, f, r)
    piece = next((p for p in plan.pieces if p.id == item), None) or \
        [p for p in plan.pieces if p.type == item][-1]
    if (x is None) != (y is None):
        raise ValueError("give x and y, or neither")
    nx = float(r.x) + float(x) if x is not None else piece.x
    ny = float(r.y) + float(y) if y is not None else piece.y
    nx, ny = nx + float(dx or 0.0), ny + float(dy or 0.0)
    rot = _rotation(rotation)
    rot = piece.rotation if rot is None else rot
    if abs(nx - piece.x) < 1e-6 and abs(ny - piece.y) < 1e-6 and rot == piece.rotation:
        return None
    moved = layout.moved_group(plan.pieces, piece, round(nx, 4), round(ny, 4), rot)
    why = layout.group_problem(plan, moved)
    if why:
        raise ValueError("the %s does not fit there: %s" % (cat.name(piece.type), why))
    own = {p.id: p for p in r.furniture}
    head = own[piece.id]
    head.x, head.y, head.rotation = round(nx - float(r.x), 3), round(ny - float(r.y), 3), rot
    for m in moved[1:]:
        o = own[m.id]
        o.x, o.y, o.rotation = round(m.x - float(r.x), 3), round(m.y - float(r.y), 3), m.rotation
    text = "%s of %s at (%s, %s)%s" % (piece.id, r.name, _g(head.x), _g(head.y),
                                       ", turned %s" % _g(rot) if rot != piece.rotation else "")
    if len(moved) > 1:
        text += " with its %s" % ", ".join(cat.name(m.type) for m in moved[1:])
    if head.parent:
        parent = next((p for p in plan.pieces if p.id == head.parent), None)
        if parent is None or not layout.stays_with(parent, moved[0]):
            head.parent = None
            if parent is not None:
                text += "; no longer with the %s" % cat.name(parent.type)
    return text


def remove_furniture(h: House, item: str, room: Optional[str] = None,
                     level: Optional[int] = None) -> str:
    """Take a piece away (its id, or its type: the last one of that type in the room), with its
    group (layout.group: a bed's nightstands, a sofa's coffee table and armchairs)."""
    f, r, _, piece = _find(h, item, room, level)
    plan = _keep(h, f, r)
    gone = layout.group(plan.pieces, piece.id)
    ids = {p.id for p in gone}
    r.furniture[:] = [p for p in r.furniture if p.id not in ids]
    text = "removed the %s of %s" % (cat.name(piece.type), r.name)
    if len(gone) > 1:
        text += " with its %s" % ", ".join(cat.name(p.type) for p in gone[1:])
    return text


def _g(v: float) -> str:
    return ("%.2f" % float(v)).rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# after any change of the rooms (blender/model/edits.snap)
# ---------------------------------------------------------------------------


def fit(h: House) -> None:
    """The pieces of the rooms' own lists stay in their room after the room changed (a room
    made smaller, a room split): slid back inside, or dropped when the room is too small; the
    coordinates on a 1 mm grid (the JSON round trip). An unfurnished house has no lists."""
    for f in h.floors:
        for r in f.rooms:
            if not h.furnished:
                r.furniture = None
                continue
            if r.furniture is None:
                continue
            kept = []
            for p in r.furniture:
                w, d, _ = p.size()
                fw, fd = layout.extent(w, d, p.rotation)
                if fw > float(r.width) + EPS or fd > float(r.depth) + EPS:
                    continue
                p.x = round(min(float(r.width) - fw / 2, max(fw / 2, float(p.x))), 3)
                p.y = round(min(float(r.depth) - fd / 2, max(fd / 2, float(p.y))), 3)
                # a polygon room: its centre must be in the room (not in the cut-off corner)
                if r.shape is not None and not r.contains(float(r.x) + p.x, float(r.y) + p.y):
                    continue
                kept.append(p)
            r.furniture = kept
