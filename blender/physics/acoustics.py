"""Acoustic study of the house, with CTE DB-HR (protección frente al ruido) as the reference.

Pure Python, ESTIMATES (DB-HR asks for laboratory tests of the elements and for its own
calculation options; this is a design aid, not a certified DB-HR check).

Airborne sound insulation of an element, R_A (dBA):

* mass law of DB-HR Anejo A for single-leaf homogeneous elements, on the mass per square metre
  m of all the layers: ``R_A = 16.6 lg m + 5`` (m >= 150 kg/m2, eq. A.15) and
  ``R_A = 36.5 lg m - 38.5`` (m < 150, eq. A.16);
* an element with an insulation (or air) layer between two leaves is a mass-spring-mass
  system: its resonance ``f0 = 160 sqrt(s' (1/m1 + 1/m2))`` (s' the dynamic stiffness of the
  middle layer, MN/m3; m1, m2 the masses of the leaves on each side) changes R by the
  ``Delta R_w`` of the linings of UNE-EN ISO 12354-1 annex D (table D.1): +(35 - R/2) dB for f0
  <= 80 Hz down to -10 dB around 630-1600 Hz. A porous layer (mineral wool, wood fibre) or air
  has ``s' = 111 / d`` (d in mm); rigid foams typical bonded values (EPS 30, XPS 100, PUR 60).
  So ETICS on a brick wall can lose a few dB, and a lining of plasterboard on mineral wool gains.
* Below about 50 kg/m2 the mass law underestimates and a light double leaf is only roughly a
  mass-spring-mass system: those elements are flagged ``light``.
* For outdoor (traffic) noise ``R_A,tr ~ R_A - 4`` dBA (C_tr - C of heavy elements), and the
  closed windows of typical glazings (glazing + frame): single 24, double 28, low-e 29, triple
  31 dBA; doors 20 dBA.

Checks of DB-HR 2.1 for a single dwelling (one "unidad de uso"):

* interior walls (tabiquería): ``R_A >= 33 dBA`` (2.1.1 a.i);
* facades and roof of every protected room (bedrooms and living rooms: not kitchens,
  bathrooms, halls): ``D_2m,nT,Atr`` >= table 2.1 by the outdoor day noise ``Ld`` (``Site.ld``,
  60 dBA by default as DB-HR says without official data): 30 / 32 / 37 / 42 / 47 dBA for
  bedrooms, 30 / 30 / 32 / 37 / 42 for living rooms. Estimate (DB-HR 3.1.3.5, eq. 3.17 with
  no flanking and Delta L_fs = 0): ``D_2m,nT,Atr = R_A,tr + 10 lg (V / (6 T0 S))``, T0 = 0.5 s,
  R_A,tr of the facade (walls, windows, doors) combined by areas:
  ``R = -10 lg (sum S_i/S 10^(-R_i/10))``.

The floors between storeys and the separation from other dwellings have DB-HR limits only
between different units: here they are information (R_A and the impact noise of a homogeneous
slab ``L_n,w = 164 - 35 lg m``, DB-HR eq. A.26).

Reverberation time of every room, empty (Sabine, DB-HR eq. 3.25): ``T = 0.16 V / A``,
``A = sum alpha_m S`` with the mean absorption coefficient (500, 1000, 2000 Hz) of the inner
finish of each surface (``ABSORPTION``, typical values). DB-HR limits T only in classrooms
(0.7 s) and restaurants (0.9 s); they are shown as a reference, not a requirement for a house.
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional

from .materials import AIR_GAP, MATERIALS

#: Dynamic stiffness of the middle layer of a double leaf, MN/m3 (rigid foams, bonded).
STIFFNESS = {"eps": 30.0, "xps": 100.0, "pur": 60.0}
POROUS = ("mineral_wool", "wood_fibre", AIR_GAP)
#: R_A,tr (dBA) of a closed window by glazing (with its frame) and of a door.
WINDOW_R_ATR = {"single": 24.0, "double": 28.0, "double_low_e": 29.0, "triple_low_e": 31.0}
DOOR_R_ATR = 20.0
TRAFFIC = 4.0  # R_A - R_A,tr
#: Mean absorption coefficient (500-2000 Hz) of an inner finish, by material.
ABSORPTION = {
    "gypsum_plaster": 0.03, "lime_plaster": 0.03, "mortar": 0.03, "plasterboard": 0.05,
    "ceramic_tile": 0.02, "concrete": 0.02, "concrete_reinforced": 0.02, "limestone": 0.03,
    "granite": 0.02, "sandstone": 0.03, "slate": 0.02, "brick_solid": 0.04, "brick_perforated": 0.04,
    "brick_hollow": 0.04, "softwood": 0.10, "hardwood": 0.08, "osb": 0.10, "roof_tile": 0.05,
    "mineral_wool": 0.80, "wood_fibre": 0.60, "eps": 0.10, "xps": 0.05, "pur": 0.10,
    "bitumen": 0.03, "vapour_barrier": 0.03, "gravel": 0.30,
}
ALPHA_WINDOW, ALPHA_DOOR = 0.03, 0.08
T0 = 0.5
#: DB-HR table 2.1 (residential), D_2m,nT,Atr (dBA) by Ld: (upper Ld, bedrooms, living rooms).
FACADE_LIMITS = [(60, 30, 30), (65, 32, 30), (70, 37, 32), (75, 42, 37), (999, 47, 42)]
PARTITION_LIMIT = 33.0
T_REFERENCE = 0.9  # DB-HR 2.2 c (restaurants and dining rooms), a reference only

NOT_PROTECTED = re.compile(r"(?i)(cocina|kitchen|ba[nñ]o|bath|aseo|toilet|wc|pasillo|hall|recibidor|"
                           r"distribuidor|garaje|garage|trastero|storage|despensa|pantry|lavadero|laundry|porche|porch)")
BEDROOM = re.compile(r"(?i)(dormitorio|bedroom|habitaci[oó]n|cuarto)")


def mass_law(m: float) -> float:
    """DB-HR A.15 / A.16: R_A (dBA) of a single homogeneous leaf of m kg/m2."""
    m = max(1.0, float(m))
    return 16.6 * math.log10(m) + 5.0 if m >= 150 else 36.5 * math.log10(m) - 38.5


def lining_gain(f0: float, r: float) -> float:
    """Delta R_w (dB) of a lining with resonance f0 (UNE-EN ISO 12354-1 table D.1)."""
    if f0 <= 80:
        return max(0.0, 35 - r / 2)
    if f0 <= 100:
        return max(0.0, 32 - r / 2)
    if f0 <= 125:
        return max(0.0, 30 - r / 2)
    if f0 <= 160:
        return max(0.0, 28 - r / 2)
    for top, gain in ((200, -1), (250, -3), (315, -5), (400, -7), (500, -9), (1600, -10)):
        if f0 <= top:
            return float(gain)
    return -5.0


def _mass(layers) -> float:
    return sum(float(l.thickness) * MATERIALS[l.material].density for l in layers if l.material != AIR_GAP)


def stiffness(layer) -> float:
    """s' (MN/m3) of a middle layer."""
    if layer.material in POROUS:
        return 111.0 / max(1.0, float(layer.thickness) * 1000.0)
    return STIFFNESS.get(layer.material, 50.0)


