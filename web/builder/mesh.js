// The mesher of the 3D view: House JSON -> triangles, in plain JavaScript (no three.js, no DOM),
// so that it is tested with node and runs every frame of a drag (a cottage takes ~1 ms).
//
// It is a light, stylised copy of what Blender builds (blender/geometry/): floors, walls with the
// holes of their doors and windows, frames, glass, sills, a gable roof over the footprint with its
// gables and ridge, the pad, the path and the trees of blender/environment/layout.py (the server
// sends where they are). The detail is in the textures (web/builder/textures.js), not in the
// triangles. Output: one list of triangles per material, in three.js coordinates
// (X = x east, Y = z up, Z = -y south), positions / normals / uvs (uvs in metres).

import { allWalls, bounds, baseZ, floors, openings, outward, roof, span, totalHeight } from "./model.js";
import { MATERIALS as FURNITURE, worldBoxes } from "./furniture.js";
import * as S from "./stairs.js";
import * as T from "./terrace.js";

export const MATERIALS = ["plaster", "stone", "trim", "timber", "floor", "roof", "ridge", "glass", "frame", "door",
                          "plinth", "ground", "pad", "path", "pathstone", "ghost",
                          ...Object.keys(FURNITURE).map((k) => "f_" + k)];
//: The cutaway of the interior view: the walls end this high above their floor.
export const CUT = 1.15;

