// Terraces and balconies in the 3D view: a copy of blender/model/terrace.py (place, pieces) in
// plain JavaScript, the same numbers (web/tests/fixtures/terraces.json is made by Python).
// A piece is [material key, bottom polygon, top polygon] in model coordinates (x east, y north,
// z up), in the furniture materials of the house's style (furniture.js MATERIALS).

import * as F from "./furniture.js";
import { deriveWalls, outward, span as opSpan } from "./model.js";

export const SIDES = ["south", "east", "north", "west"];
export const DECK = [4.0, 2.5];
export const BALCONY = [3.0, 1.4];
const LIFT = 0.02, DECK_THICK = 0.15, SLAB = 0.18;
const RAIL = 0.9, RAIL_HIGH = 1.1, POST = 0.07, POST_STEP = 1.6;
const COVER_POST = 0.12, COVER_STEP = 3.2, BEAM = [0.08, 0.2], RAFTER = [0.05, 0.14], RAFTER_STEP = 0.6;
const ROOF_SLOPE = 10.0, ROOF_THICK = 0.08;
const GROUND = -0.05, RAIL_FROM = 0.55;
export const STEP_RISER = 0.17;
const STEP_TREAD = 0.30, STEP_RULE = 0.63, STEP_WIDTH = 1.2;
const OUT = { south: [0, -1], north: [0, 1], east: [1, 0], west: [-1, 0] };
export const LOOK = {
  cottage: { deck: "wood", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
  medieval: { deck: "top", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
  modern: { deck: "top", rail: "metal", glass: "glass", post: "metal", cover: "metal" },
  fantasy: { deck: "wood", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
  scandinavian: { deck: "wood", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
};

const r5 = (v) => Math.round(v * 1e5) / 1e5;
const ORDER = { south: 0, east: 1, north: 2, west: 3 };
export const adjacent = (a, b) => a in ORDER && b in ORDER && Math.abs(ORDER[a] - ORDER[b]) % 2 === 1;

// The box of a floor's rooms (a polygon room: its corners).
export function floorBounds(floor) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const r of floor.rooms) {
    const pts = r.points || [[r.x, r.y], [r.x + r.width, r.y + r.depth]];
    for (const [x, y] of pts) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  }
  return [x0, y0, x1, y1];
}

const baseZ = (house, level) => house.floors.filter((f) => f.level < level).reduce((s, f) => s + f.height, 0);
export const hasRailing = (t) => {
  if (t.railing !== undefined && t.railing !== null) return !!t.railing;
  return (t.level || 0) > 0 || (t.height !== undefined && t.height !== null && t.height > RAIL_FROM);
};
export const sidesOf = (t) => [t.side || "south", ...(t.wrap || []).map((w) => (typeof w === "string" ? w : w.side))];

function facade([x0, y0, x1, y1], side) {
  if (side === "south" || side === "north") return ["y", side === "south" ? y0 : y1, [x0, x1]];
  return ["x", side === "east" ? x1 : x0, [y0, y1]];
}
const cornerU = ([x0, y0, x1, y1], other) => ({ east: x1, west: x0, south: y0, north: y1 })[other];

// A leg: one straight part along one facade (terrace.Leg): its quad counter-clockwise.
function makeLeg(side, line, axis, [u0, u1], ends, depth) {
  const out = OUT[side];
  const leg = { side, axis, line: r5(line), out, span: [r5(u0), r5(u1)], ends };
  leg.xy = (u, off) => (axis === "y" ? [u, leg.line + out[1] * off] : [leg.line + out[0] * off, u]);
  leg.u = (x, y) => (axis === "y" ? x : y);
  if (!ends[0] && !ends[1]) {
    const a = leg.xy(u0, 0), b = leg.xy(u1, depth);
    const [x0, x1] = [Math.min(a[0], b[0]), Math.max(a[0], b[0])], [y0, y1] = [Math.min(a[1], b[1]), Math.max(a[1], b[1])];
    leg.quad = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  } else {
    const pts = [leg.xy(u0, 0), leg.xy(u1, 0), leg.xy(u1 + (ends[1] ? depth : 0), depth), leg.xy(u0 - (ends[0] ? depth : 0), depth)];
    let area = 0;
    for (let i = 0; i < 4; i++) area += pts[i][0] * pts[(i + 1) % 4][1] - pts[(i + 1) % 4][0] * pts[i][1];
    leg.quad = area > 0 ? pts : pts.reverse();
  }
  leg.quad = leg.quad.map(([x, y]) => [r5(x), r5(y)]);
  const xs = leg.quad.map((q) => q[0]), ys = leg.quad.map((q) => q[1]);
  leg.rect = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  leg.length = leg.span[1] - leg.span[0];
  return leg;
}

// terrace.legs_of
export function legsOf(bounds, t) {
  const level = t.level || 0, sides = sidesOf(t);
  const dw = level ? BALCONY[0] : DECK[0];
  const widths = [t.width, ...(t.wrap || []).map((w) => (typeof w === "string" || w.width == null ? dw : w.width))];
  const pos = t.position === undefined ? 0.5 : t.position;
  return sides.map((side, i) => {
    const [axis, line, [lo, hi]] = facade(bounds, side);
    const prev = i > 0 ? sides[i - 1] : null, next = i + 1 < sides.length ? sides[i + 1] : null, w = widths[i];
    let span, ends;
    if (prev && next) { span = [lo, hi]; ends = [true, true]; }
    else if (prev || next) {
      const c = cornerU(bounds, prev || next);
      if (Math.abs(c - lo) < Math.abs(c - hi)) { span = [lo, Math.min(hi, lo + w)]; ends = [true, false]; }
      else { span = [Math.max(lo, hi - w), hi]; ends = [false, true]; }
    } else { const c = lo + pos * (hi - lo); span = [c - w / 2, c + w / 2]; ends = [false, false]; }
    return makeLeg(side, line, axis, span, ends, t.depth);
  });
}

// terrace.place: its box, its legs, the facade line of the first, the top of its deck, its steps
// (null: no such floor).
export function place(house, t) {
  const level = t.level || 0, f = house.floors.find((x) => x.level === level);
  if (!f || !f.rooms.length) return null;
  const legs = legsOf(floorBounds(f), t), first = legs[0];
  const rect = [Math.min(...legs.map((g) => g.rect[0])), Math.min(...legs.map((g) => g.rect[1])),
                Math.max(...legs.map((g) => g.rect[2])), Math.max(...legs.map((g) => g.rect[3]))];
  const top = t.height === undefined || t.height === null || level ? baseZ(house, level) + LIFT : t.height;
  const p = { terrace: t, rect: rect.map(r5), axis: first.axis, line: first.line, out: OUT[t.side || "south"], top: r5(top),
              drop: r5(Math.max(top, 0)), span: first.span, legs, steps: null };
  p.steps = stepsOf(house, p);
  return p;
}

export function placed(house) {
  return (house.terraces || []).map((t) => place(house, t)).filter(Boolean);
}

// terrace.facade_walls of a leg: [wall, lo, hi]
function facadeWalls(house, p, leg) {
  const level = p.terrace.level || 0, f = house.floors.find((x) => x.level === level);
  const out = [];
  for (const w of deriveWalls(f, baseZ(house, level))) {
    if (!w.exterior) continue;
    const [[ax, ay], [bx, by]] = [w.start, w.end];
    let lo, hi;
    if (leg.axis === "y" && Math.abs(ay - by) < 1e-6 && Math.abs(ay - leg.line) < 1e-4) [lo, hi] = [Math.min(ax, bx), Math.max(ax, bx)];
    else if (leg.axis === "x" && Math.abs(ax - bx) < 1e-6 && Math.abs(ax - leg.line) < 1e-4) [lo, hi] = [Math.min(ay, by), Math.max(ay, by)];
    else continue;
    const [nx, ny] = outward(w, f);
    if (nx * leg.out[0] + ny * leg.out[1] <= 0.5) continue;
    out.push([w, lo, hi]);
  }
  return out;
}

// terrace.doors_onto (legs: [index, leg] pairs)
export function doorsOnto(house, p) {
  const level = p.terrace.level || 0, f = house.floors.find((x) => x.level === level), out = [];
  for (const g of p.legs) {
    const walls = new Map(facadeWalls(house, p, g).map(([w]) => [w.id, w]));
    f.doors.forEach((d, i) => {
      if (!walls.has(d.wall) || out.some(([j]) => j === i)) return;
      const w = walls.get(d.wall), [a, b] = opSpan(d, w.length);
      const along = g.axis === "y" ? [w.start[0], w.end[0]] : [w.start[1], w.end[1]];
      const u0 = along[0] + (along[1] - along[0]) * a / w.length, u1 = along[0] + (along[1] - along[0]) * b / w.length;
      if (Math.min(u0, u1) >= g.span[0] - 1e-6 && Math.max(u0, u1) <= g.span[1] + 1e-6) out.push([i, g]);
    });
  }
  return out.sort((a, b) => a[0] - b[0]);
}

export const risers = (top) => Math.max(1, Math.ceil(Math.max(top, 0) / STEP_RISER - 1e-9));

// terrace.open_edges: [leg, a, b, facing], counter-clockwise
export function openEdges(p) {
  const out = [];
  for (const g of p.legs) {
    const q = g.quad, off = (c) => Math.abs((g.axis === "x" ? c[0] : c[1]) - g.line);
    for (let i = 0; i < 4; i++) {
      const a = q[i], b = q[(i + 1) % 4], oa = off(a), ob = off(b);
      if (oa < 1e-6 && ob < 1e-6) continue;
      if ((oa < 1e-6 || ob < 1e-6) && Math.abs(g.u(...a) - g.u(...b)) > 1e-6) continue;
      const nx = b[1] - a[1], ny = -(b[0] - a[0]);
      const facing = Math.abs(nx) > Math.abs(ny) ? (nx > 0 ? "east" : "west") : (ny > 0 ? "north" : "south");
      out.push([g, a, b, facing]);
    }
  }
  return out;
}

function frontDoor(house) {
  if (!house.floors.length) return null;
  const ground = house.floors.reduce((a, b) => (b.level < a.level ? b : a));
  const walls = new Map(deriveWalls(ground, 0).map((w) => [w.id, w]));
  for (let i = 0; i < ground.doors.length; i++) {
    const w = walls.get(ground.doors[i].wall);
    if (w && w.exterior) return [i, w, ground];
  }
  return null;
}

// terrace._steps_of
function stepsOf(house, p) {
  const t = p.terrace, level = t.level || 0, n = risers(p.top), want = t.steps || "auto";
  if (level || want === "none" || n < 2) return null;
  const len = (e) => Math.hypot(e[2][0] - e[1][0], e[2][1] - e[1][1]);
  let edges = openEdges(p).filter((e) => len(e) >= 0.8 - 1e-9);
  if (SIDES.includes(want)) edges = edges.filter((e) => e[3] === want);
  if (!edges.length) return null;
  let target = null, door = false;
  const fd = frontDoor(house);
  if (fd && Math.min(...house.floors.map((f) => f.level)) === level) {
    const [i, w, ground] = fd, [a, b] = opSpan(ground.doors[i], w.length), u = (a + b) / 2 / w.length;
    const dp = [w.start[0] + (w.end[0] - w.start[0]) * u, w.start[1] + (w.end[1] - w.start[1]) * u];
    const onto = new Map(doorsOnto(house, p));
    if (onto.has(i)) {
      const g = onto.get(i), mine = edges.filter((e) => e[0] === g && e[3] === g.side);
      if (mine.length) { edges = mine; target = dp; door = true; }
    }
    if (!target && want === "auto" && !(house.terrain && house.terrain.path === false)) {
      const dist = (e) => {
        const [[ax, ay], [bx, by]] = [e[1], e[2]], L = len(e);
        const s = Math.max(0, Math.min(L, ((dp[0] - ax) * (bx - ax) + (dp[1] - ay) * (by - ay)) / L));
        return Math.hypot(ax + (bx - ax) * s / L - dp[0], ay + (by - ay) * s / L - dp[1]);
      };
      const best = Math.min(...edges.map(dist));
      edges = edges.filter((e) => dist(e) <= best + 1e-6);
      target = dp;
    }
  }
  let e = edges[0];
  for (const x of edges) if (len(x) > len(e)) e = x;
  const [, a, b, facing] = e, L = len(e), ux = (b[0] - a[0]) / L, uy = (b[1] - a[1]) / L;
  const width = Math.min(STEP_WIDTH, L - 0.1), half = width / 2;
  let s = target ? (target[0] - a[0]) * ux + (target[1] - a[1]) * uy : L / 2;
  s = L - 0.1 >= width ? Math.min(Math.max(s, half + 0.05), L - half - 0.05) : L / 2;
  const riser = p.top / n, tread = Math.max(STEP_TREAD, STEP_RULE - 2 * riser), out = OUT[facing];
  const at = [a[0] + ux * s, a[1] + uy * s], run = (n - 1) * tread;
  return { side: facing, at: at.map(r5), out, along: [Math.round(ux), Math.round(uy)], width: r5(width), risers: n,
           riser: r5(riser), tread: r5(tread), foot: [at[0] + out[0] * run, at[1] + out[1] * run].map(r5), door };
}

function box(mat, x0, y0, x1, y1, z0, z1) {
  const quad = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  return [mat, quad.map(([x, y]) => [r5(x), r5(y), r5(z0)]), quad.map(([x, y]) => [r5(x), r5(y), r5(z1)])];
}

function prism(mat, poly, z0, z1) {
  const z = (v, i) => (Array.isArray(v) ? v[i] : v);
  return [mat, poly.map(([x, y], i) => [r5(x), r5(y), r5(z(z0, i))]), poly.map(([x, y], i) => [r5(x), r5(y), r5(z(z1, i))])];
}

function steps(a, b, step) {
  const n = Math.max(1, Math.ceil((b - a) / step - 1e-9));
  return Array.from({ length: n + 1 }, (_, i) => a + (b - a) * i / n);
}

function railRun(out, m, look, [ax, ay], [bx, by], top, h) {
  const q = POST / 2, length = Math.hypot(bx - ax, by - ay), ux = (bx - ax) / length, uy = (by - ay) / length;
  const nx = -uy, ny = ux, sx = ax + nx * q, sy = ay + ny * q, ex = bx + nx * q, ey = by + ny * q;
  for (const s of steps(0, length, POST_STEP)) {
    const cx = sx + ux * s, cy = sy + uy * s;
    out.push(box(m("post"), cx - q, cy - q, cx + q, cy + q, top, top + h));
  }
  const [lx, hx] = [Math.min(sx, ex), Math.max(sx, ex)], [ly, hy] = [Math.min(sy, ey), Math.max(sy, ey)], rail = 0.025;
  for (const z of look.glass ? [h - 0.05] : [h - 0.05, h * 0.5, 0.1]) out.push(box(m("rail"), lx - rail, ly - rail, hx + rail, hy + rail, top + z, top + z + 0.05));
  if (look.glass) out.push(box(m("glass"), lx - 0.01, ly - 0.01, hx + 0.01, hy + 0.01, top + 0.1, top + h - 0.08));
}

function onEdge(st, [ax, ay], [bx, by]) {
  const L = Math.hypot(bx - ax, by - ay);
  const cross = ((bx - ax) * (st.at[1] - ay) - (by - ay) * (st.at[0] - ax)) / L;
  const s = ((st.at[0] - ax) * (bx - ax) + (st.at[1] - ay) * (by - ay)) / L;
  return Math.abs(cross) < 1e-4 && s >= -1e-6 && s <= L + 1e-6;
}

// terrace.pieces: deck / slab (a leg each, mitred at a corner), railing, cover, steps.
export function pieces(house, p, style = "cottage") {
  style = F.styleOf(style);
  const look = LOOK[style], m = (part) => F.material(look[part], style);
  const t = p.terrace, level = t.level || 0, top = p.top;
  const thick = level === 0 ? DECK_THICK : SLAB, bottom = level ? top - thick : Math.min(top - thick, GROUND);
  const out = [];
  for (const g of p.legs) {
    if (!g.ends[0] && !g.ends[1]) { const [x0, y0, x1, y1] = g.rect; out.push(box(m("deck"), x0, y0, x1, y1, bottom, top)); }
    else out.push(prism(m("deck"), g.quad, bottom, top));
  }
  const st = p.steps;
  if (hasRailing(t)) {
    const h = p.drop > 6.0 ? RAIL_HIGH : RAIL;
    for (const [, a, b, facing] of openEdges(p)) {
      let runs = [[a, b]];
      if (st && facing === st.side && onEdge(st, a, b)) {
        const L = Math.hypot(b[0] - a[0], b[1] - a[1]), dx = (b[0] - a[0]) / L, dy = (b[1] - a[1]) / L;
        const s = (st.at[0] - a[0]) * dx + (st.at[1] - a[1]) * dy, s0 = s - st.width / 2, s1 = s + st.width / 2;
        runs = [[a, [a[0] + dx * s0, a[1] + dy * s0]], [[a[0] + dx * s1, a[1] + dy * s1], b]]
          .filter(([c, d]) => Math.hypot(d[0] - c[0], d[1] - c[1]) > 0.1);
      }
      for (const [c, d] of runs) railRun(out, m, look, c, d, top, h);
    }
  }
  if ((t.cover || "none") !== "none") cover(out, house, p, m);
  if (st) {
    const [ox, oy] = st.out, [ax, ay] = st.along;
    for (let k = 1; k < st.risers; k++) {
      const z = top - k * st.riser;
      const c0 = [st.at[0] + ox * (k - 1) * st.tread, st.at[1] + oy * (k - 1) * st.tread];
      const c1 = [st.at[0] + ox * k * st.tread, st.at[1] + oy * k * st.tread];
      const pts = [c0, c1].flatMap((c) => [-st.width / 2, st.width / 2].map((w) => [c[0] + ax * w, c[1] + ay * w]));
      const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
      out.push(box(m("deck"), Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys), GROUND, z));
    }
  }
  return out;
}

function cover(out, house, p, m) {
  const t = p.terrace, level = t.level || 0, top = p.top, f = house.floors.find((x) => x.level === level);
  const zTop = baseZ(house, level) + f.height - 0.12, q = COVER_POST / 2, depth = t.depth;
  const drop = t.cover === "roof" ? Math.tan(ROOF_SLOPE * Math.PI / 180) * depth : 0;
  const zPost = zTop - drop - BEAM[1], posts = [];
  for (const g of p.legs) {
    const q4 = g.quad, off = (c) => Math.abs((g.axis === "x" ? c[0] : c[1]) - g.line);
    let outer = null;
    for (let i = 0; i < 4; i++) {
      const a = q4[i], b = q4[(i + 1) % 4];
      if (Math.abs(off(a) - depth) < 1e-4 && Math.abs(off(b) - depth) < 1e-4) outer = [a, b];
    }
    const [[ax, ay], [bx, by]] = outer;
    const length = Math.hypot(bx - ax, by - ay), ux = (bx - ax) / length, uy = (by - ay) / length, nx = -uy, ny = ux;
    for (const s of steps(q, length - q, COVER_STEP)) {
      const cx = ax + ux * s + nx * q, cy = ay + uy * s + ny * q;
      if (posts.some(([px, py]) => Math.hypot(cx - px, cy - py) < COVER_POST)) continue;
      posts.push([cx, cy]);
      out.push(box(m("post"), cx - q, cy - q, cx + q, cy + q, top, zPost));
    }
    const bq = BEAM[0] / 2, cx0 = ax + nx * q, cy0 = ay + ny * q, cx1 = bx + nx * q, cy1 = by + ny * q;
    out.push(box(m("cover"), Math.min(cx0, cx1) - bq, Math.min(cy0, cy1) - bq, Math.max(cx0, cx1) + bq, Math.max(cy0, cy1) + bq, zPost, zPost + BEAM[1]));
    const zR = zPost + BEAM[1];
    if (t.cover === "pergola") {
      const rq = RAFTER[0] / 2, [x0, y0, x1, y1] = g.rect;
      for (const s of steps(rq, length - rq, RAFTER_STEP)) {
        const px = ax + ux * s, py = ay + uy * s;
        if (!g.ends[0] && !g.ends[1]) {
          if (g.axis === "y") out.push(box(m("cover"), px - rq, y0, px + rq, y1, zR, zR + RAFTER[1]));
          else out.push(box(m("cover"), x0, py - rq, x1, py + rq, zR, zR + RAFTER[1]));
          continue;
        }
        const u = g.u(px, py), beyond = Math.max(g.span[0] - u, u - g.span[1], 0);
        if (beyond >= depth - 1e-6) continue;
        const a2 = g.xy(u - rq, beyond), b2 = g.xy(u + rq, depth);
        out.push(box(m("cover"), Math.min(a2[0], b2[0]), Math.min(a2[1], b2[1]), Math.max(a2[0], b2[0]), Math.max(a2[1], b2[1]), zR, zR + RAFTER[1]));
      }
    } else {
      const zHi = zR + drop, zs = q4.map((c) => zHi - drop * off(c) / depth);
      out.push([m("cover"), q4.map(([x, y], i) => [r5(x), r5(y), r5(zs[i])]), q4.map(([x, y], i) => [r5(x), r5(y), r5(zs[i] + ROOF_THICK)])]);
    }
  }
  if (t.cover === "pergola") {
    for (let i = 0; i + 1 < p.legs.length; i++) {
      const g = p.legs[i], h = p.legs[i + 1];
      const a = g.axis === "y" ? [h.line, g.line] : [g.line, h.line];
      const b = [a[0] + (g.out[0] + h.out[0]) * depth, a[1] + (g.out[1] + h.out[1]) * depth];
      const L = Math.hypot(b[0] - a[0], b[1] - a[1]), nx = -(b[1] - a[1]) / L * BEAM[0] / 2, ny = (b[0] - a[0]) / L * BEAM[0] / 2;
      const quad = [[a[0] - nx, a[1] - ny], [b[0] - nx, b[1] - ny], [b[0] + nx, b[1] + ny], [a[0] + nx, a[1] + ny]];
      let area = 0;
      for (let k = 0; k < 4; k++) area += quad[k][0] * quad[(k + 1) % 4][1] - quad[(k + 1) % 4][0] * quad[k][1];
      out.push(prism(m("cover"), area > 0 ? quad : quad.reverse(), zPost, zPost + BEAM[1]));
    }
  }
}

// The tool: a click on an outside wall -> add_terrace on that facade, centred where clicked.
export function addTerrace(house, wall, u, outwardDir) {
  const level = wall.level || 0, f = house.floors.find((x) => x.level === level);
  if (!wall.exterior || !f) return { problem: "click an outside wall" };
  const side = outwardDir[1] < -0.5 ? "south" : outwardDir[1] > 0.5 ? "north" : outwardDir[0] > 0.5 ? "east" : outwardDir[0] < -0.5 ? "west" : null;
  if (!side) return { problem: "a terrace goes on a straight facade (north, south, east or west)" };
  const [x0, y0, x1, y1] = floorBounds(f);
  const t = Math.max(0, Math.min(1, u / wall.length));
  const px = wall.start[0] + (wall.end[0] - wall.start[0]) * t, py = wall.start[1] + (wall.end[1] - wall.start[1]) * t;
  const [lo, hi, at] = side === "south" || side === "north" ? [x0, x1, px] : [y0, y1, py];
  const length = hi - lo, width = Math.min(level ? BALCONY[0] : DECK[0], length);
  let position = (at - lo) / length;
  const half = width / 2 / length;
  position = Math.round(Math.min(Math.max(position, half), 1 - half) * 1e4) / 1e4;
  return { command: { action: "add_terrace", side, level, position, door: true } };
}
