// The stairs of the 3D view, in plain JavaScript (no three.js, no DOM): the same rules and geometry
// as blender/model/stairs.py (rules, plan, pieces, where a stair stands, its opening, the zones the
// furniture keeps clear of, the triangulation of a floor with holes). web/tests/fixtures/stairs.json,
// made by Python, keeps both equal.
//
// The house JSON says where every stair is (house.stairs: type, room, from_level, x, y, rotation,
// width); here the view draws them, cuts the openings in the floors above and, while one is dragged,
// says whether it fits (the server checks again on release).

import * as F from "./furniture.js";
import * as M from "./model.js";

export const TYPES = ["straight", "L", "U", "spiral"];
export const RISER_MAX = 0.19, TREAD_MIN = 0.25, STEP_RULE = 0.63, HEADROOM = 2.0;
export const SPIRAL_RISER_MAX = 0.22, SPIRAL_TREAD_MIN = 0.20, SPIRAL_DEPTH = 0.12;
export const COLUMN = 0.08, WELL = 0.10;
export const WIDTH = { straight: 0.9, L: 0.9, U: 0.9, spiral: 0.8 };
export const MIN_WIDTH = 0.6, MAX_WIDTH = 1.6, APPROACH = 0.8, SLAB = 0.12, LIFT = 0.02;
export const GUARD = 0.9, SPACING = 0.12, EDGE = 0.04, TREAD = 0.04, RISER = 0.02, STRINGER = 0.3;
export const DISC = 24, CLEAR = 0.03;
export const LOOK = {
  cottage: { tread: "wood", riser: "linen", stringer: "dark_wood", baluster: "linen", rail: "dark_wood", post: "dark_wood", column: "dark_wood" },
  medieval: { tread: "top", riser: null, stringer: null, baluster: "metal", rail: "dark_wood", post: "dark_wood", column: "top" },
  modern: { tread: "wood", riser: null, stringer: "dark_wood", baluster: "glass", rail: "metal", post: "metal", column: "metal" },
  fantasy: { tread: "wood", riser: "fabric", stringer: "dark_wood", baluster: "metal", rail: "dark_wood", post: "dark_wood", column: "dark_wood" },
};
export const NAMES = { straight: ["straight stair", "escalera recta"], L: ["L-shaped stair", "escalera en L"],
                       U: ["U-shaped stair", "escalera en U"], spiral: ["spiral stair", "escalera de caracol"] };

export const top = (s) => (s.to_level == null ? s.from_level + 1 : s.to_level);
export const clearWidth = (s) => (s.width != null ? s.width : WIDTH[s.type] || 0.9);

// -- the rules (stairs.rules) ---------------------------------------------------------------------------

export function rules(type, rise, width) {
  if (rise <= 0.3) throw new Error(`the floor is too low for a stair (${rise.toFixed(2)} m)`);
  if (type === "spiral") {
    const n = Math.ceil(rise / SPIRAL_RISER_MAX - 1e-9), r = rise / n, walk = COLUMN + width / 2;
    let going = Math.max(SPIRAL_TREAD_MIN, STEP_RULE - 2 * r), angle = going / walk;
    const most = (2 * Math.PI * r) / (HEADROOM + SPIRAL_DEPTH);
    if (angle > most) { angle = most; going = angle * walk; }
    if (going < SPIRAL_TREAD_MIN - 1e-9) throw new Error(`a spiral stair ${width.toFixed(2)} m wide has no headroom: make it wider`);
    return { type, rise, risers: n, riser: r, going, flights: [n], angle, walk, turn_rise: ((2 * Math.PI) / angle) * r };
  }
  const n = Math.ceil(rise / RISER_MAX - 1e-9), r = rise / n;
  const going = Math.round(Math.max(TREAD_MIN, STEP_RULE - 2 * r) * 1000) / 1000;
  if (type !== "straight" && n < 3) throw new Error("the floor is too low for a stair with a landing");
  return { type, rise, risers: n, riser: r, going, flights: type === "straight" ? [n] : [n - Math.floor(n / 2), Math.floor(n / 2)], angle: 0, walk: 0, turn_rise: 0 };
}

// -- the geometry in the stair's own frame (stairs.plan) -------------------------------------------------

