"""Mesh, cloth setup and settle for a curtain object.

Method (see the project README for why):
  * The header cross-sections are lofted and extruded straight down: the
    "prism" start shape.
  * A "Flat" shape key holds the same fabric laid flat (u = arc length).
    Blender's cloth Rest Shape Key does nothing in 5.x, so instead Dynamic
    Mesh is on and the Flat key is animated 0 -> 1 over the first frames:
    frame 1 starts the cloth as the prism, after that rest lengths and bending
    angles follow the flat sheet, so the fabric wants to unfold.
  * The header is held by pinned anchor vertices (the same in both keys),
    joined to the header vertices by loose edges with sewing springs.
"""

import math

import bmesh
import bpy
import numpy as np

from . import profiles

CLOTH = "Curtain Cloth"
THICK = "Curtain Thickness"
RAMP = 10  # frames for the prism -> flat rest morph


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


# ------------------------------------------------------------------- rows

def row_depths(sections, band, height, dz):
    """Depths of the mesh rows. Every section depth and the band edge get a
    row of their own; the gaps between are split evenly at <= dz."""
    keys = sorted({0.0, height} | {d for d, _ in sections if d < height} |
                  ({band} if band < height else set()))
    depths = [0.0]
    for a, b in zip(keys[:-1], keys[1:]):
        n = max(1, math.ceil((b - a) / dz - 1e-6))
        depths += [a + (b - a) * k / n for k in range(1, n + 1)]
    return depths


# ------------------------------------------------------------------- mesh

