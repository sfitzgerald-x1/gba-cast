"""Turn a --record file into the demo video: the recorded GBA screen, sound and button presses, drawn on token-boy's console.
usage: python reel.py recording.rec out.mp4 [--cut SECONDS]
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
    p = argparse.ArgumentParser(); p.add_argument("rec"); p.add_argument("out"); p.add_argument("--cut", type=float); a = p.parse_args()
    rows, snd, marks = index(a.rec); times = np.array([r[0] for r in rows]); clips = 1 + max(i for k, i in marks if k == "left"); parts = []
    for i in range(clips):
        t0, v0 = marks["live", i]; t1 = marks["left", i][0]
        if i == 0 and a.cut: t1 = min(t1, t0 + a.cut - v0)
        elif i and i < clips - 1: t1 = marks["press", i + 1][0] + 0.6   # the R press and the static belong to the clip before
        parts.append((t0, t1))
    seq, sound, starts = [], [], []
    for i, (t0, t1) in enumerate(parts):
        starts.append(len(seq)); n = round((t1 - t0) * FPS); k = [min(np.searchsorted(times, t0 + j / FPS), len(rows) - 1) for j in range(n)]; seq += [(rows[x][1], rows[x][2] if i else 0) for x in k]
        s = snd[rows[k[0]][3]:][:n * SR // FPS].copy(); s = np.pad(s, (0, n * SR // FPS - len(s)))
        f = min(240, len(s) // 2); s[:f] *= np.linspace(0, 1, f); s[-f:] *= np.linspace(1, 0, f)
        if 0 < i < clips - 1:                            # the hiss of the static, as the videos themselves are being changed
            h = int((t1 - marks["press", i + 1][0] - 0.05) * SR); rng = np.random.default_rng(i); x = rng.normal(0, 0.09, h); x = np.clip(np.round(x * 24) / 24, -1, 1) * np.clip(np.arange(h) / 300, 0, 1); s[-h:] = s[-h:] * np.linspace(1, 0, h) ** 3 + x
        sound.append(s)
    print("cuts at", [round(x / FPS, 1) for x in starts], "seconds; whole", round(len(seq) / FPS + END, 1))
    z, jobs = WIDE, []
    for i, (pic, keys) in enumerate(seq):
        goal, pace = NEAR, 0.04
        if i < 30: goal = WIDE
        elif i < starts[1]: goal, pace = 1.7, 0.006         # lean in while the setup is spoken
        elif i < starts[1] + 12: goal, pace = CLOSE, 0.0
        elif len(starts) > 2 and i < starts[2] - 45: goal, pace = CLOSE, 0.03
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