def insulation(assembly) -> Dict[str, Optional[float]]:
    """R_A of an assembly (see the module docstring) and how it was found."""
    layers = assembly.layers
    m = _mass(layers)
    base = mass_law(m)
    soft = [i for i, l in enumerate(layers) if l.group in ("insulation", "air")]
    # below about 50 kg/m2 the mass law of DB-HR underestimates (and a light double leaf is
    # only roughly a mass-spring-mass): flagged, a test of the product is the real answer
    out = {"mass": m, "r_a_mass": base, "f0": None, "gain": 0.0, "r_a": base, "light": m < 50}
    if soft:
        first, last = soft[0], soft[-1]
        m1, m2 = _mass(layers[:first]), _mass(layers[last + 1:])
        if m1 > 0.5 and m2 > 0.5:
            s = min(stiffness(layers[i]) for i in soft) if len(soft) > 1 else stiffness(layers[first])
            f0 = 160.0 * math.sqrt(s * (1.0 / m1 + 1.0 / m2))
            gain = lining_gain(f0, base)
            out.update(f0=f0, gain=gain, r_a=base + gain)
    return out


def facade_limit(ld: float, bedroom: bool) -> float:
    for top, bed, living in FACADE_LIMITS:
        if ld <= top:
            return float(bed if bedroom else living)
    return 47.0


def combine(parts) -> float:
    """R of a surface made of parts (area, R): -10 lg (sum S_i/S 10^(-R_i/10))."""
    total = sum(a for a, _ in parts)
    return -10.0 * math.log10(sum(a / total * 10 ** (-r / 10.0) for a, r in parts))


def _inner(assembly, from_end: bool = True) -> str:
    layers = list(reversed(assembly.layers)) if from_end else list(assembly.layers)
    return layers[0].material