const rect = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
export function area(pts) {
  let s = 0;
  for (let i = 0; i < pts.length; i++) { const p = pts[i], q = pts[(i + 1) % pts.length]; s += p[0] * q[1] - q[0] * p[1]; }
  return s / 2;
}
function clean(pts) {
  const out = [];
  for (const p of pts) if (!out.length || Math.abs(p[0] - out[out.length - 1][0]) > 1e-9 || Math.abs(p[1] - out[out.length - 1][1]) > 1e-9) out.push(p);
  if (out.length > 1 && Math.abs(out[0][0] - out[out.length - 1][0]) < 1e-9 && Math.abs(out[0][1] - out[out.length - 1][1]) < 1e-9) out.pop();
  let changed = true;
  while (changed && out.length > 3) {
    changed = false;
    for (let i = 0; i < out.length; i++) {
      const a = out[(i - 1 + out.length) % out.length], b = out[i], c = out[(i + 1) % out.length];
      if (Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) < 1e-12) { out.splice(i, 1); changed = true; break; }
    }
  }
  return out;
}
function circle(cx, cy, radius, sides, start = 0) {
  const out = [];
  for (let k = 0; k < sides; k++) out.push([cx + radius * Math.cos(start + (2 * Math.PI * k) / sides), cy + radius * Math.sin(start + (2 * Math.PI * k) / sides)]);
  return out;
}
function flight(o, d, side, treads, z0) {
  const point = (u, v) => [o[0] + d[0] * u + side[0] * v, o[1] + d[1] * u + side[1] * v];
  return { o, d, side, treads, z0, point,
           quad(u0, u1, v0, v1) { const p = [point(u0, v0), point(u1, v0), point(u1, v1), point(u0, v1)]; return area(p) > 0 ? p : p.reverse(); } };
}
function firstOpen(steps, rise) {
  for (let i = 0; i < steps.length; i++) if (steps[i][1] + HEADROOM > rise - SLAB + 1e-9) return i;
  return steps.length - 1;
}
function guard(outline, cut, rise, skip = 0) {
  const n = outline.length, dirs = [], outs = [];
  for (let i = 0; i < n; i++) {
    const a = outline[i], b = outline[(i + 1) % n], length = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const ux = (b[0] - a[0]) / length, uy = (b[1] - a[1]) / length;
    dirs.push([ux, uy]); outs.push([uy, -ux]);
  }
  const corners = [];
  for (let i = 0; i < n; i++) {
    const j = (i - 1 + n) % n;
    const pa = [outline[j][0] + outs[j][0] * EDGE, outline[j][1] + outs[j][1] * EDGE];
    const pb = [outline[i][0] + outs[i][0] * EDGE, outline[i][1] + outs[i][1] * EDGE];
    const den = dirs[j][0] * dirs[i][1] - dirs[j][1] * dirs[i][0];
    if (Math.abs(den) < 1e-9) { corners.push(pb); continue; }
    const t = ((pb[0] - pa[0]) * dirs[i][1] - (pb[1] - pa[1]) * dirs[i][0]) / den;
    corners.push([pa[0] + dirs[j][0] * t, pa[1] + dirs[j][1] * t]);
  }
  const out = [];
  for (let i = skip; i < n; i++) {
    const P = corners[i], Q = corners[(i + 1) % n], length = Math.hypot(Q[0] - P[0], Q[1] - P[1]);
    if (length < 1e-9) continue;
    const ux = (Q[0] - P[0]) / length, uy = (Q[1] - P[1]) / length;
    let keep = [[0, length]];
    if (cut) {
      const a = outline[i], off = (c) => (c[0] - a[0]) * dirs[i][1] - (c[1] - a[1]) * dirs[i][0];
      if (Math.abs(off(cut[0])) < 1e-6 && Math.abs(off(cut[1])) < 1e-6) {
        const ox = outs[i][0] * EDGE, oy = outs[i][1] * EDGE;
        const [t0, t1] = cut.map((c) => (c[0] + ox - P[0]) * ux + (c[1] + oy - P[1]) * uy).sort((p, q) => p - q);
        keep = [[0, Math.min(length, t0)], [Math.max(0, t1), length]].filter(([s, e]) => e - s > 0.05);
      }
    }
    for (const [s, e] of keep) out.push([[P[0] + ux * s, P[1] + uy * s, rise], [P[0] + ux * e, P[1] + uy * e, rise]]);
  }
  return out;
}

