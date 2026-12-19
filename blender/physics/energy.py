"""Energy study of the house: CTE DB-HE indicators and a monthly heating and cooling demand.

Pure Python, an ESTIMATE for design decisions (not a certified CTE DB-HE compliance tool:
that is HULC). What it computes, and from where:

Envelope (``envelope.py``): U A of every surface and psi L of the junctions -> the
transmission heat transfer coefficient ``H_tr`` (W/K).

Ventilation: the minimum constant flow of DB-HS 3 table 2.1 for a dwelling (12, 24 or 33 l/s
for 0-1, 2, 3+ bedrooms; the bedrooms are the rooms called bedroom / dormitorio...) plus the
infiltration ``n50 / 20`` (the usual rule of thumb), with ``n50`` from the site, or from
``q50``, or the reference value of DB-HE Anejo H:
``n50 = 0.629 (Co Ao + Ch Ah) / V`` (Co = 16 m3/h m2 for a new building; Ch = the window
class of DB-HE table 3.1.3.a: 9 in zones C, D, E and 27 in alpha, A, B).
``H_ve = rho c (q_v + n_inf V)`` with rho c = 1200 J/m3 K.

Monthly demand (UNE-EN ISO 13790:2008, monthly quasi-steady-state method, section 7 and 12):

* ``Q_ht = (H_tr + H_ve) (theta_set - theta_e) t``;  ``Q_gn = Q_int + Q_sol``;
* heating: ``Q_H = Q_ht - eta_gn Q_gn``, ``gamma = Q_gn / Q_ht``,
  ``eta_gn = (1 - gamma^a) / (1 - gamma^(a+1))`` (a / (a+1) for gamma = 1);
* cooling: ``Q_C = Q_gn - eta_ls Q_ht``, ``lambda = Q_ht / Q_gn``,
  ``eta_ls = (1 - lambda^-a) / (1 - lambda^-(a+1))`` (a / (a+1) for lambda = 1, 1 for lambda < 0);
* ``a = 1 + tau / 15 h``, ``tau = C_m / (H_tr + H_ve)``; C_m is the internal heat capacity:
  the layers of every element from its inner face up to 10 cm or the first insulation layer
  (the "10 cm rule" of UNE-EN ISO 13786, annex A), both faces of interior walls and floors.

Operating conditions of DB-HE Anejo D (residential): heating Jan-May and Oct-Dec at 20 C from
7:00 to 23:00 and 17 C at night -> 19 C as a daily mean; cooling Jun-Sep at 25 C from 15:00
to 23:00 and 27 C at night, off in the morning -> 26 C as the mean of the hours it is on
(the monthly method has no intermittency: it overestimates the cooling a little). Internal
sensible gains of Anejo D table b (occupancy, lighting, equipment), averaged over the week:
4.81 W/m2.

Climate: the CTE reference climate of the zone (``climate_data.py``): monthly mean outdoor
temperature and monthly solar irradiation on each orientation. Solar gains through the
windows: ``g_gl,wi = 0.9 g_gl,n`` (DA DB-HE/1 table 11) x (1 - frame fraction) x A x H_sol;
no shading by obstacles or by the eaves (F_sh = 1), no movable shading (the model has none),
no solar gains on the opaque walls nor long-wave losses to the sky. The ground is at the
monthly outdoor temperature (no ISO 13370 lag).

CTE checks (DB-HE 2019, HE1, new residential building): U of each element against
table 3.1.1.a; ``K = H_tr / A`` against table 3.1.1.b (interpolated in V/A); the solar control
``q_sol;jul`` against table 3.1.2 (2.00 kWh/m2 month); ``n50`` against table 3.1.3.b when the
useful area is over 120 m2. DB-HE 2019 limits primary energy (HE0), not the demand: the
demand is reported, not checked.
"""

from __future__ import annotations

from ..model import stairs

import math
from typing import Dict, List

from . import climate
from .envelope import Envelope, envelope

DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
MONTHS = (("Jan", "Ene"), ("Feb", "Feb"), ("Mar", "Mar"), ("Apr", "Abr"), ("May", "May"), ("Jun", "Jun"),
          ("Jul", "Jul"), ("Aug", "Ago"), ("Sep", "Sep"), ("Oct", "Oct"), ("Nov", "Nov"), ("Dec", "Dic"))
HEATING_MONTHS = (0, 1, 2, 3, 4, 9, 10, 11)
COOLING_MONTHS = (5, 6, 7, 8)
RHO_C = 1200.0  # J/m3 K of air
TAU_0 = 15.0  # h, ISO 13790 table 9 (monthly method)

