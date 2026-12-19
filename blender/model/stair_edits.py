"""The tools of the stairs (pure Python): add_stair, move_stair, remove_stair, set_stair_type.

Like blender/interior/edits.py (re-exported by blender/model/edits.py, so the executor of the
commands finds them there): each one changes a House in place and returns a short text of what
it did, or raises ValueError with the reason. A stair always fits (blender/model/stairs.py
``problem``): inside its room, clear of the doors, the other stairs and the furniture placed by
hand, its opening inside one room of the floor above. The automatic furniture moves out of the
way by itself (layout.RoomPlan.blocked). Stairs are never added by themselves: adding a floor
adds no stair (``add_stair`` is explicit, and without a room or a position it finds where one
fits).
"""

from __future__ import annotations

import copy
from typing import List, Optional

from . import stairs as st
from .house import House
from .stairs import Stair

#: Where a stair is looked for when no room is given: a hall first, then a living room, then
#: the other rooms (the largest first).
PREFERRED = ("hall", "living")


def _g(v: float) -> str:
    return ("%.2f" % float(v)).rstrip("0").rstrip(".")


def _type(value) -> str:
    words = {"straight": "straight", "recta": "straight", "l": "L", "u": "U", "spiral": "spiral",
             "caracol": "spiral", "helical": "spiral"}
    key = str(value).strip()
    t = words.get(key.lower(), key)
    if t not in st.TYPES:
        raise ValueError("unknown stair type %r: the types are %s" % (value, ", ".join(st.TYPES)))
    return t


def _width(value) -> Optional[float]:
    if value is None:
        return None
    v = round(float(value), 3)
    if not st.MIN_WIDTH <= v <= st.MAX_WIDTH:
        raise ValueError("a stair is %g to %g m wide, not %s" % (st.MIN_WIDTH, st.MAX_WIDTH, _g(v)))
    return v


def find(h: House, item: Optional[str] = None) -> Stair:
    """A stair by its id (or its type: the last of that type); without one: the only stair."""
    if not h.stairs:
        raise ValueError("the house has no stairs")
    if item is None or item == "":
        if len(h.stairs) > 1:
            raise ValueError("which stair? %s" % ", ".join(s.id for s in h.stairs))
        return h.stairs[0]
    for s in h.stairs:
        if s.id == item:
            return s
    try:
        t = _type(item)
    except ValueError:
        t = None
    found = [s for s in h.stairs if s.type == t]
    if found:
        return found[-1]
    raise ValueError("there is no stair %r; the stairs are %s" % (item, ", ".join(s.id for s in h.stairs)))


def _rooms_to_try(h: House, level: int) -> List:
    from ..interior import catalogue as cat

    f = h.floor(level)
    order = lambda r: (PREFERRED.index(cat.kind_of(r.name, r.kind)) if cat.kind_of(r.name, r.kind) in PREFERRED  # noqa: E731
                       else len(PREFERRED), -float(r.area), r.name)
    return sorted(f.rooms, key=order)


def _levels(h: House) -> List[int]:
    return sorted(f.level for f in h.floors)


def _where(s: Stair) -> str:
    return "%s (floor %d -> %d)" % (s.room, s.from_level, s.top)


def add_stair(h: House, type: str = "straight", room: Optional[str] = None, level: Optional[int] = None,
              x: Optional[float] = None, y: Optional[float] = None, rotation: Optional[float] = None,
              width: Optional[float] = None) -> str:
    """A stair of ``type`` in ``room`` (floor ``level``) up to the next floor: at x, y (its
    centre, metres from the room's south-west corner) or, without them, where it fits best."""
    from . import edits

    t, w = _type(type), _width(width)
    levels = _levels(h)
    if len(levels) < 2:
        raise ValueError("a stair needs a floor above: add a floor first")
    if room is not None:
        f, r = edits.find_room(h, room, level)
        rooms = [(f.level, r)]
    else:
        lv = levels[0] if level is None else int(level)
        edits.floor_at(h, lv)
        rooms = [(lv, r) for r in _rooms_to_try(h, lv)]
    if rooms and rooms[0][0] == levels[-1]:
        raise ValueError("floor %d is the top floor: there is no floor above to climb to" % rooms[0][0])
    if len(h.stairs) >= st.MAX_STAIRS:
        raise ValueError("at most %d stairs in a house" % st.MAX_STAIRS)
    from ..interior import catalogue as cat

    stair = Stair(type=t, room="", width=w, id=st.new_id(h))
    why = None
    for lv, r in rooms:
        stair.room, stair.from_level, stair.to_level = r.name, lv, lv + 1
        if x is not None or y is not None:
            if x is None or y is None:
                raise ValueError("give both x and y (or neither: where it fits best)")
            stair.x, stair.y = round(float(x), 3), round(float(y), 3)
            stair.rotation = cat.rotation(rotation or 0)
            why = st.problem(h, stair, furniture=True)
            if why:
                raise ValueError("the %s does not fit there: %s" % (st.name(t), why))
            break
        turns = [cat.rotation(rotation)] if rotation is not None else [0, 90, 180, 270]
        found = st.place(h, stair, turns)
        if found is not None:
            stair = found
            break
        why = "it fits nowhere in %s" % r.name
    else:
        raise ValueError("the %s does not fit: %s" % (st.name(t), why or "no room"))
    h.stairs.append(stair)
    return "added a %s in %s at %s, %s m" % (st.name(t), _where(stair), _g(stair.x), _g(stair.y))