// The segments of the guard (not ``skip``) joined where one ends at the start of the next (stairs._chains).
export function chains(segments, skip = []) {
  const kept = segments.map((seg, k) => [k, seg]).filter(([k]) => !skip.includes(k)), out = [];
  for (const [k, seg] of kept) {
    const last = out[out.length - 1];
    if (last && last[1] === k - 1 && same(last[0][last[0].length - 1], seg[0])) { last[0].push(seg[1]); last[1] = k; }
    else out.push([[seg[0], seg[1]], k]);
  }
  let ends = out.map(([c, last]) => [c, last - (c.length - 1) + 1, last]);
  if (ends.length > 1 && kept[0][0] === 0 && ends[ends.length - 1][2] === segments.length - 1 && same(ends[ends.length - 1][0][ends[ends.length - 1][0].length - 1], ends[0][0][0])) {
    const tail = ends.pop();
    ends[0] = [[...tail[0], ...ends[0][0].slice(1)], tail[1], ends[0][2]];
  }
  const n = segments.length;
  return ends.map(([c, k0, k1]) => {
    // an end next to an edge against a wall (skipped): its post on the floor at the wall face
    const chain = c.map((p) => [...p]);
    for (const [end, nxt, idx] of [[0, 1, (k0 - 1 + n) % n], [chain.length - 1, chain.length - 2, (k1 + 1) % n]]) {
      if (!skip.includes(idx)) continue;
      const p = chain[end], q = chain[nxt], length = Math.hypot(q[0] - p[0], q[1] - p[1]), cut = EDGE + 0.04;
      if (length > cut + 0.05) chain[end] = [p[0] + ((q[0] - p[0]) * cut) / length, p[1] + ((q[1] - p[1]) * cut) / length, p[2]];
    }
    return chain;
  });
}

export function plan(type, rise, width) {
  const R = rules(type, rise, width), w = width, n = R.risers, r = R.riser, t = R.going, e = EDGE, A = APPROACH;
  if (type === "spiral") return spiral(R, w);
  let steps, flights, parts, entry, exit, s, hole, holeParts, cut, rails, box;
  if (type === "straight") {
    const m = n - 1, L = m * t;
    steps = []; for (let i = 0; i < m; i++) steps.push([rect(0, i * t, w, (i + 1) * t), (i + 1) * r, false]);
    flights = [flight([0, 0], [0, 1], [1, 0], m, 0)];
    parts = [rect(0, 0, w, L)]; entry = rect(0, -A, w, 0); exit = rect(0, L, w, L + A);
    s = firstOpen(steps, rise); hole = rect(0, s * t, w, L); holeParts = [hole];
    cut = [[w, L], [0, L]];
    rails = [[[e, 0, r], [e, L, rise]], [[w - e, 0, r], [w - e, L, rise]]];
    box = [0, 0, w, L];
  } else if (type === "L") {
    const [k1, k2] = R.flights, m1 = k1 - 1, m2 = k2 - 1, Y1 = m1 * t, X2 = m2 * t;
    steps = []; for (let i = 0; i < m1; i++) steps.push([rect(0, i * t, w, (i + 1) * t), (i + 1) * r, false]);
    steps.push([rect(0, Y1, w, Y1 + w), k1 * r, true]);
    for (let j = 0; j < m2; j++) steps.push([rect(-(j + 1) * t, Y1, -j * t, Y1 + w), (k1 + 1 + j) * r, false]);
    flights = [flight([0, 0], [0, 1], [1, 0], m1, 0), flight([0, Y1], [-1, 0], [0, 1], m2, k1 * r)];
    parts = [rect(0, 0, w, Y1 + w), ...(m2 ? [rect(-X2, Y1, 0, Y1 + w)] : [])];
    entry = rect(0, -A, w, 0); exit = rect(-X2 - A, Y1, -X2, Y1 + w);
    s = firstOpen(steps, rise);
    if (s < m1) {
      const st = s * t;
      hole = clean([[0, st], [w, st], [w, Y1 + w], [-X2, Y1 + w], [-X2, Y1], [0, Y1]]);
      holeParts = [rect(0, st, w, Y1 + w), ...(m2 ? [rect(-X2, Y1, 0, Y1 + w)] : [])];
    } else if (s === m1) { hole = rect(-X2, Y1, w, Y1 + w); holeParts = [hole]; }
    else { const j = s - m1 - 1; hole = rect(-X2, Y1, -j * t, Y1 + w); holeParts = [hole]; }
    cut = [[-X2, Y1 + w], [-X2, Y1]];
    rails = [[[e, 0, r], [e, Y1 + e, k1 * r], [e, Y1 + e, (k1 + 1) * r], [-X2, Y1 + e, rise]],
             [[w - e, 0, r], [w - e, Y1, k1 * r], [w - e, Y1 + w - e, k1 * r], [0, Y1 + w - e, k1 * r],
              [0, Y1 + w - e, (k1 + 1) * r], [-X2, Y1 + w - e, rise]]];
    box = [-X2, 0, w, Y1 + w];
  } else if (type === "U") {
    const g = WELL, [k1, k2] = R.flights, m1 = k1 - 1, m2 = k2 - 1, Y1 = m1 * t, X2 = m2 * t, yb = Y1 - X2, W = 2 * w + g;
    steps = []; for (let i = 0; i < m1; i++) steps.push([rect(0, i * t, w, (i + 1) * t), (i + 1) * r, false]);
    steps.push([rect(0, Y1, W, Y1 + w), k1 * r, true]);
    for (let j = 0; j < m2; j++) steps.push([rect(w + g, Y1 - (j + 1) * t, W, Y1 - j * t), (k1 + 1 + j) * r, false]);
    flights = [flight([0, 0], [0, 1], [1, 0], m1, 0), flight([w + g, Y1], [0, -1], [1, 0], m2, k1 * r)];
    parts = [...(m1 ? [rect(0, 0, w, Y1)] : []), rect(0, Y1, W, Y1 + w), ...(m2 ? [rect(w + g, yb, W, Y1)] : [])];
    entry = rect(0, -A, w, 0); exit = rect(w + g, yb - A, W, yb);
    s = firstOpen(steps, rise);
    if (s < m1) {
      const st = s * t;
      hole = clean([[0, st], [w, st], [w, yb], [W, yb], [W, Y1 + w], [0, Y1 + w]]);
      holeParts = [rect(0, st, w, Y1 + w), rect(w, yb, W, Y1 + w)];
    } else if (s === m1) {
      hole = clean([[0, Y1], [w + g, Y1], [w + g, yb], [W, yb], [W, Y1 + w], [0, Y1 + w]]);
      holeParts = [rect(0, Y1, W, Y1 + w), ...(m2 ? [rect(w + g, yb, W, Y1)] : [])];
    } else { const j = s - m1 - 1; hole = rect(w + g, yb, W, Y1 - j * t); holeParts = [hole]; }
    cut = [[w + g, yb], [W, yb]];
    rails = [[[e, 0, r], [e, Y1, k1 * r], [e, Y1 + w - e, k1 * r], [W - e, Y1 + w - e, k1 * r],
              [W - e, Y1, k1 * r], [W - e, Y1, (k1 + 1) * r], [W - e, yb, rise]],
             [[w - e, 0, r], [w - e, Y1, k1 * r], [w + g + e, Y1, (k1 + 1) * r], [w + g + e, yb, rise]]];
    box = [0, 0, W, Y1 + w];
  } else throw new Error(`unknown stair type ${type}`);
  const cx = (box[0] + box[2]) / 2, cy = (box[1] + box[3]) / 2;
  const mv = (pts) => pts.map(([x, y]) => [x - cx, y - cy]);
  const mv3 = (pts) => pts.map(([x, y, z]) => [x - cx, y - cy, z]);
  hole = mv(hole);
  return { rules: R, width: w, size: [box[2] - box[0], box[3] - box[1]],
           steps: steps.map(([p, z, l]) => [mv(p), z, l]),
           flights: flights.map((f) => flight([f.o[0] - cx, f.o[1] - cy], f.d, f.side, f.treads, f.z0)),
           parts: parts.map(mv), entry: mv(entry), exit: mv(exit), hole, holeParts: holeParts.map(mv),
           rails: rails.map(mv3), guard: guard(hole, mv(cut), rise), platform: null, firstOpen: s };
}

