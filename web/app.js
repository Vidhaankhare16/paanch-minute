import { STRINGS } from "./strings.js";
import { Figure } from "./figure.js";

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

// ------------------------------------------------------------------ what this phone remembers

const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem("pm." + k)) ?? d; } catch { return d; } },
  set: (k, v) => localStorage.setItem("pm." + k, JSON.stringify(v)),
};
let me = store.get("me", { language: "hi-IN", habit: "cigarettes", name: "", triggers: [], captions: false, reason: "" });
let calls = store.get("calls", []);
let config = { languages: [], moves: {}, phone: false };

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

let t = STRINGS.en;
function paintWords() {
  const ui = me.language === "hi-IN" ? "hi" : "en";
  t = STRINGS[ui];
  document.documentElement.lang = ui;
  for (const el of document.querySelectorAll("[data-t]")) el.textContent = t[el.dataset.t];
  $("type-text").placeholder = t.typeHere;
  $("type-text").setAttribute("aria-label", t.typeHere);
  $("triggers").innerHTML = "";
  STRINGS.en.triggerList.forEach((value, i) => {
    const label = document.createElement("label"), box = document.createElement("input"), text = document.createElement("span");
    box.type = "checkbox"; box.value = value; box.checked = me.triggers.includes(value); text.textContent = t.triggerList[i];
    label.append(box, text); $("triggers").append(label);
  });
  paintHome();
}

function show(screen) { document.body.dataset.screen = screen; scrollTo(0, 0); }

let toastTimer;
function toast(text) {
  $("toast").textContent = text; $("toast").classList.add("on");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("on"), 5000);
}

const wentDown = (c) => c.before && c.after && c.after < c.before;

function bestMove() {
  const drops = {};
  for (const c of calls) if (c.move && c.before && c.after) (drops[c.move] ??= []).push(c.before - c.after);
  const ranked = Object.entries(drops).map(([m, d]) => [m, d.reduce((a, b) => a + b) / d.length]).sort((a, b) => b[1] - a[1]);
  return ranked[0]?.[1] > 0 ? ranked[0][0] : null;
}

function usualHour() {
  if (calls.length < 4) return null;
  const hours = {};
  for (const c of calls) { const h = new Date(c.at).getHours(); hours[h] = (hours[h] || 0) + 1; }
  const [hour, n] = Object.entries(hours).sort((a, b) => b[1] - a[1])[0];
  return n >= 2 ? new Date(2020, 0, 1, hour).toLocaleTimeString("en-IN", { hour: "numeric" }) : null;
}

