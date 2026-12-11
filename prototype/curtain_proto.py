"""Curtain prototype: procedural header prism + cloth settle with a flat rest shape.

Run headless with Blender 5.x:
    blender -b --factory-startup --python curtain_proto.py -- [options]

Options (all optional):
    --type wave|triple       pleat type (profiles come from pleat_types/make_sketches.py)
    --rail 1.0               rail length, m
    --height 2.5             curtain height, m
    --ds 0.02                horizontal vertex spacing along the fabric, m
    --dz 0.02                vertical vertex spacing, m
    --rest flat|none         rest shape key: flat sheet, or none (prism is the rest shape)
    --frames 120             frames to simulate
    --mass 0.3 --bending 0.5 --tension 15 --quality 6
    --selfcol 0|1            self-collision
    --noise 0.003            amplitude of seeded imperfections, m
    --seed 1
    --render 0|1             render preview images
    --out out/name           output folder (relative to this script)
    --pinch_h 0.09           triple pinch: depth of the closed pinch below the top, m
                             header = fanned top (0) -> closed pinch (pinch_h) -> fanned (2*pinch_h), all pinned

Writes <out>/curtain.blend, <out>/stats.json and, with --render 1, PNG previews.
"""

import json
import math
import os
import random
import sys
import time

import bpy
import bmesh  # noqa: F401  (kept for later experiments)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pleat_types"))
import make_sketches as ms  # noqa: E402


# ------------------------------------------------------------------ options

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    o = dict(type="wave", rail=1.0, height=2.5, ds=0.02, dz=0.02, rest="flat",
             frames=120, mass=0.3, bending=0.5, tension=15.0, quality=6,
             selfcol=1, noise=0.003, seed=1, render=1, out="out/test",
             hem_gap=0.03, rest_scale=1.0, ramp=10, sew=0.0, selfdist=0.003, pinch_base=0.03,
             pinch_h=0.09)
    for k, v in zip(argv[0::2], argv[1::2]):
        k = k.lstrip("-")
        o[k] = type(o[k])(v) if k in o else v
    return o


# ----------------------------------------------------------------- profiles