function spiral(R, w) {
  const n = R.risers, r = R.riser, th = R.angle, rc = COLUMN, ro = COLUMN + w, rh = ro + CLEAR, A = APPROACH;
  const pol = (rad, a) => [rad * Math.cos(a), rad * Math.sin(a)];
  const steps = [];
  for (let i = 0; i < n - 1; i++) steps.push([[pol(rc, i * th), pol(ro, i * th), pol(ro, (i + 1) * th), pol(rc, (i + 1) * th)], (i + 1) * r, false]);
  const end = (n - 1) * th, disc = circle(0, 0, rh, DISC, end), seg = (2 * Math.PI) / DISC;
  const mp = Math.ceil(Math.max(th, w / rh) / seg - 1e-9);
  const platform = [pol(rc, end)];
  for (let k = 0; k <= mp; k++) platform.push(disc[k % DISC]);
  platform.push(pol(rc, end + mp * seg));
  const am = end + (mp * seg) / 2, c = Math.cos(am), s = Math.sin(am);
  const exit = [[rh, -w / 2], [rh + A, -w / 2], [rh + A, w / 2], [rh, w / 2]].map(([p, q]) => [c * p - s * q, s * p + c * q]);
  const rail = [];
  for (let k = 0; k <= 2 * (n - 1); k++) rail.push([...pol(ro - EDGE, (k * th) / 2), r + (k * r) / 2]);
  return { rules: R, width: w, size: [2 * rh, 2 * rh], steps, flights: [], parts: [disc], entry: rect(rc, -(ro + A), ro, 0), exit,
           hole: disc, holeParts: [disc], rails: [rail], guard: guard(disc, null, R.rise, mp), platform, firstOpen: 0 };
}

