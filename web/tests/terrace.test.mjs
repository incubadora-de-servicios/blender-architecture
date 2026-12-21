// Terraces in the 3D view (web/builder/terrace.js) against Python (blender/model/terrace.py):
// fixtures/terraces.json is made by web/tests/make_fixtures.py: where each terrace is and a
// digest of its solids in every style; the mesher draws them; the tool makes add_terrace.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as T from "../builder/terrace.js";
import { buildHouse } from "../builder/mesh.js";
import { allWalls, outward } from "../builder/model.js";

const fx = JSON.parse(readFileSync(new URL("./fixtures/terraces.json", import.meta.url)));
const close = (a, b, tol = 1e-6) => Math.abs(a - b) <= tol;
const digest = (pieces) => {
  const materials = {};
  let sum = 0;
  for (const [m, bottom, top] of pieces) { materials[m] = (materials[m] || 0) + 1; for (const p of [...bottom, ...top]) for (const v of p) sum += v; }
  return { count: pieces.length, materials, sum };
};

test("every terrace is where Python puts it", () => {
  for (const [name, e] of Object.entries(fx.houses)) {
    const got = T.placed(e.house);
    assert.equal(got.length, e.placed.length, name);
    got.forEach((p, i) => {
      const want = e.placed[i];
      assert.equal(p.terrace.id, want.id);
      assert.equal(p.axis, want.axis, want.id);
      p.rect.forEach((v, k) => assert.ok(close(v, want.rect[k]), `${name} ${want.id} rect ${p.rect} != ${want.rect}`));
      assert.ok(close(p.top, want.top) && close(p.line, want.line), `${name} ${want.id} top/line`);
      assert.equal(p.legs.length, want.legs.length, `${name} ${want.id} legs`);
      p.legs.forEach((g, k) => {
        assert.equal(g.side, want.legs[k].side);
        g.rect.forEach((v, j) => assert.ok(close(v, want.legs[k].rect[j]), `${name} ${want.id} leg ${k} rect ${g.rect}`));
        g.quad.forEach((q, j) => assert.ok(close(q[0], want.legs[k].quad[j][0]) && close(q[1], want.legs[k].quad[j][1]),
          `${name} ${want.id} leg ${k} quad ${JSON.stringify(g.quad)} != ${JSON.stringify(want.legs[k].quad)}`));
      });
      if (want.steps === null) assert.equal(p.steps, null, `${name} ${want.id}: no steps`);
      else {
        assert.ok(p.steps, `${name} ${want.id}: steps`);
        for (const k of ["side", "risers", "door"]) assert.equal(p.steps[k], want.steps[k], `${name} ${want.id} steps ${k}`);
        for (const k of ["width", "riser", "tread"]) assert.ok(close(p.steps[k], want.steps[k]), `${name} ${want.id} steps ${k}`);
        for (const k of ["at", "foot"]) p.steps[k].forEach((v, j) => assert.ok(close(v, want.steps[k][j]), `${name} ${want.id} steps ${k}`));
      }
    });
  }
});

test("the solids of every terrace in every style are Python's", () => {
  for (const [name, e] of Object.entries(fx.houses)) {
    for (const p of T.placed(e.house)) {
      for (const style of ["cottage", "medieval", "modern", "fantasy", "scandinavian"]) {
        const want = e.pieces[`${p.terrace.id}_${style}`], got = digest(T.pieces(e.house, p, style));
        const what = `${name} ${p.terrace.id} ${style}`;
        assert.equal(got.count, want.count, `${what}: ${got.count} solids, Python ${want.count}`);
        assert.deepEqual(got.materials, want.materials, what);
        assert.ok(close(got.sum, want.sum, 0.05), `${what}: sum ${got.sum} != ${want.sum}`);
      }
    }
  }
});

test("the mesher draws them (in the furniture materials of the style)", () => {
  const h = fx.houses.two_floors.house;
  const without = buildHouse({ ...h, terraces: [] }, null, { roof: false });
  const withT = buildHouse(h, null, { roof: false });
  assert.ok(withT.parts.f_wood && withT.parts.f_wood.positions.length > 0);
  assert.ok(!without.parts.f_wood || withT.parts.f_wood.positions.length > without.parts.f_wood.positions.length);
  const modern = buildHouse({ ...h, house: { ...h.house, style: "modern" } }, null, { roof: false });
  assert.ok(modern.parts.f_modern_metal || modern.parts.f_metal);
});

test("the tool: a click on an outside wall makes add_terrace on its facade, centred there", () => {
  const h = fx.houses.two_floors.house;
  const walls = allWalls(h).filter((w) => w.level === 0 && w.exterior);
  const south = walls.find((w) => outward(w, h.floors[0])[1] < -0.5);
  const res = T.addTerrace(h, south, south.length * 0.25, outward(south, h.floors[0]));
  assert.equal(res.command.action, "add_terrace");
  assert.equal(res.command.side, "south");
  assert.equal(res.command.level, 0);
  assert.equal(res.command.door, true);
  assert.ok(res.command.position >= 0.2 && res.command.position <= 0.3, String(res.command.position));
  const inner = { ...south, exterior: false };
  assert.ok(T.addTerrace(h, inner, 1, [0, -1]).problem);
});

test("round the corners and down the steps: an L, a U, raised decks", () => {
  const co = fx.houses.corners.house, ps = T.placed(co);
  const l = ps.find((p) => p.terrace.wrap && p.terrace.wrap.length === 1), u = ps.find((p) => p.terrace.wrap && p.terrace.wrap.length === 2);
  assert.deepEqual(l.legs.map((g) => g.side), ["south", "east"]);
  assert.deepEqual(u.legs.map((g) => g.side), ["west", "north", "east"]);
  // mitred: the two legs of the L share the diagonal from the house corner to the outer corner
  const [a, b] = l.legs, shared = a.quad.filter((q) => b.quad.some((r) => close(q[0], r[0]) && close(q[1], r[1])));
  assert.equal(shared.length, 2);
  assert.ok(l.steps && l.steps.risers === 4, JSON.stringify(l.steps));  // 0.6 m: 4 risers of 0.15
  assert.equal(u.steps, null);  // level with the floor: no steps
  const st = fx.houses.steps.house, sp = T.placed(st);
  const front = sp.find((p) => p.terrace.side === "south");
  assert.ok(front.steps.door && front.steps.side === "south", JSON.stringify(front.steps));
  assert.equal(sp.find((p) => p.terrace.side === "west").steps.side, "north");
  assert.equal(sp.find((p) => p.terrace.side === "east").steps, null);  // steps: none
  // the steps are drawn: more deck solids than without them
  const flat = { ...st, terraces: st.terraces.map((t) => ({ ...t, steps: "none" })) };
  const n = (h) => T.placed(h).reduce((s, p) => s + T.pieces(h, p).length, 0);
  assert.ok(n(st) > n(flat));
});
