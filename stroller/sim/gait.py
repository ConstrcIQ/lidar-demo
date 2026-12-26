"""Walking people, reduced to what a LiDAR plane 34 cm above the floor sees.

A walker moves along a path. Feet are planted on the floor and stay there while
the body passes over them; that is the signal the firmware looks for. The leg is
solved as a two-link chain, so the same model also drives the figure in the video.
"""
import math

SCAN_Z = 0.34          # above every wheel: see docs/decisions.md, "Sensor height"


def smooth(u):
    """0..1 with zero speed at both ends (minimum-jerk-like swing)."""
    return u - math.sin(2 * math.pi * u) / (2 * math.pi)


class Path:
    """Waypoints [(x, y), ...] walked at one speed, with optional pauses
    {waypoint index: seconds} and a start delay."""

    def __init__(self, points, speed, pauses=None, delay=0.0, ramp=0.5):
        self.pts, self.speed = [tuple(p) for p in points], speed
        self.seg = []
        t, s = delay, 0.0
        pauses = pauses or {}
        self.t0 = delay
        self.keys = [(delay, 0.0)]
        for i in range(len(points) - 1):
            a, b = self.pts[i], self.pts[i + 1]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            self.seg.append((s, L, a, b))
            s += L
            t += L / speed
            self.keys.append((t, s))
            if pauses.get(i + 1):
                t += pauses[i + 1]
                self.keys.append((t, s))
        self.length, self.t_end, self.ramp = s, t, ramp

    def s_raw(self, t):
        k = self.keys
        if t <= k[0][0]:
            return 0.0
        for (t0, s0), (t1, s1) in zip(k, k[1:]):
            if t <= t1:
                return s0 + (s1 - s0) * (t - t0) / max(t1 - t0, 1e-9)
        return self.length

    def s(self, t):
        """Box-filtered, so nobody starts or stops instantly."""
        r, n = self.ramp, 6
        return sum(self.s_raw(t + r * ((i + 0.5) / n - 0.5)) for i in range(n)) / n

    def at(self, s):
        for s0, L, a, b in self.seg:
            if s <= s0 + L or (s0, L, a, b) == self.seg[-1]:
                u = (s - s0) / L if L else 0.0
                return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u,
                        math.atan2(b[1] - a[1], b[0] - a[0]))


