// Asha's coach: a small jointed body that shows each exercise in time with her voice.
// Limbs keep their length (two-bone inverse kinematics), so it moves like a person and not like a morph.
const NS = "http://www.w3.org/2000/svg";
const FLOOR = 276, THIGH = 57, SHIN = 57, TORSO = 80, UPPER = 41, FORE = 39;
const mix = (a, b, k) => a + (b - a) * k;
const ease = (k) => (k <= 0 ? 0 : k >= 1 ? 1 : k * k * (3 - 2 * k));
const rad = (d) => (d * Math.PI) / 180;
const from = ([x, y], length, degrees) => [x + length * Math.sin(rad(degrees)), y + length * Math.cos(rad(degrees))];   // 0 = straight down, 90 = forward

// The middle joint of a two-part limb. `side` picks which way the knee or elbow points.
function bend(a, b, first, second, side) {
  const dx = b[0] - a[0], dy = b[1] - a[1], d = Math.min(Math.hypot(dx, dy), first + second - 0.01) || 0.01;
  const along = (first * first - second * second + d * d) / (2 * d), off = Math.sqrt(Math.max(0, first * first - along * along)) * side;
  return [a[0] + (dx * along) / d + (dy * off) / d, a[1] + (dy * along) / d - (dx * off) / d];
}

// A limb: two circles joined by their outer tangents.
function limb([x1, y1], r1, [x2, y2], r2) {
  const d = Math.hypot(x2 - x1, y2 - y1) || 0.01, turn = Math.atan2(y2 - y1, x2 - x1), open = Math.acos(Math.max(-1, Math.min(1, (r1 - r2) / d)));
  const at = (x, y, r, t) => `${(x + r * Math.cos(t)).toFixed(1)} ${(y + r * Math.sin(t)).toFixed(1)}`;
  return `M${at(x1, y1, r1, turn + open)}A${r1} ${r1} 0 1 1 ${at(x1, y1, r1, turn - open)}L${at(x2, y2, r2, turn - open)}A${r2} ${r2} 0 0 1 ${at(x2, y2, r2, turn + open)}Z`;
}

// ---------------------------------------------------------------- side view

function sideBody(p) {
  const shoulder = from(p.hip, TORSO, 180 - p.lean), neck = from(shoulder, 13, 180 - p.lean * 0.7), head = from(neck, 19, 180 - p.lean * 0.45);
  const leg = (ankle) => ({ knee: bend(p.hip, ankle, THIGH, SHIN, 1), ankle });
  const arm = (a) => (a.hand ? { elbow: bend(shoulder, a.hand, UPPER, FORE, -1), hand: a.hand } : (() => { const elbow = from(shoulder, UPPER, a.up); return { elbow, hand: from(elbow, FORE, a.up + a.bend) }; })());
  return { hip: p.hip, shoulder, neck, head, lean: p.lean, near: p.near.knee ? p.near : leg(p.near), far: p.far.knee ? p.far : leg(p.far), nearArm: arm(p.nearArm), farArm: arm(p.farArm), toes: p.toes ?? [0, 0] };
}

