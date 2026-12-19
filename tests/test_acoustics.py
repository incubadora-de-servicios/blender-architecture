"""Acoustic study (blender/physics/acoustics.py): hand-checked cases. Pure Python.

* mass law (DB-HR A.15 / A.16): 200 kg/m2 -> 16.6 lg 200 + 5 = 43.20 dBA; 100 kg/m2 ->
  36.5 lg 100 - 38.5 = 34.50 dBA.
* 24 cm of solid brick plastered on both sides (520.8 + 2 x 17.25 kg/m2 = 555.3 kg/m2):
  16.6 lg 555.3 + 5 = 50.56 dBA.
* 15 cm of concrete + 5 cm of mineral wool + 1.5 cm of plasterboard (381.9 kg/m2): mass law
  47.86 dBA; f0 = 160 sqrt(111/50 (1/367.5 + 1/12.375)) = 68.9 Hz -> Delta R = 35 - 47.86/2 =
  11.07 dB -> R_A = 58.93 dBA.
"""

import math
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits  # noqa: E402
from blender.model import construction as C  # noqa: E402
from blender.physics import acoustics as A  # noqa: E402


def a(*layers):
    return C.Assembly([C.Layer(m, t) for m, t in layers])


def test_mass_law_by_hand():
    assert A.mass_law(200) == pytest.approx(43.197, abs=1e-3)
    assert A.mass_law(100) == pytest.approx(34.5)
    brick = a(("gypsum_plaster", 0.015), ("brick_solid", 0.24), ("gypsum_plaster", 0.015))
    r = A.insulation(brick)
    assert r["mass"] == pytest.approx(555.3) and r["f0"] is None
    assert r["r_a"] == pytest.approx(50.56, abs=0.01)


def test_lining_by_hand():
    lined = a(("concrete", 0.15), ("mineral_wool", 0.05), ("plasterboard", 0.015))
    r = A.insulation(lined)
    f0 = 160 * math.sqrt(111 / 50 * (1 / 367.5 + 1 / 12.375))
    assert r["f0"] == pytest.approx(f0) == pytest.approx(68.9, abs=0.1)
    assert r["r_a_mass"] == pytest.approx(47.86, abs=0.01)
    assert r["gain"] == pytest.approx(35 - r["r_a_mass"] / 2)
    assert r["r_a"] == pytest.approx(58.93, abs=0.01)
    # ETICS: a stiff foam under a thin render resonates high and loses a little
    etics = A.insulation(C.style_default("modern").exterior_wall)
    assert 160 < etics["f0"] < 400 and etics["gain"] < 0
    assert [A.lining_gain(f, 40) for f in (60, 90, 110, 150, 180, 240, 300, 350, 450, 1000, 3000)] == \
        [15, 12, 10, 8, -1, -3, -5, -7, -9, -10, -5]


def test_facade_limits_of_table_2_1():
    assert A.facade_limit(60, True) == 30 and A.facade_limit(60, False) == 30
    assert A.facade_limit(62, True) == 32 and A.facade_limit(62, False) == 30
    assert A.facade_limit(68, True) == 37 and A.facade_limit(72, False) == 37
    assert A.facade_limit(80, True) == 47 and A.facade_limit(80, False) == 42


def test_combined_insulation():
    assert A.combine([(10, 50)]) == pytest.approx(50)
    # 10 % of 30 dB windows in a 50 dB wall: the windows rule
    r = A.combine([(9, 50), (1, 30)])
    assert r == pytest.approx(-10 * math.log10(0.9 * 1e-5 + 0.1 * 1e-3))
    assert 39 < r < 40


def box():
    h = House.simple(width=10, depth=8)
    edits.set_assembly(h, preset="modern")
    h.validate()
    return h


def test_box_house_by_hand():
    h = box()
    s = A.study(h)
    room = s["rooms"][0]
    wall = A.insulation(C.style_default("modern").exterior_wall)["r_a"]
    # the facade: 100.8 m2, 3.36 m2 of low-e double glazing (29 dBA), the door 1.89 m2 (20 dBA)
    opaque = 100.8 - 3.36 - 1.89
    r_tr = A.combine([(opaque, wall - 4), (3.36, 29), (1.89, 20)])
    d = r_tr + 10 * math.log10(224 / (6 * 0.5 * 100.8))
    assert room["facade"]["d2m_nt_atr"] == pytest.approx(d, abs=0.05)
    assert room["facade"]["windows_pct"] == pytest.approx(100 * 3.36 / 100.8, abs=0.05)
    # Sabine: tiles 0.02 on the floor, plasterboard 0.05 under the roof, gypsum 0.03 on the walls
    absorption = 0.02 * 80 + 0.05 * 80 + 0.03 * opaque + 0.03 * 3.36 + 0.08 * 1.89
    assert room["absorption"] == pytest.approx(absorption, abs=0.01)
    assert room["t"] == pytest.approx(0.16 * 224 / absorption, abs=0.01)
    assert room["protected"] and room["kind"] == "estancia"


