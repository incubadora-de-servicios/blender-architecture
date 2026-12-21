"""The houses of the JavaScript tests (web/tests/builder.test.mjs), made by the Python model.

    python3 web/tests/make_fixtures.py     # writes web/tests/fixtures/houses.json and furniture.json

For each house: its JSON (House.to_dict), its walls (House.all_walls) (the JavaScript
derives them again and must find the same ids, ends, owners and thickness) and its roof height
(House.roof_height). test_web.py checks that the file is up to date.
"""

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

from blender.interior import catalogue, layout, shapes  # noqa: E402
from blender.interior import edits as interior_edits  # noqa: E402
from blender.model import House, edits, roofs  # noqa: E402
from blender.model import stairs  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "houses.json")
#: The furniture of web/tests/furniture.test.mjs: the catalogue, the boxes of every piece, the
#: plans of furnished rooms and whether a moved piece fits (layout.RoomPlan.problem).
FURNITURE = os.path.join(HERE, "fixtures", "furniture.json")
#: The stairs of web/tests/stairs.test.mjs: the rules and the plan of every type, a digest of its
#: solids in every style, stairs in houses (where they stand, their openings, the zones the
#: furniture keeps clear of, the triangulated floors, why a moved stair does not fit).
STAIRS = os.path.join(HERE, "fixtures", "stairs.json")
#: The site of web/tests/site.test.mjs (docs/MULTI_BUILDING.md): buildings turned and moved, the
#: points of their houses in the site and in each other's coordinates, their footprints.
SITE = os.path.join(HERE, "fixtures", "site.json")


def houses():
    out = {}
    for name in ("cottage", "medieval_house", "small_house"):
        out[name] = House.load(os.path.join(REPO, "examples", name + ".json"))
    box = House.simple(width=10, depth=8)
    out["box"] = box
    split = House.simple(width=10, depth=8)
    edits.create_wall(split, "main", x=4, name="kitchen")
    edits.create_room(split, name="studio", x=10, y=2, width=3, depth=4)  # a partial shared wall
    edits.add_door(split, wall="L0_kitchen:west", position=0.5)
    edits.snap(split)
    out["split"] = split
    two = House.simple(width=9, depth=7, floors=2)
    edits.create_room(two, name="porch", side="west", width=3, depth=7)
    edits.snap(two)
    out["two_floors_west"] = two
    # polygon rooms and angled walls (docs/FREE_FORM.md)
    bay = House.load(os.path.join(REPO, "examples", "cottage.json"))
    edits.create_room(bay, name="mirador", points=[[12, 0], [14, 1.5], [14, 4.5], [12, 6]])
    edits.add_window(bay, wall="L0_mirador:e0", position=0.5, size="small")
    edits.create_wall(bay, "salon", start=[0, 1], end=[7, 5], name="rincon")
    edits.snap(bay)
    out["polygons"] = bay
    ell = House.simple(width=10, depth=8)
    edits.create_room(ell, name="wing", points=[[10, 0], [14, 0], [14, 10], [10, 10]])
    edits.create_room(ell, name="tri", points=[[0, 8], [10, 8], [5, 11]])
    edits.modify_roof(ell, type="hip")
    edits.snap(ell)
    out["hip_ell"] = ell
    return out


def build():
    data = {}
    for name, house in houses().items():
        house.validate()
        walls = [{"id": w.id, "level": w.level, "start": [round(v, 5) for v in w.start],
                  "end": [round(v, 5) for v in w.end], "rooms": list(w.rooms), "exterior": w.exterior,
                  "thickness": round(w.thickness, 5), "base": round(w.base_z, 5)}
                 for w in house.all_walls()]
        data[name] = {"house": house.to_dict(), "walls": walls, "roof_height": round(house.roof_height(), 5),
                      "roof": roofs.geometry(house).to_dict()}
    return data


def furnished():
    out = {}
    for name in ("cottage", "medieval_house"):
        h = House.load(os.path.join(REPO, "examples", name + ".json"))
        interior_edits.auto_furnish(h)
        edits.snap(h)
        out[name] = h
    h = House.load(os.path.join(REPO, "examples", "cottage.json"))
    interior_edits.auto_furnish(h)
    interior_edits.move_furniture(h, "coffee_table", room="salon", dx=0.2)  # salon: its own list
    interior_edits.set_room_kind(h, "cocina", "bathroom")
    edits.snap(h)
    out["cottage_edited"] = h
    out["polygon_rooms"] = polygon_rooms()
    return out


