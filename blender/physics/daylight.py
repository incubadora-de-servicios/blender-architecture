"""Natural light of every room: the average daylight factor (pure Python, an ESTIMATE).

Average daylight factor of a side-lit room (BRE "Site layout planning for daylight and
sunlight", BR 209, 2011, appendix C; the formula of BS 8206-2:2008 for an overcast sky):

    DF = T A_w theta / (A (1 - R^2))      (%)

* ``A_w``: glazed area of the windows of the room (window area x (1 - frame fraction));
* ``T``: diffuse light transmittance of the glazing with dirt: the light transmittance at normal
  incidence of the glazing (UNE-EN 410, typical values in ``materials.GLAZINGS``) x 0.91
  (diffuse / normal) x 0.92 (maintenance, vertical glazing in a clean area);
* ``theta``: the angle of visible sky from the centre of the window, 90 degrees minus the angle
  of the obstructions in front of it (``Site.obstruction``, 0 by default: an open site);
* ``A``: total area of the room surfaces (floor, ceiling, walls with their windows);
* ``R``: their area-weighted mean reflectance, from the inner finish of each surface
  (``REFLECTANCE``, typical values of light painted plaster, tiles, wood...; glass 0.1).

Recommended minimum average daylight factors (BS 8206-2:2008, BRE 209): kitchens 2 %, living
rooms 1.5 %, bedrooms 1 % (bathrooms, halls, stores: none). UNE-EN 17037:2019 (which replaced
BS 8206-2) asks for an illuminance over a share of the room and of the daylight hours, which
depends on the climate of the place; the average daylight factor is used here as its usual
first proxy. The CTE has no daylight requirement for dwellings (DB-HE 3 only regulates the
lighting installation of other uses).

Limitations: one value per room (no distribution, no uniformity, no "no-sky line"), overcast
sky only, no shading by the eaves or by the reveals of thick walls, windows on one wall per
room count the same as on two.
"""

from __future__ import annotations

import re
from typing import Dict

from .acoustics import BEDROOM, NOT_PROTECTED
from .materials import GLAZINGS

DIFFUSE = 0.91  # diffuse / normal transmittance
MAINTENANCE = 0.92  # dirt on vertical glazing, clean area
EXTERNAL = 10000.0  # lux, a typical overcast sky, for the average illuminance shown
#: Reflectance of the inner finish of a surface, by material (light painted where it is plaster).
REFLECTANCE = {
    "gypsum_plaster": 0.70, "lime_plaster": 0.70, "mortar": 0.60, "plasterboard": 0.70,
    "ceramic_tile": 0.40, "concrete": 0.35, "concrete_reinforced": 0.35, "limestone": 0.45,
    "granite": 0.30, "sandstone": 0.40, "slate": 0.15, "brick_solid": 0.30, "brick_perforated": 0.30,
    "brick_hollow": 0.30, "softwood": 0.40, "hardwood": 0.30, "osb": 0.35, "roof_tile": 0.30,
    "mineral_wool": 0.60, "wood_fibre": 0.40, "eps": 0.80, "xps": 0.60, "pur": 0.70,
    "bitumen": 0.10, "vapour_barrier": 0.50, "gravel": 0.25,
}
GLASS, DOOR = 0.10, 0.30
KITCHEN = re.compile(r"(?i)(cocina|kitchen)")
TARGETS = {"kitchen": 2.0, "living": 1.5, "bedroom": 1.0}


def kind(name: str) -> str:
    if KITCHEN.search(name):
        return "kitchen"
    if BEDROOM.search(name):
        return "bedroom"
    if NOT_PROTECTED.search(name):
        return "other"
    return "living"


def transmittance(glazing: str) -> float:
    return GLAZINGS[glazing]["tv"] * DIFFUSE * MAINTENANCE


def average_df(t: float, glazed: float, theta: float, area: float, r: float) -> float:
    """BRE average daylight factor, in % (theta in degrees)."""
    return t * glazed * theta / (area * (1.0 - r * r))


def study(h) -> Dict:
    from ..model import construction as C

    c, site = C.effective(h), C.effective_site(h)
    obstruction = 0.0 if site.obstruction is None else float(site.obstruction)
    theta = 90.0 - obstruction
    t = transmittance(c.window.glazing)
    frame = float(c.window.frame_fraction)
    floors = sorted(h.floors, key=lambda f: f.level)
    top = floors[-1].level

    def inner(assembly, from_end=True):
        layers = list(reversed(assembly.layers)) if from_end else list(assembly.layers)
        return REFLECTANCE.get(layers[0].material, 0.5)

    rooms = []
    for f in floors:
        height = float(f.height)
        walls = [w for w in f.walls(base_z=h.base_z(f.level))]
        for room in f.rooms:
            mine = [w for w in walls if room.name in w.rooms]
            windows = [op for w in mine if w.exterior for op in f.openings_for(w.id) if op.kind == "window"]
            doors = [op for op in f.doors if any(op.wall == w.id for w in mine)]
            window_area = sum(float(o.width) * float(o.height) for o in windows)
            door_area = sum(float(o.width) * float(o.height) for o in doors)
            glazed = window_area * (1.0 - frame)
            outer = sum(w.length for w in mine if w.exterior) * height
            inner_walls = sum(w.length for w in mine if not w.exterior) * height
            floor_r = inner(c.ground_floor) if f is floors[0] else inner(c.intermediate_floor)
            ceiling_r = inner(c.roof) if f.level == top else inner(c.intermediate_floor, from_end=False)
            parts = [(room.area, floor_r), (room.area, ceiling_r),
                     (max(0.0, outer - window_area - door_area), inner(c.exterior_wall)),
                     (max(0.0, inner_walls), inner(c.interior_wall)),
                     (window_area, GLASS), (door_area, DOOR)]
            area = sum(a for a, _ in parts)
            r = sum(a * x for a, x in parts) / area
            df = average_df(t, glazed, theta, area, r)
            k = kind(room.kind if room.kind is not None else room.name)
            target = TARGETS.get(k)
            rooms.append({"room": room.name, "level": f.level, "kind": k, "windows": len(windows),
                          "window_area": round(window_area, 2), "glazed_area": round(glazed, 2),
                          "window_floor_pct": round(100.0 * window_area / room.area, 1),
                          "surface_area": round(area, 1), "reflectance": round(r, 3),
                          "df": round(df, 2), "illuminance_lux": round(df / 100.0 * EXTERNAL),
                          "target": target, "pass": None if target is None else round(df, 2) >= target})
    return {
        "transmittance": round(t, 3), "theta": theta, "obstruction": obstruction,
        "rooms": rooms,
        "checks": [{"check": "DF %s" % r["room"], "value": r["df"], "limit": r["target"], "unit": "%",
                    "pass": r["pass"], "ref": "BS 8206-2 / BRE 209"} for r in rooms if r["target"] is not None],
        "estimate": "Estimación (factor de luz diurna medio de BRE 209 / BS 8206-2, cielo cubierto); "
                    "no es una simulación ni una verificación de UNE-EN 17037.",
    }
