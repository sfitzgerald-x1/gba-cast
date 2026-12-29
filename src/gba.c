// The GBA side of gba-cast: the receiver ROM in mGBA, its link port, sound in and out. Plain C with no operating-system calls
// beyond a mutex, so it can also be built for the web. Pictures and sound may be put in from other threads than gba_refresh.
#include <math.h>
#include <mgba/core/core.h>
#include <mgba/core/log.h>
#include <mgba/gba/interface.h>
#include <mgba/internal/gba/gba.h>
#include <mgba/internal/gba/io.h>
#include <mgba-util/audio-buffer.h>
#include <mgba-util/vfs.h>
#include <pthread.h>
#include <string.h>
#include "gba.h"
#include "rom.h"
int speed = 2, fps = 30, tone, speaker = 1;

// ---- packets, encoder to link: single producer, single consumer ----
struct Pkt pkt[8];
atomic_uint made, acked, keys;
static unsigned taken; atomic_long wordsIn, wordsAll;
static struct mCore *core; uint32_t px[256 * H];
// ---- sound: the page's samples in, 8 bits to the GBA, the GBA's own output back out through a small speaker ----
#define SND_HZ (FRAME_HZ * 304) // what the GBA plays in a real second
#define RESERVE 2200 // samples kept waiting, 120 ms: Chrome pauses now and then, and an empty reserve is heard as a gap
static float sIn[1 << 14]; static unsigned sPut, sGet; static pthread_mutex_t sndm = PTHREAD_MUTEX_INITIALIZER; 
void gba_sound(const int16_t *s, int n) { pthread_mutex_lock(&sndm); for (int i = 0; i < n; i++) sIn[sPut++ & 16383] = s[i] / 32768.f; if (sPut - sGet > 7200) sGet = sPut - RESERVE; pthread_mutex_unlock(&sndm); } // over 0.4 s behind: skip ahead
static void soundBlock(int8_t *o) { // 304 samples, read a touch faster or slower to keep the reserve level
    static double pos; static int going; static long n; pthread_mutex_lock(&sndm); int have = sPut - sGet; if (!going) going = have > RESERVE; if (have < 320) going = 0;
    double step = 1 + fmax(-.01, fmin(.01, (have - RESERVE) / 60000.));
    for (int i = 0; i < 304; i++) { double x = 0; if (tone) x = .5 * sin(2 * M_PI * tone * n++ / SND_HZ); else if (going) { float a = sIn[sGet & 16383], b = sIn[sGet + 1 & 16383]; x = a + (b - a) * pos; pos += step; while (pos >= 1) pos--, sGet++; }
        int v = (int)lrint(x * 127); o[i] = v < -127 ? -127 : v > 127 ? 127 : v; }
    pthread_mutex_unlock(&sndm);
}
static struct Biquad { double b0, b1, b2, a1, a2, x1, x2, y1, y2; } spk[3];
static void biquad(struct Biquad *q, int kind, double f, double Q, double db) { double w = 2 * M_PI * f / OUT_HZ, c = cos(w), al = sin(w) / 2 / Q, A = pow(10, db / 40), a0 = kind == 2 ? 1 + al / A : 1 + al;
    if (kind == 0) q->b0 = (1 + c) / 2, q->b1 = -(1 + c), q->b2 = q->b0; else if (kind == 1) q->b0 = (1 - c) / 2, q->b1 = 1 - c, q->b2 = q->b0; else q->b0 = 1 + al * A, q->b1 = -2 * c, q->b2 = 1 - al * A;
    q->b0 /= a0; q->b1 /= a0; q->b2 /= a0; q->a1 = -2 * c / a0; q->a2 = (kind == 2 ? 1 - al / A : 1 - al) / a0; }
