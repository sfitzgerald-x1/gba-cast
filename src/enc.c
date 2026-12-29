// Live tile encoder: 16 palettes of 15 colours plus one shared, and for every changed 8x8 block the best of five compact
// forms (1, 2, 4, 8 or 16 colours) that fits a hard byte cap. Causal: it only knows the current picture and the GBA's screen.
#include "enc.h"
#ifdef __APPLE__
#include <dispatch/dispatch.h>
#endif
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
enum { NP = 16, TOP = 2, CHUNK = 12 };
static const int size[5] = {2, 10, 19, 29, 33}, keep[5] = {1, 2, 4, 8, 16};
static int pr[NP][16], pg[NP][16], pb[NP][16];
static u16 col[NP][16];
static u8 cur[NT][64], curPal[NT];
static int R[NT][64], G[NT][64], B[NT][64], fl[NT][NP], d0[NT];
static struct { int pal[TOP], err[TOP][5]; u8 idx[TOP][5][64], set[TOP][5][16]; } cand[NT];
static int started, since, owed, rest; static double floorAt; static u8 prevY[H][W];

static inline int ex(int c) { return c << 3 | c >> 2; }
static inline u16 pack(int r, int g, int b) { return (r * 31 + 127) / 255 | (g * 31 + 127) / 255 << 5 | (b * 31 + 127) / 255 << 10; }
static inline int near(int p, int r, int g, int b) { // distance << 4 | colour
    int m = 1 << 30;
    for (int c = 0; c < 16; c++) { int x = r - pr[p][c], y = g - pg[p][c], z = b - pb[p][c], d = (x * x + y * y + z * z) << 4 | c; m = d < m ? d : m; }
    return m;
}
#if defined(__APPLE__) && !defined(ONE_THREAD)
#define PAR(...) dispatch_apply(NT / CHUNK, DISPATCH_APPLY_AUTO, ^(size_t k) { for (int i_ = 0; i_ < CHUNK; i_++) { int t = (int)k * CHUNK + i_; __VA_ARGS__ } });
#else
#define PAR(...) for (int t = 0; t < NT; t++) { __VA_ARGS__ }
#endif
static double floors(void) {
    PAR(for (int p = 0; p < NP; p++) { int e = 0; for (int k = 0; k < 64; k++) e += near(p, R[t][k], G[t][k], B[t][k]) >> 4; fl[t][p] = e; })
    double s = 0; for (int t = 0; t < NT; t++) { int b = fl[t][0]; for (int p = 1; p < NP; p++) if (fl[t][p] < b) b = fl[t][p]; s += b; }
    return s / (W * H * 3.0);
}
static void loadCol(void) { for (int p = 0; p < NP; p++) for (int c = 0; c < 16; c++) { u16 v = c ? col[p][c] : col[0][0]; pr[p][c] = ex(v & 31); pg[p][c] = ex(v >> 5 & 31); pb[p][c] = ex(v >> 10 & 31); } }
static void train(int warm) {
    static int own[NT], ix[NT][64]; int its = warm ? 3 : 8, sh = 0;
    if (!warm) {
        static int hist[32768]; memset(hist, 0, sizeof hist); static int m[NT][3];
        for (int t = 0; t < NT; t++) { m[t][0] = m[t][1] = m[t][2] = 0; for (int k = 0; k < 64; k++) hist[pack(R[t][k], G[t][k], B[t][k])]++, m[t][0] += R[t][k], m[t][1] += G[t][k], m[t][2] += B[t][k]; }
        for (int i = 1; i < 32768; i++) if (hist[i] > hist[sh]) sh = i;
        int md[NT], s = 0; for (int t = 0; t < NT; t++) md[t] = 1 << 30;
        for (int p = 0; p < NP; p++) { // spread starting blocks over the picture's average colours
            for (int t = 0; t < NT; t++) { int d = 0; for (int z = 0; z < 3; z++) { int q = (m[t][z] - m[s][z]) / 64; d += q * q; } if (d < md[t]) md[t] = d, own[t] = p; }
            s = 0; for (int t = 0; t < NT; t++) if (md[t] > md[s]) s = t; }
        for (int p = 0; p < NP; p++) { int n = 0, list[NT]; for (int t = 0; t < NT; t++) if (own[t] == p) list[n++] = t;
            for (int c = 1; c < 16; c++) { int q = n ? list[(c * 7919) % n] : 0, k = c * 37 & 63; pr[p][c] = R[q][k]; pg[p][c] = G[q][k]; pb[p][c] = B[q][k]; } }
    } else sh = col[0][0];
    for (int p = 0; p < NP; p++) pr[p][0] = ex(sh & 31), pg[p][0] = ex(sh >> 5 & 31), pb[p][0] = ex(sh >> 10 & 31);
    for (int it = 0; it < its; it++) {
        floors();
        PAR(int b = 0; for (int p = 1; p < NP; p++) if (fl[t][p] < fl[t][b]) b = p; own[t] = b; for (int k = 0; k < 64; k++) ix[t][k] = near(b, R[t][k], G[t][k], B[t][k]);)
        static int sum[NP][16][4], worst[NP][4]; memset(sum, 0, sizeof sum); memset(worst, 0, sizeof worst);
        for (int t = 0; t < NT; t++) for (int k = 0; k < 64; k++) { int p = own[t], d = ix[t][k] >> 4, *s = sum[p][ix[t][k] & 15]; s[0] += R[t][k]; s[1] += G[t][k]; s[2] += B[t][k]; s[3]++;
            if (d > worst[p][3]) worst[p][0] = R[t][k], worst[p][1] = G[t][k], worst[p][2] = B[t][k], worst[p][3] = d; }
        for (int p = 0; p < NP; p++) { int used = 0; for (int c = 1; c < 16; c++) { int *s = sum[p][c], n = s[3];
            if (n) pr[p][c] = (s[0] + n / 2) / n, pg[p][c] = (s[1] + n / 2) / n, pb[p][c] = (s[2] + n / 2) / n;
            else if (!used && worst[p][3] > 200 && it < its - 1) pr[p][c] = worst[p][0], pg[p][c] = worst[p][1], pb[p][c] = worst[p][2], used = 1; } }
    }
    for (int p = 0; p < NP; p++) { col[p][0] = sh; for (int c = 1; c < 16; c++) col[p][c] = pack(pr[p][c], pg[p][c], pb[p][c]); }
    loadCol();
}
static int better(double now_, double by) { // fresh colours, kept only if they fit the picture clearly better than the present ones
    static u16 was[NP][16]; memcpy(was, col, sizeof col); train(0); double f = floors(); if (f < by * now_ - .5) { floorAt = f; return 1; }
    memcpy(col, was, sizeof col); loadCol(); floors(); return 0;
}
static void reduce(int t, int r) { // drop the least useful colour until 8, 4, 2 and 1 remain
    int p = cand[t].pal[r], alive[16], n = 0, tab[16][64], cnt[16] = {0};
    for (int k = 0; k < 64; k++) cnt[near(p, R[t][k], G[t][k], B[t][k]) & 15]++;
    for (int c = 0; c < 16; c++) if (cnt[c]) { for (int k = 0; k < 64; k++) { int x = R[t][k] - pr[p][c], y = G[t][k] - pg[p][c], z = B[t][k] - pb[p][c]; tab[n][k] = x * x + y * y + z * z; } alive[n++] = c; }
    for (int m = 4; m >= 0; m--) {
        int b1[64], b2[64], bi[64];
        for (;;) {
            for (int k = 0; k < 64; k++) b1[k] = b2[k] = 1 << 28, bi[k] = 0;
            for (int a = 0; a < n; a++) for (int k = 0; k < 64; k++) { int d = tab[a][k], l = d < b1[k]; b2[k] = l ? b1[k] : d < b2[k] ? d : b2[k]; bi[k] = l ? a : bi[k]; b1[k] = l ? d : b1[k]; }
            if (n <= keep[m]) break;
            int loss[16] = {0}, w = 0; for (int k = 0; k < 64; k++) loss[bi[k]] += b2[k] - b1[k];
            for (int a = 1; a < n; a++) if (loss[a] < loss[w]) w = a;
            n--; alive[w] = alive[n]; memcpy(tab[w], tab[n], sizeof tab[0]);
        }
        int e = 0; for (int k = 0; k < 64; k++) e += b1[k], cand[t].idx[r][m][k] = bi[k];
        cand[t].err[r][m] = e; for (int a = 0; a < 16; a++) cand[t].set[r][m][a] = alive[a < n ? a : 0];
    }
}
void enc_init(void) { started = since = owed = rest = 0; memset(cur, 0, sizeof cur); memset(curPal, 0, sizeof curPal); memset(col, 0, sizeof col); loadCol(); }
void enc_shown(u16 o[H][W]) { for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { int t = y / 8 * 30 + x / 8, c = cur[t][(y & 7) * 8 + (x & 7)]; o[y][x] = c ? col[curPal[t]][c] : col[0][0]; } }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec * 1e-6; }

