// The furniture of the 3D view, in plain JavaScript (no three.js, no DOM): the catalogue, the boxes
// of each piece and the rules of where a piece fits, the same as blender/interior/ (catalogue.py,
// shapes.py, layout.py). web/tests/fixtures/furniture.json, made by Python, keeps both equal.
//
// The server says where every piece is (the "interior" of api/house: the automatic layout of each
// room, or the room's own list); here the view draws them and, while one is dragged, says whether
// it fits (the server checks again on release).

//: type -> [width, depth, height, front, around, wall, English, Spanish] (blender/interior/catalogue.py)
export const TYPES = {
  bed: [1.6, 2.0, 0.55, 0.6, 0, true, "double bed", "cama"],
  bed_single: [0.9, 2.0, 0.55, 0.6, 0, true, "single bed", "cama individual"],
  nightstand: [0.45, 0.4, 0.55, 0, 0, true, "nightstand", "mesita de noche"],
  wardrobe: [1.2, 0.6, 2.0, 0.7, 0, true, "wardrobe", "armario"],
  desk: [1.2, 0.6, 0.75, 0.8, 0, true, "desk", "escritorio"],
  bookshelf: [0.9, 0.35, 1.9, 0.5, 0, true, "bookshelf", "estantería"],
  sofa: [2.0, 0.9, 0.8, 0.5, 0, true, "sofa", "sofá"],
  armchair: [0.85, 0.85, 0.8, 0.4, 0, true, "armchair", "sillón"],
  coffee_table: [1.0, 0.55, 0.42, 0, 0, false, "coffee table", "mesa baja"],
  tv_unit: [1.6, 0.45, 0.55, 0.5, 0, true, "TV unit", "mueble de la tele"],
  dining_table: [1.6, 2.0, 0.75, 0, 0.3, false, "dining table with chairs", "mesa de comedor con sillas"],
  sideboard: [1.4, 0.45, 0.85, 0.5, 0, true, "sideboard", "aparador"],
  counter: [1.2, 0.6, 0.9, 0.9, 0, true, "counter", "encimera"],
  sink: [0.8, 0.6, 0.9, 0.9, 0, true, "sink", "fregadero"],
  stove: [0.6, 0.6, 0.9, 0.9, 0, true, "stove", "cocina de fuegos"],
  fridge: [0.7, 0.7, 1.9, 0.9, 0, true, "fridge", "nevera"],
  island: [1.8, 0.9, 0.9, 0, 0.9, false, "kitchen island", "isla"],
  toilet: [0.4, 0.7, 0.75, 0.6, 0, true, "toilet", "inodoro"],
  washbasin: [0.6, 0.45, 0.85, 0.6, 0, true, "washbasin", "lavabo"],
  shower: [0.9, 0.9, 2.0, 0.6, 0, true, "shower", "ducha"],
  bathtub: [1.7, 0.75, 0.55, 0.6, 0, true, "bathtub", "bañera"],
  bench: [1.2, 0.4, 0.45, 0.4, 0, true, "bench", "banco"],
  coat_rack: [0.6, 0.35, 1.8, 0.4, 0, true, "coat rack", "perchero"],
  plant: [0.5, 0.5, 1.1, 0, 0, false, "plant", "planta"],
  car: [1.9, 4.5, 1.45, 0, 0.5, false, "car", "coche"],
  workbench: [1.6, 0.6, 0.9, 0.8, 0, true, "workbench", "banco de trabajo"],
  shelf: [1.0, 0.4, 2.0, 0.6, 0, true, "shelf", "estante"],
};
export const KIND_TYPES = {
  living: ["sofa", "coffee_table", "armchair", "tv_unit", "bookshelf", "dining_table", "sideboard", "plant"],
  kitchen: ["sink", "stove", "fridge", "counter", "island", "dining_table"],
  dining: ["dining_table", "sideboard", "plant"],
  bedroom: ["bed", "bed_single", "nightstand", "wardrobe", "desk"],
  bathroom: ["toilet", "washbasin", "shower", "bathtub"],
  hall: ["coat_rack", "bench", "plant"],
  garage: ["car", "workbench", "shelf"],
  office: ["desk", "bookshelf", "armchair"],
  storage: ["shelf"],
  porch: ["bench", "plant"],
  other: [],
};
export const KIND_NAMES = { living: "salón", kitchen: "cocina", dining: "comedor", bedroom: "dormitorio", bathroom: "baño",
                            hall: "recibidor", garage: "garaje", office: "despacho", storage: "trastero", porch: "porche", other: "otra" };
//: material key -> flat colour (blender/interior/shapes.py MATERIALS)
export const MATERIALS = {
  wood: "#a87a50", dark_wood: "#5d4532", fabric: "#7d8f9e", cushion: "#c9b48f", linen: "#ece6da", ceramic: "#f1efea",
  metal: "#9aa0a6", top: "#d9d3c7", dark: "#2b2d31", glass: "#a9cde0", paint: "#9c3b30", pot: "#b5653e", leaf: "#4f7a3a",
  // the styles (shapes.py STYLE_MATERIALS)
  medieval_wood: "#6e4a2c", medieval_dark_wood: "#3a281a", medieval_fabric: "#7b3328", medieval_cushion: "#9c8460",
  medieval_linen: "#d8ccb4", medieval_metal: "#4b4b4d", medieval_top: "#8a8478",
  modern_wood: "#f3f2ee", modern_dark_wood: "#2e3033", modern_fabric: "#8d9196", modern_cushion: "#d7d6d2",
  modern_linen: "#f6f6f4", modern_metal: "#c9ccd0", modern_top: "#ececea",
  fantasy_wood: "#a0663f", fantasy_dark_wood: "#5a3b56", fantasy_fabric: "#2f8079", fantasy_cushion: "#d9a441",
  fantasy_linen: "#f2e1ee", fantasy_metal: "#c8a24a", fantasy_top: "#b9d3c9",
};
//: The styles of a house (shapes.py STYLES); any other: cottage.
export const STYLES = ["cottage", "medieval", "modern", "fantasy"];
//: [roughness, metalness] of the materials of a style that differ from their base (shapes.py FINISH)
export const FINISH = {
  modern_wood: [0.25, 0], modern_dark_wood: [0.3, 0], modern_top: [0.2, 0], medieval_metal: [0.6, 0.7], fantasy_metal: [0.3, 0.8],
};
export const styleOf = (style) => (STYLES.includes(style) ? style : "cottage");
// The material of ``key`` in ``style``: ``<style>_<key>`` when the style has its own.
export function material(key, style) {
  const styled = style + "_" + key;
  return styled in MATERIALS ? styled : key;
}
export const RUN = ["counter", "sink", "stove", "fridge"];
export const SIDES = ["south", "east", "north", "west"];
export const ROTATION = { south: 0, east: 90, north: 180, west: 270 };
export const GAP = 0.02, STEP = 0.05, WINDOW_DEPTH = 0.6, DOOR_MARGIN = 0.1;
const EPS = 1e-6;

