"""The thermal envelope of the house, read from the model: surfaces, openings and junctions.

One heated zone: every room of every floor, and the attic under the roof (the default roofs
are insulated along their slopes, so the attic is inside the envelope). What the envelope is
made of comes from the construction (``construction.effective``):

* exterior walls: each exterior wall of each floor (length x floor height), minus its windows
  and doors, facing the side of its room (north, south, east or west of the model), turned by
  ``Site.north`` to a true orientation (N, NE, E, SE, S, SW, W, NW);
* the two gable ends of the roof (triangles, the exterior wall assembly);
* the roof: the plan of the top floor divided by cos(pitch); the parts of a lower floor with
  no floor above them are a flat roof (the roof assembly);
* the ground floor slab (DA DB-HE/1 table 3), and the parts of an upper floor with no floor
  below them (exposed to the outside air, the ground floor assembly);
* windows (UNE-EN ISO 10077-1, each one with its size) and doors.

Thermal bridges (DA DB-HE/3 section 3.2.1, "método simplificado con estimación de psi"): the
lengths of the junctions are measured on the model, and each kind of junction gets one
representative linear transmittance psi (W/mK) that depends on where the insulation of the
exterior walls is (outside the main layer, inside it, or none): see ``PSI``. They are values
of the order of the default values of UNE-EN ISO 14683 and of the CTE thermal bridge atlas,
chosen by us for a first estimate, not the result of a 2D calculation.
"""

from __future__ import annotations

from ..model import stairs

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import climate, thermal

#: Model directions (the side of the room the wall closes) -> azimuth in the model frame.
SIDE_AZIMUTH = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}
ORIENTATIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

#: psi (W/mK) by junction and by the position of the insulation of the exterior walls.
PSI = {
    "corner": {"outside": 0.05, "inside": 0.10, "none": 0.10},
    "ground": {"outside": 0.30, "inside": 0.45, "none": 0.45},
    "floor_slab": {"outside": 0.10, "inside": 0.60, "none": 0.50},
    "eaves": {"outside": 0.15, "inside": 0.30, "none": 0.30},
    "opening": {"outside": 0.10, "inside": 0.15, "none": 0.15},
    "partition": {"outside": 0.0, "inside": 0.10, "none": 0.0},
}
#: A timber floor between storeys does not cut the insulation of the walls.
PSI_TIMBER_FLOOR = 0.10