# DB-HE Anejo D, residential: set points by hour (h, value) and internal gains (W/m2).
HEATING_SCHEDULE = [(7, 17.0), (16, 20.0), (1, 17.0)]  # 0-7 h, 7-23 h, 23-24 h
COOLING_SCHEDULE = [(7, 27.0), (8, 25.0), (1, 27.0)]  # the 8 h of 7-15 h are off
_HOURS = [7, 8, 3, 1, 4, 1]  # 0-7, 7-15, 15-18, 18-19, 19-23, 23-24
_OCC_WORKDAY = [2.15, 0.54, 1.08, 1.08, 1.08, 2.15]
_OCC_WEEKEND = [2.15] * 6
_LIGHT = [0.44, 1.32, 1.32, 2.20, 4.40, 2.20]  # lighting = equipment


def _daily(values) -> float:
    return sum(h * v for h, v in zip(_HOURS, values)) / 24.0


def _mean(schedule) -> float:
    return sum(h * v for h, v in schedule) / sum(h for h, _ in schedule)


THETA_HEAT = _mean(HEATING_SCHEDULE)  # 19.0
THETA_COOL = sum(h * v for h, v in COOLING_SCHEDULE) / 16.0  # 26.0, the hours it is on
INTERNAL_GAINS = (5 * _daily(_OCC_WORKDAY) + 2 * _daily(_OCC_WEEKEND)) / 7.0 + 2 * _daily(_LIGHT)

WINTER = ("α", "A", "B", "C", "D", "E")
#: DB-HE table 3.1.1.a, U_lim (W/m2K) by winter zone.
U_LIM = {
    "wall": (0.80, 0.70, 0.56, 0.49, 0.41, 0.37),  # walls and floors to the outside air (UM, US)
    "roof": (0.55, 0.50, 0.44, 0.40, 0.35, 0.33),  # roofs to the outside air (UC)
    "ground": (0.90, 0.80, 0.75, 0.70, 0.65, 0.59),  # to the ground or unheated spaces (UT)
    "window": (3.2, 2.7, 2.3, 2.1, 1.8, 1.80),  # windows (UH)
    "door": (5.7,) * 6,  # doors with up to 50 % glass
}
KIND_LIMIT = {"wall": "wall", "gable": "wall", "exposed_floor": "wall", "roof": "roof",
              "flat_roof": "roof", "ground": "ground", "window": "window", "door": "door"}
#: DB-HE table 3.1.1.b, K_lim (W/m2K) for new residential buildings: V/A <= 1 and >= 4.
K_LIM = {"low": (0.67, 0.60, 0.58, 0.53, 0.48, 0.43), "high": (0.86, 0.80, 0.77, 0.72, 0.67, 0.62)}
Q_SOL_JUL_LIM = 2.00  # kWh/m2 month, residential (table 3.1.2)
#: DB-HS 3 table 2.1: total minimum flow (l/s) by bedrooms.
VENTILATION = ((1, 12.0), (2, 24.0), (99, 33.0))
G_FACTOR = 0.9  # g_gl,wi = 0.9 g_gl,n (DA DB-HE/1 table 11, ISO 52016-1 B.22)


def k_limit(zone: str, compactness: float) -> float:
    i = WINTER.index(climate.winter(zone))
    lo, hi = K_LIM["low"][i], K_LIM["high"][i]
    x = min(max(compactness, 1.0), 4.0)
    return lo + (hi - lo) * (x - 1.0) / 3.0


def n50_limit(compactness: float) -> float:
    x = min(max(compactness, 2.0), 4.0)
    return 6.0 + (3.0 - 6.0) * (x - 2.0) / 2.0


def ventilation_flow(bedrooms: int) -> float:
    """DB-HS 3 table 2.1, l/s."""
    return next(q for n, q in VENTILATION if bedrooms <= n)


def airtightness(env: Envelope, site) -> Dict[str, float]:
    """n50 (1/h): given, from q50, or the reference of DB-HE Anejo H."""
    opaque = sum(s.area for s in env.surfaces if s.kind not in ("ground", "window", "door"))
    holes = sum(s.area for s in env.of("window", "door"))
    if site.n50 is not None:
        return {"n50": float(site.n50), "source": "site"}
    if site.q50 is not None:
        return {"n50": float(site.q50) * env.area / env.volume, "source": "q50"}
    ch = 27.0 if climate.winter(env.zone) in ("α", "A", "B") else 9.0
    return {"n50": 0.629 * (16.0 * opaque + ch * holes) / env.volume, "source": "DB-HE Anejo H"}


