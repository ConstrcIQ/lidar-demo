/* Speed and distance from the slot sensor on a rear wheel. It gives one pulse
 * for every slot of the lock disc that goes by, whichever way the wheel turns. */
#ifndef FG_WHEEL_H
#define FG_WHEEL_H

#include <stdint.h>

#define FG_WHEEL_PITCH 0.03927f        /* m per pulse: 250 mm wheel, 20 slots */

typedef struct { uint32_t count, last_ms, gap_ms; } fg_wheel;

void  fg_wheel_pulse(fg_wheel *w, uint32_t now_ms);
float fg_wheel_speed(const fg_wheel *w, uint32_t now_ms);
float fg_wheel_travel(const fg_wheel *w);

#endif
