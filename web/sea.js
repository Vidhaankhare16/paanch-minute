// The one picture in this app: a craving is a wave. It rises, it peaks, it passes.
// The same surface carries the home page, Asha's voice, the breathing tide and the urge-surfing swell.
// Cool is the wave. The warm dot is you.
const still = matchMedia("(prefers-reduced-motion: reduce)");

export class Sea {
  constructor(canvas, { mode = "home", rest = 0.3 } = {}) {
    this.canvas = canvas; this.ctx = canvas.getContext("2d"); this.mode = mode; this.rest = rest;
    this.level = rest; this.aim = rest; this.swell = 0; this.crest = 0.5; this.voice = 0; this.you = 0; this.t = 0; this.last = 0; this.dot = true;
  }

  start() { if (this.frame) return; this.last = performance.now(); const tick = (now) => { this.draw(now); this.frame = requestAnimationFrame(tick); }; this.frame = requestAnimationFrame(tick); }
  stop() { cancelAnimationFrame(this.frame); this.frame = 0; }

  set(mode) { this.mode = mode; this.held = false; this.level = mode === "breath" ? 0.24 : this.rest; this.swell = 0; this.crest = 0.5; this.move = null; }

  // Move the water to a new height over a number of seconds.
  go(values, seconds) { this.held = false; this.move = { at: performance.now(), length: seconds * 1000, from: { level: this.level, swell: this.swell, crest: this.crest }, to: values }; }
  hold() { this.held = true; }

  breath(phase, seconds) { this.go({ level: phase === "in" ? 0.66 : 0.24 }, seconds); }
  // Six moments of one wave: far off, noticed, rising, the top, loosening, the shore.
  wave(n, seconds) { this.go({ swell: [0.16, 0.34, 0.68, 0.86, 0.48, 0.05][n - 1], crest: [0.4, 0.43, 0.47, 0.5, 0.62, 0.86][n - 1] }, seconds); }

  height(x, layer) {
    const t = this.t, w = (this.w || 1) / 420, out = (v) => v * (1 - layer * 0.2);
    let y = Math.sin(x * 5.2 * w + t * 0.9 + layer * 1.7) * 0.014 + Math.sin(x * 9.1 * w - t * 0.6 + layer * 2.6) * 0.008;
    if (this.mode === "voice") {
      const near = Math.exp(-(((x - 0.5) / 0.26) ** 2));
      y += near * this.voice * 0.34 * Math.sin(x * 22 * Math.max(0.7, w * 0.6) - t * 5 + layer * 1.1);
    }
    if (this.swell) y += out(this.swell) * 0.62 * Math.exp(-(((x - this.crest + layer * 0.07) / 0.2) ** 2));
    if (this.mode === "home") y += out(0.44) * Math.exp(-(((x - this.homeCrest + layer * 0.075) / 0.13) ** 2)) + out(0.1) * Math.exp(-(((x - this.homeCrest + 0.36) / 0.13) ** 2));
    return this.level + layer * 0.05 + y;
  }

  draw(now) {
    const dt = Math.min(0.05, (now - this.last) / 1000); this.last = now;
    if (!this.held) this.t += dt * (still.matches ? 0.15 : 1);
    const { canvas, ctx } = this, box = canvas.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
    if (!box.width) return;
    if (canvas.width !== Math.round(box.width * dpr) || canvas.height !== Math.round(box.height * dpr)) { canvas.width = Math.round(box.width * dpr); canvas.height = Math.round(box.height * dpr); }
    this.w = box.width; this.homeCrest = box.width > 760 ? 0.72 : 0.62;
    if (this.move && !this.held) {
      const m = this.move, p = Math.min(1, (now - m.at) / m.length), k = 0.5 - 0.5 * Math.cos(Math.PI * p);
      for (const key in m.to) this[key] = m.from[key] + (m.to[key] - m.from[key]) * k;
      if (p === 1) this.move = null;
    } else if (this.held && this.move) this.move.at += dt * 1000;
    const css = getComputedStyle(canvas), W = canvas.width, H = canvas.height, colour = (n) => css.getPropertyValue(n).trim();
    ctx.clearRect(0, 0, W, H);
    for (let layer = 2; layer >= 0; layer--) {
      ctx.beginPath(); ctx.moveTo(0, H);
      for (let i = 0; i <= 120; i++) ctx.lineTo((i / 120) * W, H - this.height(i / 120, layer) * H);
      ctx.lineTo(W, H); ctx.closePath(); ctx.fillStyle = colour(`--sea-${layer}`); ctx.fill();
    }
    const x = this.mode === "home" ? this.homeCrest - 0.075 : 0.5, e = 0.012, at = this.height(x, 0);
    const y = H - at * H, slope = Math.atan2(-(this.height(x + e, 0) - this.height(x - e, 0)) * H, 2 * e * W), r = (this.mode === "home" ? 9 : 10) * dpr * (1 + this.you * 0.9);
    const px = x * W + Math.sin(slope) * r, py = y - Math.cos(slope) * r;
    if (this.you > 0.03) { ctx.beginPath(); ctx.arc(px, py, r + this.you * 26 * dpr, 0, 7); ctx.globalAlpha = 0.18; ctx.fillStyle = colour("--you"); ctx.fill(); ctx.globalAlpha = 1; }
    if (this.dot) { ctx.beginPath(); ctx.arc(px, py, r, 0, 7); ctx.fillStyle = colour("--you"); ctx.fill(); }
  }
}
