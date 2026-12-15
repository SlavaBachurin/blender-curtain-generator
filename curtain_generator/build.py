"""Mesh, cloth setup and settle for a curtain object.

Method: gather a flat sheet (see the project README for why).
  * The curtain is a FLAT sheet (u = distance along the fabric), which is
    also the cloth's rest state: no Dynamic Mesh, shape keys or anchors.
  * Only the header band is pinned. A Geometry Nodes modifier before the
    cloth slides every pinned vertex from the flat sheet into the header
    profile, and the fabric below gathers and drapes by itself. All pinned
    vertices share one progress f: with per-pleat timing, neighbouring
    pleats overtake each other on the way (see build_mesh).
  * Variation comes from the seed: uneven shrink of the fabric (the cloth's
    Shrink vertex group), uneven bending and stretch stiffness, and small
    differences in pleat depth.
  * Before a settle the same modifier shows a preview: the header profile
    extruded straight down. The cloth is off until Settle.
"""

import math
import random

import bmesh
import bpy
import numpy as np

from . import profiles

CLOTH = "Curtain Cloth"
GATHER = "Curtain Gather"
THICK = "Curtain Thickness"
NODE_GROUP = "Curtain Gather"
NODE_VERSION = 2

GATHER_START = 2.0  # frame the header starts to gather
STIFF_NOISE = 1.0   # spread of bending / stretch stiffness around nominal
AIR_GATHER = 1.0    # air damping while gathering; raised to c.damping afterwards
AIR_RAMP = 20       # frames for that change

ATTRS = ("cg_gather", "cg_preview", "cg_t0", "cg_dur", "cg_lift")

# Box pleats fold the fabric back on itself in layers ~3.5 mm apart. While
# gathering, those layers slide past each other in x; pushing them apart in
# depth mid-way (lift x sin(pi f)) keeps them from crossing.
LIFT = {"BOX": 3.0, "BOX_INVERTED": 3.0}


# ----------------------------------------------------------------- params

def params(c):
    """CurtainSettings -> plain dict for profiles.header (cm for profile values)."""
    names = ("fullness", "spacing", "roundness", "header_depth", "gather", "allowance",
             "pinch_width", "fan_angle", "pinch_height", "cup_diameter", "face",
             "fold_depth", "pole_diameter", "eyelet_diameter", "tab_width", "tab_length",
             "ruffle")
    p = {n: getattr(c, n) * 100.0 for n in names if n not in ("fullness", "roundness", "fan_angle")}
    p.update(fullness=c.fullness, roundness=c.roundness, fan_angle=math.degrees(c.fan_angle),
             type=c.type, width=c.width, res=c.resolution, seed=c.seed)
    return p


def gather_end(c):
    """Frame by which the header has finished gathering."""
    return int(math.ceil(GATHER_START + c.gather_frames))


# ------------------------------------------------------------------- rows

def head_spacing(c):
    return min(c.resolution, 0.015)


def row_depths(sections, band, height, dz_head, dz):
    """Depths of the mesh rows. Every section depth and the band edge get a
    row of their own; rows are dz_head apart inside the band and grow to dz
    below it."""
    keys = sorted({0.0, height} | {d for d, _ in sections if d < height} |
                  ({band} if band < height else set()))
    depths = [0.0]
    for a, b in zip(keys[:-1], keys[1:]):
        if b > band + 1e-9:
            break
        n = max(1, math.ceil((b - a) / dz_head - 1e-6))
        depths += [a + (b - a) * k / n for k in range(1, n + 1)]
    d, step = depths[-1], dz_head
    while d < height - 1e-9:
        step = min(dz, step * 1.5)
        d = min(height, d + step)
        if height - d < 0.5 * dz:
            d = height
        depths.append(d)
    return depths