class Parts {
  constructor() {
    this.parts = {};
  }
  part(mat) {
    return (this.parts[mat] ||= { positions: [], normals: [], uvs: [] });
  }
  // A convex planar polygon (model coordinates), facing ``out`` (a point it faces away from) if given.
  poly(mat, pts, away = null, uvf = null) {
    let n = [0, 0, 0];
    for (let i = 0; i < pts.length; i++) {  // Newell
      const a = pts[i], b = pts[(i + 1) % pts.length];
      n[0] += (a[1] - b[1]) * (a[2] + b[2]);
      n[1] += (a[2] - b[2]) * (a[0] + b[0]);
      n[2] += (a[0] - b[0]) * (a[1] + b[1]);
    }
    const len = Math.hypot(...n);
    if (len < 1e-12) return;
    n = n.map((v) => v / len);
    if (away) {
      const c = centroid(pts);
      if ((c[0] - away[0]) * n[0] + (c[1] - away[1]) * n[1] + (c[2] - away[2]) * n[2] < 0) {
        pts = [...pts].reverse();
        n = n.map((v) => -v);
      }
    }
    const p = this.part(mat);
    const ax = Math.abs(n[0]), ay = Math.abs(n[1]), az = Math.abs(n[2]);
    const uv = uvf || (az >= ax && az >= ay ? (q) => [q[0], q[1]] : ax >= ay ? (q) => [q[1] * Math.sign(n[0] || 1), q[2]] : (q) => [-q[0] * Math.sign(n[1] || 1), q[2]]);
    for (let i = 1; i + 1 < pts.length; i++) {
      for (const q of [pts[0], pts[i], pts[i + 1]]) {
        p.positions.push(q[0], q[2], -q[1]);
        p.normals.push(n[0], n[2], -n[1]);
        p.uvs.push(...uv(q));
      }
    }
  }
  // A convex solid given by its faces (any winding: each face is turned to face out).
  solid(mat, faces, uvf = null) {
    const c = centroid(faces.flat());
    for (const f of faces) this.poly(mat, f, c, uvf);
  }
  box(mat, min, max) {
    const [x0, y0, z0] = min, [x1, y1, z1] = max;
    if (x1 - x0 < 1e-6 || y1 - y0 < 1e-6 || z1 - z0 < 1e-6) return;
    this.solid(mat, [
      [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]], [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],
      [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], [[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]],
      [[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]], [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]],
    ]);
  }
  // A box rotated by ``angle`` around z, centred on (cx, cy), from z0 to z1.
  rotatedBox(mat, cx, cy, sx, sy, z0, z1, angle) {
    const c = Math.cos(angle), s = Math.sin(angle);
    const corner = (u, v, z) => [cx + u * c - v * s, cy + u * s + v * c, z];
    const q = [[-sx / 2, -sy / 2], [sx / 2, -sy / 2], [sx / 2, sy / 2], [-sx / 2, sy / 2]];
    const bottom = q.map(([u, v]) => corner(u, v, z0)), top = q.map(([u, v]) => corner(u, v, z1));
    this.solid(mat, [bottom, top, ...q.map((_, i) => [bottom[i], bottom[(i + 1) % 4], top[(i + 1) % 4], top[i]])]);
  }
  // A vertical prism over a (counter-clockwise, maybe concave) polygon: ear-clipped caps.
  prism(mat, pts, z0, z1) {
    for (const [a, b, c] of earClip(pts)) {
      this.poly(mat, [[...a, z1], [...b, z1], [...c, z1]]);
      this.poly(mat, [[...c, z0], [...b, z0], [...a, z0]]);
    }
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      this.poly(mat, [[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]]);
    }
  }
  // A slab over a polygon with holes (the openings of the stairs, stairs.js triangulate, the same
  // as Blender): its caps and a side face along the outline and around each hole.
  holedSlab(mat, outer, holes, z0, z1) {
    for (const [a, b, c] of S.triangulate(outer, holes)) {
      this.poly(mat, [[...a, z1], [...b, z1], [...c, z1]]);
      this.poly(mat, [[...c, z0], [...b, z0], [...a, z0]]);
    }
    for (const loop of [outer, ...holes]) {
      const ccw = S.area(loop) > 0, inner = loop !== outer;
      for (let i = 0; i < loop.length; i++) {
        let a = loop[i], b = loop[(i + 1) % loop.length];
        if (ccw === inner) [a, b] = [b, a];  // outline: outwards; a hole: into the hole
        this.poly(mat, [[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]]);
      }
    }
  }
  // A planar polygon of any shape (model coordinates): ear-clipped, facing where its winding says.
  face(mat, pts3, uvf = null) {
    const n = newell(pts3);
    const ax = Math.abs(n[0]), ay = Math.abs(n[1]), az = Math.abs(n[2]);
    const [i, j] = az >= ax && az >= ay ? [0, 1] : ax >= ay ? [1, 2] : [0, 2];
    for (const tri of earClip(pts3.map((p, k) => [p[i], p[j], k]))) {
      let t3 = tri.map((q) => pts3[q[2]]);
      const m = newell(t3);
      if (m[0] * n[0] + m[1] * n[1] + m[2] * n[2] < 0) t3 = t3.reverse();
      this.poly(mat, t3, null, uvf);
    }
  }
  // Two quads (bottom and top) of the same 4 corners order -> a slab with 6 faces.
  slab(mat, bottom, top, uvf = null) {
    this.solid(mat, [bottom, top, ...bottom.map((_, i) => [bottom[i], bottom[(i + 1) % 4], top[(i + 1) % 4], top[i]])], uvf);
  }
  // A box in the frame of a wall: u along the wall, v across it (outward +), z up.
  // Any angle (polygon rooms): u from the wall's start along it, v along w.nrm. With ``cut``
  // (the cutaway) nothing of a wall is higher than its floor + cut.
  wallBox(mat, w, u0, u1, v0, v1, z0, z1) {
    if (this.cut != null) z1 = Math.min(z1, w.base + this.cut);
    if (u1 - u0 < 1e-6 || Math.abs(v1 - v0) < 1e-6 || z1 - z0 < 1e-6) return;
    const [ux, uy] = w.u, [nx, ny] = w.nrm;
    if ((ux === 0 || uy === 0) && (nx === 0 || ny === 0)) {  // axis-aligned: a plain box
      const xs = [w.start[0] + ux * u0 + nx * v0, w.start[0] + ux * u1 + nx * v1];
      const ys = [w.start[1] + uy * u0 + ny * v0, w.start[1] + uy * u1 + ny * v1];
      this.box(mat, [Math.min(...xs), Math.min(...ys), z0], [Math.max(...xs), Math.max(...ys), z1]);
      return;
    }
    const c = (u, v, z) => [w.start[0] + ux * u + nx * v, w.start[1] + uy * u + ny * v, z];
    const b = [c(u0, v0, z0), c(u1, v0, z0), c(u1, v1, z0), c(u0, v1, z0)];
    const t = [c(u0, v0, z1), c(u1, v0, z1), c(u1, v1, z1), c(u0, v1, z1)];
    this.solid(mat, [b, t, ...b.map((_, i) => [b[i], b[(i + 1) % 4], t[(i + 1) % 4], t[i]])]);
  }
  arrays() {
    const out = {};
    for (const [mat, p] of Object.entries(this.parts)) {
      out[mat] = { positions: Float32Array.from(p.positions), normals: Float32Array.from(p.normals), uvs: Float32Array.from(p.uvs) };
    }
    return out;
  }
}

