// The sounds of the 3D view: a tiny synth of Web Audio (oscillators, one noise buffer, filters,
// envelopes). No audio files, nothing fetched: every cue is a few notes scheduled when it plays.
//
//   sfx(name, opts)          play a cue (see CUES): the view calls it once per event (app.js)
//   cueOf(commands)          the cue of a change sent to the server: [name, opts] (or [null])
//   sound                    the player of the page: muted, volume (localStorage), toggle(), on(fn)
//
// Warm and quiet: short cues (< 250 ms; a style change plays a chord of its style, < 1 s), a low
// master volume and a compressor before the speakers (no clipping when cues overlap). The
// AudioContext is made on the first cue after a gesture of the user (the autoplay policy of the
// browsers) and suspended while the tab is hidden. Muted: no AudioContext at all.
// Tests: if window.__sfx is an array, every cue asked for is pushed to it ({cue, muted, ...}).

const N = (m) => 440 * 2 ** ((m - 69) / 12);  // a MIDI note -> Hz
export const TICK_MS = 45;  // drag ticks: at most one per TICK_MS
export const GAP_MS = 25;   // the same cue twice within GAP_MS (a batch of events): played once
export const SHORT = 0.25;  // seconds: every cue but "style"
export const KEYS = { muted: "ba.sound.muted", volume: "ba.sound.volume" };
export const DEFAULT_VOLUME = 0.4;

// The chord of each style (MIDI notes, the strum between them, the timbre).
export const STYLE_CHORDS = {
  cottage: { notes: [53, 60, 64, 67, 72], strum: 0.035, type: "triangle", cutoff: 1800, dur: 0.75 },  // F → C major, warm
  medieval: { notes: [50, 57, 62, 69], strum: 0.06, type: "triangle", cutoff: 1300, dur: 0.6 },       // open fifths, a lute
  modern: { notes: [60, 64, 67, 71], strum: 0, type: "sine", cutoff: 4000, dur: 0.7 },                // Cmaj7, clean, together
  fantasy: { notes: [62, 66, 69, 73, 78, 81], strum: 0.05, type: "sine", cutoff: 5000, dur: 0.85, shimmer: true },  // Dmaj9 rising, sparkles
  scandinavian: { notes: [57, 64, 69, 71, 76], strum: 0.045, type: "sine", cutoff: 2600, dur: 0.8 },  // A sus2, airy
};

