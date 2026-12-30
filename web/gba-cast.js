// GBA-Cast in the browser: draws the console inside an element and plays video files on it. Nothing is sent anywhere.
//   const cast = await gbaCast(document.querySelector('#gba'), { onstate, onstat, onstart });
//   cast.open(file)   call it from a click, drop or file input, so the browser allows sound
//   cast.press('A')   the same as pressing the button; film controls: toggle, seek(seconds), volume(0 to 1)
// onstate gets { film, name, playing, time, length, volume, muted, error } whenever something changes. onstart: Start was pressed with no film open.
const W = 240, H = 160, LAG = 150; // ms the picture is held back: the sound takes that much longer to get through the GBA
const NAMES = ['A', 'B', 'Select', 'Start', 'Right', 'Left', 'Up', 'Down', 'R', 'L'];
const KEYS = { x: 'A', z: 'B', Backspace: 'Select', Enter: 'Start', ArrowRight: 'Right', ArrowLeft: 'Left', ArrowUp: 'Up', ArrowDown: 'Down', s: 'R', a: 'L' };
const DOES = { A: 'play or pause', B: 'mute', Start: 'play from the beginning', Select: 'fit or fill the screen', Left: 'back 10 seconds', Right: 'forward 10 seconds', Up: 'volume up', Down: 'volume down', L: 'back a minute', R: 'forward a minute' };
const url = (f) => new URL(f, import.meta.url), sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));

