/* Parser for the LDROBOT LD19 / STL-19P serial stream: 230400 baud, 8N1,
 * 47-byte packets of 12 points, sent unprompted. */
#ifndef STL19P_H
#define STL19P_H

#include "footguard.h"

#define STL_PACKET 47
#define STL_MAX_POINTS 720

typedef struct {
    uint8_t  buf[STL_PACKET];
    int      len;
    fg_point pts[STL_MAX_POINTS];
    int      n;
    float    prev_deg;
    uint32_t bad_crc;
} stl19p_t;

/* Feed one byte. Returns the number of points in a finished revolution,
 * copied to scan_out, or 0 while one is still coming in. */
int stl19p_feed(stl19p_t *p, uint8_t byte, fg_point *scan_out, int max);
uint8_t stl19p_crc(const uint8_t *d, int n);

#endif
