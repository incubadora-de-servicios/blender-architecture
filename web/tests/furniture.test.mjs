// Tests of the furniture of the 3D view (web/builder/furniture.js, and its part of mesh.js), with node:
//
//     node --test web/tests/furniture.test.mjs
//
// fixtures/furniture.json is made by Python (web/tests/make_fixtures.py, blender/interior/): the
// catalogue, the boxes of every piece, the plans of furnished rooms and whether a moved piece fits
// must be the same here.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as F from "../builder/furniture.js";
import * as M from "../builder/model.js";
import { CUT, buildHouse } from "../builder/mesh.js";

const fx = JSON.parse(readFileSync(new URL("./fixtures/furniture.json", import.meta.url)));
const close = (a, b, eps = 2e-4) => Math.abs(a - b) < eps;
const closeAll = (a, b, eps) => a.length === b.length && a.every((v, i) => close(v, b[i], eps));

test("the catalogue is the Python one", () => {
  assert.deepEqual(Object.keys(F.TYPES).sort(), Object.keys(fx.types).sort());
  for (const [t, v] of Object.entries(fx.types)) assert.deepEqual(F.TYPES[t].slice(0, 6), v, t);
  assert.deepEqual(F.KIND_TYPES, fx.kind_types);
  assert.deepEqual(F.MATERIALS, fx.materials);
  assert.deepEqual(F.STYLES, fx.styles);
  assert.deepEqual(F.FINISH, fx.finish);
});

test("the boxes of every piece are the Python boxes", () => {
  for (const [key, { size, boxes }] of Object.entries(fx.boxes)) {
    const [name, style = "cottage"] = key.split("#");
    const mine = F.boxes(name.split("@")[0], ...size, style);
    assert.equal(mine.length, boxes.length, key);
    mine.forEach(([m, a, b], i) => {
      assert.equal(m, boxes[i][0], `${key} ${i}`);
      assert.ok(closeAll(a, boxes[i][1]) && closeAll(b, boxes[i][2]), `${key} ${i}: ${a} ${b} vs ${boxes[i][1]} ${boxes[i][2]}`);
    });
  }
});

test("the plan of a room (inside, door swings, window fronts) is the Python plan", () => {
  for (const [name, h] of Object.entries(fx.houses)) {
    for (const py of h.plans) {
      const f = M.floorAt(h.house, py.level);
      const room = f.rooms.find((r) => r.name === py.room);
      const plan = F.planRoom(f, room, M.deriveWalls(f, M.baseZ(h.house, f.level)));
      assert.ok(closeAll(plan.interior.flat(), py.interior.flat(), 1e-4), `${name} ${py.room}`);
      assert.equal(plan.doors.length, py.doors.length, `${name} ${py.room} doors`);
      plan.doors.forEach((r, i) => assert.ok(closeAll(r.flat(), py.doors[i].flat(), 1e-4), `${name} ${py.room} door ${i}`));
      assert.equal(plan.windows.length, py.windows.length, `${name} ${py.room} windows`);
      plan.windows.forEach(([r, sill], i) => assert.ok(closeAll(r.flat(), py.windows[i][0].flat(), 1e-4) && sill === py.windows[i][1]));
    }
  }
});

test("every piece of the automatic layout fits, and a moved piece fits or not as in Python", () => {
  let checked = 0, refused = 0;
  for (const [name, h] of Object.entries(fx.houses)) {
    const plans = {};
    for (const py of h.plans) {
      const f = M.floorAt(h.house, py.level);
      plans[py.level + "/" + py.room] = F.planRoom(f, f.rooms.find((r) => r.name === py.room), M.deriveWalls(f, M.baseZ(h.house, f.level)));
    }
    for (const room of h.interior.rooms) {
      const plan = plans[room.level + "/" + room.room];
      for (const p of room.pieces) assert.equal(F.problem(plan, p, room.pieces), null, `${name} ${p.id}`);
    }
    for (const { piece, problem } of h.probes) {
      const room = h.interior.rooms.find((r) => r.room === piece.room && r.level === piece.level);
      const mine = F.problem(plans[piece.level + "/" + piece.room], piece, room.pieces);
      assert.equal(mine, problem, `${name} ${piece.id} at ${piece.x}, ${piece.y} turned ${piece.rotation}`);
      checked++;
      if (problem) refused++;
    }
  }
  assert.ok(checked > 200 && refused > 50 && refused < checked, `${checked} probes, ${refused} refused`);
});

