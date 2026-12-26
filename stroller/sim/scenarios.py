"""Randomised situations around a parked stroller, and the harness that plays
them through the firmware.

`must`  True: the wheels have to lock before the person can reach the stroller.
        False: they must stay free. None: reported, not judged.
"""
import math

import numpy as np

from gait import Dog, Path, Roller, Walker
from guard import Guard, REASONS
from lidar import Lidar, box_walls

REACH = 0.50          # m from the stroller's outline to a person who can grab it
PIN_DELAY = 0.15      # s from command to pins home, measured on no hardware yet
PARK = 2.0            # s parked before anything happens


def polar(r, a):
    return r * math.cos(a), r * math.sin(a)


def person(rng, path, **kw):
    a = dict(height=rng.uniform(1.50, 1.95), shin_r=rng.uniform(0.045, 0.085),
             step_width=rng.uniform(0.06, 0.16), phase=rng.uniform(0, 2),
             step_scale=rng.uniform(0.88, 1.12), asym=rng.normal(0, 0.03))
    a.update(kw)
    return Walker(path, **a)


def aim(rng):
    return rng.uniform(-0.25, 0.25), rng.uniform(-0.40, 0.45)


def approach(rng, v, r=6.5, **kw):
    a = rng.uniform(0, 2 * math.pi)
    path = Path([polar(r, a), aim(rng)], v, delay=PARK + rng.uniform(0, 0.5))
    return [person(rng, path, **kw)]


def passing(rng, gap, v, r=6.5):
    """A straight walk whose body line stays `gap` metres clear of the outline."""
    a = rng.uniform(0, 2 * math.pi)
    d, n = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    corner = max(sx * 0.30 * n[0] + y * n[1] for sx in (-1, 1) for y in (-0.46, 0.48))
    o = corner + gap
    return person(rng, Path([(o * n[0] - r * d[0], o * n[1] - r * d[1]),
                             (o * n[0] + r * d[0], o * n[1] + r * d[1])], v,
                            delay=PARK + rng.uniform(0, 1.0)))


def clutter(rng, clear=None):
    """Walls, poles and benches, none of them standing on somebody's path."""
    walls, posts = [], []
    for _ in range(rng.integers(0, 3)):
        a, r = rng.uniform(0, 2 * math.pi), rng.uniform(2.5, 8)
        x, y = polar(r, a)
        t = a + math.pi / 2 + rng.normal(0, 0.3)
        L = rng.uniform(1, 5)
        walls.append((x - L * math.cos(t), y - L * math.sin(t), x + L * math.cos(t), y + L * math.sin(t)))
    for _ in range(rng.integers(0, 6)):
        x, y = polar(rng.uniform(1.0, 6), rng.uniform(0, 2 * math.pi))
        q = rng.uniform(0.02, 0.15)
        posts.append((x, y, q, q, 0.0))
    if rng.random() < 0.4:                                     # park bench
        x, y = polar(rng.uniform(1.2, 3), rng.uniform(0, 2 * math.pi))
        a = rng.uniform(0, math.pi)
        for s in (-0.7, 0.7):
            walls += box_walls(x + s * math.cos(a), y + s * math.sin(a), 0.03, 0.2, a)
    if clear:
        line = np.array([clear.body(t)[:2] for t in np.arange(0, 14, 0.15)])

        def free(px, py, m):
            return np.min(np.hypot(line[:, 0] - px, line[:, 1] - py)) > m
        posts = [p for p in posts if free(p[0], p[1], 0.45)]
        walls = [w for w in walls if all(
            free(w[0] + (w[2] - w[0]) * u, w[1] + (w[3] - w[1]) * u, 0.45) for u in np.linspace(0, 1, 25))]
    return walls, posts


# ---- the situations ---------------------------------------------------------

def walk_up(r):
    return approach(r, r.uniform(0.8, 1.8)), True


def slow_walk_up(r):
    return approach(r, r.uniform(0.35, 0.8), r=4.5), True


def run_up(r):
    return approach(r, r.uniform(2.2, 3.8), r=8.5), True


def child_walks_up(r):
    return approach(r, r.uniform(0.6, 1.5), height=r.uniform(0.85, 1.3),
                    shin_r=r.uniform(0.032, 0.05), step_width=0.09), True


def long_skirt_walks_up(r):
    return approach(r, r.uniform(0.7, 1.5), skirt=(r.uniform(0.17, 0.26), r.uniform(0.17, 0.24))), True


def waits_then_comes(r):
    a = r.uniform(0, 2 * math.pi)
    b = a + r.uniform(-1.0, 1.0)
    path = Path([polar(6, a), polar(r.uniform(2.0, 3.2), b), aim(r)], r.uniform(0.8, 1.5),
                pauses={1: r.uniform(3, 7)}, delay=PARK)
    return [person(r, path)], True


def one_of_a_crowd_comes(r):
    return approach(r, r.uniform(0.8, 1.6)) + [passing(r, r.uniform(1.2, 3), r.uniform(0.9, 1.6))
                                               for _ in range(2)], True


def walks_past(r):
    return [passing(r, r.uniform(1.0, 3.0), r.uniform(0.8, 1.8))], False


def runs_past(r):
    return [passing(r, r.uniform(1.0, 3.0), r.uniform(2.2, 3.6), r=8.5)], False


def crowd_walks_past(r):
    return [passing(r, r.uniform(1.0, 3.5), r.uniform(0.8, 1.7)) for _ in range(4)], False


def stands_about(r):
    """Shuffles between spots, never nearer than about 1.2 m to the outline."""
    a, pts = r.uniform(0, 2 * math.pi), []
    for _ in range(6):
        pts.append(polar(r.uniform(2.0, 3.5), a + r.uniform(-0.25, 0.25)))
    return [person(r, Path(pts, r.uniform(0.4, 0.8), pauses={i: r.uniform(0.5, 2.5) for i in range(1, 5)},
                           delay=PARK))], False


