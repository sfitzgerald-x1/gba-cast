"""Turn a --record file into the demo video: the recorded GBA screen, sound and button presses, drawn on token-boy's console.
usage: python reel.py recording.rec out.mp4 [--cut SECONDS] [--clips 0,1,3] [--start SECONDS] [--enter SECONDS] [--leave SECONDS]
The first clip is cut hard to the second at SECONDS of its own running time; the later ones are flipped to with the R button.
Needs token-boy next to this folder, Pillow, numpy and ffmpeg."""
import argparse, os, struct, subprocess, sys, types, wave
from multiprocessing import Pool
import numpy as np
from PIL import Image
TB = os.environ.get("TOKEN_BOY", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../token-boy")); sys.path.insert(0, TB + "/tools")
sys.modules["typing_cost"] = types.ModuleType("typing_cost")  # only needed for the chat demo
import demo_video as D
D.SHELL = TB + "/assets/shell-indigo.png"
W, H, K, FPS, END, N, SR = D.W, D.H, D.K, 30, 3.0, 240 * 160 * 3, 48000
WIDE, NEAR, CLOSE = 1.0, 1.25, 2.3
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


def draw(a):
    path, pic, keys, zoom = a
    with open(path, "rb") as f: f.seek(pic); px = np.frombuffer(f.read(N), "u1").reshape(160, 240, 3).astype("f4")
    im = D.base(keys).copy(); x, y = D.SHOT["at"]; im[y:y + 160 * K, x:x + 240 * K] = lcd(px); im = Image.fromarray(im)
    w, h, t = W / zoom, H / zoom, min(1, max(0, (zoom - 1) / (CLOSE - 1) * 1.6)); cx, cy = W / 2 + (x + 120 * K - W / 2) * t, H / 2 + (y + 80 * K - H / 2) * t
    l, u = min(max(cx - w / 2, 0), W - w), min(max(cy - h / 2, 0), H - h)
    return im.resize((1920, 1080), Image.LANCZOS, (l, u, l + w, u + h)).tobytes()


def main():
    p = argparse.ArgumentParser(); p.add_argument("rec"); p.add_argument("out"); p.add_argument("--cut", type=float); p.add_argument("--clips"); p.add_argument("--start", type=float, help="where the first clip starts, in its own running time"); p.add_argument("--leave", type=float, help="where the second clip ends"); p.add_argument("--enter", type=float, help="where the second clip starts, in its own running time"); a = p.parse_args()
    rows, snd, marks = index(a.rec); times = np.array([r[0] for r in rows]); use = [int(x) for x in a.clips.split(",")] if a.clips else sorted(i for k, i in marks if k == "left"); clips = len(use); parts = []
    for i, c in enumerate(use):
        t0, v0 = marks["live", c]; t1 = marks["left", c][0]; ready = t0 + SETTLE
        if i == 0 and a.start: t0 += a.start - v0; v0 = a.start
        if i == 0 and a.cut: t1 = min(t1, t0 + a.cut - v0)
        if i == 1 and a.leave: t1 = min(t1, t0 + a.leave - v0)
        if i == 1 and a.enter: t0 += a.enter - v0
        parts.append((t0, t1, ready))
    seq, sound, starts = [], [], []
    for i, (t0, t1, ready) in enumerate(parts):
        starts.append(len(seq)); n = round((t1 - t0) * FPS); k = [min(np.searchsorted(times, t0 + j / FPS), len(rows) - 1) for j in range(n)]; first = np.searchsorted(times, ready); seq += [(rows[max(x, first)][1], rows[x][2] if i else 0) for x in k]  # hold the first settled picture
        s = snd[rows[k[0]][3]:][:n * SR // FPS].copy(); s = np.pad(s, (0, n * SR // FPS - len(s)))
        f = min(240, len(s) // 2); s[:f] *= np.linspace(0, 1, f); s[-f:] *= np.linspace(1, 0, f)
        sound.append(s)
        if 0 < i < clips - 1:                            # R goes down on the last pictures, then half a second of the recorded static
            p = marks["press", use[i] + 1][0]; seq[-4:] = [(pic, 256) for pic, _ in seq[-4:]]; seq += [(rows[np.searchsorted(times, p + 0.16 + j / FPS)][1], 256 if j < 2 else 0) for j in range(15)]
            rng = np.random.default_rng(i); x = rng.normal(0, 0.09, SR // 2); sound.append(np.clip(np.round(x * 24) / 24, -1, 1) * np.clip(np.arange(SR // 2) / 300, 0, 1))
    print("cuts at", [round(x / FPS, 1) for x in starts], "seconds; whole", round(len(seq) / FPS + END, 1))
    z, jobs = WIDE, []
    for i, (pic, keys) in enumerate(seq):
        goal, pace = NEAR, 0.04
        if i < 30: goal = WIDE
        elif i < starts[1]: goal, pace = 1.7, 0.006         # lean in while the setup is spoken
        elif i < starts[1] + 12: goal, pace = CLOSE, 0.0
        elif i < (starts[2] - 45 if len(starts) > 2 else len(seq) - 70): goal, pace = CLOSE, 0.03
        if i > len(seq) - 70: goal, pace = WIDE, 0.07
        z += (goal - z) * pace; jobs.append((a.rec, pic, keys, z))
    tmp, wav, fade = a.out + ".silent.mp4", a.out + ".wav", int(0.6 * SR)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "21", "-preset", "medium", "-pix_fmt", "yuv420p", tmp], stdin=subprocess.PIPE)
    with Pool(6) as p:
        for f in p.imap(draw, jobs, 8): ff.stdin.write(f)
    ink, dim = (240, 238, 250), (160, 156, 190)
    c = D.card([("gba-cast", 130, ink), ("Live video and sound on a Game Boy Advance", 60, dim), ("240 x 160 at 30 frames a second, in an emulator", 60, dim)], 1 / D.FPS)[0]
    c = Image.frombytes("RGB", (W, H), c).resize((1920, 1080), Image.LANCZOS).tobytes()
    for _ in range(int(END * FPS)): ff.stdin.write(c)
    ff.stdin.close(); code = ff.wait(); s = np.concatenate(sound); s[-fade:] *= np.linspace(1, 0, fade); s = np.pad(s, (0, int(END * SR)))
    with wave.open(wav, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(s, -1, 1) * 32767).astype("<i2").tobytes())
    code = code or subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-i", wav, "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(SR), "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", a.out]).returncode
    os.remove(tmp); os.remove(wav); print("wrote", a.out, "exit", code); return code


if __name__ == "__main__": sys.exit(main())