const r4 = (v) => Math.round(v * 1e4) / 1e4;
const nfloor = (v) => Math.floor(v + 1e-9);

export function spec(type) {
  const t = TYPES[type];
  return t ? { width: t[0], depth: t[1], height: t[2], front: t[3], around: t[4], wall: t[5], en: t[6], es: t[7] }
    : { width: 0.5, depth: 0.5, height: 0.5, front: 0, around: 0, wall: false, en: type, es: type };
}

// -- the boxes of a piece (blender/interior/shapes.py) ----------------------------------------------

// The boxes of a piece in a style (styleOf): the materials and the shapes of the style.
export function boxes(type, w, d, h, style = "cottage") {
  style = styleOf(style);
  const out = shapeBoxes(type, w, d, h, style);
  return style === "cottage" ? out : out.map(([m, a, b]) => [material(m, style), a, b]);
}

function shapeBoxes(type, w, d, h, style) {
  const out = [];
  const x0 = -w / 2, x1 = w / 2, y0 = -d / 2, y1 = d / 2;
  const box = (mat, a, b, c, p, q, r) => {
    if (p - a > 1e-6 && q - b > 1e-6 && r - c > 1e-6) out.push([mat, [r4(a), r4(b), r4(c)], [r4(p), r4(q), r4(r)]]);
  };
  const legs = (mat, a, b, p, q, top, s = 0.05) => {
    for (const x of [a, p - s]) for (const y of [b, q - s]) box(mat, x, y, 0, x + s, y + s, top);
  };
  // what a top stands on: 4 legs (cottage), 2 solid ends (medieval), slim metal legs (modern), chunky legs (fantasy)
  const support = (a, b, p, q, top, s = 0.05) => {
    if (style === "medieval") {
      const e = Math.min(0.06, (p - a) / 4);
      box("dark_wood", a, b, 0, a + e, q, top);
      box("dark_wood", p - e, b, 0, p, q, top);
    } else if (style === "modern") legs("metal", a, b, p, q, top, Math.min(s, 0.03));
    else if (style === "fantasy") legs("dark_wood", a, b, p, q, top, Math.min(s * 1.4, (p - a) / 3, (q - b) / 3));
    else legs("dark_wood", a, b, p, q, top, s);
  };
  const chair = (cx, cy, facing, mat = "wood") => {
    const s = 0.21;
    if (style === "medieval") {  // a stool
      box(mat, cx - 0.17, cy - 0.17, 0.42, cx + 0.17, cy + 0.17, 0.46);
      box("dark_wood", cx - 0.12, cy - 0.12, 0, cx + 0.12, cy + 0.12, 0.42);
      return;
    }
    const modern = style === "modern", seat = modern ? 0.44 : 0.43;
    legs(modern ? "metal" : mat, cx - s, cy - s, cx + s, cy + s, seat, modern ? 0.025 : 0.04);
    box(mat, cx - s, cy - s, seat, cx + s, cy + s, 0.47);
    const back = cy - facing * s, t = modern ? 0.025 : 0.05;
    const top = { modern: 0.82, fantasy: 0.82 }[style] ?? 0.9;
    box(mat, cx - s, Math.min(back, back + facing * t), 0.47, cx + s, Math.max(back, back + facing * t), top);
    if (style === "fantasy") box(mat, cx - s * 0.55, Math.min(back, back + facing * t), top, cx + s * 0.55, Math.max(back, back + facing * t), top + 0.08);
  };
  const bench = (a, b, p, q, top = 0.45) => {
    box("wood", a, b, top - 0.05, p, q, top);
    const e = 0.06;
    box("dark_wood", a + 0.06, b + 0.03, 0, a + 0.06 + e, q - 0.03, top - 0.05);
    box("dark_wood", p - 0.06 - e, b + 0.03, 0, p - 0.06, q - 0.03, top - 0.05);
  };
  const headboard = () => {
    const top = Math.max(h + 0.35, 0.95);
    if (style === "medieval") {
      const p = 0.08;
      box("dark_wood", x0 + p, y0, 0, x1 - p, y0 + 0.06, top - 0.08);
      for (const px of [x0, x1 - p]) box("dark_wood", px, y0, 0, px + p, y0 + p, top);
      box("dark_wood", x0, y1 - 0.06, 0, x1, y1, h + 0.12);
    } else if (style === "modern") box("fabric", x0, y0, 0.08, x1, y0 + 0.1, top - 0.1);
    else if (style === "fantasy") {
      box("dark_wood", x0, y0, 0, x1, y0 + 0.06, top - 0.3);
      box("dark_wood", x0 + (x1 - x0) * 0.2, y0, top - 0.3, x1 - (x1 - x0) * 0.2, y0 + 0.06, top - 0.12);
      box("fabric", x0 + (x1 - x0) * 0.38, y0, top - 0.12, x1 - (x1 - x0) * 0.38, y0 + 0.06, top);
    } else box("dark_wood", x0, y0, 0, x1, y0 + 0.06, top);
  };
  if (type === "bed" || type === "bed_single") {
    let frame = Math.min(0.3, h * 0.55);
    if (style === "modern") {
      frame = Math.min(0.24, h * 0.45);
      box("dark_wood", x0 + 0.08, y0 + 0.08, 0, x1 - 0.08, y1 - 0.08, 0.08);
      box("wood", x0, y0, 0.08, x1, y1, frame);
    } else box("wood", x0, y0, 0, x1, y1, frame);
    box("linen", x0 + 0.04, y0 + 0.06, frame, x1 - 0.04, y1 - 0.04, h - 0.04);
    box("fabric", x0 + 0.02, y0 + Math.min(0.62, d * 0.32), h - 0.12, x1 - 0.02, y1 - 0.02, h);
    const n = w >= 1.2 ? 2 : 1, pw = (w - 0.2 - 0.1 * (n - 1)) / n;
    for (let i = 0; i < n; i++) { const px = x0 + 0.1 + i * (pw + 0.1); box("cushion", px, y0 + 0.12, h - 0.04, px + pw, y0 + 0.5, h + 0.1); }
    headboard();
  } else if (type === "nightstand" || type === "sideboard") {
    box("wood", x0 + 0.02, y0, 0.08, x1 - 0.02, y1 - 0.02, h - 0.03);
    support(x0 + 0.02, y0, x1 - 0.02, y1 - 0.02, 0.08, 0.04);
    box("dark_wood", x0, y0, h - 0.03, x1, y1, h);
    if (style !== "modern") box("metal", -0.06, y1 - 0.02, h - 0.16, 0.06, y1, h - 0.13);
  } else if (type === "wardrobe") {
    box("wood", x0, y0, 0, x1, y1 - 0.02, h);
    box("dark_wood", x0 + 0.03, y1 - 0.02, 0.05, -0.005, y1, h - 0.05);
    box("dark_wood", 0.005, y1 - 0.02, 0.05, x1 - 0.03, y1, h - 0.05);
    if (style === "modern") box("dark", x0 + 0.03, y1 - 0.021, h - 0.09, x1 - 0.03, y1 - 0.001, h - 0.06);
    else {
      box("metal", -0.05, y1, h * 0.45, -0.03, y1 + 0.02, h * 0.6);
      box("metal", 0.03, y1, h * 0.45, 0.05, y1 + 0.02, h * 0.6);
    }
    if (style === "medieval") for (const z of [h * 0.2, h * 0.8]) box("metal", x0 + 0.05, y1, z, x1 - 0.05, y1 + 0.01, z + 0.05);
  } else if (type === "desk") {
    box("wood", x0, y0, h - 0.04, x1, y1, h);
    support(x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.04);
    box("wood", x1 - 0.42, y0 + 0.02, h - 0.2, x1 - 0.04, y1 - 0.04, h - 0.04);
    chair(0, y1 + 0.18, -1);
  } else if (type === "bookshelf" || type === "shelf") {
    const side = type === "bookshelf" ? "wood" : "metal";
    box(side, x0, y0, 0, x0 + 0.03, y1, h);
    box(side, x1 - 0.03, y0, 0, x1, y1, h);
    box(type === "bookshelf" ? "dark_wood" : "metal", x0 + 0.03, y0, 0, x1 - 0.03, y0 + 0.02, h);
    const n = 5;
    for (let i = 0; i <= n; i++) {
      const z = 0.05 + (i * (h - 0.08)) / n;
      box("wood", x0 + 0.03, y0, z, x1 - 0.03, y1, z + 0.025);
      if (i < n) {
        const gap = (h - 0.08) / n;
        let fill = x0 + 0.05, k = 0;
        while (fill < x1 - 0.12) {
          const bw = [0.05, 0.09, 0.07, 0.12][(i + k) % 4] * (type === "shelf" ? 3.0 : 1.0);
          const top = z + 0.025 + gap * ((i + k) % 3 ? 0.72 : 0.6);
          box((i + k) % 2 ? "fabric" : "cushion", fill, y0 + 0.04, z + 0.025, Math.min(fill + bw, x1 - 0.05), y1 - 0.03, Math.min(top, z + gap - 0.02));
          fill += bw + (type === "bookshelf" ? 0.01 : 0.08);
          k++;
        }
      }
    }
  } else if (type === "sofa" || type === "armchair") {
    let arm = Math.min(0.18, w * 0.2);
    if (style === "medieval") {  // a wooden settle with cushions
      arm = Math.min(0.08, w * 0.1);
      box("wood", x0, y0, 0, x1, y1, 0.42);
      box("wood", x0, y0, 0.42, x1, y0 + 0.08, h);
      box("dark_wood", x0, y0, 0.42, x0 + arm, y1, 0.66);
      box("dark_wood", x1 - arm, y0, 0.42, x1, y1, 0.66);
      box("fabric", x0 + arm, y0 + 0.08, 0.42, x1 - arm, y0 + 0.2, h - 0.05);
    } else {
      if (style === "modern") {
        arm = Math.min(0.1, w * 0.12);
        legs("metal", x0 + 0.06, y0 + 0.06, x1 - 0.06, y1 - 0.06, 0.1, 0.03);
      } else box("dark_wood", x0 + 0.05, y0 + 0.05, 0, x1 - 0.05, y1 - 0.05, 0.1);
      box("fabric", x0, y0, 0.1, x1, y1, 0.42);
      box("fabric", x0, y0, 0.42, x1, y0 + 0.22, h);
      box("fabric", x0, y0, 0.42, x0 + arm, y1, 0.62);
      box("fabric", x1 - arm, y0, 0.42, x1, y1, 0.62);
      if (style === "fantasy") box("cushion", x0 + arm, y0 + 0.22, h - 0.12, x1 - arm, y0 + 0.36, h);
    }
    const n = Math.max(1, nfloor((w - 2 * arm) / 0.62)), cw = (w - 2 * arm) / n;
    for (let i = 0; i < n; i++) { const cx = x0 + arm + i * cw; box("cushion", cx + 0.01, y0 + 0.22, 0.42, cx + cw - 0.01, y1 - 0.02, 0.5); }
  } else if (type === "coffee_table") {
    box("wood", x0, y0, h - 0.04, x1, y1, h);
    support(x0 + 0.03, y0 + 0.03, x1 - 0.03, y1 - 0.03, h - 0.04);
    if (style !== "modern") box("dark_wood", x0 + 0.05, y0 + 0.05, 0.1, x1 - 0.05, y1 - 0.05, 0.12);
  } else if (type === "tv_unit") {
    box("wood", x0, y0, 0, x1, y1, h);
    const sw = Math.min(1.2, w * 0.75);
    box("dark", -0.12, -0.08, h, 0.12, 0.08, h + 0.08);
    box("dark", -sw / 2, -0.04, h + 0.08, sw / 2, 0, h + 0.08 + sw * 0.56);
  } else if (type === "dining_table") {
    const seats = d > 1.4 ? 0.55 : 0, td = d - 2 * seats;
    if (style === "medieval") {  // a thick board on trestles, benches on both sides
      box("wood", x0, -td / 2, h - 0.06, x1, td / 2, h);
      for (const tx of [x0 + 0.15, x1 - 0.23]) box("dark_wood", tx, -td / 2 + 0.08, 0, tx + 0.08, td / 2 - 0.08, h - 0.06);
      box("dark_wood", x0 + 0.23, -0.04, 0.25, x1 - 0.23, 0.04, 0.33);
      if (seats) {
        bench(x0 + 0.05, -td / 2 - 0.45, x1 - 0.05, -td / 2 - 0.12);
        bench(x0 + 0.05, td / 2 + 0.12, x1 - 0.05, td / 2 + 0.45);
      }
      return out;
    }
    box("wood", x0, -td / 2, h - (style === "modern" ? 0.03 : 0.04), x1, td / 2, h);
    support(x0 + 0.05, -td / 2 + 0.05, x1 - 0.05, td / 2 - 0.05, h - 0.04, 0.07);
    if (seats) {
      const n = Math.max(1, nfloor(w / 0.6));
      for (let i = 0; i < n; i++) { const cx = x0 + ((i + 0.5) * w) / n; chair(cx, -td / 2 - 0.27, 1); chair(cx, td / 2 + 0.27, -1); }
    }
  } else if (["counter", "sink", "stove", "island"].includes(type)) {
    const body = type === "stove" ? "metal" : "wood";
    box("dark", x0 + 0.02, y0, 0, x1 - 0.02, y1 - 0.06, 0.1);
    box(body, x0, y0, 0.1, x1, y1 - 0.02, h - 0.04);
    const over = type === "island" ? 0.25 : 0.02;
    box("top", x0, y0, h - 0.04, x1, y1 + over, h);
    if (type !== "stove") {
      const n = Math.max(1, nfloor(w / 0.6 + 0.5));
      for (let i = 1; i < n; i++) { const sx = x0 + (i * w) / n; box("dark_wood", sx - 0.004, y1 - 0.025, 0.14, sx + 0.004, y1 - 0.015, h - 0.08); }
    }
    if (type === "sink") {
      box("metal", -0.3, -0.18, h, 0.3, 0.2, h + 0.006);
      box("metal", -0.02, y0 + 0.04, h, 0.02, y0 + 0.08, h + 0.3);
      box("metal", -0.02, y0 + 0.04, h + 0.26, 0.02, y0 + 0.24, h + 0.3);
    }
    if (type === "stove") {
      for (const bx of [-0.13, 0.13]) for (const by of [-0.12, 0.12]) box("dark", bx - 0.09, by - 0.09, h, bx + 0.09, by + 0.09, h + 0.012);
      box("dark", x0 + 0.06, y1 - 0.02, 0.18, x1 - 0.06, y1, h - 0.14);
    }
  } else if (type === "fridge") {
    box("ceramic", x0, y0, 0, x1, y1 - 0.02, h);
    box("metal", x0 + 0.02, y1 - 0.02, h * 0.62, x1 - 0.02, y1 - 0.01, h * 0.62 + 0.01);
    box("metal", x1 - 0.1, y1 - 0.01, h * 0.66, x1 - 0.07, y1 + 0.03, h * 0.9);
    box("metal", x1 - 0.1, y1 - 0.01, h * 0.35, x1 - 0.07, y1 + 0.03, h * 0.55);
  } else if (type === "toilet") {
    box("ceramic", x0, y0, 0.3, x1, y0 + 0.18, h);
    box("ceramic", x0 + 0.04, y0 + 0.15, 0, x1 - 0.04, y1 - 0.08, 0.38);
    box("ceramic", x0 + 0.02, y0 + 0.16, 0.38, x1 - 0.02, y1, 0.42);
  } else if (type === "washbasin") {
    box("wood", x0 + 0.03, y0, 0, x1 - 0.03, y1 - 0.04, h - 0.08);
    box("ceramic", x0, y0, h - 0.08, x1, y1, h);
    box("metal", -0.02, y0 + 0.03, h, 0.02, y0 + 0.07, h + 0.2);
    box("glass", x0 + 0.05, y0, h + 0.3, x1 - 0.05, y0 + 0.02, Math.min(h + 1.0, 2.0));
  } else if (type === "shower") {
    box("ceramic", x0, y0, 0, x1, y1, 0.06);
    box("glass", x0, y1 - 0.02, 0.06, x1, y1, h);
    box("glass", x1 - 0.02, y0, 0.06, x1, y1, h);
    box("metal", -0.02, y0, h - 0.25, 0.02, y0 + 0.25, h - 0.21);
    box("metal", -0.1, y0 + 0.16, h - 0.27, 0.1, y0 + 0.3, h - 0.25);
  } else if (type === "bathtub") {
    const r = 0.08;
    box("ceramic", x0, y0, 0, x1, y1, 0.12);
    box("ceramic", x0, y0, 0.12, x1, y0 + r, h);
    box("ceramic", x0, y1 - r, 0.12, x1, y1, h);
    box("ceramic", x0, y0 + r, 0.12, x0 + r, y1 - r, h);
    box("ceramic", x1 - r, y0 + r, 0.12, x1, y1 - r, h);
    box("glass", x0 + r, y0 + r, 0.12, x1 - r, y1 - r, h * 0.7);
    box("metal", x0 + r, -0.02, h - 0.02, x0 + r + 0.15, 0.02, h + 0.06);
  } else if (type === "bench") {
    box("wood", x0, y0, h - 0.05, x1, y1, h);
    support(x0 + 0.04, y0 + 0.03, x1 - 0.04, y1 - 0.03, h - 0.05);
  } else if (type === "coat_rack") {
    box("dark_wood", x0, y0, h - 0.6, x1, y0 + 0.03, h - 0.5);
    box("wood", x0, y0, h - 0.62, x1, y0 + 0.02, h - 0.02);
    const n = Math.max(2, nfloor(w / 0.15));
    for (let i = 0; i < n; i++) { const hx = x0 + ((i + 0.5) * w) / n; box("metal", hx - 0.01, y0 + 0.02, h - 0.48, hx + 0.01, y0 + 0.1, h - 0.46); }
    box("dark_wood", x0 + 0.02, y0, 0, x1 - 0.02, y1, 0.04);
    box("fabric", x0 + 0.08, y0 + 0.04, h - 1.1, x0 + 0.08 + Math.min(0.3, w * 0.4), y0 + 0.2, h - 0.48);
  } else if (type === "plant") {
    const pr = Math.min(w, d) * 0.32;
    box("pot", -pr, -pr, 0, pr, pr, h * 0.32);
    box("leaf", -w / 2, -d / 2, h * 0.32, w / 2, d / 2, h * 0.75);
    box("leaf", -w * 0.32, -d * 0.32, h * 0.75, w * 0.32, d * 0.32, h);
  } else if (type === "car") {
    const wheel = 0.33;
    box("paint", x0, y0 + 0.05, wheel * 0.7, x1, y1 - 0.05, h * 0.55);
    box("paint", x0 + 0.12, -d * 0.24, h * 0.55, x1 - 0.12, d * 0.18, h);
    box("dark", x0 + 0.1, -d * 0.24 + 0.05, h * 0.58, x1 - 0.1, d * 0.18 - 0.05, h * 0.94);
    for (const wy of [y0 + 0.75, y1 - 0.8]) for (const wx of [x0, x1 - 0.22]) box("dark", wx, wy - wheel, 0, wx + 0.22, wy + wheel, wheel * 2);
    box("ceramic", x0 + 0.15, y1 - 0.06, h * 0.4, x0 + 0.45, y1 - 0.02, h * 0.5);
    box("ceramic", x1 - 0.45, y1 - 0.06, h * 0.4, x1 - 0.15, y1 - 0.02, h * 0.5);
  } else if (type === "workbench") {
    box("wood", x0, y0, h - 0.05, x1, y1, h);
    legs("dark_wood", x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.05, 0.06);
    box("wood", x0 + 0.05, y0 + 0.05, 0.15, x1 - 0.05, y1 - 0.05, 0.18);
    box("dark_wood", x0, y0, h, x1, y0 + 0.02, h + 0.7);
    [x0 + 0.2, x0 + 0.45, x0 + 0.7].forEach((tx, i) => box("metal", tx, y0 + 0.02, h + 0.3 + 0.08 * i, tx + 0.04, y0 + 0.05, h + 0.55));
  } else {
    box("wood", x0, y0, 0, x1, y1, h);
  }
  return out;
}