def study(h) -> Dict:
    """The acoustic study of the house as plain data (see the module docstring)."""
    from ..model import construction as C

    c, site = C.effective(h), C.effective_site(h)
    ld = 60.0 if site.ld is None else float(site.ld)
    elements = {}
    for e in C.ELEMENTS:
        r = insulation(c.assembly(e))
        elements[e] = {k: (v if v is None or isinstance(v, bool) else round(v, 1)) for k, v in r.items()}
    ext, roof = elements["exterior_wall"]["r_a"], elements["roof"]["r_a"]
    window_r = WINDOW_R_ATR[c.window.glazing]
    floor_mass = elements["intermediate_floor"]["mass"]
    checks = [{"check": "R_A tabiquería", "value": elements["interior_wall"]["r_a"], "limit": PARTITION_LIMIT,
               "unit": "dBA", "pass": elements["interior_wall"]["r_a"] >= PARTITION_LIMIT, "ref": "DB-HR 2.1.1 a.i"}]

    floors = sorted(h.floors, key=lambda f: f.level)
    top = floors[-1].level
    rooms = []
    for f in floors:
        height = float(f.height)
        walls = f.walls(base_z=h.base_z(f.level))
        for room in f.rooms:
            volume = room.area * height
            mine = [w for w in walls if room.name in w.rooms]
            facade = [w for w in mine if w.exterior]
            # surfaces of the room for the reverberation time
            area_walls = sum(w.length for w in mine) * height
            openings = [op for w in facade for op in f.openings_for(w.id)]
            glass = sum(float(o.width) * float(o.height) for o in openings if o.kind == "window")
            doors = sum(float(o.width) * float(o.height) for o in f.doors if any(o.wall == w.id for w in mine))
            outer = sum(w.length for w in facade) * height
            inner = area_walls - outer
            floor_finish = _inner(c.ground_floor) if f is floors[0] else _inner(c.intermediate_floor)
            ceiling_finish = _inner(c.roof) if f.level == top else _inner(c.intermediate_floor, from_end=False)
            absorption = (ABSORPTION.get(floor_finish, 0.05) * room.area
                          + ABSORPTION.get(ceiling_finish, 0.05) * room.area
                          + ABSORPTION.get(_inner(c.exterior_wall), 0.05) * max(0.0, outer - glass - doors)
                          + ABSORPTION.get(_inner(c.interior_wall), 0.05) * max(0.0, inner)
                          + ALPHA_WINDOW * glass + ALPHA_DOOR * doors)
            t = 0.16 * volume / absorption
            room_type = room.kind if room.kind is not None else room.name
            protected = not NOT_PROTECTED.search(room_type)
            bedroom = bool(BEDROOM.search(room_type))
            entry = {"room": room.name, "level": f.level, "volume": round(volume, 1),
                     "protected": protected, "kind": "dormitorio" if bedroom else "estancia",
                     "absorption": round(absorption, 2), "t": round(t, 2)}
            if outer > 0:
                parts = [(max(1e-6, outer - glass - doors), ext - TRAFFIC)]
                if glass:
                    parts.append((glass, window_r))
                if doors:
                    door_area = sum(float(o.width) * float(o.height) for o in openings if o.kind == "door")
                    if door_area:
                        parts.append((door_area, DOOR_R_ATR))
                r_tr = combine(parts)
                d = r_tr + 10.0 * math.log10(volume / (6.0 * T0 * outer))
                limit = facade_limit(ld, bedroom)
                entry["facade"] = {"area": round(outer, 2), "windows_pct": round(100.0 * glass / outer, 1),
                                   "r_a_tr": round(r_tr, 1), "d2m_nt_atr": round(d, 1), "limit": limit,
                                   "pass": round(d, 1) >= limit if protected else None}
            if f.level == top:
                s_roof = room.area / math.cos(math.radians(float(h.roof.pitch)))
                d = roof - TRAFFIC + 10.0 * math.log10(volume / (6.0 * T0 * s_roof))
                limit = facade_limit(ld, bedroom)
                entry["roof"] = {"area": round(s_roof, 2), "d2m_nt_atr": round(d, 1), "limit": limit,
                                 "pass": round(d, 1) >= limit if protected else None}
            rooms.append(entry)
    for entry in rooms:
        for key in ("facade", "roof"):
            part = entry.get(key)
            if part and entry["protected"]:
                checks.append({"check": "D2m,nT,Atr %s %s" % ("fachada" if key == "facade" else "cubierta",
                                                              entry["room"]),
                               "value": part["d2m_nt_atr"], "limit": part["limit"], "unit": "dBA",
                               "pass": part["pass"], "ref": "DB-HR 2.1.1 tabla 2.1"})
    core = c.intermediate_floor.layers[c.intermediate_floor.core()]
    massive = core.group in ("concrete", "masonry", "stone")
    # eq. A.26 is for homogeneous (massive) slabs: no estimate for a light timber floor
    impact = 164.0 - 35.0 * math.log10(max(1.0, floor_mass)) if len(floors) > 1 and massive else None
    return {
        "ld": ld,
        "elements": elements,
        "window_r_a_tr": window_r,
        "intermediate_floor": {"r_a": elements["intermediate_floor"]["r_a"],
                               "ln_w": None if impact is None else round(impact, 1)},
        "rooms": rooms,
        "checks": checks,
        "t_reference": T_REFERENCE,
        "estimate": "Estimación (ley de masa del DB-HR, UNE-EN ISO 12354-1 simplificada, Sabine); "
                    "no es una verificación certificada del DB-HR.",
    }
