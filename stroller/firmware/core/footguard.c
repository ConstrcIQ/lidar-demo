#include "footguard.h"

#include <math.h>
#include <string.h>

#define PI_F 3.14159265f

/* ---- helpers ------------------------------------------------------------ */

static float sq(float v) { return v * v; }
static float dist2(fg_vec a, fg_vec b) { return sq(a.x - b.x) + sq(a.y - b.y); }
static float len(fg_vec v) { return sqrtf(sq(v.x) + sq(v.y)); }

float fg_outline_distance(const fg_config *c, fg_vec p)
{
    float dx = fabsf(p.x) - c->half_width;
    float dy = p.y > c->y_rear ? p.y - c->y_rear : c->y_front - p.y;
    if (dx < 0.0f) dx = 0.0f;
    if (dy < 0.0f) dy = 0.0f;
    return sqrtf(dx * dx + dy * dy);
}

void fg_default_config(fg_config *c)
{
    memset(c, 0, sizeof *c);
    c->half_width = 0.31f;
    c->y_front = -0.46f;
    c->y_rear = 0.48f;
    c->max_range = 7.0f;
    c->beam_pitch = 0.72f * PI_F / 180.0f;

    c->accel = 4.0f;
    c->body_move = 0.15f;
    c->foot_still = 0.065f;
    c->min_step = 0.15f;

    c->steps_walk = 2;
    c->steps_run = 1;
    c->run_speed = 2.0f;
    c->min_speed = 0.20f;
    c->miss_distance = 0.45f;
    c->arrive_time = 1.4f;
    c->near_distance = 0.8f;
    c->touch_distance = 0.35f;
    c->collide_time = 0.9f;
    c->aim_spread = 0.7f;
    c->snow_on = 1.0f;
    c->blocked_max = 30;

    c->still_speed = 0.06f;
    c->turning_speed = 0.40f;
    c->creep_distance = 0.06f;
    c->slip_distance = 0.20f;
    c->buzz_speed = 2.5f;
    c->too_fast = 3.0f;
    c->far_too_fast = 5.0f;
    c->grip_on_ms = 250;
    c->button_lock_ms = 60;
    c->button_free_ms = 500;
    c->override_ms = 10000;
    c->idle_free_ms = 1500;
    c->start_ms = 500;
    c->alone_ms = 15000;
    c->idle_ms = 60000;
    c->grip_off_ms = 300;
    c->settle_ms = 500;
    c->scan_timeout_ms = 350;
    c->stop_ms = 3000;
    c->pace_ms = 200;
    c->brake_timeout_ms = 700;
    c->pedal_ms = 100;
    c->key_gone_ms = 1000;
    c->key_lost_ms = 3000;
    c->mute_ms = 1500;
}

void fg_init(fg_t *g, const fg_config *cfg)
{
    memset(g, 0, sizeof *g);
    g->cfg = *cfg;
    g->next_id = 1;
    g->out.state = FG_SETTLE;
}

/* ---- background --------------------------------------------------------- */
/*
 * While parked, walls, poles and benches return the same range on the same
 * bearing. Each bearing remembers two such ranges (two, because a beam on an
 * edge flips between near and far). Without this, the moving shadow that a
 * passer-by casts on a wall cuts it into leg-sized pieces that seem to walk.
 */
#define BG_KNOWN  20            /* score at which a range counts as background */
#define BG_MAX    60

static int bg_bin(float angle)
{
    int b = (int)floorf(angle * ((float)FG_BG_BINS / (2.0f * PI_F)));
    b %= FG_BG_BINS;
    return b < 0 ? b + FG_BG_BINS : b;
}

static bool bg_match(const fg_bg_slot *s, float range)
{
    float r = (float)s->mm * 0.001f;
    return s->mm != 0 && fabsf(r - range) < 0.06f + 0.012f * range;
}

static bool bg_known(const fg_t *g, int bin, float range)
{
    for (int d = -1; d <= 1; d++) {
        const fg_bg_slot *s = g->bg[(bin + d + FG_BG_BINS) % FG_BG_BINS];
        for (int k = 0; k < 2; k++)
            if (s[k].score >= BG_KNOWN && bg_match(&s[k], range)) return true;
    }
    return false;
}