function paintHome() {
  $("ring").hidden = !config.phone;
  $("keep-text").textContent = recording ? (me.reason ? `“${me.reason}”` : t.keepHas) : t.keepEmpty;
  $("keep-record").textContent = recording ? t.again : t.record;
  $("keep-play").hidden = $("keep-delete").hidden = !recording;
  const down = calls.filter(wentDown).length, best = bestMove(), hour = usualHour();
  $("past-summary").textContent = calls.length
    ? [t.pastSummary(down, Math.round(calls.reduce((s, c) => s + c.seconds, 0) / 60), calls.reduce((s, c) => s + (c.reps || 0), 0)),
       calls.length >= 3 && best && t.works(config.moves[best] || best), hour && t.hour(hour)].filter(Boolean).join(" ")
    : t.pastEmpty;
  $("slips").replaceChildren(...calls.slice(-12).reverse().map((c) => {
    const li = document.createElement("li"), when = document.createElement("time"), score = document.createElement("strong"), long = document.createElement("span");
    when.dateTime = new Date(c.at).toISOString();
    when.textContent = new Date(c.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
    score.textContent = c.before ? (c.after ? `${c.before} → ${c.after}` : `${c.before}`) : "–";
    long.textContent = clock(c.seconds);
    li.append(when, score, long);
    return li;
  }));
}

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

async function playRecording() {
  if (!recording) return;
  const ac = await audioContext(), source = ac.createBufferSource();
  source.buffer = await ac.decodeAudioData(await recording.arrayBuffer());
  source.connect(ac.destination); source.start();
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

// ------------------------------------------------------------------ the call

const figure = new Figure($("figure"));

class LiveCall {
  async start() {
    this.line = 0; this.next = 0; this.sources = new Set(); this.muted = false; this.began = 0; this.closed = false; this.level = 0;
    this.scores = {};
    show("live"); this.stage("ring");
    $("caption").textContent = t.connecting; $("caption").lang = document.documentElement.lang;
    for (const id of ["caption-translated", "you", "count", "move-name", "scores"]) $(id).textContent = "";
    $("meter").textContent = "00:00"; $("help").hidden = true; $("type").hidden = true;
    $("mute").textContent = t.mute; $("mute").setAttribute("aria-pressed", "false"); $("mute").disabled = false;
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
    this.ws.onopen = () => this.ws.send(JSON.stringify({ type: "start", language: me.language, profile: {
      name: me.name, habit: me.habit, reason: me.reason, triggers: me.triggers, has_recording: !!recording,
      best_move: bestMove(), beaten: calls.filter(wentDown).length, captions_in: me.captions && me.language !== "en-IN" ? "en-IN" : null,
    } }));
    this.ws.onmessage = (e) => (typeof e.data === "string" ? this.event(JSON.parse(e.data)) : this.sound(e.data));
    this.ws.onclose = () => { if (!this.result) this.finish(null); };
    this.timer = setInterval(() => { if (this.began) $("meter").textContent = clock((Date.now() - this.began) / 1000); }, 250);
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

  stage(name) { $("stage").dataset.is = name; $("breath").hidden = name !== "breathe"; if (name !== "move") { figure.hide(); $("count").textContent = ""; $("move-name").textContent = ""; } }

  event(e) {
    switch (e.type) {
      case "live": this.live = true; this.began = Date.now(); this.stopRing?.(); this.stopRing = null; this.stage("talk"); break;
      case "line":
        this.line = e.id; $("caption").lang = me.language; $("caption").textContent = e.text; $("caption-translated").textContent = ""; $("you").textContent = "";
        break;
      case "translation": if (e.who === "asha" && e.id === this.line) $("caption-translated").textContent = e.text; break;
      case "clear": this.line = e.id; this.hush(); this.stage("talk"); break;
      case "partial": case "heard": $("you").lang = me.language; $("you").textContent = e.text; break;
      case "score":
        this.scores = e;
        $("scores").textContent = e.before ? (e.after ? `${e.before} → ${e.after}` : `${e.before}/10`) : "";
        break;
      case "move": this.stage("move"); figure.show(e.id, e.beat); $("move-name").textContent = e.name; $("figure").setAttribute("aria-label", e.name); break;
      case "count": figure.count(e.n); $("count").textContent = e.n; $("count").animate([{ transform: "scale(1.25)" }, { transform: "scale(1)" }], { duration: 300 }); navigator.vibrate?.(30); break;
      case "move_done": case "breathe_done": this.stage("talk"); break;
      case "breathe":
        this.stage("breathe"); $("breath-word").textContent = t[e.phase];
        $("breath").style.setProperty("--time", `${e.seconds}s`); $("breath").dataset.phase = e.phase;
        break;
      case "play_reason":
        this.stage("keepsake"); this.line++; $("caption-translated").textContent = ""; $("caption").lang = document.documentElement.lang; $("caption").textContent = me.reason ? `“${me.reason}”` : t.yourVoice;
        playRecording().catch(() => {}).then(() => { this.stage("talk"); this.send({ type: "reason_done" }); });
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

  typing() { $("type").hidden = false; }

  pulse() {
    if (this.closed) return;
    const data = new Uint8Array(this.analyser.fftSize);
    this.analyser.getByteTimeDomainData(data);
    let peak = 0;
    for (const v of data) peak = Math.max(peak, Math.abs(v - 128) / 128);
    this.smooth = Math.max(peak, (this.smooth || 0) * 0.86);
    $("stage").style.setProperty("--voice", this.smooth.toFixed(3));
    $("stage").style.setProperty("--you", Math.min(1, this.level * 2).toFixed(3));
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
    const c = { at: Date.now(), seconds: Math.round(e?.seconds ?? seconds), before: e?.before ?? this.scores.before ?? null, after: e?.after ?? this.scores.after ?? null,
      reps: e?.reps ?? 0, move: e?.move ?? null, mode: e?.mode ?? "steps", slipped: !!e?.slipped };
    if (e?.reason && !me.reason) { me.reason = e.reason; store.set("me", me); }
    if (c.seconds < 8 && !c.before) { show("home"); return; }
    calls.push(c); store.set("calls", calls.slice(-500));
    showSlip(c);
  }

  cleanup() {
    this.closed = true; clearInterval(this.timer); this.stopRing?.(); this.hush(); this.closeMic?.(); this.lock?.release().catch(() => {});
    figure.hide(); if (this.ws) { this.ws.onclose = null; this.ws.close(); }
  }
}
let live = null;

// ------------------------------------------------------------------ the slip

let slipCall = null;
function showSlip(c) {
  slipCall = c;
  const steps = c.mode === "steps", rows = [[t.length, clock(c.seconds)]];
  if (steps && c.before) rows.push([t.before, `${c.before}/10`]);
  if (steps && c.after) rows.push([t.afterwards, `${c.after}/10`]);
  if (c.reps) rows.push([config.moves[c.move] || t.moved, `${c.reps} ${t.reps}`]);
  if (steps && !c.slipped) rows.push([t.cost, t.none]);
  const h = document.createElement("h1"), when = document.createElement("time"), dl = document.createElement("dl"), p = document.createElement("p");
  h.textContent = t.slipTitle; when.textContent = new Date(c.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
  for (const [k, v] of rows) { const dt = document.createElement("dt"), dd = document.createElement("dd"); dt.textContent = k; dd.textContent = v; dl.append(dt, dd); }
  p.textContent = !steps ? t.slipListen : wentDown(c) ? t.slipDown(c.before - c.after) : t.slipSame;
  $("slip").replaceChildren(h, when, dl, p);
  $("rate").hidden = !(steps && c.before && !c.after);
  $("rate-buttons").replaceChildren(...Array.from({ length: 10 }, (_, i) => {
    const b = document.createElement("button"); b.type = "button"; b.textContent = i + 1;
    b.onclick = () => { c.after = i + 1; store.set("calls", calls.slice(-500)); showSlip(c); };
    return b;
  }));
  $("share").hidden = !steps;
  show("after");
}

// ------------------------------------------------------------------ buttons

$("call").onclick = async () => {
  if (live && !live.closed) return;
  live = new LiveCall();
  try { await live.start(); } catch (err) { console.error(err); live.result = {}; live.cleanup(); show("home"); toast(t.lost); }
};
$("end").onclick = () => live.hangUp();
$("mute").onclick = () => { live.muted = !live.muted; $("mute").textContent = live.muted ? t.unmute : t.mute; $("mute").setAttribute("aria-pressed", live.muted); };
$("show-type").onclick = () => { $("type").hidden = !$("type").hidden; if (!$("type").hidden) $("type-text").focus(); };
$("type").onsubmit = (e) => { e.preventDefault(); const text = $("type-text").value.trim(); if (text) live.send({ type: "text", text }); $("type-text").value = ""; };
$("done").onclick = () => { paintHome(); show("home"); };
$("share").onclick = async () => {
  const c = slipCall, text = wentDown(c) ? t.shareText(c.before, c.after, clock(c.seconds)) : t.shareLink;
  try { if (navigator.share) await navigator.share({ text, url: location.origin }); else { await navigator.clipboard.writeText(`${text} ${location.origin}`); toast(t.copied); } } catch { /* closed by the user */ }
};

$("language").onchange = () => { me.language = $("language").value; store.set("me", me); paintWords(); };
$("open-setup").onclick = () => { $("habit").value = me.habit; $("name").value = me.name; $("captions").checked = me.captions; $("setup").showModal(); };
$("setup").onclose = () => {
  if ($("setup").returnValue !== "ok") return;
  Object.assign(me, { habit: $("habit").value, name: $("name").value.trim(), captions: $("captions").checked, triggers: [...$("triggers").querySelectorAll("input:checked")].map((x) => x.value) });
  store.set("me", me); $("setup").returnValue = "";
};
$("wipe").onclick = async () => {
  await keepsake.drop().catch(() => {}); ["me", "calls"].forEach((k) => localStorage.removeItem("pm." + k));
  recording = null; calls = []; me = { ...me, name: "", triggers: [], captions: false, reason: "", habit: "cigarettes" };
  $("setup").close(); paintWords(); toast(t.wiped);
};

let recorder = null;
$("keep-record").onclick = async () => {
  const blocks = [];
  try {
    const stop = await openMic((pcm) => { blocks.push(pcm); $("rec-time").textContent = clock(blocks.length / 10); if (blocks.length >= 200) $("rec-stop").click(); });
    recorder = { blocks, stop };
    $("rec-time").textContent = "00:00"; $("recorder").showModal();
  } catch { toast(t.micBlocked); }
};
function stopRecorder() { const r = recorder; recorder = null; r?.stop(); if ($("recorder").open) $("recorder").close(); return r; }
$("rec-cancel").onclick = stopRecorder;
$("recorder").onclose = () => recorder && stopRecorder();
$("rec-stop").onclick = async () => {
  const r = stopRecorder();
  if (!r) return;
  if (r.blocks.length < 15) return toast(t.recShort);
  recording = wav(r.blocks); me.reason = ""; store.set("me", me);
  await keepsake.save(recording); paintHome(); toast(t.recSaved);
  const form = new FormData(); form.append("file", recording, "reason.wav"); form.append("language", me.language);
  try { const res = await fetch("/api/transcribe", { method: "POST", body: form }); if (res.ok) { me.reason = (await res.json()).text; store.set("me", me); paintHome(); } } catch { /* the recording itself still works */ }
};
$("keep-play").onclick = () => playRecording();
$("keep-delete").onclick = async () => { await keepsake.drop(); recording = null; me.reason = ""; store.set("me", me); paintHome(); };

$("ring").onclick = () => { $("ring-status").textContent = ""; $("ringer").showModal(); };
$("ring-cancel").onclick = () => $("ringer").close();
$("ring-form").onsubmit = async (e) => {
  e.preventDefault();
  $("ring-status").textContent = "…";
  try {
    const res = await fetch("/api/ring", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ number: $("ring-number").value, code: $("ring-code").value, language: me.language, profile: me }) });
    const body = await res.json();
    $("ring-status").textContent = res.ok ? t.ringing : body.error || t.lost;
  } catch { $("ring-status").textContent = t.lost; }
};

// ------------------------------------------------------------------ start

paintWords();
[config, recording] = await Promise.all([fetch("/api/config").then((r) => r.json()).catch(() => config), keepsake.load()]);
$("language").replaceChildren(...config.languages.map((l) => new Option(l.own === l.name ? l.name : `${l.own} (${l.name})`, l.code)));
$("language").value = me.language;
paintWords();
document.body.dataset.ready = "1";
