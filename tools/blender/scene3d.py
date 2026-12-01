"""Blender script: builds and renders one 3D Short from a job file.

Runs inside Blender (Windows, macOS or Linux), headless:

    blender -b -P scene3d.py -- --job job.json --output out.mp4
    blender -b -P scene3d.py -- --job job.json --still 45 --png frame.png   (one preview frame)

The job (written by the pipeline) lists the storyboard scenes and the spoken
words. Everything on screen is original, built from primitives: a round
mascot ("Dot") that hops, blinks and lip-syncs to the narration, a 3D icon,
extruded headline text, floating particles and an orbiting camera. Captions
and audio are added afterwards by the pipeline, so this clip is video only.

Every frame is computed from the time alone (no stored state), so frames
can be rendered in any order and the result is reproducible.
"""
import bisect
import json
import math
import os
import random
import re
import sys
import time

import bpy
import bmesh

FLOOR_Z = -1.15          # world height of the floor
TARGET_Z = 1.8           # camera target height
FONT_CANDIDATES = [
    "C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Impact.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


# ----------------------------------------------------------------- maths
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def back(x):
    x = clamp(x)
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def lerp(a, b, k):
    return a + (b - a) * k


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def mix(a, b, k):
    return tuple(lerp(x, y, k) for x, y in zip(a, b))


# ----------------------------------------------------------- scene helpers
SC = None  # the Blender scene


def link(o):
    SC.collection.objects.link(o)
    return o


def empty(name, parent=None, loc=(0, 0, 0)):
    o = link(bpy.data.objects.new(name, None))
    o.parent, o.location = parent, loc
    return o


def material(rgb, emit=0.0, rough=0.5, metallic=0.0):
    m = bpy.data.materials.new("m")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    lin = tuple(v ** 2.2 for v in rgb)
    b.inputs["Base Color"].default_value = (*lin, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    if emit:
        b.inputs["Emission Color"].default_value = (*lin, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def prim(kind, mat, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), parent=None, flat=False, **kw):
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=kw.get("seg", 32), ring_count=kw.get("rings", 16), radius=1)
    elif kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=2)
    elif kind == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=kw.get("seg", 40), radius=1, depth=2)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(vertices=kw.get("seg", 40), radius1=1, radius2=0, depth=2)
    elif kind == "torus":
        bpy.ops.mesh.primitive_torus_add(major_radius=1, minor_radius=kw.get("minor", 0.07), major_segments=64, minor_segments=12)
    o = bpy.context.active_object
    for c in list(o.users_collection):
        c.objects.unlink(o)
    link(o)
    if not flat:
        o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    o.data.materials.append(mat)
    if kw.get("bevel"):
        md = o.modifiers.new("b", "BEVEL")
        md.width, md.segments = kw["bevel"], 5
    o.parent, o.location, o.scale, o.rotation_euler = parent, loc, scale, rot
    if kw.get("name"):
        o.name = kw["name"]
    return o


def prism(pts, depth, mat, parent=None, loc=(0, 0, 0), scale=1.0, rot=(0, 0, 0)):
    """Extrude a 2D outline (x, z points, seen from the camera) into a 3D slab."""
    n = len(pts)
    verts = [(x * scale, -depth / 2, z * scale) for x, z in pts] + [(x * scale, depth / 2, z * scale) for x, z in pts]
    faces = [list(range(n)), list(range(2 * n - 1, n - 1, -1))]
    faces += [[i, (i + 1) % n, (i + 1) % n + n, i + n] for i in range(n)]
    me = bpy.data.meshes.new("prism")
    me.from_pydata(verts, [], faces)
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = link(bpy.data.objects.new("prism", me))
    o.parent, o.location, o.rotation_euler = parent, loc, rot
    return o


def rounded_rect(w, h, r, seg=8):
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90 * k / seg)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


FONT = None


def text(body, size, mat, parent=None, loc=(0, 0, 0), extrude=0.07):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body, cu.size = body, size
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.extrude, cu.bevel_depth, cu.bevel_resolution = extrude, 0.012, 2
    cu.space_line = 0.95
    if FONT:
        cu.font = FONT
    cu.materials.append(mat)
    o = link(bpy.data.objects.new("t", cu))
    o.parent, o.location, o.rotation_euler = parent, loc, (math.pi / 2, 0, 0)
    return o


