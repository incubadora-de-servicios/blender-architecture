// The look of the 3D view: small textures painted on a <canvas> when the page opens (no image
// files), grey-ish so that the colours of each style (PALETTES) tint them. Our own stylised look:
// soft colours, stone courses, rows of roof tiles, planks; one texture spans SPAN metres.

import * as THREE from "three";
import { MATERIALS as FURNITURE, FINISH, STYLES } from "./furniture.js";

export const SPAN = { plaster: 2, stone: 2, roof: 2, timber: 2, floor: 2, door: 1, ground: 8, pad: 3, path: 2, pathstone: 1, plinth: 2, trim: 1 };

export const PALETTES = {
  cottage: { plaster: "#f2e7d3", stone: "#cdbfa6", trim: "#efe8dc", timber: "#7d5b3f", roof: "#b9674c", ridge: "#8f4c3a",
             frame: "#f6f1e8", door: "#6e9277", floor: "#be9166", plinth: "#aaa091" },
  medieval: { plaster: "#e7dccb", stone: "#c2b7a4", trim: "#d8cebd", timber: "#5d4532", roof: "#6d727b", ridge: "#585c65",
              frame: "#5d4532", door: "#6c4b31", floor: "#9f7952", plinth: "#9f9686" },
  fantasy: { plaster: "#ead3e4", stone: "#c9c1d2", trim: "#f4ead9", timber: "#5a3b56", roof: "#4469b4", ridge: "#30508e",
             frame: "#2f8079", door: "#b8423c", floor: "#b98b62", plinth: "#9d94ab" },
  modern: { plaster: "#f5f4f0", stone: "#d2ccc1", trim: "#e9e7e2", timber: "#c9a47c", roof: "#4b5158", ridge: "#3c4146",
            frame: "#30353a", door: "#c9a47c", floor: "#d8c5a7", plinth: "#8f9398" },
};
export const NATURE = { ground: "#a9c983", pad: "#ddd4c0", path: "#b89f7c", pathstone: "#d2c9b8", glass: "#a9cde0",
                        leaves: ["#7fae5b", "#8fbb62", "#6f9f55", "#9cc06a"], pine: "#5e8b56", trunk: "#7a5a42" };

