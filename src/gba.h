#pragma once
#include <stdatomic.h>
#include <stdint.h>
#include "enc.h"
#define FRAME_HZ 59.7275   // screen refreshes in a second of the GBA's own time
#define LINK_BPS 199000.0  // payload the ROM can take in per emulated second, measured, with a little slack
#define IN_HZ 18157        // sound going in: 16-bit mono at this rate
#define OUT_HZ 48000       // sound coming out
struct Pkt { uint32_t w[MAXPKT / 4 + 1]; int n; double born; uint16_t shown[H][W]; };
extern struct Pkt pkt[8];
extern int speed, fps, tone, speaker;  // set before gba_init: emulator speed-up 1-11, pictures a second, test tone in Hz, small-speaker sound
extern atomic_uint made, acked, keys;  // pictures put in, pictures on the GBA's screen, buttons as the GBA reports them
extern atomic_long wordsIn, wordsAll;
extern uint32_t px[256 * H];           // the GBA's screen: 256 pixels a row, the first 240 visible, bytes R G B and one to ignore
int gba_init(void);
int gba_cap(void);                     // bytes allowed for one picture
void gba_put(const uint8_t *rgb, double born, EncStats *s);  // encode and send a 240x160 RGB picture; only while made - acked < 2
void gba_sound(const int16_t *s, int n);
void gba_refresh(unsigned buttons);    // one screen refresh; call `speed` times every 1 / FRAME_HZ real seconds
int gba_take(int16_t *out, int max, double nudge);  // sound played since the last call; nudge 1 +- 0.005 keeps an output queue level
int gba_matches(unsigned n);           // does the screen show picture n exactly as the encoder meant it?
