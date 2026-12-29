// GBA-Cast player: runs the receiver ROM in mGBA at N times real speed, feeds its link port with encoded video, and serves the
// web page, which supplies pictures, draws the GBA with its live screen, and carries button presses both ways.
//   gba-cast [--speed 2] [--fps 30] [--port 8765] [--no-open] [--window [--scale 4]] [--commands] [--seconds N] [--record FILE]
//            [--no-sound | --plain-sound]
//   gba-cast --test clip.rgb [--out screen.rgb] [--tone 1000 --sound-out s16.raw]   240x160 RGB888 at --fps; checks every GBA picture against the encoder
#include <SDL2/SDL.h>
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include <math.h>
#include "gba.h"
#include "page.h"
#include "shell.h"
#define DIE(...) do { fprintf(stderr, __VA_ARGS__); exit(1); } while (0)
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static int port = 8765, scale = 4;

static struct { double ms, psnr, bytes, lat; int n, nlat; double msMax; } st; static pthread_mutex_t stm = PTHREAD_MUTEX_INITIALIZER;
static void produce(const uint8_t *rgb, double born) {
    EncStats s; gba_put(rgb, born, &s);
    pthread_mutex_lock(&stm); st.ms += s.ms; st.psnr += s.psnr; st.bytes += s.bytes; st.n++; if (s.ms > st.msMax) st.msMax = s.ms; pthread_mutex_unlock(&stm);
}

