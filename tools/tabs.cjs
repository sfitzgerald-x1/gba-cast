// Opens the page in six tabs at once: the newest must work and the others must step aside. PW=<playwright-core folder> node tools/tabs.cjs
const { spawn } = require('child_process'), os = require('os'), fs = require('fs'); const { chromium } = require(process.env.PW); const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const g = spawn(__dirname + '/../gba-cast', ['--no-open', '--no-sound', '--port', '8813'], { stdio: 'ignore' }), dir = fs.mkdtempSync(os.tmpdir() + '/gc-'); let bad = 0; await wait(500);
  const c = await chromium.launchPersistentContext(dir, { channel: 'chrome', headless: true }), tabs = [];
  try {
    for (let i = 0; i < 6; i++) { const p = i ? await c.newPage() : c.pages()[0]; tabs.push(p); await p.goto('http://localhost:8813/', { timeout: 5000 }); await wait(500); }
    const state = await Promise.all(tabs.map((p) => p.evaluate(() => $('status').textContent)));
    const ok = (n, v) => { console.log(v ? 'ok  ' : 'FAIL', n); if (!v) bad++; };
    ok('five older tabs stepped aside', state.slice(0, 5).every((s) => /newer tab/.test(s))); ok('the newest did not', !/newer tab/.test(state[5]));
    ok('the newest can still send', await tabs[5].evaluate(() => Promise.race([fetch('/keys', { method: 'POST', body: '0' }).then((r) => r.ok), new Promise((r) => setTimeout(r, 2000, false))])));
    await tabs[0].reload({ timeout: 5000 }); await wait(500);
    ok('reloading an old tab brings the GBA back to it', !/newer tab/.test(await tabs[0].evaluate(() => $('status').textContent)) && /newer tab/.test(await tabs[5].evaluate(() => $('status').textContent)));
  } catch (e) { console.log('FAIL', e.message.split('\n')[0]); bad++; }
  await c.close(); g.kill(); fs.rmSync(dir, { recursive: true, force: true }); process.exit(bad ? 1 : 0);
})();