def orientation(azimuth: float) -> str:
    """The orientation (8 sectors of 45 degrees) of a true azimuth in degrees."""
    return ORIENTATIONS[int(((float(azimuth) % 360.0) + 22.5) // 45.0) % 8]


@dataclass
class Surface:
    kind: str  # wall, gable, roof, flat_roof, ground, exposed_floor, window, door
    element: str  # the construction element (window and door: "window" / "door")
    area: float
    u: float
    orientation: str  # N ... NW, or HZ for horizontal surfaces
    tilt: float = 90.0  # degrees from horizontal
    level: int = 0
    wall: Optional[str] = None
    rooms: Tuple[str, ...] = ()
    width: float = 0.0  # windows and doors
    height: float = 0.0
    g: float = 0.0  # windows: g_gl,n of the glazing
    frame_fraction: float = 0.0

    @property
    def h(self) -> float:
        return self.area * self.u


@dataclass
class Bridge:
    kind: str
    length: float
    psi: float

    @property
    def h(self) -> float:
        return self.length * self.psi


@dataclass
class Envelope:
    surfaces: List[Surface] = field(default_factory=list)
    bridges: List[Bridge] = field(default_factory=list)
    floor_area: float = 0.0  # useful area: the rooms of every floor, m2
    volume: float = 0.0  # inside the envelope (floors + attic), m3
    zone: str = climate.DEFAULT_ZONE
    insulation: str = "none"
    bedrooms: int = 0

    @property
    def area(self) -> float:
        """Area of the envelope that exchanges heat with the outside and the ground, m2."""
        return sum(s.area for s in self.surfaces)

    @property
    def compactness(self) -> float:
        """V/A (m3/m2), DB-HE."""
        return self.volume / self.area if self.area else 0.0

    def of(self, *kinds) -> List[Surface]:
        return [s for s in self.surfaces if s.kind in kinds]

    @property
    def h_surfaces(self) -> float:
        return sum(s.h for s in self.surfaces)

    @property
    def h_bridges(self) -> float:
        return sum(b.h for b in self.bridges)

    @property
    def h_tr(self) -> float:
        """Transmission heat transfer coefficient H_tr (W/K): sum U A + sum psi L."""
        return self.h_surfaces + self.h_bridges


def _overlap(a, b) -> float:
    ax0, ay0, ax1, ay1 = a.bounds
    bx0, by0, bx1, by1 = b.bounds
    box = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
    if box <= 0 or (not a.is_polygon and not b.is_polygon):
        return box
    from ..model import geom2d  # the model imports physics, not the other way

    return geom2d.overlap_area(a.points, b.points)  # polygon rooms


def _area(pts) -> float:
    from ..model import geom2d

    return geom2d.area(pts)


def geom_centroid(pts):
    from ..model import geom2d

    return geom2d.centroid(pts)


def azimuth(floor, wall) -> float:
    """Model azimuth (degrees clockwise from +y) of the outside of an exterior wall: its normal,
    any angle (0 north, 90 east...; the compass sides give SIDE_AZIMUTH)."""
    nx, ny = floor.outward(wall)
    return math.degrees(math.atan2(nx, ny)) % 360.0


def _side(wall_id: str) -> str:
    m = re.search(r":(north|south|east|west)", wall_id)
    return m.group(1) if m else "south"


def insulation_position(assembly) -> str:
    i, core = assembly.insulation(), assembly.core()
    if i is None:
        return "none"
    return "outside" if i < core else "inside"


def _on_segment(p, wall, eps=1e-6) -> bool:
    from ..model import geom2d

    return geom2d.on_segment(p, wall.start, wall.end, eps)


def envelope(h) -> Envelope:
    """The envelope of the house ``h`` (see the module docstring)."""
    from ..model import construction as C  # the model imports physics, not the other way

    c, site = C.effective(h), C.effective_site(h)
    env = Envelope(zone=site.resolved_zone(), insulation=insulation_position(c.exterior_wall))
    floors = sorted(h.floors, key=lambda f: f.level)
    u_wall = thermal.u_value(c.exterior_wall, "exterior_wall")
    u_roof = thermal.u_value(c.roof, "roof")
    u_exposed_floor = 1.0 / (0.17 + c.ground_floor.resistance("horizontal") + 0.04)
    north = float(site.north)
    psi = {k: v[env.insulation] for k, v in PSI.items()}
    if c.intermediate_floor.layers[c.intermediate_floor.core()].group == "wood":
        psi["floor_slab"] = PSI_TIMBER_FLOOR

    for f in floors:
        # useful floor: not the openings of the stairs (the volume keeps them: the air of a
        # stairwell is inside the envelope, the slab it lacks is a few centimetres)
        env.floor_area += f.area - stairs.opening_area(h, f.level)
        env.volume += f.area * float(f.height)
        walls = f.walls(base_z=h.base_z(f.level))
        exterior = [w for w in walls if w.exterior]
        for w in exterior:
            orient = orientation(azimuth(f, w) + north)
            gross = w.length * float(f.height)
            openings = 0.0
            for op in f.openings_for(w.id):
                area = float(op.width) * float(op.height)
                openings += area
                if op.kind == "window":
                    env.surfaces.append(Surface(
                        "window", "window", area, c.window.u_window(op.width, op.height), orient,
                        level=f.level, wall=w.id, rooms=w.rooms, width=float(op.width),
                        height=float(op.height), g=c.window.g_glazing,
                        frame_fraction=float(c.window.frame_fraction)))
                    env.bridges.append(Bridge("opening", 2 * (float(op.width) + float(op.height)), psi["opening"]))
                else:
                    env.surfaces.append(Surface("door", "door", area, float(c.door_u), orient, level=f.level,
                                                wall=w.id, rooms=w.rooms, width=float(op.width),
                                                height=float(op.height)))
                    env.bridges.append(Bridge("opening", 2 * float(op.height) + float(op.width), psi["opening"]))
            env.surfaces.append(Surface("wall", "exterior_wall", max(0.0, gross - openings), u_wall, orient,
                                        level=f.level, wall=w.id, rooms=w.rooms))
        perimeter = sum(w.length for w in exterior)
        # vertical corners: points where two exterior walls of different directions meet
        ends: Dict[Tuple[float, float], set] = {}
        for w in exterior:
            direction = round(math.atan2(w.end[1] - w.start[1], w.end[0] - w.start[0]) % math.pi, 3)
            for p in (w.start, w.end):
                ends.setdefault((round(p[0], 4), round(p[1], 4)), set()).add(direction)
        corners = sum(1 for kinds in ends.values() if len(kinds) >= 2)
        env.bridges.append(Bridge("corner", corners * float(f.height), psi["corner"]))
        # partitions that meet an exterior wall
        meets = 0
        for w in walls:
            if w.exterior:
                continue
            for p in (w.start, w.end):
                if any(_on_segment(p, e) for e in exterior):
                    meets += 1
        if meets:
            env.bridges.append(Bridge("partition", meets * float(f.height), psi["partition"]))
        if f is floors[0]:
            env.bridges.append(Bridge("ground", perimeter, psi["ground"]))
        else:
            env.bridges.append(Bridge("floor_slab", perimeter, psi["floor_slab"]))
        if f is floors[-1]:
            env.bridges.append(Bridge("eaves", perimeter, psi["eaves"]))

    # the ground floor slab
    slab = thermal.ground_slab(h)
    u_slab = thermal.slab_u(slab["b_prime"], thermal.insulation_resistance(c.ground_floor))
    env.surfaces.append(Surface("ground", "ground_floor", slab["area"], u_slab, "HZ", tilt=0.0,
                                level=floors[0].level))
    # parts of a floor with no floor above (flat roof) or below (exposed floor)
    for below, above in zip(floors, floors[1:]):
        covered = sum(_overlap(a, b) for a in below.rooms for b in above.rooms)
        if below.area - covered > 1e-3:
            env.surfaces.append(Surface("flat_roof", "roof", below.area - covered, u_roof, "HZ", tilt=0.0,
                                        level=below.level))
        if above.area - covered > 1e-3:
            env.surfaces.append(Surface("exposed_floor", "ground_floor", above.area - covered, u_exposed_floor,
                                        "HZ", tilt=0.0, level=above.level))
    # the pitched roof over the top floor and its two gable ends
    top = floors[-1]
    from ..model import roofs  # any plan and roof type (docs/FREE_FORM.md)

    if not roofs.is_legacy(h):
        geo = roofs.geometry(h, overhang=0.0)  # cut at the wall line
        flat = h.roof.type == "flat"
        slope_area = sum(f.area for f in geo.slopes)
        env.surfaces.append(Surface("roof", "roof", slope_area, u_roof, "HZ",
                                    tilt=0.0 if flat else float(h.roof.pitch), level=top.level))
        for face in geo.gables:
            nx, ny, _ = face.normal
            env.surfaces.append(Surface("gable", "exterior_wall", face.area, u_wall,
                                        orientation(math.degrees(math.atan2(nx, ny)) % 360.0 + north),
                                        level=top.level))
        for face in geo.slopes:  # the attic: the volume under each roof plane
            pts = [(x, y) for x, y, _ in face.points]
            cx, cy = geom_centroid(pts)
            nx, ny, nz = face.normal
            px, py, pz = face.points[0]
            z = pz - (nx * (cx - px) + ny * (cy - py)) / nz if abs(nz) > 1e-9 else pz
            env.volume += abs(_area(pts)) * max(0.0, z - geo.eave)
        env.bedrooms = sum(1 for f in floors for r in f.rooms
                           if re.match(r"(?i)(bedroom|dormitorio|habitacion|habitación|cuarto)", r.name))
        return env
    x0, y0, x1, y1 = h.footprint()
    width, depth = x1 - x0, y1 - y0
    pitch = math.radians(float(h.roof.pitch))
    rise = h.roof.height_for(width, depth)
    env.surfaces.append(Surface("roof", "roof", top.area / math.cos(pitch), u_roof, "HZ",
                                tilt=float(h.roof.pitch), level=top.level))
    axis = h.roof.resolved_ridge_axis(width, depth)
    span = depth if axis == "x" else width
    ends = ("east", "west") if axis == "x" else ("north", "south")
    for side in ends:
        env.surfaces.append(Surface("gable", "exterior_wall", span * rise / 2.0, u_wall,
                                    orientation(SIDE_AZIMUTH[side] + north), level=top.level))
    env.volume += width * depth * rise / 2.0
    env.bedrooms = sum(1 for f in floors for r in f.rooms
                       if re.match(r"(?i)(bedroom|dormitorio|habitacion|habitación|cuarto)", r.name))
    return env