// -- shapes: a rect [x0, y0, x1, y1], or a polygon [[x, y], ...] counter-clockwise (a piece turned by
// an angle that is not a right angle, the inside of a polygon room, a zone of an angled wall) -------

// A rotation in degrees in [0, 360), to 0.001 (catalogue.rotation).
export function rotation(v) {
  let r = Math.round((((Number(v) % 360) + 360) % 360) * 1000) / 1000;
  if (r >= 360) r = 0;
  return r;
}
export const rightAngle = (r) => ((Number(r) % 90) + 90) % 90 === 0;
export const isRect = (a) => a.length === 4 && typeof a[0] === "number";
export const corners = (a) => (isRect(a) ? [[a[0], a[1]], [a[2], a[1]], [a[2], a[3]], [a[0], a[3]]] : a);
export function bbox(a) {
  if (isRect(a)) return a;
  const xs = a.map((p) => p[0]), ys = a.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}
export function areaOf(pts) {
  let s = 0;
  for (let i = 0; i < pts.length; i++) { const p = pts[i], q = pts[(i + 1) % pts.length]; s += p[0] * q[1] - q[0] * p[1]; }
  return s / 2;
}
// Sutherland-Hodgman: ``subject`` (any simple polygon) cut by a convex ccw polygon.
function clip(subject, convex) {
  let out = subject;
  for (let i = 0; i < convex.length && out.length; i++) {
    const [ax, ay] = convex[i], [bx, by] = convex[(i + 1) % convex.length];
    const side = (p) => (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax);
    const src = out;
    out = [];
    for (let j = 0; j < src.length; j++) {
      const p = src[j], q = src[(j + 1) % src.length], sp = side(p), sq = side(q);
      if (sp >= 0) out.push(p);
      if ((sp >= 0) !== (sq >= 0)) { const t = sp / (sp - sq); out.push([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]); }
    }
  }
  return out;
}
// Do two shapes (rects or convex polygons) overlap by more than EPS? (separating axes)
export function overlap(a, b) {
  if (isRect(a) && isRect(b)) return Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > EPS && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > EPS;
  const pa = corners(a), pb = corners(b);
  for (const poly of [pa, pb]) {
    for (let i = 0; i < poly.length; i++) {
      const [x0, y0] = poly[i], [x1, y1] = poly[(i + 1) % poly.length], len = Math.hypot(x1 - x0, y1 - y0);
      if (len < 1e-12) continue;
      const nx = -(y1 - y0) / len, ny = (x1 - x0) / len;
      const da = pa.map(([x, y]) => x * nx + y * ny), db = pb.map(([x, y]) => x * nx + y * ny);
      if (Math.min(Math.max(...da), Math.max(...db)) - Math.max(Math.min(...da), Math.min(...db)) <= EPS) return false;
    }
  }
  return true;
}
// Is ``a`` (a rect or a convex polygon) inside ``b`` (a rect or any polygon), to 0.1 mm?
export function inside(a, b) {
  if (isRect(a) && isRect(b)) return a[0] >= b[0] - 1e-4 && a[1] >= b[1] - 1e-4 && a[2] <= b[2] + 1e-4 && a[3] <= b[3] + 1e-4;
  const pa = corners(a);
  let per = 0;
  for (let i = 0; i < pa.length; i++) per += Math.hypot(pa[(i + 1) % pa.length][0] - pa[i][0], pa[(i + 1) % pa.length][1] - pa[i][1]);
  return areaOf(clip(corners(b), pa)) >= areaOf(pa) - 1e-4 * per;
}