def inner_capacity(assembly, from_end: bool) -> float:
    """kappa (J/m2K) of an assembly seen from one face: rho c d of its layers from that face up
    to 10 cm or to the first insulation layer (UNE-EN ISO 13786 annex A, 10 cm rule)."""
    from .materials import MATERIALS

    layers = list(reversed(assembly.layers)) if from_end else list(assembly.layers)
    left, kappa = 0.10, 0.0
    for layer in layers:
        if layer.group in ("insulation", "air") or left <= 0:
            break
        d = min(float(layer.thickness), left)
        m = MATERIALS[layer.material]
        kappa += m.density * m.heat_capacity * d
        left -= d
    return kappa


def heat_capacity(h, env: Envelope) -> float:
    """C_m (J/K): the inner faces of the envelope and both faces of the interior walls and floors."""
    from ..model import construction as C

    c = C.effective(h)
    cm = 0.0
    for s in env.surfaces:
        if s.kind in ("wall", "gable"):
            cm += s.area * inner_capacity(c.exterior_wall, from_end=True)
        elif s.kind in ("roof", "flat_roof"):
            cm += s.area * inner_capacity(c.roof, from_end=True)
        elif s.kind in ("ground", "exposed_floor"):
            cm += s.area * inner_capacity(c.ground_floor, from_end=True)
    floors = sorted(h.floors, key=lambda f: f.level)
    for f in floors:
        inner = sum(w.length for w in f.walls() if not w.exterior) * float(f.height)
        cm += inner * (inner_capacity(c.interior_wall, False) + inner_capacity(c.interior_wall, True))
    for f in floors[1:]:
        # the openings of the stairs are not floor (blender/model/stairs.py)
        slab = f.area - stairs.opening_area(h, f.level)
        cm += slab * (inner_capacity(c.intermediate_floor, False) + inner_capacity(c.intermediate_floor, True))
    return cm


def utilisation(ratio: float, a: float) -> float:
    """ISO 13790 utilisation factor (eq. 33 / 36 written with the ratio and the exponent)."""
    if ratio <= 0:
        return 1.0 / ratio if ratio < 0 else 1.0
    if abs(ratio - 1.0) < 1e-9:
        return a / (a + 1.0)
    return (1.0 - ratio ** a) / (1.0 - ratio ** (a + 1.0))


def monthly(h_total: float, tau: float, theta_e: List[float], q_int: List[float],
            q_sol: List[float]) -> List[Dict[str, float]]:
    """The monthly method on its own (kWh): heat transfer coefficient h_total (W/K), time
    constant tau (h), outdoor temperatures and gains (kWh) of each month."""
    a = 1.0 + tau / TAU_0
    out = []
    for m in range(12):
        hours = DAYS[m] * 24.0
        gains = q_int[m] + q_sol[m]
        heat = cool = 0.0
        eta_h = eta_c = None
        if m in HEATING_MONTHS:
            q_ht = h_total * (THETA_HEAT - theta_e[m]) * hours / 1000.0
            if q_ht > 0:
                gamma = gains / q_ht
                eta_h = utilisation(gamma, a)
                heat = max(0.0, q_ht - eta_h * gains)
        if m in COOLING_MONTHS:
            q_ht = h_total * (THETA_COOL - theta_e[m]) * hours / 1000.0
            if gains > 0:
                lam = q_ht / gains
                if lam < 0:
                    eta_c = 1.0
                elif abs(lam - 1.0) < 1e-9:
                    eta_c = a / (a + 1.0)
                else:
                    eta_c = (1.0 - lam ** -a) / (1.0 - lam ** -(a + 1.0))
                cool = max(0.0, gains - eta_c * q_ht)
        out.append({"heating": heat, "cooling": cool, "q_int": q_int[m], "q_sol": q_sol[m],
                    "theta_e": theta_e[m], "eta_heating": eta_h, "eta_cooling": eta_c})
    return out


