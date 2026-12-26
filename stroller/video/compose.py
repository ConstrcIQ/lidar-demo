"""Puts the film together: pastes the moving patches onto the plates, draws what
the LiDAR and the firmware see, adds words and sound, and encodes it.

python compose.py story.json PICTURES_DIR results.json film.mp4 [--still N out.png]

The teal dots are the simulated scanner's real echoes and the amber rings are the
firmware's own list of footsteps, frame by frame. Neither is drawn by hand.
"""
import json
import math
import pathlib
import subprocess
import sys
import wave

import numpy as np
import skia
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sim"))
from gait import SCAN_Z                                       # noqa: E402

W, H, FPS = 1920, 1080, 24
TEAL, AMBER, INK, PAPER = 0xFF27C7BE, 0xFFFFA02E, 0xFF14201F, 0xFFFFFFFF
END_SECONDS = 6.5

STORY = json.load(open(sys.argv[1]))
PICS = pathlib.Path(sys.argv[2])
RESULTS = json.load(open(sys.argv[3]))
FRAMES = STORY["frames"]


def font(size, bold=False, display=True):
    style = skia.FontStyle(600 if bold else 450, 5, skia.FontStyle.kUpright_Slant)
    f = skia.Font(skia.Typeface("Inter Display" if display else "Inter", style), size)
    f.setSubpixel(True)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    return f


def paint(color, alpha=1.0, stroke=0.0, blur=0.0):
    p = skia.Paint(Color=color, AntiAlias=True)
    p.setAlphaf(alpha)
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(skia.Paint.kRound_Cap)
    if blur:
        p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p