// A local vector turned ``rotation`` degrees counter-clockwise (right angles exactly).
export function turn(x, y, rotation) {
  if (rightAngle(rotation)) {
    const r = ((Math.round(rotation) % 360) + 360) % 360;
    if (r === 90) return [-y, x];
    if (r === 180) return [-x, -y];
    if (r === 270) return [y, -x];
    return [x, y];
  }
  const a = (rotation * Math.PI) / 180, c = Math.cos(a), s = Math.sin(a);
  return [x * c - y * s, x * s + y * c];
}

// A rectangle of a piece's own frame in the world: a rect (a right angle) or its 4 corners.
export function localRect(cx, cy, rotation, lx0, ly0, lx1, ly1) {
  if (!rightAngle(rotation)) {
    return [[lx0, ly0], [lx1, ly0], [lx1, ly1], [lx0, ly1]].map(([x, y]) => { const [a, b] = turn(x, y, rotation); return [cx + a, cy + b]; });
  }
  const [ax, ay] = turn(lx0, ly0, rotation), [bx, by] = turn(lx1, ly1, rotation);
  return [cx + Math.min(ax, bx), cy + Math.min(ay, by), cx + Math.max(ax, bx), cy + Math.max(ay, by)];
}

// The boxes of a piece in the world (model coordinates): [material, [min], [max]], and a 4th item,
// the 4 corners of its plan, when the piece is not turned by a right angle (mesh.js: a slab).
export function worldBoxes(p, style = "cottage") {
  return boxes(p.type, p.width, p.depth, p.height, style).map(([m, a, b]) => {
    const z0 = (p.z || 0) + 0.02 + a[2], z1 = (p.z || 0) + 0.02 + b[2];
    const r = localRect(p.x, p.y, p.rotation, a[0], a[1], b[0], b[1]);
    if (!isRect(r)) { const [x0, y0, x1, y1] = bbox(r); return [m, [x0, y0, z0], [x1, y1, z1], r]; }
    return [m, [r[0], r[1], z0], [r[2], r[3], z1]];
  });
}