def study(h) -> Dict:
    """The energy study of the house as plain data (see the module docstring)."""
    from ..model import construction as C

    env = envelope(h)
    site = C.effective_site(h)
    data = climate.data(env.zone)
    tight = airtightness(env, site)
    n_inf = tight["n50"] / 20.0
    q_v = ventilation_flow(env.bedrooms) / 1000.0  # m3/s
    h_ve = RHO_C * (q_v + n_inf * env.volume / 3600.0)
    h_tr = env.h_tr
    c_m = heat_capacity(h, env)
    tau = c_m / 3600.0 / (h_tr + h_ve)
    q_int = [INTERNAL_GAINS * env.floor_area * DAYS[m] * 24.0 / 1000.0 for m in range(12)]
    q_sol = [0.0] * 12
    for w in env.of("window"):
        effective = G_FACTOR * w.g * (1.0 - w.frame_fraction) * w.area
        for m in range(12):
            q_sol[m] += effective * data["rad"][w.orientation][m]
    months = monthly(h_tr + h_ve, tau, data["t"], q_int, q_sol)
    heating = sum(m["heating"] for m in months)
    cooling = sum(m["cooling"] for m in months)
    area = env.floor_area

    # CTE checks
    letter = climate.winter(env.zone)
    i = WINTER.index(letter)
    checks = []
    by_kind: Dict[str, List] = {}
    for s in env.surfaces:
        by_kind.setdefault(KIND_LIMIT[s.kind], []).append(s.u)
    names = {"wall": "U muros (UM)", "roof": "U cubierta (UC)", "ground": "U suelo (UT)",
             "window": "U huecos (UH)", "door": "U puertas"}
    for kind in ("wall", "roof", "ground", "window", "door"):
        if kind in by_kind:
            value, limit = max(by_kind[kind]), U_LIM[kind][i]
            checks.append({"check": names[kind], "value": round(value, 3), "limit": limit,
                           "unit": "W/m2K", "pass": value <= limit + 1e-9, "ref": "DB-HE 3.1.1.a"})
    k = h_tr / env.area
    k_lim = k_limit(env.zone, env.compactness)
    checks.append({"check": "K", "value": round(k, 3), "limit": round(k_lim, 3), "unit": "W/m2K",
                   "pass": k <= k_lim + 1e-9, "ref": "DB-HE 3.1.1.b"})
    july = sum(G_FACTOR * w.g * (1.0 - w.frame_fraction) * w.area * data["rad"][w.orientation][6]
               for w in env.of("window")) / area
    checks.append({"check": "q_sol;jul", "value": round(july, 2), "limit": Q_SOL_JUL_LIM,
                   "unit": "kWh/m2·mes", "pass": july <= Q_SOL_JUL_LIM + 1e-9, "ref": "DB-HE 3.1.2"})
    n50_lim = n50_limit(env.compactness)
    checks.append({"check": "n50", "value": round(tight["n50"], 2), "limit": round(n50_lim, 2), "unit": "1/h",
                   "pass": tight["n50"] <= n50_lim + 1e-9, "ref": "DB-HE 3.1.3.b",
                   "applies": area > 120.0})

    groups: Dict[str, float] = {}
    for s in env.surfaces:
        key = {"gable": "wall", "flat_roof": "roof", "exposed_floor": "ground"}.get(s.kind, s.kind)
        groups[key] = groups.get(key, 0.0) + s.h
    groups["bridges"] = env.h_bridges
    by_orientation: Dict[str, float] = {}
    for w in env.of("window"):
        by_orientation[w.orientation] = by_orientation.get(w.orientation, 0.0) + w.area

    return {
        "zone": env.zone, "zone_label": climate.label(env.zone),
        "floor_area": round(area, 2), "volume": round(env.volume, 1), "envelope_area": round(env.area, 1),
        "compactness": round(env.compactness, 3),
        "h_tr": round(h_tr, 2), "h_ve": round(h_ve, 2),
        "h_breakdown": {k: round(v, 2) for k, v in groups.items()},
        "bridges": [{"kind": b.kind, "length": round(b.length, 2), "psi": b.psi} for b in env.bridges],
        "window_area": {k: round(v, 2) for k, v in sorted(by_orientation.items())},
        "airtightness": {"n50": round(tight["n50"], 2), "source": tight["source"],
                         "infiltration_ach": round(n_inf, 3), "ventilation_l_s": ventilation_flow(env.bedrooms)},
        "heat_capacity_kj_k": round(c_m / 1000.0, 1), "time_constant_h": round(tau, 1),
        "set_points": {"heating": round(THETA_HEAT, 2), "cooling": round(THETA_COOL, 2)},
        "internal_gains_w_m2": round(INTERNAL_GAINS, 2),
        "monthly": [{"month": MONTHS[m][0], "heating_kwh": round(v["heating"], 1),
                     "cooling_kwh": round(v["cooling"], 1), "theta_e": v["theta_e"],
                     "solar_kwh": round(v["q_sol"], 1), "internal_kwh": round(v["q_int"], 1)}
                    for m, v in enumerate(months)],
        "heating_kwh": round(heating, 1), "cooling_kwh": round(cooling, 1),
        "heating_kwh_m2": round(heating / area, 1), "cooling_kwh_m2": round(cooling / area, 1),
        "checks": checks,
        "estimate": "Estimación por el método mensual (UNE-EN ISO 13790) con los datos del CTE; "
                    "no es una verificación certificada del DB-HE.",
    }