def resample(pts, n):
    """n+1 points evenly spaced along the polyline's arc length."""
    cum = [0.0]
    for a, b in zip(pts[:-1], pts[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    L = cum[-1]
    out, seg = [], 0
    for k in range(n + 1):
        s = L * k / n
        while seg < len(pts) - 2 and cum[seg + 1] < s:
            seg += 1
        t = (s - cum[seg]) / max(cum[seg + 1] - cum[seg], 1e-12)
        a, b = pts[seg], pts[seg + 1]
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out, L


def header_sections(o):
    """List of (depth below top in m, polyline in m), top section first.
    Rows between sections are lofted; rows below the last use the last one."""
    rail_cm = o["rail"] * 100.0
    if o["type"] == "wave":
        n_half = max(2, 2 * round(rail_cm / 12.0))
        p = ms.wave_profile("w", "w", half_spacing=6.0, n_half=n_half,
                            fullness=2.0, exponent=0.75, rail="track")
        secs = [(0.0, p["pts"])]
        pin_band = 0.03
    elif o["type"] == "triple":
        b = o["pinch_base"] * 100.0  # simulation proxy: wider than the real 1.5 cm pinch
        n_rep = max(1, round(rail_cm / (10.0 + b)))
        kw = dict(space=10.0, allowance=18.0, base=b, n_rep=n_rep)
        top = ms.pinch_profile("t", "t", group=lambda x, s: ms.lobes(x, b, 3, [-32, 0, 32], s), **kw)
        pinch = ms.pinch_profile("p", "p", group=lambda x, s: ms.lobes(x, b, 3, [0, 0, 0], s, r_factor=0.35), **kw)
        h = o["pinch_h"]
        # fixed header: fanned top edge -> closed pinch -> fanned again at the header's lower edge
        secs = [(0.0, top["pts"]), (h, pinch["pts"]), (2 * h, top["pts"])]
        pin_band = 2 * h
    else:
        raise ValueError(o["type"])
    # cm -> m, and centre the rail on x = 0
    span = max(x for x, _ in secs[0][1])
    secs = [(d, [((x - span / 2) / 100.0, y / 100.0) for x, y in pts]) for d, pts in secs]
    return secs, pin_band


# --------------------------------------------------------------------- mesh

def build_curtain(o):
    secs, pin_band = header_sections(o)
    L = ms.arclen(secs[0][1])
    nx = max(2, round(L / o["ds"]))
    res = [resample(p, nx)[0] for _, p in secs]
    ds = L / nx
    nz = max(2, round(o["height"] / o["dz"]))
    dz = o["height"] / nz
    top_z = o["hem_gap"] + o["height"]

    rng = random.Random(o["seed"])
    waves = [(rng.uniform(0.3, 0.8), rng.uniform(0.4, 1.2), rng.uniform(0, 6.28), rng.uniform(0, 6.28))
             for _ in range(4)]

    def section_at(depth):
        if len(secs) == 1 or depth <= secs[0][0]:
            return res[0]
        for (d0, _), (d1, _), r0, r1 in zip(secs[:-1], secs[1:], res[:-1], res[1:]):
            if d0 <= depth <= d1:
                t = (depth - d0) / (d1 - d0)
                return [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(r0, r1)]
        return res[-1]

    verts, flat, uvs_v, pin = [], [], [], []
    for j in range(nz + 1):
        depth = j * dz
        prof = section_at(depth)
        free = max(0.0, min(1.0, (depth - pin_band) / 0.3))  # imperfections fade in below the pin band
        for i, (x, y) in enumerate(prof):
            # normal of the profile in plan view, for seeded fold-depth variation
            a = prof[max(i - 1, 0)]
            b = prof[min(i + 1, nx)]
            tx, ty = b[0] - a[0], b[1] - a[1]
            tl = math.hypot(tx, ty) or 1.0
            nxv, nyv = -ty / tl, tx / tl
            s = i * ds
            d = o["noise"] * free * sum(math.sin(s / lx * 6.28 + p1) * math.sin(depth / lz * 6.28 + p2)
                                        for lx, lz, p1, p2 in waves) / 2.0
            # Blender: X along rail, -Y toward the room, Z up
            verts.append((x + nxv * d, -(y + nyv * d), top_z - depth))
            flat.append(((s - L / 2.0) * o["rest_scale"], 0.0, top_z - depth))
            uvs_v.append((s, o["height"] - depth))
            pin.append(1.0 if depth <= pin_band + 0.25 * dz else 0.0)

    faces = []
    for j in range(nz):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + (nx + 1), a + (nx + 1) + 1, a + 1))

    # Flat rest mode: Blender's Rest Shape Key is dead code (MOD_cloth only
    # copies it when it gets no mesh). Instead the base mesh morphs to the flat
    # sheet with Dynamic Mesh on, and the header is held by pinned anchor
    # vertices (identical in both keys) sewn to the band with loose edges.
    n_sheet = len(verts)
    band = [k for k in range(n_sheet) if pin[k] > 0]
    edges = []
    if o["rest"] == "flat":
        for k in range(n_sheet):
            if pin[k] > 0:
                edges.append((k, len(verts)))
                verts.append(verts[k])
                flat.append(verts[k])
                pin.append(1.0)
        pin[:n_sheet] = [0.0] * n_sheet

    me = bpy.data.meshes.new("Curtain")
    me.from_pydata(verts, edges, faces)
    me.update()
    uv = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            uv.data[li].uv = uvs_v[me.loops[li].vertex_index]
    for poly in me.polygons:
        poly.use_smooth = True

    ob = bpy.data.objects.new("Curtain", me)
    ob["n_sheet"] = n_sheet
    bpy.context.scene.collection.objects.link(ob)
    ob.shape_key_add(name="Basis")
    kb = ob.shape_key_add(name="Flat", from_mix=False)
    for k, co in enumerate(flat):
        kb.data[k].co = co
    # New shape keys default to value 1.0 in Blender 5.x.
    kb.value = 0.0
    if o["rest"] == "flat":
        # frame 1: prism (initial state and first rest); then morph to flat
        kb.keyframe_insert("value", frame=1)
        kb.value = 1.0
        kb.keyframe_insert("value", frame=1 + o["ramp"])
        for fc in ob.data.shape_keys.animation_data.action.fcurves if hasattr(
                ob.data.shape_keys.animation_data.action, "fcurves") else []:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
        kb.value = 0.0
    vg = ob.vertex_groups.new(name="Pin")
    for k, w in enumerate(pin):
        if w > 0:
            vg.add([k], w, "REPLACE")
    # header band (and anchors) are held in place: skip them in self-collision
    ob.vertex_groups.new(name="Band").add(band + list(range(n_sheet, len(verts))), 1.0, "REPLACE")
    info = dict(fabric_width=L, nx=nx + 1, nz=nz + 1, ds=ds, dz=dz, verts=n_sheet, n_sheet=n_sheet,
                pin_band=pin_band, top_z=top_z)
    return ob, info


def setup_scene(o, ob):
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.frame_start, sc.frame_end = 1, o["frames"]

    bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = "Floor"
    floor.modifiers.new("Collision", "COLLISION")

    mod = ob.modifiers.new("Cloth", "CLOTH")
    s = mod.settings
    s.quality = o["quality"]
    s.mass = o["mass"]
    s.air_damping = 1.0
    s.bending_model = "ANGULAR"
    s.tension_stiffness = s.compression_stiffness = o["tension"]
    s.shear_stiffness = o["tension"]
    s.bending_stiffness = o["bending"]
    s.vertex_group_mass = "Pin"
    s.pin_stiffness = 1.0
    if o["rest"] == "flat":
        s.use_dynamic_mesh = True
        s.use_sewing_springs = True
        s.sewing_force_max = o["sew"]
    c = mod.collision_settings
    c.collision_quality = 2
    c.distance_min = 0.005
    c.use_self_collision = bool(o["selfcol"])
    c.self_distance_min = o["selfdist"]
    c.vertex_group_self_collisions = "Band"
    mod.point_cache.frame_start = 1
    mod.point_cache.frame_end = o["frames"]
    return mod


