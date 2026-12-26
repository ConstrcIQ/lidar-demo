"""Renders the film's pictures with Blender, from story.json and the CAD model.

python render.py story.json stroller.json OUT_DIR [--shots pin,held] [--plates]
                 [--size 1280x720] [--samples 12]

There is no GPU here, so nothing is rendered twice. Every camera is locked off;
the slow push-ins are made in compose.py. --plates renders each shot's empty set once, with its
depth; the normal run then renders only the patch around whatever moves, shadows
included. compose.py puts the patches back and draws the scan on top.
stroller.json is the CAD model as the 3D Builds page exports it with --built:
every part's mesh, colour, material and joints, in mm, with the lock's cams at 0.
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


# ---- place ------------------------------------------------------------------

def build_place():
    w = bpy.data.worlds.new("sky")
    S.world = w
    w.use_nodes = True
    n, l = w.node_tree.nodes, w.node_tree.links
    sky = n.new("ShaderNodeTexSky")
    for attr, v in (("sun_disc", False), ("sun_elevation", math.radians(34)),
                    ("sun_rotation", math.radians(215)), ("altitude", 50)):
        if hasattr(sky, attr):
            setattr(sky, attr, v)
    warm = n.new("ShaderNodeHueSaturation")                 # less blue in the shade
    warm.inputs["Saturation"].default_value = 0.55
    l.new(sky.outputs[0], warm.inputs["Color"])
    l.new(warm.outputs[0], n["Background"].inputs[0])
    n["Background"].inputs[1].default_value = 0.17

    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.angle, sun.color = 4.6, math.radians(1.4), (1.0, 0.86, 0.68)
    so = bpy.data.objects.new("sun", sun)
    so.rotation_euler = (math.radians(50), 0, math.radians(28))
    COL.objects.link(so)

    g = material("paving", "#b9b2a6", 0.85)
    n, l = g.node_tree.nodes, g.node_tree.links
    tc, br, no, bu, mx = (n.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeTexBrick",
                                             "ShaderNodeTexNoise", "ShaderNodeBump", "ShaderNodeMixRGB"))
    br.inputs["Color1"].default_value = (*lin("#c2baac"), 1)
    br.inputs["Color2"].default_value = (*lin("#afa798"), 1)
    br.inputs["Mortar"].default_value = (*lin("#7f786c"), 1)
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.006
    br.inputs["Brick Width"].default_value, br.inputs["Row Height"].default_value = 0.8, 0.4
    no.inputs["Scale"].default_value = 9.0
    no.inputs["Detail"].default_value = 6.0
    mx.blend_type, mx.inputs[0].default_value = "MULTIPLY", 0.22
    bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = 0.35, 0.004
    l.new(tc.outputs["Object"], br.inputs["Vector"])
    l.new(tc.outputs["Object"], no.inputs["Vector"])
    l.new(br.outputs["Color"], mx.inputs[1])
    l.new(no.outputs["Color"], mx.inputs[2])
    l.new(mx.outputs[0], n["Principled BSDF"].inputs["Base Color"])
    l.new(br.outputs["Fac"], bu.inputs["Height"])
    bu.invert = True
    l.new(bu.outputs[0], n["Principled BSDF"].inputs["Normal"])
    mesh("ground", [(-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0)], [(0, 1, 2, 3)], g, False)

    stone = material("stone", "#a39a8b", 0.9)
    leaf = material("leaf", "#5d7a3c", 0.75)
    leaf2 = material("leaf2", "#7a8f45", 0.75)
    bark = material("bark", "#6b5846", 0.9)
    wood = material("wood", "#a9794c", 0.55)
    iron = material("iron", "#3b4245", 0.45, 0.8)

    for m, dark, light in ((leaf, "#3f5a28", "#7f9c4c"), (leaf2, "#5c7431", "#9db35c")):
        n, l = m.node_tree.nodes, m.node_tree.links
        no, cr, bu = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeValToRGB"), n.new("ShaderNodeBump")
        tc = n.new("ShaderNodeTexCoord")
        no.inputs["Scale"].default_value, no.inputs["Detail"].default_value = 14.0, 8.0
        cr.color_ramp.elements[0].color, cr.color_ramp.elements[1].color = (*lin(dark), 1), (*lin(light), 1)
        cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = .38, .64
        bu.inputs["Strength"].default_value, bu.inputs["Distance"].default_value = .8, .05
        l.new(tc.outputs["Object"], no.inputs["Vector"])
        l.new(no.outputs["Fac"], cr.inputs["Fac"])
        l.new(cr.outputs["Color"], n["Principled BSDF"].inputs["Base Color"])
        l.new(no.outputs["Fac"], bu.inputs["Height"])
        l.new(bu.outputs[0], n["Principled BSDF"].inputs["Normal"])

    def bush(x, y, z, r, mat, flat=1.0):
        ob = ball("leafs", r, mat, 5, (1, 1, flat))
        ob.location = (x, y, z)
        ob.rotation_euler = (random.random() * 6, random.random() * 6, random.random() * 6)
        t = bpy.data.textures.new("t", "CLOUDS")
        t.noise_scale = 0.22
        d = ob.modifiers.new("d", "DISPLACE")
        d.texture, d.strength, d.texture_coords = t, r * 0.55, "GLOBAL"
        return ob

    x0, y0, x1, _ = STORY["scenery"]["wall"]
    box("wall", x0 - 14, y0 - 0.4, 0, x1 + 14, y0, 0.62, stone, 0.02)
    for i in range(46):
        bush(-22 + i, y0 - 0.55 + random.uniform(-0.1, 0.1), 0.85, random.uniform(0.55, 0.75),
             random.choice((leaf, leaf2)), 0.9)
    for i in range(60):                                          # far tree line
        a = math.pi * 2 * i / 60
        r = random.uniform(24, 34)
        bush(r * math.cos(a), r * math.sin(a), random.uniform(1.2, 2.6), random.uniform(2.6, 4.4),
             random.choice((leaf, leaf2)))
    for x, y in STORY["scenery"]["trees"]:
        loft("trunk", [(0, .17, .17, 0), (.12, .135, .135, 0), (1.2, .12, .12, 0), (2.6, .10, .10, 0)], bark).location = (x, y, 0)
        for _ in range(9):
            bush(x + random.gauss(0, .55), y + random.gauss(0, .55), random.uniform(2.6, 4.0),
                 random.uniform(.6, .95), random.choice((leaf, leaf2)))
        ring = loft("bed", [(0, .52, .52, 0), (.05, .52, .52, 0), (.05, .44, .44, 0), (.02, .44, .44, 0)], stone, caps=False)
        ring.location = (x, y, 0)
    bx, by = STORY["scenery"]["bench"]
    for s in (-.65, .65):
        box("leg", bx - .20, by + s - .03, 0, bx + .20, by + s + .03, .42, iron)
        box("back", bx - .26, by + s - .03, .40, bx - .20, by + s + .03, .86, iron)
    for i in range(4):
        box("slat", bx - .20 + i * .105, by - .9, .42, bx - .11 + i * .105, by + .9, .455, wood)
    for i in range(3):
        box("slat", bx - .20, by - .9, .54 + i * .12, bx - .17, by + .9, .63 + i * .12, wood)
    lx, ly = STORY["scenery"]["lamp"]
    loft("lamp", [(0, .11, .11, 0), (.05, .11, .11, 0), (.07, .05, .05, 0), (3.4, .035, .035, 0)], iron).location = (lx, ly, 0)
    ball("globe", .17, material("globe", "#f4efe2", .3, emit=.4)).location = (lx, ly, 3.5)


# ---- people -----------------------------------------------------------------

LOOK = {  # jacket, trousers, shoes, skin, hair
    "passer": ("#8d9a6b", "#4a4f57", "#e6e1d6", "#c99a78", "#5a4030"),
    "stranger": ("#c98b3c", "#3f4654", "#2e2b2a", "#dcb08e", "#2f2621"),
    "parent": ("#2f7f86", "#d2c4a8", "#8a5a3c", "#8d5f42", "#241c1a"),
}


class Figure:
    def __init__(self, name, h=1.72):
        jacket, trousers, shoes, skin, hair = (
            material(f"{name}{i}", c, r, sheen=s) for i, (c, r, s) in enumerate(zip(
                LOOK[name], (.85, .85, .5, .55, .7), (.4, .3, 0, 0, .3))))
        k, self.p, self.h = h / 1.72, {}, h
        P = self.p

        def limb(key, L, prof, mat):
            P[key] = loft(name + key, [(-L * u * k, a * k, b * k, d * k) for u, a, b, d in prof], mat, 24)
        for s in "LR":
            limb("thigh" + s, .42, [(-.06, .060, .066, 0), (0, .084, .090, 0), (.25, .083, .088, 0),
                                    (.6, .070, .073, 0), (.9, .060, .062, 0), (1.03, .056, .058, 0)], trousers)
            limb("shin" + s, .42, [(-.06, .052, .054, 0), (.02, .060, .062, 0), (.3, .062, .068, -.008),
                                   (.65, .056, .060, 0), (.90, .058, .064, .004), (.95, .056, .062, .004)], trousers)
            limb("upper" + s, .30, [(-.062, .022, .024, 0), (-.048, .038, .040, 0), (-.02, .052, .054, 0), (.12, .057, .059, 0),
                                    (.6, .049, .051, 0), (1.05, .045, .047, 0)], jacket)
            limb("fore" + s, .27, [(-.06, .036, .038, 0), (.02, .047, .049, 0), (.4, .045, .047, 0),
                                   (.93, .036, .038, 0), (.95, .030, .032, 0)], jacket)
            P["hand" + s] = loft(name + "hand", [(.02, .020, .024, 0), (-.03, .022, .036, 0), (-.08, .021, .042, .004),
                                                 (-.13, .018, .036, .010), (-.165, .010, .020, .014)], skin, 20)
            for q, r, m in (("kneeB", .061, trousers), ("elbowB", .047, jacket)):
                P[q + s] = ball(name + q, r * k, m)
            shoe = [(-.085, .030, .020, 0), (-.075, .038, .034, 0), (-.02, .041, .046, 0), (.05, .043, .038, -.008),
                    (.12, .048, .027, -.018), (.165, .043, .021, -.023), (.19, .024, .013, -.029)]
            ob = loft(name + "shoe", [(z, a, b, d) for z, a, b, d in shoe], shoes, 24, 2.6)
            sole = loft(name + "sole", [(z, a * 1.06, .010, -.040) for z, a, b, d in shoe], material("sole", "#efeae0", .7), 24, 3)
            sole.parent = ob
            P["shoe" + s] = ob
        P["hips"] = loft(name + "hips", [(-.10, .09, .075, 0), (-.05, .150, .110, 0), (.02, .158, .112, 0), (.06, .146, .098, 0), (.12, .130, .080, 0)], trousers, 32, 2.3)
        P["torso"] = loft(name + "torso", [(z * k, a * k, b * k, d) for z, a, b, d in (
            (-.52, .165, .122, 0), (-.50, .172, .128, 0), (-.36, .164, .120, 0), (-.22, .176, .124, 0), (-.10, .186, .122, 0),
            (-.035, .176, .104, 0), (.005, .128, .080, 0), (.030, .070, .062, 0), (.050, .058, .058, 0), (.058, .050, .050, 0))], jacket, 36, 2.35)
        P["neck"] = loft(name + "neck", [(-.04, .050, .052, 0), (.10, .046, .050, .006)], skin, 20)
        P["head"] = loft(name + "head", [(-.115, .020, .030, .030), (-.105, .042, .050, .024), (-.06, .062, .078, .012), (0, .074, .093, .004),
                                         (.05, .077, .098, 0), (.09, .070, .088, -.002), (.12, .046, .058, -.004), (.133, .012, .016, -.004)], skin, 32)
        P["hair"] = loft(name + "hair", [(-.045, .060, .055, -.044), (0, .078, .078, -.022), (.05, .084, .098, -.010), (.095, .077, .096, -.006),
                                         (.13, .050, .062, -.006), (.146, .012, .016, -.006)], hair, 32)
        for o in P.values():
            if o.name.startswith(name + "torso") or "hips" in o.name:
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
        P["torso"].matrix_world = body(d["neck"], d["lean"], d["twist"])
        P["neck"].matrix_world = body(Vector(d["neck"]) + up * .01, d["lean"])
        for q in ("head", "hair"):
            P[q].matrix_world = body(d["head"], d["lean"] * .5)


# ---- stroller ---------------------------------------------------------------

FINISH = [  # by what the CAD says a part is made of: roughness, metallic, sheen
    ("rubber", (.85, 0, 0)), ("canvas", (.92, 0, .5)), ("cotton", (.92, 0, .5)), ("webbing", (.85, 0, .3)),
    ("silicone", (.65, 0, .1)), ("6061", (.34, .92, 0)), ("5754", (.42, .92, 0)), ("steel", (.28, 1.0, 0)),
    ("stainless", (.25, 1.0, 0)), ("bronze", (.35, 1.0, 0)), ("acrylic", (.35, 0, 0)),
]
ROLLS = {"rear": (("rear_wheel", "rear_tyre", "lock_disc", "hub_cap", "rear_bearing"), .125),
         "front": (("front_wheel", "front_tyre", "front_bearing"), .090)}
PIN_TRAVEL = .009


class Stroller:
    def __init__(self, path):
        d = json.load(open(path))
        self.root = bpy.data.objects.new("stroller", None)
        COL.objects.link(self.root)
        self.parts, self.rest, mats = {}, {}, {}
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
        self.light = material("light", TEAL, .4, emit=3)
        self.parts["light_ring"].data.materials[0] = self.light
        self.ghost = material("ghost", "#b9ad97", .25, alpha=.13)
        self.solid = {n: self.parts[n].data.materials[0] for n in self.parts 
                      if n.startswith(("lock_housing", "rear_knuckle", "lock_pin", "gearmotor"))}
        self.look = None
        self.pin_hot = material("pin", "#ffb347", .3, .6, emit=.35)

    def turn(self, name, axis_point, axis, angle, slide=(0, 0, 0)):
        c = Vector(axis_point)
        self.parts[name].matrix_local = (Matrix.Translation(Vector(slide)) @ Matrix.Translation(c) @
                                         Matrix.Rotation(angle, 4, axis) @ Matrix.Translation(-c) @ self.rest[name])

    def set(self, q, shot, seconds):
        for names, r in ROLLS.values():
            for n in self.parts:
                if n.startswith(names):
                    c = self.rest[n].translation
                    self.turn(n, c, "X", q["rolled"] / r)
        for side, sg in (("l", 1), ("r", -1)):
            for n in ("lock_pin_", "knob_", "lock_spring_", "pin_magnet_"):
                self.turn(n + side, (0, 0, 0), "X", 0, (sg * PIN_TRAVEL * q["pin"], 0, 0))
            self.turn("lock_cam_" + side, (sg * .155, .380, .125), "Y", sg * math.pi * q["pin"])
            self.parts["disc_guard_" + side].hide_render = shot == "pin"
        self.turn("lidar_head", (0, 0, .27), "Z", -seconds * 2 * math.pi * 1.3)
        # Touching a material makes Cycles rebuild it, so only when it changes.
        color, power = {"LOCKING": (AMBER, 7), "LOCKED": (AMBER, 7), "FAULT": (RED, 9),
                        "DRIVE": (WHITE, 5)}.get(q["state"], (TEAL, 4))
        look = (shot == "pin", color)
        if look == self.look:
            return
        self.look = look
        for n, m in self.solid.items():
            see = self.pin_hot if n.startswith("lock_pin") else self.ghost
            self.parts[n].data.materials[0] = see if shot == "pin" else m
        b = self.light.node_tree.nodes["Principled BSDF"].inputs
        b["Base Color"].default_value = b["Emission Color"].default_value = (*color, 1)
        b["Emission Strength"].default_value = power


# ---- shots ------------------------------------------------------------------

CAMS = {  # position, target, lens, f-stop
    "title": ((-2.35, -3.15, .98), (-.42, -.02, .60), 40, 4.0),
    "scan": ((-1.95, 1.60, .70), (.05, -.05, .29), 32, 5.6),
    "pass": ((2.65, -4.15, 1.72), (-.05, 1.0, .60), 31, 8.0),
    "approach": ((-2.80, -1.45, 1.30), (.22, 1.32, .62), 29, 8.0),
    "pin": ((.088, .590, .247), (.202, .367, .122), 40, 13.0),
    "held": ((-2.80, -.35, 1.32), (0, .80, .90), 32, 5.6),
    "release": ((3.05, .95, 1.20), (0, -.25, .72), 27, 6.3),
}


def aim(co, cam, shot):
    pos, tgt, lens, fstop = CAMS[shot]
    pos, tgt = Vector(pos), Vector(tgt)
    co.matrix_world = Matrix.Translation(pos) @ (tgt - pos).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    cam.lens, cam.dof.aperture_fstop = lens, fstop
    cam.dof.focus_distance = (tgt - pos).length


SUN = Matrix.Rotation(math.radians(28), 3, "Z") @ Matrix.Rotation(math.radians(50), 3, "X") @ Vector((0, 0, -1))


def moving_points(q, shot):
    """World points whose picture, or shadow, may differ from the empty set."""
    pts = []
    if shot == "pin":
        return [Vector((x, y, z)) for x in (.085, .222) for y in (.350, .420) for z in (.098, .152)]
    for d in q["people"].values():
        for p, r in ([(d["head"], .16), (d["neck"], .22), (d["chest"], .22), (d["pelvis"], .22)] +
                     [(g[k], .16) for g in d["legs"] for k in ("knee", "ankle")] +
                     [(a[k], .16) for a in d["arms"] for k in ("elbow", "hand")]):
            pts += [Vector(p) + Vector((i * r, j * r, k * r)) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
    if q["rolled"] > 0:
        y = -q["rolled"]
        pts += [Vector((i, y + j, k)) for i in (-.32, .32) for j in (-.50, .66) for k in (0, 1.10)]
        pts += [Vector((i, j, k)) for i in (-.32, .32) for j in (-.50, .66) for k in (0, 1.10)]
    elif shot != "title":
        pts += [Vector((i, .59 + j, 1.03 + k)) for i in (-.07, .07) for j in (-.05, .05) for k in (-.04, .04)]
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
            on = n in q["people"] and q["shot"] not in ("title", "scan", "pin")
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
        for p in moving_points(q, q["shot"]):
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