int enc_frame(const u8 *rgb, int cap, u8 *out, EncStats *st) {
    double t0 = now(), diff = 0; int newPal = 0;
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { const u8 *p = rgb + (y * W + x) * 3; int t = y / 8 * 30 + x / 8, k = (y & 7) * 8 + (x & 7), l = (p[0] * 77 + p[1] * 150 + p[2] * 29) >> 8;
        R[t][k] = p[0]; G[t][k] = p[1]; B[t][k] = p[2]; diff += abs(l - prevY[y][x]); prevY[y][x] = l; }
    diff /= W * H;
    double f = started ? floors() : 0; if (started && diff > 28) owed = 1; int cut = !started || (owed && since > 3); // a change of scene too soon after the last one is owed new colours
    if (cut || (since >= 8 && f > 1.25 * floorAt + 1.5)) { train(!cut); f = floorAt = floors(); newPal = 1; since = owed = 0; started = 1; rest = 8; }
    else if (since >= rest) { newPal = better(f, .7); rest = newPal ? 8 : rest < 60 ? rest * 2 : rest; since = 0; } // the first picture of a scene can be a poor guide, so look again, ever less often
    since++;
    PAR(
        int e = 0, q = curPal[t]; for (int k = 0; k < 64; k++) { int c = cur[t][k], x = R[t][k] - pr[q][c], y = G[t][k] - pg[q][c], z = B[t][k] - pb[q][c]; e += x * x + y * y + z * z; }
        d0[t] = e; if (e <= 64 * 3 * 2) { d0[t] = 0; continue; }
        int a = 0, b = -1; for (int p = 1; p < NP; p++) if (fl[t][p] < fl[t][a]) a = p;
        for (int p = 0; p < NP; p++) if (p != a && (b < 0 || fl[t][p] < fl[t][b])) b = p;
        cand[t].pal[0] = a; cand[t].pal[1] = b; reduce(t, 0); reduce(t, 1);)
    int fixed = 4 + (newPal ? 512 : 0) + 76, room = (cap & ~3) - fixed, pick[NT], best[NT], n = 0; double lo = 0, hi = 1e6; memset(best, -1, sizeof best);
    for (int it = 0; it < 22; it++) { // cheapest error + price * bytes, with the lowest price that fits
        double price = it ? sqrt((lo + .01) * hi) : 0; int used = 0;
        for (int t = 0; t < NT; t++) { pick[t] = -1; if (!d0[t]) continue; double j = d0[t]; for (int o = 0; o < TOP * 5; o++) { double v = cand[t].err[o / 5][o % 5] + price * size[o % 5]; if (v < j) j = v, pick[t] = o; } if (pick[t] >= 0) used += size[pick[t] % 5]; }
        if (used <= room) { hi = price; memcpy(best, pick, sizeof best); if (!it) break; } else lo = price;
    }
    u8 *p = out; memset(p, 0, fixed); p[0] = newPal; p += 4;
    if (newPal) { for (int q = 0; q < NP; q++) for (int c = 0; c < 16; c++) { u16 v = c ? col[q][c] : col[0][0]; *p++ = v; *p++ = v >> 8; } }
    u8 *mask = p; p += 76;
    for (int t = 0; t < NT; t++) { if (best[t] < 0) continue; n++;
        int r = best[t] / 5, m = best[t] % 5; u8 *ix = cand[t].idx[r][m], *s = cand[t].set[r][m]; mask[t >> 3] |= 1 << (t & 7); *p++ = m | cand[t].pal[r] << 4; curPal[t] = cand[t].pal[r];
        for (int k = 0; k < 64; k++) cur[t][k] = s[ix[k]];
        if (!m) *p++ = s[0];
        else if (m < 4) { for (int a = 0; a < keep[m]; a += 2) *p++ = s[a] | s[a + 1] << 4; for (int y = 0; y < 8; y++) for (int b = 0; b < m; b++) { int v = 0; for (int x = 0; x < 8; x++) v |= (ix[y * 8 + x] >> b & 1) << x; *p++ = v; } }
        else for (int k = 0; k < 64; k += 2) *p++ = cur[t][k] | cur[t][k + 1] << 4; }
    while ((p - out) & 3) *p++ = 0;
    if (st) { double e = 0; for (int t = 0; t < NT; t++) for (int k = 0; k < 64; k++) { int q = curPal[t], c = cur[t][k], x = R[t][k] - pr[q][c], y = G[t][k] - pg[q][c], z = B[t][k] - pb[q][c]; e += x * x + y * y + z * z; }
        e /= W * H * 3.0; *st = (EncStats){(int)(p - out), n, newPal, e < .01 ? 68 : 10 * log10(65025 / e), now() - t0}; }
    return (int)(p - out);
}
