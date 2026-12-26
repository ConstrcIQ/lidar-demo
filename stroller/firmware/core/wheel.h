/* Speed and distance from the sensor on a rear wheel. It gives one pulse for
 * every slot of the ring on the hub that goes by, whichever way the wheel turns. */
#ifndef FG_WHEEL_H
#define FG_WHEEL_H

#include <stdbool.h>
#include <stdint.h>

#define FG_WHEEL_PITCH 0.02723f        /* m per pulse: 312 mm wheel, 36 pulses */

#define FG_WHEEL_SILENT 110            /* 3 m: more than any turn on the spot  */

typedef struct {
    uint32_t count, last_ms, gap_ms;
    uint32_t seen, other;              /* both counts at this one's last pulse */
} fg_wheel;

void  fg_wheel_pulse(fg_wheel *w, uint32_t now_ms);
float fg_wheel_speed(const fg_wheel *w, uint32_t now_ms);
float fg_wheel_travel(const fg_wheel *w);

/* One wheel has rolled 3 m and the other gave no pulse: its sensor is dead.
 * Call it before every fg_tick. */
bool  fg_wheel_silent(fg_wheel *a, fg_wheel *b);

#endif