function rng(seed) {
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

function canvas(size = 256) {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  return [c, c.getContext("2d")];
}

function speckle(ctx, size, r, count, alpha, light = 255, dark = 0) {
  for (let i = 0; i < count; i++) {
    const v = r() < 0.5 ? dark : light;
    ctx.fillStyle = `rgba(${v},${v},${v},${alpha * r()})`;
    const s = 1 + r() * 2.5;
    ctx.fillRect(r() * size, r() * size, s, s);
  }
}

function paint(kind) {
  const r = rng(kind.length * 977 + 13);
  const [c, x] = canvas(kind === "ground" ? 512 : 256);
  const S = c.width;
  x.fillStyle = "#e9e9e9";
  x.fillRect(0, 0, S, S);
  if (kind === "stone" || kind === "plinth") {
    // courses of stones of random length, with mortar between them
    x.fillStyle = "#c8c8c8";
    x.fillRect(0, 0, S, S);
    const rows = kind === "plinth" ? 6 : 8;
    for (let row = 0, y = 0; row < rows; row++) {
      const h = S / rows;
      for (let px = -r() * 40; px < S;) {
        const w = 30 + r() * 46, g = 215 + r() * 40 | 0;
        x.fillStyle = `rgb(${g},${g - 4},${g - 10})`;
        roundRect(x, px + 2, y + 2, w - 4, h - 4, 7);
        x.fillStyle = "rgba(255,255,255,0.18)";
        roundRect(x, px + 4, y + 3, w - 10, (h - 6) * 0.35, 5);
        px += w;
      }
      y += h;
    }
    speckle(x, S, r, 1600, 0.12);
  } else if (kind === "roof") {
    // rows of tiles: a shadow under each row, staggered seams
    const rows = 9, h = S / rows;
    for (let row = 0; row < rows; row++) {
      const y = row * h, off = (row % 2) * 18;
      const grad = x.createLinearGradient(0, y, 0, y + h);
      grad.addColorStop(0, "#f2f2f2"); grad.addColorStop(0.75, "#d6d6d6"); grad.addColorStop(1, "#9a9a9a");
      x.fillStyle = grad;
      x.fillRect(0, y, S, h);
      x.fillStyle = "rgba(0,0,0,0.22)";
      for (let px = off; px < S + 36; px += 36) x.fillRect(px + (r() - 0.5) * 3, y, 2, h);
    }
    speckle(x, S, r, 900, 0.1);
  } else if (kind === "timber" || kind === "floor" || kind === "door") {
    const n = kind === "door" ? 5 : 8, w = S / n;
    for (let i = 0; i < n; i++) {
      const g = 205 + r() * 45 | 0;
      x.fillStyle = `rgb(${g},${g},${g})`;
      x.fillRect(i * w, 0, w, S);
      x.strokeStyle = "rgba(0,0,0,0.08)";
      for (let k = 0; k < 6; k++) {
        x.beginPath();
        const gx = i * w + r() * w;
        x.moveTo(gx, 0); x.bezierCurveTo(gx + 6, S / 3, gx - 6, (2 * S) / 3, gx + r() * 4, S);
        x.stroke();
      }
      x.fillStyle = "rgba(0,0,0,0.35)";
      x.fillRect(i * w, 0, 2, S);
      if (kind === "floor") x.fillRect(i * w, (r() * S) | 0, w, 2);
    }
  } else if (kind === "ground") {
    for (let i = 0; i < 260; i++) {  // soft patches
      const g = 200 + r() * 55 | 0;
      x.fillStyle = `rgba(${g},${g},${g},0.25)`;
      x.beginPath(); x.arc(r() * S, r() * S, 10 + r() * 40, 0, Math.PI * 2); x.fill();
    }
    x.strokeStyle = "rgba(60,60,60,0.12)";
    for (let i = 0; i < 2600; i++) {  // blades
      const px = r() * S, py = r() * S;
      x.beginPath(); x.moveTo(px, py); x.lineTo(px + (r() - 0.5) * 3, py - 3 - r() * 4); x.stroke();
    }
  } else if (kind === "pad" || kind === "path") {
    speckle(x, S, r, kind === "pad" ? 5000 : 3000, 0.3, 255, 90);
  } else {  // plaster, trim, pathstone
    speckle(x, S, r, 2400, 0.07, 255, 120);
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  t.repeat.set(1 / SPAN[kind], 1 / SPAN[kind]);
  return t;
}

function roundRect(x, px, py, w, h, rad) {
  x.beginPath();
  x.roundRect ? x.roundRect(px, py, w, h, rad) : x.rect(px, py, w, h);
  x.fill();
}

// The materials of the view: {name: MeshStandardMaterial}; ``restyle`` sets the colours of a style.
export function materials() {
  const out = {};
  const textured = ["plaster", "stone", "trim", "timber", "floor", "roof", "door", "plinth", "ground", "pad", "path", "pathstone"];
  for (const name of textured) {
    out[name] = new THREE.MeshStandardMaterial({ map: paint(name), roughness: 0.92, metalness: 0 });
  }
  out.ridge = new THREE.MeshStandardMaterial({ roughness: 0.85 });
  out.frame = new THREE.MeshStandardMaterial({ roughness: 0.7 });
  out.glass = new THREE.MeshStandardMaterial({ color: NATURE.glass, roughness: 0.08, metalness: 0.1, transparent: true,
                                              opacity: 0.55, depthWrite: false });
  // the floors under the one being drawn (the floor selector): see-through
  out.ghost = new THREE.MeshStandardMaterial({ color: "#9fb4c8", roughness: 0.9, transparent: true, opacity: 0.28,
                                              depthWrite: false });
  for (const k of ["ground", "pad", "path", "pathstone"]) out[k].color.set(NATURE[k]);
  // the furniture (furniture.js MATERIALS): flat colours, "f_<key>"; the keys of a style
  // ("modern_wood"...) take the finish of their base key unless FINISH says otherwise
  for (const [k, color] of Object.entries(FURNITURE)) {
    const pre = k.split("_")[0], base = STYLES.includes(pre) ? k.slice(pre.length + 1) : k;
    const [roughness, metalness] = FINISH[k] ?? [base === "ceramic" || base === "top" ? 0.35 : base === "metal" ? 0.4 : 0.85,
                                                base === "metal" ? 0.6 : 0];
    out["f_" + k] = k === "glass"
      ? new THREE.MeshStandardMaterial({ color, roughness: 0.08, metalness: 0.1, transparent: true, opacity: 0.4, depthWrite: false })
      : new THREE.MeshStandardMaterial({ color, roughness, metalness });
  }
  return out;
}

export function restyle(mats, style) {
  const p = PALETTES[style] || PALETTES.cottage;
  for (const [k, v] of Object.entries(p)) if (mats[k]) mats[k].color.set(v);
}

// The background: a soft sky, lighter at the horizon.
export function sky() {
  const [c, x] = canvas(256);
  const grad = x.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0, "#9cc4e4"); grad.addColorStop(0.55, "#cfe3ef"); grad.addColorStop(1, "#f3ead8");
  x.fillStyle = grad;
  x.fillRect(0, 0, 256, 256);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