class Walker:
    def __init__(self, path, height=1.72, shin_r=0.055, step_width=0.10,
                 phase=0.0, step_scale=1.0, skirt=None, asym=0.0, slip=0.0):
        self.slip = slip                        # how far a planted foot slides on ice
        self.path, self.h, self.shin_r = path, height, shin_r
        self.width, self.phase, self.skirt, self.asym = step_width, phase, skirt, asym
        v = path.speed
        k = height / 1.72
        # Walk ratio: step length / cadence stays near 0.0065 m per step/min.
        self.step = math.sqrt(60 * v * 0.0065) * k ** 0.7 * step_scale
        if v > 2.0:
            self.step = (0.62 + 0.24 * v) * k ** 0.7
        self.duty = 0.36 if v > 2.0 else min(0.72, max(0.58, 0.70 - 0.06 * v))
        self.thigh, self.shank = 0.245 * height, 0.246 * height - 0.01
        self.ankle_z = 0.046 * height
        self.foot_len = 0.152 * height

    def body(self, t):
        return self.path.at(self.path.s(t))

    def foot(self, t, side):
        """side 0 left, 1 right -> progress of the ankle along the path, its
        height, and whether the foot is on the floor."""
        s = self.path.s(t) + self.phase * self.step
        L, D = self.step, self.duty
        off = side * L * (1 + self.asym)
        q = (s - off + D * L) / (2 * L)
        m = math.floor(q)
        u = q - m                               # 0..D stance, D..1 swing
        plant = 2 * m * L + off - self.phase * self.step
        if u < D:
            rise = max(0.0, (u / D - 0.65) / 0.35)
            return plant - self.slip * u / D, self.ankle_z + 0.055 * rise ** 2 * self.h / 1.72, True
        w = (u - D) / (1 - D)
        z = self.ankle_z + self.h / 1.72 * (0.055 * (1 - w) ** 2 + 0.09 * math.sin(math.pi * w) ** 1.5)
        return plant - self.slip * (1 - w) + 2 * L * smooth(w), z, False

    def leg(self, t, side):
        """World-space hip, knee, ankle, and heading of one leg."""
        x, y, h = self.body(t)
        s = self.path.s(t)
        p, az, planted = self.foot(t, side)
        fwd = p - s
        lat = self.width / 2 * (1 if side == 0 else -1)
        hz = 0.52 * self.h - 0.02 * self.h * (fwd / max(self.step, 0.2)) ** 2
        # two-link solution in the walking plane, knee forwards
        dx, dz = fwd, az - hz
        d = min(math.hypot(dx, dz), (self.thigh + self.shank) * 0.999)
        a = math.acos((self.thigh ** 2 + d * d - self.shank ** 2) / (2 * self.thigh * d))
        base = math.atan2(dz, dx) + a
        kx, kz = self.thigh * math.cos(base), hz + self.thigh * math.sin(base)
        c, sn = math.cos(h), math.sin(h)

        def w(f, z):
            return (x + f * c - lat * sn, y + f * sn + lat * c, z)
        return w(0, hz), w(kx, kz), w(fwd, az), h, planted

    def slices(self, t):
        """Ellipses (x, y, semi-axis along heading, across, heading) at SCAN_Z."""
        out = []
        for side in (0, 1):
            hip, k, a, h, _ = self.leg(t, side)
            if k[2] < SCAN_Z:                           # a child: above the knee
                u = (SCAN_Z - k[2]) / max(hip[2] - k[2], 1e-3)
                out.append((k[0] + (hip[0] - k[0]) * u, k[1] + (hip[1] - k[1]) * u,
                            self.shin_r * 1.35, self.shin_r * 1.3, h))
            elif a[2] < SCAN_Z:
                u = (SCAN_Z - a[2]) / max(k[2] - a[2], 1e-3)
                out.append((a[0] + (k[0] - a[0]) * u, a[1] + (k[1] - a[1]) * u,
                            self.shin_r * 1.1, self.shin_r, h))
            else:
                f = 0.25 * self.foot_len
                out.append((a[0] + f * math.cos(h), a[1] + f * math.sin(h),
                            0.42 * self.foot_len, 0.045, h))
        if self.skirt:
            x, y, h = self.body(t)
            out.append((x, y, self.skirt[0], self.skirt[1], h))
        return out


class Roller:
    """Something that moves without steps: ball, cart, bicycle. `shapes` are
    ellipses in its own axes (forward, left, semi-axis fwd, semi-axis left)."""

    def __init__(self, path, shapes):
        self.path, self.shapes = path, shapes

    def body(self, t):
        return self.path.at(self.path.s(t))

    def slices(self, t):
        x, y, h = self.body(t)
        c, s = math.cos(h), math.sin(h)
        return [(x + f * c - l * s, y + f * s + l * c, a, b, h) for f, l, a, b in self.shapes]


class Dog:
    """Four thin legs in a trot: diagonal pairs move together."""

    def __init__(self, path, size=0.5):
        self.path, self.size = path, size
        self.pairs = [Walker(path, height=1.72, shin_r=0.018, step_width=0.0) for _ in range(2)]
        for w in self.pairs:
            w.step = 0.28 * size / 0.5
        self.pairs[1].phase = 1.0

    def body(self, t):
        return self.path.at(self.path.s(t))

    def slices(self, t):
        x, y, h = self.body(t)
        s = self.path.s(t)
        c, sn = math.cos(h), math.sin(h)
        out = []
        for f0, lat, w in ((0.28, 0.08, 0), (0.28, -0.08, 1), (-0.28, 0.08, 1), (-0.28, -0.08, 0)):
            f = self.pairs[w].foot(t, 0)[0] - s + f0 * self.size / 0.5
            out.append((x + f * c - lat * sn, y + f * sn + lat * c, 0.02, 0.018, h))
        return out