static void bg_learn(fg_t *g, int bin, float range, bool first)
{
    fg_bg_slot *s = g->bg[bin];
    for (int k = 0; k < 2; k++) {
        if (bg_match(&s[k], range)) {
            if (s[k].score < BG_MAX) s[k].score++;
            s[k].mm = (uint16_t)(((uint32_t)s[k].mm * 7u + (uint32_t)(range * 1000.0f)) / 8u);
            return;
        }
    }
    fg_bg_slot *w = s[0].score <= s[1].score ? &s[0] : &s[1];
    if (w->score > 1) { w->score--; return; }
    w->mm = (uint16_t)(range * 1000.0f);
    w->score = first ? BG_KNOWN : 1;
}

/* Somebody who has walked here and now stands still must not fade into the
 * background, or their next step starts from nothing. */
static bool near_person(const fg_t *g, fg_vec p)
{
    for (int k = 0; k < FG_MAX_TRACKS; k++)
        if (g->track[k].live && g->track[k].steps >= 2 && dist2(g->track[k].pos, p) < sq(0.45f))
            return true;
    return false;
}

/* ---- clustering --------------------------------------------------------- */

typedef struct {
    fg_vec c;          /* estimated centre of the leg                         */
    float  width;
    int    n;
    int8_t owner;
} cluster;

typedef struct { fg_vec first, last, sum; float a0, a1, r; int n; } run;

static void close_run(const fg_t *g, const run *u, cluster *out, int *count)
{
    if (u->n == 0 || *count >= FG_MAX_CLUSTERS) return;
    float inv = 1.0f / (float)u->n;
    fg_vec m = { u->sum.x * inv, u->sum.y * inv };
    float r = len(m);
    cluster *c = &out[(*count)++];
    c->n = u->n;
    c->width = sqrtf(dist2(u->first, u->last)) + r * g->cfg.beam_pitch;
    /* The LiDAR sees the near face; the centre is about a shin radius behind.*/
    float k = r > 0.1f ? 1.0f + 0.04f / r : 1.0f;
    c->c.x = m.x * k;
    c->c.y = m.y * k;
    c->owner = -1;
}

/* ---- weather ------------------------------------------------------------ */

static bool alike(fg_point a, fg_point b)
{
    return a.range > 0.03f && b.range > 0.03f && fabsf(a.range - b.range) < 0.06f + 0.025f * a.range;
}

/* A snowflake fills one beam, seldom two. A leg fills several. */
static bool lone_echo(const fg_point *pts, int n, int i)
{
    return !alike(pts[i], pts[(i + 1) % n]) && !alike(pts[i], pts[(i + n - 1) % n]);
}

static bool snowing(const fg_t *g) { return g->snow > g->cfg.snow_on; }

/* Snow close by can fill two beams. Further out a leg is hardly wider than two
 * beams itself, and flakes there are too faint to echo. */
static bool substantial(const fg_t *g, const cluster *c)
{
    return !snowing(g) || c->n >= (dist2(c->c, (fg_vec){ 0.0f, 0.0f }) > sq(2.5f) ? 2 : 3);
}

/* The LiDAR always sees the stroller's own four frame legs. If they are gone,
 * or much of the window echoes at once, it is covered and must not be trusted. */
static void check_window(fg_t *g, const fg_point *pts, int n)
{
    int blocked = 0;
    unsigned legs = 0;
    for (int i = 0; i < n; i++) {
        float r = pts[i].range;
        if (!(r > 0.0f)) continue;
        if (r < 0.10f) { blocked++; continue; }
        fg_vec p = { r * cosf(pts[i].angle), r * sinf(pts[i].angle) };
        if (fg_outline_distance(&g->cfg, p) < 0.03f) legs |= 1u << ((p.x > 0.0f ? 1u : 0u) + (p.y > 0.0f ? 2u : 0u));
    }
    int seen = (int)((legs & 1u) + ((legs >> 1) & 1u) + ((legs >> 2) & 1u) + ((legs >> 3) & 1u));
    if (seen >= 3 && blocked <= g->cfg.blocked_max) g->blind_scans = 0;
    else if (g->blind_scans < 10) g->blind_scans++;
}

static bool blind(const fg_t *g) { return g->blind_scans >= 10; }

/*
 * Does the world go by? Once a second every bearing is compared with a second
 * ago. The wheel sensors say the same more precisely, but if both are dead they
 * say that a stroller at walking pace stands still. Echoes within a metre are
 * left out: snow, the frame and the parent's own feet.
 */
