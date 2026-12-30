// Plays raw 240x160 RGB films (30 pictures a second) through the browser build in Node: every picture must reach the GBA's screen exactly.
// usage: node tools/web-test.mjs film.rgb ...
import fs from 'node:fs'; import load from '../web/gba.mjs';
let bad = 0;
for (const path of process.argv.slice(2)) {
  const e = await load(), m = await load(); e._web_encoder(2, 30); if (m._web_gba(2, 30)) throw new Error('mGBA did not accept the ROM');
  const film = fs.readFileSync(path), N = 240 * 160 * 3, n = Math.min(300, Math.floor(film.length / N)), put = [], step = []; let i = 0, late = 0, snd = 0, psnr = 0;
  for (let r = 0; i < n || m._web_shown() < i - late; r++) {
    if (r > n * 2 + 100) { console.log('stuck'); bad = 1; break; }
    if (i < n && r >= i * 59.7275 / 30) {
      if (m._web_waiting() < 2) {
        const p = e._web_in(), H = e.HEAPU8, o = i * N; for (let k = 0; k < 38400; k++) { H[p + k * 4] = film[o + k * 3]; H[p + k * 4 + 1] = film[o + k * 3 + 1]; H[p + k * 4 + 2] = film[o + k * 3 + 2]; }
        const t = performance.now(), bytes = e._web_encode(); put.push(performance.now() - t); psnr += e._web_psnr(); const q = e._web_packet(); m.HEAPU8.set(e.HEAPU8.subarray(q, q + e._web_packet_size()), m._web_packet()); m._web_send(bytes);
      } else late++; i++; }
    const t = performance.now(); snd += m._web_step(0, 1); step.push(performance.now() - t);
  }
  const s = (a) => { a = [...a].sort((x, y) => x - y); return `${(a.reduce((x, y) => x + y) / a.length).toFixed(1)} ms, 99% ${a[Math.floor(a.length * .99)].toFixed(1)}, worst ${a.at(-1).toFixed(1)}`; };
  console.log(`${path}: shown ${m._web_shown()} of ${n}, late ${late}, WRONG ${m._web_wrong()} | PSNR ${(psnr / put.length).toFixed(2)} | encode ${s(put)} (one every 33) | GBA ${s(step)} (one every 17) | sound ${(snd / step.length * 59.7275).toFixed(0)} a second`);
  bad |= m._web_wrong() || late > n / 20;
}
process.exit(bad ? 1 : 0);