def ease(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


# ---- plates and patches -----------------------------------------------------

class Set:
    """One locked-off camera: its empty picture, depth and projection."""

    def __init__(self, shot):
        im = Image.open(PICS / f"plate_{shot}.png").convert("RGB")
        self.size, self.plate = im.size, np.asarray(im, np.float32)
        self.depth = np.load(PICS / f"depth_{shot}.npy")
        c = json.load(open(PICS / f"camera_{shot}.json"))
        self.m = np.array(c["matrix"])
        self.f = c["f"] * W
        h, w = self.depth.shape
        k = W / w
        x = ((np.arange(w) + .5) * k - W / 2) / self.f
        y = (H / 2 - (np.arange(h) + .5) * k) / self.f
        d = np.stack([np.broadcast_to(x, (h, w)), np.broadcast_to(y[:, None], (h, w)), -np.ones((h, w))], -1)
        self.ray, self.eye = d @ self.m[:3, :3].T, self.m[:3, 3]
        with np.errstate(divide="ignore"):
            t = (SCAN_Z - self.eye[2]) / self.ray[..., 2]
        self.sheet_t = np.where(t > 0, t, np.inf)
        p = self.eye[None, None, :2] + np.where(np.isfinite(self.sheet_t), self.sheet_t, 0)[..., None] * self.ray[..., :2]
        self.sheet_r, self.sheet_a = np.hypot(p[..., 0], p[..., 1]), np.arctan2(p[..., 1], p[..., 0])

    def project(self, p):
        v = (np.asarray(p, float) - self.eye) @ self.m[:3, :3]
        if v[2] > -.02:
            return None
        return W / 2 + self.f * v[0] / -v[2], H / 2 - self.f * v[1] / -v[2], -v[2]


SETS = {}


def get_set(shot):
    if shot not in SETS:
        SETS[shot] = Set(shot)
    return SETS[shot]


def picture(i):
    s = get_set(FRAMES[i]["shot"])
    out = s.plate.copy()
    path = PICS / f"{i:05d}.png"
    if path.exists():
        patch = np.asarray(Image.open(path).convert("RGB"), np.float32)
        x, y = json.load(open(path.with_suffix(".json")))
        h, w = patch.shape[:2]
        x, y = max(0, min(x, out.shape[1] - w)), max(0, min(y, out.shape[0] - h))
        fade = 10                                      # feather, so no edge shows

        def edge(n, lo, hi):
            r = np.arange(n) + .5
            a = np.ones(n)
            if lo:
                a = np.minimum(a, r / fade)
            if hi:
                a = np.minimum(a, (n - r) / fade)
            return np.clip(a, 0, 1)
        a = np.outer(edge(h, y > 0, y + h < out.shape[0]), edge(w, x > 0, x + w < out.shape[1]))[..., None]
        out[y:y + h, x:x + w] = out[y:y + h, x:x + w] * (1 - a) + patch * a
    im = Image.fromarray(np.clip(out + .5, 0, 255).astype(np.uint8))
    return im if im.size == (W, H) else im.resize((W, H), Image.LANCZOS)


# ---- who is in front of the scan --------------------------------------------

def capsule_depth(s, a, b, r, depth):
    """Nearest hit of every camera ray with one limb, kept in `depth`."""
    a, b = np.array(a), np.array(b)
    pa, pb = s.project(a), s.project(b)
    if not pa or not pb:
        return
    k = s.depth.shape[1] / W
    m = max(s.f * r / pa[2], s.f * r / pb[2]) * k + 2
    x0, x1 = int(min(pa[0], pb[0]) * k - m), int(max(pa[0], pb[0]) * k + m) + 1
    y0, y1 = int(min(pa[1], pb[1]) * k - m), int(max(pa[1], pb[1]) * k + m) + 1
    h, w = depth.shape
    x0, x1, y0, y1 = max(x0, 0), min(x1, w), max(y0, 0), min(y1, h)
    if x0 >= x1 or y0 >= y1:
        return
    d = s.ray[y0:y1, x0:x1]
    u, o = b - a, s.eye - a
    uu = u @ u
    du, dd = d @ u, (d * d).sum(-1)
    A = uu * dd - du * du
    B = uu * (d @ o) - du * (u @ o)
    C = uu * (o @ o) - (u @ o) ** 2 - r * r * uu
    D = B * B - A * C
    t = np.where(D > 0, (-B - np.sqrt(np.maximum(D, 0))) / np.maximum(A, 1e-9), np.inf)
    along = (u @ o) + t * du
    t = np.where((along > 0) & (along < uu) & (t > 0), t, np.inf)
    np.minimum(depth[y0:y1, x0:x1], t, out=depth[y0:y1, x0:x1])


def scene_depth(s, q):
    d = s.depth.copy()
    for p in q["people"].values():
        for g in p["legs"]:
            hip, knee, ankle = (np.array(g[k]) for k in ("hip", "knee", "ankle"))
            for a, b, r0, r1 in ((hip, knee, .094, .066), (knee, ankle, .066, .070)):
                for j in range(4):                       # legs taper
                    capsule_depth(s, a + (b - a) * j / 4, a + (b - a) * (j + 1) / 4, r0 + (r1 - r0) * (j + .5) / 4, d)
            f = np.array([math.cos(p["heading"]), math.sin(p["heading"]), 0])
            capsule_depth(s, np.array(g["ankle"]) - .05 * f - [0, 0, .03], np.array(g["ankle"]) + .17 * f - [0, 0, .045], .046, d)
        capsule_depth(s, np.array(p["pelvis"]) - [0, 0, .22], p["neck"], .19, d)
        capsule_depth(s, p["neck"], np.array(p["head"]) + [0, 0, .09], .10, d)
    if q["shot"] == "letgo":                             # its plate is empty: the stroller rolls
        y = -q["rolled"]
        capsule_depth(s, (0, y - .30, .62), (0, y + .25, .62), .19, d)
        capsule_depth(s, (0, y + .15, .85), (0, y + .30, .85), .20, d)
    return d


# ---- the scan in the scene --------------------------------------------------

def scan_layer(s, q, depth, seconds, amount):
    """The sheet of light, faded with distance, with the head's sweep on it."""
    vis = s.sheet_t < depth
    a = np.clip(1 - s.sheet_r / 4.6, 0, 1) ** 1.3 * .34
    rim = np.exp(-((s.sheet_r - 4.3) / .03) ** 2) * .30
    lag = (s.sheet_a + seconds * 2 * math.pi * .55) % (2 * math.pi)
    sweep = np.clip(1 - lag / .9, 0, 1) ** 2 * np.clip(1.2 - s.sheet_r / 4.4, 0, 1) * .40
    a = np.where(vis & (s.sheet_r < 4.5), a + rim + sweep, 0) * amount
    rgba = np.zeros((*a.shape, 4), np.uint8)
    a = np.clip(a, 0, .85)
    for c, v in enumerate((39, 199, 190)):
        rgba[..., c] = (v * a).astype(np.uint8)
    rgba[..., 3] = (255 * a).astype(np.uint8)
    return skia.Image.fromarray(rgba, colorType=skia.kRGBA_8888_ColorType)


def seen(s, depth, p, slack=.03):
    v = s.project(p)
    if not v:
        return None
    k = depth.shape[1] / W
    x, y = int(v[0] * k), int(v[1] * k)
    if not (0 <= x < depth.shape[1] and 0 <= y < depth.shape[0]):
        return None
    return v if depth[y, x] > v[2] - slack else None


def draw_echoes(c, s, q, depth, amount):
    near = [t["pos"] for t in q["tracks"]]
    for x, y in q["scan"]:
        if math.hypot(x, y) > 6.8:
            continue
        v = seen(s, depth, (x, y, SCAN_Z), .06)
        if not v:
            continue
        hot = any(math.hypot(x - a, y - b) < .5 for a, b in near)
        r = max(1.6, s.f * (.016 if hot else .011) / v[2])
        col = AMBER if hot else 0xFFB9FFF6
        c.drawCircle(v[0], v[1], r * 2.6, paint(AMBER if hot else TEAL, .35 * amount, blur=r * 1.5))
        c.drawCircle(v[0], v[1], r, paint(col, amount))


def draw_steps(c, s, marks, depth, i):
    """Rings on the ground, clipped where a shoe or a wheel is in front."""
    for (x, y), born in marks:
        u = (i - born) / 9
        if u < 0:
            continue
        for r0, w0, al in ((.135, .028, .95), (.135 + .22 * ease(u), .012, .8 * (1 - ease(u)))):
            if al <= .02:
                continue
            last = None
            for j in range(49):
                a = 2 * math.pi * j / 48
                v = seen(s, depth, (x + r0 * math.cos(a), y + r0 * math.sin(a), .004), .05)
                if v and last:
                    c.drawLine(last[0], last[1], v[0], v[1], paint(AMBER, al, stroke=max(1.5, s.f * w0 / v[2] * .55)))
                last = v


# ---- falling snow ------------------------------------------------------------

FLAKES = np.random.default_rng(5).random((5200, 6))
SKY = 5.0                                             # m, from where it falls


def snowfall(c, s, depth, seconds):
    """Flakes with a place in the scene: they pass behind and in front of things."""
    u = FLAKES
    fall = .75 + .5 * u[:, 3]
    z = (u[:, 2] * SKY - fall * seconds) % SKY
    turn = 2 * math.pi * u[:, 4] + seconds * (1.2 + 1.5 * u[:, 5])
    x = -9 + 18 * ((u[:, 0] + .012 * seconds) % 1) + .07 * np.sin(turn)
    y = -8.5 + 17.5 * u[:, 1] + .07 * np.cos(turn * .8)
    v = (np.stack([x, y, z], 1) - s.eye) @ s.m[:3, :3]
    far = -v[:, 2]
    ok = far > .45
    px, py = W / 2 + s.f * v[:, 0] / np.where(ok, far, 1), H / 2 - s.f * v[:, 1] / np.where(ok, far, 1)
    ok &= (px > -40) & (px < W + 40) & (py > -40) & (py < H + 40)
    k = depth.shape[1] / W
    for j in np.nonzero(ok)[0]:
        a, b = min(max(int(px[j] * k), 0), depth.shape[1] - 1), min(max(int(py[j] * k), 0), depth.shape[0] - 1)
        if depth[b, a] < far[j]:
            continue
        r = max(.9, s.f * (.0032 + .003 * u[j, 5]) / far[j])
        trail = s.f * fall[j] / 60 / far[j]                      # half a frame of falling
        near = min(1.0, far[j] / 2.2)
        c.drawLine(px[j], py[j], px[j] + .15 * trail, py[j] + trail,
                   paint(0xFFF7FAFF, (.80 if far[j] > 2.2 else .22 + .45 * near), stroke=2 * r, blur=0 if far[j] > 2.6 else 1.2 + 5 * (1 - near)))


# ---- words and gauges -------------------------------------------------------

WORDS = {
    "title": ("A Danish winter stroller", "It locks its own wheels when someone walks up to it."),
    "scan": ("A LiDAR under the seat watches the ground", "One flat sheet of light at shin height, just above the wheels. No camera, and falling snow is filtered out."),
    "pass": ("Someone walks past: the wheels stay free", "It follows their boots, and sees that their path misses the stroller."),
    "approach": ("Footsteps closing in: it locks", "A foot that stands still while its owner keeps moving is a footstep."),
    "brake": ("A brake closes inside each rear wheel", "Slowed down 12 times. A motor lets a spring go, and the spring holds the brake on without power."),
    "held": ("A stranger's hand does not release it", "Without the parent's phone or fob, it takes ten seconds with the buzzer sounding."),
    "release": ("The parent releases it", "A hand on the grip, the fob in a pocket, and a half-second press."),
    "letgo": ("Let go while walking, and it stops itself", "It brakes about half a second later. On trodden snow it stops in about {:.1f} m."),
}


def text(c, s, x, y, f, color=PAPER, alpha=1.0, shadow=True):
    b = skia.TextBlob(s, f)
    if shadow:
        c.drawTextBlob(b, x, y + 2, paint(0xFF000000, .45 * alpha, blur=7))
    c.drawTextBlob(b, x, y, paint(color, alpha))
    return f.measureText(s)


def caption(c, shot, k, n):
    a = ease(k / 10) * ease((n - 1 - k) / 8 + .05)
    big, small = WORDS[shot]
    small = small.format(STORY["stopped_in"])
    g = skia.GradientShader.MakeLinear([skia.Point(0, H - 380), skia.Point(0, H)], [0x00101817, 0xC4101817])
    p = skia.Paint()
    p.setShader(g)
    c.drawRect(skia.Rect(0, H - 380, W, H), p)
    y = H - 128 + (1 - ease(k / 12)) * 14
    if shot == "title":
        text(c, big, 96, y - 8, font(92, True), alpha=a)
        text(c, small, 100, y + 54, font(36), alpha=.95 * a)
    else:
        text(c, big, 96, y, font(58, True), alpha=a)
        text(c, small, 98, y + 52, font(31), alpha=.92 * a)


def status(c, q, shot):
    state = {"SETTLE": ("Parked, watching", TEAL), "WATCH": ("Parked, watching", TEAL), "LOCKING": ("Locking", AMBER),
             "LOCKED": ("Wheels locked", AMBER), "DRIVE": ("Released", PAPER)}[q["state"]]
    if q["state"] in ("LOCKING", "LOCKED") and not q["stopped"] and shot == "letgo":
        state = ("Braking", AMBER)
    f = font(30, True)
    w = f.measureText(state[0]) + 104
    r = skia.RRect.MakeRectXY(skia.Rect(96, 72, 96 + w, 136), 32, 32)
    c.drawRRect(r, paint(INK, .72))
    if state[1] != PAPER:
        c.drawCircle(130, 104, 17, paint(state[1], .35, blur=7))
    c.drawCircle(130, 104, 10, paint(state[1]))
    c.drawString(state[0], 158, 115, f, paint(PAPER))
    f = font(23)
    s = "Computer simulation"
    w = f.measureText(s) + 44
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(W - 96 - w, 80, W - 96, 128), 24, 24), paint(INK, .60))
    c.drawString(s, W - 74 - w, 112, f, paint(PAPER, .92))


