// What web/worker.js calls. The module is loaded twice, each in its own worker: one encodes pictures, the other is the GBA. One thread each, no files.
#include <emscripten.h>
#include <string.h>
#include "gba.h"
#define API EMSCRIPTEN_KEEPALIVE
static uint8_t in[W * H * 4], rgb[W * H * 3], screen[W * H * 4]; static struct { uint32_t w[MAXPKT / 4 + 1]; uint16_t shown[H][W]; } packet; // the packet, then what the GBA should make of it
static int16_t sndIn[8192], sndOut[8192]; static EncStats st; static unsigned seen; static int wrong;
// ---- the encoder ----
API void web_encoder(int speed_, int fps_) { speed = speed_; fps = fps_; enc_init(); }
API uint8_t *web_in(void) { return in; } // 240x160 RGBA
API int web_encode(void) { for (int i = 0; i < W * H; i++) memcpy(rgb + i * 3, in + i * 4, 3); int n = enc_frame(rgb, gba_cap(), (uint8_t *)packet.w, &st); enc_shown(packet.shown); return n; }
API void *web_packet(void) { return &packet; }
API int web_packet_size(void) { return sizeof packet; }
API double web_psnr(void) { return st.psnr; }
// ---- the GBA ----
API int web_gba(int speed_, int fps_) { speed = speed_; fps = fps_; return gba_init(); }
API int web_waiting(void) { return made - acked; } // at most 2 packets may wait
API void web_send(int bytes) { struct Pkt *p = &pkt[made & 7]; memcpy(p->w, packet.w, bytes); memcpy(p->shown, packet.shown, sizeof p->shown); p->n = bytes / 4; made++; }
API int16_t *web_sound_in(void) { return sndIn; } // up to 8192 samples at 18157 Hz
API void web_sound(int n) { gba_sound(sndIn, n); }
API int16_t *web_sound_out(void) { return sndOut; } // 48 kHz
API uint8_t *web_screen(void) { return screen; } // 240x160 RGBA
API int web_step(unsigned buttons, double nudge) { // one 59.7275th of a second; returns how many samples it played
    for (int i = 0; i < speed; i++) { gba_refresh(buttons); for (; seen != acked; seen++) if (seen + 1 == acked) wrong += !gba_matches(seen); }
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) ((uint32_t *)screen)[y * W + x] = px[y * 256 + x] | 0xFF000000u;
    return gba_take(sndOut, 8192, nudge); }
API unsigned web_shown(void) { return acked; }
API unsigned web_keys(void) { return keys; } // buttons as the GBA reports them
API int web_wrong(void) { return wrong; }    // pictures that did not come out exactly as the encoder meant