function newell(pts) {
  const n = [0, 0, 0];
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[(i + 1) % pts.length];
    n[0] += (a[1] - b[1]) * (a[2] + b[2]);
    n[1] += (a[2] - b[2]) * (a[0] + b[0]);
    n[2] += (a[0] - b[0]) * (a[1] + b[1]);
  }
  const l = Math.hypot(...n) || 1;
  return n.map((v) => v / l);
}

function area2(pts) {
  let s = 0;
  for (let i = 0; i < pts.length; i++) { const a = pts[i], b = pts[(i + 1) % pts.length]; s += a[0] * b[1] - b[0] * a[1]; }
  return s / 2;
}

// Ear clipping of a simple counter-clockwise polygon [[x, y]...] -> triangles (the same points).
export function earClip(poly) {
  const pts = area2(poly) < 0 ? [...poly].reverse() : [...poly];
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const inTri = (p, a, b, c) => cross(a, b, p) > 1e-12 && cross(b, c, p) > 1e-12 && cross(c, a, p) > 1e-12;
  const idx = pts.map((_, i) => i), out = [];
  let guard = 0;
  while (idx.length > 3 && guard++ < 5000) {
    let cut = false;
    for (let k = 0; k < idx.length; k++) {
      const a = pts[idx[(k + idx.length - 1) % idx.length]], b = pts[idx[k]], c = pts[idx[(k + 1) % idx.length]];
      if (cross(a, b, c) <= 1e-12) continue;
      if (idx.some((j) => ![a, b, c].includes(pts[j]) && inTri(pts[j], a, b, c))) continue;
      out.push([a, b, c]); idx.splice(k, 1); cut = true; break;
    }
    if (!cut) { out.push([pts[idx[idx.length - 1]], pts[idx[0]], pts[idx[1]]]); idx.splice(0, 1); }
  }
  if (idx.length === 3) out.push(idx.map((i) => pts[i]));
  return out;
}

function centroid(pts) {
  const c = [0, 0, 0];
  for (const p of pts) { c[0] += p[0]; c[1] += p[1]; c[2] += p[2]; }
  return c.map((v) => v / pts.length);
}

function hash(i, seed = 0) {
  const x = Math.sin(i * 127.1 + seed * 311.7) * 43758.5453;
  return x - Math.floor(x);
}

// The look of a style (names of the materials of each element).
export function look(house) {
  const style = house.house.style;
  const stone = style === "medieval" || !!house.house.stone_walls;
  // the gable ends: timber-framed, but the wall itself in a modern or scandinavian house
  const plain = style === "modern" || style === "scandinavian";
  return { style, wall: stone ? "stone" : "plaster", gable: plain ? (stone ? "stone" : "plaster") : "timber",
           muntins: style !== "modern", lintels: stone, plinth: !stone };
}