def simulate(o, ob):
    sc = bpy.context.scene
    t0 = time.time()
    for f in range(1, o["frames"] + 1):
        sc.frame_set(f)
        if f % 20 == 0:
            print(f"  frame {f}/{o['frames']}  {time.time() - t0:.0f}s", flush=True)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev)
    n_sheet = ob["n_sheet"]
    if len(me.vertices) > n_sheet:  # drop the anchor vertices
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index >= n_sheet], context="VERTS")
        bm.to_mesh(me)
        bm.free()
    settled = bpy.data.objects.new("Curtain_settled", me)
    sc.collection.objects.link(settled)
    return settled, time.time() - t0


# ------------------------------------------------------------------ metrics

def measure(o, ob, settled, info):
    nx, nz = info["nx"], info["nz"]
    co = [v.co.copy() for v in settled.data.vertices]
    flat = ob.data.shape_keys.key_blocks["Flat"].data

    def row(j):
        return co[j * nx:(j + 1) * nx]

    def row_stats(j):
        r = row(j)
        xs = [v.x for v in r]
        ys = [v.y for v in r]
        return dict(z=round(r[0].z, 3), width=round(max(xs) - min(xs), 4),
                    depth=round(max(ys) - min(ys), 4))

    # edge strain against the flat (true fabric) lengths
    strains = []
    for e in settled.data.edges:
        a, b = e.vertices
        if a >= info["n_sheet"] or b >= info["n_sheet"]:
            continue
        rest = (flat[a].co - flat[b].co).length
        cur = (co[a] - co[b]).length
        strains.append(cur / rest - 1.0)
    strains.sort()
    pick = lambda q: round(strains[int(q * (len(strains) - 1))], 4)
    rows = {f"{int(round(100 * d))}cm_below_top": row_stats(min(nz - 1, round(d / info["dz"])))
            for d in (0.0, 0.1, 0.5, 1.0, 1.5, 2.0)}
    rows["hem"] = row_stats(nz - 1)
    return dict(rows=rows, strain=dict(p01=pick(0.01), p50=pick(0.5), p99=pick(0.99),
                                       min=round(strains[0], 4), max=round(strains[-1], 4)))


# ------------------------------------------------------------------ preview

def render_previews(o, settled, outdir):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x, sc.render.resolution_y = 900, 1200
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "SINGLE"
    sh.single_color = (0.85, 0.82, 0.78)
    sh.show_cavity = True
    sh.cavity_type = "BOTH"
    sh.show_shadows = True
    settled.hide_render = False
    bpy.data.objects["Curtain"].hide_render = True

    cam_data = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    h = o["height"]
    zc = o["hem_gap"] + h / 2
    views = {
        "front": ((0, -6.0, zc), (math.radians(90), 0, 0)),
        "three_quarter": ((-3.2, -4.2, zc + 0.3), (math.radians(87), 0, math.radians(-37))),
        "hem_low": ((-0.9, -1.6, 0.35), (math.radians(82), 0, math.radians(-30))),
    }
    paths = []
    for name, (loc, rot) in views.items():
        cam.location, cam.rotation_euler = loc, rot
        cam_data.lens = 35 if name == "hem_low" else 60
        sc.render.filepath = os.path.join(outdir, f"{name}.png")
        bpy.ops.render.render(write_still=True)
        paths.append(sc.render.filepath)
    return paths


# --------------------------------------------------------------------- main

def main():
    o = parse_args()
    outdir = os.path.join(HERE, o["out"])
    os.makedirs(outdir, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, info = build_curtain(o)
    setup_scene(o, ob)
    print(f"mesh {info['nx']} x {info['nz']} = {info['verts']} verts, fabric width {info['fabric_width']:.3f} m")
    settled, secs = simulate(o, ob)
    ob.hide_set(True)
    ob.hide_render = True
    stats = dict(options=o, mesh=info, sim_seconds=round(secs, 1), **measure(o, ob, settled, info))
    if o["render"]:
        stats["renders"] = render_previews(o, settled, outdir)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(outdir, "curtain.blend"))
    with open(os.path.join(outdir, "stats.json"), "w") as fh:
        json.dump(stats, fh, indent=1)
    print(json.dumps({k: stats[k] for k in ("sim_seconds", "rows", "strain")}, indent=1))


main()