def wrap_fit(body, max_w=7.2, sizes=(1.5, 1.3, 1.1, 0.95, 0.82, 0.7), max_lines=3):
    words = body.split()
    for size in sizes:
        per = max(4, int(max_w / (0.56 * size)))
        lines, cur = [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if len(trial) <= per or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and max(len(x) for x in lines) <= per + 2:
            return "\n".join(lines), size
    return "\n".join(lines[:max_lines]), sizes[-1]


def count_up(number, k):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", number or "")
    if not m or k >= 1:
        return number
    raw = m.group(0).replace(",", "")
    dec = len(raw.split(".")[1]) if "." in raw else 0
    cur = float(raw) * ease_out(k)
    shown = f"{cur:,.{dec}f}" if "," in number else f"{cur:.{dec}f}"
    return number[:m.start()] + shown + number[m.end():]


# ------------------------------------------------------------------ icons
def build_icon(name, P, parent):
    """A 3D icon about 2 units across, centred on `parent`. Returns an animation function f(t)."""
    A, B, T = P["accent"], P["secondary"], P["text"]
    ma, mb, mt = material(A, 0.25, 0.35), material(B, 0.25, 0.35), material(T, 0.1, 0.4)
    dark = material((0.06, 0.06, 0.1), 0.0, 0.5)
    anim = lambda t: None  # noqa: E731
    if name == "planet":
        prim("sphere", ma, scale=(0.85,) * 3, parent=parent)
        prim("sphere", mb, loc=(-0.3, -0.75, 0.35), scale=(0.2, 0.1, 0.16), parent=parent)
        prim("torus", mb, scale=(1.45, 1.45, 0.55), rot=(math.radians(16), math.radians(-18), 0), parent=parent, minor=0.09)
        moon = prim("sphere", mt, scale=(0.2,) * 3, parent=parent)

        def anim(t):
            moon.location = (1.5 * math.cos(t * 1.6), 0.9 * math.sin(t * 1.6), 0.35 * math.sin(t * 1.6))
    elif name == "star":
        pts = [((1.0 if i % 2 == 0 else 0.45) * math.cos(math.radians(90 + i * 36)),
                (1.0 if i % 2 == 0 else 0.45) * math.sin(math.radians(90 + i * 36))) for i in range(10)]
        prism(pts, 0.4, ma, parent, scale=1.1)
    elif name == "atom":
        prim("sphere", ma, scale=(0.32,) * 3, parent=parent)
        for th in (0, 60, 120):
            prim("torus", mb, scale=(1.4, 0.55, 1.4), rot=(math.radians(90), math.radians(th), 0), parent=parent, minor=0.04)
        es = [prim("sphere", mt, scale=(0.1,) * 3, parent=parent) for _ in range(3)]

        def anim(t):
            for k, e in enumerate(es):
                a, th = t * 2.2 + k * 2.1, math.radians(k * 60)
                x, z = 1.4 * math.cos(a), 0.55 * math.sin(a)
                e.location = (x * math.cos(th) - z * math.sin(th), 0, x * math.sin(th) + z * math.cos(th))
    elif name == "drop":
        prim("sphere", mb, loc=(0, 0, -0.3), scale=(0.62,) * 3, parent=parent)
        prim("cone", mb, loc=(0, 0, 0.42), scale=(0.575, 0.575, 0.62), parent=parent)
        prim("sphere", mt, loc=(-0.25, -0.5, -0.2), scale=(0.1, 0.06, 0.18), parent=parent)
    elif name == "leaf":
        pts = [(-1 + 2 * i / 24, 0.5 * math.sin(math.pi * i / 24)) for i in range(25)] + \
              [(-1 + 2 * i / 24, -0.5 * math.sin(math.pi * i / 24)) for i in range(23, 0, -1)]
        c, s = math.cos(math.radians(40)), math.sin(math.radians(40))
        prism([(x * c - z * s, x * s + z * c) for x, z in pts], 0.3, ma, parent, scale=1.15)
        prim("cube", mt, loc=(-0.6, -0.17, -0.7), scale=(0.05, 0.04, 0.4), rot=(0, math.radians(40), 0), parent=parent)
    elif name == "bolt":
        prism([(0.25, 1.1), (-0.65, -0.05), (-0.08, -0.05), (-0.35, -1.1), (0.65, 0.2), (0.08, 0.2)], 0.4, ma, parent)
    elif name == "clock":
        prim("cylinder", mt, scale=(1.0, 1.0, 0.14), rot=(math.radians(90), 0, 0), parent=parent)
        prim("torus", ma, scale=(1.0, 1.0, 1.0), rot=(math.radians(90), 0, 0), loc=(0, -0.1, 0), parent=parent, minor=0.1)
        hm = empty("hm", parent, (0, -0.2, 0))
        hh = empty("hh", parent, (0, -0.2, 0))
        prim("cube", dark, loc=(0, 0, 0.36), scale=(0.05, 0.03, 0.36), parent=hm)
        prim("cube", dark, loc=(0, 0, 0.24), scale=(0.06, 0.03, 0.24), parent=hh)
        prim("sphere", ma, loc=(0, -0.2, 0), scale=(0.09, 0.05, 0.09), parent=parent)

        def anim(t):
            hm.rotation_euler = (0, -t * 2.1, 0)
            hh.rotation_euler = (0, -t * 0.18, 0)
    elif name == "heart":
        pts = [(16 * math.sin(a) ** 3 / 17, (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 17)
               for a in (2 * math.pi * i / 64 for i in range(64))]
        h = prism(pts, 0.6, mb, parent, scale=1.15)
        h.modifiers.new("b", "BEVEL").width = 0.06

        def anim(t):
            parent.scale = (1 + 0.08 * max(0, math.sin(t * 6)) ** 2,) * 3  # heartbeat
    elif name == "eye":
        prim("sphere", mt, scale=(1.25, 0.55, 0.8), parent=parent)
        iris = prim("sphere", ma, loc=(0, -0.42, 0), scale=(0.5, 0.2, 0.5), parent=parent)
        pup = prim("sphere", dark, loc=(0, -0.58, 0), scale=(0.24, 0.1, 0.24), parent=parent)

        def anim(t):
            dx = 0.28 * math.sin(t * 1.3)
            iris.location.x, pup.location.x = dx, dx * 1.1
    elif name == "mountain":
        prim("cone", mb, loc=(-0.5, 0, -0.2), scale=(0.95, 0.95, 0.9), parent=parent, flat=True, seg=5)
        prim("cone", ma, loc=(0.55, 0.1, -0.45), scale=(0.7, 0.7, 0.65), parent=parent, flat=True, seg=5)
        prim("cone", mt, loc=(-0.5, -0.0, 0.46), scale=(0.34, 0.34, 0.24), parent=parent, flat=True, seg=5)
    elif name == "wave":
        bars = [prim("cube", ma if i % 2 else mb, loc=(-1.2 + 0.6 * i, 0, 0), scale=(0.22, 0.22, 0.5), parent=parent, bevel=0.2)
                for i in range(5)]

        def anim(t):
            for i, b in enumerate(bars):
                h = 0.3 + 0.8 * abs(math.sin(t * 3.2 + i * 0.95))
                b.scale.z, b.location.z = h, h - 0.9
    else:  # question
        prim("sphere", ma, scale=(1.0, 0.55, 1.0), parent=parent)
        text("?", 2.2, dark, parent, (0, -0.58, -0.05), extrude=0.12)
    return anim


# ------------------------------------------------------------- the mascot
class Dot:
    """The round mascot. Hops, squashes, blinks, wiggles its antenna and moves its mouth with the words."""

    def __init__(self, P, starts, ends):
        self.starts, self.ends = starts, ends
        body = material(P["mascot"], 0.08, 0.35)
        white, dark = material((1, 1, 1), 0.7, 0.3), material((0.07, 0.07, 0.1), 0, 0.5)
        pink, mouthm = material((1.0, 0.55, 0.65), 0.2, 0.5), material((0.35, 0.08, 0.14), 0, 0.5)
        self.root = empty("dot")
        self.hop = empty("dot_hop", self.root)
        self.body = empty("dot_body", self.hop)
        b = self.body
        prim("sphere", body, scale=(1, 1, 1), parent=b, name="dot_shell")
        prim("sphere", material(mix(P["mascot"], (1, 1, 1), 0.45), 0.3, 0.3), loc=(-0.4, -0.78, 0.55), scale=(0.2, 0.08, 0.12), rot=(0, math.radians(-30), 0), parent=b)
        self.eyes = [prim("sphere", white, loc=(x, -0.88, 0.22), scale=(0.21, 0.12, 0.27), parent=b, name=f"dot_eye_{n}") for x, n in ((-0.36, "L"), (0.36, "R"))]
        self.pupils = [prim("sphere", dark, loc=(x, -0.97, 0.22), scale=(0.1, 0.06, 0.14), parent=b, name=f"dot_pupil_{n}") for x, n in ((-0.36, "L"), (0.36, "R"))]
        for x in (-0.33, 0.39):
            prim("sphere", white, loc=(x, -1.02, 0.3), scale=(0.035, 0.03, 0.035), parent=b)
        for x in (-0.62, 0.62):
            prim("sphere", pink, loc=(x, -0.74, -0.12), scale=(0.14, 0.05, 0.09), parent=b)
        self.mouth = prim("sphere", mouthm, loc=(0, -0.94, -0.3), scale=(0.2, 0.06, 0.04), parent=b, name="dot_mouth")
        self.arms = []
        for s in (-1, 1):
            piv = empty("dot_arm_L" if s < 0 else "dot_arm_R", b, (s * 0.95, 0, 0.05))
            prim("sphere", body, loc=(s * 0.1, 0, -0.34), scale=(0.16, 0.16, 0.4), parent=piv)
            self.arms.append(piv)
        prim("cylinder", dark, loc=(0, 0, 1.12), scale=(0.035, 0.035, 0.16), parent=b)
        self.ant = empty("dot_antenna", b, (0, 0, 1.28))
        prim("sphere", material(P["accent"], 2.5, 0.3), loc=(0, 0, 0.12), scale=(0.13, 0.13, 0.13), parent=self.ant)

    def speaking(self, t):
        i = bisect.bisect_right(self.starts, t) - 1
        return i >= 0 and t < self.ends[i] + 0.05

    def update(self, t, x, z, scale, wave):
        r = self.root
        r.location, r.scale = (x, 0, z), (scale,) * 3
        r.rotation_euler = (0, 0, 0.18 * math.sin(t * 1.3))
        p = (t / 0.72) % 1
        air = 4 * p * (1 - p)
        near = min(p, 1 - p)
        sq = math.exp(-(near / 0.07) ** 2)
        sz = 1 - 0.2 * sq + 0.1 * air
        sxy = 1 / math.sqrt(sz)
        self.hop.location.z = 0.6 * air
        self.body.scale = (sxy, sxy, sz)
        self.body.location.z = sz - 1  # keeps the feet on the floor while squashing
        self.body.rotation_euler = (0, 0.06 * math.sin(t * 2.0), 0)
        blink = 0.1 if (t % 3.1) < 0.12 else 1.0
        for e in self.eyes:
            e.scale.z = 0.27 * blink
        for k, pu in enumerate(self.pupils):
            pu.location.x = (-0.36, 0.36)[k] + 0.04 * math.sin(t * 0.8)
            pu.scale.z = 0.14 * blink
        open_ = 0.5 + 0.5 * abs(math.sin(t * 22)) if self.speaking(t) else 0.0
        self.mouth.scale = (0.2 - 0.04 * open_, 0.06, 0.035 + 0.17 * open_)
        ang = 0.25 + 0.2 * air
        wv = (1.0 + 0.55 * math.sin(t * 11)) if wave else 0.0
        self.arms[0].rotation_euler = (0, ang + 0.0, 0)
        self.arms[1].rotation_euler = (0, -(ang + wv), 0)
        self.ant.rotation_euler = (0.25 * math.sin(t * 5), 0.25 * math.cos(t * 4), 0)


# ----------------------------------------------------------- scene content
def build_scene(i, spec, P, dyn_out):
    """Create one storyboard scene under its own root. Returns the root; animation callbacks go in dyn_out."""
    root = empty(f"scene{i}", loc=(0, 0, TARGET_Z))
    tpl, emph = spec.get("template", "icon"), (spec.get("emphasis") or "").strip()
    ma, mt = material(P["accent"], 0.5, 0.4), material(P["text"], 0.6, 0.4)
    dark = material((0.08, 0.08, 0.12), 0.1, 0.5)

    def icon(loc, scale):
        holder = empty("icon", root, loc)
        holder.scale = (scale,) * 3
        inner = empty("icon_spin", holder)
        fn = build_icon(spec.get("icon", "star"), P, inner)
        phase = i * 1.7

        def dyn(t, local):
            inner.rotation_euler = (0, 0, 0.35 * math.sin(t * 0.9 + phase))
            holder.location.z = loc[2] + 0.12 * math.sin(t * 2.1 + phase)
            fn(t)
        dyn_out.append(dyn)

    if tpl == "big_number" and spec.get("number"):
        icon((0, 0, 5.2), 0.75)
        num = text(spec["number"], min(2.7, 6.8 / (0.66 * max(4, len(spec["number"])))), ma, root, (0, 0, 2.5), extrude=0.14)
        shown = {"v": None}

        def dyn_num(t, local):
            s = count_up(spec["number"], local / 0.9)
            if s != shown["v"]:
                shown["v"], num.data.body = s, s
            num.scale = (1,) * 3
        dyn_out.append(dyn_num)
        if emph:
            body, size = wrap_fit(emph, sizes=(1.1, 0.95, 0.82, 0.7), max_lines=2)
            text(body, size, mt, root, (0, 0, -0.3))
    elif tpl == "mascot":
        w, h = 6.6, 3.4
        bub = material((0.97, 0.97, 1.0), 0.5, 0.5)
        prism(rounded_rect(w, h, 0.9), 0.25, bub, root, (0.2, 0.3, 2.3))
        prism([(-0.5, 0.2), (0.5, 0.2), (-0.2, -0.9)], 0.25, bub, root, (-1.7, 0.3, 0.45))
        if emph:
            body, size = wrap_fit(emph, max_w=5.6, sizes=(1.2, 1.0, 0.85, 0.7), max_lines=3)
            text(body, size, dark, root, (0.2, -0.2, 2.3), extrude=0.05)
        icon((2.6, 0, -1.6), 0.5)
    elif tpl == "title":
        icon((0, 0, 4.0), 1.0)
        if emph:
            body, size = wrap_fit(emph.upper())
            text(body, size, mt, root, (0, 0, 0.8), extrude=0.12)
    else:  # icon
        icon((0, 0, 3.1), 1.6)
        if emph:
            body, size = wrap_fit(emph, sizes=(1.2, 1.0, 0.9, 0.8, 0.7), max_lines=2)
            text(body, size, ma, root, (0, 0, -0.2))
    return root


# ------------------------------------------------------------------ world
def build_world(P):
    bg_top, bg_bot = P["bg_top"], P["bg_bottom"]
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bgn = w.node_tree.nodes["Background"]
    bgn.inputs["Color"].default_value = (*[v ** 2.2 for v in mix(bg_top, (1, 1, 1), 0.15)], 1)
    bgn.inputs["Strength"].default_value = 0.9
    SC.world = w
    # gradient backdrop
    bpy.ops.mesh.primitive_plane_add(size=1)
    back_o = bpy.context.active_object
    for c in list(back_o.users_collection):
        c.objects.unlink(back_o)
    link(back_o)
    back_o.scale, back_o.location, back_o.rotation_euler = (160, 80, 1), (0, 34, 10), (math.pi / 2, 0, 0)
    m = bpy.data.materials.new("bg")
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    coord, ramp, emit, out = (nt.nodes.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeValToRGB", "ShaderNodeEmission", "ShaderNodeOutputMaterial"))
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    ramp.color_ramp.elements[0].color = (*[v ** 2.2 for v in bg_bot], 1)
    ramp.color_ramp.elements[1].color = (*[v ** 2.2 for v in bg_top], 1)
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.3, 0.75
    nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
    nt.links.new(emit.outputs[0], out.inputs[0])
    back_o.data.materials.append(m)
    # floor
    bpy.ops.mesh.primitive_plane_add(size=1)
    fl = bpy.context.active_object
    for c in list(fl.users_collection):
        c.objects.unlink(fl)
    link(fl)
    fl.scale, fl.location = (200, 120, 1), (0, 20, FLOOR_Z)
    fl.data.materials.append(material(mix(bg_bot, P["secondary"], 0.18), 0.0, 0.7))
    # lights
    sun = link(bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")))
    sun.data.energy, sun.data.angle = 3.2, 0.3
    sun.rotation_euler = (math.radians(52), 0, math.radians(-28))
    key = link(bpy.data.objects.new("key", bpy.data.lights.new("key", "AREA")))
    key.data.energy, key.data.size = 700, 10
    key.location, key.rotation_euler = (2.5, -9, 7), (math.radians(58), 0, math.radians(12))
    rim = link(bpy.data.objects.new("rim", bpy.data.lights.new("rim", "AREA")))
    rim.data.energy, rim.data.size = 400, 8
    rim.location, rim.rotation_euler = (-6, 6, 6), (math.radians(-125), 0, math.radians(-20))
    rim.data.color = P["secondary"]


def build_particles(P, n=22):
    rnd = random.Random(7)
    mats = [material(P["accent"], 3.0), material(P["secondary"], 3.0), material((1, 1, 1), 2.5)]
    items = []
    for k in range(n):
        o = prim("sphere", mats[k % 3], scale=(1, 1, 1), flat=True, seg=8, rings=6)
        s = rnd.uniform(0.05, 0.15)
        o.scale = (s, s, s)
        items.append((o, rnd.uniform(-6, 6), rnd.uniform(3, 14), rnd.uniform(0.25, 0.8), rnd.uniform(0, 11)))
    return items


# ------------------------------------------------------------------- main
def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    a = {"job": None, "output": None, "engine": "EEVEE", "samples": 16, "frames": None, "still": None, "png": None, "scale": 100, "verify": False, "report": None, "preview_dir": None, "progress": None}
    it = iter(argv)
    for k in it:
        key = k.lstrip("-")
        if key == "verify":
            a["verify"] = True
        elif key in ("job", "output", "engine", "png", "report", "progress"):
            a[key] = next(it)
        elif key == "preview-dir":
            a["preview_dir"] = next(it)
        elif key in ("samples", "frames", "still", "scale"):
            a[key] = int(next(it))
    return a


def main():
    global SC, FONT
    args = parse_args()
    job = json.load(open(args["job"], encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    SC = bpy.context.scene
    fps, W, H = int(job.get("fps", 30)), int(job.get("width", 1080)), int(job.get("height", 1920))
    scenes = job["scenes"]
    duration = float(job.get("duration_s") or scenes[-1]["end_s"])
    nframes = args["frames"] or int(math.ceil(duration * fps))
    P = {k: hex_rgb(v) for k, v in job["palette"].items()}
    for p in FONT_CANDIDATES + [job.get("font", "")]:
        if p and os.path.exists(p):
            try:
                FONT = bpy.data.fonts.load(p)
                break
            except RuntimeError:
                pass

    build_world(P)
    words = job.get("words") or []
    starts, ends = [w["start"] for w in words], [w["end"] for w in words]
    dot = Dot(P, starts, ends)
    particles = build_particles(P)
    cam_o = link(bpy.data.objects.new("cam", bpy.data.cameras.new("cam")))
    cam_o.data.lens, cam_o.data.sensor_fit, cam_o.data.sensor_width = 50, "HORIZONTAL", 36
    tgt = empty("target", loc=(0, 0, TARGET_Z))
    con = cam_o.constraints.new("TRACK_TO")
    con.target, con.track_axis, con.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    SC.camera = cam_o

    built = []
    for i, s in enumerate(scenes):
        dyn = []
        root = build_scene(i, s, P, dyn)
        kids = [root] + list(root.children_recursive)
        built.append({"root": root, "dyn": dyn, "kids": kids, "fit": 1.0})
    state = {"i": None}

    def pose(tpl):
        return (-1.6, FLOOR_Z + 1.05, 1.05) if tpl == "mascot" else (-2.9, FLOOR_Z + 0.62, 0.62)

    def update(t):
        i = len(scenes) - 1
        for k, s in enumerate(scenes):
            if t < s["end_s"]:
                i = k
                break
        s = scenes[i]
        if state["i"] != i:
            for k, b in enumerate(built):
                for o in b["kids"]:
                    o.hide_render = o.hide_viewport = (k != i)
            state["i"] = i
        local = max(0.0, t - s["start_s"])
        span = max(0.1, s["end_s"] - s["start_s"])
        left = s["end_s"] - t
        tr = s.get("transition", "fade")
        k = local / 0.45
        dz = 0.0
        if tr == "cut":
            sc = 1.0
        elif tr == "pop":
            sc = back(k)
        elif tr == "slide_up":
            sc, dz = 1.0, -4.5 * (1 - ease_out(k))
        else:
            sc = 0.7 + 0.3 * ease_out(k)
        if i == 0:
            sc = max(sc, 0.65)  # the very first frame is never empty
        if tr != "cut":
            sc *= smooth(left / 0.25)
        elif left <= 0:
            sc = 0.0
        sc = max(sc, 0.001)
        b = built[i]
        b["root"].scale = (sc * b["fit"],) * 3
        b["root"].location = (0, 0, TARGET_Z + dz)
        for fn in b["dyn"]:
            fn(t, local)

        # camera: always a gentle orbit, plus the storyboard's move and a punch-in on each cut
        sign = 1 if i % 2 == 0 else -1
        kk = smooth(local / span)
        mode, tz, d = s.get("camera", "static"), TARGET_Z, 11.4
        if mode == "zoom_in":
            d = 12.2 - 1.9 * kk
        elif mode == "zoom_out":
            d = 10.3 + 1.9 * kk
        elif mode == "drift_up":
            tz, d = 1.0 + 1.5 * kk, 11.0
        d *= 1 + 0.07 * (1 - ease_out(local / 0.4))
        if i == 0:
            d *= 0.55 + 0.45 * ease_out(local / 1.0)  # opening hook: swoop out from close up
        a = math.radians(sign * (-8 + 16 * kk))
        tgt.location = (0.03 * math.sin(t * 1.7), 0, tz + 0.03 * math.sin(t * 2.3))
        cam_o.location = (d * math.sin(a), -d * math.cos(a), tz + 0.9 + 0.35 * math.sin(a * 3))

        # mascot
        cur = pose(s.get("template"))
        prev = pose(scenes[i - 1].get("template")) if i > 0 else cur
        e = back(local / 0.55)
        x, z, sz = (lerp(prev[0], cur[0], e), lerp(prev[1], cur[1], e), lerp(prev[2], cur[2], e))
        dot.update(t, x, z, sz, wave=(s.get("template") == "mascot" or t < 2.5))

        for o, x0, y0, v, ph in particles:
            o.location = (x0 + 0.4 * math.sin(t * 0.6 + ph), y0, FLOOR_Z + ((ph + v * t) % 11))

    def on_frame(scene, *_):
        if not state.get("freeze"):
            update(scene.frame_current / fps)

    bpy.app.handlers.frame_change_pre.append(on_frame)

    prog = {"phase": "checking", "started_at": time.time(), "first_at": None, "frames_done": 0, "total": nframes}

    def write_progress():
        """Tell the pipeline how far along we are (frames done out of total); the dashboard shows it as a percentage."""
        if not args["progress"]:
            return
        prog["updated_at"] = time.time()
        tmp = args["progress"] + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(prog, f)
            os.replace(tmp, args["progress"])
        except OSError:
            pass

    def on_frame_done(scene, *_):
        if prog["phase"] != "rendering":
            return  # the preview stills do not count
        prog["frames_done"] = scene.frame_current - scene.frame_start + 1
        prog["first_at"] = prog["first_at"] or time.time()
        write_progress()

    bpy.app.handlers.render_post.append(on_frame_done)
    write_progress()

    r = SC.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, args["scale"]
    r.fps = fps
    SC.frame_start, SC.frame_end = 0, nframes - 1
    eng = args["engine"].upper()
    if eng == "CYCLES":
        r.engine = "CYCLES"
        SC.cycles.samples, SC.cycles.device = args["samples"], "CPU"
        SC.cycles.use_denoising = True
    elif eng == "WORKBENCH":
        r.engine = "BLENDER_WORKBENCH"
    else:
        try:
            r.engine = "BLENDER_EEVEE_NEXT"
        except TypeError:
            r.engine = "BLENDER_EEVEE"
        SC.eevee.taa_render_samples = args["samples"]
    try:
        SC.view_settings.view_transform = "Standard"
    except TypeError:
        pass


    def corners(o):
        from mathutils import Vector
        oe = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return [oe.matrix_world @ Vector(c) for c in oe.bound_box]

    def rect(objs):
        from bpy_extras.object_utils import world_to_camera_view
        pts = [world_to_camera_view(SC, cam_o, c) for o in objs for c in corners(o)]
        return (min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts)) if pts else None

    dots = [o for o in dot.root.children_recursive if o.type == "MESH"]

    def fit_scenes():
        """Shrink any scene whose content would leave the safe area at some moment of its camera move,
        so long phrases and wide icons stay in frame without anyone tuning the layout."""
        for i, sp in enumerate(scenes):
            span = sp["end_s"] - sp["start_s"]
            times = [sp["start_s"] + 0.6 + k * max(0.0, span - 0.9) / 7 for k in range(8)]
            content = [o for o in built[i]["kids"] if o.type in ("MESH", "FONT")]
            for _ in range(12):
                bad = False
                for t in times:
                    update(t)
                    bpy.context.view_layer.update()
                    r = rect(content)
                    if r and (r[0] < 0.04 or r[2] > 0.96 or r[3] > 0.95):
                        bad = True
                        break
                    if sp.get("template") != "mascot":  # keep clear of the mascot too
                        dr = rect(dots)
                        if any((o_r := rect([o])) and dr[0] < o_r[2] and o_r[0] < dr[2] and dr[1] < o_r[3] and o_r[1] < dr[3] for o in content):
                            bad = True
                            break
                if not bad:
                    break
                built[i]["fit"] *= 0.93

    def preflight():
        """Check the scene before the long render: timeline report, four preview stills, and automatic
        checks for objects floating, sinking, overlapping, leaving the frame or facing the wrong way."""
        from bpy_extras.object_utils import world_to_camera_view
        from mathutils import Vector
        issues = []

        def at(t):
            SC.frame_set(int(round(t * fps)))
            bpy.context.view_layer.update()

        dot_meshes = [o for o in dot.root.children_recursive if o.type == "MESH"]
        for i, sp in enumerate(scenes):
            span = sp["end_s"] - sp["start_s"]
            content = [o for o in built[i]["kids"] if o.type in ("MESH", "FONT")]
            for t in (sp["start_s"] + 0.7, sp["start_s"] + span / 2, sp["end_s"] - 0.4):
                if not sp["start_s"] + 0.6 <= t < sp["end_s"] - 0.3:
                    continue
                at(t)
                tag = f"scene {i + 1} ({sp.get('template')}/{sp.get('icon')}) at {t:.1f}s"
                r = rect(content)
                if r and (r[0] < 0.02 or r[2] > 0.98 or r[3] > 0.99):
                    issues.append(f"{tag}: content leaves the frame (x {r[0]:.2f}-{r[2]:.2f}, top {r[3]:.2f})")
                if r and r[1] < 0.24:
                    issues.append(f"{tag}: content reaches the caption area (bottom {r[1]:.2f} < 0.24)")
                low = min(c.z for o in content + dot_meshes for c in corners(o))
                if low < FLOOR_Z - 0.05:
                    issues.append(f"{tag}: something sinks {FLOOR_Z - low:.2f} below the floor")
                for o in content:
                    if o.type == "FONT":
                        m = o.matrix_world.to_3x3()
                        face, up = (m @ Vector((0, 0, 1))).normalized(), (m @ Vector((0, 1, 0))).normalized()
                        to_cam = (cam_o.matrix_world.translation - o.matrix_world.translation).normalized()
                        spinning = o.parent is not None and o.parent.name.startswith("icon_spin")  # icons turn up to ~30 degrees
                        if face.dot(to_cam) < (0.6 if spinning else 0.85) or up.z < 0.9:
                            issues.append(f"{tag}: text '{o.data.body[:12]}' is turned the wrong way")
                if sp.get("template") != "mascot":
                    dr = rect(dot_meshes)
                    for o in content:
                        orr = rect([o])
                        if dr and orr and dr[0] < orr[2] and orr[0] < dr[2] and dr[1] < orr[3] and orr[1] < dr[3]:
                            issues.append(f"{tag}: the mascot overlaps '{o.name}'")
                            break
            tg = round((sp["start_s"] + span / 2) / 0.72) * 0.72  # a moment when the mascot is landing
            if sp["start_s"] + 0.6 <= tg < sp["end_s"] - 0.3:
                at(tg)
                foot = min(c.z for o in dot_meshes for c in corners(o))
                if abs(foot - FLOOR_Z) > 0.12:
                    issues.append(f"scene {i + 1}: the mascot's feet are {foot - FLOOR_Z:+.2f} from the floor at {tg:.1f}s")

        # four preview stills: front, three-quarter, side and the real camera
        previews = []
        if args["preview_dir"]:
            os.makedirs(args["preview_dir"], exist_ok=True)
            pick = next((k for k, sp in enumerate(scenes) if sp.get("template") == "mascot"), 0)
            t = scenes[pick]["start_s"] + min(1.0, (scenes[pick]["end_s"] - scenes[pick]["start_s"]) / 2)
            at(t)
            state["freeze"] = True  # keep the camera where this check puts it
            base, centre = cam_o.location.copy(), tgt.location.copy()
            off, r0 = base - centre, SC.render.resolution_percentage
            SC.render.resolution_percentage = 30
            if hasattr(SC.render.image_settings, "media_type"):
                SC.render.image_settings.media_type = "IMAGE"
            SC.render.image_settings.file_format = "PNG"
            for name, az in (("camera", None), ("front", 0), ("three_quarter", 45), ("side", 90)):
                if az is not None:
                    d = Vector((0, off.y, off.z)).length
                    cam_o.location = centre + Vector((d * math.sin(math.radians(az)) * 0.98, -d * math.cos(math.radians(az)), off.z * 0.4))
                SC.render.filepath = os.path.join(args["preview_dir"], f"preview_{name}.png")
                bpy.ops.render.render(write_still=True)
                previews.append(SC.render.filepath)
            cam_o.location = base
            state["freeze"] = False
            SC.render.resolution_percentage = r0
        timeline = [{"scene": i + 1, "frames": [int(round(sp["start_s"] * fps)), int(round(sp["end_s"] * fps)) - 1],
                     "template": sp.get("template"), "camera": sp.get("camera"), "transition": sp.get("transition"),
                     "interpolation": {"scene_in": "BACK overshoot (pop) / EASE_OUT (fade, slide_up) / none (cut)", "scene_out": "SMOOTHSTEP 0.25 s",
                                       "camera": "SMOOTHSTEP orbit +-8 degrees, constant look-at target"}} for i, sp in enumerate(scenes)]
        report = {"ok": not issues, "issues": issues, "fps": fps, "frames": nframes, "duration_s": nframes / fps,
                  "objects": sorted({o.name for o in bpy.data.objects if o.name.startswith(("scene", "dot")) and o.type == "EMPTY"}),
                  "timeline": timeline, "previews": previews}
        if args["report"]:
            json.dump(report, open(args["report"], "w"), indent=1)
        return report

    fit_scenes()
    if args["verify"]:
        rep = preflight()
        print("PREFLIGHT", "OK" if rep["ok"] else "FAILED: " + "; ".join(rep["issues"][:6]))
        if not rep["ok"]:
            raise SystemExit(3)

    if args["still"] is not None:
        SC.frame_set(args["still"])
        if hasattr(r.image_settings, "media_type"):
            r.image_settings.media_type = "IMAGE"
        r.image_settings.file_format = "PNG"
        r.filepath = args["png"]
        bpy.ops.render.render(write_still=True)
        return
    out = os.path.abspath(args["output"])
    prog["phase"] = "rendering"
    write_progress()
    if hasattr(r.image_settings, "media_type"):  # Blender 5.x: choose "video" before the FFMPEG file format
        r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    for attr, val in (("format", "MPEG4"), ("codec", "H264"), ("constant_rate_factor", "HIGH"),
                      ("ffmpeg_preset", "GOOD"), ("audio_codec", "NONE")):
        try:
            setattr(r.ffmpeg, attr, val)
        except (TypeError, AttributeError):  # a setting that this Blender version names differently keeps its default
            pass
    stem = os.path.splitext(out)[0]
    r.filepath = stem + "_"
    SC.frame_set(0)
    bpy.ops.render.render(animation=True)
    made = [f for f in os.listdir(os.path.dirname(out)) if f.startswith(os.path.basename(stem) + "_") and f.endswith(".mp4")]
    if not made:
        raise SystemExit("Blender finished without writing a video")
    newest = max(made, key=lambda f: os.path.getmtime(os.path.join(os.path.dirname(out), f)))
    os.replace(os.path.join(os.path.dirname(out), newest), out)


main()
