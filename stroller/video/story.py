"""The film's script. One continuous simulated event, decided by the real
firmware; the shots below only choose where to look and how fast time runs.

Writes story.json: for each film frame the pose of everybody, the raw scan, what
the firmware tracked, and the lock. Nothing in the film is animated by hand
except the cameras and the arms.
"""
import json
import math
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sim"))
from gait import Path, Walker, smooth                         # noqa: E402
from guard import REASONS, STATES, Guard                      # noqa: E402
from lidar import Lidar, box_walls                            # noqa: E402

FPS = 24
HANDLE = (0.68, 1.020)          # y and z of the push bar
CAM_TIME = 0.15                 # from the command to the brake shoes pressing
GRIP = 0.12 + 0.015             # what braked wheels give on trodden snow, in g
RING = math.pi * 0.312 / 36     # m of roll from one slot of the wheel's ring to the next

# What stands around the stroller: seen by the LiDAR and built by the renderer.
BENCH = (-3.35, 0.9)            # its long side runs along y
LAMP = (4.7, -3.9)
TREES = [(-3.6, -3.4), (-4.4, 3.3)]
SPRUCE = (3.9, 3.6)             # the Christmas tree, in a tub
SQUARE = (-10.5, -9.0, 11.0, 9.5)   # the house fronts round it: x, y, x, y
SNOW = 0.012                    # flakes a beam meets per metre: steady snow


def scenery():
    x0, y0, x1, y1 = SQUARE
    walls = [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]
    for s in (-0.65, 0.65):
        walls += box_walls(BENCH[0], BENCH[1] + s, 0.20, 0.03)
    posts = [(*LAMP, 0.05, 0.05, 0.0)] + [(x, y, 0.13, 0.13, 0.0) for x, y in TREES] + [(*SPRUCE, 0.34, 0.34, 0.0)]
    return walls, posts


# ---- cast -------------------------------------------------------------------

passer = Walker(Path([(-6.5, 2.75), (6.5, 2.35)], 1.35, delay=6.0), height=1.70, shin_r=0.075, phase=0.2)
stranger = Walker(Path([(2.3, 7.4), (0.05, 1.21), (2.6, 3.4), (5.5, 6.5)], 1.25,
                       pauses={1: 5.0}, delay=16.0), height=1.80, shin_r=0.078, phase=0.6)
PARENT_STOP = 2
PARENT_HALT = 3                 # stops walking here, and lets go a moment before
parent = Walker(Path([(-2.6, 6.2), (0.0, 2.5), (0.0, 1.17), (0.0, -1.9), (0.0, -2.8)], 1.15,
                     pauses={PARENT_STOP: 1.6, PARENT_HALT: 3.4}, delay=33.0), height=1.70, shin_r=0.072, phase=0.1)
CAST = {"passer": passer, "stranger": stranger, "parent": parent}


def stop_times(w, i):
    """When a walker reaches and leaves waypoint i."""
    s = sum(seg[1] for seg in w.path.seg[:i])
    hit = [t for t, q in w.path.keys if abs(q - s) < 1e-6]
    return min(hit), max(hit)


S_IN, S_OUT = stop_times(stranger, 1)
P_IN, P_OUT = stop_times(parent, PARENT_STOP)
PARENT_S = sum(seg[1] for seg in parent.path.seg[:PARENT_STOP])
LET_GO = stop_times(parent, PARENT_HALT)[0] - 0.45
ALONE = {}                      # how far it has rolled at each tick after that


def rolled(t):
    """How far the stroller has rolled, towards -y. The parent pushes it until
    LET_GO. After that it rolls by itself, until the firmware brakes it."""
    if t <= P_IN:
        return 0.0
    if t <= LET_GO or not ALONE:
        return max(0.0, parent.path.s(min(t, LET_GO)) - PARENT_S)
    k = min(t * 50, max(ALONE))
    a = max(math.floor(k), min(ALONE))
    b = min(a + 1, max(ALONE))
    return ALONE[a] + (ALONE[b] - ALONE[a]) * min(max(k - a, 0.0), 1.0)


