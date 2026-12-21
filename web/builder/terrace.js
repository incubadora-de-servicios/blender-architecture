// Terraces and balconies in the 3D view: a copy of blender/model/terrace.py (place, pieces) in
// plain JavaScript, the same numbers (web/tests/fixtures/terraces.json is made by Python).
// A piece is [material key, bottom polygon, top polygon] in model coordinates (x east, y north,
// z up), in the furniture materials of the house's style (furniture.js MATERIALS).

import * as F from "./furniture.js";

export const SIDES = ["south", "east", "north", "west"];
export const DECK = [4.0, 2.5];
export const BALCONY = [3.0, 1.4];
const LIFT = 0.02, DECK_THICK = 0.15, SLAB = 0.18;
const RAIL = 0.9, RAIL_HIGH = 1.1, POST = 0.07, POST_STEP = 1.6;
const COVER_POST = 0.12, COVER_STEP = 3.2, BEAM = [0.08, 0.2], RAFTER = [0.05, 0.14], RAFTER_STEP = 0.6;
const ROOF_SLOPE = 10.0, ROOF_THICK = 0.08;
const OUT = { south: [0, -1], north: [0, 1], east: [1, 0], west: [-1, 0] };
export const LOOK = {
  cottage: { deck: "wood", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
  medieval: { deck: "top", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
  modern: { deck: "top", rail: "metal", glass: "glass", post: "metal", cover: "metal" },
  fantasy: { deck: "wood", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
  scandinavian: { deck: "wood", rail: "dark_wood", glass: null, post: "dark_wood", cover: "dark_wood" },
};

const r5 = (v) => Math.round(v * 1e5) / 1e5;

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
export const hasRailing = (t) => (t.railing === undefined || t.railing === null ? (t.level || 0) > 0 : !!t.railing);

// terrace.place: its rectangle, the facade line, the top of its deck (null: no such floor).
export function place(house, t) {
  const level = t.level || 0, f = house.floors.find((x) => x.level === level);
  if (!f || !f.rooms.length) return null;
  const [x0, y0, x1, y1] = floorBounds(f);
  const w = t.width, d = t.depth, pos = t.position === undefined ? 0.5 : t.position;
  let rect, axis, line, span;
  if (t.side === "south" || t.side === "north") {
    const c = x0 + pos * (x1 - x0);
    line = t.side === "south" ? y0 : y1;
    const [a, b] = t.side === "south" ? [line - d, line] : [line, line + d];
    rect = [c - w / 2, a, c + w / 2, b]; axis = "y"; span = [c - w / 2, c + w / 2];
  } else {
    const c = y0 + pos * (y1 - y0);
    line = t.side === "east" ? x1 : x0;
    const [a, b] = t.side === "east" ? [line, line + d] : [line - d, line];
    rect = [a, c - w / 2, b, c + w / 2]; axis = "x"; span = [c - w / 2, c + w / 2];
  }
  const base = baseZ(house, level), top = base + LIFT;
  return { terrace: t, rect: rect.map(r5), axis, line: r5(line), out: OUT[t.side], top: r5(top), drop: r5(Math.max(top, 0)), span: span.map(r5) };
}

export function placed(house) {
  return (house.terraces || []).map((t) => place(house, t)).filter(Boolean);
}

function box(mat, x0, y0, x1, y1, z0, z1) {
  const quad = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  return [mat, quad.map(([x, y]) => [r5(x), r5(y), r5(z0)]), quad.map(([x, y]) => [r5(x), r5(y), r5(z1)])];
}

function steps(a, b, step) {
  const n = Math.max(1, Math.ceil((b - a) / step - 1e-9));
  return Array.from({ length: n + 1 }, (_, i) => a + (b - a) * i / n);
}

// terrace.pieces: deck / slab, railing, cover.
export function pieces(house, p, style = "cottage") {
  style = F.styleOf(style);
  const look = LOOK[style], m = (part) => F.material(look[part], style);
  const t = p.terrace, level = t.level || 0, [x0, y0, x1, y1] = p.rect, top = p.top;
  const thick = level === 0 ? DECK_THICK : SLAB;
  const out = [box(m("deck"), x0, y0, x1, y1, top - thick, top)];
  const corners = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  const edges = corners.map((c, i) => [c, corners[(i + 1) % 4]]);
  const inner = { south: 2, north: 0, east: 3, west: 1 }[t.side];
  if (hasRailing(t)) {
    const h = p.drop > 6.0 ? RAIL_HIGH : RAIL, q = POST / 2;
    edges.forEach(([[ax, ay], [bx, by]], i) => {
      if (i === inner) return;
      const length = Math.hypot(bx - ax, by - ay), ux = (bx - ax) / length, uy = (by - ay) / length;
      const nx = -uy, ny = ux, sx = ax + nx * q, sy = ay + ny * q, ex = bx + nx * q, ey = by + ny * q;
      for (const s of steps(0, length, POST_STEP)) {
        const cx = sx + ux * s, cy = sy + uy * s;
        out.push(box(m("post"), cx - q, cy - q, cx + q, cy + q, top, top + h));
      }
      const [lx, hx] = [Math.min(sx, ex), Math.max(sx, ex)], [ly, hy] = [Math.min(sy, ey), Math.max(sy, ey)], rail = 0.025;
      for (const z of look.glass ? [h - 0.05] : [h - 0.05, h * 0.5, 0.1]) out.push(box(m("rail"), lx - rail, ly - rail, hx + rail, hy + rail, top + z, top + z + 0.05));
      if (look.glass) out.push(box(m("glass"), lx - 0.01, ly - 0.01, hx + 0.01, hy + 0.01, top + 0.1, top + h - 0.08));
    });
  }
  if ((t.cover || "none") !== "none") {
    const f = house.floors.find((x) => x.level === level);
    const zTop = baseZ(house, level) + f.height - 0.12, q = COVER_POST / 2;
    const [[ax, ay], [bx, by]] = edges[(inner + 2) % 4];
    const length = Math.hypot(bx - ax, by - ay), ux = (bx - ax) / length, uy = (by - ay) / length, nx = -uy, ny = ux;
    const drop = t.cover === "roof" ? Math.tan(ROOF_SLOPE * Math.PI / 180) * t.depth : 0;
    const zPost = zTop - drop - BEAM[1];
    for (const s of steps(q, length - q, COVER_STEP)) {
      const cx = ax + ux * s + nx * q, cy = ay + uy * s + ny * q;
      out.push(box(m("post"), cx - q, cy - q, cx + q, cy + q, top, zPost));
    }
    const bq = BEAM[0] / 2, cx0 = ax + nx * q, cy0 = ay + ny * q, cx1 = bx + nx * q, cy1 = by + ny * q;
    out.push(box(m("cover"), Math.min(cx0, cx1) - bq, Math.min(cy0, cy1) - bq, Math.max(cx0, cx1) + bq, Math.max(cy0, cy1) + bq, zPost, zPost + BEAM[1]));
    if (t.cover === "pergola") {
      const rq = RAFTER[0] / 2;
      for (const s of steps(rq, length - rq, RAFTER_STEP)) {
        const px = ax + ux * s, py = ay + uy * s;
        if (p.axis === "y") out.push(box(m("cover"), px - rq, y0, px + rq, y1, zPost + BEAM[1], zPost + BEAM[1] + RAFTER[1]));
        else out.push(box(m("cover"), x0, py - rq, x1, py + rq, zPost + BEAM[1], zPost + BEAM[1] + RAFTER[1]));
      }
    } else {
      const zHi = zPost + BEAM[1] + drop;
      const zs = corners.map((c) => zHi - drop * Math.abs((p.axis === "x" ? c[0] : c[1]) - p.line) / t.depth);
      out.push([m("cover"), corners.map(([x, y], i) => [r5(x), r5(y), r5(zs[i])]), corners.map(([x, y], i) => [r5(x), r5(y), r5(zs[i] + ROOF_THICK)])]);
    }
  }
  return out;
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