static void watch_world(fg_t *g, const fg_point *pts, int n, uint32_t now)
{
    if (g->world_ms != 0 && now - g->world_ms < 1000u) return;
    int seen = 0, moved = 0;
    bool recent = g->world_ms != 0 && now - g->world_ms < 2000u;
    static uint16_t next[FG_BG_BINS];                    /* off the MCU stack */
    memset(next, 0, sizeof next);
    for (int i = 0; i < n; i++) {
        float r = pts[i].range;
        if (r < 1.0f || r > g->cfg.max_range) continue;
        int bin = bg_bin(pts[i].angle);
        float was = (float)g->world[bin] * 0.001f;
        if (recent && was > 0.0f) {
            seen++;
            if (fabsf(was - r) > 0.10f + 0.02f * r) moved++;
        }
        next[bin] = (uint16_t)(r * 1000.0f);
    }
    memcpy(g->world, next, sizeof next);
    g->world_ms = now;
    if (seen < 40 || moved * 100 < 35 * seen) g->world_moving = 0;
    else if (g->world_moving < 100) g->world_moving++;
}

static int find_clusters(fg_t *g, const fg_point *pts, int n, cluster *out)
{
    const fg_config *cfg = &g->cfg;
    int count = 0;
    run u = { .n = 0 };
    bool first_scan = g->scans == 0;
    int flakes = 0;
    bool snow = snowing(g);

    for (int i = 0; i < n; i++) {
        float r = pts[i].range;
        if (!(r > 0.03f) || r > cfg->max_range) continue;
        fg_vec p = { r * cosf(pts[i].angle), r * sinf(pts[i].angle) };
        if (fg_outline_distance(cfg, p) < 0.03f) continue;      /* own wheels */
        int bin = bg_bin(pts[i].angle);
        bool known = bg_known(g, bin, r);
        if (known || !near_person(g, p)) bg_learn(g, bin, r, first_scan);
        if (known) continue;
        if (lone_echo(pts, n, i) && r < 3.5f) {
            flakes++;
            if (snow) continue;
        }

        if (u.n > 0) {
            float da = fabsf(pts[i].angle - u.a1);
            if (da > PI_F) da = 2.0f * PI_F - da;
            if (da > 2.6f * cfg->beam_pitch ||
                dist2(p, u.last) > sq(0.06f + 0.025f * r)) {
                close_run(g, &u, out, &count);
                u.n = 0;
            }
        }
        if (u.n == 0) {
            u.first = p;
            u.a0 = pts[i].angle;
            u.sum.x = u.sum.y = 0.0f;
        }
        u.last = p;
        u.a1 = pts[i].angle;
        u.sum.x += p.x;
        u.sum.y += p.y;
        u.n++;
    }
    close_run(g, &u, out, &count);
    float share = 1.0f / (float)(g->scans + 1u);        /* quick at first      */
    g->snow += (share > 0.1f ? share : 0.1f) * ((float)flakes - g->snow);
    return count;
}

/* ---- tracking ----------------------------------------------------------- */

#define LEG_MAX   0.26f         /* one leg in loose trousers                  */
#define BODY_MAX  0.70f         /* two merged legs, long skirt                */

/* How far from the body's centre a foot may be and still belong to it. A
 * runner's feet land a metre apart, and a new track's speed is still unknown;
 * too tight a gate splits one runner into tracks that each stick to one foot. */
static float gate(const fg_track *t)
{
    float g = 0.48f + 1.2f * sqrtf(t->p00) + 0.10f * len(t->vel);
    return g < 1.1f ? g : 1.1f;
}

static void track_predict(fg_track *t, float dt, float accel)
{
    float qa = accel * accel;
    float dt2 = dt * dt;
    t->pos.x += t->vel.x * dt;
    t->pos.y += t->vel.y * dt;
    t->p00 += 2.0f * dt * t->p01 + dt2 * t->p11 + 0.25f * dt2 * dt2 * qa;
    t->p01 += dt * t->p11 + 0.5f * dt2 * dt * qa;
    t->p11 += dt2 * qa;
}

static void track_correct(fg_track *t, fg_vec z, float r_var)
{
    float s = t->p00 + r_var;
    float k0 = t->p00 / s, k1 = t->p01 / s;
    float ex = z.x - t->pos.x, ey = z.y - t->pos.y;
    t->pos.x += k0 * ex;  t->pos.y += k0 * ey;
    t->vel.x += k1 * ex;  t->vel.y += k1 * ey;
    float p00 = t->p00, p01 = t->p01;
    t->p00 = (1.0f - k0) * p00;
    t->p01 = (1.0f - k0) * p01;
    t->p11 -= k1 * p01;
}