def radar(c, q, marks, i, amount):
    """The same scan from above, as the firmware has it."""
    # Bottom right while somebody passes, top left while somebody comes up, clear of both and of the pram.
    R = 160 if q["shot"] == "pass" else 180
    cx, cy, m = (W - 96 - R, H - 56 - R, R / 4.6) if q["shot"] == "pass" else (96 + R, 160 + R, R / 4.6)
    c.save()
    c.drawCircle(cx, cy, R, paint(INK, .88 * amount))
    clip = skia.Path()
    clip.addCircle(cx, cy, R)
    c.clipPath(clip, True)

    def at(x, y):
        return cx + x * m, cy - y * m                # seen from above, parent's side up
    for r in (1, 2, 3, 4):
        c.drawCircle(cx, cy, r * m, paint(PAPER, .10 * amount, stroke=1.2))
    x, y = at(-.31, .48)
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(x, y, x + .62 * m, y + .94 * m), 5, 5), paint(PAPER, .92 * amount))
    for x, y in q["scan"]:
        if fg_dist(x, y) > .02:
            c.drawCircle(*at(x, y), 2.0, paint(TEAL, .9 * amount))
    for (x, y), born in marks:
        if born <= i:
            c.drawCircle(*at(x, y), 4.6, paint(AMBER, .85 * amount, stroke=1.8))
    t = main_track(q)
    if t:
        x, y = t["pos"]
        c.drawCircle(*at(x, y), 7, paint(AMBER, amount))
        v = t["vel"]
        if math.hypot(*v) > .2:
            c.drawLine(*at(x, y), *at(x + v[0] * 1.4, y + v[1] * 1.4), paint(AMBER, .8 * amount, stroke=3))
    c.restore()
    c.drawCircle(cx, cy, R, paint(PAPER, .28 * amount, stroke=1.5))
    if t:
        d = f"{t['dist']:.1f} m"
        f, g = font(40, True), font(24)
        n = t["closing"]
        s = ("path misses the stroller" if q["shot"] == "pass" else
             f"{n} footstep{'s' if n != 1 else ''} closing in" if n else "finding footsteps")

        def left(words, face):                       # beside the low gauge, under the high one
            w = face.measureText(words)
            return cx - R - 30 - w if q["shot"] == "pass" else cx - w / 2
        y = cy + 8 if q["shot"] == "pass" else cy + R + 62
        wide = max(f.measureText(d), g.measureText(s))
        x = left(s, g) if wide == g.measureText(s) else left(d, f)
        c.drawRRect(skia.RRect.MakeRectXY(skia.Rect(x - 20, y - 46, x + wide + 20, y + 52), 14, 14), paint(INK, .62 * amount))
        text(c, d, left(d, f), y, f, AMBER if t["threat"] or q["state"] in ("LOCKING", "LOCKED") else PAPER, amount)
        text(c, s, left(s, g), y + 36, g, alpha=.92 * amount)


