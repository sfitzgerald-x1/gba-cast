"""Turn a --record file into the demo video: the recorded GBA screen, sound and button presses, drawn on token-boy's console.
usage: python reel.py recording.rec out.mp4 [--clips 0,1] [--trim CLIP:FROM:TO] [--ending cover|tape|title|gba|page] [--play 1,3]
The camera stays still on the whole console. Every change of clip is an R press and half a second of the recorded static.
The page ending backs out from the console to the web page (docs/web-page.html), pastes a link there, which plays the first of --play, and, if there is a second, drops in a file, which plays that.
Needs token-boy next to this folder, Pillow, numpy and ffmpeg."""
import argparse, os, struct, subprocess, sys, tempfile, types
from multiprocessing import Pool
import numpy as np
from PIL import Image
TB = os.environ.get("TOKEN_BOY", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../token-boy")); sys.path.insert(0, TB + "/tools")
sys.modules["typing_cost"] = types.ModuleType("typing_cost")  # only needed for the chat demo
import demo_video as D, endings
D.SHELL = TB + "/assets/shell-indigo.png"
W, H, K, FPS, N, SR = D.W, D.H, D.K, 60, 240 * 160 * 3, 48000
SETTLE = 0.35  # seconds the colours need after the static


def index(path):
    """Per refresh of the GBA's screen: time, offset of its picture, buttons, and where its sound starts; then all the sound."""
    rows, snd, total, pic, size = [], [], 0, None, os.path.getsize(path)
    with open(path, "rb") as f:
        while True:
            h = f.read(13)
            if len(h) < 13: break
            t, new, keys, n = struct.unpack("<dBHH", h); s = np.frombuffer(f.read(2 * n), "<i2")
            if new: pic = f.tell(); f.seek(N, 1)
            if f.tell() > size: break
            rows.append((t, pic, keys, total)); snd.append(s); total += len(s)
    marks = {}
    for l in open(path + ".marks"):
        t, kind, *a = l.split()
        if a and kind in ("press", "live", "left"): marks[kind, int(a[0])] = (float(t), float(a[1]) if len(a) > 1 else 0)
    return rows, np.concatenate(snd).astype("f4") / 32768, marks


def lcd(px):
    v = (px * 0.97 + 5).repeat(K, 0).repeat(K, 1); v[K - 1::K] *= 0.88; v[:, K - 1::K] *= 0.88
    return np.clip(v, 0, 255).astype("u1")


def console(px, keys):
    im = D.base(keys).copy(); x, y = D.SHOT["at"]; im[y:y + 160 * K, x:x + 240 * K] = lcd(px); return Image.fromarray(im)


def recorded(path, pic):
    with open(path, "rb") as f: f.seek(pic); return np.frombuffer(f.read(N), "u1").reshape(160, 240, 3).astype("f4")


def title(i): return np.asarray(endings.title(i, 240, 160), "f4")
def small(im): return im.resize((1920, 1080), Image.LANCZOS).tobytes()
def draw(path, pic, keys): return small(console(recorded(path, pic), keys))
def on_gba(i): return small(console(title(i), 0))
def on_page(folder, t, path, pic, drop): return endings.on_page(folder, t, console(title(int(t * FPS)) if pic is None else recorded(path, pic), 0), drop)
def call(a): return a[0](*a[1:])


def stretch(x, n):
    """x made n samples long without changing its pitch: overlapping 24 ms pieces, each placed where it lines up best."""
    L, hop, far = 1152, 576, 300; win = np.hanning(L + 1)[:L]; out, w = np.zeros(n + 2 * L), np.zeros(n + 2 * L); want = x[:L]; q = 0
    x = np.pad(x, (0, 2 * L + far), "reflect")
    for o in range(0, n, hop):
        if o:
            c = int(o * (len(x) - 2 * L - far) / n); lo = max(0, c - far); cand = np.lib.stride_tricks.sliding_window_view(x[lo:c + far + L], L); q = lo + int(np.argmax(cand @ want / (np.linalg.norm(cand, axis=1) + 1e-6)))
        ww = win if o else np.r_[np.ones(hop), win[hop:]]; out[o:o + L] += x[q:q + L] * ww; w[o:o + L] += ww; want = x[q + hop:q + hop + L]
    return out[:n] / np.maximum(w[:n], 1e-3)


def mend(s):
    """Fill the short silences left when Chrome paused: the music on both sides is drawn out a little to meet in the middle."""
    z = np.flatnonzero(np.diff(np.r_[0, np.abs(s) < 2e-3, 0].astype(int))); s = s.copy(); got = []
    for a, b in zip(z[::2], z[1::2]):
        if b - a < 240 or b - a > 9600 or a < 9600 or b > len(s) - 9600 or min(np.abs(s[a - 960:a]).max(), np.abs(s[b:b + 960]).max()) < .1: continue
        a, b = a - 48, b + 96; g, c = b - a, max(6000, 4 * (b - a)); f = 720; h = (g + f) // 2; l = stretch(s[a - c:a], c + h); r = stretch(s[b:b + c][::-1], c + g + f - h)[::-1]; up = np.linspace(0, 1, f)
        whole = np.concatenate([l[:-f], l[-f:] * np.cos(up * np.pi / 2) + r[:f] * np.sin(up * np.pi / 2), r[f:]]); s[a - c:b + c] = whole; got.append(round(g / 48))
    return s, got


def even(t):
    """Arrival times of the pictures with the jitter taken out, so a hiccup is spread over its neighbours."""
    n, k = len(t), np.arange(-9, 10); w = np.exp(-(k / 3.5) ** 2 / 2); w /= w.sum(); p = np.r_[2 * t[0] - t[9:0:-1], t, 2 * t[-1] - t[-2:-11:-1]]; return np.convolve(p, w, "valid")


def level(s, goal=-15.5):
    o = subprocess.run(["ffmpeg", "-hide_banner", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", "ebur128", "-f", "null", "-"], input=s.astype("<f4").tobytes(), capture_output=True).stderr.decode()
    return s * 10 ** ((goal - float([x.split()[1] for x in o.splitlines() if x.strip().startswith("I:")][-1])) / 20)


def main():
    p = argparse.ArgumentParser(); p.add_argument("rec"); p.add_argument("out"); p.add_argument("--clips", help="recorded clips to show, in order"); p.add_argument("--trim", action="append", default=[], help="CLIP:FROM:TO in the clip's own running time")
    p.add_argument("--ending", default="cover", choices=("cover", "tape", "title", "gba", "page")); p.add_argument("--play", help="one or two clips played on the page"); a = p.parse_args()
    rows, snd, marks = index(a.rec); times = np.array([r[0] for r in rows]); at = np.array([r[3] for r in rows]); trim = {int(c): (float(x), float(y)) for c, x, y in (t.split(":") for t in a.trim)}
    use = [int(x) for x in a.clips.split(",")] if a.clips else sorted(i for k, i in marks if k == "left")
    fresh = np.array([i for i, r in enumerate(rows) if r[1] and (i == 0 or r[1] != rows[i - 1][1])])

    def clip(c):                                         # pictures at the video's rate, and the sound
        t0, v0 = marks["live", c]; t1 = marks["left", c][0]; ready = t0 + SETTLE; x, y = trim.get(c, (v0, v0 + t1 - t0)); t0, t1 = t0 + x - v0, min(t1, t0 + y - v0); n = round((t1 - t0) * FPS)
        f = fresh[(times[fresh] >= ready) & (times[fresh] < marks["left", c][0])]; e = even(times[f]); k = np.clip(np.searchsorted(e, t0 + np.arange(n) / FPS, "right") - 1, 0, None); pics = [rows[f[j]][1] for j in k]
        i = np.searchsorted(times, t0); s, gaps = mend(snd[at[i] - SR // 2:at[i] + n * SR // FPS + SR // 2]); s = s[SR // 2:][:n * SR // FPS]; s = level(s); q = 240; s[:q] *= np.linspace(0, 1, q); s[-q:] *= np.linspace(1, 0, q)
        hold = np.diff(np.flatnonzero(np.r_[1, np.diff(k), 1])); print(f"clip {c}: {n / FPS:.1f} s, pictures moved by at most {1000 * np.abs(e - times[f]).max():.0f} ms, longest hold {1000 * hold.max() / FPS:.0f} ms, dropped {(np.diff(k) > 1).sum()}, sound gaps mended {gaps} ms"); return pics, s

    def static(c):                                       # half a second of recorded static, labelled channel c
        t = marks["press", c][0] + .16; rng = np.random.default_rng(c); h = FPS // 2
        return [rows[np.searchsorted(times, t + j / FPS)][1] for j in range(h)], np.clip(np.round(rng.normal(0, .07, SR // 2) * 24) / 24, -1, 1) * np.clip(np.arange(SR // 2) / 300, 0, 1)

    jobs, sound, cuts = [], [], []; R = 256; hiss = FPS // 2
    for i, c in enumerate(use):
        pics, s = clip(c); cuts.append(round(len(jobs) / FPS, 2)); last = i == len(use) - 1 and a.ending not in ("gba", "page")
        jobs += [(draw, a.rec, x, 0 if last or j < len(pics) - 8 else R) for j, x in enumerate(pics)]; sound.append(s)
        if last: f = int(.6 * SR); s[-f:] *= np.linspace(1, 0, f)
        else: pics, s = static(i + 1); jobs += [(draw, a.rec, x, R if j < 4 else 0) for j, x in enumerate(pics)]; sound.append(s)
    cuts.append(round(len(jobs) / FPS, 2)); box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    if a.ending == "page":
        endings.page_states(box.name); go = round((endings.PLAY + .1) * FPS); show = [None] * go; drop = 1e9; q = endings.jingle(go / FPS + .5, True)[:go * SR // FPS]; q[-960:] *= np.linspace(1, 0, 960); k = endings.tick(); sound.append(q)
        for t in (endings.CLICK, endings.PLAY): q[int(t * SR):][:len(k)] += k
        for i, c in enumerate(int(x) for x in a.play.split(",")):
            if i: drop = len(show) / FPS
            (st, h), (pics, s) = static(len(use) + 1 + i), clip(c); show += st + pics; sound += [h, s]
        f = int(.8 * SR); s[-f:] *= np.linspace(1, 0, f); jobs += [(on_page, box.name, i / FPS, a.rec, x, drop) for i, x in enumerate(show)]
    else:
        n, f, s = {"cover": (3, endings.cover, np.zeros(3 * SR)), "tape": (3, endings.tape, endings.tape_sound()), "title": (3, endings.full, endings.jingle(3)), "gba": (3.5, on_gba, endings.jingle(3.5))}[a.ending]; jobs += [(f, i) for i in range(int(n * FPS))]; sound.append(s)
    print("cuts at", cuts, "seconds; whole", round(len(jobs) / FPS, 1), "seconds"); raw = a.out + ".f32"; np.concatenate(sound).astype("<f4").tofile(raw)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(FPS), "-i", "-", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", raw, "-af", "alimiter=limit=0.82:level=false:attack=4:release=80", "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    with Pool(8) as p:
        for f in p.imap(call, jobs, 8): ff.stdin.write(f)
    ff.stdin.close(); code = ff.wait(); os.remove(raw); print("wrote", a.out, "exit", code); return code


if __name__ == "__main__": sys.exit(main())
