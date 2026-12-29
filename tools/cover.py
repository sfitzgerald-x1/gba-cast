"""Draw the box cover that ends the demo video: assets/cover.webp, 1920 x 1080.
usage: python cover.py        Needs token-boy next to this folder, Pillow, numpy and Google Chrome."""
import base64, io, math, os, random, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import reel
from reel import D, K, W, H
HERE = os.path.dirname(os.path.abspath(__file__)); CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BARS = ["#d8d8d8", "#e6d92e", "#2fd0d8", "#35cf4a", "#dc3fd0", "#e0352f", "#2f49dd"]


def console():
    """The demo's own console with a test card and static on its screen, cut out of its dark background."""
    rng = np.random.default_rng(4); px = np.zeros((160, 240, 3), "f4")
    for i, c in enumerate(BARS): px[:, round(i * 240 / 7):round((i + 1) * 240 / 7)] = [int(c[j:j + 2], 16) for j in (1, 3, 5)]
    px[112:] = rng.choice([25, 70, 130, 190, 235], (12, 60))[:, :, None].repeat(4, 0).repeat(4, 1)
    im = D.base(0).copy(); x, y = D.SHOT["at"]; im[y:y + 160 * K, x:x + 240 * K] = reel.lcd(px); im = Image.fromarray(im).resize((1920, 1080), Image.LANCZOS)
    m = Image.fromarray(((np.asarray(im.filter(ImageFilter.GaussianBlur(1.5))).max(2) > 44) * 255).astype("u1")); m = m.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    out = m.copy(); ImageDraw.floodfill(out, (3, 1076), 128); ImageDraw.floodfill(out, (1916, 1076), 128); ImageDraw.floodfill(out, (3, 3), 128); ImageDraw.floodfill(out, (1916, 3), 128)
    a = Image.fromarray(((np.asarray(out) != 128) * 255).astype("u1")).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1)); im.putalpha(a)
    b = io.BytesIO(); im.save(b, "PNG"); return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def art():
    """Rays and picture blocks thrown out of the screen, in the cover's 800 x 900 space."""
    random.seed(11); cx, cy, s = 392, 610, []
    for i in range(26):
        a, b = math.tau * i / 26, math.tau * (i + .5) / 26; p = " ".join(f"{cx + 1300 * math.cos(t):.0f},{cy + 1300 * math.sin(t):.0f}" for t in (a, b)); s.append(f'<polygon points="{cx},{cy} {p}" fill="url(#ray)"/>')
    for i in range(170):
        a, r = random.uniform(-math.pi * .97, -math.pi * .03), 200 + 520 * random.random() ** 1.2; z = 7 + r / 26 * random.uniform(.5, 1.1); x, y = cx + r * math.cos(a) * .95, cy + r * math.sin(a) * .8
        s.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{z:.0f}" height="{z:.0f}" fill="{random.choice(BARS + ["#fff", "#fff"])}" opacity="{random.uniform(.55, 1):.2f}"/>')
    return "".join(s)