test("snap: onto the grid and back against the wall it is near; facing: back to the nearest wall", () => {
  const plan = { interior: [0.125, 0.125, 3.875, 3.875], doors: [], windows: [] };
  const bed = { type: "bed", width: 1.6, depth: 2.0, height: 0.55, rotation: 0, x: 2, y: 2 };
  assert.deepEqual(F.snapPiece(plan, bed, 2.012, 1.31), [2, 1.145]);  // the back on the south wall (gap 0.02)
  assert.deepEqual(F.snapPiece(plan, bed, 2.012, 1.9), [2, 1.9]);  // far from the walls: the grid
  assert.deepEqual(F.snapPiece(plan, bed, 1.99, 1.93, 0.25, [1.975, 1.975]), [1.975, 1.925]);  // the move on the grid
  assert.equal(F.facing(plan, 0.5, 2), 270);
  assert.equal(F.facing(plan, 2, 3.6), 180);
  assert.equal(F.facing(plan, 3.7, 1.0), 90);
});

test("the mesh draws the pieces, and the cutaway cuts the walls and leaves out the roof", () => {
  const h = fx.houses.cottage;
  const pieces = h.interior.rooms.flatMap((r) => r.pieces);
  const full = buildHouse(h.house, null, { pieces });
  assert.ok(full.parts.f_wood && full.parts.f_fabric && full.parts.roof);
  const cut = buildHouse(h.house, null, { pieces, cut: CUT, top: 0 });
  assert.ok(!cut.parts.roof && cut.parts.f_wood);
  let top = 0;
  for (const name of ["stone", "plaster"]) {
    const p = cut.parts[name];
    if (!p) continue;
    for (let i = 1; i < p.positions.length; i += 3) top = Math.max(top, p.positions[i]);
  }
  assert.ok(top <= CUT + 1e-6, `walls up to ${top}`);
  const bare = buildHouse(h.house, null, {});
  assert.ok(!bare.parts.f_wood);
});

test("a ray picks the piece it meets first", () => {
  const pieces = fx.houses.cottage.interior.rooms.flatMap((r) => r.pieces);
  const bed = pieces.find((p) => p.type === "bed");
  const hit = F.pickPiece(pieces, [bed.x, bed.y, 10], [0, 0, -1], M.rayBox);
  assert.equal(hit.piece.id, "bed");
  assert.ok(close(hit.t, 10 - bed.height, 1e-6));
  assert.equal(F.pickPiece(pieces, [-5, -5, 10], [0, 0, -1], M.rayBox), null);
});