// -- the solids (stairs.pieces): [material key, bottom polygon [[x, y, z]...], top polygon] -------------

const prism = (mat, pts, z0, z1) => [mat, pts.map(([x, y]) => [x, y, z0]), pts.map(([x, y]) => [x, y, z1])];
const square = (p, h) => rect(p[0] - h, p[1] - h, p[0] + h, p[1] + h);

function railPieces(out, points, look, glass, style) {
  const m = (part) => F.material(look[part], style);
  for (const p of [points[0], points[points.length - 1]]) out.push(prism(m("post"), square(p, 0.035), p[2], p[2] + GUARD + 0.04));
  for (let i = 1; i + 1 < points.length; i++) {  // a post at a corner (a turn of more than 30 degrees)
    const a = points[i - 1], p = points[i], b = points[i + 1];
    const la = Math.hypot(p[0] - a[0], p[1] - a[1]), lb = Math.hypot(b[0] - p[0], b[1] - p[1]);
    if (la > 1e-6 && lb > 1e-6 && ((p[0] - a[0]) * (b[0] - p[0]) + (p[1] - a[1]) * (b[1] - p[1])) / (la * lb) < Math.cos((30 * Math.PI) / 180)) {
      out.push(prism(m("post"), square(p, 0.035), p[2], p[2] + GUARD + 0.04));
    }
  }
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i], b = points[i + 1], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 1e-6) { out.push(prism(m("post"), square(a, 0.03), Math.min(a[2], b[2]) + GUARD - 0.05, Math.max(a[2], b[2]) + GUARD)); continue; }
    const dx = (b[0] - a[0]) / length, dy = (b[1] - a[1]) / length, nx = -dy, ny = dx;
    const side = (p, along, off, z) => [p[0] + dx * along + nx * off, p[1] + dy * along + ny * off, z];
    const h = 0.025;
    out.push([m("rail"), [side(a, 0, -h, a[2] + GUARD - 0.05), side(b, 0, -h, b[2] + GUARD - 0.05), side(b, 0, h, b[2] + GUARD - 0.05), side(a, 0, h, a[2] + GUARD - 0.05)],
              [side(a, 0, -h, a[2] + GUARD), side(b, 0, -h, b[2] + GUARD), side(b, 0, h, b[2] + GUARD), side(a, 0, h, a[2] + GUARD)]]);
    if (glass) {
      const g = 0.006, k = Math.min(0.02, length / 4), za = a[2] + 0.08, zb = b[2] + 0.08;
      out.push([m("baluster"), [side(a, k, -g, za), side(b, -k, -g, zb), side(b, -k, g, zb), side(a, k, g, za)],
                [side(a, k, -g, za + GUARD - 0.16), side(b, -k, -g, zb + GUARD - 0.16), side(b, -k, g, zb + GUARD - 0.16), side(a, k, g, za + GUARD - 0.16)]]);
      continue;
    }
    const count = Math.max(1, Math.floor(length / SPACING + 1e-9));
    for (let j = 0; j < count; j++) {
      const u = ((j + 0.5) * length) / count, z = a[2] + ((b[2] - a[2]) * u) / length;
      out.push(prism(m("baluster"), square([a[0] + dx * u, a[1] + dy * u], 0.0125), z, z + GUARD - 0.05));
    }
  }
}