const SIDE = {
  chair_squats: {
    work: ["nearThigh"], prop: `<path class="prop" d="M44 226H100M48 226V${FLOOR}M96 226V${FLOOR}M46 226V146"/>`,
    pose(k) {
      const hip = [mix(150, 108, k), mix(FLOOR - 121, FLOOR - 66, k)];
      return { hip, lean: mix(2, 36, k), near: [152, FLOOR - 8], far: [160, FLOOR - 9], nearArm: { up: mix(4, 84, k), bend: mix(10, 4, k) }, farArm: { up: mix(10, 90, k), bend: mix(10, 4, k) } };
    },
  },
  wall_pushups: {
    work: ["nearUpper", "chest"], prop: `<path class="wall" d="M243 56V${FLOOR}"/>`,
    pose(k) {
      const ankle = [92, FLOOR - 9], tilt = mix(17, 29, k), hip = from(ankle, THIGH + SHIN - 1, 180 - tilt);
      return { hip, lean: tilt, near: ankle, far: [100, FLOOR - 9], nearArm: { hand: [236, 104] }, farArm: { hand: [236, 96] }, toes: [mix(0, 6, k), 0] };
    },
  },
  march: {
    cycle: true, work: ["nearThigh", "nearShin"],
    pose(_, c) {
      const lift = (t) => ease(Math.max(0, Math.sin(2 * Math.PI * t))), a = lift(c), b = lift(c + 0.5), foot = (l) => [150 + 30 * l, FLOOR - 9 - 56 * l], swing = Math.cos(2 * Math.PI * (c - 0.25));
      return { hip: [150, FLOOR - 121 - 3 * Math.abs(Math.sin(2 * Math.PI * c))], lean: 3, near: foot(a), far: foot(b), nearArm: { up: -34 * swing, bend: 78 }, farArm: { up: 34 * swing, bend: 78 } };
    },
  },
  brisk_walk: {
    cycle: true, moving: true, work: ["nearThigh", "nearShin"],
    pose(_, c) {
      const step = (t) => { t = ((t % 1) + 1) % 1; if (t < 0.58) return [mix(38, -40, t / 0.58), 0]; const s = (t - 0.58) / 0.42; return [mix(-40, 38, ease(s)), -20 * Math.sin(Math.PI * s)]; };
      const a = step(c), b = step(c + 0.5), swing = Math.cos(2 * Math.PI * c);
      return { hip: [150, FLOOR - 113 - 3 * Math.abs(Math.sin(2 * Math.PI * c))], lean: 6, near: [150 + a[0], FLOOR - 9 + a[1]], far: [150 + b[0], FLOOR - 9 + b[1]], nearArm: { up: -34 * swing, bend: 62 }, farArm: { up: 34 * swing, bend: 62 } };
    },
  },
  leg_hold: {
    work: ["nearThigh"], work2: ["farThigh"], prop: `<path class="prop" d="M72 216H138M78 216V${FLOOR}M132 216V${FLOOR}M74 216V134"/>`,
    pose(k, _, n) {
      const hip = [104, 200], near = n % 2 ? k : 0, far = n % 2 ? 0 : k;
      const leg = (l, dx) => { const knee = from(hip, THIGH + dx, mix(86, 91, l)); return { knee, ankle: from(knee, SHIN, mix(-2, 84, l)) }; };
      return { hip, lean: mix(0, -4, k), near: leg(near, 0), far: leg(far, 4), nearArm: { up: 12, bend: 26 }, farArm: { up: 18, bend: 24 } };
    },
  },
};

const PARTS = ["farUpper", "farFore", "farThigh", "farShin", "farShoe", "neck", "nearThigh", "hips", "torso", "chest", "head", "hair", "nearShin", "nearShoe", "nearUpper", "nearFore"];
const CLASS = { farUpper: "tee far", farFore: "skin far", farThigh: "cloth far", farShin: "cloth far", farShoe: "shoe far", neck: "skin", nearThigh: "cloth", hips: "cloth", torso: "tee", chest: "tee", head: "skin", hair: "hair", nearShin: "cloth", nearShoe: "shoe", nearUpper: "tee sleeve", nearFore: "skin" };

function sidePaths(b) {
  const shoe = (l) => limb([l.ankle[0] - 2, l.ankle[1] + 2], 8, from([l.ankle[0], l.ankle[1] + 3], 17, 90 - (l.knee ? Math.max(0, tiltOf(l)) : 0)), 5.5);
  const tiltOf = (l) => { const a = (Math.atan2(l.ankle[0] - l.knee[0], l.ankle[1] - l.knee[1]) * 180) / Math.PI; return a > 40 ? -a * 0.9 : 0; };
  const [hx, hy] = b.head, tilt = b.lean * 0.45;
  return {
    farUpper: limb(b.shoulder, 10, b.farArm.elbow, 7.5), farFore: limb(b.farArm.elbow, 7, b.farArm.hand, 6),
    farThigh: limb(b.hip, 15, b.far.knee, 10.5), farShin: limb(b.far.knee, 10.5, b.far.ankle, 7), farShoe: shoe(b.far),
    neck: limb(b.shoulder, 8, b.neck, 7), nearThigh: limb(b.hip, 16, b.near.knee, 11.5), hips: limb(b.hip, 17, from(b.hip, 14, 180 - b.lean), 16),
    torso: limb(from(b.hip, 10, 180 - b.lean), 16, from(b.shoulder, 3, -b.lean), 18), chest: limb(from(b.shoulder, 22, -b.lean), 17.5, from(b.shoulder, 6, -b.lean), 17.5),
    head: `M${hx - 18} ${hy}a18 19.5 0 1 0 36 0a18 19.5 0 1 0 -36 0Z`,
    hair: { d: "M-19.5 4C-23 -16 -10 -24 3 -22.5C15 -21.5 20 -13 18 -7C11 -10.5 4 -11 -3 -9C-5 -4 -6 1 -8 7C-10 12 -17 12 -19.5 4Z", at: `translate(${hx} ${hy}) rotate(${tilt})` },
    nearShin: limb(b.near.knee, 11.5, b.near.ankle, 7.5), nearShoe: shoe(b.near),
    nearUpper: limb(b.shoulder, 11.5, b.nearArm.elbow, 8.5), nearFore: limb(b.nearArm.elbow, 7.5, b.nearArm.hand, 6.5),
  };
}