test("polygon rooms: the plan is a polygon, pieces against an angled wall take its angle and fit", () => {
  const h = fx.houses.polygon_rooms;
  const rooms = Object.fromEntries(h.interior.rooms.map((r) => [r.room, r]));
  const f = M.floorAt(h.house, 0), walls = M.deriveWalls(f, 0);
  const plan = (name) => F.planRoom(f, f.rooms.find((r) => r.name === name), walls);
  const ell = plan("dormitorio");
  assert.equal(ell.interior.length, 6);
  assert.ok(rooms.dormitorio.pieces.some((p) => p.type === "bed"));
  const office = plan("despacho");
  const desk = rooms.despacho.pieces.find((p) => p.type === "desk");
  assert.ok(desk && !F.rightAngle(desk.rotation), `desk turned ${desk && desk.rotation}`);
  assert.ok(Math.abs(desk.rotation - office.sides[2].rotation) < 1e-6);  // its back on the angled wall
  // a piece across the inner corner of the L does not fit, though its box is inside the box of the room
  const across = { ...rooms.dormitorio.pieces[0], id: "x", type: "wardrobe", width: 1.2, depth: 0.6, height: 2, rotation: 0, x: 13.2, y: 3.2 };
  assert.equal(F.problem(ell, across, []), "it does not fit inside the room");
  // dragged near the angled wall: facing turns it to the wall, the snap puts its back on the wall (gap 0.02)
  const s = office.sides[2], t = (s.a + s.b) / 2 - 1.2;  // 1.2 m from the middle of the angled wall, 0.3 m in
  const [gx, gy] = [t * s.u[0] + (s.c + 0.3) * s.n[0], t * s.u[1] + (s.c + 0.3) * s.n[1]];
  const rot = F.facing(office, gx, gy);
  assert.ok(Math.abs(rot - s.rotation) < 1e-6);
  const piece = { type: "bookshelf", width: 0.9, depth: 0.35, height: 1.9, rotation: rot, x: gx, y: gy };
  const [x, y] = F.snapPiece(office, piece, gx, gy);
  const d = Math.min(...F.corners(F.footprint({ ...piece, x, y })).map(([px, py]) => px * s.n[0] + py * s.n[1] - s.c));
  assert.ok(Math.abs(d - F.GAP) < 1e-3, `back ${d} from the wall`);
  assert.equal(F.problem(office, { ...piece, x, y, id: "b" }, []), null);  // inside, off the door
});

test("a turned piece: its boxes are slabs, a ray picks it in its own frame", () => {
  const p = { id: "desk", type: "desk", width: 1.2, depth: 0.6, height: 0.75, rotation: 30, x: 2, y: 2, z: 0 };
  const parts = F.worldBoxes(p);
  assert.ok(parts.every((b) => b[3] && b[3].length === 4));
  const built = buildHouse(fx.houses.cottage.house, null, { pieces: [p] });
  assert.ok(built.parts.f_wood);
  const hit = F.pickPiece([p], [2.5, 2.2, 10], [0, 0, -1], M.rayBox);
  assert.equal(hit && hit.piece.id, "desk");
  assert.equal(F.pickPiece([p], [2.75, 1.5, 10], [0, 0, -1], M.rayBox), null);  // in its box, not in it
  assert.equal(F.rotation(-90), 270);
  assert.equal(F.rotation(26.56505), 26.565);
});

// -- groups: a piece and the pieces that go with it (parent) move, turn and go together --------------

const P = (id, type, x, y, rotation, w, d, h, parent = "") => ({ room: "r", level: 0, id, type, x, y, z: 0, rotation, width: w, depth: d, height: h, auto: false, parent });
// a bed (foot 1.2..2.8 x 1.0..3.0) with two nightstands, a plant on the west one (a grandchild), a wardrobe
const bedroom = () => [
  P("bed", "bed", 2, 2, 0, 1.6, 2, 0.5),
  P("nightstand", "nightstand", 0.95, 1.2, 0, 0.45, 0.4, 0.55, "bed"),
  P("nightstand_2", "nightstand", 3.05, 1.2, 0, 0.45, 0.4, 0.55, "bed"),
  P("lamp", "plant", 0.95, 0.75, 0, 0.3, 0.3, 0.3, "nightstand"),
  P("wardrobe", "wardrobe", 5.0, 0.4, 0, 1.2, 0.6, 2.0),
];
const open = { interior: [0, 0, 6, 5], doors: [], windows: [] };
const at = (p, x, y, r) => close(p.x, x) && close(p.y, y) && (r === undefined || close(p.rotation, r, 1e-3));

test("a group: the piece, its children and theirs; the piece first, then in the order of the room", () => {
  const ps = bedroom();
  assert.deepEqual(F.group(ps, "bed").map((p) => p.id), ["bed", "nightstand", "nightstand_2", "lamp"]);
  assert.deepEqual(F.group(ps, "nightstand").map((p) => p.id), ["nightstand", "lamp"]);
  assert.deepEqual(F.group(ps, "wardrobe").map((p) => p.id), ["wardrobe"]);
  assert.deepEqual(F.group(ps, "nope"), []);
  const loop = [P("a", "plant", 1, 1, 0, 0.3, 0.3, 0.3, "b"), P("b", "plant", 2, 2, 0, 0.3, 0.3, 0.3, "a")];
  assert.deepEqual(F.group(loop, "a").map((p) => p.id), ["a", "b"]);  // a loop of parents ends
});