export async function gbaCast(el, { onstate = () => {}, onstat = () => {}, onstart = () => {} } = {}) {
  if (!window.OffscreenCanvas || !window.AudioWorkletNode || !HTMLCanvasElement.prototype.transferControlToOffscreen) throw new Error('This browser is too old for GBA-Cast. A current Chrome, Edge, Firefox or Safari works.');
  const lcd = shell(el), encoder = new Worker(url('worker.js'), { type: 'module' }), gba = new Worker(url('worker.js'), { type: 'module' });
  const link = new MessageChannel(), ears = new MessageChannel(), speaker = new MessageChannel(), canvas = lcd.transferControlToOffscreen();
  const film = document.createElement('video'); film.playsInline = true; film.preload = 'auto';
  const small = document.createElement('canvas'); small.width = W; small.height = H; const g = small.getContext('2d', { alpha: false });
  let name = '', error = '', fill = false, opened = 0, sound = null, showing = 'title', hidden = false, due = 0;
  const state = () => onstate({ film: !!name, name, playing: !film.paused && !film.ended, time: film.currentTime, length: film.duration || 0, volume: film.volume, muted: film.muted, error });

  await new Promise((ok, no) => { const bad = (t) => no(new Error(t || 'GBA-Cast could not start.'));
    gba.onmessage = ({ data }) => { if (data.ready) ok(); else if (data.failed) bad(data.failed); else if (data.press) act[data.press](); else if (data.stat) onstat(data.stat); };
    encoder.onmessage = ({ data }) => data.failed && bad(data.failed); gba.onerror = encoder.onerror = (e) => bad(e.message);
    encoder.postMessage({ role: 'encoder', link: link.port1 }, [link.port1]);
    gba.postMessage({ role: 'gba', link: link.port2, ears: ears.port1, speaker: speaker.port1, canvas }, [link.port2, ears.port1, speaker.port1, canvas]); });

  // ---- pictures: every frame of the film, shrunk to the GBA's screen; an even 30 a second go on ----
  const send = (lag) => { const { buffer } = g.getImageData(0, 0, W, H).data; encoder.postMessage({ rgba: buffer, due: performance.now() + lag }, [buffer]); };
  function picture() {
    const w = film.videoWidth, h = film.videoHeight; if (!w) return; const s = (fill ? Math.max : Math.min)(W / w, H / h), a = Math.round(w * s), b = Math.round(h * s);
    g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'; g.drawImage(film, (W - a) >> 1, (H - b) >> 1, a, b); send(film.paused ? 0 : LAG);
  }
  const later = film.requestVideoFrameCallback ? (f) => film.requestVideoFrameCallback(f) : (f) => requestAnimationFrame(f);
  function frame(t) { later(frame); if (showing !== 'film') return; if (Math.abs(t - due) > 500) due = t; if (t < due - 8) return; due = Math.max(due + 1000 / 30, t - 17); picture(); }
  later(frame);
  const title = new Image(); title.src = url('title.png');
  title.decode().then(async () => { for (let i = 0; showing === 'title'; i++) { if (!hidden) { g.drawImage(title, 0, i & 1 ? -H : 0); send(0); } await sleep(i & 1 ? 350 : 650); } }, () => {});
  async function snow(me) { // channel static while a film opens
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, t0 = performance.now(); showing = 'snow'; encoder.postMessage({ clear: true });
    do { for (let y = 0; y < H; y += 4) for (let x = 0; x < W; x += 4) { g.fillStyle = calm ? '#111' : ['#111', '#333', '#666', '#999', '#ccc'][Math.random() * 5 | 0]; g.fillRect(x, y, 4, 4); } send(0); await sleep(34); } while (me === opened && (performance.now() - t0 < 450 || (!film.error && film.readyState < 2 && performance.now() - t0 < 20000)));
  }

  // ---- sound: film -> levelled, because 8 bits need it -> GBA -> speakers. The film itself is never heard. ----
  async function listen() {
    const c = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' }), live = c.resume(); await c.audioWorklet.addModule(url('audio.js'));
    const even = new DynamicsCompressorNode(c, { threshold: -20, knee: 12, ratio: 4, attack: .004, release: .15 }), low = [0, 1].map(() => new BiquadFilterNode(c, { type: 'lowpass', frequency: 8000, Q: .7 }));
    const ear = new AudioWorkletNode(c, 'ears'), out = new AudioWorkletNode(c, 'speaker', { numberOfInputs: 0, outputChannelCount: [2] });
    ear.port.postMessage(ears.port2, [ears.port2]); out.port.postMessage(speaker.port2, [speaker.port2]);
    c.createMediaElementSource(film).connect(even).connect(low[0]).connect(low[1]).connect(ear).connect(c.destination); out.connect(c.destination);
    c.onstatechange = () => gba.postMessage({ sounding: c.state === 'running' }); live.then(c.onstatechange, () => {}); return c;
  }
  const play = async () => { if (!name) return; if (sound) sound.then((c) => c.resume()).catch(() => {}); try { await film.play(); error = ''; } catch (e) { if (e.name === 'NotAllowedError') error = 'Press A or Play to start.'; } state(); };
  async function open(file) {
    const me = ++opened; error = ''; if (film.src) URL.revokeObjectURL(film.src); film.pause(); sound = sound || listen(); name = file.name; film.src = URL.createObjectURL(file); const go = play(); state();
    try { await sound; } catch (e) { error = 'Sound could not start: ' + e.message; }
    await snow(me); if (me !== opened) return; showing = 'film'; await go; picture();
  }
  const act = {
    toggle: () => { if (!name) return; film.paused || film.ended ? play() : film.pause(); }, seek: (t) => { if (name) film.currentTime = Math.max(0, Math.min((film.duration || 1) - .1, t)); }, volume: (v) => { film.muted = false; film.volume = Math.max(0, Math.min(1, v)); },
    A: () => act.toggle(), B: () => { film.muted = !film.muted; }, Start: () => { if (name) { film.currentTime = 0; play(); } else onstart(); }, Select: () => { fill = !fill; if (showing === 'film') picture(); },
    Left: () => act.seek(film.currentTime - 10), Right: () => act.seek(film.currentTime + 10), L: () => act.seek(film.currentTime - 60), R: () => act.seek(film.currentTime + 60), Up: () => act.volume(film.volume + .05), Down: () => act.volume(film.volume - .05),
  };
  for (const e of ['play', 'pause', 'ended', 'timeupdate', 'volumechange', 'durationchange', 'seeked']) film.addEventListener(e, state);
  film.addEventListener('seeked', () => { if (film.paused && showing === 'film') picture(); });
  film.addEventListener('error', () => { if (!film.src) return; name = ''; error = 'This browser cannot play that file. MP4 (H.264) and WebM usually work.'; state(); });
  let resume = false; document.addEventListener('visibilitychange', () => { hidden = document.hidden; if (hidden) { resume = !film.paused; film.pause(); } gba.postMessage({ awake: !hidden }); if (!hidden && resume) play(); }); // rest while out of sight

  const hold = buttons(el, (keys) => gba.postMessage({ keys }));
  return { open, press: async (n) => { hold(n, 'call', true); await sleep(80); hold(n, 'call', false); }, toggle: act.toggle, seek: act.seek, volume: act.volume, film, close: () => { film.pause(); opened++; showing = ''; encoder.terminate(); gba.terminate(); if (sound) sound.then((c) => c.close()); el.replaceChildren(); } };
}