// The working muscle: a lighter shape inside the limb, so it reads as effort and not as bare skin.
const inside = ([x1, y1], [x2, y2], r1, r2, a = 0.2, b = 0.82) => limb([mix(x1, x2, a), mix(y1, y2, a)], r1, [mix(x1, x2, b), mix(y1, y2, b)], r2);
const sideGlow = (b) => ({
  nearThigh: inside(b.hip, b.near.knee, 7, 5), farThigh: inside(b.hip, b.far.knee, 6, 4.5), nearShin: inside(b.near.knee, b.near.ankle, 5, 3, 0.12, 0.6),
  nearUpper: inside(b.shoulder, b.nearArm.elbow, 5, 3.5), chest: limb(from([b.shoulder[0] + 7, b.shoulder[1] + 6], 4, -b.lean), 5, from([b.shoulder[0] + 7, b.shoulder[1] + 6], 24, -b.lean), 4),
});

// ---------------------------------------------------------------- front view (palm press)

const FRONT = ["shinL", "shinR", "shoeL", "shoeR", "thighL", "thighR", "neck", "torso", "chest", "head", "hair", "upperL", "upperR", "foreL", "foreR", "hands"];
const FRONT_CLASS = { shinL: "cloth far", shinR: "cloth far", shoeL: "shoe", shoeR: "shoe", thighL: "cloth", thighR: "cloth", neck: "skin", torso: "tee", chest: "tee", head: "skin", hair: "hair", upperL: "tee sleeve", upperR: "tee sleeve", foreL: "skin", foreR: "skin", hands: "skin" };
function frontPaths(k, now) {
  const shake = k > 0.95 ? Math.sin(now / 38) * 0.5 : 0, lift = mix(0, 9, k), cx = 160, glow = {};
  const palm = [cx + shake, 156 - lift * 0.4], out = {};
  for (const [side, s] of [["L", -1], ["R", 1]]) {
    const shoulder = [cx + s * 31, 116], hand = [palm[0] + s * mix(5.5, 4, k), palm[1] + 6], elbow = [cx + s * mix(63, 68, k), mix(172, 160, k)];
    out["upper" + side] = limb(shoulder, 11.5, elbow, 8.5); out["fore" + side] = limb(elbow, 7.5, hand, 5.5);
    glow["fore" + side] = inside(elbow, hand, 4, 3); glow["upper" + side] = inside(shoulder, elbow, 5, 3.5);
    out["thigh" + side] = limb([cx + s * 15, 206], 16, [cx + s * 31, 226], 14); out["shin" + side] = limb([cx + s * 31, 226], 12, [cx + s * 29, FLOOR - 10], 7.5);
    out["shoe" + side] = limb([cx + s * 29, FLOOR - 7], 7.5, [cx + s * 33, FLOOR - 4], 7.5);
  }
  out.hands = limb([palm[0] - 2.6, palm[1] + 9], 5.5, [palm[0] - 2, palm[1] - 11], 4) + limb([palm[0] + 2.6, palm[1] + 9], 5.5, [palm[0] + 2, palm[1] - 11], 4);
  out.neck = limb([cx, 106], 9, [cx, 92], 8);
  out.torso = `M${cx - 33} 108C${cx - 20} 103 ${cx + 20} 103 ${cx + 33} 108C${cx + 36} 140 ${cx + 30} 176 ${cx + 27} 208C${cx + 12} 214 ${cx - 12} 214 ${cx - 27} 208C${cx - 30} 176 ${cx - 36} 140 ${cx - 33} 108Z`;
  out.chest = `M${cx - 30} 116C${cx - 12} 110 ${cx + 12} 110 ${cx + 30} 116C${cx + 32} 130 ${cx + 26} 141 ${cx} 141C${cx - 26} 141 ${cx - 32} 130 ${cx - 30} 116Z`;
  out.head = `M${cx - 18} 72a18 20 0 1 0 36 0a18 20 0 1 0 -36 0Z`;
  out.hair = { d: "M-19 4C-24 -18 -10 -25 0 -25C10 -25 24 -18 19 4C17 -4 13 -9 7 -10C0 -8 -8 -8 -13 -10C-16 -7 -18 -3 -19 4Z", at: `translate(${cx} 72)` };
  return [out, glow];
}

// ---------------------------------------------------------------- playing it in time

const still = matchMedia("(prefers-reduced-motion: reduce)");

export class Figure {
  constructor(svg) { this.svg = svg; svg.setAttribute("viewBox", "0 0 320 300"); }

  static can(id) { return id in SIDE || id === "palm_press"; }