def polygon_rooms():
    """Furniture in polygon rooms (docs/INTERIORS.md): an L bedroom, a kitchen with a cut corner,
    an office whose longest wall is angled, an interior door on an angled shared wall."""
    h = House.simple(width=10, depth=8)
    edits.create_room(h, name="dormitorio", points=[[10, 0], [16, 0], [16, 3], [13, 3], [13, 7], [10, 7]])
    edits.create_room(h, name="cocina", points=[[0, 8], [6, 8], [6, 12], [2, 12], [0, 10]])
    edits.create_room(h, name="despacho", points=[[6, 8], [11, 8], [11, 9], [6, 13]])
    edits.add_window(h, wall="L0_cocina:e3", position=0.5, size="small")
    edits.snap(h)
    interior_edits.auto_furnish(h)
    edits.snap(h)
    return h


def rect(r):
    """A zone: a rect, or the corners of a polygon."""
    if layout.is_rect(r):
        return [round(v, 5) for v in r]
    return [[round(x, 5), round(y, 5)] for x, y in r]


def build_furniture():
    data = {"types": {t: [s.width, s.depth, s.height, s.front, s.around, s.wall]
                      for t, s in catalogue.TYPES.items()},
            "kind_types": {k: list(v) for k, v in catalogue.KIND_TYPES.items()},
            "materials": {k: v[1] for k, v in shapes.MATERIALS.items()},
            "styles": list(shapes.STYLES), "finish": {k: list(v) for k, v in shapes.FINISH.items()},
            "boxes": {}, "houses": {}}
    for t, s in catalogue.TYPES.items():
        for label, size in (("", (s.width, s.depth, s.height)),
                            ("@big", (round(s.width * 1.3, 3), round(s.depth * 0.9, 3), round(s.height * 1.1, 3)))):
            for style in shapes.STYLES:  # "bed@big" = cottage, "bed@big#medieval"...
                key = t + label + ("" if style == "cottage" else "#" + style)
                data["boxes"][key] = {"size": list(size), "boxes": [[m, list(a), list(b)] for m, a, b
                                                                    in shapes.boxes(t, *size, style)]}
    for name, h in furnished().items():
        interior = layout.furnish(h)
        plans, probes = [], []
        for plan in interior.plans:
            plans.append({"room": plan.name, "level": plan.level, "interior": rect(plan.interior),
                          "doors": [rect(r) for r, _, _ in plan.doors],
                          "windows": [[rect(r), sill] for r, sill, _, _ in plan.windows]})
            for p in plan.pieces:
                for dx, dy, turn in ((0.5, 0, 0), (-1.5, 0, 0), (0, 0.7, 0), (0, -2.0, 0), (0, 0, 90), (0.3, -0.3, 180)):
                    moved = layout.Piece(p.room, p.level, p.id, p.type, round(p.x + dx, 4), round(p.y + dy, 4),
                                         catalogue.rotation(p.rotation + turn), p.width, p.depth, p.height, p.z,
                                         p.auto, p.parent)
                    probes.append({"piece": moved.to_dict(), "problem": plan.problem(moved)})
        data["houses"][name] = {"house": h.to_dict(), "interior": interior.to_dict(), "plans": plans,
                                "probes": probes, "groups": group_probes(interior)}
    return data


def group_probes(interior):
    """Groups (layout.group / moved_group / group_problem / stays_with): every piece of a group
    (a parent: moved with its group; a child: on its own, staying in the group or not) moved and
    turned; web/tests/furniture.test.mjs checks furniture.js moveInRoom gives the same."""
    out = []
    for plan in interior.plans:
        by = {p.id: p for p in plan.pieces}
        for p in plan.pieces:
            if len(layout.group(plan.pieces, p.id)) < 2 and p.parent not in by:
                continue
            for dx, dy, turn in ((0.3, 0, 0), (-1.2, 0.4, 0), (0, 0, 90), (0.2, -0.1, 180), (0, 0, 30),
                                 (0, 1.5, 0)):
                x, y = round(p.x + dx, 4), round(p.y + dy, 4)
                rot = catalogue.rotation(p.rotation + turn)
                moved = layout.moved_group(plan.pieces, p, x, y, rot)
                parent = by.get(p.parent)
                out.append({"room": plan.name, "level": plan.level, "id": p.id, "x": x, "y": y, "rotation": rot,
                            "moved": [m.to_dict() for m in moved],
                            "problem": layout.group_problem(plan, moved),
                            "leaves": parent.id if parent and not layout.stays_with(parent, moved[0]) else None})
    return out


def _pts(pts):
    return [[round(float(v), 4) for v in p] for p in pts]


