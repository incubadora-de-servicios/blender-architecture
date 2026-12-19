// Tests of the stairs of the 3D view (web/builder/stairs.js, and its part of mesh.js), with node:
//
//     node --test web/tests/stairs.test.mjs
//
// fixtures/stairs.json is made by Python (web/tests/make_fixtures.py, blender/model/stairs.py): the
// rules and the plan of every type, a digest of its solids in every style, stairs in houses (where
// they stand, their openings, the zones the furniture keeps clear of, the floors with holes, why a
// moved stair does not fit) must be the same here.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as S from "../builder/stairs.js";
import * as F from "../builder/furniture.js";
import { buildHouse } from "../builder/mesh.js";

const fx = JSON.parse(readFileSync(new URL("./fixtures/stairs.json", import.meta.url)));
const close = (a, b, eps = 2e-4) => Math.abs(a - b) < eps;
const r4 = (v) => Math.round(v * 1e4) / 1e4;
const samePts = (a, b, what, eps = 2e-4) => {
  assert.equal(a.length, b.length, `${what}: ${a.length} points, Python ${b.length}`);
  a.forEach((p, i) => p.forEach((v, k) => assert.ok(close(v, b[i][k], eps), `${what}[${i}][${k}] ${v} != ${b[i][k]}`)));
};
const digest = (pieces) => {
  const materials = {};
  let sum = 0;
  for (const [m, bottom, top] of pieces) { materials[m] = (materials[m] || 0) + 1; for (const p of [...bottom, ...top]) for (const v of p) sum += v; }
  return { count: pieces.length, materials, sum };
};
const sameDigest = (pieces, want, what) => {
  const got = digest(pieces);
  assert.equal(got.count, want.count, `${what}: ${got.count} solids, Python ${want.count}`);
  assert.deepEqual(got.materials, want.materials, what);
  assert.ok(close(got.sum, want.sum, 0.05), `${what}: sum ${got.sum} != ${want.sum}`);
  for (const [k, piece] of [["first", pieces[0]], ["last", pieces[pieces.length - 1]]]) {
    assert.equal(piece[0], want[k][0], `${what} ${k}`);
    samePts(piece[1], want[k][1], `${what} ${k} bottom`, 3e-4);
    samePts(piece[2], want[k][2], `${what} ${k} top`, 3e-4);
  }
};

test("the rules are the Python rules (risers, riser, tread, 2R+T, a spiral's angle and turn)", () => {
  for (const { type, rise, width, rules } of fx.rules) {
    const R = S.rules(type, rise, width);
    assert.equal(R.risers, rules.risers, `${type} ${rise}`);
    assert.deepEqual(R.flights, rules.flights, `${type} ${rise}`);
    for (const k of ["riser", "going"]) assert.ok(close(R[k], rules[k]), `${type} ${rise} ${k}`);
    assert.ok(close(2 * R.riser + R.going, rules.step_rule), `${type} ${rise} 2R+T`);
    if (type === "spiral") {
      assert.ok(close((R.angle * 180) / Math.PI, rules.angle, 1e-3), `${type} ${rise} angle`);
      assert.ok(close(R.turn_rise, rules.turn_rise, 1e-3), `${type} ${rise} turn`);
      assert.ok(R.turn_rise >= S.HEADROOM + S.SPIRAL_DEPTH - 1e-9);
      assert.ok(R.riser <= S.SPIRAL_RISER_MAX + 1e-9 && R.going >= S.SPIRAL_TREAD_MIN - 1e-9);
    } else {
      assert.ok(R.riser <= S.RISER_MAX + 1e-9 && R.going >= S.TREAD_MIN - 1e-9);
    }
  }
});