static bool leg_was_at(const fg_track *t, int ago, fg_vec p, float tol)
{
    for (int j = 0; j < t->leg_count[ago]; j++)
        if (dist2(t->legs[ago][j], p) < sq(tol)) return true;
    return false;
}

/*
 * A footstep is a foot that stands still while its owner keeps moving. Balls,
 * carts, bicycles and other strollers move as one piece and never do that.
 */
static void find_footsteps(fg_t *g, fg_track *t, const float *widths,
                           float dt, uint32_t now)
{
    const fg_config *cfg = &g->cfg;
    float v = len(t->vel);
    if (v < cfg->min_speed) {
        /* Stopped for a second: ask for a fresh step before trusting them. */
        if (++t->idle_scans == 10 && t->closing_steps > 1) t->closing_steps = 1;
        return;
    }
    t->idle_scans = 0;
    if (t->age < 3) return;
    int need = (int)ceilf(cfg->body_move / (v * dt));
    if (need < 1) need = 1;
    if (need > FG_HISTORY - 1) return;

    for (int i = 0; i < t->leg_count[0]; i++) {
        if (widths[i] > LEG_MAX) continue;
        fg_vec p = t->legs[0][i];
        int gaps = 0;
        for (int k = 1; k <= need; k++)
            if (!leg_was_at(t, k, p, cfg->foot_still)) gaps++;
        if (gaps > (need >= 3 ? 1 : 0)) continue;
        if (!leg_was_at(t, need, p, cfg->foot_still)) continue;

        bool seen = false;
        for (int k = 0; k < t->foot_n; k++)
            if (now - t->foot_ms[k] < 3000u && dist2(t->foot[k], p) < sq(cfg->min_step)) {
                t->foot_ms[k] = now;
                seen = true;
            }
        if (seen) continue;

        if (t->foot_n == FG_FOOT_RING) {
            memmove(&t->foot[0], &t->foot[1], sizeof t->foot[0] * (FG_FOOT_RING - 1));
            memmove(&t->foot_ms[0], &t->foot_ms[1], sizeof t->foot_ms[0] * (FG_FOOT_RING - 1));
            t->foot_n--;
        }
        t->foot[t->foot_n] = p;
        t->foot_ms[t->foot_n++] = now;

        float d = fg_outline_distance(cfg, p);
        if (t->steps > 0) {
            if (d < t->last_foot_dist - 0.08f) t->closing_steps++;
            else if (d > t->last_foot_dist + 0.08f) t->closing_steps = 0;
        } else {
            t->closing_steps = 1;
        }
        t->last_foot_dist = d;
        t->steps++;
    }
}

/* Where will this track pass the stroller, and when does it arrive? */
static void project_path(const fg_config *cfg, fg_track *t)
{
    t->dist = fg_outline_distance(cfg, t->pos);
    t->miss = t->dist;
    t->arrive = t->dist <= cfg->miss_distance ? 0.0f : 99.0f;
    for (int i = 1; i <= 30; i++) {
        float s = 0.1f * (float)i;
        fg_vec p = { t->pos.x + t->vel.x * s, t->pos.y + t->vel.y * s };
        float d = fg_outline_distance(cfg, p);
        if (d < t->miss) t->miss = d;
        if (d <= cfg->miss_distance && t->arrive > s) t->arrive = s;
    }
}

static fg_reason judge(const fg_config *cfg, fg_track *t)
{
    float v = len(t->vel);
    float gone = sqrtf(dist2(t->pos, t->origin));
    /* Dust and sun specks line up now and then, but are rarely there for most
     * of the scans in a row. People are. */
    if (t->presence < 0.6f || t->age < 4 || v < cfg->min_speed || t->miss >= t->dist - 0.02f)
        return FG_NONE;                                 /* not getting nearer */

    /* A track a few scans old barely knows its own direction. Wait until the
     * spread of where it might arrive is small enough to mean something. */
    if (sqrtf(t->p00 + t->p11 * sq(t->arrive)) > cfg->aim_spread) return FG_NONE;

    int need = v >= cfg->run_speed ? cfg->steps_run : cfg->steps_walk;
    bool soon = t->arrive <= cfg->arrive_time || t->dist <= cfg->near_distance;
    if (gone > 0.30f && t->closing_steps >= need && t->miss <= cfg->miss_distance && soon)
        return FG_FOOTSTEPS;

    if (gone > 0.50f && t->hits >= 5 && t->miss < 0.30f && t->arrive <= cfg->collide_time)
        return FG_COLLISION;
    return FG_NONE;
}

