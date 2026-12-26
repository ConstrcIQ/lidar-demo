/* Speed and distance from the sensor on a rear wheel. It gives one pulse for
 * every slot of the ring on the hub that goes by, whichever way the wheel turns. */
#ifndef FG_WHEEL_H
#define FG_WHEEL_H

#include <stdint.h>

#define FG_WHEEL_PITCH 0.02723f        /* m per pulse: 312 mm wheel, 36 slots */

typedef struct { uint32_t count, last_ms, gap_ms; } fg_wheel;

void  fg_wheel_pulse(fg_wheel *w, uint32_t now_ms);
float fg_wheel_speed(const fg_wheel *w, uint32_t now_ms);
float fg_wheel_travel(const fg_wheel *w);

#endif