  show(id) {
    this.id = id; this.side = SIDE[id]; this.n = 1; this.held = false; this.cycleAt = 0; this.last = performance.now(); this.k = 0;
    const names = this.side ? PARTS : FRONT, classes = this.side ? CLASS : FRONT_CLASS;
    const prop = this.side ? this.side.prop || "" : `<path class="prop" d="M112 222H208M120 222V${FLOOR}M200 222V${FLOOR}"/>`;
    this.svg.innerHTML = `<ellipse class="shade" cx="155" cy="${FLOOR + 3}" rx="78" ry="6"/><path class="floor" d="M24 ${FLOOR + 3}H296"/><g class="marks"></g>${prop}`;
    this.parts = {};
    for (const name of names) { const el = document.createElementNS(NS, "path"); el.setAttribute("class", classes[name]); el.dataset.part = name; this.svg.append(el); this.parts[name] = el; }
    this.glow = {};
    const work = this.side ? [...this.side.work, ...(this.side.work2 || [])] : ["foreL", "foreR", "upperL", "upperR"];
    for (const name of work) { const el = document.createElementNS(NS, "path"); el.setAttribute("class", /chest|pper/.test(name) ? "glow on-tee" : "glow"); this.parts[name].after(el); this.glow[name] = el; }
    if (this.side?.moving) this.svg.querySelector(".marks").innerHTML = '<path class="mark" d="M0 0"/>';
    this.demo();
    cancelAnimationFrame(this.frame);
    const tick = (now) => { this.step(now); this.frame = requestAnimationFrame(tick); };
    this.frame = requestAnimationFrame(tick);
  }

  // Before the count starts (and on the home page) it shows the movement slowly by itself.
  demo() { this.mode = { kind: "demo", at: performance.now() }; this.held = false; }

  beat(e) { this.held = false; this.n = e.n; this.mode = { kind: e.phase, at: performance.now(), length: e.seconds * 1000, bpm: e.bpm, from: this.k }; }

  hold() { this.held = true; }

  rest() { this.mode = { kind: "off", at: performance.now(), length: 900, from: this.k }; this.held = false; }

  effort(now) {
    const m = this.mode, t = now - m.at;
    const rep = (p) => (p < 0.44 ? ease(p / 0.44) : p < 0.54 ? 1 : 1 - ease((p - 0.54) / 0.42));
    if (m.kind === "demo") {
      if (this.side && (this.side.cycle || !this.side.work2)) return rep((t % 5200) / 5200);
      const p = (t % 6400) / 6400; if (this.side?.work2) this.n = Math.floor(t / 6400) % 2 ? 2 : 1;
      return p < 0.18 ? ease(p / 0.18) : p < 0.62 ? 1 : 1 - ease((p - 0.62) / 0.2);
    }
    if (m.kind === "rep") return rep(Math.min(1, t / m.length));
    if (m.kind === "on") return mix(m.from, 1, ease(t / 700));
    return mix(m.from ?? 0, 0, ease(t / 800));
  }

  step(now) {
    const passed = Math.min(60, now - this.last); this.last = now;
    if (this.held) return;
    let k = this.effort(now);
    if (still.matches) k = Math.round(k);
    this.k = k;
    if (this.side?.cycle && this.mode.kind !== "off") this.cycleAt += (passed / 1000) * ((this.mode.bpm || 84) / 120) * (still.matches ? 0.25 : 1);
    const settle = this.mode.kind === "off" && !this.side?.cycle ? Math.sin(now / 1100) * 0.008 : 0;
    let paths, glows, strain = k;
    if (this.side) {
      const body = sideBody(this.side.pose(Math.max(0, k + settle), this.cycleAt, this.n));
      paths = sidePaths(body); glows = sideGlow(body);
      if (this.side.cycle) strain = 0.3 + 0.7 * Math.max(0, Math.sin(2 * Math.PI * this.cycleAt));
      if (this.side.moving) {
        const shift = (this.cycleAt * 150) % 48;
        this.svg.querySelector(".mark").setAttribute("d", Array.from({ length: 7 }, (_, i) => { const x = 306 - ((i * 48 + shift) % 336); return x > 24 && x < 284 ? `M${x} ${FLOOR + 14}h12` : ""; }).join(""));
      }
    } else [paths, glows] = frontPaths(k, now);
    for (const [name, shape] of Object.entries(paths)) {
      const el = this.parts[name], placed = typeof shape === "object", d = placed ? shape.d : shape;
      el.setAttribute("d", d);
      if (placed) el.setAttribute("transform", shape.at);
      if (this.glow[name]) {
        this.glow[name].setAttribute("d", glows[name]);
        const off = this.side?.work2 && (this.n % 2 ? this.side.work2 : this.side.work).includes(name);
        this.glow[name].style.opacity = off ? 0 : Math.max(0, Math.min(1, (strain - 0.12) * 1.6)).toFixed(2);
      }
    }
  }

  hide() { cancelAnimationFrame(this.frame); this.svg.innerHTML = ""; this.id = null; }
}