test("moving and turning a parent takes its group, keeping their places around it", () => {
  const ps = bedroom();
  const moved = F.movedGroup(ps, ps[0], 2.5, 2.3, 0);
  assert.deepEqual(moved.map((p) => p.id), ["bed", "nightstand", "nightstand_2", "lamp"]);
  assert.ok(at(moved[0], 2.5, 2.3, 0) && at(moved[1], 1.45, 1.5, 0) && at(moved[2], 3.55, 1.5, 0) && at(moved[3], 1.45, 1.05, 0));
  assert.ok(moved.every((p) => p.auto === false));
  // turned 90 around the bed's centre: the nightstand's (-1.05, -0.8) from it becomes (0.8, -1.05)
  const turned = F.movedGroup(ps, ps[0], 2, 2, 90);
  assert.ok(at(turned[1], 2.8, 0.95, 90) && at(turned[2], 2.8, 3.05, 90) && at(turned[3], 3.25, 0.95, 90), JSON.stringify(turned));
  const odd = F.movedGroup(ps, ps[0], 2, 2, 30);
  assert.ok(odd.every((p) => p.rotation === 30));
  assert.ok(close(Math.hypot(odd[1].x - 2, odd[1].y - 2), Math.hypot(1.05, 0.8)));  // as far from the bed
  assert.equal(ps[1].x, 0.95);  // the pieces given are not changed
});

test("a group fits as a whole or not at all; its own pieces are not in each other's way", () => {
  const ps = bedroom();
  assert.equal(F.moveInRoom(open, ps, ps[0], 2.5, 2.3, 0).problem, null);
  // the bed alone fits at x 0.9, but its west nightstand would be outside the room
  assert.equal(F.problem(open, { ...ps[0], x: 0.9 }, [ps[4]]), null);
  assert.equal(F.moveInRoom(open, ps, ps[0], 0.9, 2, 0).problem, "its nightstand: it does not fit inside the room");
  // the bed fits against the wardrobe, its east nightstand would stand on it
  assert.equal(F.problem(open, { ...ps[0], x: 3.5, y: 1.2 }, [ps[4]]), null);
  assert.equal(F.moveInRoom(open, ps, ps[0], 3.5, 1.2, 0).problem, "its nightstand: it would overlap the wardrobe");
  // turned in a narrower room: the plant on the nightstand would go through the east wall
  assert.equal(F.moveInRoom({ ...open, interior: [0, 0, 3.2, 5] }, ps, ps[0], 2, 2, 90).problem, "its plant: it does not fit inside the room");
});

test("a child moved on its own: with its own children only, and it leaves the group when far away", () => {
  const ps = bedroom();
  const near = F.moveInRoom(open, ps, ps[1], 0.9, 1.3, 0);
  assert.deepEqual(near.moved.map((p) => p.id), ["nightstand", "lamp"]);  // not the bed, not the other nightstand
  assert.ok(at(near.moved[1], 0.9, 0.85));
  assert.equal(near.problem, null);
  assert.equal(near.leaves, null);
  const far = F.moveInRoom(open, ps, ps[1], 4.5, 4.5, 0);
  assert.equal(far.problem, null);
  assert.equal(far.leaves && far.leaves.id, "bed");
  // the bed's footprint grown by GROUP_REACH starts at x 0.6; a nightstand is 0.45 wide
  assert.equal(F.staysWith(ps[0], { ...ps[1], x: 1.2 - F.GROUP_REACH - 0.225 + 0.01 }), true);
  assert.equal(F.staysWith(ps[0], { ...ps[1], x: 1.2 - F.GROUP_REACH - 0.225 - 0.05 }), false);
});