// The cues: name -> (voice, opts) scheduling the notes. voice.tone(freq, {...}), voice.noise(dur, {...}).
export const CUES = {
  // a gesture starts (draw a room, grab a wall, a room, a piece, a stair, a building): a soft pick-up
  draw: (v) => { v.noise(0.06, { type: "bandpass", freq: 900, q: 1.2, gain: 0.07 }); v.tone(N(57), { to: N(62), dur: 0.09, gain: 0.08 }); },
  // the label of the gesture changed (5 cm steps): a tiny tick, higher for longer
  tick: (v, o) => { const up = Math.max(0, Math.min(14, Math.abs(o.value || 0) * 1.5)); v.tone(N(76 + up), { type: "sine", dur: 0.035, gain: 0.06 }); v.noise(0.015, { type: "highpass", freq: 3000, gain: 0.025 }); },
  // the gesture caught a line (a wall, a corner): a bright little click
  snap: (v) => { v.tone(N(88), { type: "sine", dur: 0.05, gain: 0.08 }); v.tone(N(95), { type: "sine", at: 0.012, dur: 0.05, gain: 0.05 }); },
  // a room, a wall, a move committed: a warm wooden "thock"
  commit: (v) => { v.tone(N(50), { to: N(45), dur: 0.16, gain: 0.22, cutoff: 1200 }); v.tone(N(62), { type: "sine", at: 0.03, dur: 0.14, gain: 0.1 }); v.noise(0.03, { type: "bandpass", freq: 1800, gain: 0.06 }); },
  // refused (the server, or the view before sending): a soft low "no", two notes down
  refuse: (v) => { v.tone(N(52), { dur: 0.12, gain: 0.15, cutoff: 700 }); v.tone(N(47), { at: 0.09, dur: 0.13, gain: 0.15, cutoff: 600 }); },
  undo: (v) => { v.tone(N(67), { type: "sine", to: N(60), dur: 0.14, gain: 0.11 }); v.noise(0.12, { type: "bandpass", freq: 2000, to: 700, gain: 0.035 }); },
  redo: (v) => { v.tone(N(60), { type: "sine", to: N(67), dur: 0.14, gain: 0.11 }); v.noise(0.12, { type: "bandpass", freq: 700, to: 2000, gain: 0.035 }); },
  // something removed: a puff of air going down
  delete: (v) => { v.noise(0.14, { type: "lowpass", freq: 2500, to: 300, gain: 0.11 }); v.tone(N(55), { type: "sine", to: N(43), dur: 0.14, gain: 0.09 }); },
  // a window: glass
  window: (v) => { v.tone(N(91), { type: "sine", dur: 0.11, gain: 0.06 }); v.tone(N(98), { type: "sine", at: 0.025, dur: 0.12, gain: 0.045 }); v.noise(0.02, { type: "highpass", freq: 5000, gain: 0.025 }); },
  // a door: wood, two knocks
  door: (v) => { v.noise(0.05, { type: "bandpass", freq: 700, q: 3, gain: 0.14 }); v.tone(N(55), { dur: 0.1, gain: 0.11, cutoff: 900 }); v.tone(N(59), { at: 0.07, dur: 0.1, gain: 0.08, cutoff: 900 }); },
  // a piece of furniture put down (added, moved, the room furnished): a soft thud
  furniture: (v) => { v.tone(N(43), { type: "sine", to: N(38), dur: 0.16, gain: 0.2 }); v.noise(0.05, { type: "lowpass", freq: 600, gain: 0.09 }); },
  // turned 90°: a small ratchet
  rotate: (v) => { for (const at of [0, 0.035, 0.07]) v.noise(0.02, { type: "bandpass", freq: 2500, q: 4, at, gain: 0.07 }); v.tone(N(72), { type: "sine", at: 0.07, dur: 0.05, gain: 0.05 }); },
  // a stair: four steps up
  stair: (v) => { [60, 64, 67, 72].forEach((m, i) => v.tone(N(m), { at: i * 0.04, dur: 0.09, gain: 0.085, cutoff: 2400 })); },
  // a floor more: two notes up
  floor: (v) => { v.tone(N(55), { type: "sine", dur: 0.12, gain: 0.1 }); v.tone(N(62), { type: "sine", at: 0.08, dur: 0.13, gain: 0.1 }); },
  // a tree planted: leaves
  tree: (v) => { v.noise(0.18, { type: "bandpass", freq: 4000, to: 2500, q: 0.8, gain: 0.05 }); v.tone(N(79), { type: "sine", at: 0.02, dur: 0.06, gain: 0.03 }); },
  // the roof's type: a short fourth
  roof: (v) => { v.tone(N(57), { dur: 0.15, gain: 0.1, cutoff: 1500 }); v.tone(N(62), { at: 0.05, dur: 0.15, gain: 0.1, cutoff: 1500 }); },
  // the style of the house: a chord of that style (the only long cue)
  style: (v, o) => {
    const c = STYLE_CHORDS[o.style] || STYLE_CHORDS.cottage;
    c.notes.forEach((m, i) => {
      v.tone(N(m), { type: c.type, at: i * c.strum, dur: c.dur - i * c.strum * 0.5, gain: 0.06, attack: 0.01, cutoff: c.cutoff });
      if (c.shimmer) v.tone(N(m + 12), { type: "sine", at: i * c.strum + 0.02, dur: 0.3, gain: 0.015, detune: 7 });
    });
  },
  // something chosen with a click (a room, a wall, a piece...)
  select: (v) => { v.tone(N(81), { type: "sine", dur: 0.05, gain: 0.05 }); },
  // a site of many buildings: one more (three notes up and a thud), a copy (twice the same), moved,
  // another one chosen
  building_add: (v) => { [60, 67, 72].forEach((m, i) => v.tone(N(m), { at: i * 0.05, dur: 0.1, gain: 0.08 })); v.tone(N(40), { type: "sine", at: 0.1, dur: 0.12, gain: 0.12 }); },
  building_copy: (v) => { v.tone(N(76), { type: "sine", dur: 0.07, gain: 0.07 }); v.tone(N(76), { type: "sine", at: 0.08, dur: 0.07, gain: 0.07 }); v.tone(N(83), { type: "sine", at: 0.08, dur: 0.08, gain: 0.04 }); },
  building_move: (v) => { v.tone(N(48), { to: N(43), dur: 0.18, gain: 0.17, cutoff: 800 }); v.noise(0.12, { type: "lowpass", freq: 500, gain: 0.08 }); },
  building_select: (v) => { v.tone(N(69), { type: "sine", dur: 0.06, gain: 0.06 }); v.tone(N(76), { type: "sine", at: 0.04, dur: 0.07, gain: 0.06 }); },
  // an edit added a warning of the rules (blender/model/rules.py): an amber chime after its cue
  warning: (v) => { v.tone(N(80), { type: "sine", at: 0.06, dur: 0.08, gain: 0.06 }); v.tone(N(76), { type: "sine", at: 0.14, dur: 0.08, gain: 0.06 }); },
  // a render of Blender is ready: a small bell
  render: (v) => { v.tone(N(84), { type: "sine", dur: 0.22, gain: 0.07 }); v.tone(N(84) * 2.76, { type: "sine", dur: 0.12, gain: 0.015 }); v.tone(N(91), { type: "sine", at: 0.05, dur: 0.17, gain: 0.045 }); },
};