/* Two tracks on one body: keep the better one. Two people arm in arm also
 * become one here, which is fine, since either of them would be a reason. */
static void merge_tracks(fg_t *g)
{
    for (int a = 0; a < FG_MAX_TRACKS; a++) {
        for (int b = a + 1; b < FG_MAX_TRACKS && g->track[a].live; b++) {
            fg_track *p = &g->track[a], *q = &g->track[b];
            if (!q->live || dist2(p->pos, q->pos) > sq(0.5f)) continue;
            bool keep_p = p->hits >= q->hits;
            (keep_p ? q : p)->live = false;
        }
    }
}

static fg_reason update_tracks(fg_t *g, cluster *c, int n, float dt, uint32_t now)
{
    fg_config *cfg = &g->cfg;
    fg_reason alarm = FG_NONE;

    for (int k = 0; k < FG_MAX_TRACKS; k++)
        if (g->track[k].live) track_predict(&g->track[k], dt, cfg->accel);

    for (int i = 0; i < n; i++) {                       /* nearest track wins */
        if (c[i].width > BODY_MAX) continue;
        float best = 1.0f;                              /* fraction of gate   */
        for (int k = 0; k < FG_MAX_TRACKS; k++) {
            if (!g->track[k].live) continue;
            float d = sqrtf(dist2(c[i].c, g->track[k].pos)) / gate(&g->track[k]);
            if (d < best) { best = d; c[i].owner = (int8_t)k; }
        }
    }

    for (int k = 0; k < FG_MAX_TRACKS; k++) {
        fg_track *t = &g->track[k];
        if (!t->live) continue;
        memmove(&t->legs[1], &t->legs[0], sizeof t->legs[0] * (FG_HISTORY - 1));
        memmove(&t->leg_count[1], &t->leg_count[0], FG_HISTORY - 1);
        t->leg_count[0] = 0;
        t->age++;

        float widths[FG_MAX_LEGS];
        fg_vec sum = { 0.0f, 0.0f };
        int m = 0;
        bool solid = false;             /* more than flakes could be          */
        for (int i = 0; i < n && m < FG_MAX_LEGS; i++) {
            if (c[i].owner != k) continue;
            solid = solid || substantial(g, &c[i]);
            widths[m] = c[i].width;
            t->legs[0][m++] = c[i].c;
            sum.x += c[i].c.x;
            sum.y += c[i].c.y;
        }
        t->leg_count[0] = (uint8_t)m;
        if (m > 0) {
            fg_vec z = { sum.x / (float)m, sum.y / (float)m };
            track_correct(t, z, m >= 2 ? sq(0.10f) : sq(0.20f));
            t->hits++;
            t->misses = 0;
            if (solid) t->presence += 0.2f * (1.0f - t->presence);
            else t->presence *= 0.9f;
            find_footsteps(g, t, widths, dt, now);
        } else {
            t->presence *= 0.8f;
            if (++t->misses > 8) {              /* 0.8 s, e.g. behind a pole  */
                t->live = false;
                continue;
            }
        }
        project_path(cfg, t);
        fg_reason r = judge(cfg, t);
        t->threat_scans = r == FG_NONE ? 0 : (uint8_t)(t->threat_scans + 1);
        t->threat = t->threat_scans >= 2;
        if (t->threat && (alarm == FG_NONE || r == FG_FOOTSTEPS)) alarm = r;
    }

    merge_tracks(g);

    for (int i = 0; i < n; i++) {                       /* start new tracks   */
        if (c[i].owner >= 0 || c[i].width > BODY_MAX) continue;
        fg_vec z = c[i].c;
        int m = 1;
        bool solid = substantial(g, &c[i]);
        for (int j = i + 1; j < n; j++) {               /* its other leg      */
            if (c[j].owner >= 0 || c[j].width > LEG_MAX) continue;
            /* A lone beam is usually dust. Two of them half a metre apart are
             * the edges of somebody walking in the shadow of a frame leg. */
            bool lone = c[i].n < 2 || c[j].n < 2;
            if (dist2(c[i].c, c[j].c) > sq(lone ? 0.5f : 0.9f)) continue;
            z.x = 0.5f * (z.x + c[j].c.x);
            z.y = 0.5f * (z.y + c[j].c.y);
            c[j].owner = 127;
            solid = solid || substantial(g, &c[j]);
            m = 2;
            break;
        }
        if (snowing(g) ? !solid : m == 1 && c[i].n < 2) continue;
        for (int k = 0; k < FG_MAX_TRACKS; k++) {
            fg_track *t = &g->track[k];
            if (t->live) continue;
            memset(t, 0, sizeof *t);
            t->live = true;
            t->id = g->next_id++;
            t->pos = t->origin = z;
            t->p00 = m == 2 ? sq(0.10f) : sq(0.20f);
            t->p11 = sq(3.0f);      /* a runner, for all it knows */
            t->hits = 1;
            t->presence = 0.4f;
            t->dist = t->miss = fg_outline_distance(cfg, z);
            t->arrive = 99.0f;
            break;
        }
    }
    return alarm;
}

