"""Headless test of the curtain_generator add-on.

    blender -b --factory-startup --python tests/addon_test.py -- [--settle 0|1] [--types A,B] \
        [--width 0.6] [--out tests/out] [--frames N]

Builds (and optionally settles) one curtain per type, renders a Workbench
preview of each and writes results.json.
"""

import json
import math
import os
import sys
import time

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import curtain_generator  # noqa: E402
from curtain_generator import profiles  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = dict(settle="0", types=",".join(t[0] for t in profiles.TYPES), width="0.6",
           out="tests/out", frames="0", height="2.5", set="")
for k, v in zip(argv[0::2], argv[1::2]):
    opt[k.lstrip("-")] = v
out = os.path.join(os.path.dirname(HERE), opt["out"])
os.makedirs(out, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
curtain_generator.register()
sc = bpy.context.scene

cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
sc.collection.objects.link(cam)
sc.camera = cam
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x, sc.render.resolution_y = 600, 900
sh = sc.display.shading
sh.light, sh.color_type, sh.single_color = "STUDIO", "SINGLE", (0.85, 0.82, 0.78)
sh.show_cavity, sh.cavity_type, sh.show_shadows = True, "BOTH", True

results = {}
for t in opt["types"].split(","):
    for o in list(bpy.data.objects):
        if o is not cam:
            bpy.data.objects.remove(o)
    t0 = time.time()
    bpy.ops.object.curtain_add(type=t)
    ob = bpy.context.active_object
    c = ob.curtain
    c.width = float(opt["width"])
    c.height = float(opt["height"])
    if int(opt["frames"]):
        c.frames = int(opt["frames"])
    for kv in filter(None, opt["set"].split(",")):   # --set damping=1,resolution=0.02
        k, v = kv.split("=")
        setattr(c, k, type(getattr(c, k))(float(v)))
    t_build = time.time() - t0
    r = dict(verts=c.vert_count, fabric_width=round(c.fabric_width, 3), notes=c.notes,
             build_s=round(t_build, 2), frames=c.frames, res=c.resolution)
    if opt["settle"] == "1":
        t0 = time.time()
        bpy.ops.object.curtain_settle()
        r["settle_s"] = round(time.time() - t0, 1)
        r["state"] = c.state
        co = [ob.matrix_world @ v.co for v in ob.data.vertices]
        zs = [v.z for v in co]
        hem = [v for v in co if v.z < min(zs) + 0.01]
        r["hem_width"] = round(max(v.x for v in hem) - min(v.x for v in hem), 3)
        r["hem_depth"] = round(max(v.y for v in hem) - min(v.y for v in hem), 3)
        r["drop"] = round(-min(zs) - c.height, 4)
        r["set"] = opt["set"]
    h = c.height
    cam.location = (-0.55 * 2.4, -1.0 * 2.4, -h / 2 + 0.1)
    cam.rotation_euler = (math.radians(88), 0, math.radians(-29))
    cam.data.lens = 35
    sc.render.filepath = os.path.join(out, f"{t}.png")
    bpy.ops.render.render(write_still=True)
    # close-up of the header
    cam.location = (-0.35, -0.55, -0.12)
    cam.rotation_euler = (math.radians(80), 0, math.radians(-32))
    cam.data.lens = 35
    sc.render.filepath = os.path.join(out, f"{t}_head.png")
    bpy.ops.render.render(write_still=True)
    results[t] = r
    print(t, r, flush=True)
    if opt["settle"] == "1":
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, f"{t}.blend"))

with open(os.path.join(out, "results.json"), "w") as fh:
    json.dump(results, fh, indent=1)