// ---- web server: GET / page, POST /frame 240x160 RGBA, POST /keys buttons held on the page (10-bit number),
//      GET /events what the GBA reports as pressed, GET /screen the GBA's screen as endless 240x160 RGBA pictures ----
static uint8_t scr[W * H * 4]; static unsigned scrSeq; static pthread_mutex_t scm = PTHREAD_MUTEX_INITIALIZER;
static atomic_uint webHeld, webHit; // webHit keeps a tap alive until the GBA has had a frame to see it
static void publish(void) {
    static uint32_t t[W * H]; for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) t[y * W + x] = px[y * 256 + x] | 0xFF000000u;
    if (scrSeq && !memcmp(t, scr, sizeof scr)) return;
    pthread_mutex_lock(&scm); memcpy(scr, t, sizeof scr); scrSeq++; pthread_mutex_unlock(&scm);
}
static uint8_t fresh[W * H * 3]; static double freshAt; static int hasFresh; static pthread_mutex_t fm = PTHREAD_MUTEX_INITIALIZER; static pthread_cond_t fc = PTHREAD_COND_INITIALIZER;
static atomic_int quit; static atomic_long posted;
static void *encoder(void *a) {
    (void)a; static uint8_t rgb[W * H * 3];
    for (;;) { // always the newest picture; older ones that did not get their turn are dropped
        while (made - acked >= 2) usleep(500);
        pthread_mutex_lock(&fm); while (!hasFresh) pthread_cond_wait(&fc, &fm); memcpy(rgb, fresh, sizeof rgb); double b = freshAt; hasFresh = 0; pthread_mutex_unlock(&fm);
        produce(rgb, b);
    }
}
static int sendAll(int fd, const void *b, size_t n) { const char *p = b; while (n) { ssize_t k = send(fd, p, n, 0); if (k <= 0) return -1; p += k; n -= k; } return 0; }
static void reply(int fd, const char *code, const char *type, const void *b, size_t n) { char h[256]; int k = snprintf(h, sizeof h, "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\nCache-Control: no-store\r\n\r\n", code, type, n); if (!sendAll(fd, h, k)) sendAll(fd, b, n); }
// ---- recording for demo videos: every refresh as [8-byte time][new picture?][2 bytes buttons]
//      [2 bytes count][that many 16-bit 48 kHz samples][picture if new], and the page's marks in FILE.marks ----
static const char *recPath; static FILE *recFile, *recMarks; static atomic_int recOn, recDone, recNew; static long recTicks; static pthread_mutex_t recm = PTHREAD_MUTEX_INITIALIZER;
static FILE *recOpen(const char *ext) { char p[600]; snprintf(p, sizeof p, "%s%s", recPath, ext); FILE *f = fopen(p, "wb"); if (!f) DIE("cannot write %s\n", p); return f; }
static void recordTick(const int16_t *snd, int count) {
    static unsigned seq; if (recNew) { if (recFile) fclose(recFile); recFile = NULL; recTicks = 0; recNew = 0; } // another take replaces the last
    if (recDone && recFile) { fclose(recFile); recFile = NULL; printf("recorded %ld refreshes to %s\n", recTicks, recPath); }
    if (!recPath || !recOn || recDone) return;
    double t = now(); uint8_t h[3] = {!recFile || seq != scrSeq, keys & 255, keys >> 8}; if (!recFile) recFile = recOpen("");
    fwrite(&t, 8, 1, recFile); fwrite(h, 3, 1, recFile); uint16_t c = count; fwrite(&c, 2, 1, recFile); fwrite(snd, 2, count, recFile); if (h[0]) for (int i = 0; i < W * H; i++) fwrite(scr + i * 4, 3, 1, recFile); seq = scrSeq; recTicks++;
}
static void recordMark(const char *k) {
    if (!strncmp(k, "note ", 5)) { printf("page: %s\n", k + 5); return; }
    double t = now(); pthread_mutex_lock(&recm); if (!strcmp(k, "on")) { if (recMarks) fclose(recMarks); recMarks = NULL; recDone = 0; recNew = 1; }
    if (!recMarks) recMarks = recOpen(".marks"); fprintf(recMarks, "%.4f %s\n", t, k); fflush(recMarks);
    if (!strcmp(k, "on")) recOn = 1; if (!strcmp(k, "done")) recDone = 1; if (!strncmp(k, "fail", 4)) { recOn = 0; printf("recording: %s\n", k); } pthread_mutex_unlock(&recm);
}
static atomic_uint newest, newestScreen; // the latest tab takes over: Chrome allows six connections to a site, and every open tab holds two
static void events(int fd) {
    unsigned me = ++newest;
    static const char *name[10] = {"A", "B", "Select", "Start", "Right", "Left", "Up", "Down", "R", "L"};
    const char *h = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n\r\n: hello\n\n"; if (sendAll(fd, h, strlen(h))) return;
    unsigned old = keys; double beat = now(), held = 0;
    while (!quit) { if (me != newest) { sendAll(fd, "event: moved\ndata: x\n\n", 22); return; }
        unsigned k = keys, hit = k & ~old; char b[64];
        if (hit) held = now() + .4; else if ((k & 0xF0) && k == old && now() > held) hit = k & 0xF0, held = now() + .15; // held directions repeat
        old = k;
        for (int i = 0; i < 10; i++) if (hit >> i & 1) { int n = snprintf(b, sizeof b, "data: %s\n\n", name[i]); if (sendAll(fd, b, n)) return; }
        if (now() - beat > 1) { char s[256]; pthread_mutex_lock(&stm); int m = st.n ? st.n : 1; static long lp; static int ln; int n = snprintf(s, sizeof s, "event: stats\ndata: {\"psnr\":%.1f,\"ms\":%.1f,\"kb\":%.1f,\"lat\":%.0f,\"shown\":%u}\n\n", st.psnr / m, st.ms / m, st.bytes / m / 1000, st.nlat ? st.lat / st.nlat * 1000 : 0, (unsigned)acked); (void)lp; (void)ln; pthread_mutex_unlock(&stm); beat = now(); if (sendAll(fd, s, n)) return; }
        usleep(4000); }
}
static void screen(int fd) { unsigned me = ++newestScreen; // always the newest picture; repeats once a second so a closed page is noticed
    const char *h = "HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"; if (sendAll(fd, h, strlen(h))) return;
    int buf = W * H * 4; setsockopt(fd, SOL_SOCKET, SO_SNDBUF, &buf, sizeof buf); uint8_t *b = malloc(buf); unsigned last = 0; double at = 0;
    while (!quit && me == newestScreen) { pthread_mutex_lock(&scm); int go = scrSeq && (scrSeq != last || now() - at > 1); if (go) memcpy(b, scr, buf), last = scrSeq; pthread_mutex_unlock(&scm);
        if (!go) usleep(2000); else { at = now(); if (sendAll(fd, b, buf)) break; } }
    free(b);
}
static void *client(void *a) {
    int fd = (int)(intptr_t)a, have = 0, one = 1; static const int MAX = 1 << 19; char *b = malloc(MAX); setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    char okHost[2][64], okOrigin[2][64]; const char *names[2] = {"localhost", "127.0.0.1"};
    for (int i = 0; i < 2; i++) snprintf(okHost[i], 64, "\r\nhost: %s:%d\r\n", names[i], port), snprintf(okOrigin[i], 64, "\r\norigin: http://%s:%d\r\n", names[i], port);
    for (;;) {
        char *end = NULL; while (!(b[have] = 0, end = strstr(b, "\r\n\r\n"))) { if (have > 16000) goto out; ssize_t k = recv(fd, b + have, 16384, 0); if (k <= 0) goto out; have += k; }
        int head = (int)(end - b) + 4, len = 0; char h[16500]; memcpy(h, b, head); h[head] = 0; char *line = strstr(h, "\r\n"); for (char *p = line; *p; p++) if (*p >= 'A' && *p <= 'Z') *p += 32;
        char *c = strstr(line, "\r\ncontent-length:"); if (c) len = atoi(c + 17);
        if (len < 0 || head + len > MAX - 16385) goto out;
        while (have < head + len) { ssize_t k = recv(fd, b + have, head + len - have, 0); if (k <= 0) goto out; have += k; }
        int host = strstr(line, okHost[0]) || strstr(line, okHost[1]), origin = strstr(line, okOrigin[0]) || strstr(line, okOrigin[1]); // other sites may not talk to us
        if (!host) reply(fd, "403 Forbidden", "text/plain", "no", 2);
        else if (!strncmp(h, "GET / ", 6)) reply(fd, "200 OK", "text/html; charset=utf-8", page_html, page_html_len);
        else if (!strncmp(h, "GET /?", 6)) reply(fd, "200 OK", "text/html; charset=utf-8", page_html, page_html_len);
        else if (!strncmp(h, "GET /shell.webp ", 16)) reply(fd, "200 OK", "image/webp", shell_webp, shell_webp_len);
        else if (!strncmp(h, "POST /record ", 13) && origin && recPath && len < 200) { char k[200] = {0}; memcpy(k, b + head, len); recordMark(k); reply(fd, "200 OK", "text/plain", "ok", 2); }
        else if (!strncmp(h, "POST /sound ", 12) && origin && len < 16384) { static __thread int16_t t[8192]; memcpy(t, b + head, len); gba_sound(t, len / 2); reply(fd, "200 OK", "text/plain", "ok", 2); }
        else if (!strncmp(h, "GET /events ", 12)) { unsigned n = newest + 1; events(fd); if (n == newest) webHeld = 0; goto out; }
        else if (!strncmp(h, "GET /screen ", 12)) { screen(fd); goto out; }
        else if (!strncmp(h, "POST /keys ", 11) && origin && len < 8) { char k[8] = {0}; memcpy(k, b + head, len); unsigned v = atoi(k) & 0x3FF; webHit |= v & ~webHeld; webHeld = v; reply(fd, "200 OK", "text/plain", "ok", 2); }
        else if (!strncmp(h, "POST /frame ", 12) && origin && len == W * H * 4) {
            pthread_mutex_lock(&fm); const uint8_t *s = (uint8_t *)b + head; for (int i = 0; i < W * H; i++) memcpy(fresh + i * 3, s + i * 4, 3); freshAt = now(); hasFresh = 1; posted++; pthread_cond_signal(&fc); pthread_mutex_unlock(&fm);
            reply(fd, "200 OK", "text/plain", "ok", 2); }
        else reply(fd, "404 Not Found", "text/plain", "no", 2);
        have -= head + len; memmove(b, b + head + len, have);
    }
out: close(fd); free(b); return NULL;
}
static void *server(void *a) {
    int s = (int)(intptr_t)a; for (;;) { int fd = accept(s, NULL, NULL); if (fd < 0) continue; int one = 1; setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one); pthread_t t; pthread_create(&t, NULL, client, (void *)(intptr_t)fd); pthread_detach(t); }
}

