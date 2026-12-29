"""Turn a --record file into the demo video: the recorded GBA screen, sound and button presses, drawn on token-boy's console.
usage: python reel.py recording.rec out.mp4 [--ending cover|tape|title|gba] [--cut SECONDS] [--clips 0,1,3] [--start SECONDS] [--enter SECONDS] [--leave SECONDS]
The camera stays still on the whole console. Every change of clip is an R press and half a second of the recorded static; --cut ends the first clip at SECONDS of its own running time.
Needs token-boy next to this folder, Pillow, numpy and ffmpeg."""
import argparse, os, struct, subprocess, sys, types, wave
from multiprocessing import Pool
import numpy as np
from PIL import Image
TB = os.environ.get("TOKEN_BOY", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../token-boy")); sys.path.insert(0, TB + "/tools")
sys.modules["typing_cost"] = types.ModuleType("typing_cost")  # only needed for the chat demo
import demo_video as D, endings
D.SHELL = TB + "/assets/shell-indigo.png"
W, H, K, FPS, N, SR = D.W, D.H, D.K, 30, 240 * 160 * 3, 48000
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
    im = D.base(keys).copy(); x, y = D.SHOT["at"]; im[y:y + 160 * K, x:x + 240 * K] = lcd(px)
    return Image.fromarray(im).resize((1920, 1080), Image.LANCZOS).tobytes()


def draw(a):
    path, pic, keys = a
    with open(path, "rb") as f: f.seek(pic); return console(np.frombuffer(f.read(N), "u1").reshape(160, 240, 3).astype("f4"), keys)


def on_gba(i): return console(np.asarray(endings.title(i, 240, 160), "f4"), 0)


def call(a): return a[0](a[1])


def main():
    p = argparse.ArgumentParser(); p.add_argument("rec"); p.add_argument("out"); p.add_argument("--cut", type=float); p.add_argument("--clips"); p.add_argument("--ending", default="cover", choices=("cover", "tape", "title", "gba")); p.add_argument("--start", type=float, help="where the first clip starts, in its own running time"); p.add_argument("--leave", type=float, help="where the second clip ends"); p.add_argument("--enter", type=float, help="where the second clip starts, in its own running time"); a = p.parse_args()
    rows, snd, marks = index(a.rec); times = np.array([r[0] for r in rows]); use = [int(x) for x in a.clips.split(",")] if a.clips else sorted(i for k, i in marks if k == "left"); clips = len(use); parts = []
    for i, c in enumerate(use):
        t0, v0 = marks["live", c]; t1 = marks["left", c][0]; ready = t0 + SETTLE
        if i == 0 and a.start: t0 += a.start - v0; v0 = a.start
        if i == 0 and a.cut: t1 = min(t1, t0 + a.cut - v0)
        if i == 1 and a.leave: t1 = min(t1, t0 + a.leave - v0)
        if i == 1 and a.enter: t0 += a.enter - v0
        parts.append((t0, t1, ready))
    seq, sound, starts = [], [], []
    static = lambda p: [(rows[np.searchsorted(times, p + 0.16 + j / FPS)][1], 256 if j < 2 else 0) for j in range(15)]
    hiss = lambda i: np.clip(np.round(np.random.default_rng(i).normal(0, 0.09, SR // 2) * 24) / 24, -1, 1) * np.clip(np.arange(SR // 2) / 300, 0, 1)
    for i, (t0, t1, ready) in enumerate(parts):
        starts.append(len(seq)); n = round((t1 - t0) * FPS); k = [min(np.searchsorted(times, t0 + j / FPS), len(rows) - 1) for j in range(n)]; first = np.searchsorted(times, ready); seq += [(rows[max(x, first)][1], rows[x][2] if i else 0) for x in k]  # hold the first settled picture
        s = snd[rows[k[0]][3]:][:n * SR // FPS].copy(); s = np.pad(s, (0, n * SR // FPS - len(s)))
        f = min(240, len(s) // 2); s[:f] *= np.linspace(0, 1, f); s[-f:] *= np.linspace(1, 0, f)
        sound.append(s)
        if i < clips - 1 or a.ending == "gba":           # R goes down on the last pictures, then half a second of the recorded static
            p = marks["press", use[i] + 1][0]; seq[-4:] = [(pic, 256) for pic, _ in seq[-4:]]; seq += static(p); sound.append(hiss(i))
    last = {"cover": (90, endings.cover, np.zeros(3 * SR)), "tape": (90, endings.tape, endings.tape_sound()), "title": (90, endings.full, endings.jingle(3)), "gba": (105, on_gba, endings.jingle(3.5))}[a.ending]
    print("cuts at", [round(x / FPS, 1) for x in starts], "seconds; ending at", round(len(seq) / FPS, 1), "whole", round((len(seq) + last[0]) / FPS, 1))
    jobs = [(a.rec, pic, keys) for pic, keys in seq]
    tmp, wavs = a.out + ".silent.mp4", [a.out + ".1.wav", a.out + ".2.wav"]
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "21", "-preset", "medium", "-pix_fmt", "yuv420p", tmp], stdin=subprocess.PIPE)
    with Pool(6) as p:
        for f in p.imap(draw, jobs, 8): ff.stdin.write(f)
        for f in p.imap(call, [(last[1], i) for i in range(last[0])], 4): ff.stdin.write(f)
    ff.stdin.close(); code = ff.wait(); s = np.concatenate(sound); fade = int(0.6 * SR)
    if a.ending != "gba": s[-fade:] *= np.linspace(1, 0, fade)
    for path, x in zip(wavs, (s, last[2])):
        with wave.open(path, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    code = code or subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-i", wavs[0], "-i", wavs[1], "-filter_complex", f"[1]loudnorm=I=-16:TP=-1.5:LRA=11,aresample={SR}[a];[a][2]concat=n=2:v=0:a=1[s]", "-map", "0:v", "-map", "[s]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", a.out]).returncode
    [os.remove(x) for x in (tmp, *wavs)]; print("wrote", a.out, "exit", code); return code


if __name__ == "__main__": sys.exit(main())
