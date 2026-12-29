// GBA-Cast receiver. The GBA is the link's clock master: 32-bit normal mode at 2 Mbps, one interrupt per word.
// Every word sent carries 0xA5 | frames shown (8 bits) | buttons (10 bits). Words received are 0 when idle, or
// 0x4743nnnn followed by an n-word picture: flags, [512-byte palette], 600-bit changed-block mask, one update per block;
// 0x474100bb and 76 words of sound for block bb; or 0x4753000n, the emulator's speed, which starts the sound.
// Pictures are unpacked into IWRAM, then copied to VRAM in one VBlank, so a frame never tears.
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned u32;
#define R16(a) (*(volatile u16 *)(0x04000000 + (a)))
#define R32(a) (*(volatile u32 *)(0x04000000 + (a)))
#define SLOT(n) ((u32 *)(0x02000000 + ((n) & 3) * 0x8000)) // four 32 KB packet buffers; the host keeps at most two in flight
#define IWRAM __attribute__((section(".iwram"), target("arm")))
static u32 tile[600][8], expand[256], rep[16];
static u16 map[20][32];
static volatile u32 ready, status;
static u32 left, rx, *wp;

// Sound: 8 blocks of 304 signed 8-bit samples go round and round through Direct Sound A. A block lasts `rate` screen refreshes
// (the emulator's speed-up), so it is always 1/60 of a real second. Timer 0 and the refresh both divide the same clock, so
// restarting the DMA every 8 blocks never drifts. The host reads the block being played from bits 18-20 and writes ahead of it.
static signed char ring[8 * 304 + 32] __attribute__((aligned(4)));
static u32 sub, blk, video; static volatile u32 rate, want, place;
#define PLAY() (R16(0xC6) = 0, R32(0xBC) = (u32)ring, R16(0xC6) = 0xB640)

IWRAM void isr(void) { // called by the BIOS, which saves r0-r3 and r12
    u32 f = R16(0x202);
    if (f & 0x80) {
        u32 v = R32(0x120);
        R32(0x120) = status | place | (~R16(0x130) & 0x3FF);
        R16(0x128) = 0x5083;
        R16(0x202) = 0x80;
        if (left) { *wp++ = v; if (!--left) ready += video; }
        else if (v >> 16 == 0x4743 && (v & 0xFFFF)) { left = v & 0xFFFF; wp = SLOT(rx++); video = 1; }
        else if (v >> 16 == 0x4741) { left = 76; wp = (u32 *)ring + (v & 7) * 76; video = 0; }
        else if (v >> 16 == 0x4753) want = v & 15;
    }
    if (f & 1) {
        R16(0x202) = 1;
        if (rate && ++sub == rate) { sub = 0; blk = (blk + 1) & 7; if (!blk) PLAY(); place = blk << 18; }
    }
}
static void soundStart(void) {
    R16(0x84) = 0x80; R16(0x82) = 0x0B04; R16(0x88) = 0x0200; R32(0xC0) = 0x040000A0;
    R16(0x100) = 65536 - 924 * want; // 18157 samples a real second
    u32 line = 160 + 6 * want; if (line > 227) line -= 228; // half-way between two DMA requests, so a late restart cannot slip one
    while (R16(0x06) != line) {}
    rate = want; PLAY(); R16(0x102) = 0x80;
}
#define MIX(a, b, m) ((a) ^ ((m) & ((a) ^ (b))))
IWRAM static void unpack(const u8 *p, const u32 *mask) {
    u16 *m = map[0];
    u32 (*t)[8] = tile;
    for (int i = 0; i < 600; i++, t++) {
        if (mask[i >> 5] >> (i & 31) & 1) {
            u32 h = *p++, *o = *t, *e = o + 8, c[8];
            m[i % 30] = i | (h >> 4) << 12;
            switch (h & 7) {
            case 0: { u32 v = rep[*p++]; while (o < e) *o++ = v; break; }
            case 1: c[0] = rep[*p & 15]; c[1] = rep[*p >> 4]; p++;
                while (o < e) { u32 a = expand[*p++]; *o++ = MIX(c[0], c[1], a); } break;
            case 2: for (int k = 0; k < 4; k += 2, p++) c[k] = rep[*p & 15], c[k + 1] = rep[*p >> 4];
                while (o < e) { u32 a = expand[*p++], b = expand[*p++]; *o++ = MIX(MIX(c[0], c[1], a), MIX(c[2], c[3], a), b); } break;
            case 3: for (int k = 0; k < 8; k += 2, p++) c[k] = rep[*p & 15], c[k + 1] = rep[*p >> 4];
                while (o < e) { u32 a = expand[*p++], b = expand[*p++], d = expand[*p++];
                    *o++ = MIX(MIX(MIX(c[0], c[1], a), MIX(c[2], c[3], a), b), MIX(MIX(c[4], c[5], a), MIX(c[6], c[7], a), b), d); } break;
            default: while (o < e) { *o++ = p[0] | p[1] << 8 | p[2] << 16 | (u32)p[3] << 24; p += 4; }
            }
        }
        if (i % 30 == 29) m += 32;
    }
}
static void dma(const void *s, u32 d, u32 words) { R32(0xD4) = (u32)s; R32(0xD8) = d; R32(0xDC) = 0x84000000 | words; }
IWRAM void run(void) {
    for (int i = 0; i < 256; i++) { u32 v = 0; for (int b = 0; b < 8; b++) if (i >> b & 1) v |= 15u << b * 4; expand[i] = v; }
    for (int i = 0; i < 16; i++) rep[i] = i * 0x11111111u;
    for (int i = 0; i < 600; i++) map[i / 30][i % 30] = i;
    status = 0xA5u << 24;
    *(volatile u32 *)0x03007FFC = (u32)isr;
    R16(0x00) = 0x0100; R16(0x08) = 28 << 8; // mode 0, BG0 only, 16-colour tiles at 0x06000000, map at 0x0600E000
    R16(0x204) = 0x4317;
    R16(0x134) = 0; R16(0x128) = 0x5003;
    R16(0x04) = 8; R16(0x200) = 0x81; R16(0x208) = 1;
    R32(0x120) = status; R16(0x128) = 0x5083;
    for (u32 done = 0;; done++) {
        while (ready == done) if (want && !rate) soundStart();
        const u32 *q = SLOT(done), flags = *q++, *pal = 0;
        if (flags & 1) pal = q, q += 128;
        unpack((const u8 *)(q + 19), q);
        while (R16(0x06) != 160) {}
        if (pal) dma(pal, 0x05000000, 128);
        dma(map, 0x0600E000, 320);
        dma(tile, 0x06000000, 4800);
        status = 0xA5u << 24 | ((done + 1) & 255) << 10;
    }
}
__attribute__((naked, section(".start"))) void _start(void) {
    __asm__(".arm\n b 1f\n .space 188\n 1: mov r0,#0x12\n msr cpsr_c,r0\n ldr sp,=0x03007fa0\n mov r0,#0x1f\n msr cpsr_c,r0\n ldr sp,=0x03007f00\n"
            "ldr r0,=__iw_start\n ldr r1,=__iw_load\n ldr r2,=__iw_end\n 2: cmp r0,r2\n ldrlo r3,[r1],#4\n strlo r3,[r0],#4\n blo 2b\n"
            "ldr r2,=__bss_end\n mov r3,#0\n 3: cmp r0,r2\n strlo r3,[r0],#4\n blo 3b\n ldr r0,=run\n bx r0\n .ltorg");
}