test("the plan of every type is the Python plan", () => {
  for (const [type, want] of Object.entries(fx.plans)) {
    const p = S.plan(type, 2.8, S.WIDTH[type]);
    samePts([p.size], [want.size], `${type} size`);
    assert.equal(p.steps.length, want.steps.length, `${type} steps`);
    p.steps.forEach(([poly, z, landing], i) => {
      samePts(poly, want.steps[i].poly, `${type} step ${i}`);
      assert.ok(close(z, want.steps[i].z), `${type} step ${i} z`);
      assert.equal(landing, want.steps[i].landing);
    });
    assert.equal(p.parts.length, want.parts.length);
    p.parts.forEach((q, i) => samePts(q, want.parts[i], `${type} part ${i}`));
    for (const k of ["entry", "exit", "hole"]) samePts(p[k], want[k], `${type} ${k}`);
    p.holeParts.forEach((q, i) => samePts(q, want.hole_parts[i], `${type} hole part ${i}`));
    assert.equal(p.firstOpen, want.first_open);
    assert.equal(p.rails.length, want.rails.length);
    p.rails.forEach((q, i) => samePts(q, want.rails[i], `${type} rail ${i}`));
    assert.equal(p.guard.length, want.guard.length, `${type} guard`);
    p.guard.forEach((q, i) => samePts(q, want.guard[i], `${type} guard ${i}`));
    if (want.platform) samePts(p.platform, want.platform, `${type} platform`);
  }
});

test("the solids of every type in every style are the Python solids", () => {
  for (const [key, want] of Object.entries(fx.pieces)) {
    const [type, style] = key.split("_");
    sameDigest(S.pieces(S.plan(type, 2.8, S.WIDTH[type]), style), want, key);
  }
});

test("the stairs of the houses stand where Python puts them, with the same openings", () => {
  for (const [name, h] of Object.entries(fx.houses)) {
    const placed = S.placed(h.house);
    assert.equal(placed.length, h.placed.length, name);
    placed.forEach((pl, i) => {
      const want = h.placed[i];
      assert.equal(pl.stair.id, want.id);
      assert.equal(pl.upper, want.upper, `${name} ${want.id} upper room`);
      assert.ok(close(pl.z, want.z), `${name} z`);
      pl.parts.forEach((q, k) => samePts(q, want.parts[k], `${name} ${want.id} part ${k}`));
      for (const k of ["entry", "exit", "hole"]) samePts(pl[k], want[k], `${name} ${want.id} ${k}`);
      assert.ok(close(Math.abs(S.area(pl.hole)), want.hole_area), `${name} hole area`);
      sameDigest(S.worldPieces(pl, h.house.house.style), want.pieces, `${name} ${want.id} solids`);
    });
  }
});

test("the zones the furniture keeps clear of, the openings per floor and the floors with holes", () => {
  for (const [name, h] of Object.entries(fx.houses)) {
    for (const [key, want] of Object.entries(h.zones)) {
      const [level, room] = [Number(key.split(":")[0]), key.slice(key.indexOf(":") + 1)];
      const got = S.zones(h.house, level, room);
      assert.equal(got.length, want.length, `${name} ${key}`);
      got.forEach(([shape, id], i) => {
        assert.equal(id, want[i][1]);
        if (F.isRect(shape)) samePts([shape], [want[i][0]], `${name} ${key} zone ${i}`);
        else samePts(shape, want[i][0], `${name} ${key} zone ${i}`);
      });
    }
    for (const [level, rooms] of Object.entries(h.holes)) {
      const got = S.holes(h.house, Number(level));
      assert.deepEqual(Object.keys(got).sort(), Object.keys(rooms).sort(), `${name} holes ${level}`);
      for (const [room, list] of Object.entries(rooms)) list.forEach((hole, i) => samePts(got[room][i], hole, `${name} hole ${level} ${room}`));
    }
    for (const [key, want] of Object.entries(h.slabs)) {
      const [level, room] = [Number(key.split(":")[0]), key.slice(key.indexOf(":") + 1)];
      const r = h.house.floors.find((f) => f.level === level).rooms.find((x) => x.name === room);
      const outer = r.points || [[r.x, r.y], [r.x + r.width, r.y], [r.x + r.width, r.y + r.depth], [r.x, r.y + r.depth]];
      const tris = S.triangulate(outer, S.holes(h.house, level)[room]);
      const area = tris.reduce((s, t) => s + Math.abs(S.area(t)), 0);
      assert.equal(tris.length, want.triangles, `${name} ${key} triangles`);
      assert.ok(close(area, want.area, 1e-5), `${name} ${key} area ${area} != ${want.area}`);
    }
  }
});