def fg_dist(x, y):
    dx, dy = max(abs(x) - .31, 0), max(y - .48, -.46 - y, 0)
    return math.hypot(dx, dy)


def main_track(q):
    who = {"pass": "passer", "approach": "stranger"}.get(q["shot"])
    p = q["people"].get(who)
    if not p:
        return None
    near = [t for t in q["tracks"] if math.dist(t["pos"], p["at"]) < .8]
    return min(near, key=lambda t: math.dist(t["pos"], p["at"]), default=None)


def end_card(c, k, base):
    u = ease(k / 14)
    c.drawImage(base, 0, 0)
    c.drawRect(skia.Rect(0, 0, W, H), paint(0xFF0F1A19, .80 * u))
    a = ease((k - 6) / 14)
    w = RESULTS["snow"]
    good, late, free, others = (w[x] for x in ("in_time", "approaches", "stayed_free", "others"))
    text(c, "In simulated snowfall", 160, 208, font(40), 0xFF9FE9E2, a, False)
    for j, (big, line1, line2) in enumerate((
            (f"{100 * good / late:.1f}%", "of approaches locked before the person", f"could reach the stroller ({late:,} walk-ups and run-ups)"),
            (f"{100 * (others - free) / others:.1f}%", "of other situations locked it needlessly", f"({others:,} with people passing, standing about, or nobody there)"))):
        b = ease((k - 10 - 9 * j) / 14)
        y = 390 + j * 200
        c.drawString(big, 160, y, font(132, True), paint(PAPER if j else AMBER, b))
        c.drawString(line1, 640, y - 52, font(40), paint(PAPER, b))
        c.drawString(line2, 640, y + 2, font(32), paint(PAPER, .75 * b))
    b = ease((k - 34) / 14)
    c.drawLine(160, 712, W - 160, 712, paint(PAPER, .25 * b, stroke=1.5))
    for j, line in enumerate(("On ice, locked wheels can still slide. Keep hold of it on a slope.",
                              "This is a design and a simulation. Nothing has been built or tried on real hardware yet,",
                              "and it is not ready for a child.")):
        c.drawString(line, 160, 786 + 48 * j + 14 * (j > 0), font(34), paint(AMBER if j == 0 else PAPER, b))


