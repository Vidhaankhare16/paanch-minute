// The coach's body: eleven joints, moved between poses on the beat that the server keeps.
// Joint order: head, neck, hip, kneeA, footA, kneeB, footB, elbowA, handA, elbowB, handB
const stand = [[120,46],[120,70],[120,130],[116,170],[112,210],[124,170],[128,210],[108,98],[104,124],[132,98],[136,124]];
const side = [[120,46],[120,70],[118,130],[122,170],[118,210],[124,170],[122,210],[126,98],[136,120],[124,98],[132,122]];
const seated = [[96,66],[94,90],[90,148],[134,150],[134,206],[136,152],[138,206],[100,118],[116,140],[98,118],[114,142]];
const chair = "M62 154H112M66 154V210M108 154V210M62 154V88";
const POSES = {
  chair_squats: { a: side, b: [[128,82],[120,104],[86,152],[132,164],[118,210],[134,166],[122,210],[146,112],[172,108],[146,114],[172,110]], prop: "M30 164H78M34 164V210M74 164V210M30 164V104" },
  wall_pushups: {
    a: [[96,58],[96,82],[84,140],[74,174],[62,210],[76,174],[66,210],[128,90],[162,88],[128,94],[162,92]],
    b: [[128,64],[122,86],[98,142],[82,176],[62,210],[84,176],[66,210],[120,112],[162,90],[122,116],[162,94]], prop: "M168 26V212" },
  march: {
    a: stand,
    b: [[120,46],[120,70],[120,130],[92,136],[96,176],[124,170],[128,210],[98,90],[96,66],[140,98],[146,122]],
    c: [[120,46],[120,70],[120,130],[116,170],[112,210],[148,136],[144,176],[100,98],[94,122],[142,90],[144,66]] },
  calf_raises: {
    a: stand,
    b: [[120,30],[120,54],[120,114],[116,154],[114,196],[124,154],[126,196],[104,78],[94,98],[136,78],[146,98]] },
  palm_press: {
    a: [[120,60],[120,84],[120,146],[92,164],[92,208],[148,164],[148,208],[88,118],[108,112],[152,118],[132,112]],
    b: [[120,58],[120,84],[120,146],[92,164],[92,208],[148,164],[148,208],[80,108],[119,108],[160,108],[121,108]], prop: "M76 150H164M80 150V210M160 150V210" },
  leg_raises: {
    a: seated,
    b: [[94,66],[92,90],[90,148],[136,146],[186,140],[136,152],[138,206],[90,120],[84,146],[90,120],[86,146]],
    c: [[94,66],[92,90],[90,148],[134,150],[134,206],[138,146],[188,142],[90,120],[84,146],[90,120],[86,146]], prop: chair },
};
const LIMBS = [[1, 2], [2, 3, 4], [2, 5, 6], [1, 7, 8], [1, 9, 10]];
const still = matchMedia("(prefers-reduced-motion: reduce)");

export class Figure {
  constructor(svg) { this.svg = svg; this.frame = 0; }

  show(move, beat) {
    this.move = POSES[move]; this.beat = beat * 1000; this.rep = 0; this.repAt = 0;
    const prop = this.move.prop ? `<path class="prop" d="${this.move.prop}"/>` : "";
    this.svg.innerHTML = `${prop}<path class="floor" d="M20 214H220"/>` + LIMBS.map(() => '<path class="limb"/>').join("") + '<circle class="head" r="17"/>';
    this.limbs = [...this.svg.querySelectorAll(".limb")];
    this.head = this.svg.querySelector(".head");
    this.draw(this.move.a);
    cancelAnimationFrame(this.frame);
    const tick = (now) => { this.step(now); this.frame = requestAnimationFrame(tick); };
    this.frame = requestAnimationFrame(tick);
  }

  count(n) { this.rep = n; this.repAt = performance.now(); }

  step(now) {
    if (!this.repAt) return;
    const { a, b, c } = this.move;
    const target = c && this.rep % 2 === 0 ? c : b;
    const p = Math.min(1, (now - this.repAt) / (this.beat * 0.94));
    let k = p < 0.42 ? p / 0.42 : p < 0.56 ? 1 : 1 - (p - 0.56) / 0.44;
    k = still.matches ? (p < 0.5 ? 1 : 0) : k * k * (3 - 2 * k);
    this.draw(a.map(([x, y], i) => [x + (target[i][0] - x) * k, y + (target[i][1] - y) * k]));
  }

  draw(j) {
    LIMBS.forEach((limb, i) => this.limbs[i].setAttribute("d", "M" + limb.map((k) => j[k].map((v) => v.toFixed(1)).join(" ")).join("L")));
    this.head.setAttribute("cx", j[0][0]); this.head.setAttribute("cy", j[0][1]);
  }

  hide() { cancelAnimationFrame(this.frame); this.svg.innerHTML = ""; }
}
