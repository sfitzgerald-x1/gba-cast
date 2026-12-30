# gba-cast

Plays video, picture and sound, on an emulated Game Boy Advance: 240x160 at 30 frames a second, live, through the console's link port.

![The page: a Game Boy Advance playing a video](docs/img/page.png)

    ./setup        # once: builds mGBA here (macOS, Homebrew)
    ./gba-cast

Chrome opens a page with a GBA on it. Paste a YouTube link or open a file, press Play, and let Chrome share **this tab** with its sound.
The small Source panel has to stay in view, because that is where the picture is taken from. Stop with Ctrl-C.
Nothing is downloaded or uploaded: the page talks only to the program on your own machine, and to YouTube for YouTube's own player.

| GBA button | Key | Does |
|---|---|---|
| A | X | play or pause |
| Left, Right | arrows | skip 10 s |
| Up, Down | arrows | volume |
| B | Z | mute |
| Start | Enter | start again |
| Select | Backspace | fit or fill |
| L, R | A, S | previous or next video you have played |

Clicking the GBA works too. A gamepad should, but has not been tried. Each press goes into the emulated GBA and comes back over the link.

Options: `--speed 2` (emulator speed: more speed, more detail), `--fps 30`, `--port 8765`, `--no-open`, `--no-sound`,
`--plain-sound` (without the small-speaker tone), `--window` (a separate GBA window too).

## How it works

    video in the page -> 240x160 pictures and 18 kHz sound -> encoder -> link port -> ROM on the emulated GBA -> screen and speaker

- **Picture** (`src/enc.c`): 600 blocks of 8x8 pixels. Each changed block is sent in the best of five forms (1, 2, 4, 8 or 16 colours, 2 to 33 bytes)
  that keeps the whole picture inside a hard byte limit. 16 palettes of 15 colours follow the film.
- **ROM** (`src/rom.c`): takes one 32-bit word per interrupt at 2 Mbit/s, unpacks into fast memory and copies the picture to video memory in one
  screen refresh, so it never tears.
- **Sound**: 8-bit, 18157 Hz, one channel, through the GBA's Direct Sound, then a filter that sounds like a small speaker. It uses about 5% of the link.
- **Speed-up**: the emulator runs at twice real speed, which doubles what the link carries. A real GBA could not keep up at these settings, and none has been tried.

`src/gba.c` is the emulator, link and sound with no Mac-specific code; `src/host.c` is the Mac program and local web server; `src/page.html` is the page.

## Checks

- `make test`: compares every picture on the GBA's screen, pixel by pixel, with what the encoder meant. `./gba-cast --test clip.rgb` does it for your own 240x160 RGB film.
- `PW=<playwright-core folder> node tools/try.cjs <video file>`: the whole chain in a temporary Chrome, every button by click and by key. YouTube does not start in that automated Chrome.
- `PW=<playwright-core folder> node tools/tabs.cjs`: with several tabs open, the newest one works and the others step aside.

Measured on an M5 Max: 30 frames a second, about 2 ms to encode a picture, sound within about 40 ms of the picture once it settles.

## Limits

- macOS and desktop Chrome only. Videos whose owner blocks embedding do not play.
- YouTube's developer rules restrict copying and altering its videos, so think before putting this, or recordings of other people's videos, in public.
- `tools/reel.py` cuts a demo video from `--record`; it borrows drawing code from [token-boy](https://github.com/sfitzgerald-x1/token-boy), expected next to this folder.
- `tools/cover.py` draws the box cover (`assets/cover.webp`), one of the endings `reel.py --ending` offers; `tools/endings.py` draws the others.

## In the browser, without the Mac program

`web/` is the same encoder, ROM and emulator as WebAssembly: a page that plays a video file on the GBA with nothing uploaded. It is kept built. To try it:

    cd web && python3 -m http.server 8899     # then open http://localhost:8899

Only Chrome on a Mac has been tested. To put it on a site, serve the folder over HTTPS with `.wasm` as `application/wasm`; the call is described at the top of `web/gba-cast.js`. To rebuild it, clone
[emsdk](https://github.com/emscripten-core/emsdk) into `third_party/emsdk`, run `./emsdk install 7.0.5 && ./emsdk activate 7.0.5` there, then `make web`.

MIT licensed. [mGBA](https://github.com/mgba-emu/mgba) (MPL 2.0) is fetched by `./setup`; `web/gba.wasm` contains it, built unchanged from its 0.11.0 release. The console picture was generated with GPT.
Not affiliated with or endorsed by Nintendo; Game Boy Advance is its trademark.
