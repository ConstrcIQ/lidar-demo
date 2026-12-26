/*
 * footguard - decides when a parked stroller must lock its wheels because
 * somebody is walking up to it.
 *
 * Input:  one revolution of a 2D LiDAR mounted under the seat (~10 Hz), plus
 *         handle grip, paired key, wheel sensor and lock-pin feedback (50 Hz).
 * Output: a lock command, a state for the light ring, and the reason.
 *
 * Portable C99: no heap, no OS, single precision only. The simulator, the
 * tests and the Cortex-M4 build all compile these same files.
 *
 * Frame (same as the CAD model): origin at the LiDAR, metres.
 *   +x  stroller's side     +y  towards the parent (rear)     front is -y
 * Angles are radians, counter-clockwise from +x.
 */
#ifndef FOOTGUARD_H
#define FOOTGUARD_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define FG_BG_BINS      480   /* background map resolution, 0.75 deg          */
#define FG_MAX_CLUSTERS 48
#define FG_MAX_TRACKS   12
#define FG_MAX_LEGS     4     /* clusters one track may own in one scan       */
#define FG_HISTORY      9     /* scans of leg positions kept per track        */
#define FG_FOOT_RING    6

typedef struct { float angle, range; } fg_point;       /* range 0 = no echo   */
typedef struct { float x, y; } fg_vec;

typedef struct {
    /* Outline of the stroller at floor level. Echoes inside it are its own
     * wheels, and distances are measured to it. */
    float half_width, y_front, y_rear;

    float max_range;          /* ignore echoes beyond this                    */
    float beam_pitch;         /* angle between two beams, rad                 */

    float accel;              /* how hard people speed up or brake, m/s^2      */

    /* Footstep test: the body moved on by body_move, the foot by < foot_still*/
    float body_move, foot_still, min_step;

    /* Threat test */
    int   steps_walk, steps_run;     /* closing footsteps needed              */
    float run_speed;
    float min_speed;
    float miss_distance;             /* path must pass this near the outline  */
    float arrive_time;               /* ...within this many seconds           */
    float near_distance;             /* or already be this near               */
    float touch_distance;            /* backstop: anything this near locks    */
    float collide_time;              /* backstop: anything arriving this soon */

    float aim_spread;                /* act only once aim is known this well  */

    float snow_on;                   /* lone echoes per scan that mean snowfall*/
    int   blocked_max;               /* beams that may end on a dirty window  */

    /* Lock policy */
    float lock_max_speed;            /* never drive the pins in above this    */
    float runaway_max_speed;         /* ...or this, if it is rolling away     */
    float still_speed;
    float creep_distance;            /* rolling this far with no hand on it   */
    float catch_distance;            /* a pin must have found a slot by then  */
    uint32_t grip_on_ms, grip_off_ms, settle_ms;
    uint32_t button_lock_ms;         /* a press this long locks               */
    uint32_t button_free_ms;         /* ...and frees, with grip and key       */
    uint32_t override_ms;            /* ...or with grip alone, buzzer sounding*/
    uint32_t idle_free_ms;           /* ...if it locked itself in their hands */
    uint32_t warn_ms;                /* buzz this long before stopping a steady
                                        roll: it may be a hand nobody felt    */
    uint32_t start_ms;               /* after power-on: watch, move nothing   */
    uint32_t alone_ms;               /* gripped but standing still, no key    */
    uint32_t idle_ms;                /* ...with the key: lock after this long */
    uint32_t scan_timeout_ms, pin_timeout_ms;
} fg_config;

typedef enum {
    FG_DRIVE,      /* a paired hand is on the handle: only the button locks   */
    FG_SETTLE,     /* hands just left, wheels not yet still                   */
    FG_WATCH,      /* parked, unlocked, scanning                              */
    FG_LOCKING,    /* pins commanded in, not yet confirmed                    */
    FG_LOCKED,     /* both pins let go: in a slot, or resting on the disc and
                      dropping into the next slot, at most 39 mm of roll later*/
    FG_FAULT       /* a pin is stuck or found no slot: buzzer, keeps trying   */
} fg_state;

