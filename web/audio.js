// ears: the film's sound, to 8000-odd Hz of bandwidth and 18157 samples a second, for the GBA. speaker: what the GBA played, to the real speakers.
registerProcessor('ears', class extends AudioWorkletProcessor {
  constructor() { super(); this.b = new Int16Array(256); this.n = 0; this.at = 0; this.last = 0; this.port.onmessage = (e) => { this.to = e.data; }; }
  process([i]) {
    const l = i[0], r = i[1] || l, step = sampleRate / 18157;
    for (let k = 0; k < 128; k++) { const v = l ? (l[k] + r[k]) / 2 : 0;
      for (; this.at < 1; this.at += step) { this.b[this.n++] = Math.max(-1, Math.min(1, this.last + (v - this.last) * this.at)) * 32767; if (this.n === 256) { if (this.to) this.to.postMessage(this.b); this.n = 0; } }
      this.at--; this.last = v; }
    return true;
  }
});
registerProcessor('speaker', class extends AudioWorkletProcessor {
  constructor() { super(); this.b = new Float32Array(1 << 15); this.put = this.get = this.dry = this.t = 0; this.on = false;
    this.port.onmessage = (e) => { this.from = e.data; this.from.onmessage = ({ data }) => { for (const v of data) this.b[this.put++ & 32767] = v / 32768; if (this.put - this.get > 12000) this.get = this.put - 2880; }; }; }
  process(_, [o]) {
    const have = this.put - this.get; if (!this.on) this.on = have > 2880; else if (have < 128) { this.on = false; this.dry++; }
    if (this.on) for (let k = 0; k < 128; k++) { const v = this.b[this.get++ & 32767]; for (const c of o) c[k] = v; }
    if (this.from && ++this.t % 16 === 0) this.from.postMessage({ queued: (this.put - this.get) / sampleRate, dry: this.dry });
    return true;
  }
});
