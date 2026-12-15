"""Gather method prototype (Dec 2026).

The curtain starts as a FLAT sheet, which is also its rest state. Only the
header band is pinned; its vertices slide from the flat sheet into the
catalogue profile (curtain_generator/profiles.py), so the fabric below gathers
and drapes by itself. No Dynamic Mesh, no anchors, no rest shape key.

The slide is driven by a Geometry Nodes modifier before the cloth: every
pinned vertex has an offset (profile - flat) and its own start frame and
duration, so each pleat / wave gathers at its own moment. Seeded variation:
    * gather timing per pleat unit (--t-spread, --dur-spread)
    * pleat depth per unit (--amp-jitter)
    * low-frequency noise in bending and stretch stiffness (--stiff-noise),
      through the cloth's vertex groups
Mesh density is set per run: --dx along the fabric, --dz from top to hem,
--dz-head inside the header band.

Run (from this folder):
  blender -b --factory-startup --python gather_proto.py -- --type WAVE --out out/g_wave
Writes curtain.blend, stats.json, final.npy and Workbench previews to --out.
"""

import argparse
import json
import math
import os
import random
import sys
import time

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curtain_generator"))
import profiles  # noqa: E402

# Pinned loops are positioned exactly, so they need far fewer mesh spacings
# than free folds; keep the proxy widening only for absurdly coarse meshes.
profiles.MIN_PINCH_SPACINGS = 1.0
profiles.MIN_GATHER_SPACINGS = 1.5


def args():
    a = argparse.ArgumentParser()
    a.add_argument("--type", default="WAVE")
    a.add_argument("--width", type=float, default=1.0, help="rail width, m")
    a.add_argument("--height", type=float, default=2.5)
    a.add_argument("--dx", type=float, default=0.02, help="spacing along the fabric, m")
    a.add_argument("--dz", type=float, default=0.035, help="row spacing below the header, m")
    a.add_argument("--dz-head", type=float, default=0.0, help="row spacing in the header (0 = dx)")
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--frames", type=int, default=150)
    a.add_argument("--gather-start", type=float, default=2.0)
    a.add_argument("--gather", type=float, default=50.0, help="frames one unit takes to gather")
    a.add_argument("--t-spread", type=float, default=20.0, help="random start delay per unit, frames")
    a.add_argument("--dur-spread", type=float, default=0.3)
    a.add_argument("--amp-jitter", type=float, default=0.08)
    a.add_argument("--stiff-noise", type=float, default=0.5, help="0..1 spread of bend/stretch")
    a.add_argument("--shrink", type=float, default=0.0, help="max local shrink (0.02 = 2%%)")
    a.add_argument("--mass", type=float, default=0.3)
    a.add_argument("--bending", type=float, default=0.5)
    a.add_argument("--tension", type=float, default=40.0)
    a.add_argument("--quality", type=int, default=6)
    a.add_argument("--air", type=float, default=1.0, help="air damping while gathering")
    a.add_argument("--air-settle", type=float, default=0.0, help="air damping after the gather (0 = same)")
    a.add_argument("--self-collision", type=int, default=1)
    a.add_argument("--self-dist", type=float, default=0.0, help="0 = auto")
    a.add_argument("--subsurf", type=int, default=1)
    a.add_argument("--set", action="append", default=[], help="profile param override k=v (cm)")
    a.add_argument("--out", required=True)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return a.parse_args(argv)


# ------------------------------------------------------------------ mesh

def row_depths(keys, band, height, dz_head, dz):
    """Rows: every key depth gets a row; gaps split at dz_head inside the
    band and at dz below it, with a short graded transition."""
    keys = sorted({0.0, height, band} | {k for k in keys if 0.0 < k < height})
    depths = [0.0]
    for a, b in zip(keys[:-1], keys[1:]):
        step = dz_head if b <= band + 1e-9 else dz
        n = max(1, math.ceil((b - a) / step - 1e-6))
        depths += [a + (b - a) * k / n for k in range(1, n + 1)]
    # grade the first rows below the band: dz_head -> dz
    if dz > dz_head * 1.5:
        out, d, step = [x for x in depths if x <= band + 1e-9], band, dz_head
        while d < height - 1e-9:
            step = min(dz, step * 1.5)
            d = min(height, d + step)
            if height - d < 0.5 * dz:
                d = height
            out.append(d)
        depths = out
    return depths