// The whole house: {parts: {material: {positions, normals, uvs}}, trees: [...], box: [[min], [max]]}.
// ``env`` is the "environment" of the server (path, trees, pad); ``options.ground`` false = no
// ground, ``options.roof`` false = no roof (the rooms seen from above). ``options.level``: one
// floor (the floor selector of the view): the floors above it are not built, the ones below are
// "ghost" (one see-through material, no details), and there is no roof. ``options.pieces``: the
// furniture (the "interior" pieces of the server, furniture.js), drawn on the floors that are
// neither above nor ghost; ``options.cut``: the cutaway, the walls cut at that height over their
// floor and nothing above ``options.top`` (a level).
export function buildHouse(house, env = null, options = {}) {
  const P = new Parts();
  const L = look(house);
  const only = options.level ?? null;
  const shownTop = options.top ?? Infinity;
  const above = (level) => (only !== null && level > only) || level > shownTop;
  const ghost = (level) => only !== null && level < only;
  P.cut = options.cut ?? null;
  const walls = allWalls(house).filter((w) => !above(w.level));
  for (const w of walls) {
    const f = house.floors.find((fl) => fl.level === w.level);
    w.u = [(w.end[0] - w.start[0]) / w.length, (w.end[1] - w.start[1]) / w.length];
    // v grows outwards (an interior wall: north for H, east for V, its left when angled)
    w.nrm = w.exterior ? outward(w, f) : w.orient === "H" ? [0, 1] : w.orient === "V" ? [1, 0] : [-w.u[1], w.u[0]];
  }
  // floors: one slab per room, the ground floor a little over the ground
  for (const f of floors(house)) {
    if (above(f.level)) continue;
    const z = baseZ(house, f.level);
    const holes = S.holes(house, f.level);  // the openings of the stairs coming up
    for (const r of f.rooms) {
      const mat = ghost(f.level) ? "ghost" : "floor";
      if (holes[r.name]) {
        const corners = r.points || [[r.x, r.y], [r.x + r.width, r.y], [r.x + r.width, r.y + r.depth], [r.x, r.y + r.depth]];
        P.holedSlab(mat, corners, holes[r.name], z - (f.level ? 0.2 : 0.25), z + 0.02);
        continue;
      }
      if (r.points) { P.prism(mat, r.points, z - (f.level ? 0.2 : 0.25), z + 0.02); continue; }  // a polygon room
      const [x0, y0, x1, y1] = bounds(r);
      P.box(mat, [x0, y0, z - (f.level ? 0.2 : 0.25)], [x1, y1, z + 0.02]);
    }
  }
  // walls, with the holes of their openings
  for (const w of walls) {
    const f = house.floors.find((fl) => fl.level === w.level);
    const t = w.thickness, h = t / 2, z0 = w.base, z1 = w.base + w.height;
    if (ghost(w.level)) { P.wallBox("ghost", w, -h, w.length + h, -h, h, z0, z1); continue; }
    const mat = w.exterior ? L.wall : "plaster";
    const ops = openings(f).filter((op) => op.wall === w.id)
      .map((op) => ({ op, s: span(op, w.length) })).sort((a, b) => a.s[0] - b.s[0]);
    // a stone base course outside the ground floor walls, not across the doors
    const plinth = w.exterior && w.level === 0 && L.plinth
      ? (p, q) => P.wallBox("plinth", w, p, q, h - 0.04, h + 0.03, -0.05, 0.32) : () => {};
    let u = -h;  // the ends overlap the walls they meet: closed corners
    for (const { op, s } of ops) {
      const [a, b] = [Math.max(0, s[0]), Math.min(w.length, s[1])];
      P.wallBox(mat, w, u, a, -h, h, z0, z1);
      plinth(u === -h ? -h - 0.03 : u, a);
      if (op.sill > 0.001) { P.wallBox(mat, w, a, b, -h, h, z0, z0 + op.sill); plinth(a, b); }
      P.wallBox(mat, w, a, b, -h, h, z0 + op.sill + op.height, z1);
      opening(P, L, w, op, a, b, z0);
      u = b;
    }
    P.wallBox(mat, w, u, w.length + h, -h, h, z0, z1);
    plinth(u === -h ? -h - 0.03 : u, w.length + h + 0.03);
  }
  P.cut = null;
  for (const p of options.pieces || []) {
    if (above(p.level) || ghost(p.level)) continue;
    for (const [m, a, b, plan] of worldBoxes(p, L.style)) {  // in the style of the house
      if (plan) P.slab("f_" + m, plan.map(([x, y]) => [x, y, a[2]]), plan.map(([x, y]) => [x, y, b[2]]));  // turned (an angled wall)
      else P.box("f_" + m, a, b);
    }
  }
  // the stairs (stairs.js, in the style of the house): the ones of a floor below the one shown are
  // ghost (seen through the opening)
  for (const pl of S.placed(house)) {
    const lv = pl.stair.from_level;
    if (above(lv)) continue;
    for (const [m, bottom, topP] of S.worldPieces(pl, L.style)) {
      const n = bottom.length;
      P.solid(ghost(lv) ? "ghost" : "f_" + m, [bottom, topP, ...bottom.map((_, i) => [bottom[i], bottom[(i + 1) % n], topP[(i + 1) % n], topP[i]])]);
    }
  }
  // the terraces and balconies (terrace.js, in the style of the house)
  for (const pl of T.placed(house)) {
    const lv = pl.terrace.level || 0;
    if (above(lv)) continue;
    for (const [m, bottom, topP] of T.pieces(house, pl, L.style)) {
      const n = bottom.length;
      P.solid(ghost(lv) ? "ghost" : "f_" + m, [bottom, topP, ...bottom.map((_, i) => [bottom[i], bottom[(i + 1) % n], topP[(i + 1) % n], topP[i]])]);
    }
  }
  // the roof: the faces the server sends (blender/model/roofs.py: any plan, gable / hip / flat),
  // or the gable roof of always over a rectangle
  const faces = env && env.roof && !env.roof.legacy ? scaledRoof(env.roof, house, options.pitch) : null;
  if (house.floors.length && options.roof !== false && only === null && options.cut == null && shownTop === Infinity) {
    if (faces) roofFaces(P, L, house, faces); else roofOf(P, L, house);  // off: see inside
  }
  if (options.ground !== false) ground(P, house, env);
  const rf = house.floors.length ? roof(house) : null;
  let top = rf ? rf.eave + rf.rise + rf.thickness : totalHeight(house);
  if (faces) top = Math.max(...faces.faces.flatMap((f) => f.points.map((p) => p[2]))) + house.roof.thickness;
  return { parts: P.arrays(), trees: (env && env.trees) || [], walls, roof: faces,
           box: rf ? [[rf.x0, rf.y0, 0], [rf.x1, rf.y1, top]] : [[0, 0, 0], [house.house.width, house.house.depth, top]] };
}