def digest(pieces):
    """A digest of a list of solids: how many, per material, the sum of every coordinate, the
    first and the last one."""
    by = {}
    total = 0.0
    for mat, bottom, top in pieces:
        by[mat] = by.get(mat, 0) + 1
        total += sum(v for p in bottom + top for v in p)
    one = lambda p: [p[0], _pts(p[1]), _pts(p[2])]  # noqa: E731
    return {"count": len(pieces), "materials": by, "sum": round(total, 3), "first": one(pieces[0]),
            "last": one(pieces[-1])}


def stair_houses():
    """Houses with stairs: every type, turned 0 / 90 / an odd angle, in a polygon room."""
    out = {}
    base = House.simple(width=10, depth=8, floors=2)
    for t, rot in (("straight", 0), ("L", 90), ("U", 180), ("spiral", 0), ("straight", 30)):
        h = House.from_dict(base.to_dict())
        if rot == 30:
            h.stairs.append(stairs.Stair(type=t, room="main", x=5.0, y=4.0, rotation=30, id="stair"))
        else:
            edits.add_stair(h, type=t, rotation=rot)
        h.validate()
        out["%s_%d" % (t, rot)] = h
    two = House.from_dict(base.to_dict())
    edits.add_stair(two, type="straight")
    edits.add_stair(two, type="spiral", width=1.0)
    edits.set_floors(two, 3)
    edits.add_stair(two, type="U", level=1)
    two.validate()
    out["three_floors"] = two
    poly = House.simple(width=10, depth=8, floors=2)
    poly.floors[0].rooms[0].set_polygon([(0, 0), (10, 0), (10, 5), (6, 8), (0, 8)])
    edits.add_stair(poly, type="L")
    poly.validate()
    out["polygon"] = poly
    return out


def build_stairs():
    data = {"rules": [], "plans": {}, "pieces": {}, "houses": {}}
    for t in stairs.TYPES:
        for rise in (2.4, 2.8, 3.2):
            for w in (stairs.WIDTH[t], 1.0):
                data["rules"].append({"type": t, "rise": rise, "width": w, "rules": stairs.rules(t, rise, w).to_dict()})
        data["plans"][t] = stairs.plan(t, 2.8, stairs.WIDTH[t]).to_dict()
        for style in shapes.STYLES:
            data["pieces"]["%s_%s" % (t, style)] = digest(stairs.pieces(stairs.plan(t, 2.8, stairs.WIDTH[t]), style))
    for name, h in stair_houses().items():
        entry = {"house": h.to_dict(), "placed": [], "zones": {}, "holes": {}, "slabs": {}, "problems": []}
        for p in stairs.placed(h):
            d = p.to_dict()
            d["pieces"] = digest(p.pieces(h.style))
            entry["placed"].append(d)
        for f in h.floors:
            for r in f.rooms:
                z = stairs.zones(h, f.level, r.name)
                if z:
                    entry["zones"]["%d:%s" % (f.level, r.name)] = [
                        [list(layout.bbox(shape)) if layout.is_rect(shape) else _pts(shape), sid] for shape, sid in z]
            holes = stairs.holes(h, f.level)
            if holes:
                entry["holes"][str(f.level)] = {k: [_pts(x) for x in v] for k, v in holes.items()}
                for r in f.rooms:
                    if r.name in holes:
                        tris = stairs.triangulate(r.points, holes[r.name])
                        entry["slabs"]["%d:%s" % (f.level, r.name)] = {
                            "triangles": len(tris), "area": round(sum(abs(stairs._cross(*t)) / 2 for t in tris), 6)}
        # moved stairs: where they fit or why not (stairs.problem without the furniture)
        for s in h.stairs:
            for dx, dy, rot in ((0.5, 0, 0), (-3.0, 0, 0), (0, -2.5, 0), (4.0, 1.0, 0), (0, 0, 90), (0, 0, 45), (20, 0, 0)):
                m = copy.copy(s)
                m.x, m.y = round(s.x + dx, 3), round(s.y + dy, 3)
                if rot:
                    m.rotation = stairs._catalogue.rotation(s.rotation + rot)
                entry["problems"].append({"stair": m.to_dict(), "problem": stairs.problem(h, m)})
        data["houses"][name] = entry
    return data