def value_noise(rng, x, z, scales):
    """Smooth 2D noise in -1..1 from a few random sinusoids per scale."""
    v = np.zeros_like(x)
    tot = 0.0
    for lx, lz, amp in scales:
        for _ in range(3):
            ax, az = rng.uniform(0.6, 1.4) / lx, rng.uniform(0.6, 1.4) / lz
            p1, p2 = rng.uniform(0, 6.283), rng.uniform(0, 6.283)
            v += amp * np.sin(6.283 * ax * x + p1) * np.sin(6.283 * az * z + p2)
            tot += amp
    return np.clip(v / (0.5 * tot), -1.0, 1.0)


def build(o):
    t = o.type
    p = dict(profiles.DEFAULTS[t])
    p.setdefault("header_depth", 10.0)
    p.setdefault("ruffle", 0.0)
    for kv in o.set:
        k, v = kv.split("=")
        p[k] = float(v)
    p.update(type=t, width=o.width, res=o.dx, seed=o.seed)
    hd = profiles.header(p)
    secs = hd.sections
    L = profiles.arclen(secs[0][1])
    nx = max(2, round(L / o.dx))
    ncol = nx + 1
    s = np.linspace(0.0, L, ncol)
    res = [np.array(profiles.resample(pts, nx)) for _, pts in secs]
    dz_head = o.dz_head or o.dx
    depths = row_depths([d for d, _ in secs], hd.band, o.height, dz_head, o.dz)
    nz = len(depths)

    def section_at(d):
        if len(secs) == 1 or d <= secs[0][0]:
            return res[0]
        for (d0, _), (d1, _), r0, r1 in zip(secs[:-1], secs[1:], res[:-1], res[1:]):
            if d0 <= d <= d1:
                return r0 + (r1 - r0) * (d - d0) / (d1 - d0)
        return res[-1]

    rng = random.Random(o.seed)
    # pleat units along the rail -> timing and depth jitter
    prof0 = res[0]
    x0 = prof0[:, 0].min()
    rep = hd.repeat if hd.repeat > 1e-4 else 0.1
    unit = np.floor((prof0[:, 0] - x0) / rep + 1e-6).astype(int)
    nunit = unit.max() + 1
    u_t0 = [o.gather_start + rng.uniform(0.0, o.t_spread) for _ in range(nunit)]
    u_dur = [o.gather * (1.0 + o.dur_spread * rng.uniform(-1, 1)) for _ in range(nunit)]
    u_amp = [1.0 + o.amp_jitter * rng.uniform(-1, 1) for _ in range(nunit)]

    co = np.zeros((nz, ncol, 3))
    off = np.zeros((nz, ncol, 3))
    pin = np.zeros((nz, ncol), dtype=bool)
    eps = 0.25 * dz_head
    for j, d in enumerate(depths):
        co[j, :, 0] = s - L / 2.0
        co[j, :, 2] = -d
        if d > hd.band + eps:
            continue
        prof = section_at(d)
        if hd.pin[0] == "band":
            rowpin = np.ones(ncol, dtype=bool)
        else:
            _, pdepth, xs, half = hd.pin
            rowpin = np.zeros(ncol, dtype=bool)
            if d <= pdepth + eps:
                for x in xs:
                    rowpin |= np.abs(prof[:, 0] - x) <= half
        pin[j] = rowpin
        amp = np.array([u_amp[k] for k in unit])
        # Blender: X along the rail, -Y toward the room, Z up
        tx, ty = prof[:, 0], -prof[:, 1] * amp
        off[j, :, 0] = np.where(rowpin, tx - co[j, :, 0], 0.0)
        off[j, :, 1] = np.where(rowpin, ty, 0.0)

    t0 = np.tile(np.array([u_t0[k] for k in unit]), (nz, 1))
    dur = np.tile(np.array([u_dur[k] for k in unit]), (nz, 1))

    verts = co.reshape(-1, 3)
    faces = []
    for j in range(nz - 1):
        a, b = j * ncol, (j + 1) * ncol
        faces += [(a + i, b + i, b + i + 1, a + i + 1) for i in range(nx)]
    me = bpy.data.meshes.new("Curtain")
    me.from_pydata(verts.tolist(), [], faces)
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
    for name, typ, data in (("gather_offset", "FLOAT_VECTOR", off.reshape(-1, 3)),
                            ("gather_t0", "FLOAT", t0.ravel()),
                            ("gather_dur", "FLOAT", dur.ravel())):
        at = me.attributes.new(name, typ, "POINT")
        at.data.foreach_set("vector" if typ == "FLOAT_VECTOR" else "value", data.ravel())
    uv_v = np.zeros((len(verts), 2))
    uv_v[:, 0] = np.tile(s, nz)
    uv_v[:, 1] = o.height - np.repeat(depths, ncol)
    loop_v = np.zeros(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", loop_v)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv_v[loop_v].ravel())

    ob = bpy.data.objects.new("Curtain", me)
    bpy.context.scene.collection.objects.link(ob)
    g = ob.vertex_groups.new(name="Pin")
    g.add([int(i) for i in np.nonzero(pin.ravel())[0]], 1.0, "REPLACE")

    # stiffness noise: weight 0.5 = nominal
    nrng = np.random.default_rng(o.seed)
    X, Z = verts[:, 0], verts[:, 2]
    for name, sc in (("Bend", [(0.25, 0.8, 1.0), (0.08, 0.3, 0.5)]),
                     ("Stretch", [(0.3, 1.0, 1.0)]),
                     ("Shrink", [(0.25, 0.8, 1.0)])):
        nz_ = value_noise(random.Random(int(nrng.integers(1 << 30))), X, Z, sc)
        w = 0.5 + 0.5 * nz_
        vg = ob.vertex_groups.new(name=name)
        for val in np.unique(np.round(w, 2)):
            idx = np.nonzero(np.abs(np.round(w, 2) - val) < 1e-6)[0]
            vg.add([int(i) for i in idx], float(val), "REPLACE")

    info = dict(type=t, rail=o.width, fabric=L, fullness=hd.fullness, nx=ncol, nz=nz,
                verts=len(verts), pinned=int(pin.sum()), units=int(nunit), band=hd.band,
                notes=hd.notes, depths_head=[round(d, 4) for d in depths if d <= hd.band + 1e-9])
    return ob, info


# ------------------------------------------------------------ gather GN

def gather_nodes():
    ng = bpy.data.node_groups.new("Curtain Gather", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")

    def attr(name, typ):
        n = N.new("GeometryNodeInputNamedAttribute")
        n.data_type = typ
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]

    st = N.new("GeometryNodeInputSceneTime")
    add = N.new("ShaderNodeMath")
    add.operation = "ADD"
    L.new(attr("gather_t0", "FLOAT"), add.inputs[0])
    L.new(attr("gather_dur", "FLOAT"), add.inputs[1])
    mr = N.new("ShaderNodeMapRange")
    mr.data_type = "FLOAT"
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    L.new(st.outputs["Frame"], mr.inputs["Value"])
    L.new(attr("gather_t0", "FLOAT"), mr.inputs["From Min"])
    L.new(add.outputs[0], mr.inputs["From Max"])
    sc = N.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    L.new(attr("gather_offset", "FLOAT_VECTOR"), sc.inputs[0])
    L.new(mr.outputs["Result"], sc.inputs["Scale"])
    sp = N.new("GeometryNodeSetPosition")
    L.new(gi.outputs[0], sp.inputs["Geometry"])
    L.new(sc.outputs["Vector"], sp.inputs["Offset"])
    L.new(sp.outputs["Geometry"], go.inputs[0])
    return ng


def setup(ob, o, info):
    gn = ob.modifiers.new("Gather", "NODES")
    gn.node_group = gather_nodes()
    cl = ob.modifiers.new("Cloth", "CLOTH")
    s = cl.settings
    s.quality = o.quality
    s.mass = o.mass
    s.air_damping = o.air
    s.bending_model = "ANGULAR"
    k = o.stiff_noise
    s.tension_stiffness = s.compression_stiffness = o.tension * (1 - 0.5 * k)
    s.tension_stiffness_max = s.compression_stiffness_max = o.tension * (1 + 0.5 * k)
    s.shear_stiffness = o.tension * (1 - 0.5 * k)
    s.shear_stiffness_max = o.tension * (1 + 0.5 * k)
    s.vertex_group_structural_stiffness = "Stretch"
    s.vertex_group_shear_stiffness = "Stretch"
    s.bending_stiffness = o.bending * (1 - k * 0.8)
    s.bending_stiffness_max = o.bending * (1 + k * 0.8)
    s.vertex_group_bending = "Bend"
    s.vertex_group_mass = "Pin"
    if o.shrink:
        s.vertex_group_shrink = "Shrink"
        s.shrink_min = 0.0
        s.shrink_max = o.shrink
    s.pin_stiffness = 1.0
    c = cl.collision_settings
    c.collision_quality = 2
    c.distance_min = 0.005
    c.use_self_collision = bool(o.self_collision)
    c.self_distance_min = o.self_dist or max(0.0015, min(0.004, 0.2 * o.dx))
    if o.air_settle:
        end = o.gather_start + o.t_spread + o.gather * (1 + o.dur_spread)
        s.air_damping = o.air
        s.keyframe_insert("air_damping", frame=int(end))
        s.air_damping = o.air_settle
        s.keyframe_insert("air_damping", frame=int(end) + 20)
        info["gather_end"] = int(end)
    cl.point_cache.frame_start = 1
    cl.point_cache.frame_end = o.frames
    if o.subsurf:
        ss = ob.modifiers.new("Subdivision", "SUBSURF")
        ss.levels = ss.render_levels = o.subsurf
        ss.show_viewport = False          # on again for the renders
    return cl


# ----------------------------------------------------------------- run

def render(ob, o, info):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "SINGLE"
    sc.display.shading.single_color = (0.75, 0.72, 0.68)
    sc.display.shading.show_cavity = True
    sc.render.resolution_x, sc.render.resolution_y = 900, 1200
    cd = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    from mathutils import Vector
    H = o.height
    views = {
        "front": ((0.0, -2.2 - 1.3 * o.width, -H * 0.5), (0.0, 0.0, -H * 0.5)),
        "angle": ((1.3 + 0.9 * o.width, -1.9 - 0.9 * o.width, -0.2), (0.0, 0.0, -H * 0.55)),
    }
    cd.lens = 35
    for name, (loc, tgt) in views.items():
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = os.path.join(o.out, f"{name}.png")
        bpy.ops.render.render(write_still=True)


def main():
    o = args()
    o.out = os.path.abspath(o.out)
    os.makedirs(o.out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, o.frames
    sc.render.fps = 24
    ob, info = build(o)
    setup(ob, o, info)
    print("INFO", json.dumps(info), flush=True)
    t0 = time.time()
    marks, hem_log = {}, {}
    ncol = info["nx"]
    for f in range(1, o.frames + 1):
        sc.frame_set(f)
        if f % 25 == 0:
            el = time.time() - t0
            marks[f] = round(el, 1)
            oe = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
            m = oe.to_mesh()
            n = len(m.vertices)
            c3 = np.empty(n * 3)
            m.vertices.foreach_get("co", c3)
            oe.to_mesh_clear()
            hem = c3.reshape(-1, 3)[-ncol:]          # last row of the grid
            hem_log[f] = round(float(np.ptp(hem[:, 0])), 3)
            print(f"frame {f} {el:.1f}s hem {hem_log[f]}", flush=True)
    info["sim_seconds"] = round(time.time() - t0, 1)
    info["marks"] = marks
    info["hem_log"] = hem_log
    dg = bpy.context.evaluated_depsgraph_get()
    ss = ob.modifiers.get("Subdivision")
    oe = ob.evaluated_get(dg)
    me = oe.to_mesh()
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    oe.to_mesh_clear()
    co = co.reshape(-1, 3)
    np.save(os.path.join(o.out, "final.npy"), co)
    if ss:
        ss.show_viewport = True
    hem = np.zeros(len(co), dtype=bool)
    hem[-ncol:] = True
    info["hem_width"] = round(float(np.ptp(co[hem, 0])), 3)
    info["hem_depth"] = round(float(np.ptp(co[hem, 1])), 3)
    info["top_width"] = round(float(np.ptp(co[co[:, 2] > -0.005, 0])), 3)
    info["drop"] = round(float(-co[:, 2].min()), 3)
    info["args"] = vars(o)
    with open(os.path.join(o.out, "stats.json"), "w") as fh:
        json.dump(info, fh, indent=1)
    print("STATS", json.dumps({k: v for k, v in info.items() if k != "args"}), flush=True)
    render(ob, o, info)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(o.out, "curtain.blend"))


main()