export function pieces(p, style = "cottage", skip = []) {
  style = F.styleOf(style);
  const look = LOOK[style], m = (part) => F.material(look[part], style);
  const solid = style === "medieval", glass = style === "modern", isSpiral = p.rules.type === "spiral";
  const thick = style === "modern" ? TREAD * 1.5 : TREAD, r = p.rules.riser, out = [];
  for (const [poly, z, landing] of p.steps) {
    if (isSpiral) out.push(prism(m("tread"), poly, z - (solid ? SPIRAL_DEPTH : thick), z));
    else if (solid || landing) out.push(prism(m("tread"), poly, 0, z));
    else out.push(prism(m("tread"), poly, z - thick, z));
  }
  if (isSpiral) {
    out.push(prism(m("column"), circle(0, 0, COLUMN, 12), 0, p.rules.rise + GUARD));
    out.push(prism(m("tread"), p.platform, p.rules.rise - 0.1, p.rules.rise));
  } else if (!solid) {
    const t = p.rules.going, w = p.width;
    for (const f of p.flights) {
      if (look.riser) for (let i = 0; i < f.treads; i++) out.push(prism(m("riser"), f.quad(i * t, i * t + RISER, 0, w), f.z0 + i * r, f.z0 + (i + 1) * r - thick));
      if (look.stringer && f.treads) {
        const u1 = f.treads * t, zt0 = f.z0 + r, zt1 = f.z0 + r + f.treads * r;
        const zb0 = Math.max(f.z0, zt0 - STRINGER), zb1 = Math.max(f.z0, zt1 - STRINGER);
        for (const [v0, v1] of [[0, EDGE], [w - EDGE, w]]) {
          let quad = [f.point(0, v0), f.point(u1, v0), f.point(u1, v1), f.point(0, v1)];
          let zs = [[zb0, zt0], [zb1, zt1], [zb1, zt1], [zb0, zt0]];
          if (area(quad) < 0) { quad = quad.reverse(); zs = zs.reverse(); }
          out.push([m("stringer"), quad.map(([x, y], i) => [x, y, zs[i][0]]), quad.map(([x, y], i) => [x, y, zs[i][1]])]);
        }
      }
    }
  }
  for (const line of [...p.rails, ...chains(p.guard, skip)]) railPieces(out, line, look, glass, style);
  return out;
}

// -- in the house ------------------------------------------------------------------------------------------

const floorOf = (house, level) => house.floors.find((f) => f.level === level) || null;
const roomOf = (floor, name) => (floor ? floor.rooms.find((r) => r.name === name) || null : null);

// Room.contains: strictly inside the rectangle, or the polygon (even-odd).
function contains(room, x, y) {
  if (room.points) return M.inside(room.points, x, y);
  return room.x < x && x < room.x + room.width && room.y < y && y < room.y + room.depth;
}

export function planOf(house, stair) {
  const f = floorOf(house, stair.from_level);
  return plan(stair.type, f ? f.height : 0, clearWidth(stair));
}

function turned(pts, tw) {
  const out = pts.map(([x, y]) => tw(x, y));
  return area(out) >= 0 ? out : out.reverse();
}

// A stair where it stands (stairs.place_in_world): null when its floor or room is missing.
export function placeInWorld(house, stair) {
  const room = roomOf(floorOf(house, stair.from_level), stair.room);
  if (!room || !floorOf(house, top(stair))) return null;
  let p;
  try { p = planOf(house, stair); } catch (err) { return null; }
  const ox = room.x + stair.x, oy = room.y + stair.y, rot = stair.rotation || 0;
  const tw = (x, y) => { const [a, b] = F.turn(x, y, rot); return [ox + a, oy + b]; };
  const z = M.baseZ(house, stair.from_level) + LIFT;
  const out = { stair, house, plan: p, z, tw, parts: p.parts.map((q) => turned(q, tw)), entry: turned(p.entry, tw), exit: turned(p.exit, tw),
                hole: turned(p.hole, tw), holeParts: p.holeParts.map((q) => turned(q, tw)), upper: null };
  const n = out.hole.length, cx = out.hole.reduce((s, q) => s + q[0], 0) / n, cy = out.hole.reduce((s, q) => s + q[1], 0) / n;
  for (const r of floorOf(house, top(stair)).rooms) {
    if (out.holeParts.every((q) => q.every(([x, y]) => contains(r, x, y))) && contains(r, cx, cy)) { out.upper = r.name; break; }
  }
  return out;
}

export function placed(house) {
  return (house.stairs || []).map((s) => placeInWorld(house, s)).filter(Boolean);
}

function segmentDistance(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
  const t = l2 < 1e-18 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2));
  return Math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t);
}

