"""Renders the film's pictures with Blender, from story.json and the CAD model.

python render.py story.json stroller.json OUT_DIR [--shots brake,release] [--plates]
                 [--size 1280x720] [--samples 12]

There is no GPU here, so nothing is rendered twice. Every camera is locked off;
the slow push-ins are made in compose.py. --plates renders each shot's empty set once, with its
depth; the normal run then renders only the patch around whatever moves, shadows
included. compose.py puts the patches back and draws the scan on top.
stroller.json is the CAD model as the 3D Builds page exports it with --built:
every part's mesh, colour, material and joints, in mm, with the brakes off.
"""
import argparse
import base64
import json
import math
import pathlib
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector

ap = argparse.ArgumentParser()
ap.add_argument("story")
ap.add_argument("cad")
ap.add_argument("out")
ap.add_argument("--shots")
ap.add_argument("--step", type=int, default=1)
ap.add_argument("--plates", action="store_true")
ap.add_argument("--size", default="1280x720")
ap.add_argument("--samples", type=int, default=12)
ap.add_argument("--frames", help="only these frame numbers, for stills")
ap.add_argument("--part", default="0/1", help="i/n: render every n-th frame, starting at i")
A = ap.parse_args()
STORY = json.load(open(A.story))
OUT = pathlib.Path(A.out)
OUT.mkdir(parents=True, exist_ok=True)

TEAL, AMBER, RED, WHITE = (0.05, 0.62, 0.60), (1.0, 0.45, 0.06), (1.0, 0.10, 0.04), (0.9, 1.0, 0.95)

bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
COL = S.collection
random.seed(4)


# ---- small helpers ----------------------------------------------------------