PAGE = """<!doctype html><meta charset=utf-8><style>
*{box-sizing:border-box;margin:0}body{width:1920px;height:1080px;overflow:hidden;background:radial-gradient(ellipse 900px 640px at 50% 48%,#3b2a7c,#17112f 62%,#0b0912);font-family:"Avenir Next Condensed";color:#fff}
.scene{position:absolute;inset:0;perspective:2600px;perspective-origin:50% 45%}
.box{position:absolute;left:495px;top:68px;width:940px;height:940px;transform-style:preserve-3d;transform:rotateY(25deg) rotateX(2deg)}
.floor{position:absolute;left:430px;top:972px;width:1090px;height:60px;border-radius:50%;background:#000;filter:blur(24px);opacity:.75}
.side{position:absolute;left:-150px;top:0;width:150px;height:940px;transform-origin:100% 50%;transform:rotateY(-90deg);background:linear-gradient(90deg,#1b1440,#2c2164)}
.side b{position:absolute;left:75px;top:470px;transform:translate(-50%,-50%) rotate(-90deg);font:italic 900 66px "Arial Black";color:#ffd23e;white-space:nowrap}
.front{position:absolute;inset:0;background:#c9c9d6;display:flex;box-shadow:inset 0 0 0 3px #ffffff40}
.strip{width:126px;height:100%;background:linear-gradient(90deg,#9d9db0,#f3f3f9 30%,#d4d4e0 70%,#8e8ea2);position:relative;border-right:5px solid #241a55}
.strip b{position:absolute;left:63px;top:530px;transform:translate(-50%,-50%) rotate(-90deg);font:800 66px "Avenir Next Condensed";letter-spacing:7px;color:#241a55;white-space:nowrap}
.strip i{position:absolute;left:28px;top:26px;width:70px;height:52px;border-radius:12px;background:#241a55}.strip i:before{content:"";position:absolute;inset:8px;border-radius:5px;background:linear-gradient(90deg,#d8d8d8 14%,#e6d92e 14% 28%,#2fd0d8 28% 43%,#35cf4a 43% 57%,#dc3fd0 57% 71%,#e0352f 71% 86%,#2f49dd 86%)}
.art{position:relative;flex:1;overflow:hidden;background:radial-gradient(circle at 48% 66%,#fff3b8 0,#ffb52e 17%,#f2542d 40%,#a31d6c 66%,#3b1570)}
.art>svg{position:absolute;left:0;top:0}
.gba{position:absolute;left:-14px;top:420px;width:836px;transform:rotate(-7deg);filter:drop-shadow(0 22px 20px #20053caa)}
h1{position:absolute;left:0;right:0;top:44px;text-align:center}
.foot{position:absolute;left:0;right:0;bottom:0;height:98px;background:#160f33;border-top:5px solid #ffd23e;display:flex;align-items:center;justify-content:space-between;padding:0 30px;font-weight:700;font-size:37px;letter-spacing:1px}
.foot span:nth-child(2){color:#ffd23e}
.art>.seal{left:12px;top:352px;width:164px;height:164px;transform:rotate(-12deg)}
.shine{position:absolute;inset:0;background:linear-gradient(112deg,#fff0 30%,#ffffff2e 40%,#ffffff0d 47%,#fff0 47%)}
</style><div class=floor></div><div class=scene><div class=box><div class=side><b>GBA-CAST</b></div><div class=front>
<div class=strip><i></i><b>HANDHELD TELEVISION</b></div>
<div class=art><svg width=814 height=940 viewBox="0 0 814 940"><defs><radialGradient id=ray gradientUnits=userSpaceOnUse cx=392 cy=610 r=800><stop offset=0 stop-color="#fff" stop-opacity=".75"/><stop offset=1 stop-color="#ffd23e" stop-opacity=".12"/></radialGradient></defs>@ART@
<g stroke-linecap=round fill=none><path d="M392 520 L196 318 M392 520 L560 300" stroke="#241a55" stroke-width=17 /><path d="M392 520 L196 318 M392 520 L560 300" stroke="#e9e9f4" stroke-width=9 /></g><g fill="#ffd23e" stroke="#241a55" stroke-width=5><circle cx=196 cy=318 r=15 /><circle cx=560 cy=300 r=15 /></g></svg>
<img class=gba src="@GBA@">
<svg width=814 height=330 viewBox="0 0 814 330"><defs><linearGradient id=t x1=0 y1=0 x2=0 y2=1><stop offset=".12" stop-color="#fffbd0"/><stop offset=".5" stop-color="#ffd23e"/><stop offset=".52" stop-color="#ff9a1f"/><stop offset=".9" stop-color="#ff5a1f"/></linearGradient></defs>
<g font-family="Arial Black" font-weight=900 font-size=158 text-anchor=middle transform="translate(407 196) rotate(-4) skewX(-10)" stroke-linejoin=round><g fill="#1d1147" stroke="#1d1147" stroke-width=34>@DEEP@</g><text textLength=700 lengthAdjust=spacingAndGlyphs fill="#fff" stroke="#fff" stroke-width=15>GBA-CAST</text><text textLength=700 lengthAdjust=spacingAndGlyphs fill="url(#t)" stroke="#5a1650" stroke-width=3>GBA-CAST</text></g>
<text x=425 y=287 font-family="Avenir Next Condensed" font-weight=800 font-style=italic font-size=45 text-anchor=middle fill="#fff" stroke="#1d1147" stroke-width=11 paint-order=stroke stroke-linejoin=round transform="rotate(-4 407 196)">LIVE VIDEO AND SOUND ON A GBA</text></svg>
<svg class=seal viewBox="-100 -100 200 200"><polygon points="@STAR@" fill="#ffd23e" stroke="#1d1147" stroke-width=5 /><circle r=70 fill="#1d1147"/><g text-anchor=middle fill="#fff" font-family="Avenir Next Condensed" font-weight=800><text y=-6 font-size=26>RUNS IN AN</text><text y=23 font-size=28 fill="#ffd23e">EMULATOR</text></g></svg>
<div class=foot><span>240 × 160</span><span>30 FRAMES A SECOND</span><span>1 PLAYER</span></div></div>
<div class=shine></div></div></div></div>"""


def main():
    deep = "".join(f'<text x={i} y={i * 1.3:.1f} textLength=700 lengthAdjust=spacingAndGlyphs>GBA-CAST</text>' for i in range(0, 13, 2))
    star = " ".join(f"{r * math.cos(math.tau * i / 40):.1f},{r * math.sin(math.tau * i / 40):.1f}" for i in range(40) for r in [95 if i % 2 else 83])
    page = PAGE.replace("@ART@", art()).replace("@GBA@", console()).replace("@DEEP@", deep).replace("@STAR@", star)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        open(t + "/c.html", "w").write(page)
        try: subprocess.run([CHROME, "--headless=new", "--user-data-dir=" + t + "/p", "--no-first-run", "--hide-scrollbars", "--force-device-scale-factor=2", "--window-size=1920,1080", "--screenshot=" + t + "/c.png", "file://" + t + "/c.html"], stderr=subprocess.DEVNULL, timeout=40)
        except subprocess.TimeoutExpired: pass     # Chrome may linger after writing the picture
        Image.open(t + "/c.png").convert("RGB").resize((1920, 1080), Image.LANCZOS).save(HERE + "/../assets/cover.webp", quality=92)


if __name__ == "__main__": sys.exit(main())
