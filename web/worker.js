// One file, two workers. The encoder turns pictures into packets; the GBA receives them over its link port, draws and plays sound.
// They are apart so that a slow picture never holds up the sound.
import load from './gba.mjs';
const HZ = 59.7275, SPEED = 2, FPS = 30, W = 240, H = 160, NAMES = ['A', 'B', 'Select', 'Start', 'Right', 'Left', 'Up', 'Down', 'R', 'L'];
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));

async function encoder(gba) {
  const m = await load(); m._web_encoder(SPEED, FPS); const size = m._web_packet_size(), queue = []; let waiting = 0, busy = false, psnr = 0;
  gba.onmessage = () => { waiting--; run(); };                            // the GBA showed one
  async function run() { // the newest picture that is due, while fewer than two are on their way
    if (busy) return; busy = true;
    while (queue.length && waiting < 2) {
      const wait = queue[0].due - performance.now(); if (wait > 0) { await sleep(wait); continue; }
      while (queue.length > 1 && queue[1].due <= performance.now()) queue.shift();
      const { rgba } = queue.shift(); m.HEAPU8.set(new Uint8Array(rgba), m._web_in()); const t = performance.now(), bytes = m._web_encode(); psnr = m._web_psnr();
      const p = m._web_packet(), packet = m.HEAPU8.slice(p, p + size); waiting++; gba.postMessage({ packet, bytes, psnr, ms: performance.now() - t }, [packet.buffer]);
    }
    busy = false;
  }
  onmessage = ({ data }) => { if (data.clear) queue.length = 0; if (data.rgba) { queue.push(data); run(); } };
}

async function gba({ link, ears, speaker, canvas }) {
  const m = await load(); if (m._web_gba(SPEED, FPS)) throw new Error('mGBA did not accept the ROM');
  const out = canvas.getContext('2d', { alpha: false }), small = new OffscreenCanvas(W, H), g = small.getContext('2d', { alpha: false }), img = new ImageData(W, H);
  const dot = new OffscreenCanvas(4, 4), d = dot.getContext('2d'); d.fillStyle = 'rgba(0,0,0,.13)'; d.fillRect(3, 0, 1, 4); d.fillRect(0, 3, 3, 1); const mesh = out.createPattern(dot, 'repeat'); // the faint gap between LCD pixels
  const draw = () => { const p = m._web_screen(); img.data.set(m.HEAPU8.subarray(p, p + W * H * 4)); g.putImageData(img, 0, 0); out.imageSmoothingEnabled = false; out.drawImage(small, 0, 0, canvas.width, canvas.height); out.fillStyle = mesh; out.fillRect(0, 0, canvas.width, canvas.height); };
  let shown = 0, was = 0, repeat = 0, keys = 0, sounding = false, queued = 0, next = performance.now(), awake = true, timer = 0; const stat = { pictures: 0, ms: 0, worst: 0, psnr: 0, steps: 0, stepMs: 0, late: 0, dry: 0 };
  link.onmessage = ({ data }) => { m.HEAPU8.set(data.packet, m._web_packet()); m._web_send(data.bytes); stat.ms += data.ms; stat.worst = Math.max(stat.worst, data.ms); stat.psnr = data.psnr; };
  ears.onmessage = ({ data }) => { if (sounding) { m.HEAP16.set(data, m._web_sound_in() >> 1); m._web_sound(data.length); } };
  speaker.onmessage = ({ data }) => { queued = data.queued; stat.dry = data.dry; };
  onmessage = ({ data }) => { if ('keys' in data) keys = data.keys; if ('sounding' in data) sounding = data.sounding; if ('awake' in data && awake !== data.awake) { awake = data.awake; clearTimeout(timer); next = performance.now(); if (awake) tick(); } };
  function step() {
    const n = m._web_step(keys, 1 + Math.max(-.005, Math.min(.005, (queued - .06) / 8)));  // play a hair faster or slower to keep 60 ms waiting
    if (sounding && n) { const p = m._web_sound_out() >> 1, s = m.HEAP16.slice(p, p + n); speaker.postMessage(s, [s.buffer]); }
    const now = m._web_shown(); if (now !== shown) { stat.pictures += now - shown; for (; shown !== now; shown++) link.postMessage(0); draw(); }
    const k = m._web_keys(), t = performance.now(); let hit = k & ~was; if (hit) repeat = t + 400; else if (k & 0xF0 && t > repeat) { hit = k & 0xF0; repeat = t + 150; } was = k; // held directions repeat
    NAMES.forEach((name, i) => { if (hit >> i & 1) postMessage({ press: name }); });
  }
  function tick() {
    let t = performance.now(); if (t - next > 200) { stat.late++; next = t; }
    while (next <= t) { const a = performance.now(); step(); stat.stepMs += performance.now() - a; stat.steps++; next += 1000 / HZ; }
    timer = setTimeout(tick, Math.max(0, next - performance.now()));
  }
  setInterval(() => { postMessage({ stat: { ...stat, wrong: m._web_wrong(), queued } }); Object.assign(stat, { pictures: 0, ms: 0, worst: 0, steps: 0, stepMs: 0 }); }, 1000);
  draw(); tick(); postMessage({ ready: true });
}
onmessage = ({ data }) => { (data.role === 'encoder' ? encoder(data.link) : gba(data)).catch((e) => postMessage({ failed: String(e && e.message || e) })); };