def lin(c):
    if isinstance(c, str):
        c = [int(c.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return tuple(x / 12.92 if x < 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)
    return tuple(c)


def material(name, color, rough=0.6, metal=0.0, emit=0.0, alpha=1.0, sheen=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*lin(color), 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Alpha"].default_value = alpha
    if sheen:
        b.inputs["Sheen Weight"].default_value = sheen
    if emit:
        b.inputs["Emission Color"].default_value = (*lin(color), 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def mesh(name, verts, faces, mat, smooth=True, parent=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    if smooth:
        me.shade_smooth()
    ob = bpy.data.objects.new(name, me)
    if mat:
        me.materials.append(mat)
    COL.objects.link(ob)
    ob.parent = parent
    return ob


def loft(name, rings, mat, seg=28, power=2.0, caps=True):
    """Skin over superellipse rings (z, half width x, half depth y, shift y)."""
    v, f = [], []
    for z, a, b, dy in rings:
        for i in range(seg):
            t = 2 * math.pi * i / seg
            c, s = math.cos(t), math.sin(t)
            v.append((a * math.copysign(abs(c) ** (2 / power), c),
                      dy + b * math.copysign(abs(s) ** (2 / power), s), z))
    for r in range(len(rings) - 1):
        for i in range(seg):
            j = (i + 1) % seg
            f.append((r * seg + i, r * seg + j, (r + 1) * seg + j, (r + 1) * seg + i))
    if caps:
        f.append(tuple(range(seg))[::-1])
        f.append(tuple((len(rings) - 1) * seg + i for i in range(seg)))
    return mesh(name, v, f, mat)


def box(name, x0, y0, z0, x1, y1, z1, mat, bevel=0.006):
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    ob = mesh(name, v, f, mat, smooth=False)
    if bevel:
        m = ob.modifiers.new("b", "BEVEL")
        m.width, m.segments = bevel, 2
    return ob


def ball(name, r, mat, sub=3, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=r)
    ob = bpy.context.object
    ob.name, ob.scale = name, scale
    ob.data.shade_smooth()
    ob.data.materials.append(mat)
    return ob


def frame_between(a, b, side):
    """Axes with -z running from a to b and x towards `side`."""
    a, b = Vector(a), Vector(b)
    z = (a - b).normalized()
    x = (Vector(side) - z * Vector(side).dot(z)).normalized()
    y = z.cross(x)
    return Matrix.Translation(a) @ Matrix((x, y, z)).transposed().to_4x4()


# ---- place: a small Danish town square, late on a winter afternoon ----------

class Pile:
    """Many small solids gathered into one mesh per material."""

    def __init__(self):
        self.by = {}

    def add(self, mat, verts, faces):
        v, f = self.by.setdefault(mat.name, ([], []))
        n = len(v)
        v += [tuple(p) for p in verts]
        f += [tuple(i + n for i in q) for q in faces]

    def tube(self, mat, a, b, ra, rb, seg=7):
        m = frame_between(a, b, (1, 0, 0) if abs((Vector(b) - Vector(a)).normalized().x) < .9 else (0, 1, 0))
        L = (Vector(b) - Vector(a)).length
        ring = [(math.cos(2 * math.pi * i / seg), math.sin(2 * math.pi * i / seg)) for i in range(seg)]
        self.add(mat, [m @ Vector((c * r, s * r, z)) for r, z in ((ra, 0), (rb, -L)) for c, s in ring],
                 [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)] +
                 [tuple(range(seg)), tuple(range(2 * seg - 1, seg - 1, -1))])

    def bead(self, mat, p, r):
        x, y, z = p
        self.add(mat, [(x + r, y, z), (x - r, y, z), (x, y + r, z), (x, y - r, z), (x, y, z + r), (x, y, z - r)],
                 [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)])

    def build(self, name, smooth=False, shadow=True):
        out = []
        for m, (v, f) in self.by.items():
            ob = mesh(name, v, f, bpy.data.materials[m], smooth)
            ob.visible_shadow = shadow
            out.append(ob)
        return out


def noisy(m, dark, light, scale, bump=0.0, depth=0.01, lo=.35, hi=.65):
    n, l = m.node_tree.nodes, m.node_tree.links
    tc, no, cr = (n.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeTexNoise", "ShaderNodeValToRGB"))
    no.inputs["Scale"].default_value, no.inputs["Detail"].default_value = scale, 7.0
    e = cr.color_ramp.elements
    e[0].color, e[1].color, e[0].position, e[1].position = (*lin(dark), 1), (*lin(light), 1), lo, hi
    l.new(tc.outputs["Object"], no.inputs["Vector"])
    l.new(no.outputs["Fac"], cr.inputs["Fac"])
    l.new(cr.outputs["Color"], n["Principled BSDF"].inputs["Base Color"])
    if bump:
        bu = n.new("ShaderNodeBump")
        bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = bump, depth
        l.new(no.outputs["Fac"], bu.inputs["Height"])
        l.new(bu.outputs[0], n["Principled BSDF"].inputs["Normal"])
    return m


def glowing(name, color, power):
    m = material(name, color, .5, emit=power)
    m.cycles.emission_sampling = "NONE"               # seen, but no light source: less noise
    return m


def cobbles():
    """Granite setts with trodden snow between and over them."""
    g = material("ground", "#8c8a88", .9)
    n, l = g.node_tree.nodes, g.node_tree.links
    tc, br, big, fine, mask, add, mix, bu = (n.new("ShaderNode" + k) for k in (
        "TexCoord", "TexBrick", "TexNoise", "TexNoise", "ValToRGB", "MixRGB", "MixRGB", "Bump"))
    for k, v in (("Color1", "#77787b"), ("Color2", "#5f6165"), ("Mortar", "#dfe5ee")):
        br.inputs[k].default_value = (*lin(v), 1)
    for k, v in (("Scale", 1.0), ("Mortar Size", .014), ("Mortar Smooth", .6), ("Brick Width", .17), ("Row Height", .115)):
        br.inputs[k].default_value = v
    big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = .55, 9.0
    big.inputs["Roughness"].default_value = .68
    fine.inputs["Scale"].default_value, fine.inputs["Detail"].default_value = 13.0, 8.0
    add.blend_type, add.inputs[0].default_value = "ADD", 1.0
    mask.color_ramp.elements[0].position, mask.color_ramp.elements[1].position = .40, .53
    mix.inputs[2].default_value = (*lin("#e9eef6"), 1)
    for t in (br, big, fine):
        l.new(tc.outputs["Object"], t.inputs["Vector"])
    l.new(big.outputs["Fac"], mask.inputs["Fac"])
    l.new(mask.outputs["Color"], mix.inputs[0])
    l.new(br.outputs["Color"], mix.inputs[1])
    l.new(mix.outputs[0], n["Principled BSDF"].inputs["Base Color"])
    half = n.new("ShaderNodeMath")
    half.operation, half.inputs[1].default_value = "MULTIPLY", .55
    l.new(fine.outputs["Fac"], half.inputs[0])
    l.new(half.outputs[0], add.inputs[1])
    l.new(mask.outputs["Color"], add.inputs[2])
    bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = .55, .018
    l.new(add.outputs[0], bu.inputs["Height"])
    l.new(bu.outputs[0], n["Principled BSDF"].inputs["Normal"])
    mesh("ground", [(-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0)], [(0, 1, 2, 3)], g, False)


def houses(snow, iron):
    """Four rows of town houses, their fronts where the LiDAR sees the walls."""
    white = material("joinery", "#ece7dc", .6)
    plinth = material("plinth", "#4c4a4a", .85)
    lit = [glowing(f"lit{i}", c, p) for i, (c, p) in enumerate((("#ffb45e", 2.6), ("#ffc987", 1.9), ("#ff9d45", 1.5)))]
    unlit = material("unlit", "#27343f", .15)
    walls = {c: noisy(material("wall" + c, c, .9), c, t, 3.0, .15) for c, t in (
        ("#c98a2b", "#d79a3c"), ("#a0452f", "#ad5139"), ("#d9cdb4", "#e4dac5"), ("#7f949d", "#8ca1a9"), ("#d9b25a", "#e2be6c"))}
    doors = [material("door" + c, c, .4) for c in ("#234a3c", "#1f3550", "#6b2420")]
    pine, bow = material("wreath", "#24402a", .9), material("bow", "#b3211f", .6)
    P = Pile()
    x0, y0, x1, y1 = STORY["scenery"]["square"]
    colors = list(walls)
    turn = 0
    for ox, oy, ux, uy, L in ((x0 - 3, y1, 1, 0, x1 - x0 + 6), (x1, y1 + 3, 0, -1, y1 - y0 + 6),
                              (x1 + 3, y0, -1, 0, x1 - x0 + 6), (x0, y0 - 3, 0, 1, y1 - y0 + 6)):
        out = (uy, -ux)                                       # towards the square

        def put(mat, u0, v0, z0, u1, v1, z1):
            v = [(ox + ux * u + out[0] * w, oy + uy * u + out[1] * w, z) for u in (u0, u1) for w in (v0, v1) for z in (z0, z1)]
            P.add(mat, v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])

        def at(u, w, z):
            return ox + ux * u + out[0] * w, oy + uy * u + out[1] * w, z

        def window(u, z, w, h, on, panes=(2, 3)):
            put(white, u - w / 2 - .07, 0, z - .07, u + w / 2 + .07, .05, z + h + .07)
            put(random.choice(lit) if on else unlit, u - w / 2, .02, z, u + w / 2, .056, z + h)
            for i in range(1, panes[0]):
                q = u - w / 2 + w * i / panes[0]
                put(white, q - .02, .03, z, q + .02, .075, z + h)
            for i in range(1, panes[1]):
                q = z + h * i / panes[1]
                put(white, u - w / 2, .03, q - .014, u + w / 2, .070, q + .014)
            put(white, u - w / 2 - .10, 0, z - .13, u + w / 2 + .10, .13, z - .07)
            put(snow, u - w / 2 - .09, 0, z - .07, u + w / 2 + .09, .125, z - .07 + random.uniform(.03, .06))

        u = 0.0
        while u < L - .5:
            w = min(random.uniform(4.4, 6.2), L - u)
            w = L - u if L - u - w < 3 else w
            wall, turn = walls[colors[turn % len(colors)]], turn + 1
            eave = random.uniform(5.7, 6.5)
            put(wall, u, -6, 0, u + w, 0, eave)
            put(plinth, u, 0, 0, u + w, .035, .42)
            put(white, u, 0, eave - .16, u + w, .16, eave)
            a, b, c, d = at(u, .34, eave - .02), at(u + w, .34, eave - .02), at(u + w, -2.6, eave + 3.2), at(u, -2.6, eave + 3.2)
            P.add(snow, [a, b, c, d], [(0, 1, 2, 3)])
            put(snow, u, 0, eave, u + w, .36, eave + .10)
            for q in (u + .05, ):                              # drainpipe between two houses
                P.tube(iron, at(q, .09, .1), at(q, .09, eave - .1), .045, .045)
            n = max(2, int(w / 1.55))
            slot = w / n
            cafe = ox < 0 and uy == 0 and 4 < u + w / 2 < 11 or uy == -1 and 6 < u + w / 2 < 11
            door = random.randrange(n)
            for i in range(n):
                q = u + slot * (i + .5)
                window(q, 3.55, .92, 1.45, random.random() < .7)
                if i == door:
                    m = random.choice(doors)
                    put(white, q - .56, 0, 0, q + .56, .06, 2.52)
                    put(m, q - .46, .02, .10, q + .46, .085, 2.08)
                    put(lit[1], q - .44, .02, 2.14, q + .44, .075, 2.42)
                    for s in (-1, 1):
                        put(wall, q + s * .22 - .15, .08, .35, q + s * .22 + .15, .10, .95)
                    put(plinth, q - .75, 0, 0, q + .75, .42, .10)
                    put(snow, q - .73, .10, .10, q + .73, .40, .13)
                    last = None
                    for j in range(17):
                        t = 2 * math.pi * j / 16
                        p = at(q + .19 * math.cos(t), .13, 1.62 + .19 * math.sin(t))
                        if last:
                            P.tube(pine, last, p, .05, .05)
                        last = p
                    P.bead(bow, at(q, .19, 1.44), .055)
                elif cafe:
                    window(q, .62, 1.22, 1.70, True, (3, 1))
                else:
                    window(q, 1.0, .95, 1.42, random.random() < .75)
            if cafe:
                for j in range(int(w / .30)):                  # striped awning
                    e = u + .1 + j * .30
                    a, b, c, d = at(e, .05, 2.95), at(e + .30, .05, 2.95), at(e + .30, .95, 2.60), at(e, .95, 2.60)
                    P.add((white, walls["#a0452f"])[j % 2], [a, b, c, d, at(e + .30, .95, 2.42), at(e, .95, 2.42)],
                          [(0, 1, 2, 3), (3, 2, 4, 5)])
                cu = bpy.data.curves.new("sign", "FONT")
                cu.body, cu.size, cu.extrude, cu.align_x = "KAFFE", .42, .015, "CENTER"
                ob = bpy.data.objects.new("sign", cu)
                cu.materials.append(white)
                COL.objects.link(ob)
                e = Vector((ux, uy, 0))
                ob.matrix_world = Matrix.Translation(at(u + w / 2, .06, 3.03)) @ Matrix((e, (0, 0, 1), (*out, 0))).transposed().to_4x4()
                ob.visible_shadow = False
            u += w
        # snow swept up against the walls
        v, f, n = [], [], int(L / .12)
        for i in range(n + 1):
            q = L * i / n
            k = 1 + .45 * math.sin(q * 1.7 + ox) * math.sin(q * .63) + random.uniform(-.10, .10)
            for j in range(6):
                t = j / 5 * math.pi / 2
                v.append(at(q, .62 * k * math.sin(t), .24 * k * math.cos(t)))
        for i in range(n):
            for j in range(5):
                f.append((i * 6 + j, i * 6 + j + 1, (i + 1) * 6 + j + 1, (i + 1) * 6 + j))
        P_s = mesh("drift", v, f, snow)
        P_s.visible_shadow = False
    P.build("house", shadow=False)                             # low sun would never reach the square


def bare_tree(P, bark, snow, x, y):
    def grow(a, way, L, r, level):
        a = Vector(a)
        b = a + way * L
        P.tube(bark, a, b, r, r * .72)
        if level and abs(way.z) < .93:
            up = Vector((0, 0, r * .75))
            P.tube(snow, a + up, b + up, r * .62, r * .45, 5)
        if level == 5:
            return
        for _ in range(3 if level < 3 else 2):
            t = Vector((random.gauss(0, 1), random.gauss(0, 1), random.uniform(.0, .9))).normalized()
            grow(a + way * L * random.uniform(.72, 1), (way * .95 + t * .75).normalized(), L * random.uniform(.58, .78), r * .62, level + 1)
    grow((x, y, 0), Vector((0, 0, 1)), 1.9, .115, 0)


def spruce(P, x, y, needles, snow, wood, iron, bulbs, star):
    loft("tub", [(0, .29, .29, 0), (.02, .31, .31, 0), (.42, .34, .34, 0), (.42, .30, .30, 0), (.36, .30, .30, 0)], wood).location = (x, y, 0)
    for z in (.09, .32):
        loft("hoop", [(z, .325, .325, 0), (z + .035, .338, .338, 0)], iron, caps=False).location = (x, y, 0)
    P.tube(wood, (x, y, .3), (x, y, 1.0), .06, .05)
    top = 3.05
    for i in range(2600):
        q = random.random() ** 1.35
        z = .62 + (top - .62) * q
        R = 1.02 * (1 - q) ** .85 + .05
        a = random.uniform(0, 2 * math.pi)
        r0, r1 = R * random.uniform(.05, .45), R * random.uniform(.75, 1.05)
        c, s = math.cos(a), math.sin(a)
        droop, w = random.uniform(.05, .16) * (r1 + .3), random.uniform(.03, .055)
        p0, p1 = Vector((x + c * r0, y + s * r0, z + .06)), Vector((x + c * r1, y + s * r1, z - droop))
        m, e = p0.lerp(p1, .55), Vector((-s, c, 0)) * w
        P.add(needles, [p0, m + e - Vector((0, 0, .02)), p1, m - e - Vector((0, 0, .02)), m + Vector((0, 0, .035))],
              [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)])
        if random.random() < .30:
            k = Vector((0, 0, .028))
            P.add(snow, [p0.lerp(p1, .45) + k, m + e * .8 + k, p1 + k * .6, m - e * .8 + k, m + k * 2.4],
                  [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)])
    for i in range(150):
        q = (i + .5) / 150
        z, a = .62 + (top - .72) * q, i * 2.4
        R = 1.02 * (1 - q) ** .85 + .06
        P.bead(bulbs, (x + R * math.cos(a), y + R * math.sin(a), z - .04), .017)
    P.bead(star, (x, y, top + .10), .10)


def bicycle(P, iron, paint, at, way):
    f, u = Vector((*way, 0)), Vector((0, 0, 1))
    o = Vector((*at, 0))

    def p(a, z):
        return o + f * a + u * z
    for a in (-.54, .54):
        last = None
        for j in range(25):
            t = 2 * math.pi * j / 24
            q = p(a + .34 * math.cos(t), .35 + .34 * math.sin(t))
            if last:
                P.tube(iron, last, q, .017, .017, 6)
            if j % 3 == 0:
                P.tube(iron, p(a, .35), q, .003, .003, 3)
            last = q
    for a, b, r in (((-.54, .35), (-.08, .30), .011), ((-.54, .35), (-.20, .82), .010), ((-.08, .30), (-.22, .90), .016),
                    ((-.08, .30), (.36, .72), .018), ((-.18, .76), (.34, .84), .016), ((.54, .35), (.33, .92), .014),
                    ((.33, .92), (.30, 1.02), .012)):
        P.tube(paint, p(*a), p(*b), r, r, 8)
    P.tube(iron, p(-.34, .94), p(-.10, .95), .055, .03)
    side = f.cross(u)
    P.tube(iron, p(.26, 1.03) - side * .27, p(.26, 1.03) + side * .27, .012, .012)


def build_place():
    w = bpy.data.worlds.new("sky")
    S.world = w
    w.use_nodes = True
    n, l = w.node_tree.nodes, w.node_tree.links
    tc, sep, cr = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
    e = cr.color_ramp.elements
    e[0].position, e[0].color = .0, (*lin("#e3b9a2"), 1)
    e[1].position, e[1].color = .75, (*lin("#5f7fae"), 1)
    e.new(.22).color = (*lin("#a9aec6"), 1)
    l.new(tc.outputs["Generated"], sep.inputs[0])
    l.new(sep.outputs["Z"], cr.inputs["Fac"])
    l.new(cr.outputs["Color"], n["Background"].inputs[0])
    n["Background"].inputs[1].default_value = .62

    sun = bpy.data.lights.new("sun", "SUN")                   # through thin cloud
    sun.energy, sun.angle, sun.color = 1.9, math.radians(9), (1.0, .80, .62)
    so = bpy.data.objects.new("sun", sun)
    so.rotation_euler = (math.radians(50), 0, math.radians(28))
    COL.objects.link(so)

    cobbles()
    snow = noisy(material("snow", "#e9eef6", .95), "#dbe3ef", "#f3f6fb", 6.0, .25, .02)
    iron = material("iron", "#23292c", .5, .6)
    bark = noisy(material("bark", "#4a3f38", .95), "#3a312b", "#5e5148", 20, .5)
    wood = noisy(material("wood", "#7a5538", .7), "#694730", "#8a6443", 8)
    needles = material("needles", "#1f3b2a", .9)
    bulbs, star = glowing("bulbs", "#ffc46b", 9), glowing("star", "#ffd98a", 6)
    houses(snow, iron)

    P = Pile()
    for x, y in STORY["scenery"]["trees"]:
        bare_tree(P, bark, snow, x, y)
        ob = loft("heap", [(0, .46, .46, 0), (.05, .40, .40, 0), (.10, .24, .24, 0), (.12, .10, .10, 0)], snow)
        ob.location = (x, y, 0)
    spruce(P, *STORY["scenery"]["spruce"], needles, snow, wood, iron, bulbs, star)
    x0, y0, x1, y1 = STORY["scenery"]["square"]
    bicycle(P, iron, material("bike", "#2d5d58", .35), (x1 - .35, 1.1), (0, 1))
    bicycle(P, iron, material("bike2", "#8c2f2a", .35), (x0 + .35, -1.6), (0, 1))
    for ax, ay, bx, by in ((x0, 4.8, x1, 6.6), (x0, -4.4, x1, -2.2), (-3.5, y0, -1.5, y1)):     # fairy lights
        last, k = None, 46
        for i in range(k + 1):
            u = i / k
            p = (ax + (bx - ax) * u, ay + (by - ay) * u, 5.1 - 1.15 * 4 * u * (1 - u))
            if last:
                P.tube(iron, last, p, .004, .004, 3)
            P.bead(bulbs, (p[0], p[1], p[2] - .05), .028)
            last = p
    bx, by = STORY["scenery"]["bench"]
    for s in (-.65, .65):
        box("leg", bx - .20, by + s - .03, 0, bx + .20, by + s + .03, .42, iron)
        box("back", bx - .26, by + s - .03, .40, bx - .20, by + s + .03, .86, iron)
    for i in range(4):
        box("slat", bx - .20 + i * .105, by - .9, .42, bx - .11 + i * .105, by + .9, .455, wood)
    for i in range(3):
        box("slat", bx - .20, by - .9, .54 + i * .12, bx - .17, by + .9, .63 + i * .12, wood)
    box("cushion", bx - .19, by - .88, .45, bx + .19, by + .88, .53, snow, .035)
    box("cushion", bx - .245, by - .88, .865, bx - .165, by + .88, .905, snow, .018)
    lx, ly = STORY["scenery"]["lamp"]
    loft("lamp", [(0, .13, .13, 0), (.30, .11, .11, 0), (.36, .055, .055, 0), (3.2, .038, .038, 0), (3.24, .09, .09, 0)], iron).location = (lx, ly, 0)
    ball("globe", .19, glowing("globe", "#ffc47a", 7)).location = (lx, ly, 3.42)
    loft("lampcap", [(0, .16, .16, 0), (.05, .13, .13, 0), (.09, .05, .05, 0)], snow).location = (lx, ly, 3.57)
    P.build("things")


# ---- people -----------------------------------------------------------------

LOOK = {  # coat, trousers, boots, skin, hair, hat, scarf, mittens
    "passer": ("#b98327", "#343b49", "#4b372b", "#c99a78", "#5a4030", "#7a2f2b", "#e6dcc8", "#7a2f2b"),
    "stranger": ("#8c3a2c", "#2c313c", "#221f1e", "#dcb08e", "#2f2621", "#33455a", "#33455a", "#26282c"),
    "parent": ("#2b6a61", "#443a36", "#8a5a3c", "#8d5f42", "#241c1a", "#ece2cf", "#c9772f", "#ece2cf"),
}


class Figure:
    def __init__(self, name, h=1.72):
        jacket, trousers, shoes, skin, hair, hat, scarf, mitten = (
            material(f"{name}{i}", c, r, sheen=s) for i, (c, r, s) in enumerate(zip(
                LOOK[name], (.85, .85, .5, .55, .7, .95, .95, .95), (.4, .3, 0, 0, .3, .7, .7, .7))))
        k, self.p, self.h = h / 1.72, {}, h
        P = self.p

        def limb(key, L, prof, mat, pad=0.0):
            P[key] = loft(name + key, [(-L * u * k, (a + pad) * k, (b + pad) * k, d * k) for u, a, b, d in prof], mat, 24)
        for s in "LR":
            limb("thigh" + s, .42, [(-.06, .060, .066, 0), (0, .084, .090, 0), (.25, .083, .088, 0),
                                    (.6, .070, .073, 0), (.9, .060, .062, 0), (1.03, .056, .058, 0)], trousers, .010)
            limb("shin" + s, .42, [(-.06, .052, .054, 0), (.02, .060, .062, 0), (.3, .062, .068, -.008),
                                   (.65, .056, .060, 0), (.90, .058, .064, .004), (.95, .056, .062, .004)], trousers, .008)
            limb("boot" + s, .42, [(.60, .066, .070, 0), (.61, .076, .080, 0), (.66, .076, .080, 0), (.80, .070, .074, .002), (1.02, .064, .072, .006)], shoes)
            limb("upper" + s, .30, [(-.062, .022, .024, 0), (-.048, .038, .040, 0), (-.02, .052, .054, 0), (.12, .057, .059, 0),
                                    (.6, .049, .051, 0), (1.05, .045, .047, 0)], jacket, .014)
            limb("fore" + s, .27, [(-.06, .036, .038, 0), (.02, .047, .049, 0), (.4, .045, .047, 0),
                                   (.93, .036, .038, 0), (.95, .030, .032, 0)], jacket, .012)
            P["hand" + s] = loft(name + "hand", [(.05, .042, .044, 0), (.01, .040, .043, 0), (-.03, .032, .044, 0), (-.08, .034, .052, .004),
                                                 (-.13, .031, .047, .008), (-.165, .022, .032, .012), (-.180, .008, .012, .012)], mitten, 20)
            for q, r, m in (("kneeB", .070, trousers), ("elbowB", .060, jacket)):
                P[q + s] = ball(name + q, r * k, m)
            shoe = [(-.085, .030, .020, 0), (-.075, .038, .034, 0), (-.02, .041, .046, 0), (.05, .043, .038, -.008),
                    (.12, .048, .027, -.018), (.165, .043, .021, -.023), (.19, .024, .013, -.029)]
            ob = loft(name + "shoe", [(z * 1.06, a * 1.18, b * 1.15, d) for z, a, b, d in shoe], shoes, 24, 2.6)
            sole = loft(name + "sole", [(z * 1.06, a * 1.26, .013, -.040) for z, a, b, d in shoe], material("sole", "#1d1b1a", .8), 24, 3)
            sole.parent = ob
            P["shoe" + s] = ob
        P["hips"] = loft(name + "hips", [(-.10, .09, .075, 0), (-.05, .150, .110, 0), (.02, .158, .112, 0), (.06, .146, .098, 0), (.12, .130, .080, 0)], trousers, 32, 2.3)
        P["coat"] = loft(name + "coat", [(z * k, a * k, b * k, 0) for z, a, b in (
            (-.345, .230, .214), (-.335, .241, .226), (-.20, .240, .208), (-.05, .230, .174), (.08, .200, .142), (.16, .178, .118))], jacket, 36, 2.3)
        P["scarf"] = loft(name + "scarf", [(-.045, .070, .070, .0), (-.04, .100, .094, .008), (-.01, .108, .102, .012), (.015, .096, .092, .012),
                                           (.030, .104, .098, .012), (.060, .092, .092, .010), (.070, .066, .072, .006)], scarf, 32)
        P["hat"] = loft(name + "hat", [(.028, .080, .097, -.010), (.026, .092, .110, -.009), (.070, .093, .110, -.012), (.074, .087, .103, -.013),
                                       (.115, .080, .094, -.015), (.150, .058, .068, -.017), (.170, .028, .034, -.018), (.176, .008, .010, -.018)], hat, 32)
        P["bobble"] = ball(name + "bobble", .034 * k, scarf)
        P["torso"] = loft(name + "torso", [(z * k, a * 1.09 * k, b * 1.12 * k, d) for z, a, b, d in (
            (-.52, .165, .122, 0), (-.50, .172, .128, 0), (-.36, .164, .120, 0), (-.22, .176, .124, 0), (-.10, .186, .122, 0),
            (-.035, .176, .104, 0), (.005, .128, .080, 0), (.030, .070, .062, 0), (.050, .058, .058, 0), (.058, .050, .050, 0))], jacket, 36, 2.35)
        P["neck"] = loft(name + "neck", [(-.04, .050, .052, 0), (.10, .046, .050, .006)], skin, 20)
        P["head"] = loft(name + "head", [(-.115, .020, .030, .030), (-.105, .042, .050, .024), (-.06, .062, .078, .012), (0, .074, .093, .004),
                                         (.05, .077, .098, 0), (.09, .070, .088, -.002), (.12, .046, .058, -.004), (.133, .012, .016, -.004)], skin, 32)
        P["hair"] = loft(name + "hair", [(-.045, .060, .055, -.044), (0, .078, .078, -.022), (.05, .084, .098, -.010), (.095, .077, .096, -.006),
                                         (.13, .050, .062, -.006), (.146, .012, .016, -.006)], hair, 32)
        for o in P.values():
            if o.name.startswith((name + "torso", name + "coat", name + "hips")):
                o.modifiers.new("s", "SUBSURF").render_levels = 1

    def show(self, on):
        for o in self.p.values():
            o.hide_render = not on
            for c in o.children:
                c.hide_render = not on

    def pose(self, d):
        P, h = self.p, d["heading"]
        f, l = Vector((math.cos(h), math.sin(h), 0)), Vector((-math.sin(h), math.cos(h), 0))
        up = Vector((0, 0, 1))
        # Every part is modelled with x across, y forwards and z up.
        def body(at, lean, twist=0.0):
            ff = Matrix.Rotation(twist, 3, "Z") @ f
            z = (up * math.cos(lean) + f * math.sin(lean)).normalized()
            x = ff.cross(z).normalized()
            return Matrix.Translation(Vector(at)) @ Matrix((x, z.cross(x), z)).transposed().to_4x4()
        side = f.cross(up)
        for s, g in zip("LR", d["legs"]):
            for n, a, b, full in (("thigh", "hip", "knee", .245 * self.h), ("shin", "knee", "ankle", .246 * self.h)):
                stretch = (Vector(g[a]) - Vector(g[b])).length / full
                P[n + s].matrix_world = frame_between(g[a], g[b], side) @ Matrix.Diagonal((1, 1, stretch, 1))
                if n == "shin":
                    P["boot" + s].matrix_world = P[n + s].matrix_world.copy()
            P["kneeB" + s].matrix_world = Matrix.Translation(Vector(g["knee"]))
            p = g["pitch"]
            z = f * math.cos(p) - up * math.sin(p)               # shoe runs heel to toe along its z
            y = f * math.sin(p) + up * math.cos(p)
            x = y.cross(z)
            P["shoe" + s].matrix_world = Matrix.Translation(Vector(g["ankle"]) - y * .030) @ Matrix((x, y, z)).transposed().to_4x4()
        for s, a in zip("LR", d["arms"]):
            P["upper" + s].matrix_world = frame_between(a["shoulder"], a["elbow"], side)
            P["fore" + s].matrix_world = frame_between(a["elbow"], a["hand"], side)
            P["elbowB" + s].matrix_world = Matrix.Translation(Vector(a["elbow"]))
            e, w = Vector(a["elbow"]), Vector(a["hand"])
            tip = (w - e).normalized().lerp(f * .75 - up * .65, a["grip"])
            P["hand" + s].matrix_world = frame_between(w, w + tip, side if a["grip"] < .5 else l)
        P["hips"].matrix_world = body(d["pelvis"], d["lean"] * .4)
        # The coat gives way to a long step instead of letting a thigh through.
        step = max(abs((Vector(g["knee"]) - Vector(g["hip"])).dot(f)) for g in d["legs"]) / self.h
        P["coat"].matrix_world = body(d["pelvis"], d["lean"] * .4) @ Matrix.Diagonal((1, .92 + 2.9 * min(step, .15), 1, 1))
        P["torso"].matrix_world = body(d["neck"], d["lean"], d["twist"])
        P["scarf"].matrix_world = body(Vector(d["neck"]) + up * .015, d["lean"])
        P["neck"].matrix_world = body(Vector(d["neck"]) + up * .01, d["lean"])
        for q in ("head", "hair", "hat"):
            P[q].matrix_world = body(d["head"], d["lean"] * .5)
        P["bobble"].matrix_world = body(d["head"], d["lean"] * .5) @ Matrix.Translation((0, -.018, .198))


# ---- stroller ---------------------------------------------------------------

FINISH = [
    ("sheepskin", (1.0, 0, .9)), ("wool", (1.0, 0, .9)), ("leather", (.42, 0, .1)), ("reflect", (.22, .6, 0)), ("quilt", (.8, 0, .4)),  # by what the CAD says a part is made of: roughness, metallic, sheen
    ("rubber", (.85, 0, 0)), ("canvas", (.92, 0, .5)), ("cotton", (.92, 0, .5)), ("webbing", (.85, 0, .3)),
    ("silicone", (.65, 0, .1)), ("chrome", (.12, 1.0, 0)), ("polished", (.14, 1.0, 0)), ("spring", (.16, 1.0, 0)), ("enamel", (.30, 0, 0)), ("6061", (.34, .92, 0)), ("5754", (.42, .92, 0)), ("steel", (.28, 1.0, 0)),
    ("stainless", (.25, 1.0, 0)), ("bronze", (.35, 1.0, 0)), ("acrylic", (.35, 0, 0)),
]
ROLLS = {"rear": "rear_wheel_", "front": "front_wheel_"}       # each wheel is one part: rim, tyre and hub
# The brake unit, from the CAD model. One cam lets one spring pull a tilting bar, and
# the bar pulls both hubs' brake arms through two short cables.
ARM = (.297, .1785, 11.0)                                       # the arms' axis (y, z), and how far they swing
CAM = (.386, .228, 70.0)                                        # the camshaft's axis (y, z), and how far it turns
BAR = .0086                                                     # how far the spring pulls the bar
# Left out of the close-up, so that the brake unit shows.
COVERS = ("chassis", "brake_cover", "cover_screw", "brake_pedal", "pedal_screw", "unit_cable", "release_key", "tray", "body_",
          "mattress", "long_spring", "safety_loop", "wrist_strap", "brake_board")


class Stroller:
    def __init__(self, path):
        d = json.load(open(path))
        self.root = bpy.data.objects.new("stroller", None)
        COL.objects.link(self.root)
        self.parts, self.rest, mats = {}, {}, {}
        steel = material("spokes", "#cfd4d7", .22, 1.0)
        for b in d["bodies"]:
            q = d["shapes"][b["shape"]]
            xyz = np.frombuffer(base64.b64decode(q["positions"]), "<f4").reshape(-1, 3) * .001
            nor = np.frombuffer(base64.b64decode(q["normals"]), "<f4").reshape(-1, 3)
            tri = np.frombuffer(base64.b64decode(q["indices"]), "<u4").reshape(-1, 3)
            name = b["id"].split("#")[-1]
            text = f'{b.get("material") or ""} {name}'.lower()
            fin = next((v for k, v in FINISH if k in text), (.5, 0, 0))
            key = (b.get("color") or "#cccccc", fin)
            if key not in mats:
                mats[key] = material("cad", key[0], fin[0], fin[1], sheen=fin[2])
            ob = mesh(name, xyz.tolist(), tri.tolist(), mats[key], True, self.root)
            ob.data.normals_split_custom_set_from_vertices(nor.tolist())
            m = Matrix([b["matrix"][i:i + 4] for i in (0, 4, 8, 12)]).transposed()      # column by column
            m.translation *= .001
            ob.matrix_local = m
            self.parts[name], self.rest[name] = ob, m
            if "_wheel_" in name:                        # one part in the CAD: cream tyre and rim, bare steel spokes and hub
                ob.data.materials.append(steel)
                shiny = np.zeros(len(tri), np.int32)
                for face, made in zip(q["faces"], b["faces"]):
                    if not {"tyre", "upper_tread", "lower_tread", "rim"} & set(made["features"]):
                        shiny[face["first"]:face["first"] + face["count"]] = 1
                ob.data.polygons.foreach_set("material_index", shiny)
        self.radius = {q: max(self.parts[q + "_wheel_l"].dimensions) / 2 for q in ROLLS}
        self.axis = {q: sum((self.rest[q + "_wheel_l"] @ Vector(c) for c in self.parts[q + "_wheel_l"].bound_box), Vector()) / 8 for q in ROLLS}
        self.top = max((self.rest[n] @ Vector(c)).z for n, o in self.parts.items() for c in o.bound_box)
        print("tyres", {q: round(v, 4) for q, v in self.radius.items()})
        self.light = material("light", TEAL, .4, emit=3)
        self.parts["light_ring"].data.materials[0] = self.light
        self.solid = {n: self.parts[n].data.materials[0] for n in self.parts if n in ("tilt_bar", "brake_arm_l", "brake_arm_r")}
        self.look = None
        self.hot = material("pulled", "#ffa23a", .4, 0, emit=.25)

    def turn(self, name, axis_point, axis, angle, slide=(0, 0, 0)):
        c = Vector(axis_point)
        self.parts[name].matrix_local = (Matrix.Translation(Vector(slide)) @ Matrix.Translation(c) @
                                         Matrix.Rotation(angle, 4, axis) @ Matrix.Translation(-c) @ self.rest[name])

    def set(self, q, shot, seconds):
        for end, names in ROLLS.items():
            r = self.radius[end]
            for n in self.parts:
                if n.startswith(names):
                    c = self.axis[end]     # all four turn about x
                    self.turn(n, c, "X", q["rolled"] / r)
        on = q["brake"]
        for side in "lr":
            self.turn("brake_arm_" + side, (0, *ARM[:2]), "X", math.radians(ARM[2]) * on)
        self.turn("camshaft", (0, *CAM[:2]), "X", -math.radians(CAM[2]) * on)
        self.turn("key_plug", (0, *CAM[:2]), "X", -math.radians(CAM[2]) * on)
        self.turn("motor_claw", (0, *CAM[:2]), "X", -math.radians(40) * on)
        self.parts["tilt_bar"].matrix_local = Matrix.Translation((0, BAR * on, 0)) @ self.rest["tilt_bar"]
        self.turn("lidar_head", (0, 0, .34), "Z", -seconds * 2 * math.pi * 1.3)
        # Touching a material makes Cycles rebuild it, so only when it changes.
        color, power = {"LOCKING": (AMBER, 7), "LOCKED": (AMBER, 7), "FAULT": (RED, 9),
                        "DRIVE": (WHITE, 5)}.get(q["state"], (TEAL, 4))
        look = (shot == "brake", color, q["brake"] > .9)
        if look == self.look:
            return
        self.look = look
        for n, m in self.solid.items():
            self.parts[n].data.materials[0] = self.hot if shot == "brake" and q["brake"] > .9 else m
        for n, ob in self.parts.items():
            if n.startswith(COVERS):
                ob.hide_render = shot == "brake"
        b = self.light.node_tree.nodes["Principled BSDF"].inputs
        b["Base Color"].default_value = b["Emission Color"].default_value = (*color, 1)
        b["Emission Strength"].default_value = power


# ---- shots ------------------------------------------------------------------

CAMS = {  # position, target, lens, f-stop
    "title": ((-2.35, -3.15, .98), (-.42, -.02, .60), 40, 4.0),
    "scan": ((-2.25, 1.85, .82), (.02, .02, .46), 30, 5.6),
    "pass": ((2.65, -4.15, 1.72), (-.05, 1.0, .60), 31, 8.0),
    "approach": ((-2.80, -1.45, 1.30), (.22, 1.32, .62), 29, 8.0),
    "brake": ((.10, .74, .56), (.02, .318, .195), 34, 16.0),
    "release": ((3.05, .95, 1.20), (0, -.25, .72), 27, 6.3),
    "letgo": ((3.75, -3.55, 1.05), (-.10, -3.05, .62), 27, 6.3),
}


def aim(co, cam, shot):
    pos, tgt, lens, fstop = CAMS[shot]
    pos, tgt = Vector(pos), Vector(tgt)
    co.matrix_world = Matrix.Translation(pos) @ (tgt - pos).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    cam.lens, cam.dof.aperture_fstop = lens, fstop
    cam.dof.focus_distance = (tgt - pos).length


SUN = Matrix.Rotation(math.radians(28), 3, "Z") @ Matrix.Rotation(math.radians(50), 3, "X") @ Vector((0, 0, -1))


def moving_points(q, shot, relit):
    """World points whose picture, or shadow, may differ from the empty set."""
    pts = []
    if shot == "brake":
        pts = [Vector((x, y, z)) for x in (-.28, .28) for y in (.23, .42) for z in (.15, .27)]
        return pts + [p + SUN * (p.z / -SUN.z) for p in pts]
    for d in q["people"].values():
        for p, r in ([(d["head"], .16), (d["neck"], .22), (d["chest"], .22), (d["pelvis"], .22)] +
                     [(g[k], .16) for g in d["legs"] for k in ("knee", "ankle")] +
                     [(a[k], .16) for a in d["arms"] for k in ("elbow", "hand")]):
            pts += [Vector(p) + Vector((i * r, j * r, k * r)) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
    if q["rolled"] > 0:
        for y in {-q["rolled"], 0.0 if shot != "letgo" else -q["rolled"]}:
            pts += [Vector((i, y + j, k)) for i in (-.34, .34) for j in (-.58, .80) for k in (0, 1.20)]
    elif relit:                                          # the light ring on the handle
        pts += [Vector((i, .69 + j, 1.04 + k)) for i in (-.07, .07) for j in (-.05, .05) for k in (-.04, .04)]
    out = []
    for p in pts:
        p.z = max(p.z, 0)
        out += [p, p + SUN * (p.z / -SUN.z)]
    return out


def main():
    build_place()
    cad = Stroller(A.cad)
    figs = {n: Figure(n, {"passer": 1.70, "stranger": 1.80, "parent": 1.70}[n]) for n in LOOK}
    cam = bpy.data.cameras.new("cam")
    co = bpy.data.objects.new("cam", cam)
    COL.objects.link(co)
    S.camera = co
    cam.dof.use_dof = True
    cam.clip_start = .01

    S.render.engine = "CYCLES"
    c = S.cycles
    c.device, c.samples, c.use_denoising, c.denoiser = "CPU", A.samples, True, "OPENIMAGEDENOISE"
    c.use_adaptive_sampling, c.adaptive_threshold = True, .05
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transparent_max_bounces = 4, 2, 2, 8
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 4
    r = S.render
    r.use_persistent_data = True
    W, H = r.resolution_x, r.resolution_y = tuple(map(int, A.size.split("x")))
    S.view_settings.view_transform = "AgX"
    S.view_settings.look = "AgX - Medium High Contrast"
    S.view_settings.exposure = .15
    r.image_settings.file_format = "PNG"

    def pose(i):
        q = STORY["frames"][i]
        for n, fig in figs.items():
            on = n in q["people"] and q["shot"] not in ("title", "scan", "brake")
            fig.show(on and not A.plates)
            if on:
                fig.pose(q["people"][n])
        cad.root.location.y = -q["rolled"]
        cad.set(q, q["shot"], i / STORY["fps"])
        aim(co, cam, q["shot"])
        bpy.context.view_layer.update()
        return q

    first = {}
    for i, q in enumerate(STORY["frames"]):
        first.setdefault(q["shot"], i)
    want = A.shots.split(",") if A.shots else list(CAMS)

    if A.plates:
        for shot in want:
            pose(first[shot])
            if shot == "release":
                cad.root.location.y = 0
            for n, ob in cad.parts.items():              # there it rolls through an empty square
                gone = shot == "letgo" or shot == "brake" and n.startswith(COVERS)
                ob.hide_render = ob.hide_viewport = gone          # in the picture, and for the depth rays
            r.filepath = str(OUT / f"plate_{shot}.png")
            bpy.ops.render.render(write_still=True)
            # Depth, from rays rather than a pass: exact, and no compositor needed.
            dg = bpy.context.evaluated_depsgraph_get()
            m, w, h = co.matrix_world.copy(), 960, 540
            f = cam.lens / cam.sensor_width * w
            o, turn, z = m.translation, m.to_3x3(), np.full((h, w), 1e3, np.float32)
            for y in range(h):
                for x in range(w):
                    d = turn @ Vector(((x + .5 - w / 2) / f, (h / 2 - y - .5) / f, -1))
                    hit, loc, *_ = S.ray_cast(dg, o, d)
                    if hit:
                        z[y, x] = (loc - o).length / d.length
            np.save(OUT / f"depth_{shot}.npy", z)
            json.dump(dict(matrix=[list(row) for row in m], f=cam.lens / cam.sensor_width),
                      open(OUT / f"camera_{shot}.json", "w"))
        return

    pi, pn = map(int, A.part.split("/"))
    todo = [i for i, q in enumerate(STORY["frames"]) if q["shot"] in want and q["shot"] not in ("title", "scan") and q["k"] % A.step == 0]
    todo = list(map(int, A.frames.split(","))) if A.frames else todo[pi::pn]
    for i in todo:
        path = OUT / f"{i:05d}.png"
        if path.exists():
            continue
        q = pose(i)
        r.use_border = r.use_crop_to_border = True
        inv, f = co.matrix_world.inverted(), cam.lens / cam.sensor_width
        uv = []
        for p in moving_points(q, q["shot"], q["state"] != STORY["frames"][first[q["shot"]]]["state"]):
            v = inv @ p
            if v.z < -.02:
                uv.append((.5 + f * v.x / -v.z, .5 + f * v.y / -v.z * W / H))
        m = 14 / W
        x0, x1 = min(u for u, _ in uv) - m, max(u for u, _ in uv) + m
        y0, y1 = min(v for _, v in uv) - m, max(v for _, v in uv) + m
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, 1), min(y1, 1)
        if x1 - x0 < .01 or y1 - y0 < .01:
            continue
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = x0, x1, y0, y1
        r.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        # Blender rounds the patch its own way, so keep the corner it used.
        json.dump([round(r.border_min_x * W), round((1 - r.border_max_y) * H)], open(path.with_suffix(".json"), "w"))


if __name__ == "__main__":
    main()