// A door or a window in the hole [a, b] of a wall: frame, glass, muntins, sill, lintel; a door leaf.
function opening(P, L, w, op, a, b, base) {
  const h = w.thickness / 2, z0 = base + op.sill, z1 = z0 + op.height;
  const fw = 0.07;  // frame width
  const out = w.exterior ? h - 0.06 : 0.04;  // where the frame stands across the wall
  const v0 = out - 0.09, v1 = out;
  if (op.type === "window") {
    P.wallBox("frame", w, a, a + fw, v0, v1, z0, z1);
    P.wallBox("frame", w, b - fw, b, v0, v1, z0, z1);
    P.wallBox("frame", w, a, b, v0, v1, z0, z0 + fw);
    P.wallBox("frame", w, a, b, v0, v1, z1 - fw, z1);
    P.wallBox("glass", w, a + fw, b - fw, v0 + 0.035, v0 + 0.05, z0 + fw, z1 - fw);
    if (L.muntins) {
      const m = (a + b) / 2, zm = (z0 + z1) / 2;
      P.wallBox("frame", w, m - 0.022, m + 0.022, v0 + 0.02, v1 - 0.02, z0 + fw, z1 - fw);
      P.wallBox("frame", w, a + fw, b - fw, v0 + 0.02, v1 - 0.02, zm - 0.022, zm + 0.022);
    }
    if (w.exterior) P.wallBox(L.lintels ? "stone" : "trim", w, a - 0.06, b + 0.06, h - 0.02, h + 0.07, z0 - 0.06, z0);
  } else {
    P.wallBox("frame", w, a, a + fw, v0, v1, z0, z1);
    P.wallBox("frame", w, b - fw, b, v0, v1, z0, z1);
    P.wallBox("frame", w, a, b, v0, v1, z1 - fw, z1);
    P.wallBox("door", w, a + fw, b - fw, v0 + 0.02, v0 + 0.07, z0 + 0.01, z1 - fw);
    if (w.exterior) P.wallBox("plinth", w, a - 0.05, b + 0.05, h - 0.02, h + 0.35, base - 0.12, base + 0.02);  // the step
  }
  if (w.exterior && L.lintels) P.wallBox("stone", w, a - 0.12, b + 0.12, h - 0.03, h + 0.02, z1, z1 + 0.16);
}