// The guard segments upstairs against (in) a wall (stairs.guard_skip): the wall guards that edge.
export function guardSkip(pl) {
  if (!pl.upper || !pl.house) return [];
  const upFloor = floorOf(pl.house, top(pl.stair)), room = roomOf(upFloor, pl.upper);
  const inner = F.corners(F.planRoom(upFloor, room, M.deriveWalls(upFloor, M.baseZ(pl.house, upFloor.level))).interior);
  const out = [];
  pl.plan.guard.forEach(([a, b], k) => {
    const mid = pl.tw((a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
    let d = Infinity;
    for (let i = 0; i < inner.length; i++) d = Math.min(d, segmentDistance(mid, inner[i], inner[(i + 1) % inner.length]));
    if (d < EDGE + 0.05) out.push(k);
  });
  return out;
}

// The solids of a placed stair in the world, in the style of the house.
export function worldPieces(pl, style = "cottage") {
  return pieces(pl.plan, style, guardSkip(pl)).map(([mat, bottom, topP]) => [mat, bottom.map(([x, y, z]) => [...pl.tw(x, y), z + pl.z]), topP.map(([x, y, z]) => [...pl.tw(x, y), z + pl.z])]);
}

// A rect [x0, y0, x1, y1] for an axis-aligned rectangle, else the polygon (furniture.js shapes).
export function shape(pts) {
  if (pts.length === 4) {
    const xs = [...new Set(pts.map((p) => Math.round(p[0] * 1e9) / 1e9))].sort((a, b) => a - b);
    const ys = [...new Set(pts.map((p) => Math.round(p[1] * 1e9) / 1e9))].sort((a, b) => a - b);
    if (xs.length === 2 && ys.length === 2) return [xs[0], ys[0], xs[1], ys[1]];
  }
  return pts.map((p) => [p[0], p[1]]);
}
const hits = (a, b) => a.some((p) => b.some((q) => F.overlap(shape(p), shape(q))));
const allInside = (parts, interior) => parts.every((p) => F.inside(shape(p), interior));

// What the furniture of a room keeps clear of (stairs.zones): [shape, stair id].
export function zones(house, level, room) {
  const out = [];
  for (const p of placed(house)) {
    const s = p.stair;
    if (s.from_level === level && s.room === room) for (const q of [...p.parts, p.entry]) out.push([shape(q), s.id]);
    if (top(s) === level && p.upper === room) for (const q of [...p.holeParts, p.exit]) out.push([shape(q), s.id]);
  }
  return out;
}

// The openings in floor ``level``: room name -> its holes (world, counter-clockwise).
export function holes(house, level) {
  const out = {};
  for (const p of placed(house)) if (top(p.stair) === level && p.upper) (out[p.upper] = out[p.upper] || []).push(p.hole);
  return out;
}

// Why the stair does not fit (stairs.problem without the furniture placed by hand: the server checks
// that on release); null: it fits.
export function problem(house, stair, skip = []) {
  const lower = floorOf(house, stair.from_level);
  if (!lower) return `there is no floor ${stair.from_level}`;
  if (!floorOf(house, top(stair))) return `there is no floor above floor ${stair.from_level} to climb to`;
  const room = roomOf(lower, stair.room);
  if (!room) return `there is no room '${stair.room}' on floor ${stair.from_level}`;
  try { planOf(house, stair); } catch (err) { return err.message; }
  const me = placeInWorld(house, stair);
  const below = F.planRoom(lower, room, M.deriveWalls(lower, M.baseZ(house, lower.level)));
  if (!allInside(me.parts, below.interior)) return `it does not fit inside the ${room.name}`;
  if (!allInside([me.entry], below.interior)) return "there is no room in front of its first step";
  for (const zone of below.doors) if (me.parts.some((q) => F.overlap(shape(q), zone))) return "it would block a door";
  if (!me.upper) return `its opening in floor ${top(stair)} must be inside one room (it would cut a wall)`;
  const upFloor = floorOf(house, top(stair)), upRoom = roomOf(upFloor, me.upper);
  const above = F.planRoom(upFloor, upRoom, M.deriveWalls(upFloor, M.baseZ(house, upFloor.level)));
  if (!allInside(me.holeParts, above.interior)) return `its opening in floor ${top(stair)} must be inside one room (it would cut a wall)`;
  if (!allInside([me.exit], above.interior)) return `there is no room to step off it on floor ${top(stair)}`;
  for (const zone of above.doors) if (me.holeParts.some((q) => F.overlap(shape(q), zone))) return `its opening would be in the swing of a door on floor ${top(stair)}`;
  const skipped = new Set([...skip, stair.id]);
  for (const other of placed(house)) {
    const o = other.stair;
    if (skipped.has(o.id)) continue;
    if (o.from_level === stair.from_level && (hits(me.parts, [...other.parts, other.entry]) || hits([me.entry], other.parts))) return `it would overlap the stair '${o.id}'`;
    if (o.from_level === top(stair) && hits([...me.holeParts, me.exit], other.parts)) return `its opening would be under the stair '${o.id}'`;
    if (top(o) === stair.from_level && hits([...me.parts, me.entry], other.holeParts)) return `it would stand under the opening of the stair '${o.id}'`;
    if (top(o) === top(stair) && hits(me.holeParts, other.holeParts)) return `its opening would overlap the opening of the stair '${o.id}'`;
  }
  return null;
}

// -- a floor with holes (stairs.bridge / triangulate) -------------------------------------------------------

const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
const same = (a, b) => Math.abs(a[0] - b[0]) < 1e-9 && Math.abs(a[1] - b[1]) < 1e-9;
function crosses(p, q, a, b) {
  if (same(p, a) || same(p, b) || same(q, a) || same(q, b)) return false;
  const d1 = cross(p, q, a), d2 = cross(p, q, b), d3 = cross(a, b, p), d4 = cross(a, b, q);
  if (((d1 > 1e-12 && d2 < -1e-12) || (d1 < -1e-12 && d2 > 1e-12)) && ((d3 > 1e-12 && d4 < -1e-12) || (d3 < -1e-12 && d4 > 1e-12))) return true;
  for (const [c, [s, e]] of [[a, [p, q]], [b, [p, q]], [p, [a, b]], [q, [a, b]]]) {
    if (Math.abs(cross(s, e, c)) < 1e-12 && Math.min(s[0], e[0]) - 1e-12 <= c[0] && c[0] <= Math.max(s[0], e[0]) + 1e-12 &&
        Math.min(s[1], e[1]) - 1e-12 <= c[1] && c[1] <= Math.max(s[1], e[1]) + 1e-12 && !(same(c, s) || same(c, e))) return true;
  }
  return false;
}

export function bridge(outer, holesList) {
  let poly = outer.map((p) => [p[0], p[1]]);
  if (area(poly) < 0) poly.reverse();
  const rings = holesList.map((h) => { const ring = h.map((p) => [p[0], p[1]]); if (area(ring) > 0) ring.reverse(); return ring; });
  rings.sort((a, b) => Math.max(...b.map((p) => p[0])) - Math.max(...a.map((p) => p[0])));
  for (let k = 0; k < rings.length; k++) {
    const ring = rings[k];
    let hi = 0;
    for (let i = 1; i < ring.length; i++) {
      const a = ring[i], b = ring[hi];
      if (a[0] > b[0] || (a[0] === b[0] && -a[1] > -b[1])) hi = i;
    }
    const H = ring[hi];
    const edges = [];
    for (let i = 0; i < poly.length; i++) edges.push([poly[i], poly[(i + 1) % poly.length]]);
    for (const other of rings.slice(k)) for (let i = 0; i < other.length; i++) edges.push([other[i], other[(i + 1) % other.length]]);
    const order = poly.map((_, j) => j).sort((i, j) => {
      const di = (poly[i][0] - H[0]) ** 2 + (poly[i][1] - H[1]) ** 2, dj = (poly[j][0] - H[0]) ** 2 + (poly[j][1] - H[1]) ** 2;
      return di - dj || i - j;
    });
    let best = order[0];
    for (const j of order) if (!edges.some(([a, b]) => crosses(H, poly[j], a, b))) { best = j; break; }
    const loop = [...ring.slice(hi), ...ring.slice(0, hi), H];
    poly = [...poly.slice(0, best + 1), ...loop, poly[best], ...poly.slice(best + 1)];
  }
  return poly;
}

const inTri = (p, a, b, c) => cross(a, b, p) > 1e-12 && cross(b, c, p) > 1e-12 && cross(c, a, p) > 1e-12;

export function triangulate(outer, holesList = []) {
  const pts = bridge(outer, holesList), idx = pts.map((_, i) => i), tris = [];
  let guardN = 0;
  while (idx.length > 3 && guardN++ < 20000) {
    const n = idx.length;
    let cut = false;
    for (let k = 0; k < n; k++) {
      const a = pts[idx[(k - 1 + n) % n]], b = pts[idx[k]], c = pts[idx[(k + 1) % n]];
      if (cross(a, b, c) <= 1e-12) continue;
      if (idx.some((j) => !(same(pts[j], a) || same(pts[j], b) || same(pts[j], c)) && inTri(pts[j], a, b, c))) continue;
      tris.push([a, b, c]); idx.splice(k, 1); cut = true; break;
    }
    if (!cut) { tris.push([pts[idx[n - 1]], pts[idx[0]], pts[idx[1]]]); idx.splice(0, 1); }
  }
  if (idx.length === 3) tris.push(idx.map((i) => pts[i]));
  return tris.filter((t) => Math.abs(cross(...t)) > 1e-12);
}

// The stair under a ray (the boxes of its footprint, from its floor to the one above): {stair, t}.
export function pickStair(list, o, d, rayBox) {
  let best = null;
  for (const pl of list) {
    for (const q of pl.parts) {
      const [x0, y0, x1, y1] = F.bbox(q);
      const t = rayBox(o, d, [x0, y0, pl.z], [x1, y1, pl.z + pl.plan.rules.rise]);
      if (t !== null && t !== undefined && (!best || t < best.t)) best = { stair: pl.stair, t };
    }
  }
  return best;
}
