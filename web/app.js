import { STRINGS } from "./strings.js";
import { EXERCISES, GROUPS, SOURCES } from "./exercises.js";
import { Figure } from "./figure.js";
import { Sea } from "./sea.js";

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const make = (tag, text, props = {}) => Object.assign(document.createElement(tag), { textContent: text ?? "" }, props);

// ------------------------------------------------------------------ what this device remembers

const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem("pm2." + k)) ?? d; } catch { return d; } },
  set: (k, v) => localStorage.setItem("pm2." + k, JSON.stringify(v)),
};
const NEW = { language: "en-IN", habit: "cigarettes", name: "", triggers: [], captions: true, reason: "", plan: "", notes: [], health: "", healthNote: "", healthAt: 0, records: {} };
let me = { ...NEW, ...store.get("me", {}) };
let calls = store.get("calls", []);
let config = { languages: [], phone: false };

const keepsake = {
  async db() {
    return new Promise((ok, no) => {
      const open = indexedDB.open("paanch-minute", 1);
      open.onupgradeneeded = () => open.result.createObjectStore("audio");
      open.onsuccess = () => ok(open.result); open.onerror = () => no(open.error);
    });
  },
  async run(mode, work) {
    const tx = (await this.db()).transaction("audio", mode), req = work(tx.objectStore("audio"));
    return new Promise((ok, no) => { tx.oncomplete = () => ok(req.result); tx.onerror = () => no(tx.error); });
  },
  load() { return this.run("readonly", (s) => s.get("reason")).catch(() => null); },
  save(blob) { return this.run("readwrite", (s) => s.put(blob, "reason")); },
  drop() { return this.run("readwrite", (s) => s.delete("reason")); },
};
let recording = null;

// ------------------------------------------------------------------ words on screen

let t = STRINGS.en, moves = EXERCISES.en;
function paintWords() {
  const ui = me.language === "hi-IN" ? "hi" : "en";
  t = STRINGS[ui]; moves = EXERCISES[ui];
  document.documentElement.lang = ui;
  for (const el of document.querySelectorAll("[data-t]")) el.textContent = t[el.dataset.t];
  $("type-text").placeholder = t.typeHere; $("type-text").setAttribute("aria-label", t.typeHere); $("plan").placeholder = t.planHint;
  $("why").placeholder = t.whyHint; $("health-note").placeholder = t.healthHint; $("more").placeholder = t.moreHint;
  $("health").replaceChildren(...Object.entries(t.healthOptions).map(([value, text]) => new Option(text, value)));
  $("triggers").replaceChildren(...STRINGS.en.triggerList.map((value, i) => {
    const label = document.createElement("label"), box = make("input", "", { type: "checkbox", value, checked: me.triggers.includes(value) });
    label.append(box, make("span", t.triggerList[i]));
    return label;
  }));
  $("how-list").replaceChildren(...t.how.map(([title, text], i) => {
    const div = document.createElement("div"), dd = make("dd", text);
    if (i === t.how.length - 1) dd.append(" ", make("a", t.planSource, { href: "https://pubmed.ncbi.nlm.nih.gov/31414843/", target: "_blank", rel: "noopener" }));
    div.append(make("dt", title), dd);
    return div;
  }));
  $("pick-list").replaceChildren(...GROUPS.map(([group, ids]) => {
    const div = document.createElement("div");
    div.append(make("h3", t.groups[group]), ...ids.map((id) => { const b = make("button", moves[id].name, { type: "button", className: "pick", onclick: () => preview(id, true) }); b.dataset.id = id; return b; }));
    return div;
  }));
  preview(shown);
  paintHome();
}

function show(screen) {
  document.body.dataset.screen = screen; scrollTo(0, 0);
  if (screen === "home") { homeSea.start(); preview(shown); demo.start(); } else { homeSea.stop(); demo.stop(); previewSea.stop(); previewFigure.hide(); }
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text; $("toast").classList.add("on");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("on"), 5000);
}

// The library on the home page: the same coach and the same water as in a call.
const homeSea = new Sea($("home-sea"), { mode: "home", rest: 0.32 }), previewSea = new Sea($("preview-sea"), { rest: 0.3 }), previewFigure = new Figure($("preview-figure"));
let shown = "chair_squats", loop;
function preview(id, tapped) {
  shown = id;
  for (const b of $("pick-list").querySelectorAll(".pick")) b.setAttribute("aria-pressed", b.dataset.id === id);
  if (tapped) $("pick-list").querySelector(`[data-id=${id}]`).scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
  const e = moves[id], body = Figure.can(id);
  $("preview-name").textContent = e.name; $("preview-dose").textContent = e.dose; $("preview-why").textContent = e.why;
  $("preview-tips").replaceChildren(...e.tips.map((x) => make("li", x)));
  $("preview-source").textContent = `${SOURCES[id].who} (${SOURCES[id].what})`; $("preview-source").href = SOURCES[id].url;
  $("preview-figure").style.display = body ? "" : "none"; $("preview-sea").style.display = body ? "none" : "";
  clearInterval(loop);
  if (body) { previewSea.stop(); if (previewFigure.id !== id) previewFigure.show(id); $("preview-figure").setAttribute("aria-label", e.name); return; }
  previewFigure.hide(); previewSea.set(id === "slow_breathing" ? "breath" : id === "urge_surfing" ? "wave" : "voice"); previewSea.start();
  let n = 0;
  const next = () => { if (id === "slow_breathing") previewSea.breath(n++ % 2 ? "out" : "in", 4.500); else if (id === "urge_surfing") previewSea.wave((n++ % 6) + 1, 3); };
  if (id !== "picture") { next(); loop = setInterval(next, id === "slow_breathing" ? 4700 : 3000); }
}