/* Backstop that needs no track: something is within touching distance. It
 * only arms once the parent has stepped away, or every stop would lock. */
static bool touching(fg_t *g, const cluster *c, int n)
{
    float nearest = 99.0f;
    for (int i = 0; i < n; i++) {
        if (c[i].n < (snowing(g) ? 4 : 2)) continue;
        float d = fg_outline_distance(&g->cfg, c[i].c);
        if (d < nearest) nearest = d;
    }
    if (nearest > 0.8f) {
        if (g->clear_scans < 10) g->clear_scans++;
        if (g->clear_scans == 10) g->touch_armed = true;
    } else {
        g->clear_scans = 0;
    }
    if (nearest < g->cfg.touch_distance) {
        if (g->touch_scans < 10) g->touch_scans++;
    } else if (g->touch_scans > 0) {
        g->touch_scans--;
    }
    return g->touch_armed && g->touch_scans >= 3;
}

static void forget_scene(fg_t *g)
{
    memset(g->bg, 0, sizeof g->bg);
    memset(g->track, 0, sizeof g->track);
    g->scans = 0;
    g->touch_scans = g->clear_scans = 0;
    g->touch_armed = false;
    g->alarm = FG_NONE;
}

void fg_scan(fg_t *g, const fg_point *pts, int n, uint32_t now)
{
    static cluster c[FG_MAX_CLUSTERS];                   /* off the MCU stack */
    float dt = (float)(now - g->scan_ms) * 0.001f;
    if (g->scans == 0 || dt > 0.5f) dt = 0.1f;
    if (dt < 0.02f) return;
    g->scan_ms = now;
    check_window(g, pts, n);
    watch_world(g, pts, n, now);

    if (g->out.state == FG_DRIVE) return;     /* rolling: no fixed background,
                                                 and the feet are the parent's*/
    int m = find_clusters(g, pts, n, c);
    g->alarm = update_tracks(g, c, m, dt, now);
    if (touching(g, c, m) && g->alarm == FG_NONE) g->alarm = FG_TOUCH;
    if (g->scans < 0xffffu) g->scans++;
}

/* ---- lock policy -------------------------------------------------------- */

static void enter(fg_t *g, fg_state s, uint32_t now)
{
    g->out.state = s;
    g->state_ms = now;
}

static void start_lock(fg_t *g, fg_reason why, float travel, uint32_t now)
{
    if (!g->out.lock) {
        g->let_go = g->freed = false;
        g->lock_ms = now;
    }
    g->from = travel;
    g->out.lock = true;
    g->out.reason = why;
    g->out.buzzer = false;
    g->retries = 0;
    g->button_used = true;
    g->stood = false;
    g->world_moving = 0;
    enter(g, FG_LOCKING, now);
}