test("a group moved or turned as in Python (moved_group, group_problem, stays_with)", () => {
  let checked = 0, refused = 0, left = 0;
  for (const [name, h] of Object.entries(fx.houses)) {
    assert.ok(h.groups, `${name}: no groups in fixtures/furniture.json: run web/tests/make_fixtures.py`);
    for (const g of h.groups) {
      const room = h.interior.rooms.find((r) => r.room === g.room && r.level === g.level);
      const f = M.floorAt(h.house, g.level);
      const plan = F.planRoom(f, f.rooms.find((r) => r.name === g.room), M.deriveWalls(f, M.baseZ(h.house, f.level)));
      const piece = room.pieces.find((p) => p.id === g.id);
      const mine = F.moveInRoom(plan, room.pieces, piece, g.x, g.y, g.rotation);
      const what = `${name} ${g.id} to ${g.x}, ${g.y} turned ${g.rotation}`;
      assert.deepEqual(mine.moved.map((p) => p.id), g.moved.map((p) => p.id), what);
      mine.moved.forEach((p, i) => {
        const py = g.moved[i];
        assert.ok(at(p, py.x, py.y, py.rotation), `${what}: ${p.id} ${p.x}, ${p.y}, ${p.rotation} vs ${py.x}, ${py.y}, ${py.rotation}`);
      });
      assert.equal(mine.problem, g.problem, what);
      assert.equal(mine.leaves ? mine.leaves.id : null, g.leaves, what);
      checked++;
      if (g.problem) refused++;
      if (g.leaves) left++;
    }
  }
  assert.ok(checked > 40 && refused > 0 && refused < checked && left > 0, `${checked} group moves, ${refused} refused, ${left} left`);
});

test("the style of the house dresses the furniture in the view (materials and shapes)", () => {
  const { house, interior } = fx.houses.cottage;
  const pieces = interior.rooms.flatMap((r) => r.pieces);
  const mats = (style) => {
    const h = structuredClone(house);
    h.house.style = style;
    return Object.keys(buildHouse(h, null, { pieces, roof: false }).parts).filter((m) => m.startsWith("f_")).sort();
  };
  const cottage = mats("cottage");
  assert.ok(cottage.includes("f_wood") && !cottage.some((m) => /f_(medieval|modern|fantasy)_/.test(m)), cottage.join());
  for (const style of ["medieval", "modern", "fantasy"]) {
    const m = mats(style);
    assert.ok(m.includes(`f_${style}_wood`) && !m.includes("f_wood"), `${style}: ${m.join()}`);
  }
  assert.deepEqual(mats("nonsense"), cottage);  // an unknown style: a cottage
  // the shapes: a medieval dining table has benches (2 long seats), not chairs; a modern sofa stands on legs
  const table = (style) => F.boxes("dining_table", 1.6, 2.0, 0.75, style);
  const seats = (bs) => bs.filter(([m, a, b]) => m.endsWith("wood") && close(b[2], 0.45) && b[0] - a[0] > 1.0).length;
  assert.equal(seats(table("medieval")), 2);
  assert.ok(table("cottage").length > table("medieval").length);
  assert.ok(F.boxes("sofa", 2, 0.9, 0.8, "modern").some(([m]) => m === "modern_metal"));
  // the footprint never changes: the layout is the same in every style
  for (const t of Object.keys(F.TYPES)) {
    const [w, d, h] = F.TYPES[t];
    const bb = (bs) => [0, 1, 2].map((i) => Math.min(...bs.map((b) => b[1][i]))).concat([0, 1, 2].map((i) => Math.max(...bs.map((b) => b[2][i]))));
    const c = bb(F.boxes(t, w, d, h));
    for (const style of ["medieval", "modern", "fantasy"]) {
      const o = bb(F.boxes(t, w, d, h, style));
      assert.ok(o.every((v, i) => (i < 3 ? v >= c[i] - 1e-6 : v <= c[i] + 1e-6)), `${t} ${style}: ${o} in ${c}`);
    }
  }
});