// The handset in the hero plays a short example call on a loop, so the page shows what a call is before anyone reads.
const demo = {
  figure: new Figure($("demo-figure")), turn: 0,
  async start() {
    const mine = ++this.turn, calm = matchMedia("(prefers-reduced-motion: reduce)").matches, on = () => mine === this.turn;
    this.figure.show("chair_squats");
    const bars = [...$("demo-bars").children], say = (who, text) => { $("demo-line").dataset.who = who; $("demo-line").textContent = text; };
    if (calm) { this.figure.hold(); $("demo-count").textContent = "3"; bars.forEach((b, i) => { b.className = i < 3 ? "on" : ""; }); say("asha", t.demoTalk[1][1]); return; }
    let second = 41;
    clearInterval(this.clock); this.clock = setInterval(() => { $("demo-time").textContent = clock(++second); }, 1000);
    while (on()) {
      let n = 0; second = 41; bars.forEach((b) => { b.className = ""; }); $("demo-count").textContent = ""; this.figure.rest();
      for (const [who, text] of t.demoTalk) {
        say(who === "count" ? "asha" : who, text);
        if (who === "count") { n++; $("demo-count").textContent = n; this.figure.beat({ phase: "rep", n, of: 8, seconds: 2.6 }); bars[n - 1].className = "on"; }
        await sleep(who === "count" ? 2600 : 2900);
        if (!on()) return;
      }
    }
  },
  stop() { this.turn++; clearInterval(this.clock); this.figure.hide(); },
};

const eased = (c) => (c.change ? c.change === "easier" : !!c.after && (c.after <= 2 || (c.before && c.after < c.before)));

function best() {
  const wins = {};
  for (const c of calls) if (eased(c)) for (const id of Object.keys(c.did || {})) wins[id] = (wins[id] || 0) + 1;
  return Object.entries(wins).sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}

// The same rule as the server's: two more after a full set, two fewer after one that felt hard.
const nextGoal = (r) => (!r.full ? 8 : r.felt === "hard" ? Math.max(6, r.n - 2) : Math.min(12, r.n + 2));

function usualHour() {
  if (calls.length < 4) return null;
  const hours = {};
  for (const c of calls) { const h = new Date(c.at).getHours(); hours[h] = (hours[h] || 0) + 1; }
  const [hour, n] = Object.entries(hours).sort((a, b) => b[1] - a[1])[0];
  return n >= 2 ? new Date(2020, 0, 1, hour).toLocaleTimeString("en-IN", { hour: "numeric" }) : null;
}

// What Asha is told at the start of every call, in the browser and on the phone. A clean bill of health is asked again after a month.
const profile = () => ({
  name: me.name, habit: me.habit, reason: me.reason, triggers: me.triggers, has_recording: !!recording, best: best(), calls: calls.length, last_plan: me.plan, notes: me.notes, records: me.records,
  health: me.health === "problem" || (me.health && Date.now() - me.healthAt < 30 * 864e5) ? me.health : null, health_note: me.health === "problem" ? me.healthNote : "",
  captions_in: me.captions && me.language !== "en-IN" ? "en-IN" : null,
});

function paintMemory() {
  const items = [], add = (text, drop) => items.push([text, drop]);
  if (me.reason) add(t.memFor(me.reason), () => { me.reason = ""; });
  if (me.health) add(me.health === "fine" ? t.memFine : t.memHealth(me.healthNote || t.healthOptions.problem), () => { me.health = me.healthNote = ""; });
  if (me.triggers.length) add(t.memTriggers(me.triggers.map((x) => t.triggerList[STRINGS.en.triggerList.indexOf(x)] ?? x).join(", ")), () => { me.triggers = []; });
  if (me.plan) add(t.memPlan(me.plan), () => { me.plan = ""; });
  me.notes.forEach((n) => add(n, () => { me.notes = me.notes.filter((x) => x !== n); }));
  $("mem-text").textContent = items.length ? t.memHas : t.memEmpty;
  $("mem-list").replaceChildren(...items.map(([text, drop]) => {
    const li = document.createElement("li"), x = make("button", "×", { type: "button", onclick: () => { drop(); store.set("me", me); paintWords(); } });
    x.setAttribute("aria-label", t.forget(text)); li.append(make("span", text), x);
    return li;
  }));
}

// After a call, its words become a few notes. They wait in `pending`, so closing the page too early loses nothing.
let wipes = 0;
function learn(r) {
  if (Array.isArray(r.notes)) me.notes = r.notes.filter((n) => {       // a name belongs in its own field
    const name = /^(?:name is|name:|goes by|call them|wants to be called) ([\p{L}\p{M}]+)\.?$/iu.exec(n)?.[1];
    if (name && !me.name) me.name = name;
    return !name;
  });
  if (r.health) Object.assign(me, { health: r.health, healthNote: r.health_note || "", healthAt: Date.now() });
  store.set("me", me); paintMemory();
}
const post = (path, body) => fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
async function remember() {
  const turns = store.get("pending", null), mine = wipes;
  if (!turns?.some((x) => x.who === "caller")) return store.set("pending", null);
  try {
    const res = await post("/api/remember", { notes: me.notes, turns });
    if (!res.ok || mine !== wipes) return;
    learn(await res.json()); store.set("pending", null); toast(t.memSaved);
  } catch { /* kept for the next visit */ }
}