// ---- the console ----
function shell(el) {
  el.classList.add('gba-cast'); el.setAttribute('role', 'group'); el.setAttribute('aria-label', 'Game Boy Advance');
  const i = new Image(1536, 940), c = document.createElement('canvas'); i.src = url('shell.webp'); i.alt = ''; i.draggable = false; c.width = 960; c.height = 640; c.setAttribute('role', 'img'); c.setAttribute('aria-label', "The GBA's screen"); el.replaceChildren(i, c); return c;
}
function buttons(el, send) { // returns hold(name, who, down); who is a key, a pointer or a pad, so two of them can share a button
  const held = new Map(), caps = {}; let sent = 0;
  const spots = { Up: [207, 330, 80, 76], Down: [207, 458, 80, 76], Left: [141, 394, 76, 80], Right: [273, 394, 76, 80], A: [1392, 356, 116, 116], B: [1263, 430, 116, 116], Start: [226, 612, 190, 74, 1], Select: [226, 702, 190, 74, 1], L: [195, 122, 270, 100, 1], R: [1337, 122, 270, 100, 1] };
  for (const [name, x, y, w, h, clip] of [['A', 1332, 296, 120, 120, 'circle(50%)'], ['B', 1203, 370, 120, 120, 'circle(50%)'], ['Start', 250, 582, 66, 66, 'circle(50%)'], ['Select', 250, 672, 66, 66, 'circle(50%)'], ['pad', 98, 284, 218, 222, 'polygon(31% 0,69% 0,69% 31%,100% 31%,100% 69%,69% 69%,69% 100%,31% 100%,31% 69%,0 69%,0 31%,31% 31%)'],
    ['L', 55, 68, 285, 116, 'polygon(0 96%,5% 58%,20% 20%,45% 3%,97% 3%,88% 12%,62% 34%,30% 53%,12% 70%,5% 98%)'], ['R', 1196, 68, 285, 116, 'polygon(100% 96%,95% 58%,80% 20%,55% 3%,3% 3%,12% 12%,38% 34%,70% 53%,88% 70%,95% 98%)']]) {
    const c = caps[name] = document.createElement('div'); c.className = 'cap' + (/^[LR]$/.test(name) ? ' flat' : name === 'pad' ? ' pad' : ''); el.append(c); // a copy of the button cut from the shell, shown pressed
    Object.assign(c.style, { left: x / 15.36 + '%', top: y / 9.4 + '%', width: w / 15.36 + '%', height: h / 9.4 + '%', clipPath: clip, backgroundImage: `url(${url('shell.webp')})`, backgroundSize: 153600 / w + '% ' + 94000 / h + '%', backgroundPosition: x / (1536 - w) * 100 + '% ' + y / (940 - h) * 100 + '%' });
  }
  function hold(name, by, on) {
    const s = held.get(name) || new Set(); if (on) s.add(by); else s.delete(by); held.set(name, s); const v = NAMES.reduce((m, n, i) => m | (held.get(n)?.size ? 1 << i : 0), 0); if (v === sent) return; sent = v;
    for (const [n, c] of Object.entries(caps)) c.classList.toggle('down', !!(v >> NAMES.indexOf(n) & 1)); caps.pad.dataset.d = ['Up', 'Down', 'Left', 'Right'].find((n) => v >> NAMES.indexOf(n) & 1) || ''; caps.pad.classList.toggle('down', !!caps.pad.dataset.d); send(v);
  }
  for (const [name, [x, y, w, h, bar]] of Object.entries(spots)) {
    const b = document.createElement('button'); b.type = 'button'; b.title = name + ': ' + DOES[name]; b.setAttribute('aria-label', b.title); if (bar) b.className = 'bar';
    Object.assign(b.style, { left: (x - w / 2) / 15.36 + '%', top: (y - h / 2) / 9.4 + '%', width: w / 15.36 + '%', height: h / 9.4 + '%' });
    b.onpointerdown = (e) => { if (e.button) return; e.preventDefault(); b.setPointerCapture(e.pointerId); hold(name, 'pointer', true); }; b.onpointerup = b.onpointercancel = b.onlostpointercapture = () => hold(name, 'pointer', false);
    b.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); hold(name, 'focus', true); } }; b.onkeyup = (e) => { if (e.key === 'Enter' || e.key === ' ') hold(name, 'focus', false); }; b.onblur = () => hold(name, 'focus', false); el.append(b);
  }
  const key = (e) => KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  addEventListener('keydown', (e) => { const n = key(e); if (!n || !el.isConnected || e.metaKey || e.ctrlKey || e.altKey || (e.target.closest && e.target.closest('input, textarea, select, button, a, label, [contenteditable]') && !el.contains(e.target))) return; e.preventDefault(); if (!e.repeat) hold(n, 'key', true); });
  addEventListener('keyup', (e) => { const n = key(e); if (n) hold(n, 'key', false); });
  addEventListener('blur', () => { for (const [n, s] of held) for (const by of [...s]) if (by !== 'pad') hold(n, by, false); });
  const pad = { 0: 'A', 1: 'B', 8: 'Select', 9: 'Start', 12: 'Up', 13: 'Down', 14: 'Left', 15: 'Right', 4: 'L', 5: 'R' }; let timer = 0;
  addEventListener('gamepadconnected', () => { clearInterval(timer); timer = setInterval(() => { const p = navigator.getGamepads().find((q) => q && q.mapping === 'standard'); for (const [i, n] of Object.entries(pad)) hold(n, 'pad', !!(p && p.buttons[i] && p.buttons[i].pressed)); }, 16); });
  return hold;
}
