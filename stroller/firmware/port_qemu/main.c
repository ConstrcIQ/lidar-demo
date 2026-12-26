/*
 * Runs the unchanged firmware core on an emulated Cortex-M4 (QEMU mps2-an386),
 * fed with the raw serial bytes an STL-19P would send, and prints each change
 * of state. It stands in for the real board until there is one: same compiler,
 * same instruction set, same parser, no operating system.
 */
#include <stdint.h>
#include <stdio.h>

#include "footguard.h"
#include "stl19p.h"

extern const unsigned char replay_bytes[];
extern const unsigned int replay_len;

#define SYST_CSR (*(volatile uint32_t *)0xE000E010)
#define SYST_RVR (*(volatile uint32_t *)0xE000E014)
#define SYST_CVR (*(volatile uint32_t *)0xE000E018)
#define SYSTICK_HZ 25000000u
/* QEMU -icount shift=0: one instruction takes 1 ns of its virtual time. */
#define NS_PER_TICK (1000000000u / SYSTICK_HZ)

static const char *const STATE[] = { "DRIVE", "SETTLE", "WATCH", "LOCKING", "LOCKED", "FAULT" };
static const char *const REASON[] = { "-", "footsteps", "collision", "touch", "tamper",
                                      "moved", "sensor", "battery", "remote",
                                      "button", "restart", "idle" };

static fg_t guard;
static stl19p_t parser;
static fg_point scan[STL_MAX_POINTS];

int main(void)
{
    fg_config cfg;
    fg_default_config(&cfg);
    fg_init(&guard, &cfg);
    SYST_RVR = 0xFFFFFF;
    SYST_CVR = 0;
    SYST_CSR = 5;

    uint32_t now = 0, lock_ms = 0, worst = 0, scans = 0;
    uint64_t total = 0;
    int shown = -1;
    fg_inputs in = { .brakes_off = 2 };

    for (unsigned i = 0; i < replay_len; i++) {
        uint32_t t0 = SYST_CVR;
        int n = stl19p_feed(&parser, replay_bytes[i], scan, STL_MAX_POINTS);
        if (n == 0) continue;
        scans++;
        fg_scan(&guard, scan, n, (scans)*100u);
        uint32_t used = ((t0 - SYST_CVR) & 0xFFFFFF) * NS_PER_TICK;
        total += used;
        if (used > worst) worst = used;

        for (int k = 0; k < 5; k++) {
            now = scans * 100u + (uint32_t)k * 20u;
            in.brakes_on = guard.out.lock && lock_ms && now - lock_ms >= 150u ? 2 : 0;
            in.brakes_off = in.brakes_on ? 0 : 2;
            fg_outputs o = fg_tick(&guard, &in, now);
            if (o.lock && !lock_ms) lock_ms = now;
            if ((int)o.state != shown) {
                shown = (int)o.state;
                printf("t=%lu %s %s\n", (unsigned long)now, STATE[o.state], REASON[o.reason]);
            }
        }
    }
    printf("scans=%lu bad_crc=%lu ram=%u instr_mean=%lu instr_worst=%lu\n",
           (unsigned long)scans, (unsigned long)parser.bad_crc,
           (unsigned)(sizeof guard + sizeof parser + sizeof scan),
           (unsigned long)(total / (scans ? scans : 1)), (unsigned long)worst);
    return 0;
}