static int test(const char *in, const char *outp, const char *sndp) {
    FILE *sf = sndp ? fopen(sndp, "wb") : NULL; FILE *f = fopen(in, "rb"), *o = outp ? fopen(outp, "wb") : NULL; if (!f) DIE("cannot open %s\n", in);
    static uint8_t rgb[W * H * 3]; unsigned seen = 0; int late = 0, bad = 0, src = 0, more = 1; long run = 0; double t0 = now(), emu = 0;
    double per = FRAME_HZ * speed / fps, firstAck = 0, lastAck = 0, lagSum = 0; static double fed[8];
    while (more || seen != made) {
        if (more && run >= src * per) { // the next picture of the film is due
            if (fread(rgb, sizeof rgb, 1, f) != 1) more = 0; else { if (made - acked < 2) { fed[made & 7] = run; produce(rgb, 0); } else late++; src++; } }
        double a = now(); gba_refresh(0); emu += now() - a; run++; { static int16_t sb[4096]; int c = gba_take(sb, 4096, 1); if (sf) fwrite(sb, 2, c, sf); }
        if (acked != seen) { if (acked != seen + 1) DIE("skipped a picture\n"); if (!gba_matches(seen)) bad++; lagSum += run - fed[seen & 7]; if (!seen) firstAck = run; lastAck = run; seen++;
            if (o) for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) fwrite(&px[y * 256 + x], 3, 1, o); }
        if (run > 200000) DIE("stuck: made %u shown %u\n", (unsigned)made, seen);
    }
    double real = FRAME_HZ * speed; int m = st.n ? st.n : 1;
    printf("%s: shown %u of %d, dropped %d, WRONG %d | %.1f fps at %dx | PSNR %.2f dB | %.1f KB a frame (cap %.1f) | encode %.1f ms, worst %.1f | link busy %.0f%%, %.0f KB/s possible at 1x | picture on screen after %.0f ms | mGBA needs %.0f%% of one core\n", in, seen, src, late, bad,
        (seen - 1) / ((lastAck - firstAck) / real), speed, st.psnr / m, st.bytes / m / 1000, gba_cap() / 1000., st.ms / m, st.msMax, 100. * wordsIn / wordsAll, wordsAll * 4 / (run / FRAME_HZ) / 1000, lagSum / seen / real * 1000, 100 * emu / (run / real));
    (void)t0; if (sf) fclose(sf); return bad || late > src / 20;
}
static atomic_uint typed; static char shotPath[512]; static atomic_int wantShot; // --commands: "press A" and "shot file.rgb" on stdin
static void *commands(void *a) {
    (void)a; char l[600]; static const char *n[10] = {"A", "B", "Select", "Start", "Right", "Left", "Up", "Down", "R", "L"};
    while (fgets(l, sizeof l, stdin)) { l[strcspn(l, "\n")] = 0;
        if (!strncmp(l, "press ", 6)) { for (int i = 0; i < 10; i++) if (!strcmp(l + 6, n[i])) { typed = 1u << i; usleep(120000); typed = 0; usleep(80000); } }
        else if (!strncmp(l, "shot ", 5)) { snprintf(shotPath, sizeof shotPath, "%s", l + 5); wantShot = 1; while (wantShot) usleep(2000); }
        else if (!strcmp(l, "quit")) quit = 1; }
    return NULL;
}
int main(int ac, char **av) {
    const char *in = NULL, *outp = NULL, *winShot = NULL, *sndp = NULL; int window = 0, commandsOn = 0, open = 1, quietly = 0; double secs = 0;
    for (int i = 1; i < ac; i++) { char *a = av[i], *v = i + 1 < ac ? av[i + 1] : "";
        if (!strcmp(a, "--speed")) speed = atoi(v), i++; else if (!strcmp(a, "--fps")) fps = atoi(v), i++; else if (!strcmp(a, "--port")) port = atoi(v), i++; else if (!strcmp(a, "--scale")) scale = atoi(v), i++;
        else if (!strcmp(a, "--test")) in = v, i++; else if (!strcmp(a, "--out")) outp = v, i++; else if (!strcmp(a, "--sound-out")) sndp = v, i++; else if (!strcmp(a, "--no-sound")) quietly = 1; else if (!strcmp(a, "--plain-sound")) speaker = 0; else if (!strcmp(a, "--tone")) tone = atoi(v), i++; else if (!strcmp(a, "--record")) recPath = v, i++; else if (!strcmp(a, "--window-shot")) winShot = v, i++; else if (!strcmp(a, "--seconds")) secs = atof(v), i++; else if (!strcmp(a, "--window")) window = 1; else if (!strcmp(a, "--commands")) commandsOn = 1; else if (!strcmp(a, "--no-open")) open = 0; else DIE("unknown option %s\n", a); }
    if (speed < 1 || speed > 11 || fps < 1 || fps > 60 || port < 1 || scale < 1) DIE("bad option value\n");
    SDL_SetHint(SDL_HINT_NO_SIGNAL_HANDLERS, "1"); // or SDL swallows Ctrl-C
    signal(SIGPIPE, SIG_IGN); setvbuf(stdout, NULL, _IOLBF, 0);
    if (gba_init()) DIE("mGBA did not accept the ROM\n");
    if (in) return test(in, outp, sndp);

    int s = socket(AF_INET, SOCK_STREAM, 0), one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in ad = {.sin_family = AF_INET, .sin_port = htons(port), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    if (bind(s, (struct sockaddr *)&ad, sizeof ad) || listen(s, 8)) DIE("port %d is in use. GBA-Cast may already be running: open http://localhost:%d, or pick another with --port\n", port, port);
    pthread_t t; pthread_create(&t, NULL, server, (void *)(intptr_t)s); pthread_create(&t, NULL, encoder, NULL);
    printf("GBA-Cast: open http://localhost:%d in Chrome\n", port);
    if (commandsOn) pthread_create(&t, NULL, commands, NULL);
    SDL_AudioDeviceID dev = 0; if (!quietly) { SDL_AudioSpec want = {.freq = OUT_HZ, .format = AUDIO_S16SYS, .channels = 1, .samples = 512}; if (SDL_Init(SDL_INIT_AUDIO) || !(dev = SDL_OpenAudioDevice(NULL, 0, &want, NULL, 0))) printf("no sound: %s\n", SDL_GetError()); else SDL_PauseAudioDevice(dev, 0); }
    if (open) { char c[128]; snprintf(c, sizeof c, "open -a 'Google Chrome' http://localhost:%d || open http://localhost:%d", port, port); if (system(c)) {} }
    SDL_Window *w = NULL; SDL_Renderer *r = NULL; SDL_Texture *tx = NULL; unsigned held = 0;
    if (window) { SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "nearest"); if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER)) DIE("SDL: %s\n", SDL_GetError());
        w = SDL_CreateWindow("GBA-Cast", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, W * scale, H * scale, SDL_WINDOW_RESIZABLE | SDL_WINDOW_ALLOW_HIGHDPI); r = SDL_CreateRenderer(w, -1, 0); SDL_RenderSetLogicalSize(r, W, H);
        tx = SDL_CreateTexture(r, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STREAMING, 256, H); SDL_SetTextureBlendMode(tx, SDL_BLENDMODE_NONE); }
    static const int kc[10] = {SDLK_x, SDLK_z, SDLK_BACKSPACE, SDLK_RETURN, SDLK_RIGHT, SDLK_LEFT, SDLK_UP, SDLK_DOWN, SDLK_s, SDLK_a};
    static const int pc[10] = {SDL_CONTROLLER_BUTTON_A, SDL_CONTROLLER_BUTTON_B, SDL_CONTROLLER_BUTTON_BACK, SDL_CONTROLLER_BUTTON_START, SDL_CONTROLLER_BUTTON_DPAD_RIGHT, SDL_CONTROLLER_BUTTON_DPAD_LEFT, SDL_CONTROLLER_BUTTON_DPAD_UP, SDL_CONTROLLER_BUTTON_DPAD_DOWN, SDL_CONTROLLER_BUTTON_RIGHTSHOULDER, SDL_CONTROLLER_BUTTON_LEFTSHOULDER};
    double start = now(), next = start, tick = start; unsigned seen = 0, lastShown = 0; long lastPosted = 0, lastWords = 0;
    while (!quit) {
        SDL_Event e; while (window && SDL_PollEvent(&e)) {
            if (e.type == SDL_QUIT) quit = 1;
            if (e.type == SDL_CONTROLLERDEVICEADDED) SDL_GameControllerOpen(e.cdevice.which);
            for (int i = 0; i < 10; i++) { int d = -1; if ((e.type == SDL_KEYDOWN || e.type == SDL_KEYUP) && e.key.keysym.sym == kc[i]) d = e.type == SDL_KEYDOWN; if ((e.type == SDL_CONTROLLERBUTTONDOWN || e.type == SDL_CONTROLLERBUTTONUP) && e.cbutton.button == pc[i]) d = e.type == SDL_CONTROLLERBUTTONDOWN; if (d >= 0) held = d ? held | 1u << i : held & ~(1u << i); } }
        unsigned press = held | typed | webHeld | atomic_exchange(&webHit, 0);
        for (int i = 0; i < speed; i++) { gba_refresh(press); while (seen != acked) { double l = now() - pkt[seen++ & 7].born; pthread_mutex_lock(&stm); st.lat += l; st.nlat++; pthread_mutex_unlock(&stm); } }
        publish(); double q = dev ? SDL_GetQueuedAudioSize(dev) / 2. / OUT_HZ : .06; int16_t snd[4096]; int count = gba_take(snd, 4096, 1 + fmax(-.005, fmin(.005, (q - .06) / 8)));
        if (dev && q < .25) { if (q < .005) { static const int16_t pad[OUT_HZ / 20]; SDL_QueueAudio(dev, pad, sizeof pad); } SDL_QueueAudio(dev, snd, count * 2); } recordTick(snd, count);
        if (wantShot) { FILE *f = fopen(shotPath, "wb"); if (f) { for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) fwrite(&px[y * 256 + x], 3, 1, f); fclose(f); } wantShot = 0; }
        if (window) { static uint32_t vis[256 * H]; for (int i = 0; i < 256 * H; i++) vis[i] = px[i] | 0xFF000000u; // mGBA leaves the alpha byte unset
            SDL_UpdateTexture(tx, NULL, vis, 1024); SDL_Rect q = {0, 0, W, H}; SDL_RenderClear(r); SDL_RenderCopy(r, tx, &q, NULL);
            if (winShot && now() - start > 4) { int ow, oh; SDL_RenderSetLogicalSize(r, 0, 0); SDL_GetRendererOutputSize(r, &ow, &oh); SDL_Surface *f = SDL_CreateRGBSurfaceWithFormat(0, ow, oh, 32, SDL_PIXELFORMAT_RGBA32); SDL_RenderReadPixels(r, NULL, f->format->format, f->pixels, f->pitch); SDL_SaveBMP(f, winShot); SDL_FreeSurface(f); SDL_RenderSetLogicalSize(r, W, H); winShot = NULL; }
            SDL_RenderPresent(r); }
        double t = now(); if (t - tick >= 2) { pthread_mutex_lock(&stm); int m = st.n ? st.n : 1;
            printf("%5.1f fps on the GBA, %5.1f arriving | %.0f KB/s | PSNR %.1f dB | encode %.1f ms (worst %.1f) | on screen %.0f ms after capture\n", (seen - lastShown) / (t - tick), (posted - lastPosted) / (t - tick), (wordsIn - lastWords) * 4 / (t - tick) / 1000, st.psnr / m, st.ms / m, st.msMax, st.nlat ? st.lat / st.nlat * 1000 : 0);
            memset(&st, 0, sizeof st); pthread_mutex_unlock(&stm); lastShown = seen; lastPosted = posted; lastWords = wordsIn; tick = t; }
        if (secs && t - start > secs) quit = 1;
        next += 1 / FRAME_HZ; if (next < t - .1) next = t; if (next > t) usleep((next - t) * 1e6);
    }
    return 0;
}