def grip_amount(name, t):
    """0..1: how far the hands have come up onto the handle."""
    if name == "stranger":
        a, b = S_IN + 0.5, S_OUT - 0.9
    elif name == "parent":
        a, b = P_IN - 0.1, LET_GO + 0.58
    else:
        return 0.0
    up = min(1.0, max(0.0, (t - a) / 0.6))
    down = min(1.0, max(0.0, (b - t) / 0.6))
    return smooth(min(up, down))


# ---- poses ------------------------------------------------------------------

def heading(w, t):
    """Turn over about a step instead of on the spot."""
    s = w.path.s(t)
    hs = [w.path.at(min(max(s + d, 0), w.path.length))[2] for d in np.linspace(-0.35, 0.35, 9)]
    return math.atan2(np.mean(np.sin(hs)), np.mean(np.cos(hs)))


def hip_height(w, t):
    """As high as standing, but never higher than the stretched legs reach."""
    def at(q):
        z = 0.525 * w.h
        for side in (0, 1):
            p, az, _ = w.foot(q, side)
            dx, L = p - w.path.s(q), (w.thigh + w.shank + 0.01) * 1.012
            z = min(z, az + math.sqrt(max(L * L - dx * dx, 0.04)))
        return z
    return sum(at(t + d) for d in (-0.08, -0.04, 0, 0.04, 0.08)) / 5


def pose(name, w, t):
    k = w.h / 1.72
    x, y, _ = w.body(t)
    h = heading(w, t)
    c, s = math.cos(h), math.sin(h)

    def at(f, l, z):
        return [x + f * c - l * s, y + f * s + l * c, z]
    v = (w.path.s(t + 0.04) - w.path.s(t - 0.04)) / 0.08
    go = min(1.0, v / 0.8)
    out = dict(at=[x, y], heading=h, legs=[])
    bob = 0.0
    fwd = []
    for side in (0, 1):
        p, az, planted = w.foot(t, side)
        fwd.append(p - w.path.s(t))
    hz = hip_height(w, t)
    for side in (0, 1):
        p, az, planted = w.foot(t, side)
        f = fwd[side]
        base = w.ankle_z
        pitch = math.atan2(az - base, 0.155 * w.h)
        if not planted:
            u = max(0.0, min(1.0, (f / w.step + w.duty) / (2 * w.duty)))
            pitch = pitch * (1 - u) - 0.30 * smooth(u) * go
        lat = (0.055 + w.width / 4) * k * (1 if side == 0 else -1)
        hip = [0.0, lat * 1.35, hz]
        ank = [f, lat, az]
        dx, dz = ank[0] - hip[0], ank[2] - hip[2]
        L1, L2 = w.thigh, w.shank + 0.01
        d = min(math.hypot(dx, dz), (L1 + L2) * 0.9995)
        a = math.acos((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d))
        b = math.atan2(dz, dx) + a
        knee = [L1 * math.cos(b), lat * 1.15, hip[2] + L1 * math.sin(b)]
        out["legs"].append(dict(hip=at(*hip), knee=at(*knee), ankle=at(*ank), pitch=pitch))
        bob = hip[2]
    g = grip_amount(name, t)
    lean = 0.05 * go + 0.10 * g
    sh_z = bob + 0.29 * w.h
    sh_f = math.sin(lean) * 0.30 * w.h
    twist = 0.10 * go * (fwd[1] - fwd[0]) / max(w.step, 0.3)
    out.update(pelvis=at(0, 0, bob + 0.01), chest=at(sh_f * 0.72, 0, bob + 0.215 * w.h),
               neck=at(sh_f, 0, sh_z + 0.015), head=at(sh_f + 0.025, 0, bob + 0.405 * w.h),
               lean=lean, twist=twist, arms=[])
    U, F = 0.172 * w.h, 0.157 * w.h
    for side in (0, 1):
        sg = 1 if side == 0 else -1
        swing = -fwd[side] / max(w.step, 0.3) * 0.42 * go
        shoulder = at(sh_f + sg * twist * 0.18, sg * 0.106 * w.h, sh_z)
        a1 = swing + lean * 0.3
        a2 = a1 + 0.22 + max(0.0, swing) * 0.7
        elbow = at(sh_f + U * math.sin(a1), sg * 0.120 * w.h, sh_z - U * math.cos(a1))
        hand = at(sh_f + U * math.sin(a1) + F * math.sin(a2), sg * 0.116 * w.h,
                  sh_z - U * math.cos(a1) - F * math.cos(a2))
        if g > 0:
            grab = [0.135 * (1 if -sg * s > 0 else -1), HANDLE[0] - rolled(t) + 0.012, HANDLE[1] + 0.022]
            hand = [hand[i] + (grab[i] - hand[i]) * g for i in range(3)]
            sv, hv = np.array(shoulder), np.array(hand)
            r = hv - sv                                # reach, then bend the elbow
            d = float(np.linalg.norm(r))
            if d > (U + F) * 0.995:
                r *= (U + F) * 0.995 / d
                d = (U + F) * 0.995
                hv = sv + r
                hand = hv.tolist()
            aa = (U * U + d * d - F * F) / (2 * d)
            hh = math.sqrt(max(U * U - aa * aa, 0))
            e = r / d
            down = np.array([0.25 * sg * -s, 0.25 * sg * c, -1.0])
            down -= e * float(down @ e)
            down /= np.linalg.norm(down)
            bent = sv + e * aa + down * hh
            elbow = [elbow[i] + (bent[i] - elbow[i]) * g for i in range(3)]
        out["arms"].append(dict(shoulder=shoulder, elbow=elbow, hand=hand, grip=g))
    return out