// A phone call happens away from this page, so its result is collected once Sarvam has it.
let ringTimer;
async function collectRings() {
  clearTimeout(ringTimer);
  const mine = wipes;
  let rings = store.get("rings", []).filter((r) => Date.now() - r.at < 2.5 * 864e5);
  for (const ring of rings) {
    try {
      const res = await post("/api/after-ring", { attempt: ring.attempt, notes: me.notes }), body = res.ok ? await res.json() : {};
      if (mine !== wipes) return;
      if (!body.ready) continue;
      rings = rings.filter((r) => r !== ring); store.set("rings", rings);
      const c = body.call;
      if (!c.connected) { toast(t.ringMissed); continue; }
      calls.push({ at: c.at ? Date.parse(c.at) : ring.at, seconds: c.seconds, change: c.change, before: null, after: null, did: Object.fromEntries(c.did.map((id) => [id, 1])), plan: c.plan, mode: "steps" });
      store.set("calls", calls.slice(-500)); if (c.plan) me.plan = c.plan;
      learn(body); paintHome(); $("ringer").close(); toast(t.memPhone);
    } catch { /* tried again below */ }
  }
  store.set("rings", rings);
  if (rings.length) ringTimer = setTimeout(collectRings, Date.now() - Math.max(...rings.map((r) => r.at)) < 40 * 60e3 ? 15e3 : 300e3);
}

function paintHome() {
  $("ring").hidden = !config.phone; paintMemory();
  $("keep-text").textContent = recording ? (me.reason ? `“${me.reason}”` : t.keepHas) : t.keepEmpty;
  $("keep-text").classList.toggle("said", !!(recording && me.reason));
  $("keep-record").textContent = recording ? t.again : t.record;
  $("keep-play").hidden = $("keep-delete").hidden = !recording;
  const top = best(), hour = usualHour();
  $("past-summary").textContent = calls.length
    ? [t.pastSummary(calls.length, calls.filter(eased).length), calls.length >= 3 && top && t.works(moves[top].name), hour && t.hour(hour)].filter(Boolean).join(" ") : t.pastEmpty;
  $("strength").replaceChildren(...Object.entries(me.records).filter(([id]) => moves[id]).map(([id, r]) => make("li", t.strength(moves[id].name, r.best, nextGoal(r)))));
  $("calls").replaceChildren(...calls.slice(-5).reverse().map((c) => {
    const li = document.createElement("li"), did = Object.keys(c.did || {}).map((id) => moves[id]?.name).filter(Boolean).join(", ");
    li.append(make("time", new Date(c.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }), { dateTime: new Date(c.at).toISOString() }),
      make("span", [c.trigger && sentence(c.trigger), did, feelingNow(c)].filter(Boolean).join(". ") || t.talked(clock(c.seconds))));
    return li;
  }));
}
const sentence = (x) => x[0].toUpperCase() + x.slice(1);
const feelingNow = (c) => (c.change ? t.changes[c.change] : c.after ? t.feelings[c.after] : "");

// ------------------------------------------------------------------ sound

let ctx;
async function audioContext() {
  ctx ??= new AudioContext();
  if (ctx.state !== "running") await ctx.resume();
  return ctx;
}

async function openMic(onBlock) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  const ac = await audioContext();
  await ac.audioWorklet.addModule("mic.js");
  const source = ac.createMediaStreamSource(stream), node = new AudioWorkletNode(ac, "mic");
  node.port.onmessage = (e) => onBlock(e.data.pcm, e.data.peak);
  source.connect(node);
  return () => { node.port.onmessage = null; source.disconnect(); node.disconnect(); stream.getTracks().forEach((x) => x.stop()); };
}