// The gable roof over the footprint (blender/model/house.py Roof): two slabs from the ridge to
// the eaves (the overhang hangs below the wall top), the ridge, and the gables.
function roofOf(P, L, house) {
  const r = roof(house);
  const ov = r.overhang, th = r.thickness;
  // in the frame (a along the ridge, c across it): a point -> model coordinates
  const X = r.axis === "x" ? (a, c, z) => [a, c, z] : (a, c, z) => [c, a, z];
  const [a0, a1] = r.axis === "x" ? [r.x0 - ov, r.x1 + ov] : [r.y0 - ov, r.y1 + ov];
  const [c0, c1] = r.axis === "x" ? [r.y0, r.y1] : [r.x0, r.x1];
  const cm = (c0 + c1) / 2, zr = r.eave + r.rise;
  const sin = Math.sin((r.pitch * Math.PI) / 180), cos = Math.cos((r.pitch * Math.PI) / 180);
  for (const s of [-1, 1]) {
    const ce = s < 0 ? c0 - ov : c1 + ov, ze = r.eave - r.drop;
    // the top of the slab: ``th`` over the bottom, square to it at the eave; both slabs share
    // the point above the ridge, so they close there
    const bottom = [X(a0, cm, zr), X(a1, cm, zr), X(a1, ce, ze), X(a0, ce, ze)];
    const top = [X(a0, cm, zr + th / cos), X(a1, cm, zr + th / cos),
                 X(a1, ce + s * sin * th, ze + cos * th), X(a0, ce + s * sin * th, ze + cos * th)];
    // the rows of tiles run along the ridge: u along it, v down the slope
    P.slab("roof", bottom, top, (q) => r.axis === "x" ? [q[0], Math.abs(q[1] - cm) / cos] : [q[1], Math.abs(q[0] - cm) / cos]);
  }
  // ridge cap
  const rw = 0.16, rz = zr + th / cos;
  P.solid("ridge", [
    [X(a0 - 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm, rz + 0.09), X(a0 - 0.02, cm, rz + 0.09)],
    [X(a0 - 0.02, cm + rw, rz - 0.05), X(a1 + 0.02, cm + rw, rz - 0.05), X(a1 + 0.02, cm, rz + 0.09), X(a0 - 0.02, cm, rz + 0.09)],
    [X(a0 - 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm + rw, rz - 0.05), X(a0 - 0.02, cm + rw, rz - 0.05)],
    [X(a0 - 0.02, cm - rw, rz - 0.05), X(a0 - 0.02, cm, rz + 0.09), X(a0 - 0.02, cm + rw, rz - 0.05)],
    [X(a1 + 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm, rz + 0.09), X(a1 + 0.02, cm + rw, rz - 0.05)],
  ]);
  // gables: a triangle on each end wall line, as thick as the walls
  const t = Math.max(...house.floors.map((f) => f.wall_thickness)) / 2;
  for (const a of r.axis === "x" ? [r.x0, r.x1] : [r.y0, r.y1]) {
    const tri = (d) => [X(a + d, c0 - t, r.eave), X(a + d, c1 + t, r.eave), X(a + d, cm, zr + 0.02)];
    const p = tri(-t), q = tri(t);
    P.solid(L.gable, [p, q, [p[0], p[1], q[1], q[0]], [p[1], p[2], q[2], q[1]], [p[2], p[0], q[0], q[2]]]);
  }
}