def _noise(rng, x, z, scales):
    """Smooth noise in -1..1 from a few random sinusoids per (lx, lz, amp)."""
    v = np.zeros_like(x)
    tot = 0.0
    for lx, lz, amp in scales:
        for _ in range(3):
            ax, az = rng.uniform(0.6, 1.4) / lx, rng.uniform(0.6, 1.4) / lz
            p1, p2 = rng.uniform(0.0, 6.283), rng.uniform(0.0, 6.283)
            v += amp * np.sin(6.283 * ax * x + p1) * np.sin(6.283 * az * z + p2)
            tot += amp
    return np.clip(v / (0.5 * tot), -1.0, 1.0)


# ------------------------------------------------------------------- mesh

def build_mesh(c):
    """Return (mesh, info). The mesh is the flat sheet with UVs and the gather
    attributes; info carries the vertex groups for the caller."""
    hd = profiles.header(params(c))
    secs = hd.sections
    L = profiles.arclen(secs[0][1])
    nx = max(2, round(L / c.resolution))
    ncol = nx + 1
    s = np.linspace(0.0, L, ncol)
    res = [np.array(profiles.resample(p, nx)) for _, p in secs]
    dz_head = head_spacing(c)
    # the fabric shrinks by unevenness / 2 on average: cut it that much longer
    height = c.height * (1.0 + 0.5 * c.unevenness)
    depths = row_depths(secs, hd.band, height, dz_head, c.row_spacing)
    nz = len(depths)

    def section_at(d):
        if len(secs) == 1 or d <= secs[0][0]:
            return res[0]
        for (d0, _), (d1, _), r0, r1 in zip(secs[:-1], secs[1:], res[:-1], res[1:]):
            if d0 <= d <= d1:
                return r0 + (r1 - r0) * (d - d0) / (d1 - d0)
        return res[-1]

    # Pleat units along the rail differ in depth only, never in timing. A
    # vertex travels up to (L - width) / 2 along the rail, so even a small
    # difference in progress between two pleats makes one overtake the other.
    rng = random.Random(c.seed)
    prof0 = res[0]
    rep = hd.repeat if hd.repeat > 1e-4 else 0.1
    unit = np.floor((prof0[:, 0] - prof0[:, 0].min()) / rep + 1e-6).astype(int)
    nunit = int(unit.max()) + 1
    u_amp = np.array([1.0 + c.irregularity * rng.uniform(-1, 1) for _ in range(nunit)])
    amp = u_amp[unit]

    flat = np.zeros((nz, ncol, 3))
    gather = np.zeros((nz, ncol, 3))
    preview = np.zeros((nz, ncol, 3))
    pin = np.zeros((nz, ncol), dtype=bool)
    eps = 0.25 * dz_head
    for j, d in enumerate(depths):
        prof = section_at(d)
        # Blender: X along the rail, -Y toward the room, Z up; top edge at z = 0
        flat[j, :, 0] = s - L / 2.0
        flat[j, :, 2] = -d
        tx, ty = prof[:, 0], -prof[:, 1] * amp
        preview[j, :, 0] = tx - flat[j, :, 0]
        preview[j, :, 1] = ty
        if d > hd.band + eps:
            continue
        if hd.pin[0] == "band":
            rowpin = np.ones(ncol, dtype=bool)
        else:
            _, pdepth, xs, half = hd.pin
            rowpin = np.zeros(ncol, dtype=bool)
            if d <= pdepth + eps:
                for x in xs:
                    rowpin |= np.abs(prof[:, 0] - x) <= half
        pin[j] = rowpin
        gather[j, rowpin] = preview[j, rowpin]

    verts = flat.reshape(-1, 3)
    faces = []
    for j in range(nz - 1):
        a, b = j * ncol, (j + 1) * ncol
        faces += [(a + i, b + i, b + i + 1, a + i + 1) for i in range(nx)]

    me = bpy.data.meshes.new("Curtain")
    me.from_pydata(verts.tolist(), [], faces)
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
    for name, typ, data in (("cg_gather", "FLOAT_VECTOR", gather),
                            ("cg_preview", "FLOAT_VECTOR", preview),
                            ("cg_t0", "FLOAT", np.full((nz, ncol), GATHER_START)),
                            ("cg_dur", "FLOAT", np.full((nz, ncol), float(c.gather_frames))),
                            ("cg_lift", "FLOAT", pin * LIFT.get(c.type, 0.0))):
        at = me.attributes.new(name, typ, "POINT")
        at.data.foreach_set("vector" if typ == "FLOAT_VECTOR" else "value", data.ravel())

    uv_v = np.zeros((len(verts), 2))
    uv_v[:, 0] = np.tile(s, nz)
    uv_v[:, 1] = height - np.repeat(depths, ncol)
    loop_v = np.zeros(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", loop_v)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv_v[loop_v].ravel())

    # fabric unevenness: weights 0..1, 0.5 = nominal
    nrng = random.Random(c.seed * 7919 + 1)
    X, Z = verts[:, 0], verts[:, 2]
    groups = {"Pin": np.nonzero(pin.ravel())[0]}
    weights = {}
    for name, sc in (("Bend", [(0.25, 0.8, 1.0), (0.08, 0.3, 0.5)]),
                     ("Stretch", [(0.3, 1.0, 1.0)]),
                     ("Shrink", [(0.25, 0.8, 1.0)])):
        weights[name] = np.round(0.5 + 0.5 * _noise(nrng, X, Z, sc), 2)

    info = dict(n_sheet=len(verts), nx=ncol, nz=nz, fabric_width=L, notes=hd.notes,
                header=hd, verts=len(verts), groups=groups, weights=weights)
    return me, info


def _add_groups(ob, info):
    pin = ob.vertex_groups.new(name="Pin")
    pin.add([int(i) for i in info["groups"]["Pin"]], 1.0, "REPLACE")
    for name, w in info["weights"].items():
        vg = ob.vertex_groups.new(name=name)
        for val in np.unique(w):
            idx = np.nonzero(w == val)[0]
            vg.add([int(i) for i in idx], float(val), "REPLACE")


# ------------------------------------------------------------ gather nodes

def node_group():
    """Geometry Nodes group shared by all curtains:
    Preview on  -> position + cg_preview (header extruded straight down)
    Preview off -> position + cg_gather * f + cg_gather.y * cg_lift * sin(pi f),
                   f = smoothstep(frame; cg_t0, cg_t0 + cg_dur)."""
    ng = bpy.data.node_groups.get(NODE_GROUP)
    if ng and ng.get("cg_version") == NODE_VERSION:
        return ng
    if ng:
        ng.name = NODE_GROUP + " (old)"
    ng = bpy.data.node_groups.new(NODE_GROUP, "GeometryNodeTree")
    ng["cg_version"] = NODE_VERSION
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    sk = ng.interface.new_socket("Preview", in_out="INPUT", socket_type="NodeSocketBool")
    sk.default_value = True
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, Lk = ng.nodes, ng.links
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    gi.location, go.location = (-900, 0), (500, 0)

    def attr(name, typ, y):
        n = N.new("GeometryNodeInputNamedAttribute")
        n.data_type = typ
        n.inputs["Name"].default_value = name
        n.location = (-700, y)
        return n.outputs["Attribute"]

    st = N.new("GeometryNodeInputSceneTime")
    st.location = (-700, 250)
    t0 = attr("cg_t0", "FLOAT", 100)
    add = N.new("ShaderNodeMath")
    add.operation = "ADD"
    add.location = (-450, 0)
    Lk.new(t0, add.inputs[0])
    Lk.new(attr("cg_dur", "FLOAT", -50), add.inputs[1])
    mr = N.new("ShaderNodeMapRange")
    mr.data_type = "FLOAT"
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    mr.location = (-250, 150)
    Lk.new(st.outputs["Frame"], mr.inputs["Value"])
    Lk.new(t0, mr.inputs["From Min"])
    Lk.new(add.outputs[0], mr.inputs["From Max"])
    sc = N.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.location = (-50, 100)
    Lk.new(attr("cg_gather", "FLOAT_VECTOR", -200), sc.inputs[0])
    Lk.new(mr.outputs["Result"], sc.inputs["Scale"])
    sw = N.new("GeometryNodeSwitch")
    sw.input_type = "VECTOR"
    sw.location = (150, 0)
    Lk.new(gi.outputs["Preview"], sw.inputs["Switch"])
    # depth bulge while the layers pass each other
    sn = N.new("ShaderNodeMath")
    sn.operation = "MULTIPLY"
    sn.inputs[1].default_value = math.pi
    sn.location = (-250, -100)
    Lk.new(mr.outputs["Result"], sn.inputs[0])
    sin = N.new("ShaderNodeMath")
    sin.operation = "SINE"
    sin.location = (-100, -100)
    Lk.new(sn.outputs[0], sin.inputs[0])
    lm = N.new("ShaderNodeMath")
    lm.operation = "MULTIPLY"
    lm.location = (50, -100)
    Lk.new(sin.outputs[0], lm.inputs[0])
    Lk.new(attr("cg_lift", "FLOAT", -500), lm.inputs[1])
    gy = N.new("ShaderNodeVectorMath")
    gy.operation = "MULTIPLY"
    gy.inputs[1].default_value = (0.0, 1.0, 0.0)
    gy.location = (-50, -250)
    Lk.new(attr("cg_gather", "FLOAT_VECTOR", -250), gy.inputs[0])
    bs = N.new("ShaderNodeVectorMath")
    bs.operation = "SCALE"
    bs.location = (100, -250)
    Lk.new(gy.outputs["Vector"], bs.inputs[0])
    Lk.new(lm.outputs[0], bs.inputs["Scale"])
    ad = N.new("ShaderNodeVectorMath")
    ad.operation = "ADD"
    ad.location = (100, 100)
    Lk.new(sc.outputs["Vector"], ad.inputs[0])
    Lk.new(bs.outputs["Vector"], ad.inputs[1])
    Lk.new(ad.outputs["Vector"], sw.inputs["False"])
    Lk.new(attr("cg_preview", "FLOAT_VECTOR", -350), sw.inputs["True"])
    sp = N.new("GeometryNodeSetPosition")
    sp.location = (330, 0)
    Lk.new(gi.outputs["Geometry"], sp.inputs["Geometry"])
    Lk.new(sw.outputs["Output"], sp.inputs["Offset"])
    Lk.new(sp.outputs["Geometry"], go.inputs["Geometry"])
    return ng


def _set_preview(ob, on):
    mod = ob.modifiers.get(GATHER)
    if mod:
        key = mod.node_group.interface.items_tree["Preview"].identifier
        props = getattr(mod, "properties", None)       # Blender 5.2+
        if props is not None and hasattr(props, "inputs"):
            getattr(props.inputs, key).value = bool(on)
        else:                                          # Blender 5.0-5.1
            mod[key] = bool(on)
        ob.update_tag()


# ---------------------------------------------------------------- helpers

def clear_helpers(ob):
    for ch in list(ob.children):
        if ch.get("curtain_helper"):
            me = ch.data
            bpy.data.objects.remove(ch)
            if me and me.users == 0:
                bpy.data.meshes.remove(me)


def _helper(ob, name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    h = bpy.data.objects.new(name, me)
    h["curtain_helper"] = True
    for col in ob.users_collection:
        col.objects.link(h)
    h.parent = ob
    h.hide_select = False
    return h


def build_helpers(ob, c, hd):
    clear_helpers(ob)
    if not c.add_hardware:
        return
    secs0 = hd.sections[0][1]
    for h in hd.helpers:
        if h[0] == "ROD":
            _, z, r = h
            bm = bmesh.new()
            bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=r, radius2=r,
                                  depth=c.width + 0.12,
                                  matrix=_mat_x_axis((0.0, 0.0, z)))
            _helper(ob, ob.name + "_Rod", bm)
        elif h[0] == "RINGS":
            _, z, r, xs = h
            bm = bmesh.new()
            for x in xs:
                # ring in the fabric plane at the crossing point
                k = min(range(len(secs0)), key=lambda i: abs(secs0[i][0] - x) + abs(secs0[i][1]))
                a, b = secs0[max(k - 1, 0)], secs0[min(k + 1, len(secs0) - 1)]
                ang = math.atan2(-(b[1] - a[1]), b[0] - a[0])
                _torus(bm, (x, 0.0, z), r + 0.004, 0.004, ang)
            _helper(ob, ob.name + "_Rings", bm)
        elif h[0] == "TABS":
            _, zc, pr, tw, xs = h
            bm = bmesh.new()
            ro = pr + 0.003
            for x in xs:
                n = 16
                path = ([(0.0, 0.0)] +
                        [(-ro * math.cos(math.pi * i / n), zc + ro * math.sin(math.pi * i / n))
                         for i in range(n + 1)])
                path.append((0.0, 0.0))
                prev = None
                for y, z in path:
                    v0 = bm.verts.new((x - tw / 2, y, z))
                    v1 = bm.verts.new((x + tw / 2, y, z))
                    if prev:
                        bm.faces.new((prev[0], prev[1], v1, v0))
                    prev = (v0, v1)
            _helper(ob, ob.name + "_Tabs", bm)


def _mat_x_axis(loc):
    from mathutils import Matrix
    return Matrix.Translation(loc) @ Matrix.Rotation(math.pi / 2, 4, "Y")


def _torus(bm, centre, R, r, ang, seg=24, sides=8):
    """Torus whose axis is the plan-view fabric normal at angle `ang`."""
    cx, cy, cz = centre
    t = (math.cos(ang), math.sin(ang))   # fabric direction in plan (x, y)
    rings = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        row = []
        for k in range(sides):
            b = 2 * math.pi * k / sides
            rr = R + r * math.cos(b)
            u = rr * math.cos(a)          # along the fabric
            w = rr * math.sin(a)          # vertical
            nrm = r * math.sin(b)         # along the fabric normal
            row.append(bm.verts.new((cx + u * t[0] - nrm * t[1], cy + u * t[1] + nrm * t[0], cz + w)))
        rings.append(row)
    for i in range(seg):
        for k in range(sides):
            a, b = rings[i], rings[(i + 1) % seg]
            bm.faces.new((a[k], b[k], b[(k + 1) % sides], a[(k + 1) % sides]))


# ------------------------------------------------------------ cloth setup

def _self_distance(c):
    return max(0.0015, min(0.004, 0.2 * c.resolution))


def setup_cloth(ob, c):
    mod = ob.modifiers.get(CLOTH) or ob.modifiers.new(CLOTH, "CLOTH")
    s = mod.settings
    k = STIFF_NOISE
    s.quality = c.quality
    s.mass = c.mass
    s.air_damping = AIR_GATHER
    s.bending_model = "ANGULAR"
    s.tension_stiffness = s.compression_stiffness = s.shear_stiffness = c.tension * (1 - 0.5 * k)
    s.tension_stiffness_max = s.compression_stiffness_max = c.tension * (1 + 0.5 * k)
    s.shear_stiffness_max = c.tension * (1 + 0.5 * k)
    s.vertex_group_structural_stiffness = "Stretch"
    s.vertex_group_shear_stiffness = "Stretch"
    s.bending_stiffness = c.bending * (1 - 0.8 * k)
    s.bending_stiffness_max = c.bending * (1 + 0.8 * k)
    s.vertex_group_bending = "Bend"
    s.vertex_group_mass = "Pin"
    s.pin_stiffness = 1.0
    s.vertex_group_shrink = "Shrink"
    s.shrink_min = 0.0
    s.shrink_max = c.unevenness
    s.use_dynamic_mesh = False
    s.use_sewing_springs = False
    col = mod.collision_settings
    col.collision_quality = 2
    col.distance_min = 0.005
    col.use_self_collision = c.self_collision
    col.self_distance_min = _self_distance(c)
    mod.point_cache.frame_start = 1
    mod.point_cache.frame_end = c.frames
    return mod


# ------------------------------------------------------- air damping keys

def _clear_keys(ob):
    """Remove the air damping keys this add-on made (and the action if it is
    left empty and only ours)."""
    ad = ob.animation_data
    if not ad or not ad.action:
        return
    act = ad.action
    try:
        from bpy_extras import anim_utils
        bag = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)
        curves = bag.fcurves if bag else None
    except (ImportError, AttributeError):
        bag, curves = None, getattr(act, "fcurves", None)
    if curves is None:
        return
    for fc in [fc for fc in curves if fc.data_path.startswith(f'modifiers["{CLOTH}"]')]:
        curves.remove(fc)
    if len(curves) == 0 and act.get("curtain_generator") and act.users <= 1:
        ad.action = None
        bpy.data.actions.remove(act)


