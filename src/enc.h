#pragma once
#include <stdint.h>
enum { W = 240, H = 160, NT = 600, MAXPKT = 4 + 512 + 76 + NT * 33 + 4 };
typedef struct { int bytes, blocks, palette; double psnr, ms; } EncStats;
void enc_init(void);
// Encode one 240x160 RGB888 picture into at most cap bytes. Returns the packet size, a multiple of 4.
int enc_frame(const uint8_t *rgb, int cap, uint8_t *out, EncStats *st);
void enc_shown(uint16_t out[H][W]); // the picture the GBA will show, 15-bit colour