// The roof faces of the server, with the pitch of ``house`` (a pitch drag previews by scaling
// the heights over the wall top: z = eave + t * tan(pitch)).
export function scaledRoof(geo, house, pitch = null) {
  const from = house.roof.pitch, to = pitch ?? house.roof.pitch;
  const k = geo.type === "flat" ? 1 : Math.tan((to * Math.PI) / 180) / Math.tan(((geo.pitch ?? from) * Math.PI) / 180);
  const z = (p) => [p[0], p[1], geo.eave + (p[2] - geo.eave) * k];
  return { ...geo, faces: geo.faces.map((f) => ({ ...f, points: f.points.map(z) })), ridges: (geo.ridges || []).map(([a, b]) => [z(a), z(b)]) };
}

// Any roof from its faces: a deck slab per plane with the rows of tiles along its eave (the first
// edge of the face), a gable wall per gable face, a cap on every ridge, hip and valley.
function roofFaces(P, L, house, geo) {
  const th = house.roof.thickness;
  const t = Math.max(...house.floors.map((f) => f.wall_thickness)) / 2;
  for (const f of geo.faces) {
    const pts = f.points;
    const n = newell(pts);
    if (f.kind === "gable") {
      const off = (s) => pts.map(([x, y, z]) => [x + n[0] * t * s, y + n[1] * t * s, z]);
      const a = off(1), b = off(-1);
      P.solid(L.gable, [a, b, ...a.map((_, i) => [a[i], a[(i + 1) % a.length], b[(i + 1) % a.length], b[i]])]);
      continue;
    }
    const up = n[2] < 0 ? n.map((v) => -v) : n;
    const top = pts.map(([x, y, z]) => [x + up[0] * th, y + up[1] * th, z + up[2] * th]);
    const mat = f.kind === "flat" ? "plinth" : "roof";
    const p0 = pts[0], e = [pts[1][0] - p0[0], pts[1][1] - p0[1], pts[1][2] - p0[2]];
    const el = Math.hypot(...e) || 1, along = e.map((v) => v / el);
    const down = [up[1] * along[2] - up[2] * along[1], up[2] * along[0] - up[0] * along[2], up[0] * along[1] - up[1] * along[0]];
    const uv = (q) => { const d = [q[0] - p0[0], q[1] - p0[1], q[2] - p0[2]]; return [d[0] * along[0] + d[1] * along[1] + d[2] * along[2], Math.abs(d[0] * down[0] + d[1] * down[1] + d[2] * down[2])]; };
    const ccwUp = newell(top)[2] >= 0;
    P.face(mat, ccwUp ? top : [...top].reverse(), uv);
    P.face(mat === "roof" ? "timber" : mat, ccwUp ? [...pts].reverse() : pts);
    for (let i = 0; i < pts.length; i++) {
      const j = (i + 1) % pts.length;
      P.poly(mat === "roof" ? "timber" : mat, [pts[i], pts[j], top[j], top[i]], centroid(pts.concat(top)));
    }
  }
  const pitch = (house.roof.pitch * Math.PI) / 180;
  const lift = th / Math.max(0.2, Math.cos(pitch));
  for (const [a, b] of geo.ridges || []) {
    const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2], len = Math.hypot(dx, dy, dz);
    if (len < 0.05) continue;
    const hl = Math.hypot(dx, dy) || 1, sx = -dy / hl * 0.16, sy = dx / hl * 0.16;
    const sec = (p) => [[p[0] - sx, p[1] - sy, p[2] + lift - 0.05], [p[0], p[1], p[2] + lift + 0.09], [p[0] + sx, p[1] + sy, p[2] + lift - 0.05]];
    const A = sec(a), B = sec(b);
    P.solid("ridge", [A, B, [A[0], A[1], B[1], B[0]], [A[1], A[2], B[2], B[1]], [A[2], A[0], B[0], B[2]]]);
  }
}