def move_stair(h: House, item: Optional[str] = None, x: Optional[float] = None, y: Optional[float] = None,
               dx: Optional[float] = None, dy: Optional[float] = None, rotation: Optional[float] = None,
               room: Optional[str] = None) -> Optional[str]:
    """Move a stair to x, y of its room (or of ``room``, on the same floor) or by dx, dy, and/or
    turn it (degrees counter-clockwise)."""
    from ..interior import catalogue as cat
    from . import edits

    s = find(h, item)
    moved = copy.copy(s)
    if room is not None and room != s.room:
        _, r = edits.find_room(h, room, s.from_level)
        moved.room = r.name
        if x is None and y is None and dx is None and dy is None:
            found = st.place(h, moved, [cat.rotation(rotation if rotation is not None else s.rotation)] +
                             [a for a in (0, 90, 180, 270) if rotation is None and a != s.rotation])
            if found is None:
                raise ValueError("the %s does not fit in %s" % (st.name(s.type), r.name))
            moved = found
    if x is not None:
        moved.x = float(x)
    if y is not None:
        moved.y = float(y)
    if dx is not None:
        moved.x = float(moved.x) + float(dx)
    if dy is not None:
        moved.y = float(moved.y) + float(dy)
    if rotation is not None:
        moved.rotation = cat.rotation(rotation)
    moved.x, moved.y = round(float(moved.x), 3), round(float(moved.y), 3)
    if (moved.x, moved.y, moved.rotation, moved.room) == (s.x, s.y, s.rotation, s.room):
        return None
    why = st.problem(h, moved, furniture=True)
    if why:
        raise ValueError("the %s cannot go there: %s" % (st.name(s.type), why))
    h.stairs[h.stairs.index(s)] = moved
    text = "moved the %s to %s, %s m in %s" % (st.name(s.type), _g(moved.x), _g(moved.y), moved.room)
    if moved.rotation != s.rotation:
        text += ", turned %s deg" % _g(moved.rotation)
    return text


def remove_stair(h: House, item: Optional[str] = None) -> str:
    s = find(h, item)
    h.stairs.remove(s)
    return "removed the %s of %s" % (st.name(s.type), _where(s))


def set_stair_type(h: House, type: str, item: Optional[str] = None, width: Optional[float] = None) -> Optional[str]:
    """Another type (and/or width) for a stair: where it is (the same centre and turn) if it
    fits there, else where it fits best in its room."""
    s = find(h, item)
    t = _type(type)
    w = _width(width) if width is not None else (s.width if t == s.type else None)
    if t == s.type and w == s.width:
        return None
    changed = copy.copy(s)
    changed.type, changed.width = t, w
    note = ""
    if st.problem(h, changed, furniture=True):
        turns = [s.rotation] + [a for a in (0, 90, 180, 270) if a != s.rotation]
        found = st.place(h, changed, turns)
        if found is None:
            raise ValueError("a %s does not fit in %s" % (st.name(t), s.room))
        changed, note = found, " (moved to %s, %s m to fit)" % (_g(found.x), _g(found.y))
    h.stairs[h.stairs.index(s)] = changed
    return "the stair of %s is now a %s%s" % (s.room, st.name(t), note)


def fit(h: House) -> None:
    """After any change of the rooms or floors (blender/model/edits.snap): a stair whose floors
    or room are gone goes too; positions on a 1 mm grid. A stair that no longer fits (a room
    made too small) is refused by House.validate."""
    kept = []
    for s in h.stairs:
        try:
            f, top = h.floor(int(s.from_level)), h.floor(s.top)
        except KeyError:
            continue
        if top is None or not any(r.name == s.room for r in f.rooms):
            continue
        s.x, s.y = round(float(s.x), 3), round(float(s.y), 3)
        kept.append(s)
    h.stairs[:] = kept