def build_mesh(c):
    """Return (mesh, info). Mesh has UVs, the Flat key, Pin/Band groups set by caller."""
    hd = profiles.header(params(c))
    secs = hd.sections
    L = profiles.arclen(secs[0][1])
    nx = max(2, round(L / c.resolution))
    ds = L / nx
    res = [np.array(profiles.resample(p, nx)) for _, p in secs]
    depths = row_depths(secs, hd.band, c.height, c.row_spacing)
    nz = len(depths)
    ncol = nx + 1

    def section_at(d):
        if len(secs) == 1 or d <= secs[0][0]:
            return res[0]
        for (d0, _), (d1, _), r0, r1 in zip(secs[:-1], secs[1:], res[:-1], res[1:]):
            if d0 <= d <= d1:
                t = (d - d0) / (d1 - d0)
                return r0 + (r1 - r0) * t
        return res[-1]

    # seeded imperfections along the profile normal, fading in below the header
    import random
    rng = random.Random(c.seed)
    # A displacement field over plan position (not along the fabric), so
    # stacked layers (box pleats, pinches) move together and never cross.
    waves = [[(rng.uniform(0.15, 0.4), rng.uniform(0.4, 1.2), rng.uniform(0, 6.28), rng.uniform(0, 6.28))
              for _ in range(4)] for _ in range(2)]
    s = np.arange(ncol) * ds

    def field(w, x, d):
        return sum(np.sin(x / lx * 6.28 + p1) * math.sin(d / lz * 6.28 + p2) for lx, lz, p1, p2 in w) / 2.0

    co = np.zeros((nz, ncol, 3))
    flat = np.zeros((nz, ncol, 3))
    pin = np.zeros((nz, ncol), dtype=bool)
    eps = 0.25 * min(c.row_spacing, 0.01)
    for j, d in enumerate(depths):
        prof = section_at(d)
        free = c.noise * min(1.0, max(0.0, (d - hd.band) / 0.3))
        xy = prof.copy()
        xy[:, 0] += 0.5 * free * field(waves[0], prof[:, 0], d)
        xy[:, 1] += free * field(waves[1], prof[:, 0], d)
        # Blender: X along the rail, -Y toward the room, Z up; top edge at z = 0
        co[j, :, 0] = xy[:, 0]
        co[j, :, 1] = -xy[:, 1]
        co[j, :, 2] = -d
        flat[j, :, 0] = s - L / 2.0
        flat[j, :, 2] = -d
        if d <= hd.band + eps:
            if hd.pin[0] == "band":
                pin[j, :] = True
            else:
                _, depth, xs, half = hd.pin
                if d <= depth + eps:
                    for x in xs:
                        pin[j, :] |= np.abs(prof[:, 0] - x) <= half

    co = co.reshape(-1, 3)
    flat = flat.reshape(-1, 3)
    pin = pin.reshape(-1)
    n_sheet = len(co)
    band_idx = np.nonzero(pin)[0]

    # anchors: duplicates of the held vertices, joined by loose edges
    anchors = co[band_idx]
    verts = np.concatenate([co, anchors])
    flat_all = np.concatenate([flat, anchors])
    edges = [(int(k), n_sheet + i) for i, k in enumerate(band_idx)]

    faces = []
    for j in range(nz - 1):
        a = j * ncol
        b = a + ncol
        faces += [(a + i, b + i, b + i + 1, a + i + 1) for i in range(nx)]

    me = bpy.data.meshes.new("Curtain")
    me.from_pydata(verts.tolist(), edges, faces)
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))

    uv_v = np.zeros((len(verts), 2))
    uv_v[:n_sheet, 0] = np.tile(s, nz)
    uv_v[:n_sheet, 1] = c.height - np.repeat(depths, ncol)
    loop_v = np.zeros(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", loop_v)
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", uv_v[loop_v].ravel())

    info = dict(n_sheet=n_sheet, flat=flat_all, band=band_idx, nx=ncol, nz=nz,
                fabric_width=L, notes=hd.notes, header=hd, verts=len(verts))
    return me, info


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
    return max(0.0008, min(0.003, 0.25 * c.resolution))


def setup_cloth(ob, c):
    mod = ob.modifiers.get(CLOTH) or ob.modifiers.new(CLOTH, "CLOTH")
    s = mod.settings
    s.quality = c.quality
    s.mass = c.mass
    s.air_damping = 1.0
    s.bending_model = "ANGULAR"
    s.tension_stiffness = s.compression_stiffness = s.shear_stiffness = c.tension
    s.bending_stiffness = c.bending
    s.vertex_group_mass = "Pin"
    s.pin_stiffness = 1.0
    s.use_dynamic_mesh = True
    s.use_sewing_springs = True
    s.sewing_force_max = 0.0
    col = mod.collision_settings
    col.collision_quality = 2
    col.distance_min = 0.005
    col.use_self_collision = c.self_collision
    col.self_distance_min = _self_distance(c)
    col.vertex_group_self_collisions = "Band"
    mod.point_cache.frame_start = 1
    mod.point_cache.frame_end = c.frames
    return mod


# ------------------------------------------------------------- (re)build

def _remove_mesh(me):
    """Remove a mesh and the shape-key animation that only it used."""
    key = me.shape_keys
    act = key.animation_data.action if key and key.animation_data else None
    bpy.data.meshes.remove(me)
    if act and act.users == 0:
        bpy.data.actions.remove(act)


def rebuild(ob):
    """Replace the object's mesh by a fresh prism with the cloth set up."""
    c = ob.curtain
    me, info = build_mesh(c)
    old = ob.data
    for m in [m for m in ob.modifiers if m.name in (CLOTH, THICK)]:
        ob.modifiers.remove(m)
    ob.vertex_groups.clear()
    ob.data = me
    if old and old.users == 0:
        _remove_mesh(old)

    ob.shape_key_add(name="Basis", from_mix=False)
    kb = ob.shape_key_add(name="Flat", from_mix=False)
    kb.data.foreach_set("co", info["flat"].ravel())
    kb.value = 0.0                       # new keys default to 1.0 in Blender 5.x

    n_sheet = info["n_sheet"]
    pin = ob.vertex_groups.new(name="Pin")
    pin.add(list(range(n_sheet, info["verts"])), 1.0, "REPLACE")
    band = ob.vertex_groups.new(name="Band")
    band.add([int(k) for k in info["band"]] + list(range(n_sheet, info["verts"])), 1.0, "REPLACE")

    mod = setup_cloth(ob, c)
    # Until a settle starts, show the prism as it is: the cloth stays off and
    # the Flat key unanimated, so scrubbing the timeline changes nothing.
    mod.show_viewport = mod.show_render = False
    build_helpers(ob, c, info["header"])

    c.state = "PRISM"
    c.n_sheet = n_sheet
    c.vert_count = n_sheet
    c.fabric_width = info["fabric_width"]
    c.notes = " | ".join(info["notes"])
    return info


# ----------------------------------------------------------------- settle

def prepare_settle(ob):
    """Animate the prism -> flat rest morph and switch the cloth on."""
    kb = ob.data.shape_keys.key_blocks["Flat"]
    kb.value = 0.0
    kb.keyframe_insert("value", frame=1)
    kb.value = 1.0
    kb.keyframe_insert("value", frame=1 + RAMP)
    mod = ob.modifiers[CLOTH]
    mod.show_viewport = mod.show_render = True
    mod.point_cache.frame_end = ob.curtain.frames


def finish(ob):
    """Replace the cloth object by its current evaluated (settled) shape."""
    c = ob.curtain
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    n_sheet = c.n_sheet
    if len(me.vertices) > n_sheet:
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index >= n_sheet], context="VERTS")
        bm.to_mesh(me)
        bm.free()
    me.name = ob.name
    old = ob.data
    for m in [m for m in ob.modifiers if m.name in (CLOTH, THICK)]:
        ob.modifiers.remove(m)
    ob.data = me
    ob.vertex_groups.clear()             # group names live on the mesh
    if old.users == 0:
        _remove_mesh(old)
    if c.thickness > 0:
        sol = ob.modifiers.new(THICK, "SOLIDIFY")
        sol.thickness = c.thickness
        sol.offset = 0.0
        sol.use_even_offset = False      # even thickness spikes at 180° folds
        sol.use_quality_normals = True
    c.state = "SETTLED"