typedef enum {
    FG_NONE,
    FG_FOOTSTEPS,  /* footsteps closing in                                    */
    FG_COLLISION,  /* something without visible footsteps on a hit course     */
    FG_TOUCH,      /* something came within touching distance                 */
    FG_TAMPER,     /* handle gripped without the paired key                   */
    FG_MOVED,      /* parked stroller started rolling                         */
    FG_SENSOR,     /* LiDAR silent, covered or snowed over while parked       */
    FG_BATTERY,    /* lock while there is still charge to do it               */
    FG_REMOTE,     /* lock button in the app                                  */
    FG_BUTTON,     /* lock button on the handle                               */
    FG_RESTART,    /* the pins were already in when the power came on         */
    FG_IDLE        /* stood still for long with a hand on it                  */
} fg_reason;

typedef struct {
    bool  grip;            /* touch sleeve on the handle                      */
    bool  key_near;        /* paired phone or fob within about 2 m            */
    bool  button;          /* lock button on the handle, pressed              */
    bool  remote_lock;
    bool  battery_low;
    uint8_t pins_in;       /* how many of the two are fully in a slot         */
    uint8_t pins_out;      /* how many are at their withdrawn stop            */
    float wheel_speed;     /* m/s, the faster rear wheel, see wheel.h         */
    float wheel_travel;    /* m, running total of that wheel, never goes down */
} fg_inputs;

typedef struct {
    fg_state  state;
    fg_reason reason;
    bool      lock;        /* command to the pin actuators                    */
    bool      hold;        /* just powered on: leave the actuators alone      */
    bool      buzzer;
    bool      seated;      /* a pin is in a slot. Locked without it: blink, and
                              the parent rocks it until the pin drops in      */
    bool      attention;   /* LiDAR blind, battery low or a pin sensor wrong  */
} fg_outputs;

typedef struct {
    bool     live;
    uint16_t id;
    fg_vec   pos, vel, origin;
    float    p00, p01, p11;                 /* covariance, same for x and y   */
    uint16_t age, hits, misses;
    float    presence;                      /* share of recent scans seen in  */
    fg_vec   legs[FG_HISTORY][FG_MAX_LEGS]; /* [0] is the newest scan         */
    uint8_t  leg_count[FG_HISTORY];
    fg_vec   foot[FG_FOOT_RING];
    uint32_t foot_ms[FG_FOOT_RING];
    uint8_t  foot_n;
    uint16_t steps, closing_steps;
    float    last_foot_dist;
    float    dist, miss, arrive;            /* latest threat geometry         */
    uint8_t  threat_scans, idle_scans;
    bool     threat;
} fg_track;

typedef struct { uint16_t mm; uint8_t score; } fg_bg_slot;

typedef struct {
    fg_config  cfg;
    /* perception */
    fg_bg_slot bg[FG_BG_BINS][2];
    fg_track   track[FG_MAX_TRACKS];
    uint16_t   next_id;
    uint32_t   scan_ms;
    uint16_t   scans;
    uint8_t    touch_scans, clear_scans;
    bool       touch_armed;
    float      snow;        /* lone echoes per scan, averaged                  */
    uint8_t    blind_scans;
    uint16_t   world[FG_BG_BINS];  /* ranges a second ago, to feel movement   */
    uint32_t   world_ms;
    uint8_t    world_moving;       /* for how many seconds in a row           */
    bool       wheels_dead;        /* the street goes by, the wheels say no   */
    bool       let_go_rolling;
    fg_reason  alarm;       /* perception verdict of the latest scan          */
    /* policy */
    fg_outputs out;
    fg_reason  pending;     /* wanted a lock while still rolling              */
    float      from;        /* wheel travel when it was let go, or locked      */
    float      slowest;     /* since it was let go                            */
    float      travel;      /* at the last tick                               */
    uint32_t   state_ms, grip_ms, still_ms, tick_ms;
    uint32_t   button_ms, boot_ms, key_ms;
    bool       grip_raw, ticked, booted;
    bool       button_raw, button_used;     /* this press has done its job    */
    uint8_t    retries;
} fg_t;

void       fg_default_config(fg_config *cfg);
void       fg_init(fg_t *g, const fg_config *cfg);
void       fg_scan(fg_t *g, const fg_point *pts, int n, uint32_t now_ms);
fg_outputs fg_tick(fg_t *g, const fg_inputs *in, uint32_t now_ms);

/* Distance from a point to the stroller outline, 0 inside. */
float      fg_outline_distance(const fg_config *cfg, fg_vec p);

#ifdef __cplusplus
}
#endif
#endif
