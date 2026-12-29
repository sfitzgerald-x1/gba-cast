// End-to-end check: a temporary Chrome, the page, the encoder and the emulated GBA.  PW=<playwright-core folder> node tools/try.cjs <video file>
const { spawn } = require('child_process'), fs = require('fs'), os = require('os'), path = require('path');
const { chromium } = require(process.env.PW || 'playwright-core');
const film = process.argv[2], root = path.join(__dirname, '..'), port = 8791, out = path.join(root, 'build'), wait = (ms) => new Promise((r) => setTimeout(r, ms));
let bad = 0; const ok = (what, yes, more = '') => { if (!yes) bad++; console.log(yes ? 'ok  ' : 'FAIL', what, more); };
(async () => {
  const g = spawn(path.join(root, 'gba-cast'), ['--no-open', '--no-sound', '--port', port], { stdio: ['ignore', 'pipe', 'inherit'] }); let log = ''; g.stdout.on('data', (d) => log += d);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'gba-cast-'));
  const b = await chromium.launchPersistentContext(dir, { channel: 'chrome', headless: true, viewport: { width: 1440, height: 780 }, deviceScaleFactor: 2, args: ['--auto-accept-this-tab-capture', '--mute-audio', '--autoplay-policy=no-user-gesture-required'] });
  try {
    const p = b.pages()[0]; p.on('pageerror', (e) => ok('no page error', false, e.message)); await p.goto(`http://localhost:${port}/`); await wait(1000);
    await p.setInputFiles('#file', film); await wait(3500);
    const st = () => p.evaluate(() => ({ ...player.state(), fill, pictures })), a = await st(); await wait(3000); const c = await st();
    ok('screen on the page updates', c.pictures - a.pictures > 80, `${((c.pictures - a.pictures) / 3).toFixed(1)} pictures a second`); await p.screenshot({ path: `${out}/page.png` });
    await p.evaluate(() => player.restart()); await wait(500);
    const click = async (n) => { await p.click(`#gba button[aria-label^="${n}:"]`, { delay: 30 }); await wait(450); return st(); }, key = async (k) => { await p.keyboard.press(k, { delay: 5 }); await wait(450); return st(); };
    for (const [how, press, k] of [['click', click, { A: 'A', B: 'B', Up: 'Up', Down: 'Down', Left: 'Left', Right: 'Right', Start: 'Start', Select: 'Select' }], ['key', key, { A: 'x', B: 'z', Up: 'ArrowUp', Down: 'ArrowDown', Left: 'ArrowLeft', Right: 'ArrowRight', Start: 'Enter', Select: 'Backspace' }]]) {
      let s0 = await st(), s = await press(k.A); ok(`${how} A pauses`, s0.state === 1 && s.state === 2); const t = s.time;
      s = await press(k.Right); ok(`${how} Right skips 10 s`, Math.abs(s.time - t - 10) < .6, `${t.toFixed(1)} to ${s.time.toFixed(1)}`);
      s = await press(k.Left); ok(`${how} Left goes back 10 s`, Math.abs(s.time - t) < .6, s.time.toFixed(1));
      s = await press(k.B); ok(`${how} B mutes`, s.muted); const v = s.volume; s = await press(k.Down); ok(`${how} Down lowers volume`, Math.round(v - s.volume) === 5); s = await press(k.Up); ok(`${how} Up raises volume`, Math.round(s.volume - v) === 0);
      const f = s.fill; s = await press(k.Select); ok(`${how} Select switches fit and fill`, s.fill !== f); s = await press(k.Start); ok(`${how} Start goes to the beginning`, s.time < .6); s = await press(k.A); ok(`${how} A plays`, s.state === 1);
    }
    const box = await p.locator('#gba button[aria-label^="A:"]').boundingBox(); await p.mouse.move(box.x + 20, box.y + 20); await p.mouse.down(); await wait(100); ok('button looks pressed', await p.evaluate(() => caps.A.classList.contains('down'))); await p.mouse.up(); await wait(150); ok('button comes back up', await p.evaluate(() => !document.querySelector('.cap.down')));
  } finally { await b.close(); g.kill(); fs.rmSync(dir, { recursive: true, force: true }); }
  console.log(log.split('\n').filter((l) => /fps/.test(l) && !/ 0.0 arriving/.test(l)).slice(1, 4).join('\n')); process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e.message); process.exit(1); });