export function footprint(p) {
  return localRect(p.x, p.y, p.rotation, -p.width / 2, -p.depth / 2, p.width / 2, p.depth / 2);
}

export function clearance(p) {
  const s = spec(p.type), out = [];
  if (s.front > 0) out.push(localRect(p.x, p.y, p.rotation, -p.width / 2, p.depth / 2, p.width / 2, p.depth / 2 + s.front));
  if (s.around > 0) {
    if (rightAngle(p.rotation)) { const [a, b, c, d] = footprint(p); out.push([a - s.around, b - s.around, c + s.around, d + s.around]); }
    else { const k = s.around; out.push(localRect(p.x, p.y, p.rotation, -p.width / 2 - k, -p.depth / 2 - k, p.width / 2 + k, p.depth / 2 + k)); }
  }
  return out;
}

// -- a room: its inside, door swings, window fronts (layout.plan_room) ---------------------------------

function sideOf(wall, room) {
  const x0 = room.x, y0 = room.y, x1 = room.x + room.width, y1 = room.y + room.depth;
  if (wall.orient === "H") { if (Math.abs(wall.fixed - y0) < 1e-4) return "south"; if (Math.abs(wall.fixed - y1) < 1e-4) return "north"; }
  else { if (Math.abs(wall.fixed - x0) < 1e-4) return "west"; if (Math.abs(wall.fixed - x1) < 1e-4) return "east"; }
  return null;
}

