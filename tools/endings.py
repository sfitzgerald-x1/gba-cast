"""Endings for the demo video. Each is (number of 1920 x 1080 frames, frame(i) -> bytes, sound at 48 kHz)."""
import math, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
FPS, SR, FONTS = 60, 48000, "/System/Library/Fonts/Supplemental/"
HERE = os.path.dirname(os.path.abspath(__file__))
font = lambda name, size: ImageFont.truetype(FONTS + name + ".ttf", size)


# --- the game box ---
def cover(i): return Image.open(HERE + "/../assets/cover.webp").convert("RGB").tobytes()


# --- a video tape ---
def words(secs):
    big, small = Image.new("L", (1920, 1080)), Image.new("L", (1920, 1080)); b, s = ImageDraw.Draw(big), ImageDraw.Draw(small); f, g = font("Andale Mono", 330), font("Andale Mono", 84)
    b.text((960, 500), "GBA-CAST", 255, f, "mm", stroke_width=9); w = dict(fill=255, font=g, stroke_width=2)
    s.text((150, 190), "PLAY", anchor="ls", **w); s.polygon([(385, 132), (385, 190), (440, 161)], fill=255); s.text((1770, 190), "CH 03", anchor="rs", **w); s.text((150, 940), f"SP 0:00:{secs:02d}", anchor="ls", **w); s.text((1770, 940), "DEC. 29 2001", anchor="rs", **w)
    s.text((960, 730), "LIVE VIDEO AND SOUND ON A GBA", 255, font("Andale Mono", 72), "ms", stroke_width=1)
    return [np.asarray(x, "f4") / 255 for x in (big, small)]


