// Turns the microphone into 100 ms blocks of 16 kHz mono PCM16.
class Mic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000;
    this.at = 0; this.sum = 0; this.n = 0;
    this.out = new Int16Array(1600); this.fill = 0; this.peak = 0;
  }
  process([input]) {
    const samples = input[0];
    if (!samples) return true;
    for (const s of samples) {
      this.sum += s; this.n++; this.at++;
      if (this.at >= this.step) {
        this.at -= this.step;
        const v = Math.max(-1, Math.min(1, this.sum / this.n));
        this.sum = this.n = 0;
        this.peak = Math.max(this.peak, Math.abs(v));
        this.out[this.fill++] = v * 32767;
        if (this.fill === this.out.length) {
          this.port.postMessage({ pcm: this.out.buffer, peak: this.peak }, [this.out.buffer]);
          this.out = new Int16Array(1600); this.fill = 0; this.peak = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("mic", Mic);