// -- a polygon room (layout.plan_polygon): one side per edge, its inside the polygon of the inner faces

// A side: the inner face {p: p . n == c} (n into the room, u along it), a..b along u, the rotation of
// a piece with its back on it.
const sidePoint = (s, t, off) => [t * s.u[0] + (s.c + off) * s.n[0], t * s.u[1] + (s.c + off) * s.n[1]];
const along = (s, x, y) => x * s.u[0] + y * s.u[1];
function sideZone(s, t0, t1, reach) {
  const pts = [sidePoint(s, t0, 0), sidePoint(s, t1, 0), sidePoint(s, t1, reach), sidePoint(s, t0, reach)];
  if (s.u[0] * s.u[1] === 0) return bbox(pts);
  return areaOf(pts) > 0 ? pts : pts.reverse();
}
function sideDistance(s, x, y) {
  const t = Math.min(Math.max(along(s, x, y), s.a), s.b), [px, py] = sidePoint(s, t, 0);
  return Math.hypot(x - px, y - py);
}
function edgeOf(wall, pts) {
  for (let i = 0; i < pts.length; i++) {
    const [px, py] = pts[i], [qx, qy] = pts[(i + 1) % pts.length], len = Math.hypot(qx - px, qy - py);
    if (len < 1e-9) continue;
    const ux = (qx - px) / len, uy = (qy - py) / len;
    if ([wall.start, wall.end].every(([x, y]) => {
      const t = (x - px) * ux + (y - py) * uy, d = -(x - px) * uy + (y - py) * ux;
      return Math.abs(d) <= 1e-4 && t >= -1e-4 && t <= len + 1e-4;
    })) return i;
  }
  return null;
}
function crossLines(p, d, q, e) {
  const den = d[0] * e[1] - d[1] * e[0];
  if (Math.abs(den) < 1e-9) return null;
  const t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den;
  return [p[0] + d[0] * t, p[1] + d[1] * t];
}
function sideRotation(nx, ny) {
  const deg = (Math.atan2(ny, nx) * 180) / Math.PI - 90, near = Math.round(deg / 90) * 90;
  return rotation(Math.abs(deg - near) < 1e-6 ? near : deg);
}