def _key_damping(ob, c):
    _clear_keys(ob)
    had_action = bool(ob.animation_data and ob.animation_data.action)
    s = ob.modifiers[CLOTH].settings
    end = gather_end(c)
    s.air_damping = AIR_GATHER
    s.keyframe_insert("air_damping", frame=end)
    s.air_damping = c.damping
    s.keyframe_insert("air_damping", frame=end + AIR_RAMP)
    if not had_action:
        ob.animation_data.action["curtain_generator"] = True


# ------------------------------------------------------------- (re)build

def rebuild(ob):
    """Replace the object's mesh by a fresh flat sheet, showing the preview."""
    c = ob.curtain
    me, info = build_mesh(c)
    old = ob.data
    for m in [m for m in ob.modifiers if m.name in (CLOTH, GATHER, THICK)]:
        ob.modifiers.remove(m)
    _clear_keys(ob)
    ob.vertex_groups.clear()
    ob.data = me
    if old and old.users == 0:
        bpy.data.meshes.remove(old)
    _add_groups(ob, info)

    gm = ob.modifiers.new(GATHER, "NODES")
    gm.node_group = node_group()
    ob.modifiers.move(len(ob.modifiers) - 1, 0)
    mod = setup_cloth(ob, c)
    # Until a settle starts, show the preview as it is: the cloth stays off,
    # so scrubbing the timeline changes nothing.
    mod.show_viewport = mod.show_render = False
    _set_preview(ob, True)
    build_helpers(ob, c, info["header"])

    c.state = "PRISM"
    c.n_sheet = info["n_sheet"]
    c.vert_count = info["verts"]
    c.fabric_width = info["fabric_width"]
    c.notes = " | ".join(info["notes"])
    return info


# ----------------------------------------------------------------- settle

def prepare_settle(ob):
    """Switch from the preview to the gather and turn the cloth on."""
    c = ob.curtain
    _set_preview(ob, False)
    _key_damping(ob, c)
    mod = ob.modifiers[CLOTH]
    mod.show_viewport = mod.show_render = True
    mod.point_cache.frame_end = c.frames


def finish(ob):
    """Replace the cloth object by its current evaluated (settled) shape."""
    c = ob.curtain
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    for name in ATTRS:
        at = me.attributes.get(name)
        if at:
            me.attributes.remove(at)
    me.name = ob.name
    old = ob.data
    for m in [m for m in ob.modifiers if m.name in (CLOTH, GATHER, THICK)]:
        ob.modifiers.remove(m)
    _clear_keys(ob)
    ob.data = me
    ob.vertex_groups.clear()             # group names live on the mesh
    if old.users == 0:
        bpy.data.meshes.remove(old)
    if c.thickness > 0:
        sol = ob.modifiers.new(THICK, "SOLIDIFY")
        sol.thickness = c.thickness
        sol.offset = 0.0
        sol.use_even_offset = False      # even thickness spikes at 180° folds
        sol.use_quality_normals = True
    c.state = "SETTLED"