static double filter(struct Biquad *q, double x) { double y = q->b0 * x + q->b1 * q->x1 + q->b2 * q->x2 - q->a1 * q->y1 - q->a2 * q->y2; q->x2 = q->x1; q->x1 = x; q->y2 = q->y1; q->y1 = y; return y; }
int gba_take(int16_t *o, int max, double nudge) { // everything the GBA has played since the last call, at 48 kHz
    static double pos = 1, prev; int16_t s[2]; struct mAudioBuffer *b = core->getAudioBuffer(core); double step = core->audioSampleRate(core) * (double)speed / OUT_HZ * nudge; int n = 0;
    while (mAudioBufferRead(b, s, 1)) { double x = s[0] / 32768.; pos--; while (pos < 0 && n < max) { double y = x + (prev - x) * -pos; if (speaker) y = filter(&spk[2], filter(&spk[1], filter(&spk[0], y))); y *= 1.6; o[n++] = (int16_t)(32000 * tanh(y)); pos += step; } prev = x; }
    return n;
}
static uint32_t link32(struct GBASIODriver *d) { // the GBA finished sending one word; what it receives in exchange
    uint16_t *io = d->p->p->memory.io; uint32_t v = io[GBA_REG(SIODATA32_LO)] | (uint32_t)io[GBA_REG(SIODATA32_HI)] << 16;
    static const uint32_t *from; static int left, video, told; static unsigned block; static uint32_t snd[76];
    wordsAll++;
    if (v >> 24 != 0xA5) return 0;
    keys = v & 0x3FF; acked += ((v >> 10 & 255) - acked) & 255;
    if (left) { uint32_t w = *from++; wordsIn++; if (!--left && video) taken++; return w; }
    if (!told) { told = 1; return 0x47530000u | speed; }
    if (block != ((v >> 18) + 4 & 7)) { unsigned b = block; block = block + 1 & 7; soundBlock((int8_t *)snd); from = snd; left = 76; video = 0; return 0x47410000u | b; } // three blocks ahead of the one playing
    if (taken != made) { from = pkt[taken & 7].w; left = pkt[taken & 7].n; video = 1; return 0x47430000u | left; }
    return 0;
}
static bool handles(struct GBASIODriver *d, enum GBASIOMode m) { (void)d; return m == GBA_SIO_NORMAL_32; }
static int devices(struct GBASIODriver *d) { (void)d; return 1; }
static struct GBASIODriver sio = {.finishNormal32 = link32, .handlesMode = handles, .connectedDevices = devices};
static void quiet(struct mLogger *l, int c, enum mLogLevel v, const char *f, va_list a) { (void)l; (void)c; (void)v; (void)f; (void)a; }

int gba_cap(void) { int c = (int)((LINK_BPS * speed - 18600) / fps); return c > MAXPKT - 4 ? MAXPKT - 4 : c; }
void gba_put(const uint8_t *rgb, double born, EncStats *s) {
    struct Pkt *p = &pkt[made & 7]; p->n = enc_frame(rgb, gba_cap(), (uint8_t *)p->w, s) / 4; p->born = born; enc_shown(p->shown); made++;
}
int gba_matches(unsigned n) { const struct Pkt *p = &pkt[n & 7]; for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { uint32_t c = px[y * 256 + x]; if (((c >> 3 & 31) | (c >> 11 & 31) << 5 | (c >> 19 & 31) << 10) != p->shown[y][x]) return 0; } return 1; }
void gba_refresh(unsigned buttons) { core->setKeys(core, buttons); core->runFrame(core); }
int gba_init(void) {
    static struct mLogger lg = {.log = quiet}; mLogSetDefaultLogger(&lg);
    struct VFile *vf = VFileFromConstMemory(rom_gba, rom_gba_len); core = mCoreFindVF(vf); if (!core) return -1;
    core->init(core); mCoreInitConfig(core, NULL); core->setVideoBuffer(core, (mColor *)px, 256); core->loadROM(core, vf); core->setPeripheral(core, mPERIPH_GBA_LINK_PORT, &sio); core->reset(core);
    biquad(&spk[0], 0, 380, .8, 0); biquad(&spk[1], 2, 2100, .9, 5); biquad(&spk[2], 1, 7200, .7, 0); // a small, thin speaker
    enc_init(); for (int i = 0; i < 20; i++) core->runFrame(core);
    return 0;
}