def parent_steps_away(r):
    a = math.pi / 2 + r.uniform(-0.5, 0.5)
    return [person(r, Path([(r.uniform(-0.1, 0.1), 0.80), polar(r.uniform(3, 6), a)],
                           r.uniform(0.7, 1.4), delay=1.0))], False


def nobody_there(r):
    return [], False


def brushes_past(r):
    return [passing(r, r.uniform(0.45, 1.0), r.uniform(0.8, 1.6))], None


def dog_trots_up(r):
    a = r.uniform(0, 2 * math.pi)
    return [Dog(Path([polar(6, a), aim(r)], r.uniform(0.8, 2.0), delay=PARK), r.uniform(0.35, 0.65))], None


def ball_rolls_up(r):
    a = r.uniform(0, 2 * math.pi)
    return [Roller(Path([polar(6, a), aim(r)], r.uniform(0.8, 2.5), delay=PARK), [(0, 0, 0.09, 0.09)])], None


def cart_rolls_up(r):
    a, w, l = r.uniform(0, 2 * math.pi), r.uniform(0.18, 0.3), r.uniform(0.25, 0.45)
    q = 0.03
    return [Roller(Path([polar(6, a), aim(r)], r.uniform(0.6, 1.4), delay=PARK),
                   [(s * l, t * w, q, q) for s in (-1, 1) for t in (-1, 1)])], None


SCENARIOS = [walk_up, slow_walk_up, run_up, child_walks_up, long_skirt_walks_up, waits_then_comes,
             one_of_a_crowd_comes, walks_past, runs_past, crowd_walks_past, stands_about,
             parent_steps_away, nobody_there, brushes_past, dog_trots_up, ball_rolls_up, cart_rolls_up]
BY_NAME = {f.__name__: f for f in SCENARIOS}


def winterise(r, actors, posts, walls):
    """Boots and snow trousers, shorter steps that slip, and heaps of cleared snow."""
    for a in actors:
        if isinstance(a, Walker):
            a.shin_r *= r.uniform(1.1, 1.5)
            a.width *= r.uniform(1.1, 1.5)
            a.step *= r.uniform(0.78, 1.0)
            a.slip = r.uniform(0, 0.03)
    line = np.array([a.body(t)[:2] for a in actors for t in np.arange(0, 14, 0.15)]).reshape(-1, 2)
    for _ in range(r.integers(0, 4)):
        x, y = polar(r.uniform(1.6, 6), r.uniform(0, 2 * math.pi))
        a, b = r.uniform(0.2, 0.9), r.uniform(0.2, 0.5)
        if not len(line) or np.min(np.hypot(line[:, 0] - x, line[:, 1] - y)) > max(a, b) + 0.35:
            posts.append((x, y, a, b, r.uniform(0, math.pi)))
    slush = [(r.uniform(0, 2 * math.pi), math.radians(r.uniform(1, 5))) for _ in range(r.integers(0, 3))]
    return dict(snow=r.choice([0.0, 0.004, 0.012, 0.04]), slush=slush, weather=r)


def play(name, seed, record=None, own_walls=None, winter=False, **cfg):
    """One situation. Returns what happened, at 50 Hz policy / 10 Hz scans."""
    rng = np.random.default_rng([seed, SCENARIOS.index(BY_NAME[name])])
    actors, must = BY_NAME[name](rng)
    walls, posts = clutter(rng, actors[0] if actors else None)
    kw = {} if own_walls is None else dict(own_walls=own_walls)
    if winter:
        kw.update(winterise(np.random.default_rng([seed, 77, SCENARIOS.index(BY_NAME[name])]), actors, posts, walls))
    lidar = Lidar(rng, sigma=rng.uniform(0.008, 0.02), dropout=rng.uniform(0.005, 0.05),
                  ghost=rng.choice([0, 0.001, 0.004]), **kw)
    amp, f = (rng.uniform(0, 0.009), rng.uniform(0.8, 2.5)) if rng.random() < 0.5 else (0, 1)

    def rock(t):
        return amp * math.sin(2 * math.pi * f * t)
    g = Guard(**cfg)
    end = max((a.path.t_end for a in actors), default=30.0) + 0.5
    lock_t = pins_t = reach_t = None
    reason, pins_dist = "", None
    t = 0.0
    for i in range(int(end * 50)):
        t = i * 0.02
        ms = int(round(t * 1000))
        if i % 5 == 0 and i:
            a, r = lidar.scan(t, actors, walls, posts, rock)
            g.scan(a, r, ms)
        moved = pins_t is not None and t >= pins_t
        o = g.tick(ms, pins_in=2 * moved, pins_out=2 * (not moved))
        if record is not None:
            record(t, g, o, actors)
        d = min((g.distance(*a.body(t)[:2]) for a in actors), default=99.0)
        if o.lock and lock_t is None:
            lock_t, pins_t, reason = t, t + PIN_DELAY, REASONS[o.reason]
        if pins_t is not None and pins_dist is None and t >= pins_t:
            pins_dist = d
        if d <= REACH and reach_t is None:
            reach_t = t
        if reach_t is not None and (pins_dist is not None or t > reach_t + 1.0) and record is None:
            break
        if pins_dist is not None and record is None:
            break
    in_time = pins_t is not None and (reach_t is None or pins_t <= reach_t)
    ok = None if must is None else (in_time if must else lock_t is None)
    return dict(name=name, seed=seed, must=must, ok=ok, locked=lock_t is not None, in_time=in_time,
                reason=reason, dist=pins_dist, lock_t=lock_t, seconds=t)