# ---- the event --------------------------------------------------------------

class Seen:
    """Somebody as the LiDAR sees them from a stroller that has rolled on."""

    def __init__(self, who, by):
        self.who, self.by = who, by

    def slices(self, t):
        return [(x, y + self.by, *rest) for x, y, *rest in self.who.slices(t)]


def run_event(end=46.0):
    rng = np.random.default_rng(11)
    lidar, g = Lidar(rng, snow=SNOW, weather=np.random.default_rng(12)), Guard()
    walls, posts = scenery()
    rows, cmd, scan, since = [], None, [], None
    clear = [w for w in CAST.values()]
    for i in range(-150, int(end * 50)):
        t = i * 0.02
        ms = (i + 200) * 20
        if i % 5 == 0:
            by = rolled(t)
            a, r = lidar.scan(t, [Seen(w, by) for w in clear], [(p, q + by, u, w + by) for p, q, u, w in walls],
                              [(x, y + by, *rest) for x, y, *rest in posts])
            g.scan(a, r, ms)
            ok = (r > 0.03) & (r < 7)
            scan = [[round(float(q * math.cos(b)), 3), round(float(q * math.sin(b)), 3)]
                    for b, q in zip(a[ok], r[ok])]
        on = cmd is not None and t - cmd >= CAM_TIME
        if t > LET_GO:                                         # nobody holds it now
            if not ALONE:
                ALONE[i - 1], speed = rolled(LET_GO), 1.15
            speed = max(0.0, speed - 9.81 * (GRIP if on else 0.015) * 0.02)
            ALONE[i] = ALONE[i - 1] + speed * 0.02
            v = speed
        else:
            v = (rolled(t + 0.02) - rolled(t - 0.02)) / 0.04
        s_grip, p_grip = grip_amount("stranger", t) > 0.97, grip_amount("parent", t) > 0.97
        since = since if p_grip and since is not None else t if p_grip else None
        press = since is not None and 0.2 <= t - since < 0.9    # a thumb on the lock button
        o = g.tick(ms, grip=s_grip or p_grip, key_near=t > P_IN - 3, button=press,
                   brakes_on=2 * on, brakes_off=2 * (not on), wheel_speed=v,
                   wheel_travel=math.floor(rolled(t) / RING) * RING)
        if o.lock and cmd is None:
            cmd = t
        if not o.lock:
            cmd = None
        best = min(g.tracks, key=lambda q: q.dist, default=None)
        rows.append(dict(t=t, state=STATES[o.state], reason=REASONS[o.reason], lock=bool(o.lock),
                         stopped=bool(o.stopped), buzzer=bool(o.buzzer), cmd=cmd, scan=scan,
                         tracks=[dict(id=q.id, pos=[q.pos.x, q.pos.y], vel=[q.vel.x, q.vel.y],
                                      steps=q.steps, closing=q.closing_steps, dist=q.dist, threat=bool(q.threat),
                                      feet=[[q.foot[j].x, q.foot[j].y] for j in range(q.foot_n)])
                                 for q in g.tracks if q.hits >= 3],
                         nearest=None if best is None else best.id))
    return rows