def test_rooms_partitions_and_noise():
    h = House.load(os.path.join(REPO, "examples", "cottage.json"))
    s = A.study(h)
    assert s["ld"] == 60
    assert s["checks"][0]["check"] == "R_A tabiquería"
    kinds = {r["room"]: (r["protected"], r["kind"]) for r in s["rooms"]}
    assert kinds == {"salon": (True, "estancia"), "cocina": (False, "estancia"),
                     "dormitorio": (True, "dormitorio")}
    edits.set_site(h, ld=72)
    loud = A.study(h)
    bed = next(r for r in loud["rooms"] if r["room"] == "dormitorio")
    assert bed["facade"]["limit"] == 42
    # thin partitions fail 33 dBA
    edits.set_assembly(h, "interior_wall", layers=[{"material": "plasterboard", "thickness": 0.05}])
    thin = A.study(h)
    assert thin["checks"][0]["pass"] is False and thin["elements"]["interior_wall"]["light"] is True
    # timber floors: no impact estimate; a concrete floor has one
    two = box()
    edits.set_floors(two, 2)
    edits.snap(two)
    assert A.study(two)["intermediate_floor"]["ln_w"] == pytest.approx(164 - 35 * math.log10(
        C.style_default("modern").intermediate_floor.mass()), abs=0.1)
    edits.set_assembly(two, "intermediate_floor", preset="cottage")
    assert A.study(two)["intermediate_floor"]["ln_w"] is None


def test_every_example_runs():
    for name in ("small_house", "cottage", "medieval_house"):
        s = A.study(House.load(os.path.join(REPO, "examples", name + ".json")))
        assert all(0.1 < r["t"] < 10 for r in s["rooms"])


@pytest.mark.parametrize("room_name, room_kind, protected, category, limit", [
    ("cocina", "living", True, "estancia", 37),
    ("dormitorio", "kitchen", False, "estancia", 37),
    ("cocina", "dining", True, "estancia", 37),
    ("cocina", "bedroom", True, "dormitorio", 42),
    ("dormitorio", "bathroom", False, "estancia", 37),
    ("dormitorio", "hall", False, "estancia", 37),
    ("dormitorio", "garage", False, "estancia", 37),
    ("cocina", "office", True, "estancia", 37),
    ("dormitorio", "storage", False, "estancia", 37),
    ("dormitorio", "porch", False, "estancia", 37),
    ("cocina", "other", True, "estancia", 37),
])
def test_explicit_kind_overrides_name_without_changing_sound(room_name, room_kind, protected, category, limit):
    house = House.load(os.path.join(REPO, "examples", "cottage.json"))
    edits.set_site(house, ld=72)
    legacy = A.study(house)
    model_room = next(room for floor in house.floors for room in floor.rooms if room.name == room_name)
    model_room.kind = room_kind
    house.validate()
    study = A.study(house)
    result = next(room for room in study["rooms"] if room["room"] == room_name)
    before = next(room for room in legacy["rooms"] if room["room"] == room_name)
    assert result["protected"] is protected and result["kind"] == category
    classification = {"protected", "kind", "facade", "roof"}
    assert {key: value for key, value in result.items() if key not in classification} == \
        {key: value for key, value in before.items() if key not in classification}
    for surface in ("facade", "roof"):
        part = result[surface]
        assert part["limit"] == limit
        assert part["pass"] == (part["d2m_nt_atr"] >= limit if protected else None)
        assert {key: value for key, value in part.items() if key not in {"limit", "pass"}} == \
            {key: value for key, value in before[surface].items() if key not in {"limit", "pass"}}
    checks = [check for check in study["checks"] if check["check"].endswith(" " + room_name)]
    assert len(checks) == (2 if protected else 0)
    assert all(check["limit"] == limit for check in checks)
    model_room.kind = None
    assert A.study(house) == legacy


@pytest.mark.parametrize("example, room_name, protected, category, limit", [
    ("cottage", "salon", True, "estancia", 37),
    ("cottage", "cocina", False, "estancia", 37),
    ("cottage", "dormitorio", True, "dormitorio", 42),
    ("medieval_house", "hall", False, "estancia", 37),
])
def test_absent_kind_keeps_name_based_protection(example, room_name, protected, category, limit):
    house = House.load(os.path.join(REPO, "examples", example + ".json"))
    edits.set_site(house, ld=72)
    model_room = next(room for floor in house.floors for room in floor.rooms if room.name == room_name)
    assert model_room.kind is None and "kind" not in model_room.to_dict()
    result = next(room for room in A.study(house)["rooms"] if room["room"] == room_name)
    assert result["protected"] is protected and result["kind"] == category
    assert result["facade"]["limit"] == limit