function planPolygon(floor, room, walls) {
  const pts = room.points, n = pts.length, def = floor.wall_thickness / 2;
  const half = new Array(n).fill(null), on = Array.from({ length: n }, () => []);
  for (const w of walls) {
    if (!w.rooms.includes(room.name)) continue;
    const i = edgeOf(w, pts);
    if (i === null) continue;
    on[i].push(w);
    half[i] = half[i] === null ? w.thickness / 2 : Math.max(half[i], w.thickness / 2);
  }
  const h = half.map((v) => (v === null ? def : v)), dirs = [], norms = [];
  for (let i = 0; i < n; i++) {
    const [px, py] = pts[i], [qx, qy] = pts[(i + 1) % n], len = Math.hypot(qx - px, qy - py) || 1;
    dirs.push([(qx - px) / len, (qy - py) / len]);
    norms.push([-(qy - py) / len, (qx - px) / len]);
  }
  const inner = [];
  for (let i = 0; i < n; i++) {
    const j = (i - 1 + n) % n;
    const a = [pts[j][0] + norms[j][0] * h[j], pts[j][1] + norms[j][1] * h[j]];
    const b = [pts[i][0] + norms[i][0] * h[i], pts[i][1] + norms[i][1] * h[i]];
    inner.push(crossLines(a, dirs[j], b, dirs[i]) || b);
  }
  const sides = inner.map((p, i) => {
    const q = inner[(i + 1) % n], u = dirs[i], nn = norms[i];
    return { name: "e" + i, a: p[0] * u[0] + p[1] * u[1], b: q[0] * u[0] + q[1] * u[1], c: p[0] * nn[0] + p[1] * nn[1], u, n: nn,
             rotation: sideRotation(nn[0], nn[1]) };
  });
  const plan = { room: room.name, level: floor.level, interior: inner, doors: [], windows: [], sides };
  const ops = [...floor.doors.map((d) => ({ ...d, kind: "door" })), ...floor.windows.map((w) => ({ ...w, kind: "window" }))];
  for (let i = 0; i < n; i++) {
    const side = sides[i];
    for (const w of on[i]) {
      const wu = [(w.end[0] - w.start[0]) / w.length, (w.end[1] - w.start[1]) / w.length];
      for (const op of ops.filter((o) => o.wall === w.id)) {
        const c = op.position * w.length;
        const ts = [c - op.width / 2 - DOOR_MARGIN, c + op.width / 2 + DOOR_MARGIN]
          .map((u) => along(side, w.start[0] + wu[0] * u, w.start[1] + wu[1] * u)).sort((p, q) => p - q);
        const zone = sideZone(side, ts[0], ts[1], op.kind === "door" ? op.width + DOOR_MARGIN : WINDOW_DEPTH);
        if (op.kind === "door") plan.doors.push(zone); else plan.windows.push([zone, op.sill]);
      }
    }
  }
  return plan;
}

// ``walls``: the walls of the floor (model.js deriveWalls).
export function planRoom(floor, room, walls) {
  if (room.points) return planPolygon(floor, room, walls);
  const mine = walls.filter((w) => w.rooms.includes(room.name)).map((w) => [w, sideOf(w, room)]);
  const half = { south: floor.wall_thickness / 2, north: floor.wall_thickness / 2, west: floor.wall_thickness / 2, east: floor.wall_thickness / 2 };
  const seen = new Set();
  for (const [w, side] of mine) {
    if (!side) continue;
    half[side] = seen.has(side) ? Math.max(half[side], w.thickness / 2) : w.thickness / 2;
    seen.add(side);
  }
  const interior = [room.x + half.west, room.y + half.south, room.x + room.width - half.east, room.y + room.depth - half.north];
  const face = { south: interior[1], north: interior[3], west: interior[0], east: interior[2] };
  const plan = { room: room.name, level: floor.level, interior, doors: [], windows: [] };
  const ops = [...floor.doors.map((d) => ({ ...d, kind: "door" })), ...floor.windows.map((w) => ({ ...w, kind: "window" }))];
  for (const [w, side] of mine) {
    if (!side) continue;
    const inward = side === "south" || side === "west" ? 1 : -1;
    for (const op of ops.filter((o) => o.wall === w.id)) {
      const c = op.position * w.length, a = w.lo + c - op.width / 2 - DOOR_MARGIN, b = w.lo + c + op.width / 2 + DOOR_MARGIN;
      const reach = op.kind === "door" ? op.width + DOOR_MARGIN : WINDOW_DEPTH;
      const near = face[side], far = face[side] + inward * reach;
      const rect = side === "south" || side === "north" ? [a, Math.min(near, far), b, Math.max(near, far)] : [Math.min(near, far), a, Math.max(near, far), b];
      if (op.kind === "door") plan.doors.push(rect); else plan.windows.push([rect, op.sill]);
    }
  }
  return plan;
}

// Why the piece ``p`` does not fit in the plan with the ``others`` (null: it fits); the reasons
// of layout.RoomPlan.problem. A piece and the one it goes with (parent), and the pieces of a kitchen
// run, may share free space.
export function problem(plan, p, others = []) {
  const foot = footprint(p);
  if (!inside(foot, plan.interior)) return "it does not fit inside the room";
  for (const c of clearance(p)) if (!inside(c, plan.interior)) return "there is no free space in front of it";
  for (const rect of plan.doors) if (overlap(foot, rect)) return "it would block a door";
  for (const [rect, sill] of plan.windows) if (p.height > sill + 0.01 && overlap(foot, rect)) return "it would stand in front of a window";
  for (const [zone] of plan.blocked || []) {  // the stairs (stairs.js zones; app.js roomAt sets them)
    if (overlap(foot, zone)) return "it would be in the way of the stairs";
    if (clearance(p).some((c) => overlap(c, zone))) return "the stairs are in its free space";
  }
  for (const q of others) {
    if (q.id === p.id && q.room === p.room) continue;
    const what = spec(q.type).en;
    if (overlap(foot, footprint(q))) return `it would overlap the ${what}`;
    if ((p.parent && p.parent === q.id) || (q.parent && q.parent === p.id) || (RUN.includes(p.type) && RUN.includes(q.type))) continue;
    if (clearance(q).some((c) => overlap(foot, c))) return `it would stand in the free space of the ${what}`;
    if (clearance(p).some((c) => overlap(c, footprint(q)))) return `the ${what} is in its free space`;
  }
  return null;
}

// -- groups (layout.group / moved_group / group_problem / stays_with) --------------------------------

// A piece moved on its own stays in its parent's group while its footprint is this near the parent's.
export const GROUP_REACH = 0.6;

// The piece ``id`` of ``pieces`` (the pieces of one room) and the pieces that go with it: those whose
// parent is it, and theirs. The piece first, then the others in the order of ``pieces``.
export function group(pieces, id) {
  const head = pieces.find((p) => p.id === id);
  if (!head) return [];
  const ids = new Set([head.id]), todo = [head.id];
  while (todo.length) {
    const parent = todo.pop();
    for (const p of pieces) if (p.parent && p.parent === parent && !ids.has(p.id)) { ids.add(p.id); todo.push(p.id); }
  }
  return [head, ...pieces.filter((p) => ids.has(p.id) && p.id !== head.id)];
}