// The cue of each command the view (or the command box) sends to the server.
export const ACTION_CUES = {
  create_room: "commit", create_wall: "commit", modify_wall: "commit", move_room: "commit", scale_room: "commit",
  add_terrace: "stair", remove_terrace: "delete",
  delete_room: "delete", add_window: "window", add_door: "door", remove_window: "delete", remove_door: "delete",
  add_furniture: "furniture", move_furniture: "furniture", auto_furnish: "furniture", set_room_kind: "furniture",
  remove_furniture: "delete", add_stair: "stair", set_stair_type: "stair", move_stair: "furniture", remove_stair: "delete",
  add_tree: "tree", remove_tree: "delete", modify_roof: "roof", modify_house: "commit",
  add_building: "building_add", move_building: "building_move", rotate_building: "rotate",
  set_active_building: "building_select", remove_building: "delete",
};

// [cue, opts] of a change: {undo}/{redo}, or a list of commands (the last one tells: moving a
// window is remove + add -> "window"; a piece into another room is remove + add -> "furniture").
export function cueOf(commands) {
  if (!commands) return [null];
  if (!Array.isArray(commands)) return commands.undo ? ["undo"] : commands.redo ? ["redo"] : cueOf(commands.commands);
  const c = commands[commands.length - 1];
  if (!c) return [null];
  const a = c.action;
  if (a === "modify_house" && c.style) return ["style", { style: c.style }];
  if (a === "modify_house" && c.floors !== undefined) return ["floor"];
  if (a === "modify_roof" && c.pitch !== undefined && !c.type) return ["commit"];
  if (a === "add_building" && c.copy) return ["building_copy"];
  if ((a === "move_furniture" || a === "move_stair") && c.x === undefined && c.y === undefined && c.rotation !== undefined) return ["rotate"];
  return [ACTION_CUES[a] || (a && a.startsWith("remove_") ? "delete" : "commit")];
}

// Seeded white noise (the same buffer every time: deterministic, made once).
function noiseBuffer(ctx) {
  const n = Math.round(ctx.sampleRate * 0.5), buf = ctx.createBuffer(1, n, ctx.sampleRate), d = buf.getChannelData(0);
  let s = 0x2545f491;
  for (let i = 0; i < n; i++) { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; d[i] = ((s >>> 0) / 4294967296) * 2 - 1; }
  return buf;
}

// The notes of one cue, from time t on the bus.
class Voice {
  constructor(ctx, bus, t, noise) { Object.assign(this, { ctx, bus, t, noise_: noise }); this.end = t; }
  env(at, dur, gain, attack) {
    const g = this.ctx.createGain(), t = this.t + at;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.linearRampToValueAtTime(gain, t + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    g.connect(this.bus);
    this.end = Math.max(this.end, t + dur + 0.02);
    return g;
  }
  filter(type, freq, q, to, at, dur) {
    const f = this.ctx.createBiquadFilter();
    f.type = type; f.Q.value = q;
    f.frequency.setValueAtTime(freq, this.t + at);
    if (to) f.frequency.exponentialRampToValueAtTime(to, this.t + at + dur);
    return f;
  }
  tone(freq, { at = 0, dur = 0.12, type = "triangle", gain = 0.1, attack = 0.004, to = null, cutoff = null, detune = 0 } = {}) {
    const o = this.ctx.createOscillator(), t = this.t + at;
    o.type = type;
    o.frequency.setValueAtTime(freq, t);
    if (to) o.frequency.exponentialRampToValueAtTime(to, t + dur);
    o.detune.value = detune;
    const g = this.env(at, dur, gain, attack);
    if (cutoff) o.connect(this.filter("lowpass", cutoff, 0.7, null, at, dur)).connect(g); else o.connect(g);
    o.start(t);
    o.stop(t + dur + 0.02);
  }
  noise(dur, { at = 0, type = "bandpass", freq = 1000, q = 1, to = null, gain = 0.05 } = {}) {
    const s = this.ctx.createBufferSource(), t = this.t + at;
    s.buffer = this.noise_;
    s.connect(this.filter(type, freq, q, to, at, dur)).connect(this.env(at, dur, gain, 0.002));
    s.start(t);
    s.stop(t + dur + 0.02);
  }
}

export class Sfx {
  // AudioContext: the class (a fake in the tests); storage: localStorage-like; now(): ms.
  constructor({ AudioContext = globalThis.AudioContext || globalThis.webkitAudioContext, storage = null, now = () => performance.now() } = {}) {
    this.AC = AudioContext;
    this.storage = storage;
    this.now = now;
    this.ctx = null;
    this.armed = false;  // a gesture of the user was seen: an AudioContext may start
    this.last = {};      // cue -> when it last played (GAP_MS, TICK_MS)
    this.drag = null;    // the key of the last tick, and whether it was snapped
    this.listeners = [];
    const m = this.read(KEYS.muted), v = parseFloat(this.read(KEYS.volume));
    this.muted = m === "1";
    this.volume = Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : DEFAULT_VOLUME;
  }

