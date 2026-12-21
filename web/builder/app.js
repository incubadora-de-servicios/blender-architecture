// The 3D view of the web page: build the house with the mouse, at the frame rate of the browser.
//
//   gesture ──▶ preview (model.js: a copy of the house changed as the server will change it,
//               meshed by mesh.js every frame)
//   release ──▶ POST api/build {commands} ──▶ web/gateway.py ──▶ MCP server POST /human
//               {"builder"} ──▶ the executor (validated, all or nothing, one undo step)
//           ◀── the canonical house (or why not: the view snaps back and says it)
//               and the editor's Blender rebuilds it through the live link, as for any tool
//   GET api/house?since=<version> every 1.5 s: what an agent, the command box or Blender changed.
//
// Mouse: left = build (drag the ground: a room; drag a wall: move it; drag a room's floor: move
// the room; drag a window or a door: slide it; drag the roof: its pitch; click: select, Delete
// removes); tools window / door: click to place; tree: click the garden = a tree exactly there,
// click a tree = take it away; right = orbit, middle = pan, wheel = zoom.
// The interior (cutaway: no roof, the walls cut at CUT, one floor): drag a piece of furniture to
// move it (snapped to a 5 cm grid and onto the walls, red where it does not fit, into another room
// too), R turns it, Delete removes it - with its group (a bed with its nightstands); a room's
// palette adds pieces; "Amueblar" = auto_furnish.
// Stairs (stairs.js): the palette of a room adds one (recta, en L, en U, de caracol: add_stair, the
// server puts it where it fits); drag a stair to move it (5 cm steps, into another room of its floor
// too; red where it does not fit), R turns it, Delete removes it; the floor above shows its opening.
// Sounds (sound.js): one sfx(cue) per event - a gesture starts, its label changes (tick) or catches
// a line (snap), a change is made (its cue: cueOf(commands)) or refused, a rule warns; M mutes.

import * as THREE from "three";
import { OrbitControls } from "../vendor/three/OrbitControls.js";
import * as M from "./model.js";
import { CUT, boxEdges, buildHouse } from "./mesh.js";
import * as F from "./furniture.js";
import * as S from "./stairs.js";
import * as T from "./terrace.js";
import { NATURE, materials, restyle, sky } from "./textures.js";
import * as SITE from "./site.js";
import { proxy } from "./village.js";
import { cueOf, sfx, sound } from "./sound.js";

const POLL_MS = 1500;
// The badges of the problems (blender/model/rules.py): size on screen, colour per severity.
const BADGE = 0.05;
const SEVERITY = { error: ["#c8423a", "!"], warning: ["#e0a020", "!"], info: ["#3f7fc4", "i"] };
const toThree = ([x, y, z]) => new THREE.Vector3(x, z, -y);
const toModel = (v) => [v.x, -v.z, v.y];
// a site of many buildings (docs/MULTI_BUILDING.md): past this many other buildings, the ones
// farther than SITE_LOD metres from the camera are drawn as a proxy (#30's LOD)
const SITE_LOD_MIN = 40, SITE_LOD = 150;
const UP = new THREE.Vector3(0, 1, 0), ONE = new THREE.Vector3(1, 1, 1);
function geometryOf(p) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(p.positions, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(p.normals, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(p.uvs, 2));
  return g;
}

export class Builder {
  constructor(root, { onChange = () => {}, say = () => {} } = {}) {
    this.root = root;
    this.onChange = onChange;
    this.say = (a) => { if (a.error && !a.quiet) sfx("refuse"); say(a); };  // (every refusal said)
    this.house = null;
    this.version = null;
    this.env = null;
    this.tool = "build";
    this.roofShown = true;
    this.level = 0;  // the floor that drawing and selection work on
    this.view = null;  // the floor selector: null = the whole house (draw on the ground floor), or a level
    this.cutaway = false;  // the interior view: of the floor this.level
    this.pieces = [];
    this.interior = null;
    this.selection = null;
    this.drag = null;
    this.busy = false;
    this.dirty = true;
    this.frames = 0;
    this.benching = false;
    this.lastMesh = 0;
    this.scale = 1;  // of the pixel ratio (adapt)
    this.adaptive = !/[?&]adaptive=0/.test(location.search);
    // a site of many buildings: the server's "site" (null: a house alone) and the frame of the
    // active building in the site (the view draws everything in its coordinates)
    this.site = null;
    this.frame = SITE.frame(null);
    this.setup();
    this.listen();
    this.loop();
  }

  // -- scene -------------------------------------------------------------------------------------

  setup() {
    const r = (this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" }));
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFShadowMap;  // (PCFSoftShadowMap is gone in r187; radius softens it)
    r.toneMapping = THREE.AgXToneMapping;
    r.toneMappingExposure = 1.15;
    this.root.prepend(r.domElement);
    r.domElement.className = "gl";
    const scene = (this.scene = new THREE.Scene());
    scene.background = sky();
    scene.fog = new THREE.Fog(0xe9e6d6, 60, 170);
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.1, 500);
    this.camera.position.set(-14, 13, 16);
    const c = (this.controls = new OrbitControls(this.camera, r.domElement));
    c.enableDamping = true;
    c.dampingFactor = 0.12;
    c.mouseButtons = { LEFT: null, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.ROTATE };
    c.maxPolarAngle = Math.PI * 0.47;
    c.minDistance = 4;
    c.maxDistance = 120;
    c.addEventListener("change", () => (this.dirty = true));
    scene.add(new THREE.HemisphereLight(0xf2f5ff, 0x8a9a6a, 1.25));
    const sun = (this.sun = new THREE.DirectionalLight(0xfff1dc, 2.6));
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.bias = -0.0004;
    sun.shadow.radius = 3;
    sun.shadow.normalBias = 0.03;
    scene.add(sun, sun.target);
    this.mats = materials();
    this.group = new THREE.Group();
    scene.add(this.group);
    this.trees = new THREE.Group();
    scene.add(this.trees);
    this.overlay = new THREE.Group();
    scene.add(this.overlay);
    this.marks = new THREE.Group();  // a badge over every problem of the house
    scene.add(this.marks);
    this.others = new THREE.Group();  // the other buildings of a site (instanced per house)
    scene.add(this.others);
    this.siteMarks = new THREE.Group();  // the outline of the active building (and of a move)
    scene.add(this.siteMarks);
    this.controls.addEventListener("change", () => this.siteLod());
    this.problems = null;
    this.raycaster = new THREE.Raycaster();
    this.label = document.createElement("div");
    this.label.className = "dims";
    this.root.append(this.label);
    this.resize();
    new ResizeObserver(() => this.resize()).observe(this.root);
  }