def build_site():
    sys.path.insert(0, os.path.join(REPO, "service"))
    from app import commands  # noqa: E402
    from blender.model.siteplan import SitePlan  # noqa: E402

    examples = os.path.join(REPO, "examples")
    plan = SitePlan.of(House.load(os.path.join(examples, "cottage.json")))
    plan, _ = commands.execute(plan, [
        {"action": "add_building", "side": "north"},
        {"action": "rotate_building", "by": 90},
        {"action": "add_building", "example": "small_house", "side": "east", "of": "b1", "rotation": 30},
        {"action": "create_room", "side": "west", "building": "b3"}], examples)
    points = [[0.0, 0.0], [3.5, -1.25], [12.0, 10.0]]
    out = {"site": plan.to_dict(), "buildings": []}
    for b in plan.buildings:
        out["buildings"].append({
            "id": b.id, "footprint": [round(v, 6) for v in b.house.footprint()],
            "centre": [round(v, 6) for v in b.centre()],
            "world": [[round(v, 6) for v in b.to_world(*p)] for p in points],
            "local": [[round(v, 6) for v in b.to_local(*p)] for p in points],
            # every other building's origin in its coordinates (the view's relative placement)
            "others": {o.id: [round(v, 6) for v in b.to_local(o.x, o.y)] for o in plan.buildings if o is not b}})
    out["points"] = points
    return out


#: The terraces of web/tests/terrace.test.mjs: every side, cover and railing, a balcony upstairs,
#: an L-shaped plan, terraces round the corners (L, U), raised decks and their steps, every style;
#: where each one is (its legs, its steps) and a digest of its solids.
TERRACES = os.path.join(HERE, "fixtures", "terraces.json")


def terrace_houses():
    from blender.model import terrace
    out = {}
    h = House.simple(width=10, depth=8, floors=2)
    for side, cover, rail in (("south", "none", None), ("east", "pergola", True), ("north", "roof", None),
                              ("west", "none", False)):
        edits.add_terrace(h, side=side, cover=cover, railing=rail, width=3.5, depth=2.0, position=0.4)
    edits.add_terrace(h, side="south", level=1, cover="roof", position=0.8)
    out["two_floors"] = h
    el = House.load(os.path.join(REPO, "examples", "cottage.json"))
    edits.create_room(el, name="ala", x=0, y=10, width=5, depth=4)
    edits.add_terrace(el, room="ala", side="north", depth=3.0, cover="pergola")
    out["l_plan"] = el
    # round the corners (an L and a U, mitred) and raised decks with their steps
    co = House.simple(width=12, depth=9)
    edits.add_terrace(co, side="south", wrap=["east"], height=0.6, cover="pergola", door=True)
    edits.add_terrace(co, side="west", wrap=["north", {"side": "east", "width": 3.0}], cover="roof", depth=2.0)
    out["corners"] = co
    st = House.load(os.path.join(REPO, "examples", "cottage.json"))
    edits.add_terrace(st, side="south", height=0.45, width=5.0, position=0.3)  # in front of the front door
    edits.add_terrace(st, side="west", height=0.8, steps="north", depth=3.0, position=0.25)
    edits.add_terrace(st, side="east", height=0.3, steps="none")
    edits.add_terrace(st, side="north", wrap=["west"], height=0.35, width=3.0, depth=1.5)
    out["steps"] = st
    return out


def build_terraces():
    from blender.model import terrace
    data = {"houses": {}}
    for name, h in terrace_houses().items():
        entry = {"house": h.to_dict(), "placed": [], "pieces": {}}
        for p in terrace.placed(h):
            entry["placed"].append({"id": p.terrace.id, "rect": list(p.rect), "axis": p.axis, "line": p.line,
                                    "top": p.top, "span": list(p.span),
                                    "legs": [{"side": g.side, "rect": list(g.rect), "quad": [list(q) for q in g.quad]}
                                             for g in p.legs],
                                    "steps": p.steps.to_dict() if p.steps is not None else None})
            for style in ("cottage", "medieval", "modern", "fantasy", "scandinavian"):
                entry["pieces"]["%s_%s" % (p.terrace.id, style)] = digest(terrace.pieces(h, p, style))
        data["houses"][name] = entry
    return data


def main():
    with open(FIXTURE, "w", encoding="utf-8") as handle:
        json.dump(build(), handle, indent=1, sort_keys=True)
        handle.write("\n")
    with open(FURNITURE, "w", encoding="utf-8") as handle:
        json.dump(build_furniture(), handle, indent=None, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
    with open(STAIRS, "w", encoding="utf-8") as handle:
        json.dump(build_stairs(), handle, indent=None, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
    with open(SITE, "w", encoding="utf-8") as handle:
        json.dump(build_site(), handle, indent=None, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
    with open(TERRACES, "w", encoding="utf-8") as handle:
        json.dump(build_terraces(), handle, indent=None, sort_keys=True, separators=(",", ":"))
        handle.write("\n")


if __name__ == "__main__":
    main()