// The group of ``piece`` moved together: ``piece`` to (x, y) turned to ``rot``; the others keep their
// place and angle relative to it (turned around its new centre by the turn of ``piece``).
export function movedGroup(pieces, piece, x, y, rot) {
  rot = rotation(rot);
  const by = rotation(rot - piece.rotation);
  return group(pieces, piece.id).map((q) => {
    if (q.id === piece.id) return { ...q, x: r4(x), y: r4(y), rotation: rot, auto: false };
    const [ox, oy] = turn(q.x - piece.x, q.y - piece.y, by);
    return { ...q, x: r4(x + ox), y: r4(y + oy), rotation: rotation(q.rotation + by), auto: false };
  });
}

// Why a moved group does not fit with the ``others`` (the pieces of the room; the group's own are
// skipped: they keep their places among themselves); null: it fits. All or nothing.
export function groupProblem(plan, moved, others = []) {
  const ids = new Set(moved.map((p) => p.id)), rest = others.filter((q) => !ids.has(q.id));
  for (let i = 0; i < moved.length; i++) {
    const why = problem(plan, moved[i], rest);
    if (why) return i === 0 ? why : `its ${spec(moved[i].type).en}: ${why}`;
  }
  return null;
}

// Is ``child`` (moved on its own) still near enough to ``parent`` to stay in its group.
export function staysWith(parent, child) {
  const a = GROUP_REACH;
  return overlap(footprint(child), localRect(parent.x, parent.y, parent.rotation, -parent.width / 2 - a, -parent.depth / 2 - a,
                                             parent.width / 2 + a, parent.depth / 2 + a));
}

// Move ``piece`` and its group within its room (``roomPieces``: the pieces of that room) to (x, y)
// turned ``rot`` (edits.move_furniture): {moved: the group's pieces, the piece first; problem (null:
// it fits); leaves: the parent it no longer goes with (moved on its own, away from it), or null}.
export function moveInRoom(plan, roomPieces, piece, x, y, rot) {
  const moved = movedGroup(roomPieces, piece, x, y, rot);
  const problem = groupProblem(plan, moved, roomPieces);
  const parent = piece.parent ? roomPieces.find((q) => q.id === piece.parent) : null;
  return { moved, problem, leaves: parent && !staysWith(parent, moved[0]) ? parent : null };
}

// Snap a centre to the STEP grid (or, from ``origin``, the move: a piece keeps its place off the grid),
// and the sides of a piece onto the walls they are near (within ``reach`` metres): [x, y].
export function snapPiece(plan, p, x, y, reach = 0.25, origin = null) {
  if (origin) { x = origin[0] + Math.round((x - origin[0]) / STEP) * STEP; y = origin[1] + Math.round((y - origin[1]) / STEP) * STEP; }
  else { x = Math.round(x / STEP) * STEP; y = Math.round(y / STEP) * STEP; }
  if (plan.sides) {  // a polygon room: onto the nearest wall (any angle), then onto a second one across it (a corner)
    let used = null;
    for (let k = 0; k < 2; k++) {
      const foot = corners(footprint({ ...p, x, y }));
      let best = null;
      for (const s of plan.sides) {
        if (used && Math.abs(s.n[0] * used.n[0] + s.n[1] * used.n[1]) > 0.99) continue;
        const ts = foot.map(([px, py]) => along(s, px, py));
        if (Math.max(...ts) < s.a || Math.min(...ts) > s.b) continue;
        const d = Math.min(...foot.map(([px, py]) => px * s.n[0] + py * s.n[1] - s.c));
        if (Math.abs(d) < reach && (!best || Math.abs(d) < Math.abs(best.d))) best = { s, d };
      }
      if (!best) break;
      x += best.s.n[0] * (GAP - best.d); y += best.s.n[1] * (GAP - best.d);
      used = best.s;
    }
    return [r4(x), r4(y)];
  }
  const moved = { ...p, x, y };
  const [a, b, c, d] = bbox(footprint(moved)), [ix0, iy0, ix1, iy1] = plan.interior;
  if (Math.abs(a - ix0) < reach) x += ix0 + GAP - a; else if (Math.abs(ix1 - c) < reach) x -= c - (ix1 - GAP);
  if (Math.abs(b - iy0) < reach) y += iy0 + GAP - b; else if (Math.abs(iy1 - d) < reach) y -= d - (iy1 - GAP);
  return [r4(x), r4(y)];
}

// The rotation a piece against a wall takes near (x, y): its back to the nearest wall.
export function facing(plan, x, y) {
  if (plan.sides) return plan.sides.reduce((best, s) => (sideDistance(s, x, y) < sideDistance(best, x, y) - 1e-9 ? s : best)).rotation;
  const [x0, y0, x1, y1] = plan.interior;
  const d = { south: y - y0, north: y1 - y, west: x - x0, east: x1 - x };
  return ROTATION[SIDES.reduce((best, s) => (d[s] < d[best] - 1e-9 ? s : best), "south")];
}

// A ray (origin o, direction d, model coordinates) against the boxes of the pieces: {piece, t} or null.
export function pickPiece(pieces, o, dir, rayBox) {
  let best = null;
  for (const p of pieces) {
    const z0 = p.z || 0, z1 = z0 + Math.max(p.height, 0.3);
    let t;
    if (rightAngle(p.rotation)) {
      const [a, b, c, d] = footprint(p);
      t = rayBox(o, dir, [a, b, z0], [c, d, z1]);
    } else {  // in the frame of the piece
      const lo = turn(o[0] - p.x, o[1] - p.y, -p.rotation), ld = turn(dir[0], dir[1], -p.rotation);
      t = rayBox([lo[0], lo[1], o[2]], [ld[0], ld[1], dir[2]], [-p.width / 2, -p.depth / 2, z0], [p.width / 2, p.depth / 2, z1]);
    }
    if (t !== null && (best === null || t < best.t)) best = { piece: p, t };
  }
  return best;
}
