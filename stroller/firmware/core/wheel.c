#include "wheel.h"

void fg_wheel_pulse(fg_wheel *w, uint32_t now)
{
    w->gap_ms = w->count ? now - w->last_ms : UINT32_MAX;
    w->last_ms = now;
    w->count++;
}

/* The first pulse after a stop says that the wheel moved, not how fast. */
float fg_wheel_speed(const fg_wheel *w, uint32_t now)
{
    if (w->count == 0) return 0.0f;
    uint32_t gap = now - w->last_ms;                /* no pulse for a while?  */
    if (gap < w->gap_ms) gap = w->gap_ms;
    return gap ? FG_WHEEL_PITCH * 1000.0f / (float)gap : 0.0f;
}

float fg_wheel_travel(const fg_wheel *w)
{
    return (float)w->count * FG_WHEEL_PITCH;
}

static bool silent(fg_wheel *w, uint32_t other)
{
    if (w->count != w->seen) { w->seen = w->count; w->other = other; }
    return other - w->other > FG_WHEEL_SILENT;
}

bool fg_wheel_silent(fg_wheel *a, fg_wheel *b)
{
    bool first = silent(a, b->count);
    return silent(b, a->count) || first;
}
