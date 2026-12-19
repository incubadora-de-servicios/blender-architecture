"""Daylight study (blender/physics/daylight.py): hand-checked cases. Pure Python.

The box house (README, "Estudios"): House.simple(10, 8), one room 10 x 8 x 2.8 m, the modern
construction (low-e double glazing, light transmittance 0.78, 25 % frame), two windows
1.4 x 1.2 m and a door 0.9 x 2.1 m:

* T = 0.78 x 0.91 x 0.92 = 0.6530; A_w = 3.36 x 0.75 = 2.52 m2; theta = 90 degrees;
* A = 80 (floor) + 80 (ceiling) + 100.8 (walls) = 260.8 m2;
* R = (80 x 0.40 tiles + 80 x 0.70 plasterboard + 95.55 x 0.70 gypsum + 3.36 x 0.10 glass
  + 1.89 x 0.30 door) / 260.8 = 0.5973;
* DF = 0.6530 x 2.52 x 90 / (260.8 x (1 - 0.5973^2)) = 0.883 %.
"""

import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits  # noqa: E402
from blender.physics import daylight as D  # noqa: E402


def box():
    h = House.simple(width=10, depth=8)
    edits.set_assembly(h, preset="modern")
    h.validate()
    return h


def test_box_room_by_hand():
    s = D.study(box())
    t = 0.78 * 0.91 * 0.92
    area = 80 + 80 + 100.8
    r = (80 * 0.40 + 80 * 0.70 + (100.8 - 3.36 - 1.89) * 0.70 + 3.36 * 0.10 + 1.89 * 0.30) / area
    df = t * 2.52 * 90 / (area * (1 - r * r))
    room = s["rooms"][0]
    assert s["transmittance"] == pytest.approx(t, abs=1e-3)
    assert room["surface_area"] == pytest.approx(area, abs=0.05)
    assert room["reflectance"] == pytest.approx(r, abs=1e-3) == pytest.approx(0.5973, abs=1e-3)
    assert room["df"] == pytest.approx(df, abs=0.005) == pytest.approx(0.883, abs=0.005)
    assert room["kind"] == "living" and room["target"] == 1.5 and room["pass"] is False
    assert room["illuminance_lux"] == round(room["df"] / 100 * 10000)


def test_more_windows_and_obstructions():
    h = box()
    before = D.study(h)["rooms"][0]["df"]
    edits.add_window(h, count=3, size="large")
    edits.snap(h)
    h.validate()
    more = D.study(h)["rooms"][0]
    assert more["df"] > 2 * before and more["windows"] == 5
    edits.set_site(h, obstruction=45)
    assert D.study(h)["rooms"][0]["df"] == pytest.approx(more["df"] / 2, abs=0.01)
    edits.set_windows(h, glazing="triple_low_e")
    assert D.study(h)["rooms"][0]["df"] < more["df"] / 2


def test_room_kinds_and_targets():
    assert [D.kind(n) for n in ("cocina", "kitchen_2", "dormitorio_1", "Bedroom", "salon", "baño", "hall")] == \
        ["kitchen", "kitchen", "bedroom", "bedroom", "living", "other", "other"]
    s = D.study(House.load(os.path.join(REPO, "examples", "cottage.json")))
    targets = {r["room"]: r["target"] for r in s["rooms"]}
    assert targets == {"salon": 1.5, "cocina": 2.0, "dormitorio": 1.0}
    assert {c["check"] for c in s["checks"]} == {"DF salon", "DF cocina", "DF dormitorio"}
    m = D.study(House.load(os.path.join(REPO, "examples", "medieval_house.json")))
    assert next(r for r in m["rooms"] if r["room"] == "hall")["target"] is None


@pytest.mark.parametrize("room_name, room_kind, category, target", [
    ("cocina", "living", "living", 1.5),
    ("dormitorio", "kitchen", "kitchen", 2.0),
    ("cocina", "dining", "living", 1.5),
    ("cocina", "bedroom", "bedroom", 1.0),
    ("dormitorio", "bathroom", "other", None),
    ("dormitorio", "hall", "other", None),
    ("dormitorio", "garage", "other", None),
    ("cocina", "office", "living", 1.5),
    ("dormitorio", "storage", "other", None),
    ("dormitorio", "porch", "other", None),
    ("cocina", "other", "living", 1.5),
])
def test_explicit_kind_overrides_name_without_changing_daylight(room_name, room_kind, category, target):
    house = House.load(os.path.join(REPO, "examples", "cottage.json"))
    legacy = D.study(house)
    model_room = next(room for floor in house.floors for room in floor.rooms if room.name == room_name)
    model_room.kind = room_kind
    house.validate()
    study = D.study(house)
    result = next(room for room in study["rooms"] if room["room"] == room_name)
    before = next(room for room in legacy["rooms"] if room["room"] == room_name)
    assert result["kind"] == category and result["target"] == target
    assert result["pass"] == (None if target is None else result["df"] >= target)
    classification = {"kind", "target", "pass"}
    assert {key: value for key, value in result.items() if key not in classification} == \
        {key: value for key, value in before.items() if key not in classification}
    checks = [check for check in study["checks"] if check["check"] == "DF " + room_name]
    assert len(checks) == (0 if target is None else 1)
    if checks:
        assert checks[0]["limit"] == target and checks[0]["pass"] == result["pass"]
    model_room.kind = None
    assert D.study(house) == legacy


@pytest.mark.parametrize("example, room_name, category, target", [
    ("cottage", "salon", "living", 1.5),
    ("cottage", "cocina", "kitchen", 2.0),
    ("cottage", "dormitorio", "bedroom", 1.0),
    ("medieval_house", "hall", "other", None),
])
def test_absent_kind_keeps_name_based_targets(example, room_name, category, target):
    house = House.load(os.path.join(REPO, "examples", example + ".json"))
    model_room = next(room for floor in house.floors for room in floor.rooms if room.name == room_name)
    assert model_room.kind is None and "kind" not in model_room.to_dict()
    result = next(room for room in D.study(house)["rooms"] if room["room"] == room_name)
    assert result["kind"] == category and result["target"] == target