// The ground: a disc of grass, the flat pad around the house, the path of stepping stones.
function ground(P, house, env) {
  const rf = house.floors.length ? roof(house) : { x0: 0, y0: 0, x1: house.house.width, y1: house.house.depth };
  const { x0, y0, x1, y1 } = rf;
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const radius = 220;  // past the fog: no edge in sight
  const disc = [];
  for (let i = 0; i < 64; i++) {
    const a = (i / 64) * Math.PI * 2;
    disc.push([cx + Math.cos(a) * radius, cy + Math.sin(a) * radius, -0.01]);
  }
  P.poly("ground", disc, [cx, cy, -10]);
  const pad = (env && env.pad) || [x0 - 1.2, y0 - 1.2, x1 + 1.2, y1 + 1.2];
  P.box("pad", [pad[0], pad[1], -0.06], [pad[2], pad[3], 0.0]);
  // a site of many buildings (docs/MULTI_BUILDING.md): the pads of the others, turned, and a
  // path from each front door, in the active building's coordinates
  for (const o of (env && env.pads) || []) P.rotatedBox("pad", o.x, o.y, o.width, o.depth, -0.06, 0.0, o.rotation);
  let n = 0;
  for (const path of [(env && env.path) || [], ...((env && env.paths) || [])]) n = pathStones(P, path, n);
}

function pathStones(P, path, n) {
  for (let i = 0; i + 1 < path.length; i++) {
    const [ax, ay] = path[i], [bx, by] = path[i + 1];
    const len = Math.hypot(bx - ax, by - ay), ang = Math.atan2(by - ay, bx - ax);
    const nx = -Math.sin(ang), ny = Math.cos(ang);
    // an earth strip under the stones
    P.poly("path", [[ax - nx * 0.62, ay - ny * 0.62, 0.004], [bx - nx * 0.62, by - ny * 0.62, 0.004],
                    [bx + nx * 0.62, by + ny * 0.62, 0.004], [ax + nx * 0.62, ay + ny * 0.62, 0.004]], [ax, ay, -10]);
    for (let d = 0.4; d < len; d += 0.85) {
      const j = hash(n++, 3), k = hash(n, 7);
      const px = ax + Math.cos(ang) * d + nx * (j - 0.5) * 0.3, py = ay + Math.sin(ang) * d + ny * (j - 0.5) * 0.3;
      P.rotatedBox("pathstone", px, py, 0.62 + k * 0.2, 0.46 + j * 0.16, -0.02, 0.035, ang + (k - 0.5) * 0.5);
    }
  }
  return n;
}

// Wireframe-free helpers for the overlays of the view: the 12 edges of a box (model coordinates).
export function boxEdges(min, max) {
  const [x0, y0, z0] = min, [x1, y1, z1] = max;
  const c = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]];
  const e = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
  return e.flatMap(([a, b]) => [c[a], c[b]]).flatMap(([x, y, z]) => [x, z, -y]);
}