def tape(i, start=23.5):
    rng = np.random.default_rng(i); y = np.arange(1080); t = i / FPS; big, small = words(int(start + t))
    rough = 3 + 90 * math.exp(-t * 9) + (26 if 1.73 <= t < 1.87 else 0)     # the tape settles, then slips once
    d = np.interp(y, np.arange(0, 1100, 18), rng.normal(0, 1, 62)) * rough + 4 * np.sin(y / 47 + t * 7)
    line = 1080 - (t * 210 + 330) % 1300; d += 70 * np.exp(-((y - line) / 16) ** 2)
    at = lambda m, off: np.take_along_axis(m, np.clip(np.arange(1920)[None] - np.round(d + off).astype(int)[:, None], 0, 1919), 1)[..., None]
    im = np.broadcast_to(np.array([20, 32, 200], "f4"), (1080, 1920, 3)).copy(); fringe = 13 + rough / 4
    for m, c in ((at(big, -fringe), (255, 30, 60)), (at(big, fringe), (0, 235, 255)), (at(np.maximum(big, small), 0), (244, 244, 250))): im += (np.array(c, "f4") - im) * m
    im[:, 1:-1] = (im[:, :-2] + 2 * im[:, 1:-1] + im[:, 2:]) / 4
    for top, h, much in ((1000, 80, .55), (int(line) - 17, 34, .4)) + (((0, 1080, .5 * math.exp(-t * 12)),) if t < .33 else ()):
        a, b = max(0, top), min(1080, top + h)
        if b > a: n = (rng.random(((b - a) // 3 + 1, 97)) < much).repeat(3, 0)[:b - a].repeat(20, 1); n = np.take_along_axis(n, (np.arange(1920)[None] + rng.integers(0, 20, (b - a, 1))), 1); im[a:b][n] = 225
    im += rng.normal(0, 7, (540, 960, 1)).astype("f4").repeat(2, 0).repeat(2, 1); im[(y // 3) % 2 == 0] *= .74
    return np.clip(im, 0, 255).astype("u1").tobytes()


def tape_sound():
    n = 3 * SR; t = np.arange(n) / SR; rng = np.random.default_rng(1); hiss = rng.normal(0, .012, n) + .006 * np.sin(math.tau * 60 * t)
    thump = np.convolve(rng.normal(0, 1, 9000), np.ones(60) / 60, "same") * np.exp(-np.arange(9000) / 1500) * 1.1; hiss[:9000] += thump
    return hiss * np.clip((3 - t) / .4, 0, 1)


# --- a game's title screen, drawn at the size it is shown ---
SKY = [(24, 16, 72), (56, 24, 112), (104, 32, 136), (168, 48, 136), (224, 80, 112), (248, 136, 88), (248, 200, 104)]
GOLD = [(255, 248, 160), (255, 224, 64), (255, 184, 32), (255, 136, 24), (240, 80, 32), (208, 40, 64)]
DITHER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16


def title(i, W=320, H=180):
    small = W < 300; hz = H - 48; rng = np.random.default_rng(5); t = i / FPS; mid = W // 2
    yy, xx = np.mgrid[:H, :W]; g = Image.fromarray(np.array(SKY, "u1")[np.clip(yy / hz * 6 + DITHER[yy % 4, xx % 4], 0, 6).astype(int)]); d = ImageDraw.Draw(g); d.fontmode = "1"
    for k in range(60):
        x, y, p = rng.integers(0, W), rng.integers(0, 54), rng.random()
        if (t * .9 + p) % 1 > .25: d.point((int(x), int(y)), (255, 255, 255) if p > .4 else (190, 150, 230))
    r = 36 if small else 42; cy = hz - 28; sun = Image.new("1", (W, H)); s = ImageDraw.Draw(sun); s.ellipse((mid - r, cy - r, mid + r, cy + r), fill=1)
    for k in range(7): y = cy + (k * 6 + t * 7) % 42; s.rectangle((0, y, W, y + max(0, int((y - cy) / 10))), fill=0)       # the bars slide down the sun
    g.paste((255, 240, 150), (0, 0), sun)
    for base, amp, col in ((hz - 20, 14, (96, 32, 112)), (hz - 10, 9, (56, 20, 88))): d.polygon([(0, H)] + [(x, int(base - amp * (math.sin(x * .045 + base) + .6 * math.sin(x * .11 + amp)))) for x in range(0, W + 1, 4)] + [(W, H)], fill=col)
    d.rectangle((0, hz, W, H), fill=(24, 12, 56)); pink = (200, 56, 148)
    for k in range(9): y = hz + int(48 * (k / 9) ** 1.8); d.line((0, y, W, y), fill=pink)
    for k in range(-24, 25): d.line((mid + k * 9, hz, mid + k * 44, H), fill=pink)
    f = font("Arial Black", 37 if small else 50); x = int(mid - d.textlength("GBA-CAST", f) / 2); y = 14 if small else 12; b = d.textbbox((x, y), "GBA-CAST", f)
    for k in range(6, 0, -1): d.text((x + k // 2, y + k), "GBA-CAST", (40, 12, 96) if k > 1 else (120, 24, 120), f, stroke_width=2)
    d.text((x, y), "GBA-CAST", (255, 255, 255), f, stroke_width=2); m = Image.new("1", (W, H)); ImageDraw.Draw(m).text((x, y), "GBA-CAST", 1, f)
    fill = np.zeros((H, W, 3), "u1")
    for v in range(b[1], b[3] + 1): fill[v] = GOLD[min(5, (v - b[1]) * 6 // (b[3] - b[1]))]
    glint = np.abs(xx + yy * .6 - (t * 420 - 60)) < 9; fill[glint] = 255; g.paste(Image.fromarray(fill), (0, 0), m)
    def line(text, v, c):
        q = Image.new("1", (W, 20)); ImageDraw.Draw(q).text((4, 0), text, 1, F); a, _, z, _ = q.getbbox(); left = mid - (z - a) // 2; d.rectangle((left - 5, v, left + z - a + 4, v + 13), fill=(24, 8, 48)); d.text((left - a + 4, v), text, c, F)
    F = font("Verdana Bold", 10); line("HANDHELD TELEVISION", b[3] + 11, (255, 255, 255)); line("2001   1 PLAYER" if small else "2001 GBA-CAST   240 X 160   1 PLAYER", H - 17, (200, 200, 248))
    if (t % 1) < .65: line("PRESS START", H - 38, (255, 240, 96))
    return g


def full(i): return title(i).resize((1920, 1080), Image.NEAREST).tobytes()


def jingle(secs, go_on=False):
    out = np.zeros(int(secs * SR)); C = 261.63
    def note(at, semi, long, vol, duty):
        t = np.arange(int(long * SR)) / SR; f = C * 2 ** (semi / 12); a = int(at * SR); w = np.where((t * f) % 1 < duty, 1., -1.) - (2 * duty - 1); w *= vol * np.exp(-t * 2.6 / long) * np.clip((long - t) / .02, 0, 1) * np.clip(t / .003, 0, 1); w = w[:max(0, len(out) - a)]; out[a:a + len(w)] += w
    for k, s in enumerate((0, 4, 7, 12, 7, 12, 16)): note(k * .11, s + 12, .16, .11, .25)
    for s in (12, 16, 19, 24): note(.80, s, 1.7, .05, .25)
    for at, s in ((0, -12), (.22, -12), (.44, -5), (.80, -12)): note(at, s, .3 if at < .8 else 1.5, .12, .5)
    for b in range(int((secs - 1.98) / .88) if go_on else 0):          # then a quiet tune while the title waits
        chord = ((-3, 0, 4, 9), (-7, 0, 5, 9), (0, 4, 7, 12), (-5, 2, 7, 11))[b % 4]; note(1.98 + b * .88, chord[0] - 12, .8, .08, .5)
        for k in range(8): note(1.98 + b * .88 + k * .11, chord[(0, 1, 2, 3, 2, 1, 2, 3)[k]] + 12, .15, .045, .25)
    return np.convolve(out, np.ones(4) / 4, "same")


# --- the web page: the title screen on the GBA, the camera backs out to the page around it, a link is pasted
#     and plays, then a file is dropped in and plays ---
SPOT = (100, 492, 2320, 1305)   # where the demo's console picture sits on the page, drawn at twice the video's size
ZOOM, CLICK, PASTE, PLAY = (1.5, 3.2), 4.0, 4.45, 5.35      # seconds
WAY = [(3.0, 1500, 1130), (3.8, 1390, 474), (4.75, 1400, 476), (5.2, 1560, 566), (6.6, 1572, 578), (7.4, 1700, 960)]   # then, before `drop`: out of the window and back with a file
ease = lambda x: (lambda v: v * v * v * (v * (6 * v - 15) + 10))(min(1, max(0, x)))


def page_states(folder):
    import concurrent.futures as cf, subprocess, cover
    def shot(name):
        out = f"{folder}/{name}.png"
        try: subprocess.run([cover.CHROME, "--headless=new", f"--user-data-dir={folder}/{name}", "--no-first-run", "--hide-scrollbars", "--force-device-scale-factor=2", "--window-size=1920,1080", "--screenshot=" + out, f"file://{os.path.realpath(HERE)}/../docs/web-page.html#bare{name}"], stderr=subprocess.DEVNULL, timeout=40)
        except subprocess.TimeoutExpired: pass
        Image.open(out).convert("RGB").save(out)
    with cf.ThreadPoolExecutor(3) as t: list(t.map(shot, ("idle", "focus", "pasted", "press", "playing", "over", "dropped")))


def page_state(t, drop): return "idle" if t < CLICK else "focus" if t < PASTE else "pasted" if t < PLAY else "press" if t < PLAY + .16 else "playing" if t < drop - .75 else "over" if t < drop else "dropped"


KEEP = {}
def on_page(folder, t, gba, drop):
    """The page at t seconds with the console picture `gba` on it, through the camera."""
    n = page_state(t, drop); x, y, w, h = SPOT
    if n not in KEEP: KEEP[n] = Image.open(f"{folder}/{n}.png").convert("RGB")
    if "mask" not in KEEP: m = np.minimum(np.minimum.outer(np.arange(h), np.full(w, 9999)), np.arange(w)[None]); m = np.minimum(m, m[::-1, ::-1]); KEEP["mask"] = Image.fromarray(np.clip(m * 8, 0, 255).astype("u1"))
    e = ease((t - ZOOM[0]) / (ZOOM[1] - ZOOM[0])); W = w * (3840 / w) ** e; k = (W - w) / (3840 - w); im = KEEP[n].copy(); im.paste(gba.resize((w, h), Image.LANCZOS), (x, y), KEEP["mask"] if e else None)
    if t > WAY[0][0]:
        way = WAY + [(drop - 3.1, 1700, 960), (drop - 2.4, 1960, 1120), (drop - 2.0, 1960, 1120), (drop - .5, 1540, 742), (drop + 1.2, 1542, 744), (drop + 2.1, 1700, 960)]; i = max(j for j in range(len(way)) if way[j][0] <= t); a, b = way[i], way[min(i + 1, len(way) - 1)]; v = ease((t - a[0]) / (b[0] - a[0])) if b[0] > a[0] else 0; cx, cy = 2 * (a[1] + (b[1] - a[1]) * v), 2 * (a[2] + (b[2] - a[2]) * v)
        if drop - 2.2 < t < drop:
            q = ImageDraw.Draw(im, "RGBA"); f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", 44); wd = q.textlength("keyboard-cat.mp4", f); q.rounded_rectangle((cx + 30, cy + 40, cx + 160 + wd, cy + 140), 24, (109, 77, 255, 235), (255, 255, 255, 255), 4); q.polygon([(cx + 66, cy + 66), (cx + 66, cy + 114), (cx + 106, cy + 90)], fill=(255, 255, 255)); q.text((cx + 128, cy + 90), "keyboard-cat.mp4", (255, 255, 255), f, "lm")
        z = 5.2 if min(abs(t - CLICK - .06), abs(t - PLAY - .08)) < .08 else 5.8; ImageDraw.Draw(im).polygon([(cx + z * px, cy + z * py) for px, py in ((0, 0), (0, 16.5), (3.9, 12.9), (6.4, 18.6), (9, 17.5), (6.5, 11.9), (11.8, 11.7))], fill=(12, 12, 14), outline=(255, 255, 255), width=5)
    return im.resize((1920, 1080), Image.LANCZOS, (x * (1 - k), y * (1 - k), x * (1 - k) + W, y * (1 - k) + W * 9 / 16)).tobytes()


def tick(): t = np.arange(1200) / SR; return .16 * np.sin(math.tau * 1900 * t) * np.exp(-t * 330) + .1 * np.sin(math.tau * 320 * t) * np.exp(-t * 160)