  read(k) { try { return this.storage ? this.storage.getItem(k) : null; } catch (e) { return null; } }
  write(k, v) { try { if (this.storage) this.storage.setItem(k, v); } catch (e) { /* private mode */ } }

  // The page: a gesture arms (and resumes) the audio; a hidden tab suspends it.
  attach(win, doc) {
    const arm = () => { this.armed = true; if (this.ctx && this.ctx.state === "suspended" && !doc.hidden) this.ctx.resume(); };
    for (const e of ["pointerdown", "keydown"]) win.addEventListener(e, arm, { capture: true });
    doc.addEventListener("visibilitychange", () => {
      if (!this.ctx) return;
      if (doc.hidden) this.ctx.suspend(); else if (this.armed) this.ctx.resume();
    });
    this.doc = doc;
  }
  arm() { this.armed = true; }

  on(fn) { this.listeners.push(fn); }
  changed() { for (const fn of this.listeners) fn(this); }
  setMuted(m) { this.muted = !!m; this.write(KEYS.muted, this.muted ? "1" : "0"); this.level(); this.changed(); return this.muted; }
  toggle() { return this.setMuted(!this.muted); }
  setVolume(v) {
    this.volume = Math.min(1, Math.max(0, Number(v) || 0));
    this.write(KEYS.volume, String(this.volume));
    this.level();
    this.changed();
    return this.volume;
  }
  // the master gain: volume 1 = 0.6 (the cues stay well under 1 together; the compressor catches the rest)
  gainOf() { return this.muted ? 0 : this.volume * 0.6; }
  level() { if (this.master) this.master.gain.setTargetAtTime(this.gainOf(), this.ctx.currentTime, 0.02); }

  context() {
    if (this.ctx || !this.AC || !this.armed) return this.ctx;
    const ctx = (this.ctx = new this.AC());
    this.master = ctx.createGain();
    this.master.gain.value = this.gainOf();
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -18; comp.knee.value = 12; comp.ratio.value = 6; comp.attack.value = 0.003; comp.release.value = 0.15;
    this.master.connect(comp).connect(ctx.destination);
    this.noise = noiseBuffer(ctx);
    if (this.doc && this.doc.hidden) ctx.suspend();
    return ctx;
  }

  // Play cue `name` (null: nothing). opts: tick {key, value, snapped}; style {style}. Returns true
  // if notes were scheduled.
  play(name, opts = {}) {
    if (!name) return false;
    if (!CUES[name]) throw new Error("no such cue: " + name);
    const now = this.now();
    if (name === "tick") {  // a drag: a tick when its label changes, a snap when it catches a line
      const key = opts.key ?? null, snapped = !!opts.snapped;
      const was = this.drag;
      this.drag = { key, snapped };
      if (was && was.key === key) return false;
      if (snapped && !(was && was.snapped)) name = "snap";
      else if (now - (this.last.tick ?? -1e9) < TICK_MS) return false;
      if (opts.value === undefined && typeof key === "string") opts = { ...opts, value: parseFloat(key.replace(/^[^\d.+-]*/, "")) || 0 };
    } else if (name === "draw") this.drag = null;
    if (now - (this.last[name] ?? -1e9) < (name === "tick" ? TICK_MS : GAP_MS)) return false;
    this.last[name] = now;
    if (name === "snap") this.last.tick = now;
    const log = globalThis.__sfx;
    if (Array.isArray(log)) log.push({ cue: name, muted: this.muted, ...(opts.style ? { style: opts.style } : {}) });
    if (this.muted || this.volume === 0) return false;
    const ctx = this.context();
    if (!ctx || ctx.state === "closed") return false;
    const v = new Voice(ctx, this.master, ctx.currentTime + 0.005, this.noise);
    CUES[name](v, opts);
    return true;
  }
}

// The player of the page (in node: no window, nothing attached, no storage).
const page = typeof window !== "undefined" && typeof document !== "undefined";
let storage = null;
try { storage = page ? window.localStorage : null; } catch (e) { storage = null; }
export const sound = new Sfx({ storage });
if (page) sound.attach(window, document);
export function sfx(name, opts) { return sound.play(name, opts); }