test("a moved stair fits or not for the same reason as in Python", () => {
  let n = 0;
  for (const [name, h] of Object.entries(fx.houses)) {
    for (const { stair, problem } of h.problems) {
      const house = JSON.parse(JSON.stringify(h.house));
      house.stairs = house.stairs.map((s) => (s.id === stair.id ? stair : s));
      assert.equal(S.problem(house, stair), problem, `${name} ${JSON.stringify(stair)}`);
      n++;
    }
  }
  assert.ok(n >= 50);
});

test("the mesh: a floor with an opening has less floor, the stair is drawn, ghost from the floor above", () => {
  const h = fx.houses.U_180.house;
  const floorArea = (built) => {
    const p = built.parts.floor.positions;
    let up = 0;
    for (let i = 0; i < p.length; i += 9) {
      const n = built.parts.floor.normals[i + 1];
      if (n > 0.99) {  // the top faces (three.js Y up; model y = -Z)
        const a = [p[i], -p[i + 2]], b = [p[i + 3], -p[i + 5]], c = [p[i + 6], -p[i + 8]];
        up += Math.abs(S.area([a, b, c]));
      }
    }
    return up;
  };
  const without = { ...h, stairs: [] };
  const holed = floorArea(buildHouse(h, null, { roof: false, ground: false }));
  const whole = floorArea(buildHouse(without, null, { roof: false, ground: false }));
  assert.ok(close(whole - holed, fx.houses.U_180.placed[0].hole_area, 1e-3), `${whole} - ${holed}`);
  const built = buildHouse(h, null, { roof: false, ground: false });
  for (const m of ["f_wood", "f_linen", "f_dark_wood"]) assert.ok(built.parts[m] && built.parts[m].positions.length > 0, m);
  const upstairs = buildHouse(h, null, { level: 1, ground: false });
  assert.ok(!upstairs.parts.f_linen, "the stair below is ghost from the floor above");
  assert.ok(upstairs.parts.ghost.positions.length > buildHouse(without, null, { level: 1, ground: false }).parts.ghost.positions.length);
  const t0 = performance.now();
  for (let i = 0; i < 20; i++) buildHouse(fx.houses.three_floors.house, null, { roof: false });
  assert.ok((performance.now() - t0) / 20 < 60, "a house with 3 stairs meshes in < 60 ms");
});

test("a stair is picked under the mouse", () => {
  const h = fx.houses.straight_0.house;
  const [pl] = S.placed(h);
  const [x0, y0, x1, y1] = F.bbox(pl.parts[0]);
  const rayBox = (o, d, min, max) => {
    let t0 = -Infinity, t1 = Infinity;
    for (let i = 0; i < 3; i++) {
      if (Math.abs(d[i]) < 1e-12) { if (o[i] < min[i] || o[i] > max[i]) return null; continue; }
      let a = (min[i] - o[i]) / d[i], b = (max[i] - o[i]) / d[i];
      if (a > b) [a, b] = [b, a];
      t0 = Math.max(t0, a); t1 = Math.min(t1, b);
      if (t0 > t1) return null;
    }
    return t1 < 0 ? null : Math.max(t0, 0);
  };
  const hit = S.pickStair([pl], [(x0 + x1) / 2, (y0 + y1) / 2, 20], [0, 0, -1], rayBox);
  assert.equal(hit.stair.id, "stair");
  assert.ok(close(hit.t, 20 - pl.z - pl.plan.rules.rise));
  assert.equal(S.pickStair([pl], [x1 + 1, y1 + 1, 20], [0, 0, -1], rayBox), null);
  assert.equal(r4(pl.plan.rules.riser), r4(2.8 / 15));
});
