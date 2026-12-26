#include "stl19p.h"

#include <string.h>

uint8_t stl19p_crc(const uint8_t *d, int n)              /* CRC-8, poly 0x4D  */
{
    uint8_t c = 0;
    while (n--) {
        c ^= *d++;
        for (int b = 0; b < 8; b++) c = (uint8_t)(c & 0x80 ? (c << 1) ^ 0x4D : c << 1);
    }
    return c;
}

static uint16_t u16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }

int stl19p_feed(stl19p_t *p, uint8_t byte, fg_point *out, int max)
{
    if (p->len == 0 && byte != 0x54) return 0;
    if (p->len == 1 && byte != 0x2C) { p->len = byte == 0x54; return 0; }
    p->buf[p->len++] = byte;
    if (p->len < STL_PACKET) return 0;
    p->len = 0;
    if (stl19p_crc(p->buf, STL_PACKET - 1) != p->buf[STL_PACKET - 1]) {
        p->bad_crc++;
        return 0;
    }

    float start = (float)u16(p->buf + 4) * 0.01f;
    float span = (float)u16(p->buf + 42) * 0.01f - start;
    if (span < 0.0f) span += 360.0f;
    int done = 0;
    for (int i = 0; i < 12; i++) {
        float deg = start + span * (float)i / 11.0f;
        if (deg >= 360.0f) deg -= 360.0f;
        if (deg < p->prev_deg - 180.0f && p->n > 0) {   /* passed zero: done  */
            done = p->n < max ? p->n : max;
            memcpy(out, p->pts, sizeof *out * (unsigned)done);
            p->n = 0;
        }
        p->prev_deg = deg;
        if (p->n < STL_MAX_POINTS) {
            /* The sensor turns clockwise and has its zero mark at the front
             * (-y). footguard counts counter-clockwise from +x. */
            float a = (270.0f - deg) * 0.017453293f;
            p->pts[p->n].angle = a < 0.0f ? a + 6.2831853f : a;
            p->pts[p->n++].range = (float)u16(p->buf + 6 + 3 * i) * 0.001f;
        }
    }
    return done;
}