fg_outputs fg_tick(fg_t *g, const fg_inputs *in, uint32_t now)
{
    const fg_config *cfg = &g->cfg;
    if (!g->ticked) {
        g->ticked = true;
        g->state_ms = g->grip_ms = g->still_ms = g->button_ms = g->boot_ms = g->key_ms = g->pace_at_ms = g->pulled_ms = g->heard_ms = now;
        g->scan_ms = now;
        g->grip_raw = in->grip;
        g->button_raw = g->button_used = in->button;
        g->from = g->travel = g->pace_from = in->wheel_travel;
        g->least_from = in->wheel_least;
    }
    g->tick_ms = now;
    if (in->grip != g->grip_raw) {
        g->grip_raw = in->grip;
        g->grip_ms = now;
        if (!in->grip && g->out.state == FG_DRIVE) g->from = in->wheel_travel;
                               /* rolling counts from here, not from grip_off_ms
                                  later */
    }
    if (in->button != g->button_raw) { g->button_raw = in->button; g->button_ms = now; }
    if (!in->button) g->button_used = false;
    if (in->key_near) g->key_ms = now;
    if (in->wheel_speed > cfg->still_speed || in->wheel_travel > g->travel) {
        g->still_ms = now;
        g->wheels_dead = false;
        if (g->out.lock) g->world_moving = 0;                 /* not sliding  */
    }
    g->travel = in->wheel_travel;
    if (g->out.lock || in->brakes_on < 2) g->pulled_ms = now;
    if (!g->out.lock && in->brakes_on == 0) g->freed = true;
    if (in->brakes_on + in->brakes_off > 0) g->heard_ms = now;
    if (now - g->pace_at_ms >= cfg->pace_ms) {
        g->pace = (in->wheel_travel - g->pace_from) * 1000.0f / (float)(now - g->pace_at_ms);
        g->pace_from = in->wheel_travel;
        g->least = (in->wheel_least - g->least_from) * 1000.0f / (float)(now - g->pace_at_ms);
        g->least_from = in->wheel_least;
        g->pace_at_ms = now;
    }
    if (g->out.state == FG_DRIVE && now - g->still_ms > 5000u && g->world_moving >= 5) g->wheels_dead = true;

    /* The first half second only looks. Then it knows whether a hand is there,
     * whether it rolls, and whether the brakes were on when the power went. If
     * they say so while the wheels turn fast, it is a broken sensor. */
    if (!g->booted) {
        if (now - g->boot_ms >= cfg->start_ms) {
            g->booted = true;
            if (in->brakes_off < 2 && in->wheel_speed <= cfg->turning_speed)
                start_lock(g, FG_RESTART, in->wheel_travel, now);
            else if (in->grip)            /* the key needs seconds to report in,
                                             so a hand that is there counts   */
                enter(g, FG_DRIVE, now);
        }
        fg_outputs quiet = g->out;
        quiet.hold = !g->booted;
        return quiet;
    }

    uint32_t held = now - g->grip_ms, stood = now - g->still_ms;
    uint32_t pressed = in->button && !g->button_used ? now - g->button_ms : 0u;
    bool still = stood >= cfg->settle_ms;
    bool gripped = in->grip && held >= cfg->grip_on_ms;
    if (!in->grip && held >= cfg->grip_off_ms) {
        g->let_go = true;
        g->grip_stuck = false;
    }
    bool park = pressed > 0u && pressed >= cfg->button_lock_ms;

    /* Unlocked, a paired hand is enough to drive. Locked, it takes a hand and
     * a long press: a touch on the grip while the parent happens to sit next
     * to it must not set the stroller rolling. A grip that has felt a hand
     * ever since it locked may be wet or iced, and then letting go would not
     * brake it. So it wants to see the grip empty once. */
    bool locked = g->out.lock;
    bool proper = in->key_near && g->let_go;
    bool forcing = locked && gripped && !proper && pressed >= 1000u;
    /* If it locked itself in their hands, the press that they meant to lock it
     * with must not be what sets it free. */
    uint32_t press = g->out.reason == FG_IDLE ? cfg->idle_free_ms : cfg->button_free_ms;
    /* On the reserve it stays locked: seconds later nothing could brake it
     * again. Going on without power takes the release key on the pram. */
    bool set_free = locked ? gripped && !in->on_reserve && pressed >= (proper ? press : cfg->override_ms)
                           : gripped && in->key_near;
    bool cut_off = now - g->heard_ms >= cfg->mute_ms;     /* the cable to the brakes */
    if (g->out.state != FG_DRIVE && set_free) {
        g->button_used = g->button_used || locked;
        g->grip_stuck = locked && !g->let_go;
        g->forced = locked && !in->key_near;
        g->out.lock = false;
        g->out.reason = FG_NONE;
        g->out.buzzer = false;
        g->still_ms = now;
        enter(g, FG_DRIVE, now);
        return g->out;
    }

    /* The pedal pulls the brakes on past the motor. The motor must not take
     * them off again, so from here on it counts as locked. Both brakes have to
     * say so, or a broken switch would stop a stroller that is being pushed. The
     * same goes for a motor that was told to let go and can't. */
    if (!g->out.lock && now - g->pulled_ms >= (g->freed ? cfg->pedal_ms : 3u * cfg->brake_timeout_ms))
        start_lock(g, FG_PEDAL, in->wheel_travel, now);

    if (in->key_near) g->forced = false;

    switch (g->out.state) {
    case FG_DRIVE: {
        uint32_t keyless = now - g->key_ms;
        /* Losing the key or the LiDAR changes nothing while a hand holds on. */
        if (!in->grip && held >= cfg->grip_off_ms) {
            forget_scene(g);
            g->scan_ms = now;
            enter(g, FG_SETTLE, now);
        }
        g->out.buzzer = g->wheels_dead || in->wheel_silent || g->grip_stuck || in->on_reserve || cut_off ||
                        g->pace > cfg->buzz_speed ||
                        (keyless >= cfg->key_lost_ms && !g->forced && g->pace > cfg->still_speed);
        if (park) start_lock(g, FG_BUTTON, in->wheel_travel, now);
        /* A parent who jogs across a road must not run into the handle. But if
         * their key stays behind, it is rolling away with a grip that still
         * feels a hand: a muff, ice, a broken strip. Both wheels must say so,
         * or one bad sensor would stop it at walking pace. */
        else if ((in->wheel_silent ? g->pace : g->least) > (keyless >= cfg->key_gone_ms ? cfg->too_fast : cfg->far_too_fast))
            start_lock(g, FG_FAST, in->wheel_travel, now);
        /* A wet or broken grip sensor feels a hand for ever, so do not stand
         * unlocked for long on its word alone. */
        else if (g->world_moving > 0) break;
        else if (stood >= cfg->idle_ms)
            start_lock(g, FG_IDLE, in->wheel_travel, now);
        else if (stood >= cfg->alone_ms && keyless >= cfg->alone_ms)
            start_lock(g, FG_TAMPER, in->wheel_travel, now);
        break;
    }

    case FG_SETTLE:
    case FG_WATCH: {
        fg_reason why = FG_NONE;
        if (park) why = FG_BUTTON;
        else if (in->remote_lock) why = FG_REMOTE;
        else if (g->alarm != FG_NONE) why = g->alarm;
        else if (gripped && !in->key_near) why = FG_TAMPER;
        else if (g->out.state == FG_WATCH && in->wheel_travel > g->from) why = FG_MOVED;
        else if (in->wheel_travel - g->from > cfg->creep_distance) why = FG_MOVED;
        else if (now - g->scan_ms > cfg->scan_timeout_ms || blind(g) || g->wheels_dead || in->wheel_silent || cut_off) why = FG_SENSOR;
        else if (in->battery_low || in->on_reserve) why = FG_BATTERY;

        g->out.buzzer = false;
        if (why != FG_NONE) {
            start_lock(g, why, in->wheel_travel, now);
        } else if (g->out.state == FG_SETTLE && still) {
            g->from = in->wheel_travel;
            enter(g, FG_WATCH, now);
        }
        break;
    }

    case FG_LOCKING:
        if (in->brakes_on == 2) {
            enter(g, FG_LOCKED, now);
        } else if (now - g->state_ms >= cfg->brake_timeout_ms) {
            if (++g->retries >= 3) enter(g, FG_FAULT, now);
            else g->state_ms = now;
        }
        break;

    case FG_LOCKED:                       /* never lets go by itself: on a
                                             slope that would send it rolling */
        if (still) {                      /* a child rocking it is not a roll */
            g->from = in->wheel_travel;
            g->stood = true;
        }
        if (in->brakes_on < 2)
            start_lock(g, g->out.reason, in->wheel_travel, now);
        else if (g->stood ? in->wheel_travel - g->from > cfg->slip_distance : now - g->state_ms > cfg->stop_ms)
            enter(g, FG_FAULT, now);      /* worn, wet or iced shoes          */
        break;

    case FG_FAULT:
        if (still && in->brakes_on == 2) {
            g->from = in->wheel_travel;
            g->stood = true;
            enter(g, FG_LOCKED, now);
        }
        break;
    }
    fg_outputs out = g->out;
    out.hold = !out.lock && g->freed && in->brakes_on > 0;
    /* The wheels are held and stand still, yet the street goes by: ice. */
    bool sliding = out.lock && g->stood && g->world_moving >= 3;
    bool braking = out.lock && !g->stood && in->wheel_speed > cfg->still_speed;
    out.buzzer = out.buzzer || forcing || sliding || braking || out.state == FG_FAULT;
    out.stopped = out.lock && g->stood && in->brakes_on == 2 && !sliding;
    bool stuck = g->grip_stuck || (out.lock && !g->let_go && now - g->lock_ms >= cfg->idle_ms);
    out.attention = blind(g) || g->wheels_dead || in->wheel_silent || stuck || now - g->scan_ms > cfg->scan_timeout_ms || in->battery_low || in->on_reserve || cut_off || sliding ||
                    (!out.lock && now - g->state_ms >= cfg->brake_timeout_ms && in->brakes_off < 2);
    return out;
}