  resize() {
    const w = this.root.clientWidth || 1, h = this.root.clientHeight || 1;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2) * this.scale);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.dirty = true;
  }

  loop() {
    requestAnimationFrame((now) => this.loop(now));
    const moved = this.controls.update();
    if (this.pendingPreview) {
      this.show(this.pendingPreview.house, this.pendingPreview.env, true, this.pendingPreview.roof, this.pendingPreview.pieces);
      this.pendingPreview = null;
    }
    if (moved || this.dirty || this.benching) {
      this.renderer.render(this.scene, this.camera);
      this.frames++;
      this.adapt(performance.now());
      this.dirty = false;
      if (this.label.dataset.at) this.placeLabel();
    }
  }

  // Adaptive resolution: while frames come one after the other (orbit, drag), if they take more
  // than 40 ms (a machine without a GPU: WebGL on the CPU), draw fewer pixels, down to half.
  adapt(now) {
    const dt = now - (this.lastFrame || now);
    this.lastFrame = now;
    if (!this.adaptive || dt <= 0 || dt > 1000) { this.slow = 0; this.avg = 0; return; }  // a pause
    this.avg = this.avg ? this.avg * 0.8 + dt * 0.2 : dt;
    this.slow = this.avg > 40 ? (this.slow || 0) + 1 : 0;
    if (this.slow >= 10 && this.scale > 0.5) {
      this.scale = Math.max(0.5, Math.round((this.scale - 0.15) * 100) / 100);
      this.slow = 0;
      this.resize();
    }
  }

  // The house (or a preview of it) as meshes: one mesh per material.
  show(house, env = this.env, preview = false, roof = true, pieces = this.pieces) {
    const t0 = performance.now();
    restyle(this.mats, house.house.style);
    const built = buildHouse(house, env, { roof: this.roofShown && roof, level: this.view, pieces,
                                           cut: this.cutaway ? CUT : null, top: this.cutaway ? this.level : undefined });
    for (const child of [...this.group.children]) {
      child.geometry.dispose();
      this.group.remove(child);
    }
    for (const [name, p] of Object.entries(built.parts)) {
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.BufferAttribute(p.positions, 3));
      geo.setAttribute("normal", new THREE.BufferAttribute(p.normals, 3));
      geo.setAttribute("uv", new THREE.BufferAttribute(p.uvs, 2));
      const mesh = new THREE.Mesh(geo, this.mats[name]);
      mesh.castShadow = !["ground", "pad", "path", "glass", "ghost", "f_glass"].includes(name);
      mesh.receiveShadow = !["glass", "ghost", "f_glass"].includes(name);
      this.group.add(mesh);
    }
    if (!preview || env !== this.shownEnv) this.plant(built.trees);
    this.shownEnv = env;
    this.walls = built.walls;
    this.shown = house;
    this.fitSun(built.box);
    this.lastMesh = performance.now() - t0;
    this.dirty = true;
  }

  // Trees as instances: a trunk and a crown (round or pine), where layout.py puts them.
  plant(trees) {
    for (const child of [...this.trees.children]) this.trees.remove(child);
    if (!trees.length) return;
    this.treeGeo ||= {
      trunk: new THREE.CylinderGeometry(0.12, 0.2, 1.7, 7).translate(0, 0.85, 0),
      round: new THREE.IcosahedronGeometry(1.35, 1).translate(0, 2.55, 0),
      pine: new THREE.ConeGeometry(1.15, 3.0, 8).translate(0, 2.6, 0),
    };
    this.treeMat ||= {
      trunk: new THREE.MeshStandardMaterial({ color: NATURE.trunk, roughness: 1 }),
      leaves: new THREE.MeshStandardMaterial({ roughness: 0.95, flatShading: true }),
    };
    const kinds = { trunk: trees, round: trees.filter((t) => t.kind !== "tree_pine"), pine: trees.filter((t) => t.kind === "tree_pine") };
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), color = new THREE.Color();
    for (const [kind, list] of Object.entries(kinds)) {
      if (!list.length) continue;
      const mesh = new THREE.InstancedMesh(this.treeGeo[kind], kind === "trunk" ? this.treeMat.trunk : this.treeMat.leaves, list.length);
      list.forEach((t, i) => {
        const k = t.scale * (t.kind === "tree_round_b" ? 1.12 : 1);
        q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), t.rotation);
        m.compose(toThree([t.x, t.y, 0]), q, s.set(k, k * (kind === "round" ? 0.92 : 1), k));
        mesh.setMatrixAt(i, m);
        if (kind !== "trunk") mesh.setColorAt(i, color.set(kind === "pine" ? NATURE.pine : NATURE.leaves[i % NATURE.leaves.length]));
      });
      mesh.castShadow = mesh.receiveShadow = true;
      this.trees.add(mesh);
    }
  }

  fitSun(box) {
    const [min, max] = box;
    const c = toThree([(min[0] + max[0]) / 2, (min[1] + max[1]) / 2, 0]);
    const r = Math.max(max[0] - min[0], max[1] - min[1], max[2]) * 0.9 + 6;
    this.sun.target.position.copy(c);
    this.sun.position.copy(c).add(new THREE.Vector3(-0.55, 0.9, 0.45).normalize().multiplyScalar(r * 2.2));
    const cam = this.sun.shadow.camera;
    cam.left = cam.bottom = -r;
    cam.right = cam.top = r;
    cam.near = 0.5;
    cam.far = r * 5;
    cam.updateProjectionMatrix();
    if (!this.framed) {  // the first house: look at it
      this.framed = true;
      this.controls.target.copy(c).add(new THREE.Vector3(0, 1.4, 0));
      const d = Math.max(max[0] - min[0], max[1] - min[1]) * 1.25 + 9;
      this.camera.position.copy(this.controls.target).add(new THREE.Vector3(-0.62, 0.55, 0.75).normalize().multiplyScalar(d));
    }
  }

  // -- the house from the server ----------------------------------------------------------------

  async api(path, body = null) {
    const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
    let data;
    try { data = await r.json(); } catch (e) { data = { error: `HTTP ${r.status}` }; }
    if (!r.ok && !data.error) data.error = `HTTP ${r.status}`;
    return data;
  }

  take(data) {
    // (after the house is taken: the style and roof buttons read this.house)
    const changed = () => { if (data.history) this.onChange({ history: data.history, summary: data.summary, agent: data.agent }); };
    if (!data.house) { changed(); return false; }
    // the frame of the view: the active building's; when it changes (another building chosen,
    // the active one moved or turned, a building added or the last but one removed) the camera
    // keeps its place on the site
    const site = data.site || null;
    let next = SITE.frame(null), inOld = next;
    if (site) next = inOld = SITE.frame(site.buildings.find((b) => b.id === site.active));
    else if (this.site) {  // a house again: the building left was somewhere on the old site
      const was = this.site.buildings.find((b) => b.name === data.house.house.name);
      if (was) inOld = SITE.frame(was);
    }
    if (this.house) this.refit(this.frame, inOld);
    const changedSite = JSON.stringify(site) !== JSON.stringify(this.site);
    this.frame = next;
    this.site = site;
    this.house = data.house;
    this.version = data.version;
    this.env = data.environment;
    this.interior = data.interior || null;
    this.pieces = this.interior ? this.interior.rooms.flatMap((r) => r.pieces) : [];
    if (this.view !== null && !M.floorAt(this.house, this.view)) this.view = null;
    this.level = this.view ?? 0;
    this.root.dispatchEvent(new CustomEvent("view", { detail: this.view }));  // the floor buttons
    this.selection = this.selection && this.find(this.selection);
    if (!this.drag) this.show(this.house, this.env);
    this.outline();
    if (data.problems) this.mark(data.problems);
    if (changedSite || !this.site) this.drawSite(); else this.markActive();
    this.root.dispatchEvent(new CustomEvent("site", { detail: this.siteInfo() }));
    changed();
    return true;
  }

  // -- a site of many buildings (docs/MULTI_BUILDING.md) ----------------------------------------

  // The camera (and what it looks at) from the coordinates of frame f0 to those of f1 (both in
  // the same site): it stays where it is on the site.
  refit(f0, f1) {
    if (Math.abs(f0.x - f1.x) < 1e-9 && Math.abs(f0.y - f1.y) < 1e-9 && Math.abs(f0.r - f1.r) < 1e-12) return;
    for (const v of [this.camera.position, this.controls.target]) v.copy(toThree(SITE.toLocal(f1, SITE.toWorld(f0, toModel(v)))));
    this.controls.update();
    this.dirty = true;
  }

  siteInfo() {
    if (!this.site) return { count: 1, active: "b1", buildings: [{ id: "b1", name: this.house ? this.house.house.name : "" }] };
    return { count: this.site.buildings.length, active: this.site.active,
             buildings: this.site.buildings.map((b) => ({ id: b.id, name: b.name })) };
  }

  styleMats(style) {
    this.matsBy ||= {};
    if (!this.matsBy[style]) { this.matsBy[style] = materials(); restyle(this.matsBy[style], style); }
    return this.matsBy[style];
  }

  // The other buildings: each distinct house meshed once (mesh.js), one InstancedMesh per
  // material with an instance per building, placed in the active building's coordinates.
  drawSite() {
    for (const c of [...this.others.children]) this.others.remove(c);
    this.otherAt = [];
    this.siteGeo ||= new Map();
    if (!this.site) {
      for (const parts of this.siteGeo.values()) for (const p of parts.full.concat(parts.far)) p.geo.dispose();
      this.siteGeo.clear();
      this.markActive();
      return;
    }
    const a = this.site.buildings.find((b) => b.id === this.site.active);
    const byKey = new Map();
    for (const b of this.site.buildings) {
      const entry = this.site.houses[b.key];
      if (b.id === this.site.active || !entry) continue;
      const o = { id: b.id, name: b.name, key: b.key, rel: SITE.relative(a, b), house: entry.house, meshes: [] };
      o.matrix = new THREE.Matrix4().compose(toThree([o.rel.x, o.rel.y, 0]), new THREE.Quaternion().setFromAxisAngle(UP, o.rel.r), ONE);
      o.centre = toThree([...SITE.toLocal(SITE.frame(a), b.centre), 0]);
      this.otherAt.push(o);
      if (!byKey.has(b.key)) byKey.set(b.key, []);
      byKey.get(b.key).push(o);
    }
    for (const key of [...this.siteGeo.keys()]) {
      if (byKey.has(key)) continue;
      for (const p of this.siteGeo.get(key).full.concat(this.siteGeo.get(key).far)) p.geo.dispose();
      this.siteGeo.delete(key);
    }
    this.siteGroups = [];
    for (const [key, list] of byKey) {
      let parts = this.siteGeo.get(key);
      if (!parts) {
        const entry = this.site.houses[key];
        const built = buildHouse(entry.house, { roof: entry.roof }, { ground: false });
        const mats = this.styleMats(entry.house.house.style);
        const px = proxy(entry.house);
        parts = { full: Object.entries(built.parts).map(([name, p]) => ({ name, geo: geometryOf(p), mat: mats[name] })),
                  far: [{ name: "plaster", geo: px.walls, mat: mats.plaster }, { name: "roof", geo: px.roof, mat: mats.roof }] };
        this.siteGeo.set(key, parts);
      }
      const make = (p, far) => {
        const im = new THREE.InstancedMesh(p.geo, p.mat, list.length);
        im.castShadow = !far && !["glass", "ghost"].includes(p.name);
        im.receiveShadow = !["glass"].includes(p.name);
        im.frustumCulled = false;
        im.userData.ids = [];
        this.others.add(im);
        return im;
      };
      this.siteGroups.push({ list, full: parts.full.map((p) => make(p, false)), far: parts.far.map((p) => make(p, true)) });
    }
    this.lastLod = null;
    this.siteLod(true);
    this.markActive();
  }

  // Full detail near the camera, the proxy far (only with many buildings): instance matrices.
  siteLod(force = false) {
    if (!this.siteGroups || !this.site) return;
    const cam = this.camera.position;
    if (!force && (this.otherAt.length <= SITE_LOD_MIN || (this.lastLod && this.lastLod.distanceTo(cam) < 4))) return;
    this.lastLod = cam.clone();
    const lod = this.otherAt.length > SITE_LOD_MIN;
    for (const g of this.siteGroups) {
      let n = 0, f = 0;
      for (const o of g.list) {
        const near = !lod || cam.distanceTo(o.centre) <= SITE_LOD;
        const meshes = near ? g.full : g.far, i = near ? n++ : f++;
        o.meshes = meshes.map((im) => [im, i]);
        for (const im of meshes) { im.setMatrixAt(i, o.matrix); im.userData.ids[i] = o.id; }
      }
      for (const im of g.full) { im.count = n; im.instanceMatrix.needsUpdate = true; im.computeBoundingSphere(); }
      for (const im of g.far) { im.count = f; im.instanceMatrix.needsUpdate = true; im.computeBoundingSphere(); }
    }
    this.dirty = true;
  }

  // The outline of the active building on the ground (gold), and of a building being moved.
  markActive(moving = null) {
    for (const c of [...this.siteMarks.children]) { c.geometry.dispose(); this.siteMarks.remove(c); }
    if (!this.site || !this.house) return;
    const loop = (pts, color) => {
      const g = new THREE.BufferGeometry().setFromPoints([...pts, pts[0]].map(([x, y]) => toThree([x, y, 0.06])));
      const line = new THREE.Line(g, new THREE.LineBasicMaterial({ color, depthTest: false }));
      line.renderOrder = 10;
      this.siteMarks.add(line);
    };
    const [x0, y0, x1, y1] = SITE.footprint(this.house), m = 0.6;
    loop(SITE.corners([x0 - m, y0 - m, x1 + m, y1 + m]), 0xf0a800);
    if (moving) {
      const { house, rel, delta } = moving;
      const [a0, b0, a1, b1] = SITE.footprint(house);
      const f = { x: rel.x + delta[0], y: rel.y + delta[1], r: rel.r };
      loop(SITE.corners([a0 - m, b0 - m, a1 + m, b1 + m]).map((p) => SITE.toWorld(f, p)), 0x2f7fd0);
    }
    this.dirty = true;
  }

  // The building under the pointer (another one than the active): {kind: "building", id, t, point}.
  pickBuilding(event) {
    if (!this.site || !this.others.children.length) return null;
    this.ray(event);
    for (const h of this.raycaster.intersectObjects(this.others.children, false)) {
      if (h.instanceId == null || h.instanceId >= h.object.count) continue;
      const id = h.object.userData.ids[h.instanceId];
      if (id) return { kind: "building", id, t: h.distance, point: toModel(h.point) };
    }
    return null;
  }

  // While a building is dragged: its instances (or the active one's outline) moved by delta.
  previewBuilding(id, delta) {
    const o = this.otherAt.find((b) => b.id === id);
    if (o) {
      const m = new THREE.Matrix4().makeTranslation(toThree([delta[0], delta[1], 0])).multiply(o.matrix);
      for (const [im, i] of o.meshes) { im.setMatrixAt(i, m); im.instanceMatrix.needsUpdate = true; }
      this.markActive({ house: o.house, rel: o.rel, delta });
    } else {
      this.markActive({ house: this.house, rel: { x: 0, y: 0, r: 0 }, delta });
    }
  }

  setActive(id) { return this.commit([{ action: "set_active_building", building: id }], { what: "edificio " + id }); }
  addBuilding(side = "east") { return this.commit([{ action: "add_building", side }], { what: "edificio" }); }
  copyBuilding(side = "east") {
    return this.commit([{ action: "add_building", copy: this.site ? this.site.active : "b1", side }], { what: "copia" });
  }
  removeBuilding() { return this.commit([{ action: "remove_building" }], { what: "edificio borrado" }); }
  rotateBuilding(by = 90) { return this.commit([{ action: "rotate_building", by }], { what: "giro " + by + "°" }); }

  async refresh() {
    if (this.drag || this.busy) return;
    const data = await this.api("api/house" + (this.version ? "?since=" + this.version : ""));
    if (data.error && !data.busy) { this.say({ error: data.error, quiet: true }); return; }
    if (!this.drag && !this.busy) this.take(data);
  }

  poll() {
    clearTimeout(this.timer);
    this.timer = setTimeout(async () => {
      try { if (!document.hidden) await this.refresh(); } catch (e) { /* the next poll */ }
      this.poll();
    }, POLL_MS);
  }

  // Send what the gesture made; show the canonical house, or snap back and say why.
  async commit(commands, { shift = null, what = "" } = {}) {
    this.busy = true;
    const t0 = performance.now();
    let data;
    try {
      data = await this.api("api/build", Array.isArray(commands) ? { commands } : commands);
    } catch (e) {
      data = { error: "no answer from the server: " + e };
    }
    this.busy = false;
    this.lastCommit = { ms: Math.round(performance.now() - t0), error: data.error || null, commands };
    if (data.error) {
      this.say({ error: data.error, what });
      if (!this.take(data) && this.house) this.show(this.house, this.env);  // snap back
      return false;
    }
    if (shift && (shift.dx || shift.dy) && !this.site) {  // the house moved to start at (0, 0): so does the camera
      // (in a site the building absorbs the shift: take() keeps the camera through its frame)
      const d = new THREE.Vector3(shift.dx, 0, -shift.dy);
      this.camera.position.add(d);
      this.controls.target.add(d);
    }
    this.take(data);
    sfx(...cueOf(commands));
    if (data.warnings && data.warnings.length) sfx("warning");
    this.say({ changes: data.changes, what, warnings: data.warnings });
    return true;
  }

  undo() { return this.commit({ undo: 1 }, { what: "↶" }); }
  redo() { return this.commit({ redo: 1 }, { what: "↷" }); }
  setStyle(style) { return this.commit([{ action: "modify_house", style }], { what: style }); }

  // -- pointer -> model --------------------------------------------------------------------------

  ray(event) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const p = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(p, this.camera);
    const { origin, direction } = this.raycaster.ray;
    return { o: toModel(origin), d: toModel(direction) };
  }

  pick(event) {
    if (!this.shown) return null;
    const { o, d } = this.ray(event);
    let house = this.shown, walls = null;
    if (this.cutaway) {  // what is drawn: the floors up to this one, the walls cut
      house = { ...house, floors: house.floors.filter((f) => f.level <= this.level) };
      walls = M.allWalls(house).map((w) => ({ ...w, height: Math.min(w.height, CUT) }));
    }
    const hit = M.pick(house, o, d, walls, { roofOn: this.tool === "build" && this.roofShown && !this.cutaway,
                                             level: this.view, roofFaces: this.env && this.env.roof });
    if (this.tool === "build" && (this.cutaway || !this.roofShown || this.view !== null)) {
      // the pieces drawn: those of the floor of the interior view / of the floor selector
      const one = this.cutaway ? this.level : this.view;
      const shown = one === null ? this.pieces : this.pieces.filter((p) => p.level === one);
      const piece = F.pickPiece(shown, o, d, M.rayBox);
      if (piece && (!hit || piece.t <= hit.t + 1e-6)) {
        return { kind: "piece", t: piece.t, piece: piece.piece, point: [o[0] + d[0] * piece.t, o[1] + d[1] * piece.t, o[2] + d[2] * piece.t] };
      }
      // the stairs of that floor (or of every floor)
      const stair = S.pickStair(S.placed(this.house).filter((pl) => one === null || pl.stair.from_level === one), o, d, M.rayBox);
      if (stair && (!hit || stair.t <= hit.t + 1e-6)) {
        return { kind: "stair", t: stair.t, stair: stair.stair, point: [o[0] + d[0] * stair.t, o[1] + d[1] * stair.t, o[2] + d[2] * stair.t] };
      }
    }
    return hit;
  }

  // Where the ray meets the horizontal plane z.
  onPlane(event, z) {
    const { o, d } = this.ray(event);
    if (Math.abs(d[2]) < 1e-9) return null;
    const t = (z - o[2]) / d[2];
    return t > 0 ? [o[0] + d[0] * t, o[1] + d[1] * t, z] : null;
  }

  // The screen position (CSS pixels in the page) of a model point: tests and labels.
  toScreen(p) {
    const v = toThree(p).project(this.camera);
    const rect = this.renderer.domElement.getBoundingClientRect();
    return [rect.left + ((v.x + 1) / 2) * rect.width, rect.top + ((1 - v.y) / 2) * rect.height];
  }

  listen() {
    const el = this.renderer.domElement;
    el.addEventListener("contextmenu", (e) => e.preventDefault());
    el.addEventListener("pointerdown", (e) => this.down(e));
    el.addEventListener("pointermove", (e) => this.move(e));
    el.addEventListener("pointerup", (e) => this.up(e));
    el.addEventListener("pointerleave", () => { if (!this.drag) this.hover(null); });
    el.addEventListener("dblclick", () => { if (this.tool === "poly" && this.polyPts && this.polyPts.length >= 3) this.polyClose(); });
    window.addEventListener("keydown", (e) => {
      if (e.target.closest && e.target.closest("input, textarea")) return;
      if (!this.root.offsetParent) return;  // the Blender tab is open
      if (this.polyPts && (e.key === "Enter" || e.key === "Backspace")) {
        e.preventDefault();
        if (e.key === "Enter") this.polyClose();
        else { this.polyPts.pop(); if (!this.polyPts.length) this.cancel(); else this.polyHover(null); }
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && this.selection) { e.preventDefault(); this.remove(); }
      else if ((e.key === "r" || e.key === "R") && !e.ctrlKey && !e.metaKey) { e.preventDefault(); this.rotate(); }
      else if (e.key === "Escape") { this.cancel(); this.select(null); }
      else if ((e.key === "m" || e.key === "M") && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); sound.toggle(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? this.redo() : this.undo(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); this.redo(); }
    });
  }

  down(e) {
    if (e.button !== 0 || !this.house || this.busy) return;
    if (this.tool === "poly") return this.polyClick(e);
    let hit = this.pick(e);
    // another building of the site, in front of what the active one has there
    const other = this.tool === "build" || this.tool === "building" ? this.pickBuilding(e) : null;
    if (other && (!hit || hit.kind === "ground" || other.t < hit.t)) hit = other;
    if (!hit) return;
    this.renderer.domElement.setPointerCapture(e.pointerId);
    this.drag = { hit, x: e.clientX, y: e.clientY, moved: false, result: null, tool: this.tool, ray: this.ray(e) };
    if (this.tool === "building") {  // Mover: drag a building (the active one or another)
      const id = hit.kind === "building" ? hit.id : hit.kind !== "ground" && this.site ? this.site.active : null;
      const start = this.onPlane(e, 0);
      if (!id || !start) { this.drag = null; this.say({ error: this.site ? "arrastra un edificio" : "solo hay un edificio", local: true }); return; }
      Object.assign(this.drag, { mode: "building", building: id, start, delta: [0, 0] });
      return;
    }
    if (hit.kind === "building") { this.drag.mode = "pick-building"; return; }
    if (this.tool === "cut") {  // a wall across a room, at any angle
      const p = this.onPlane(e, this.floorZ());
      if (!p) { this.drag = null; return; }
      this.drag.mode = "cut";
      this.drag.start = M.snapCorner(null, p, this.house, this.level, e.shiftKey).p;
      return;
    }
    if (this.tool !== "build") return;
    const z = hit.point[2];
    if (hit.kind === "ground") this.drag.mode = "draw";
    else if (hit.kind === "wall") this.drag.mode = "wall";
    else if (hit.kind === "window" || hit.kind === "door") this.drag.mode = "slide";
    else if (hit.kind === "roof") this.drag.mode = "pitch";
    else if (hit.kind === "room") this.drag.mode = "room";
    else if (hit.kind === "piece") { this.drag.mode = "piece"; this.drag.rotation = hit.piece.rotation; }
    else if (hit.kind === "stair") { this.drag.mode = "stair"; this.drag.rotation = hit.stair.rotation || 0; }
    this.drag.z = z;  // (a piece: the plane of the point it was grabbed by)
    this.drag.start = hit.kind === "ground" ? hit.point : this.onPlane(e, z) || hit.point;
  }

  move(e) {
    const drag = this.drag;
    if (!drag) return this.hover(e);
    if (!drag.moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4) return;
    if (!drag.moved && drag.mode !== "pick-building") sfx("draw");
    drag.moved = true;
    drag.last = { clientX: e.clientX, clientY: e.clientY };
    if (drag.mode === "pick-building") return;
    if (drag.mode === "building") {
      const p = this.onPlane(e, 0);
      if (!p) return;
      drag.delta = [Math.round((p[0] - drag.start[0]) * 10) / 10, Math.round((p[1] - drag.start[1]) * 10) / 10];
      this.previewBuilding(drag.building, drag.delta);
      this.showLabel(`${M.g(Math.hypot(...drag.delta))} m`, [p[0], p[1], 0.5]);
      sfx("tick", { key: this.label.textContent });
      return;
    }
    if (drag.tool !== "build" && drag.tool !== "cut") return;
    const p = this.onPlane(e, drag.mode === "draw" || drag.mode === "cut" ? this.floorZ() : drag.z);
    let result = null;
    if (drag.mode === "piece" && p) {
      result = this.movePiece(drag.hit.piece, drag.hit.piece.x + p[0] - drag.start[0], drag.hit.piece.y + p[1] - drag.start[1], drag.rotation, drag.turned);
    } else if (drag.mode === "stair" && p) {
      result = this.moveStair(drag.hit.stair, p[0] - drag.start[0], p[1] - drag.start[1], drag.rotation);
    } else if (drag.mode === "cut" && p) {
      const end = M.snapCorner(drag.start, p, this.house, this.level, e.shiftKey);
      result = M.cutRoom(this.house, drag.start, end.p, this.level);
      const len = Math.hypot(end.p[0] - drag.start[0], end.p[1] - drag.start[1]);
      result.text = `${M.g(len)} m${end.angle !== undefined ? ` · ${end.angle}°` : ""}${result.room ? " · " + result.room : ""}`;
      result.snapped = end.snapped === "corner";
      result.at = [(drag.start[0] + end.p[0]) / 2, (drag.start[1] + end.p[1]) / 2, this.floorZ() + 0.3];
      this.line([drag.start, end.p], !!result.problem);
    } else if (drag.mode === "draw" && p) {
      const rect = M.snapRect(drag.start, p, this.house, this.level);
      result = M.drawRoom(this.house, rect, this.level);
      result.problem = M.rectProblem(rect, this.house, this.level);
      result.rect = rect;
      result.text = `${M.g(rect.x1 - rect.x0)} × ${M.g(rect.y1 - rect.y0)} m`;
      result.at = [(rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2, this.floorZ() + 0.05];
    } else if (drag.mode === "wall" && p && drag.hit.wall.orient === "A") {
      // an angled wall: along its normal (the right of start -> end), in 5 cm steps
      const w = drag.hit.wall, ux = (w.end[0] - w.start[0]) / w.length, uy = (w.end[1] - w.start[1]) / w.length;
      const off = Math.round(((p[0] - drag.start[0]) * uy - (p[1] - drag.start[1]) * ux) / 0.05) * 0.05;
      result = Math.abs(off) < 1e-6 ? { idle: true } : M.moveWall(this.house, w, off);
      if (!result.idle) {
        const mid = M.wallPoint(w, w.length / 2);
        result.text = `${off >= 0 ? "+" : ""}${M.g(off)} m`;
        result.at = [mid[0] + uy * off, mid[1] - ux * off, w.base + w.height + 0.3];
      }
    } else if (drag.mode === "wall" && p) {
      const w = drag.hit.wall, axis = w.orient === "H" ? 1 : 0;
      const lines = M.edgeLines(this.house, w.level)[axis ? "ys" : "xs"].filter((v) => Math.abs(v - w.fixed) > 1e-6);
      const [to, line] = M.snap(w.fixed + p[axis] - drag.start[axis], lines);
      result = M.moveWall(this.house, w, to - w.fixed);
      result.snapped = line !== null;
      result.text = `${to - w.fixed >= 0 ? "+" : ""}${M.g(to - w.fixed)} m`;
      result.at = axis ? [(w.lo + w.hi) / 2, to, w.base + w.height + 0.3] : [to, (w.lo + w.hi) / 2, w.base + w.height + 0.3];
      if (Math.abs(to - w.fixed) < 1e-6) result = { idle: true };
    } else if (drag.mode === "room" && p) {
      const room = drag.hit.room;
      const { xs, ys } = M.edgeLines({ ...this.house, floors: this.house.floors.map((f) => ({ ...f, rooms: f.rooms.filter((r) => r.name !== room.name || f.level !== drag.hit.level) })) }, drag.hit.level);
      const dx0 = p[0] - drag.start[0], dy0 = p[1] - drag.start[1];
      // snap the nearest edge of the room to a line
      const sx = [M.snap(room.x + dx0, xs), M.snap(room.x + room.width + dx0, xs)];
      const sy = [M.snap(room.y + dy0, ys), M.snap(room.y + room.depth + dy0, ys)];
      const dx = sx[1][1] !== null && sx[0][1] === null ? sx[1][0] - room.x - room.width : sx[0][0] - room.x;
      const dy = sy[1][1] !== null && sy[0][1] === null ? sy[1][0] - room.y - room.depth : sy[0][0] - room.y;
      result = this.moveRoom(room, drag.hit.level, dx, dy);
      result.snapped = [...sx, ...sy].some((s) => s[1] !== null);
    } else if (drag.mode === "slide" && p) {
      const w = drag.hit.wall;
      const u = M.wallU(w, p);
      result = M.slideOpening(this.house, w, drag.hit.opening, u);
      if (result.same) result = { idle: true };
    } else if (drag.mode === "pitch") {
      const pitch = this.house.roof.pitch + (drag.y - e.clientY) * 0.15;
      result = M.setPitch(this.house, pitch);
      if (result.pitch === this.house.roof.pitch) result = { idle: true };
      else { result.text = `${result.pitch}°`; result.at = this.roofTop(result.preview); }
    }
    drag.result = result;
    if (!result || result.idle) {
      this.pendingPreview = { house: this.house, env: this.env };
      this.showLabel(null);
      this.guide(null);
      return;
    }
    // drawing or moving rooms and walls: no roof, the walls rise under the mouse
    if (result.pieces) this.pendingPreview = { house: this.house, env: this.env, roof: false, pieces: result.pieces };
    else if (result.preview) this.pendingPreview = { house: result.preview, env: this.env, roof: !["draw", "wall", "room", "stair"].includes(drag.mode) };
    this.showLabel(result.text ? (result.problem ? `${result.text} · ${result.problem}` : result.text) : result.problem, result.at, !!result.problem);
    sfx("tick", { key: this.label.textContent, snapped: result.rect ? result.rect.snapped > 0 : result.snapped });
    this.guide(result);
  }

  moveRoom(room, level, dx, dy) {
    dx = Math.round(dx * 1e5) / 1e5; dy = Math.round(dy * 1e5) / 1e5;
    if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) return { idle: true };
    const preview = M.clone(this.house);
    const f = M.floorAt(preview, level), r = f.rooms.find((x) => x.name === room.name);
    r.x = Math.round((r.x + dx) * 1e5) / 1e5; r.y = Math.round((r.y + dy) * 1e5) / 1e5;
    const other = f.rooms.find((o) => o !== r && M.overlaps({ x0: r.x, y0: r.y, x1: r.x + r.width, y1: r.y + r.depth }, o));
    const shift = M.shiftOf(preview);
    return { command: { action: "move_room", name: room.name, level, dx, dy }, preview, shift,
             problem: other ? `it would overlap room ${other.name}` : null,
             text: `${room.name} ${dx >= 0 ? "+" : ""}${M.g(dx)}, ${dy >= 0 ? "+" : ""}${M.g(dy)} m`,
             at: [r.x + r.width / 2, r.y + r.depth / 2, 0.3] };
  }

  // The room of a floor under a point, its plan (furniture.js planRoom: inside, door swings, windows).
  roomAt(level, x, y) {
    const f = M.floorAt(this.house, level);
    const r = f && f.rooms.find((r) => (r.points ? M.inside(r.points, x, y)
                                                : x >= r.x && x <= r.x + r.width && y >= r.y && y <= r.y + r.depth));
    if (!r) return null;
    const plan = F.planRoom(f, r, M.deriveWalls(f, M.baseZ(this.house, level)));
    plan.blocked = S.zones(this.house, level, r.name);  // the stairs here and the openings in this floor
    return { floor: f, room: r, plan };
  }

  // Drag a stair by (dx, dy) and/or turn it: its centre on a 5 cm grid of its room (or of the room of
  // its floor it is dragged into), checked (stairs.js problem: the rules of the server); the command:
  // move_stair (with room when it changes rooms). The preview: the house with the stair moved (its
  // opening upstairs moves with it).
  moveStair(stair, dx, dy, rotation) {
    const f = M.floorAt(this.house, stair.from_level), room = f.rooms.find((r) => r.name === stair.room);
    const wx = room.x + stair.x + dx, wy = room.y + stair.y + dy;
    const at = this.roomAt(stair.from_level, wx, wy) || { room };
    const snap = (v) => Math.round(v / 0.05) * 0.05;
    const x = Math.round(snap(wx - at.room.x) * 1000) / 1000, y = Math.round(snap(wy - at.room.y) * 1000) / 1000;
    const rot = F.rotation(rotation);
    if (at.room.name === stair.room && Math.abs(x - stair.x) < 1e-6 && Math.abs(y - stair.y) < 1e-6 && rot === (stair.rotation || 0)) return { idle: true };
    const preview = M.clone(this.house);
    const moved = preview.stairs.find((s) => s.id === stair.id);
    Object.assign(moved, { x, y, rotation: rot, room: at.room.name });
    const problem = S.problem(preview, moved);
    const command = { action: "move_stair", item: stair.id, x, y, rotation: rot };
    if (at.room.name !== stair.room) command.room = at.room.name;
    const z = M.baseZ(this.house, stair.from_level) + M.floorAt(this.house, stair.from_level).height + 0.4;
    return { commands: [command], preview, problem: problem && problem.replace(/^it /, ""),
             text: `${S.NAMES[stair.type][1]} · ${at.room.name} ${M.g(x)}, ${M.g(y)} m${rot ? ` · ${M.g(rot)}°` : ""}`,
             at: [at.room.x + x, at.room.y + y, z] };
  }

  // A stair from the palette of a room: the server puts it where it fits best.
  addStair(type, room, level = this.level) {
    return this.commit([{ action: "add_stair", type, room, level }], { what: "stair " + type });
  }

  setStairType(id, type) {
    return this.commit([{ action: "set_stair_type", item: id, type }], { what: "stair " + type });
  }

  // Drag a piece of furniture to (x, y): snapped (grid, walls), turned to the wall it is against
  // (unless R turned it), checked (furniture.js problem: the rules of the server); the commands:
  // move_furniture in its room (its group goes with it: a bed's nightstands, turned around it with
  // it; furniture.js moveInRoom, checked as a whole), remove + add into another room (a piece on its
  // own: a group stays in its room).
  movePiece(piece, x, y, rotation, turned = false) {
    const at = this.roomAt(piece.level, x, y);
    const name = F.spec(piece.type).es;
    if (!at) return { problem: "fuera de la casa", text: name, at: [x, y, (piece.z || 0) + piece.height + 0.3] };
    const s = F.spec(piece.type);
    if (s.wall && !turned) rotation = F.facing(at.plan, x, y);
    let moved = { ...piece, rotation, room: at.room.name };
    [moved.x, moved.y] = F.snapPiece(at.plan, moved, x, y, 0.25, [piece.x, piece.y]);
    const mine = this.pieces.filter((q) => q.room === piece.room && q.level === piece.level);
    const lx = Math.round((moved.x - at.room.x) * 1000) / 1000, ly = Math.round((moved.y - at.room.y) * 1000) / 1000;
    let commands, problem, group = [moved], note = "";
    if (at.room.name === piece.room) {
      if (Math.abs(moved.x - piece.x) < 1e-6 && Math.abs(moved.y - piece.y) < 1e-6 && moved.rotation === piece.rotation) return { idle: true };
      const move = F.moveInRoom(at.plan, mine, piece, moved.x, moved.y, moved.rotation);
      ({ problem } = move);
      group = move.moved;
      if (group.length > 1) note = ` + ${group.length - 1}`;
      if (move.leaves) note += ` · se separa: ${F.spec(move.leaves.type).es}`;
      // one command: the server moves the group (edits.move_furniture)
      commands = [{ action: "move_furniture", item: piece.id, room: piece.room, level: piece.level, x: lx, y: ly, rotation: moved.rotation }];
    } else {
      const others = this.pieces.filter((q) => q.room === at.room.name && q.level === piece.level);
      moved = { ...moved, id: "__moved", parent: "" };
      group = [moved];
      problem = F.group(mine, piece.id).length > 1 ? "a group stays in its room" : F.problem(at.plan, moved, others);
      const add = { action: "add_furniture", type: piece.type, room: at.room.name, level: piece.level, x: lx, y: ly, rotation: moved.rotation };
      for (const k of ["width", "depth", "height"]) if (Math.abs(piece[k] - s[k]) > 1e-6) add[k] = piece[k];
      commands = [{ action: "remove_furniture", item: piece.id, room: piece.room, level: piece.level }, add];
    }
    const by = new Map(group.map((q) => [q.id, q]));
    const pieces = this.pieces.map((q) => (q.room === piece.room && q.level === piece.level && by.has(q.id) ? by.get(q.id)
                                           : q.id === piece.id && q.room === piece.room ? moved : q));
    return { commands, pieces, problem: problem && problem.replace(/^it /, ""), piece: moved,
             text: `${name}${note} · ${at.room.name} ${M.g(lx)}, ${M.g(ly)} m`, at: [moved.x, moved.y, (piece.z || 0) + piece.height + 0.35] };
  }

  // R: turn the piece being dragged (preview), or the selected piece (a change), 90 degrees.
  async rotate() {
    if (this.drag && this.drag.mode === "stair") {
      this.drag.rotation = F.rotation(this.drag.rotation + 90);
      sfx("rotate");
      if (this.drag.last) this.move(this.drag.last);
      else { this.drag.moved = true; this.drag.result = this.moveStair(this.drag.hit.stair, 0, 0, this.drag.rotation); }
      return;
    }
    if (this.drag && this.drag.mode === "piece") {
      this.drag.rotation = F.rotation(this.drag.rotation + 90);
      this.drag.turned = true;
      sfx("rotate");
      if (this.drag.last) this.move(this.drag.last);
      return;
    }
    const sel = this.selection;
    if (sel && sel.kind === "stair" && !this.busy) {
      const stair = (this.house.stairs || []).find((s) => s.id === sel.id);
      if (stair) await this.commit([{ action: "move_stair", item: stair.id, rotation: F.rotation((stair.rotation || 0) + 90) }], { what: "turn " + stair.id });
      return;
    }
    if (!sel || sel.kind !== "piece" || this.busy) return;
    const piece = this.pieces.find((p) => p.id === sel.id && p.room === sel.room);
    if (!piece) return;
    await this.commit([{ action: "move_furniture", item: piece.id, room: piece.room, level: piece.level, rotation: F.rotation(piece.rotation + 90) }], { what: "turn " + piece.id });
  }

  // A piece from the palette of a room: the server puts it where it fits best.
  addPiece(type, room, level = this.level) {
    return this.commit([{ action: "add_furniture", type, room, level }], { what: type });
  }

  // "Amueblar": the automatic furniture of a room, or of the whole house (and its interior doors).
  furnish(room = null, level = this.level) {
    return this.commit([room ? { action: "auto_furnish", room, level } : { action: "auto_furnish" }], { what: "amueblar" });
  }

  setKind(room, kind, level = this.level) {
    return this.commit([{ action: "set_room_kind", room, level, kind }], { what: kind });
  }

  // The interior view on or off: no roof, the walls cut at CUT, the floor ``level`` (the floor
  // selector's: P0 when it shows the whole house; the floors below it see-through).
  toggleCutaway(on = !this.cutaway) {
    this.cutaway = on;
    if (this.house) this.show(this.house, this.env);
    return on;
  }

  // The floor shown by the interior view: the next one up (round) = the floor selector's.
  nextLevel() {
    if (!this.house) return 0;
    this.setView((this.level + 1) % this.house.floors.length);
    return this.level;
  }

  roofTop(house) {
    const geo = this.env && this.env.roof;
    if (geo && !geo.legacy) {  // any roof: over its highest point, at the preview's pitch
      const k = geo.type === "flat" ? 1 : Math.tan((house.roof.pitch * Math.PI) / 180) / Math.tan((geo.pitch * Math.PI) / 180);
      const top = geo.faces.flatMap((f) => f.points).reduce((a, p) => (p[2] > a[2] ? p : a));
      return [top[0], top[1], geo.eave + (top[2] - geo.eave) * k + 0.6];
    }
    const r = M.roof(house);
    return [(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, r.eave + r.rise + 0.6];
  }

  async up(e) {
    const drag = this.drag;
    if (!drag) return;
    this.drag = null;
    this.showLabel(null);
    this.guide(null);
    this.line(null);
    if (!drag.moved) return this.click(drag.hit, drag.tool, drag.ray);
    if (drag.mode === "pick-building") return;
    if (drag.mode === "building") {  // the drop: one move_building (site coordinates)
      const [dx, dy] = SITE.turn(this.frame, drag.delta).map((v) => Math.round(v * 1000) / 1000);
      if (!dx && !dy) { this.markActive(); return; }
      await this.commit([{ action: "move_building", building: drag.building, dx, dy }], { what: "edificio movido" });
      return;
    }
    const res = drag.result;
    if (!res || res.idle) return;
    if (res.problem) {
      this.say({ error: res.problem, what: "", local: true });
      this.show(this.house, this.env);
      return;
    }
    await this.commit(res.commands || [res.command], { shift: res.shift, what: drag.mode });
  }

  cancel() {
    if (this.polyPts) { this.polyPts = null; this.line(null); this.showLabel(null); if (this.house) this.show(this.house, this.env); }
    if (!this.drag) return;
    this.drag = null;
    this.showLabel(null);
    this.guide(null);
    if (this.house) this.show(this.house, this.env);
  }

  async click(hit, tool, ray = null) {
    if (hit.kind === "building") return this.setActive(hit.id);  // another building: work on it
    if (tool === "building") return;
    if (tool === "tree") {
      // a click on the ground: a tree exactly there (terrain.trees); on a tree: take it away
      const trees = (this.env && this.env.trees) || [];
      const shot = ray ? M.rayTrees(trees, ray.o, ray.d) : null;  // the crown or trunk clicked
      if (hit.kind !== "ground" && shot === null) { this.say({ error: "click the garden", local: true }); return; }
      const [x, y] = hit.point.map((v) => Math.round(v * 100) / 100);
      const near = shot !== null ? shot : M.nearestTree(trees, x, y, M.TREE_REACH), t = near !== null ? trees[near] : null;
      const env = { ...this.env, trees: trees.filter((_, i) => i !== near) };
      if (!t) env.trees.push({ kind: "tree_round", x, y, scale: 1, rotation: 0 });
      this.pendingPreview = { house: this.house, env };
      // (in a site the trees are the site's: its coordinates)
      const [sx, sy] = t ? SITE.toWorld(this.frame, [t.x, t.y]) : SITE.toWorld(this.frame, [x, y]);
      const r3 = (v) => Math.round(v * 1000) / 1000;
      const command = t ? { action: "remove_tree", x: r3(sx), y: r3(sy), reach: 0.5 } : { action: "add_tree", x: r3(sx), y: r3(sy) };
      await this.commit([command], { what: near !== null ? "tree removed" : "tree" });
      return;
    }
    if (tool === "terrace") {
      // a click on an outside wall: a terrace on that facade (upstairs: a balcony), centred there,
      // with a door onto it (add_terrace door: true)
      if (hit.kind !== "wall" || !hit.wall.exterior) { this.say({ error: "click an outside wall", local: true }); return; }
      const floor = this.house.floors.find((f) => f.level === hit.wall.level);
      const res = T.addTerrace(this.house, hit.wall, hit.u, M.outward(hit.wall, floor));
      if (res.problem) { this.say({ error: res.problem, local: true }); return; }
      await this.commit([res.command], { what: "terrace" });
      return;
    }
    if (tool === "window" || tool === "door") {
      if (hit.kind !== "wall") { this.say({ error: tool === "window" ? "click an outside wall" : "click a wall", local: true }); return; }
      const res = M.addOpening(this.house, hit.wall, hit.u, tool);
      if (res.problem) { this.say({ error: res.problem, local: true }); return; }
      this.show(res.preview, this.env, true);
      await this.commit([res.command], { what: tool });
      return;
    }
    if (hit.kind === "ground" || hit.kind === "roof") return this.select(null);
    sfx("select");
    if (hit.kind === "piece") return this.select({ kind: "piece", id: hit.piece.id, room: hit.piece.room, level: hit.piece.level, type: hit.piece.type });
    if (hit.kind === "stair") return this.select({ kind: "stair", id: hit.stair.id, room: hit.stair.room, level: hit.stair.from_level, type: hit.stair.type });
    if (hit.kind === "room") return this.select({ kind: "room", name: hit.room.name, level: hit.level });
    if (hit.kind === "wall") return this.select({ kind: "wall", id: hit.wall.id, level: hit.wall.level });
    return this.select({ kind: hit.kind, wall: hit.wall.id, position: hit.opening.position, level: hit.wall.level });
  }

  // -- the polygon tool: click the corners (15° steps; Shift: free), click the first corner (or
  // double-click, Enter) to close; Backspace takes the last corner back, Esc cancels. ----------

  polyCorner(e) {
    const p = this.onPlane(e, this.floorZ());
    if (!p) return null;
    const pts = this.polyPts || [];
    const prev = pts.length ? pts[pts.length - 1] : null;
    const c = M.snapCorner(prev, p, this.house, this.level, e.shiftKey);
    // near the first corner on the screen: close
    if (pts.length >= 3) {
      const [sx, sy] = this.toScreen([...pts[0], this.floorZ()]);
      if (Math.hypot(sx - e.clientX, sy - e.clientY) < 14) c.closes = true;
    }
    if (c.closes || (pts.length >= 3 && Math.hypot(c.p[0] - pts[0][0], c.p[1] - pts[0][1]) < 1e-6)) { c.p = pts[0]; c.closes = true; }
    return c;
  }

  async polyClick(e) {
    const c = this.polyCorner(e);
    if (!c) return;
    if (c.closes) return this.polyClose();
    const last = this.polyPts && this.polyPts[this.polyPts.length - 1];
    if (last && Math.hypot(last[0] - c.p[0], last[1] - c.p[1]) < 1e-6) return;  // the 2nd click of a double-click
    this.polyPts = [...(this.polyPts || []), c.p];
    sfx(this.polyPts.length === 1 ? "draw" : c.snapped === "corner" ? "snap" : "tick", { key: String(this.polyPts.length) });
    this.polyHover(e);
  }

  polyHover(e) {
    const pts = this.polyPts || [];
    const c = e && this.polyCorner(e);
    const all = c && !c.closes ? [...pts, c.p] : pts;
    this.line(all.length ? [...all, ...(c && c.closes ? [pts[0]] : [])] : null);
    if (all.length >= 3) {
      const res = M.drawPolygon(this.house, all, this.level);
      this.pendingPreview = { house: res.preview, env: this.env, roof: false };
      this.polyProblem = res.problem;
    } else this.pendingPreview = { house: this.house, env: this.env };
    if (c && pts.length) {
      const prev = pts[pts.length - 1], len = Math.hypot(c.p[0] - prev[0], c.p[1] - prev[1]);
      const text = c.closes ? "close" : `${M.g(len)} m${c.angle !== undefined ? ` · ${c.angle}°` : ""}`;
      this.showLabel(this.polyProblem && all.length >= 3 ? `${text} · ${this.polyProblem}` : text, [...c.p, this.floorZ() + 0.3], !!(this.polyProblem && all.length >= 3));
    }
  }

  async polyClose() {
    const pts = this.polyPts || [];
    if (pts.length < 3) return;
    const res = M.drawPolygon(this.house, pts, this.level);
    this.polyPts = null;
    this.line(null);
    this.showLabel(null);
    if (res.problem) { this.say({ error: res.problem, local: true }); this.show(this.house, this.env); return; }
    await this.commit([res.command], { shift: res.shift, what: "room" });
  }

  // A line over the ground (the polygon being drawn, the cut of the Tabique tool): red if refused.
  line(pts, bad = false) {
    if (this.lineObj) { this.lineObj.geometry.dispose(); this.scene.remove(this.lineObj); this.lineObj = null; }
    if (!pts || pts.length < 2) { this.dirty = true; return; }
    const z = this.floorZ() + 0.08;
    const geo = new THREE.BufferGeometry().setFromPoints(pts.map((p) => toThree([p[0], p[1], z])));
    const obj = new THREE.Line(geo, new THREE.LineBasicMaterial({ color: bad ? 0xe0645a : 0x2f6fd0, depthTest: false }));
    obj.renderOrder = 11;
    this.lineObj = obj;
    this.scene.add(obj);
    this.dirty = true;
  }

  setRoofType(type) { return this.commit([{ action: "modify_roof", type }], { what: "roof " + type }); }

  // Hover with the window / door tool: a ghost of the opening where a click would put it.
  hover(e) {
    if (this.tool === "poly" && this.house) return this.polyHover(e);
    if (!this.house || (this.tool !== "window" && this.tool !== "door")) return;
    const hit = e && this.pick(e);
    if (hit && hit.kind === "wall") {
      const res = M.addOpening(this.house, hit.wall, hit.u, this.tool);
      if (!res.problem) {
        this.pendingPreview = { house: res.preview, env: this.env };
        this.hovering = true;
        this.renderer.domElement.style.cursor = "copy";
        return;
      }
      this.renderer.domElement.style.cursor = "not-allowed";
    } else this.renderer.domElement.style.cursor = "";
    if (this.hovering) { this.hovering = false; this.pendingPreview = { house: this.house, env: this.env }; }
  }

  // -- selection ---------------------------------------------------------------------------------

  find(sel) {
    if (!sel || !this.house) return null;
    const f = M.floorAt(this.house, sel.level);
    if (!f) return null;
    if (sel.kind === "room") return f.rooms.some((r) => r.name === sel.name) ? sel : null;
    if (sel.kind === "piece") return this.pieces.some((p) => p.id === sel.id && p.room === sel.room) ? sel : null;
    if (sel.kind === "stair") {
      const s = (this.house.stairs || []).find((q) => q.id === sel.id);
      return s ? { ...sel, room: s.room, type: s.type, level: s.from_level } : null;
    }
    const walls = M.deriveWalls(f, M.baseZ(this.house, f.level));
    if (sel.kind === "wall") return walls.some((w) => w.id === sel.id) ? sel : null;
    const ops = f[sel.kind + "s"].filter((o) => o.wall === sel.wall);
    if (!ops.length) return null;
    const near = ops.reduce((a, b) => (Math.abs(b.position - sel.position) < Math.abs(a.position - sel.position) ? b : a));
    return { ...sel, position: near.position };
  }

  select(sel) {
    this.selection = sel;
    this.outline();
    this.root.dispatchEvent(new CustomEvent("selection", { detail: sel }));
  }

  // The box around the selection (lines), drawn over the house.
  outline() {
    for (const c of [...this.overlay.children]) { c.geometry.dispose(); this.overlay.remove(c); }
    const sel = this.selection;
    if (!sel || !this.house) return;
    const f = M.floorAt(this.house, sel.level), z = M.baseZ(this.house, sel.level);
    let box = null;
    if (sel.kind === "room") {
      const r = f.rooms.find((x) => x.name === sel.name);
      if (r) box = [[r.x, r.y, z], [r.x + r.width, r.y + r.depth, z + (this.cutaway ? CUT : f.height)]];
    } else if (sel.kind === "piece") {
      const p = this.pieces.find((q) => q.id === sel.id && q.room === sel.room);
      if (p) { const [a, b, c, d] = F.bbox(F.footprint(p)); box = [[a, b, p.z || 0], [c, d, (p.z || 0) + p.height]]; }
    } else if (sel.kind === "stair") {
      const pl = S.placed(this.house).find((q) => q.stair.id === sel.id);
      if (pl) { const [a, b, c, d] = F.bbox(pl.parts.flat()); box = [[a, b, pl.z], [c, d, pl.z + pl.plan.rules.rise]]; }
    } else {
      const w = M.deriveWalls(f, z).find((x) => x.id === (sel.kind === "wall" ? sel.id : sel.wall));
      if (w) {
        box = M.wallBox(w);
        if (sel.kind !== "wall") {
          const op = f[sel.kind + "s"].find((o) => o.wall === w.id && Math.abs(o.position - sel.position) < 1e-4);
          if (op) {
            const [a, b] = M.span(op, w.length), h = w.thickness / 2 + 0.05;
            const ux = (w.end[0] - w.start[0]) / w.length, uy = (w.end[1] - w.start[1]) / w.length;
            const pts = [a, b].flatMap((u) => [-h, h].map((v) => { const q = M.wallPoint(w, u); return [q[0] - uy * v, q[1] + ux * v]; }));
            box = [[Math.min(...pts.map((q) => q[0])), Math.min(...pts.map((q) => q[1])), z + op.sill],
                   [Math.max(...pts.map((q) => q[0])), Math.max(...pts.map((q) => q[1])), z + op.sill + op.height]];
          }
        }
      }
    }
    if (!box) return;
    const pad = 0.03;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(boxEdges(box[0].map((v) => v - pad), box[1].map((v) => v + pad)), 3));
    const lines = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0xffb347, depthTest: false, transparent: true }));
    lines.renderOrder = 10;
    this.overlay.add(lines);
    this.dirty = true;
  }

  // A tint on the ground under a room being drawn or moved (green: fine, red: refused).
  guide(result) {
    if (this.guideMesh) { this.guideMesh.geometry.dispose(); this.scene.remove(this.guideMesh); this.guideMesh = null; }
    if (!result || !result.rect) return;
    const r = result.rect;
    const geo = new THREE.PlaneGeometry(r.x1 - r.x0, r.y1 - r.y0).rotateX(-Math.PI / 2);
    const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: result.problem ? 0xe0645a : 0x6fbf73, transparent: true, opacity: 0.35, depthWrite: false }));
    mesh.position.copy(toThree([(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, this.floorZ() + 0.06]));
    this.guideMesh = mesh;
    this.scene.add(mesh);
  }

  showLabel(text, at = null, bad = false) {
    if (!text) { this.label.style.display = "none"; delete this.label.dataset.at; return; }
    this.label.textContent = text;
    this.label.classList.toggle("bad", bad);
    this.label.style.display = "block";
    this.label.dataset.at = JSON.stringify(at || [0, 0, 0]);
    this.placeLabel();
  }

  placeLabel() {
    const [x, y] = this.toScreen(JSON.parse(this.label.dataset.at));
    const rect = this.root.getBoundingClientRect();
    this.label.style.transform = `translate(${x - rect.left}px, ${y - rect.top}px) translate(-50%, -130%)`;
  }

  async remove() {
    if (this.selection && this.selection.kind === "stair") {
      const sel = this.selection;
      this.select(null);
      await this.commit([{ action: "remove_stair", item: sel.id }], { what: "delete " + sel.id });
      return;
    }
    if (this.selection && this.selection.kind === "piece") {
      const sel = this.selection;
      this.select(null);
      await this.commit([{ action: "remove_furniture", item: sel.id, room: sel.room, level: sel.level }], { what: "delete " + sel.id });
      return;
    }
    const res = M.deleteCommand(this.house, this.selection);
    if (!res) return;
    if (res.problem) { this.say({ error: res.problem, local: true }); return; }
    const sel = this.selection;
    this.select(null);
    await this.commit([res.command], { what: "delete " + (sel.name || sel.kind) });
  }

  // The roof on or off: off, the rooms, their floors and inner walls are in reach of the mouse.
  toggleRoof(on = !this.roofShown) {
    this.roofShown = on;
    if (this.house) this.show(this.house, this.env);
    return on;
  }

  // What is under a point of the page (tests): {kind, ...} or null.
  pickAt(x, y) {
    const hit = this.pick({ clientX: x, clientY: y });
    return hit && { kind: hit.kind, wall: hit.wall && hit.wall.id,
                    room: hit.room ? hit.room.name : hit.piece ? hit.piece.room : hit.stair && hit.stair.room,
                    piece: hit.piece && hit.piece.id, stair: hit.stair && hit.stair.id, point: hit.point };
  }

  // The base of the floor being drawn on (0 = the ground).
  floorZ() {
    return this.house ? M.baseZ(this.house, this.level) : 0;
  }

  // The floor selector: null = the whole house (drawing on the ground floor), or one floor: its
  // walls and rooms are in reach, the floors above are hidden, the ones below see-through.
  setView(level) {
    this.view = level === null || level === undefined ? null : Number(level);
    this.level = this.view ?? 0;
    this.cancel();
    this.select(null);
    if (this.house) this.show(this.house, this.env);
    this.mark();
    this.root.dispatchEvent(new CustomEvent("view", { detail: this.view }));
    return this.view;
  }

  // -- the architectural rules (blender/model/rules.py, the server checks them) -------------------

  // A badge (sprite, always in front, same size on screen) over each problem of the floors shown;
  // the page lists them (event "problems").
  mark(report = this.problems) {
    if (report !== this.problems) this.focused = null;
    for (const c of [...this.marks.children]) this.marks.remove(c);
    this.problems = report;
    if (report && this.house) {
      report.problems.forEach((p, i) => {
        const f = p.at && p.level !== undefined ? M.floorAt(this.house, p.level) : null;
        if (!f || (this.view !== null && p.level !== this.view)) return;
        const s = new THREE.Sprite(this.badge(p.severity));
        s.position.copy(toThree([p.at[0], p.at[1], M.baseZ(this.house, p.level) + Math.min(f.height, 2.2)]));
        s.scale.setScalar(i === this.focused ? BADGE * 1.6 : BADGE);
        s.renderOrder = 10;
        s.userData.problem = i;
        this.marks.add(s);
      });
    }
    this.dirty = true;
    this.root.dispatchEvent(new CustomEvent("problems", { detail: report }));
  }

  badge(severity) {
    this.badges ||= {};
    if (!this.badges[severity]) {
      const [color, glyph] = SEVERITY[severity] || SEVERITY.info;
      const c = document.createElement("canvas");
      c.width = c.height = 64;
      const g = c.getContext("2d");
      g.fillStyle = "#fff";
      g.beginPath(); g.arc(32, 32, 30, 0, Math.PI * 2); g.fill();
      g.fillStyle = color;
      g.beginPath(); g.arc(32, 32, 25, 0, Math.PI * 2); g.fill();
      g.fillStyle = "#fff";
      g.font = "bold 40px system-ui, sans-serif";
      g.textAlign = "center"; g.textBaseline = "middle";
      g.fillText(glyph, 32, 34);
      const t = new THREE.CanvasTexture(c);
      t.colorSpace = THREE.SRGBColorSpace;
      this.badges[severity] = new THREE.SpriteMaterial({ map: t, depthTest: false, depthWrite: false, sizeAttenuation: false });
    }
    return this.badges[severity];
  }

  // A problem of the list: select what it is about (its outline), look at it, a bigger badge.
  showProblem(i) {
    const p = this.problems && this.problems.problems[i];
    if (!p) return null;
    if (p.level !== undefined && this.view !== null && p.level !== this.view) this.setView(p.level);
    const f = p.level !== undefined ? M.floorAt(this.house, p.level) : null;
    let sel = null;
    if (f && p.stair) sel = { kind: "stair", id: p.stair, level: p.level };
    else if (f && p.opening) {
      const op = f[p.opening.kind + "s"][p.opening.index];
      if (op) sel = { kind: p.opening.kind, wall: op.wall, position: op.position, level: p.level };
    } else if (f && p.wall) sel = { kind: "wall", id: p.wall, level: p.level };
    else if (f && p.room) sel = { kind: "room", name: p.room, level: p.level };
    this.select(this.find(sel));
    if (f && p.at) {
      const to = toThree([p.at[0], p.at[1], M.baseZ(this.house, p.level) + 1]);
      const d = to.clone().sub(this.controls.target);
      this.controls.target.add(d);
      this.camera.position.add(d);
    }
    this.focused = i;
    this.mark();
    return this.selection;
  }

  addFloor() {
    const n = this.house ? this.house.floors.length : 1;
    return this.commit([{ action: "modify_house", floors: n + 1 }], { what: "floor " + n }).then((ok) => {
      if (ok) this.setView(n);
      return ok;
    });
  }

  setTool(tool) {
    this.tool = tool;
    this.cancel();
    this.renderer.domElement.style.cursor = "";
    if (this.hovering) { this.hovering = false; this.pendingPreview = { house: this.house, env: this.env }; }
  }

  // Frames per second while the camera turns around the house (rendering every frame), at full
  // resolution (adaptive false) or letting adapt() lower it: {fps, scale}.
  async bench(ms = 5000, adaptive = false) {
    const was = this.adaptive;
    this.adaptive = adaptive;
    if (!adaptive && this.scale !== 1) { this.scale = 1; this.resize(); }
    this.benching = true;
    this.controls.autoRotate = true;
    this.controls.autoRotateSpeed = 6;
    const f0 = this.frames, t0 = performance.now();
    await new Promise((ok) => setTimeout(ok, ms));
    const fps = ((this.frames - f0) * 1000) / (performance.now() - t0);
    this.benching = false;
    this.controls.autoRotate = false;
    this.adaptive = was;
    return { fps: Math.round(fps * 10) / 10, scale: this.scale };
  }
}