# ---- frames -----------------------------------------------------------------

def footsteps_so_far():
    """For every frame: the firmware's footsteps in this shot, and when it found
    each, counted from the start of the event so a cut does not lose them."""
    out, shown, shot = [], {}, None
    for i, q in enumerate(FRAMES):
        if q["shot"] != shot:
            shown, shot = {}, q["shot"]
        t = main_track(q) if shot in ("pass", "approach") else None
        for x, y in (t["feet"] if t else []):
            if not any(math.hypot(x - a, y - b) < .14 for a, b in shown):
                shown[(x, y)] = i
        out.append(sorted(shown.items(), key=lambda e: e[1])[-9:])
    return out


MARKS = footsteps_so_far()
ZOOM = {"title": (1.0, 1.07, .60, .52), "scan": (1.0, 1.06, .56, .55), "brake": (1.0, 1.05, .50, .52)}
last_picture = None


def frame(i):
    global last_picture
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    n = len(FRAMES)
    if i >= n:
        if last_picture is None:
            last_picture = picture(n - 1).resize((W // 24, H // 24), Image.BOX).resize((W, H), Image.BICUBIC)
            last_picture = skia.Image.fromarray(np.asarray(last_picture.convert("RGBA")).copy(), colorType=skia.kRGBA_8888_ColorType)
        end_card(c, i - n, last_picture)
        return surf.toarray(colorType=skia.kRGBA_8888_ColorType)
    q = FRAMES[i]
    s, shot, k = get_set(q["shot"]), q["shot"], q["k"]
    c.save()
    if shot in ZOOM:
        z0, z1, ax, ay = ZOOM[shot]
        z = z0 + (z1 - z0) * k / max(q["n"] - 1, 1)
        c.translate(ax * W, ay * H)
        c.scale(z, z)
        c.translate(-ax * W, -ay * H)
    samp = skia.SamplingOptions(skia.CubicResampler.Mitchell())
    c.drawImage(skia.Image.fromarray(np.asarray(picture(i).convert("RGBA")).copy(), colorType=skia.kRGBA_8888_ColorType), 0, 0, samp)
    marks = MARKS[i]
    depth = s.depth if shot in ("title", "brake") else scene_depth(s, q)
    if shot in ("scan", "pass", "approach"):
        on = ease((k - 14) / 26) if shot == "scan" else 1.0
        c.drawImageRect(scan_layer(s, q, depth, i / FPS, on), skia.Rect(0, 0, W, H), samp)
        draw_steps(c, s, marks, depth, i)
        draw_echoes(c, s, q, depth, on)
    if shot != "brake":
        snowfall(c, s, depth, i / FPS)
    c.restore()
    caption(c, shot, k, q["n"])
    status(c, q, shot)
    if shot in ("pass", "approach"):
        radar(c, q, marks, i, ease(k / 10))
    fade = 1 - ease(i / 12)
    if fade > 0:
        c.drawRect(skia.Rect(0, 0, W, H), paint(0xFF0F1A19, fade))
    return surf.toarray(colorType=skia.kRGBA_8888_ColorType)


# ---- sound ------------------------------------------------------------------

def soundtrack(path):
    """Footfalls, wheels, the brakes' motor and shoes, and quiet air, all synthesised."""
    from story import CAST
    sr = 48000
    total = len(FRAMES) / FPS + END_SECONDS
    out, rng = np.zeros(int(total * sr) + sr), np.random.default_rng(3)

    def low(x, hz):
        spec, f = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / sr)
        return np.fft.irfft(spec / (1 + (f / hz) ** 2), len(x))

    def add(t, snd, gain):
        a = int(t * sr)
        if 0 <= a < len(out) - len(snd):
            out[a:a + len(snd)] += snd * gain

    def burst(secs, hz, decay):
        t = np.arange(int(secs * sr)) / sr
        x = low(rng.normal(0, 1, len(t)), hz) * np.exp(-t / decay)
        return x / np.abs(x).max()

    def tone(hz, secs, decay):
        t = np.arange(int(secs * sr)) / sr
        return np.sin(2 * np.pi * hz * t) * np.exp(-t / decay) * np.minimum(t / .002, 1)

    def crunch():
        """A boot in snow: a soft thud, then grains giving way for a fifth of a second."""
        t = np.arange(int(.24 * sr)) / sr
        grains = (rng.random(len(t)) < .012) * rng.normal(0, 1, len(t))
        grains = low(grains, 3800) - low(grains, 500)
        grains *= np.sin(np.pi * np.minimum(t / .22, 1)) ** .7
        return grains / np.abs(grains).max() * .75 + np.pad(burst(.10, 260, .025), (0, len(t) - int(.10 * sr))) * .5

    air = low(low(rng.normal(0, 1, len(out)), 500), 900)
    out += air / np.abs(air).max() * .035
    prev = {}
    for i, q in enumerate(FRAMES):
        if q["k"] == 0:
            prev = {}
        if q["shot"] in ("brake", "title", "scan"):
            continue
        for name in q["people"]:
            w = CAST[name]
            for side in (0, 1):
                down = w.foot(q["t"], side)[2]
                if down and prev.get((name, side)) is False:
                    d = math.hypot(*w.body(q["t"])[:2])
                    add(i / FPS, crunch(), .30 / (1 + .35 * d))
                prev[(name, side)] = down
    for i, (a, b) in enumerate(zip(FRAMES, FRAMES[1:])):
        t = (i + 1) / FPS
        if a["shot"] == b["shot"]:
            if a["state"] in ("WATCH", "SETTLE") and b["state"] == "LOCKING" and b["shot"] != "brake":
                add(t + .10, burst(.09, 1800, .012) + .6 * tone(190, .09, .03), .34)
                add(t + (.30 if b["shot"] != "letgo" else 1.75), tone(880, .35, .10), .06)
                add(t + (.42 if b["shot"] != "letgo" else 1.87), tone(1175, .40, .12), .06)
            if a["state"] == "LOCKED" and b["state"] == "DRIVE":
                add(t + .05, burst(.09, 2200, .010) + .5 * tone(240, .09, .03), .30)
                add(t + .20, tone(1175, .30, .10), .05)
                add(t + .32, tone(880, .40, .12), .05)
    for i, (a, b) in enumerate(zip(FRAMES, FRAMES[1:])):          # wheels in snow, and the warning beeps
        if a["shot"] != b["shot"]:
            continue
        v = (b["rolled"] - a["rolled"]) * FPS
        if v > .02:
            roll = low(rng.normal(0, 1, int(sr / FPS * 2)), 700)
            roll *= np.hanning(len(roll)) / np.abs(roll).max()
            add(i / FPS, roll, .05 * min(v, 1.2))
        if b["buzzer"] and i % 5 == 0:
            add(i / FPS, tone(2300, .09, .2), .05)
    going = [i for i, q in enumerate(FRAMES) if q["shot"] == "brake" and 0.01 < q["brake"] < .995]
    if going:
        a, b = going[0] / FPS, going[-1] / FPS
        t = np.arange(int((b - a) * sr)) / sr
        env = np.minimum(np.minimum(t / .15, 1), np.maximum((b - a - t) / .06, 0)).clip(0, 1)
        whirr = np.sin(2 * np.pi * 92 * t + 1.5 * np.sin(2 * np.pi * 23 * t)) + .4 * np.sin(2 * np.pi * 276 * t)
        add(a, whirr * env, .055)
        add(b, burst(.5, 900, .07) + .9 * tone(98, .5, .14) + .4 * tone(415, .5, .05), .42)
    out = out[:int(total * sr)]
    n = int(.8 * sr)
    out[-n:] *= np.linspace(1, 0, n)
    out = np.tanh(out * 1.4)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((out * 30000).astype("<i2").tobytes())


def main():
    if "--still" in sys.argv:
        k = sys.argv.index("--still")
        for spec in sys.argv[k + 1].split(","):
            Image.fromarray(frame(int(spec))[..., :3]).save(pathlib.Path(sys.argv[k + 2]) / f"still_{int(spec):05d}.png")
        return
    film = pathlib.Path(sys.argv[4])
    sound = film.with_suffix(".wav")
    soundtrack(sound)
    n = len(FRAMES) + round(END_SECONDS * FPS)
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", sound, "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", "-shortest", film], stdin=subprocess.PIPE)
    for i in range(n):
        enc.stdin.write(np.ascontiguousarray(frame(i)).tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
    sound.unlink()


if __name__ == "__main__":
    main()
