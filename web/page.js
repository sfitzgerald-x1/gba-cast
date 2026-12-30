// The example page around gba-cast.js.
import { gbaCast } from './gba-cast.js';
const $ = (id) => document.getElementById(id), clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`, ready = 'Files stay on your device. Nothing is uploaded.';
const say = (t, bad) => { if ($('status').textContent !== t) $('status').textContent = t; $('status').className = bad ? 'bad' : ''; };
try {
  const cast = window.cast = await gbaCast($('gba'), { onstat: (s) => { window.stat = s; }, onstart: () => $('file').click(), onstate: (s) => {
    $('controls').hidden = !s.film; $('name').textContent = s.film ? s.name : 'Open a video file'; $('hint').textContent = s.film ? 'Open or drop another' : 'or drop one here';
    $('play').textContent = s.playing ? 'Pause' : 'Play'; $('seek').max = s.length || 1; if (document.activeElement !== $('seek') || s.playing) $('seek').value = s.time; $('seek').setAttribute('aria-valuetext', `${clock(s.time)} of ${clock(s.length)}`); $('time').textContent = `${clock(s.time)} / ${clock(s.length)}`;
    say(s.error || (s.film && s.muted ? 'Muted. Press B for sound.' : ready), !!s.error); } });
  say(ready); const open = (f) => { if (f) cast.open(f); };
  $('file').onchange = (e) => { open(e.target.files[0]); e.target.value = ''; }; $('play').onclick = cast.toggle; $('seek').oninput = (e) => cast.seek(+e.target.value);
  addEventListener('dragover', (e) => { e.preventDefault(); document.body.classList.add('over'); }); addEventListener('dragleave', (e) => { if (!e.relatedTarget) document.body.classList.remove('over'); });
  addEventListener('drop', (e) => { e.preventDefault(); document.body.classList.remove('over'); open(e.dataTransfer.files[0]); });
} catch (e) { say(e.message, true); $('file').disabled = true; }
