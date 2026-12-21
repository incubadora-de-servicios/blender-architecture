"""Layout of the environment (README sections 14 and 15), in pure Python (no bpy).

Everything the terrain and the vegetation need to know about the ground is a
function of the house model: the heights, the path from the front door, the
zones and where every tree, bush, rock, path stone and mushroom stands. It is
deterministic (same house and seed => same layout) and has no Blender
dependency, so it is tested with plain pytest; :mod:`.terrain` and
:mod:`.vegetation` only turn it into meshes.

Zones (README section 15):

* near the house -> low grass and bushes along the walls;
* rocky zone     -> rocks and little vegetation;
* forest         -> dense trees (and mushrooms under them);
* the path       -> bare earth and stepping stones, no grass.

There is no water yet, so there is no wet vegetation.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

#: Flat pad around the footprint (metres): the house never sits on a slope.
PAD = 1.2
#: Width of the path.
PATH_WIDTH = 1.25
#: The camera (shared with ``generator.setup_camera_and_light``): elevation (degrees),
#: lens and sensor (mm). The static render looks from ``VIEW_AZIMUTH`` (degrees from +X,
#: counter-clockwise); the animation orbits at the same distance and height all around
#: the house and ends there.
CAMERA_ELEVATION = 42.0
CAMERA_LENS = 50.0
CAMERA_SENSOR = 36.0
VIEW_AZIMUTH = -125.0
#: Direction (x, y) from the house to the camera of the static render.
VIEW = (math.cos(math.radians(VIEW_AZIMUTH)), math.sin(math.radians(VIEW_AZIMUTH)))

#: (top, crown radius) of each tree prototype at scale 1, metres (see assets.build_assets).
TREE_SIZE = {"tree_round": (3.6, 1.6), "tree_round_b": (4.1, 1.0), "tree_pine": (4.0, 1.4)}

#: Kinds of props, in the order of the prototypes instanced by Geometry Nodes.
KINDS = ("tree_round", "tree_round_b", "tree_pine", "bush", "rock", "rock_b", "path_stone",
         "mushroom")
TREE_KINDS = ("tree_round", "tree_round_b", "tree_pine")


# ---------------------------------------------------------------------------
# noise
# ---------------------------------------------------------------------------


def _hash(ix: int, iy: int, seed: int) -> float:
    """A number in [0, 1) for a lattice point; the same in every run and platform."""
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF) / float(0x1000000)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0 if x < edge0 else 1.0
    t = min(1.0, max(0.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def value_noise(x: float, y: float, seed: int) -> float:
    """Smooth value noise in [0, 1)."""
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = _hash(ix, iy, seed)
    b = _hash(ix + 1, iy, seed)
    c = _hash(ix, iy + 1, seed)
    d = _hash(ix + 1, iy + 1, seed)
    return (a * (1 - ux) + b * ux) * (1 - uy) + (c * (1 - ux) + d * ux) * uy


def fbm(x: float, y: float, seed: int, octaves: int = 4) -> float:
    """Fractal noise in [0, 1): a few octaves of :func:`value_noise`."""
    total, amplitude, norm = 0.0, 1.0, 0.0
    for octave in range(octaves):
        total += amplitude * value_noise(x, y, seed + 101 * octave)
        norm += amplitude
        amplitude *= 0.5
        x, y = x * 2.03 + 17.1, y * 2.03 - 9.7
    return total / norm


# ---------------------------------------------------------------------------
# the camera
# ---------------------------------------------------------------------------


def camera_distance(radius: float, aspect: float, zoom: float = 1.0) -> float:
    """Distance from the centre of the house at which its bounding sphere fits the frame.

    ``aspect`` is height / width of the image; the narrower field of view decides.
    """
    fov = 2.0 * math.atan(CAMERA_SENSOR / 2.0 / CAMERA_LENS)
    vfov = 2.0 * math.atan(math.tan(fov / 2.0) * aspect)
    return radius / math.tan(min(fov, vfov) / 2.0) * 1.25 / max(0.1, float(zoom))


def house_bounds(house) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """Box (low, high corners) of the building: footprint + roof overhang, ground to ridge."""
    x0, y0, x1, y1 = house.footprint()
    over = max(0.0, float(house.roof.overhang))
    top = float(house.total_height) + float(house.roof_height())
    return (x0 - over, y0 - over, 0.0), (x1 + over, y1 + over, top)


# ---------------------------------------------------------------------------
# the layout
# ---------------------------------------------------------------------------


def _outward(wall, floor) -> Tuple[float, float]:
    """Unit vector (x, y) out of the room of an exterior wall."""
    return floor.outward(wall)


class Layout:
    """The ground of one house: call the methods, nothing is cached in Blender."""

    def __init__(self, house):
        terrain = house.terrain
        x0, y0, x1, y1 = house.footprint()
        self.house = house
        self.seed = int(house.seed)
        self.relief = float(terrain.relief)
        self.footprint = (x0, y0, x1, y1)
        self.centre = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
        self.pad = (x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD)
        self.margin = float(house.terrain_margin)
        #: Half the side of the detailed terrain (never smaller than the house + margin).
        self.half = max(float(terrain.size), max(x1 - x0, y1 - y0) + 2 * self.margin) / 2.0
        #: Radius around the centre where there are grass blades and props.
        self.garden = min(self.half - 1.0,
                          max(x1 - x0, y1 - y0) / 2.0 + PAD + self.margin + 3.0)
        self.door = self._front_door()
        self.path = self._path() if terrain.path and self.door else []
        # The ring the camera orbits on (horizontal radius, height): framed for a square
        # image, the closest the camera ever gets, so wider images are only safer.
        lo, hi = house_bounds(house)
        radius = max(math.dist(lo, hi) / 2.0, 1.0)
        distance = camera_distance(radius, aspect=1.0)
        elevation = math.radians(CAMERA_ELEVATION)
        self.orbit_radius = distance * math.cos(elevation)
        self.orbit_height = (lo[2] + hi[2]) / 2.0 + distance * math.sin(elevation)

    # -- distances and masks -------------------------------------------------
    def pad_distance(self, x: float, y: float) -> float:
        px0, py0, px1, py1 = self.pad
        dx = max(px0 - x, 0.0, x - px1)
        dy = max(py0 - y, 0.0, y - py1)
        return math.hypot(dx, dy)

    def centre_distance(self, x: float, y: float) -> float:
        return math.hypot(x - self.centre[0], y - self.centre[1])

    def path_distance(self, x: float, y: float) -> float:
        best = math.inf
        for (ax, ay), (bx, by) in zip(self.path, self.path[1:]):
            vx, vy = bx - ax, by - ay
            length2 = vx * vx + vy * vy or 1e-9
            t = min(1.0, max(0.0, ((x - ax) * vx + (y - ay) * vy) / length2))
            best = min(best, math.hypot(x - ax - t * vx, y - ay - t * vy))
        return best

    def path_mask(self, x: float, y: float) -> float:
        """1 on the path, 0 off it, with a soft edge."""
        if not self.path:
            return 0.0
        d = self.path_distance(x, y)
        return 1.0 - smoothstep(PATH_WIDTH / 2.0 - 0.2, PATH_WIDTH / 2.0 + 0.25, d)

    def near_house(self, x: float, y: float) -> float:
        return 1.0 - smoothstep(0.0, 5.0, self.pad_distance(x, y))

    def rocky(self, x: float, y: float) -> float:
        n = fbm(x / 11.0 + 31.7, y / 11.0 - 12.3, self.seed + 7, 3)
        return smoothstep(0.56, 0.72, n) * smoothstep(3.0, 6.0, self.pad_distance(x, y))

    def forest(self, x: float, y: float) -> float:
        n = fbm(x / 16.0 - 5.1, y / 16.0 + 8.9, self.seed + 13, 3)
        return smoothstep(0.45, 0.62, n) * smoothstep(4.0, 9.0, self.pad_distance(x, y))

    def grass(self, x: float, y: float) -> float:
        """Density of grass blades in [0, 1]."""
        if self.pad_distance(x, y) < 0.15:
            return 0.0
        far = 1.0 - smoothstep(self.garden - 7.0, self.garden, self.centre_distance(x, y))
        return far * (1.0 - self.path_mask(x, y)) * (1.0 - 0.85 * self.rocky(x, y))

    def height(self, x: float, y: float) -> float:
        """Terrain height: gentle hills, flat under the house, lower along the path."""
        if self.relief <= 0.0:
            return 0.0
        h = self.relief * fbm(x / 14.0, y / 14.0, self.seed, 4)
        h += 0.35 * self.relief * self.rocky(x, y) * fbm(x / 2.5, y / 2.5, self.seed + 3, 2)
        h *= smoothstep(1.0, 9.0, self.pad_distance(x, y))
        edge = max(abs(x - self.centre[0]), abs(y - self.centre[1]))
        h *= 1.0 - smoothstep(self.half * 0.8, self.half, edge)
        return h * (1.0 - 0.6 * self.path_mask(x, y))

    # -- the front door and the path -----------------------------------------
    def _front_door(self) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
        """(point on the outer face of the first exterior door, outward direction)."""
        try:
            ground = min(self.house.floors, key=lambda f: f.level)
        except ValueError:
            return None
        walls = ground.wall_map()
        for door in ground.doors:
            wall = walls.get(door.wall)
            if wall is None or not wall.exterior:
                continue
            u0, u1 = door.span(wall.length)
            t = (u0 + u1) / 2.0 / wall.length
            sx, sy = wall.start
            ex, ey = wall.end
            ox, oy = _outward(wall, ground)
            half = float(wall.thickness) / 2.0
            return ((sx + (ex - sx) * t + ox * half, sy + (ey - sy) * t + oy * half), (ox, oy))
        return None

    def _path(self) -> List[Tuple[float, float]]:
        """A meandering line from the door to the edge of the terrain."""
        (x, y), (ox, oy) = self.door
        rng = random.Random(self.seed * 31 + 5)
        heading = math.atan2(oy, ox)
        bend = rng.uniform(-0.6, 0.6)
        phase = rng.uniform(0.0, 2 * math.pi)
        x, y = x + ox * 0.2, y + oy * 0.2
        from ..model import terrace as _terrace  # a deck in front of the door: the path starts past it
        for p in _terrace.placed(self.house):
            if int(p.terrace.level) != 0:
                continue
            if p.steps is not None and p.steps.door:  # its steps in line with the door: from their foot
                x, y = p.steps.foot[0] + ox * 0.2, p.steps.foot[1] + oy * 0.2
                break
            if any(x0 - 0.3 <= x <= x1 + 0.3 and y0 - 0.3 <= y <= y1 + 0.3 for x0, y0, x1, y1 in (g.rect for g in p.legs)):
                x, y = x + ox * float(p.terrace.depth), y + oy * float(p.terrace.depth)
        points = [(x, y)]
        for step in range(1, 400):
            # straight out of the door, then a slow S
            turn = smoothstep(2.0, 6.0, step) * (bend + 0.45 * math.sin(step * 0.22 + phase))
            angle = heading + turn
            x, y = x + math.cos(angle), y + math.sin(angle)
            points.append((x, y))
            if max(abs(x - self.centre[0]), abs(y - self.centre[1])) > self.half - 0.5:
                break
        return points

    # -- props ------------------------------------------------------------------
    def _free(self, x, y, taken, gap) -> bool:
        return all(math.hypot(x - a, y - b) >= gap for a, b in taken)

    def _in_view(self, x: float, y: float) -> bool:
        """In front of the house on the side of the static camera: its foreground stays a lawn."""
        dx, dy = x - self.centre[0], y - self.centre[1]
        length = math.hypot(dx, dy) or 1.0
        facing = (dx * VIEW[0] + dy * VIEW[1]) / length
        return facing > 0.45 and self.pad_distance(x, y) < self.margin + 6.0

    def hides_house(self, x: float, y: float, kind: str, scale: float) -> bool:
        """Would a tree here hide the house or the flat pad around it from the orbit?

        The worst camera is the one right behind the tree; the tree is fine when its top
        stays under the line from that camera to the nearest edge of the pad (so the
        walls, the doorstep and the bushes along them are in sight). This clears a ring
        all around the house, wider for taller trees, from wherever the camera looks.
        """
        distance = self.centre_distance(x, y)
        if distance >= self.orbit_radius:
            return False  # behind (below) the camera, never between it and the house
        top, crown = TREE_SIZE.get(kind, (4.0, 1.5))
        gap = self.pad_distance(x, y)  # from the tree to the edge of the pad
        reach = self.orbit_radius - (distance - gap)  # from the pad to the camera
        sight = self.orbit_height * max(0.0, gap - crown * scale) / max(reach, 1e-6)
        return self.height(x, y) + top * scale > sight

    def trees(self) -> List[Dict]:
        """The trees: the ones placed by hand (``terrain.trees``, exactly where they are), or,
        without that list, exactly ``house.tree_count`` automatic trees (:meth:`auto_trees`).

        A hand-placed tree whose kind or scale is not given gets them from the seed and its index
        (the same every time). A tree on the house (inside its footprint) is not planted.
        """
        placed = self.house.terrain.trees
        if placed is None:
            return self.auto_trees(int(self.house.tree_count))
        out = []
        for index, tree in enumerate(placed):
            x, y = float(tree.x), float(tree.y)
            if self.inside_house(x, y):
                continue
            rng = random.Random(self.seed * 7919 + 31 * index + 5)
            pine = rng.random() < 0.2 + 0.45 * self.forest(x, y)
            kind = tree.kind or ("tree_pine" if pine else ("tree_round", "tree_round_b")[rng.random() < 0.5])
            scale = float(tree.scale) if tree.scale is not None else rng.uniform(0.8, 1.3)
            out.append(self._prop(kind, x, y, scale, rng))
        return out

    def inside_house(self, x: float, y: float, margin: float = 0.2) -> bool:
        """Is (x, y) on a room of any floor (or within ``margin`` of one)?"""
        return any(room.contains(x, y, margin) for floor in self.house.floors for room in floor.rooms)

    def auto_trees(self, count: int, taken: Optional[List[Tuple[float, float]]] = None) -> List[Dict]:
        """``count`` trees where the garden puts them, denser in the forest zones (``taken``: places
        already used, e.g. by trees placed by hand).

        None hides the house from the orbiting camera (:meth:`hides_house`) and none
        stands in the foreground of the static view, unless the garden is too small for
        that many trees (last pass).
        """
        count = max(0, int(count))
        rng = random.Random(self.seed * 7919 + 17)
        reach = self.garden
        out, taken = [], list(taken or [])
        for strict, keep_view in ((True, True), (False, True), (False, False)):
            for _ in range(6000):
                if len(out) >= count:
                    break
                x = self.centre[0] + rng.uniform(-reach, reach)
                y = self.centre[1] + rng.uniform(-reach, reach)
                if self.centre_distance(x, y) > reach or self.pad_distance(x, y) < 2.6:
                    continue
                if self.path and self.path_distance(x, y) < 1.8:
                    continue
                if not self._free(x, y, taken, 2.6 if strict else 2.2):
                    continue
                if strict and rng.random() > 0.12 + 0.88 * self.forest(x, y):
                    continue
                pine = rng.random() < 0.2 + 0.45 * self.forest(x, y)
                kind = "tree_pine" if pine else ("tree_round", "tree_round_b")[rng.random() < 0.5]
                scale = rng.uniform(0.8, 1.3)
                if keep_view and (self._in_view(x, y) or self.hides_house(x, y, kind, scale)):
                    continue
                taken.append((x, y))
                out.append(self._prop(kind, x, y, scale, rng))
        return out

    def bushes(self) -> List[Dict]:
        """Bushes along the walls, not in front of the door."""
        rng = random.Random(self.seed * 131 + 3)
        x0, y0, x1, y1 = self.footprint
        off = 0.75
        ring = [((x0 - off, y0 - off), (x1 + off, y0 - off)), ((x1 + off, y0 - off), (x1 + off, y1 + off)),
                ((x1 + off, y1 + off), (x0 - off, y1 + off)), ((x0 - off, y1 + off), (x0 - off, y0 - off))]
        out = []
        for (ax, ay), (bx, by) in ring:
            length = math.hypot(bx - ax, by - ay)
            steps = max(1, int(length / 1.7))
            for i in range(steps):
                t = (i + rng.uniform(0.2, 0.8)) / steps
                x, y = ax + (bx - ax) * t, ay + (by - ay) * t
                if self.door and math.hypot(x - self.door[0][0], y - self.door[0][1]) < 1.9:
                    continue
                if self.path and self.path_distance(x, y) < 1.2:
                    continue
                if rng.random() < 0.45:
                    out.append(self._prop("bush", x, y, rng.uniform(0.7, 1.15), rng))
        return out

    def rocks(self) -> List[Dict]:
        """``terrain.rocks`` rocks, mostly in the rocky zones."""
        count = max(0, int(self.house.terrain.rocks))
        rng = random.Random(self.seed * 977 + 11)
        reach = self.garden
        out = []
        for _ in range(8000):
            if len(out) >= count:
                break
            x = self.centre[0] + rng.uniform(-reach, reach)
            y = self.centre[1] + rng.uniform(-reach, reach)
            if self.centre_distance(x, y) > reach or self.pad_distance(x, y) < 1.5:
                continue
            if self.path and self.path_distance(x, y) < 1.2:
                continue
            if rng.random() > 0.1 + 0.9 * self.rocky(x, y):
                continue
            kind = ("rock", "rock_b")[rng.random() < 0.5]
            out.append(self._prop(kind, x, y, rng.uniform(0.5, 1.4), rng))
        return out

    def path_stones(self) -> List[Dict]:
        """Flat stepping stones along the path."""
        rng = random.Random(self.seed * 53 + 29)
        out = []
        travelled = 0.0
        for (ax, ay), (bx, by) in zip(self.path, self.path[1:]):
            length = math.hypot(bx - ax, by - ay)
            if self.centre_distance(bx, by) > self.garden + 2.0:
                break
            while travelled < length:
                t = travelled / length
                nx, ny = -(by - ay) / length, (bx - ax) / length
                side = rng.uniform(-0.25, 0.25)
                x, y = ax + (bx - ax) * t + nx * side, ay + (by - ay) * t + ny * side
                out.append(self._prop("path_stone", x, y, rng.uniform(0.8, 1.2), rng))
                travelled += rng.uniform(0.6, 0.85)
            travelled -= length
        return out

    def mushrooms(self, trees: List[Dict]) -> List[Dict]:
        """A few mushrooms under the trees of the forest."""
        rng = random.Random(self.seed * 389 + 7)
        out = []
        for tree in trees:
            if self.forest(tree["x"], tree["y"]) < 0.3:
                continue
            for _ in range(rng.randint(0, 3)):
                a, r = rng.uniform(0, 2 * math.pi), rng.uniform(0.7, 1.6) * tree["scale"]
                x, y = tree["x"] + math.cos(a) * r, tree["y"] + math.sin(a) * r
                if self.path and self.path_distance(x, y) < 0.9:
                    continue
                out.append(self._prop("mushroom", x, y, rng.uniform(0.7, 1.3), rng))
        return out

    def forest_belt(self) -> List[Dict]:
        """The woods around the garden, denser in the forest zones; none hides the house."""
        rng = random.Random(self.seed * 4421 + 23)
        step = 3.2
        out = []
        count = int(2 * self.half / step)
        for i in range(count + 1):
            for j in range(count + 1):
                x = self.centre[0] - self.half + i * step + rng.uniform(-1.3, 1.3)
                y = self.centre[1] - self.half + j * step + rng.uniform(-1.3, 1.3)
                if self.centre_distance(x, y) < self.garden + 1.5:
                    continue
                if max(abs(x - self.centre[0]), abs(y - self.centre[1])) > self.half - 1.0:
                    continue
                if self.path and self.path_distance(x, y) < 2.0:
                    continue
                if rng.random() > 0.3 + 0.7 * self.forest(x, y):
                    continue
                pine = rng.random() < 0.35 + 0.4 * self.forest(x, y)
                kind = "tree_pine" if pine else ("tree_round", "tree_round_b")[rng.random() < 0.5]
                scale = rng.uniform(0.9, 1.5)
                if self.hides_house(x, y, kind, scale):
                    continue
                out.append(self._prop(kind, x, y, scale, rng))
        return out

    def props(self) -> List[Dict]:
        trees = self.trees()
        return trees + self.bushes() + self.rocks() + self.path_stones() + self.mushrooms(trees)

    def _prop(self, kind, x, y, scale, rng) -> Dict:
        return {
            "kind": kind,
            "x": x,
            "y": y,
            "z": self.height(x, y),
            "scale": scale,
            "rotation": rng.uniform(0.0, 2 * math.pi),
            "tint": rng.random(),
        }
