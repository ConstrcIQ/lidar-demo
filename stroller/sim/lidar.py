"""Simulated STL-19P: 10 rev/s, 5000 points/s, mounted under the seat."""
import math

import numpy as np

SCAN_HZ = 10.0
BEAMS = 500
PITCH = 2 * math.pi / BEAMS

# The four frame legs, the only parts of the stroller that cross the scan plane,
# read off the CAD model at 270 mm: x, y, facing width, depth. Each is a blade
# turned edge-on to the LiDAR at the origin. Metres.
FRAME_LEGS = [(-0.220, -0.365, 0.0140, 0.044), (0.220, -0.365, 0.0140, 0.044),
              (-0.190, 0.272, 0.0143, 0.040), (0.190, 0.272, 0.0143, 0.040)]


def box_walls(x, y, hx, hy, a=0.0):
    c, s = math.cos(a), math.sin(a)
    p = [(x + u * hx * c - v * hy * s, y + u * hx * s + v * hy * c)
         for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return [(*p[i], *p[(i + 1) % 4]) for i in range(4)]


OWN_WALLS = [w for x, y, edge, depth in FRAME_LEGS
             for w in box_walls(x, y, depth / 2, edge / 2, math.atan2(y, x))]


SHELTER = 0.45               # m from the LiDAR: the deck keeps falling snow off
FLAKE_SEEN = 1.5             # m over which a snowflake's echo fades by e


class Lidar:
    """`snow` is how many flakes a beam meets per metre close to the sensor. In
    0.04 every sixteenth beam or so ends at a flake. `slush` lists the bearings
    (centre, half width) where muck on the window gives an echo at once."""

    def __init__(self, rng, sigma=0.012, dropout=0.02, ghost=0.001,
                 max_range=12.0, own_walls=OWN_WALLS, snow=0.0, slush=(), weather=None):
        self.snow, self.slush, self.weather = snow, slush, weather
        self.rng, self.sigma, self.dropout, self.ghost = rng, sigma, dropout, ghost
        self.max_range = max_range
        self.own = np.array(own_walls, float).reshape(-1, 4)

    def cast(self, ang, ellipses, walls, jitter=0.0):
        """Distance to the nearest surface along each bearing."""
        c, s = np.cos(ang + jitter), np.sin(ang + jitter)
        best = np.full(len(ang), np.inf)
        if len(ellipses):
            e = np.asarray(ellipses, float)
            ch, sh = np.cos(e[:, 4]), np.sin(e[:, 4])
            ox = (-e[:, 0] * ch - e[:, 1] * sh) / e[:, 2]
            oy = (e[:, 0] * sh - e[:, 1] * ch) / e[:, 3]
            dx = (np.outer(c, ch) + np.outer(s, sh)) / e[:, 2]
            dy = (-np.outer(c, sh) + np.outer(s, ch)) / e[:, 3]
            A = dx * dx + dy * dy
            B = dx * ox + dy * oy
            C = ox * ox + oy * oy - 1
            D = B * B - A * C
            with np.errstate(invalid="ignore"):
                r = (-B - np.sqrt(D)) / A
            r[~(D > 0) | ~(r > 0)] = np.inf
            best = np.minimum(best, r.min(axis=1))
        w = np.vstack([self.own, np.asarray(walls, float).reshape(-1, 4)]) if len(walls) else self.own
        if len(w):
            x1, y1 = w[:, 0], w[:, 1]
            ex, ey = w[:, 2] - x1, w[:, 3] - y1
            det = np.outer(c, ey) - np.outer(s, ex)
            with np.errstate(divide="ignore", invalid="ignore"):
                r = (x1 * ey - y1 * ex) / det
                u = (x1 * s[:, None] - y1 * c[:, None]) / det
            r[~((u >= 0) & (u <= 1) & (r > 0))] = np.inf
            best = np.minimum(best, r.min(axis=1))
        return best

    def scan(self, t_end, actors, walls, posts=(), rock=None):
        """One revolution ending at t_end. The head turns while people move, so
        it is cast in ten slices. `rock(t)` is the yaw of a wriggling child."""
        rng, T = self.rng, 1 / SCAN_HZ
        ang = (270 - np.arange(BEAMS) * 360 / BEAMS) % 360 * math.pi / 180
        out = np.empty(BEAMS)
        n = 10
        for k, idx in enumerate(np.array_split(np.arange(BEAMS), n)):
            t = t_end - T + T * (k + 0.5) / n
            shapes = list(posts)
            for a in actors:
                shapes += a.slices(t)
            j = (rock(t) if rock else 0.0) + rng.normal(0, 0.0012, len(idx))
            out[idx] = self.cast(ang[idx], shapes, walls, j)
        out += rng.normal(0, self.sigma, BEAMS) * (1 + 0.1 * np.minimum(out, 12))
        out[(out > self.max_range) | (rng.random(BEAMS) < self.dropout)] = 0
        g = rng.random(BEAMS) < self.ghost          # sun, rain, dust
        out[g] = rng.uniform(0.3, 6, g.sum())
        out[~np.isfinite(out)] = 0
        if self.snow:
            self.add_snow(out)
        for at, half in self.slush:
            q = np.abs((ang - at + math.pi) % (2 * math.pi) - math.pi) < half
            out[q] = self.weather.uniform(0.03, 0.06, q.sum())
        return ang, out

    def add_snow(self, out):
        """Flakes hide what is behind them. None is hit twice: in the tenth of a
        second between two turns it falls further than the beam is thick."""
        w = self.weather
        hit = w.random(BEAMS) < 1 - math.exp(-self.snow * FLAKE_SEEN)
        r = SHELTER + w.exponential(FLAKE_SEEN, BEAMS)
        both = np.roll(hit, 1) & (w.random(BEAMS) < 0.2)       # a big flake fills two beams
        r[both] = np.roll(r, 1)[both] + w.normal(0, 0.01, both.sum())
        hit = (hit | both) & ((out == 0) | (r < out))
        out[hit] = r[hit]