ROWS = run_event()
LOCK_T = next(r["t"] for r in ROWS if r["lock"])
FREE_T = next(r["t"] for r in ROWS if r["t"] > LOCK_T and not r["lock"])
BRAKE_T = next(r["t"] for r in ROWS if r["t"] > LET_GO and r["lock"])
HALT_T = next(r["t"] for r in ROWS if r["t"] > BRAKE_T and r["stopped"])

# ---- shots: (name, seconds of film, event time at start, event seconds per film second)

SHOTS = [
    ("title", 4.5, 0.6, 1.0),
    ("scan", 5.5, 1.5, 1.0),
    ("pass", 5.5, 8.4, 1.0),
    ("approach", 6.0, LOCK_T - 3.9, 1.0),
    ("brake", 4.0, LOCK_T - 0.08, 0.08),
    ("held", 4.0, S_IN + 0.25, 1.0),
    ("release", 5.0, P_IN - 1.0, 1.0),
    ("letgo", 6.0, LET_GO - 1.5, 1.0),
]


def row_at(t):
    return ROWS[min(max(int(round(t * 50)) + 150, 0), len(ROWS) - 1)]


def main():
    frames = []
    for name, secs, t0, rate in SHOTS:
        for k in range(round(secs * FPS)):
            t = t0 + k / FPS * rate
            r = row_at(t)
            people = {n: pose(n, w, t) for n, w in CAST.items()
                      if w.path.t0 - 0.2 < t < w.path.t_end and max(map(abs, w.body(t)[:2])) < 7.5}
            brake = 0.0
            if r["cmd"] is not None:
                brake = smooth(min(1.0, max(0.0, (t - r["cmd"]) / CAM_TIME)))
            elif FREE_T <= t < FREE_T + CAM_TIME:
                brake = 1 - smooth((t - FREE_T) / CAM_TIME)
            frames.append(dict(shot=name, k=k, n=round(secs * FPS), t=t, people=people, brake=brake, rolled=rolled(t),
                               **{q: r[q] for q in ("state", "reason", "stopped", "buzzer", "scan", "tracks", "nearest")}))
    json.dump(dict(fps=FPS, frames=frames, lock_t=LOCK_T, free_t=FREE_T,
                   stopped_in=rolled(HALT_T) - rolled(LET_GO),
                   scenery=dict(bench=BENCH, lamp=LAMP, trees=TREES, spruce=SPRUCE, square=SQUARE)), open(sys.argv[1], "w"))
    print(f"{len(frames)} frames, {len(frames)/FPS:.1f} s; stranger stops {S_IN:.2f}, lock at {LOCK_T:.2f} "
          f"({row_at(LOCK_T)['reason']}), parent stops {P_IN:.2f}, free at {FREE_T:.2f}, rolls {P_OUT:.2f}")
    print(f"lets go at {LET_GO:.2f} doing {(rolled(LET_GO) - rolled(LET_GO - .1)) / .1:.2f} m/s, brakes {BRAKE_T:.2f} "
          f"({row_at(BRAKE_T)['reason']}), stands {HALT_T:.2f} after {rolled(HALT_T) - rolled(LET_GO):.2f} m")
    last = None
    for r in ROWS:
        if r["state"] != last:
            last = r["state"]
            print(f"  {r['t']:6.2f}  {r['state']} {r['reason']}")


if __name__ == "__main__":
    main()