function wav(blocks) {
  const size = blocks.reduce((n, b) => n + b.byteLength, 0), head = new DataView(new ArrayBuffer(44));
  const word = (at, s) => [...s].forEach((c, i) => head.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF"); head.setUint32(4, 36 + size, true); word(8, "WAVEfmt "); head.setUint32(16, 16, true); head.setUint16(20, 1, true); head.setUint16(22, 1, true);
  head.setUint32(24, 16000, true); head.setUint32(28, 32000, true); head.setUint16(32, 2, true); head.setUint16(34, 16, true); word(36, "data"); head.setUint32(40, size, true);
  return new Blob([head, ...blocks], { type: "audio/wav" });
}

async function playRecording(to) {
  if (!recording) return;
  const ac = await audioContext(), source = ac.createBufferSource();
  source.buffer = await ac.decodeAudioData(await recording.arrayBuffer());
  source.connect(to || ac.destination); source.start();
  await Promise.race([new Promise((r) => { source.onended = r; }), sleep(source.buffer.duration * 1000 + 1500)]);
}

// The ring you hear while the call connects: two short bursts, like an Indian landline.
function ringTone(ac) {
  const gain = ac.createGain(), a = ac.createOscillator(), b = ac.createOscillator();
  a.frequency.value = 400; b.frequency.value = 425; gain.gain.value = 0;
  for (let i = 0; i < 12; i++) for (const at of [0, 0.6]) {
    const s = ac.currentTime + 0.05 + i * 3 + at;
    gain.gain.setValueAtTime(0.05, s); gain.gain.setValueAtTime(0, s + 0.4);
  }
  a.connect(gain); b.connect(gain); gain.connect(ac.destination); a.start(); b.start();
  return () => { gain.disconnect(); a.stop(); b.stop(); };
}

// A soft step sound that keeps the pace while marching or walking.
function metronome(ac, bpm) {
  let next = ac.currentTime + 0.1, n = 0;
  const timer = setInterval(() => {
    while (next < ac.currentTime + 0.3) {
      const osc = ac.createOscillator(), gain = ac.createGain();
      osc.frequency.value = n++ % 2 ? 196 : 247; gain.gain.setValueAtTime(0.0001, next); gain.gain.exponentialRampToValueAtTime(0.12, next + 0.008); gain.gain.exponentialRampToValueAtTime(0.0001, next + 0.11);
      osc.connect(gain); gain.connect(ac.destination); osc.start(next); osc.stop(next + 0.12); next += 60 / bpm;
    }
  }, 80);
  return () => clearInterval(timer);
}

// ------------------------------------------------------------------ the call

const figure = new Figure($("figure")), sea = new Sea($("sea"), { mode: "voice", rest: 0.36 });
const WATER = { breath: "breath", wave: "wave" };

class LiveCall {
  async start() {
    store.set("pending", null);
    Object.assign(this, { turns: [], line: 0, next: 0, sources: new Set(), muted: false, began: 0, closed: false, level: 0, feeling: {}, doing: null });
    show("live"); this.stage("talk"); this.status("connecting"); sea.set("voice"); sea.start();
    for (const id of ["caption", "caption-translated", "you"]) $(id).textContent = "";
    this.choices([]); $("timer").textContent = "0:00"; $("help").hidden = true; $("type").hidden = true;
    $("mute").querySelector("span").textContent = t.mute; $("mute").setAttribute("aria-pressed", "false"); $("mute").disabled = false;
    const ac = await audioContext();
    this.out = ac.createGain(); this.analyser = ac.createAnalyser(); this.analyser.fftSize = 512;
    this.out.connect(this.analyser); this.analyser.connect(ac.destination);
    this.stopRing = ringTone(ac);
    try {
      this.closeMic = await openMic((pcm, peak) => {
        this.level = this.muted ? 0 : peak;
        if (this.live && this.ws.readyState === 1) this.ws.send(this.muted ? new ArrayBuffer(pcm.byteLength) : pcm);
      });
    } catch { this.typing(); toast(t.micBlocked); $("mute").disabled = true; }
    if (this.closed) return this.cleanup();
    navigator.wakeLock?.request("screen").then((l) => { this.lock = l; }).catch(() => {});
    this.ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/call`);
    this.ws.binaryType = "arraybuffer";
    this.ws.onopen = () => this.ws.send(JSON.stringify({ type: "start", language: me.language, profile: profile() }));
    this.ws.onmessage = (e) => (typeof e.data === "string" ? this.event(JSON.parse(e.data)) : this.sound(e.data));
    this.ws.onclose = () => { if (!this.result) this.finish(null); };
    this.timer = setInterval(() => { if (this.began) $("timer").textContent = clock((Date.now() - this.began) / 1000); }, 250);
    this.pulse();
  }

  sound(data) {
    if (new DataView(data).getUint32(0, true) < this.line) return;      // a line the caller already talked over
    const pcm = new Int16Array(data.slice(4)), buffer = ctx.createBuffer(1, pcm.length, 24000), ch = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const source = ctx.createBufferSource();
    source.buffer = buffer; source.connect(this.out);
    this.next = Math.max(ctx.currentTime + 0.06, this.next);
    source.start(this.next); this.next += buffer.duration;
    this.sources.add(source); source.onended = () => this.sources.delete(source);
  }

  hush() { for (const s of this.sources) s.stop(); this.sources.clear(); this.next = 0; }

  stage(name) { $("live").dataset.stage = name; }
  status(key) { this.now = key; $("status").textContent = t[key]; $("live").dataset.state = key === "onHold" ? "hold" : ""; }

  talk() {
    this.doing = null; this.tick?.(); this.tick = null; figure.hide(); this.phase(""); this.stage("talk"); this.status("listening");
    if (sea.mode !== "voice") sea.set("voice");
  }

  phase(word, number = "") { $("phase").textContent = word; $("number").textContent = number; }

  // One segment per repetition, breath or hold; the current one fills in time.
  bars(done, seconds = 0, start = 0) {
    [...$("bars").children].forEach((bar, i) => {
      bar.getAnimations({ subtree: true }).forEach((a) => a.cancel());
      bar.style.setProperty("--full", i < done ? 1 : i === done ? start : 0);
      if (i === done && seconds) bar.animate([{ transform: `scaleX(${start})` }, { transform: "scaleX(1)" }], { duration: seconds * 1000, fill: "forwards", pseudoElement: "::before" });
    });
  }

  // Tapping is as good as speaking: for a noisy street, a quiet office, or no microphone.
  choices(ids) {
    $("choices").setAttribute("aria-label", t.answers);
    $("choices").replaceChildren(...ids.filter((id) => t.choices[id]).map((id) => {
      const [label, text = label] = t.choices[id];
      return make("button", label, { type: "button", onclick: () => { this.choices([]); this.send({ type: "choice", id, text }); } });
    }));
  }

  // The position is shown while Asha explains it, before anything is counted.
  exercise(e) {
    const words = moves[e.id], water = WATER[e.kind];
    this.choices([]);
    if (this.doing?.id !== e.id) {
      $("doing-name").textContent = words.name; $("doing-why").textContent = words.why;
      $("doing-tips").replaceChildren(...words.tips.map((x) => make("li", x)));
      $("bars").replaceChildren(...Array.from({ length: e.kind === "pace" ? 1 : e.of }, () => document.createElement("i")));
      if (water) sea.set(water); else { figure.show(e.id); $("figure").setAttribute("aria-label", words.name); }
      this.phase(water ? "" : t.ready);
    }
    this.doing = e; this.stage(water ? "water" : "body"); this.status("withYou"); this.held(false);
    $("doing-count").textContent = e.done ? this.howFar(e.done) : e.kind === "reps" ? words.dose.replace(/\d+/, e.of) : words.dose;
    $("slower").hidden = $("faster").hidden = e.kind === "wave";
    if (!e.resuming) { this.bars(0); $("you").textContent = ""; }
  }

  howFar(n) { return this.doing.kind === "pace" ? clock(Math.max(0, this.doing.of - n)) : t.count(n, this.doing.of); }

  held(on) { $("hold").textContent = on ? t.resume : t.pause; $("hold").dataset.on = on ? "1" : ""; $("slower").disabled = $("faster").disabled = on; }

  beat(e) {
    if (!this.doing) return;
    this.status("withYou"); this.held(false);
    const { id, kind } = this.doing;
    clearTimeout(this.half);
    if (kind === "pace") {
      figure.beat(e); this.tick?.(); this.tick = metronome(ctx, e.bpm); this.phase(t.phases.pace); this.bars(0, e.seconds, e.n / e.of);
      const ends = Date.now() + e.seconds * 1000;
      clearInterval(this.count); this.count = setInterval(() => { if (this.doing?.kind === "pace" && this.now === "withYou") $("doing-count").textContent = clock(Math.max(0, (ends - Date.now()) / 1000)); }, 250);
      return;
    }
    $("doing-count").textContent = t.count(e.n, e.of);
    if (kind === "reps") {
      const words = id === "wall_pushups" ? t.pushPhases : t.phases.rep;
      figure.beat(e); this.phase(words[0], e.n); this.bars(e.n - 1, e.seconds);
      this.half = setTimeout(() => { $("phase").textContent = words[1]; }, e.seconds * 520);
      $("number").animate([{ transform: "scale(1.18)" }, { transform: "scale(1)" }], { duration: 260, easing: "ease-out" }); navigator.vibrate?.(30);
    } else if (kind === "hold") {
      figure.beat(e); this.phase(e.phase === "on" ? (id === "leg_hold" ? t.phases.on_leg : t.phases.on) : t.phases.off, e.phase === "on" ? e.n : "");
      if (e.phase === "on") { this.bars(e.n - 1, e.seconds); navigator.vibrate?.(60); } else this.bars(e.n);
    } else if (kind === "breath") {
      sea.breath(e.phase, e.seconds); this.phase(t.phases[e.phase]);
      if (e.phase === "in") this.bars(e.n - 1, e.seconds + 6);
    } else if (kind === "wave") { sea.wave(e.n, e.seconds); this.bars(e.n - 1, e.seconds); }
  }

  paused(e) {
    clearTimeout(this.half); clearInterval(this.count); this.tick?.(); this.tick = null; figure.hold(); sea.hold();
    this.status("onHold"); this.held(true); this.phase(t.paused); this.bars(this.doing?.kind === "pace" ? 0 : e.done, 0, this.doing?.kind === "pace" ? e.done / e.of : 0);
    if (this.doing) $("doing-count").textContent = this.doing.kind === "pace" ? this.howFar(e.done) : t.pausedAt(e.done, e.of);
  }

  event(e) {
    if (e.type === "line" || e.type === "heard") { this.turns.push({ who: e.type === "line" ? "asha" : "caller", text: e.text }); store.set("pending", this.turns.slice(-120)); }
    switch (e.type) {
      case "live": this.live = true; this.began = Date.now(); this.stopRing?.(); this.stopRing = null; this.status("listening"); break;
      case "line":
        this.line = e.id; $("caption").lang = me.language; $("caption").textContent = e.text; $("caption-translated").textContent = "";
        break;
      case "translation": if (e.who === "asha" && e.id === this.line) $("caption-translated").textContent = e.text; break;
      case "clear": this.line = e.id; this.hush(); break;
      case "thinking": if (!this.doing) this.status("thinkingNow"); break;
      case "choices": this.choices(e.ids); break;
      case "partial": case "heard": if (e.type === "heard") this.choices([]); $("you").lang = me.language; $("you").textContent = e.text; break;
      case "feeling": this.feeling = e; break;
      case "step": if (e.name === "picture") this.stage("picture"); else if (!this.doing && $("live").dataset.stage !== "talk") this.talk(); break;
      case "exercise": this.exercise(e); break;
      case "beat": this.beat(e); break;
      case "paused": this.paused(e); break;
      case "exercise_done": clearInterval(this.count); this.talk(); break;
      case "play_reason":
        this.stage("keepsake"); this.line++; $("caption").textContent = ""; $("caption-translated").textContent = "";
        $("keepsake").textContent = me.reason ? `“${me.reason}”` : t.yourVoice; $("keepsake").lang = me.language;
        playRecording(this.out).catch(() => {}).then(() => { if (!this.closed) { this.talk(); this.send({ type: "reason_done" }); } });
        break;
      case "help":
        if (e.kind === "listening") break;
        $("help").hidden = false; $("help").textContent = t[e.kind]; $("help").href = e.kind === "emergency" ? "tel:112" : "tel:14416";
        break;
      case "unavailable": this.result = {}; this.cleanup(); show("home"); toast(e.why === "busy" ? t.busy : e.why === "setup" ? t.notReady : t.lost); break;
      case "ended": this.finish(e); break;
    }
  }

  send(message) { if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(message)); }

  typing() { $("type").hidden = false; if (matchMedia("(pointer: fine)").matches) $("type-text").focus(); }

  pulse() {
    if (this.closed) return;
    const data = new Uint8Array(this.analyser.fftSize);
    this.analyser.getByteTimeDomainData(data);
    let peak = 0;
    for (const v of data) peak = Math.max(peak, Math.abs(v - 128) / 128);
    this.smooth = Math.max(peak, (this.smooth || 0) * 0.86);
    sea.voice = Math.min(1, this.smooth * 1.6); sea.you = sea.you * 0.8 + Math.min(1, this.level * 2.2) * 0.2;
    if (this.live && !this.doing && ["speaking", "listening", "thinkingNow"].includes(this.now)) {
      const speaking = ctx.currentTime < this.next;
      if (speaking && this.now !== "speaking") this.status("speaking"); else if (!speaking && this.now === "speaking") this.status("listening");
    }
    requestAnimationFrame(() => this.pulse());
  }

  hangUp() {
    if (this.live) { this.hush(); this.send({ type: "end" }); setTimeout(() => { if (!this.result) this.finish(null); }, 1500); }
    else { this.result = {}; this.cleanup(); show("home"); }
  }

  finish(e) {
    if (this.result) return;
    this.result = e || {};
    const wasLive = this.live, seconds = this.began ? (Date.now() - this.began) / 1000 : 0;
    this.cleanup();
    if (!wasLive) { show("home"); toast(t.lost); return; }
    remember();
    const f = this.feeling, c = { at: Date.now(), seconds: Math.round(e?.seconds ?? seconds), before: e?.before ?? f.before ?? null, after: e ? e.after : f.after ?? null, change: e ? e.change : f.change ?? null,
      did: e?.did ?? {}, trigger: e?.trigger ?? null, plan: e?.plan ?? null, mode: e?.mode ?? "steps", slipped: !!e?.slipped };
    if (e?.reason && !me.reason) me.reason = e.reason;
    if (c.plan) me.plan = c.plan;
    for (const [id, r] of Object.entries(e?.records ?? {})) if (["chair_squats", "wall_pushups"].includes(id)) me.records = { ...me.records, [id]: { ...r, best: Math.max(r.n, me.records[id]?.best ?? 0) } };
    c.next = Object.keys(c.did).filter((id) => me.records[id]).map((id) => [id, nextGoal(me.records[id])]);
    store.set("me", me);
    if (c.seconds < 12 && !c.before) { show("home"); return; }
    calls.push(c); store.set("calls", calls.slice(-500));
    showAfter(c);
  }

  cleanup() {
    this.closed = true; clearInterval(this.timer); clearInterval(this.count); clearTimeout(this.half); this.tick?.(); sea.stop(); this.stopRing?.(); this.hush(); this.closeMic?.(); this.lock?.release().catch(() => {});
    figure.hide(); if (this.ws) { this.ws.onclose = null; this.ws.close(); }
  }
}
let live = null;

// ------------------------------------------------------------------ after the call

const KIND = { march: "seconds", brisk_walk: "seconds", slow_breathing: "breaths", urge_surfing: "plain", picture: "plain" };
let last = null;
function showAfter(c) {
  last = c;
  const listened = c.mode !== "steps", good = eased(c), end = feelingNow(c), did = Object.entries(c.did || {}).filter(([id]) => moves[id]);
  $("after-title").textContent = listened ? t.endListen : good ? t.endEased : end ? t.endSame : t.endPlain;
  $("after-text").textContent = listened ? t.endListenText : t.talked(t.amount.seconds(c.seconds));
  const feel = $("after-feel"), level = (x) => 96 - x * 14, a = level(c.before || 3), b = c.after ? level(c.after) : c.change === "easier" ? Math.min(90, a + 26) : c.change === "harder" ? Math.max(20, a - 14) : a;
  feel.hidden = listened || !end;
  // Two points are known, how it felt at the start and at the end. The line between them is only a link.
  if (!feel.hidden) feel.innerHTML = `<svg viewBox="0 0 620 116" aria-hidden="true"><path d="M8 ${a}C220 ${a} 380 ${b} 612 ${b}V116H8Z" fill="var(--mist)"/><path d="M8 ${a}C220 ${a} 380 ${b} 612 ${b}" fill="none" stroke="var(--deep)" stroke-width="4" stroke-linecap="round"/><circle cx="12" cy="${a}" r="9" fill="var(--deep)"/><circle cx="608" cy="${b}" r="11" fill="var(--you)"/></svg><p><span></span></p><p><span></span></p>`;
  if (!feel.hidden) feel.querySelectorAll("p").forEach((p, i) => { p.firstChild.textContent = i ? t.now : t.when; p.append(i ? end : t.feelings[c.before] ?? ""); });
  $("rate").hidden = listened || !!end;
  $("rate-buttons").replaceChildren(...[5, 4, 3, 2, 1].map((n) => make("button", t.feelings[n], { type: "button", onclick: () => { c.after = n; store.set("calls", calls.slice(-500)); showAfter(c); } })));
  const rows = [];
  if (!listened && c.trigger) rows.push([t.trigger, sentence(c.trigger)]);
  if (did.length) rows.push([t.did, did.map(([id, n]) => { const much = t.amount[KIND[id] || "reps"](n); return moves[id].name + (much ? ` (${much})` : ""); }).join(", ")]);
  if (!listened && c.next?.length) rows.push([t.nextTime, c.next.map(([id, n]) => t.goal(n, moves[id].name)).join(", ")]);
  $("after-list").replaceChildren(...rows.map(([k, v]) => { const div = document.createElement("div"); div.append(make("dt", k), make("dd", v)); return div; }));
  $("plan-form").hidden = $("share").hidden = listened; $("plan").value = c.plan ? sentence(c.plan) : "";
  show("after");
}

// ------------------------------------------------------------------ buttons

// The way in: a few words about you the first time, then a call on your phone or here in the browser.
const phoneOrHere = () => { $("start-form").hidden = true; $("ways").hidden = false; };
let after = phoneOrHere;
function begin(next) {
  if (store.get("met", 0) || me.name || me.reason || calls.length) return next();
  after = next; $("start-form").hidden = false; $("ways").hidden = true;
  $("start-name").value = me.name; $("start-habit").value = me.habit; $("start-why").value = me.reason;
  $("start-language").replaceChildren(...[...$("language").options].map((o) => new Option(o.text, o.value))); $("start-language").value = me.language;
  $("start").showModal();
}
$("start-form").onsubmit = (e) => {
  e.preventDefault();
  const why = $("start-why").value.trim();
  Object.assign(me, { name: $("start-name").value.trim(), habit: $("start-habit").value, language: $("start-language").value, reasonTyped: why !== me.reason ? !!why : me.reasonTyped, reason: why });
  store.set("me", me); store.set("met", 1); $("language").value = me.language; paintWords(); paintHome(); after();
};
for (const b of document.querySelectorAll("#start .close")) b.onclick = () => $("start").close();
$("call").onclick = () => (config.phone ? begin(() => { phoneOrHere(); if (!$("start").open) $("start").showModal(); }) : callHere());
$("way-here").onclick = () => { $("start").close(); callHere(); };
$("way-phone").onclick = () => { $("start").close(); openRinger(); };
const callHere = async () => {
  if (live && !live.closed) return;
  live = new LiveCall();
  try { await live.start(); } catch (err) { console.error(err); live.result = {}; live.cleanup(); show("home"); toast(t.lost); }
};
$("end").onclick = () => live.hangUp();
$("mute").onclick = () => { live.muted = !live.muted; $("mute").querySelector("span").textContent = live.muted ? t.unmute : t.mute; $("mute").setAttribute("aria-pressed", live.muted); };
$("show-type").onclick = () => { $("type").hidden = !$("type").hidden; if (!$("type").hidden) $("type-text").focus(); };
$("hold").onclick = () => live.send({ type: $("hold").dataset.on ? "resume" : "pause" });
for (const to of ["slower", "faster"]) $(to).onclick = () => live.send({ type: "pace", to });
$("skip").onclick = () => live.send({ type: "skip" });
$("type").onsubmit = (e) => { e.preventDefault(); const text = $("type-text").value.trim(); if (text) live.send({ type: "text", text }); $("type-text").value = ""; };
$("plan-form").onsubmit = (e) => { e.preventDefault(); me.plan = last.plan = $("plan").value.trim(); store.set("me", me); store.set("calls", calls.slice(-500)); toast(t.planSaved); };
$("done").onclick = () => { paintHome(); show("home"); };
$("share").onclick = async () => {
  const text = t.shareText();
  try { if (navigator.share) await navigator.share({ text, url: location.origin }); else { await navigator.clipboard.writeText(`${text} ${location.origin}`); toast(t.copied); } } catch { /* closed by the user */ }
};

$("language").onchange = () => { me.language = $("language").value; store.set("me", me); paintWords(); demo.start(); };
const openSetup = () => {
  $("habit").value = me.habit; $("name").value = me.name; $("captions").checked = me.captions; $("why").value = me.reason; $("more").value = "";
  $("health").value = me.health; $("health-note").value = me.healthNote; $("health-what").hidden = me.health !== "problem"; $("setup").showModal();
};
$("open-setup").onclick = $("mem-edit").onclick = openSetup;
$("health").onchange = () => { $("health-what").hidden = $("health").value !== "problem"; };
$("setup").onclose = () => {
  if ($("setup").returnValue !== "ok") return;
  const why = $("why").value.trim(), more = $("more").value.split(/[\n.;।]+/).map((x) => x.trim()).filter(Boolean);
  Object.assign(me, { reason: why, reasonTyped: why !== me.reason ? !!why : me.reasonTyped, health: $("health").value, healthNote: $("health").value === "problem" ? $("health-note").value.trim() : "", healthAt: Date.now(),
    notes: [...more, ...me.notes.filter((n) => !more.includes(n))].slice(0, 10), habit: $("habit").value, name: $("name").value.trim(), captions: $("captions").checked, triggers: [...$("triggers").querySelectorAll("input:checked")].map((x) => x.value) });
  store.set("me", me); $("setup").returnValue = ""; paintHome();
};
$("wipe").onclick = async () => {
  wipes++; clearTimeout(ringTimer);
  await keepsake.drop().catch(() => {}); ["me", "calls", "pending", "rings", "met"].forEach((k) => localStorage.removeItem("pm2." + k));
  recording = null; calls = []; me = { ...NEW, language: me.language };
  $("setup").close(); paintWords(); toast(t.wiped);
};

let recorder = null;
const recSea = new Sea($("rec-sea"), { rest: 0.4 });
$("keep-record").onclick = async () => {
  const blocks = [];
  try {
    const stop = await openMic((pcm, peak) => { blocks.push(pcm); recSea.you = peak; $("rec-time").textContent = clock(blocks.length / 10); if (blocks.length >= 200) $("rec-stop").click(); });
    recorder = { blocks, stop };
    recSea.set("voice"); recSea.start(); $("rec-time").textContent = "0:00"; $("recorder").showModal();
  } catch { toast(t.micBlocked); }
};
function stopRecorder() { const r = recorder; recorder = null; recSea.stop(); r?.stop(); if ($("recorder").open) $("recorder").close(); return r; }
$("rec-cancel").onclick = stopRecorder;
$("recorder").onclose = () => recorder && stopRecorder();
$("rec-stop").onclick = async () => {
  const r = stopRecorder();
  if (!r) return;
  if (r.blocks.length < 15) return toast(t.recShort);
  recording = wav(r.blocks); if (!me.reasonTyped) me.reason = ""; store.set("me", me);
  await keepsake.save(recording); paintHome(); toast(t.recSaved);
  const form = new FormData(); form.append("file", recording, "reason.wav"); form.append("language", me.language);
  try { const res = await fetch("/api/transcribe", { method: "POST", body: form }); if (res.ok && !me.reasonTyped) { me.reason = (await res.json()).text; store.set("me", me); paintHome(); } } catch { /* the recording itself still works */ }
};
$("keep-play").onclick = () => playRecording();
$("keep-delete").onclick = async () => { await keepsake.drop(); recording = null; if (!me.reasonTyped) me.reason = ""; store.set("me", me); paintHome(); };

function openRinger() {       // the code is asked for only when the link did not bring it
  $("ring-status").textContent = ""; $("ring-code").value ||= store.get("code", ""); $("ring-code-field").hidden = !!$("ring-code").value;
  $("ring-now").disabled = false; if (!$("ringer").open) $("ringer").showModal(); $("ring-number").focus();
}
$("ring").onclick = () => begin(() => { if ($("start").open) $("start").close(); openRinger(); });
$("ring-cancel").onclick = () => $("ringer").close();
$("ring-form").onsubmit = async (e) => {
  e.preventDefault();
  $("ring-status").textContent = "…"; $("ring-now").disabled = true;
  try {
    const code = $("ring-code").value.trim(), res = await post("/api/ring", { number: $("ring-number").value, code, language: me.language, profile: profile() });
    const body = await res.json();
    if (res.ok) {
      store.set("code", code); store.set("rings", [...store.get("rings", []), { attempt: body.attempt, at: Date.now() }]);
      clearTimeout(ringTimer); ringTimer = setTimeout(collectRings, 45e3);
    }
    if (res.status === 403) $("ring-code-field").hidden = false;
    $("ring-status").textContent = res.ok ? t.ringing : body.error || t.lost;
    if (res.ok) return setTimeout(() => { $("ring-now").disabled = false; }, 20e3);       // one tap, one call
  } catch { $("ring-status").textContent = t.lost; }
  $("ring-now").disabled = false;
};

// ------------------------------------------------------------------ the introduction: four scenes, under fifteen seconds

const introSea = new Sea($("intro-sea"), { rest: 0.3 }), introFigure = new Figure($("intro-figure"));
const intro = {
  at: 0, auto: true,
  open() { this.auto = !matchMedia("(prefers-reduced-motion: reduce)").matches; $("intro").showModal(); demo.stop(); introSea.start(); this.go(0); },
  go(i) {
    this.at = i; clearTimeout(this.timer); clearInterval(this.count); $("intro-stage").dataset.scene = i;
    const last = i === t.intro.length - 1, length = 3600;
    $("intro-title").textContent = i === 1 && !config.phone ? t.introWeb : t.intro[i][0]; $("intro-text").textContent = t.intro[i][1];
    $("intro-bars").replaceChildren(...t.intro.map(([title], n) => {
      const b = make("button", "", { type: "button", className: n < i ? "done" : n === i ? "now" : "", onclick: () => { this.auto = false; this.go(n); } });
      b.setAttribute("aria-label", title); if (n === i) b.setAttribute("aria-current", "step"); b.style.setProperty("--time", this.auto && !last ? `${length}ms` : "0ms");
      return b;
    }));
    $("intro-next").hidden = last; $("intro-call").hidden = $("intro-built").hidden = !last; $("intro-skip").textContent = last ? t.look : t.skipIntro;
    introSea.set(i === 0 ? "wave" : "voice"); if (i === 0) introSea.wave(4, 2.6);
    introFigure.hide(); $("intro-count").textContent = "";
    if (i === 2) {
      let n = 0; introFigure.show("chair_squats");
      const beat = () => { n = n % 8 + 1; $("intro-count").textContent = n; introFigure.beat({ phase: "rep", n, of: 8, seconds: 1.75 }); };
      beat(); if (this.auto) this.count = setInterval(beat, 1800);
    }
    $("intro-notes").replaceChildren(...t.introNotes.map((x) => make("li", x)));
    if (this.auto && !last) this.timer = setTimeout(() => this.go(i + 1), length);
  },
};
$("open-intro").onclick = () => intro.open();
$("intro-next").onclick = () => { intro.auto = false; intro.go(intro.at + 1); };
$("intro-skip").onclick = () => $("intro").close();
$("intro-call").onclick = () => { $("intro").close(); $("call").click(); };
$("intro").onclick = (e) => { if (e.target === $("intro")) $("intro").close(); };
$("intro").onclose = () => { clearTimeout(intro.timer); clearInterval(intro.count); introSea.stop(); introFigure.hide(); store.set("intro", 1); if (document.body.dataset.screen === "home") demo.start(); };

// ------------------------------------------------------------------ start

// A link such as /?code=... carries the access code for phone calls, so a judge does not have to type it.
const given = new URLSearchParams(location.search).get("code");
if (given) { store.set("code", given.slice(0, 60)); history.replaceState(null, "", location.pathname); }
paintWords(); show("home");
if (!store.get("intro", 0)) intro.open();
[config, recording] = await Promise.all([fetch("/api/config").then((r) => r.json()).catch(() => config), keepsake.load()]);
$("language").replaceChildren(...config.languages.map((l) => new Option(l.own === l.name || innerWidth < 560 ? l.own : `${l.own} (${l.name})`, l.code)));
$("language").value = me.language;
paintWords();
document.body.dataset.ready = "1";
remember(); collectRings();
