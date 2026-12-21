"""Mesh, cloth setup and settle for a curtain object.

Method: gather a flat sheet (see the project README for why).
  * The curtain is a FLAT sheet (u = distance along the fabric), which is
    also the cloth's rest state: no Dynamic Mesh, shape keys or anchors.
    The top of a rod pocket is bent into a sleeve around the rod before
    anything else (Header.wrap), and the sleeve gathers along the rod.
  * Only the header band is pinned. A Geometry Nodes modifier before the
    cloth FOLDS the pinned band from the flat sheet into the header profile,
    and the fabric below gathers and drapes by itself. What grows from 0 to 1
    is the fold angle, not the vertex position: every mesh edge along the
    band turns to f x its final heading, and the positions are the running
    sum of the edges. So the fabric keeps its length on the way. (Straight
    vertex paths squash a box pleat's return fold to nothing half-way.)
    All pleats share one f, so they never overtake each other.
  * An open curtain is gathered closed first, then pushed together: the same
    modifier turns every edge on from its closed to its open heading
    (opened.py). One side edge stays where it is, or the middle does.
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
OLD_THICK = "Curtain Thickness"     # Solidify that earlier versions added
NODE_GROUP = "Curtain Gather"
NODE_VERSION = 6

GATHER_START = 2.0  # frame the header starts to gather
STIFF_DEPTH = 0.10  # interlining of a stiffened header, below the top edge
STIFF_FADE = 0.05   # and the length over which its stiffness fades out
STIFF_NOISE = 1.0   # spread of bending / stretch stiffness around nominal
AIR_GATHER = 1.0    # air damping while gathering; raised to c.damping afterwards
AIR_RAMP = 20       # frames for that change
OPEN_REST = 20      # frames between closing and opening
OPEN_SPEED = 0.012  # how far the leading edge moves in one frame, m

ATTRS = ("cg_preview", "cg_t0", "cg_dur", "cg_row", "cg_pin", "cg_base",
         "cg_head", "cg_way", "cg_len0", "cg_len1",
         "cg_t1", "cg_dur1", "cg_head1", "cg_len2", "cg_side", "cg_first", "cg_wide")


# ----------------------------------------------------------------- params

def params(c):
    """CurtainSettings -> plain dict for profiles.header (cm for profile values)."""
    names = ("fullness", "spacing", "roundness", "header_depth", "gather", "allowance",
             "pinch_width", "fan_angle", "pinch_height", "cup_diameter", "face",
             "fold_depth", "pole_diameter", "eyelet_diameter", "eyelet_margin",
             "tab_width", "tab_length", "ruffle")
    p = {n: getattr(c, n) * 100.0 for n in names if n not in ("fullness", "roundness", "fan_angle")}
    p.update(fullness=c.fullness, roundness=c.roundness, fan_angle=math.degrees(c.fan_angle),
             type=c.type, width=c.width, res=c.resolution, seed=c.seed,
             irregularity=c.irregularity, position=c.position, tightness=c.tightness / 100.0,
             stack=c.stack)
    return p


def open_frames(c):
    """Frames it takes to push an open curtain together."""
    if c.position != "OPEN":
        return 0
    return max(c.gather_frames, round((c.width - c.hung_width) / OPEN_SPEED))


def gather_end(c):
    """Frame by which the header has its final shape."""
    opening = open_frames(c)
    return int(math.ceil(GATHER_START + c.gather_frames)) + (OPEN_REST + opening if opening else 0)


def total_frames(c):
    """Length of the simulation. c.frames is for the closed curtain."""
    opening = open_frames(c)
    return c.frames + (OPEN_REST + opening if opening else 0)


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


def _row_places(hd, depths):
    """For every row of the sheet: its y and z before it gathers, the direction
    in which its folds swing (unit vectors) and how far, relative to the
    header profile. Straight down, swinging in y, unless the top is bent into
    a sleeve around the rod; the sleeve is straight along the rail, so the
    sheet isn't stretched."""
    d = np.array(depths)
    n = len(d)
    way, size = np.tile((0.0, 1.0, 0.0), (n, 1)), np.ones(n)
    if not hd.wrap:
        return np.zeros(n), -d, way, size
    w = np.array(hd.wrap) * (-1.0, 1.0, 1.0, -1.0)      # Blender: -Y toward the room
    s = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(w[:, :2], axis=0).T))))
    y, z, dy, dz = (np.interp(d, s, w[:, k]) for k in range(4))
    below = d > s[-1]
    z[below] = w[-1, 1] - (d[below] - s[-1])
    size = np.hypot(dy, dz)
    bent = size > 1e-6
    way[bent, 1], way[bent, 2] = dy[bent] / size[bent], dz[bent] / size[bent]
    return y, z, way, size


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

def _mean_headings(pts, n):
    """Mean heading (unwrapped, radians) of each of n equal arc-length pieces
    of a fine polyline. Tells a +180 degree turn from a -180 degree one, which
    the coarse mesh edges alone can't."""
    d = np.diff(np.array(pts, dtype=float), axis=0)
    ln = np.hypot(d[:, 0], d[:, 1])
    keep = ln > 1e-9
    d, ln = d[keep], ln[keep]
    th = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
    cum = np.concatenate(([0.0], np.cumsum(ln)))
    integral = np.concatenate(([0.0], np.cumsum(th * ln)))
    grid = np.linspace(0.0, cum[-1], n + 1)
    return np.diff(np.interp(grid, cum, integral)) / (cum[-1] / n)


def _edges(x, y, want):
    """Headings and lengths of the edges of a polyline. want = the headings to
    expect, which tell full turns apart."""
    ex, ey = np.diff(x), np.diff(y)
    h = np.arctan2(ey, ex)
    return h + 2 * np.pi * np.round((want - h) / (2 * np.pi)), np.hypot(ex, ey)


def build_mesh(c):
    """Return (mesh, info). The mesh is the flat sheet with UVs and the gather
    attributes; info carries the vertex groups for the caller."""
    hd = profiles.header(params(c))
    secs = hd.sections
    final = (hd.opened or secs)[0][1]
    c.hung_width = final[-1][0] - final[0][0]
    L = profiles.arclen(secs[0][1])
    nx = max(2, round(L / c.resolution))
    ncol = nx + 1
    s = np.linspace(0.0, L, ncol)
    res = [np.array(profiles.resample(p, nx)) for _, p in secs]
    dz_head = head_spacing(c)
    # the fabric shrinks by unevenness / 2 on average: cut it that much longer
    height = c.height * (1.0 + 0.5 * c.unevenness)
    if hd.wrap:
        # depth now runs along the fabric: around the sleeve, then down
        height += hd.band + hd.wrap[-1][1]
    depths = row_depths(secs, hd.band, height, dz_head, c.row_spacing)
    nz = len(depths)
    ry, rz, way, size = _row_places(hd, depths)

    heads = [_mean_headings(p, nx) for _, p in secs]
    if hd.opened:
        open_res = [np.array(profiles.resample(p, nx)) for _, p in hd.opened]
        open_heads = [_mean_headings(p, nx) for _, p in hd.opened]

    def section_at(d, data):
        """The profile points (data=res) or headings (data=heads) at depth d."""
        if len(secs) == 1 or d <= secs[0][0]:
            return data[0]
        for (d0, _), (d1, _), r0, r1 in zip(secs[:-1], secs[1:], data[:-1], data[1:]):
            if d0 <= d <= d1:
                return r0 + (r1 - r0) * (d - d0) / (d1 - d0)
        return data[-1]

    # Pleat units along the rail differ in depth only, never in timing. A
    # vertex travels up to (L - width) / 2 along the rail, so even a small
    # difference in progress between two pleats makes one overtake the other.
    rng = random.Random(c.seed)
    prof0 = res[0]
    rep = hd.repeat if hd.repeat > 1e-4 else 0.1
    # straight ends belong to the outer pleats, whose units start where the
    # profile crosses the rail: a change of depth there makes no step
    x0, x1 = hd.waves or (prof0[:, 0].min(), prof0[:, 0].max())
    if hd.marks is None:
        unit = np.floor((np.clip(prof0[:, 0], x0, x1) - x0) / rep + 1e-6).astype(int)
    else:
        unit = np.searchsorted(hd.marks, prof0[:, 0])
    nunit = int(unit.max()) + 1
    u_amp = np.array([1.0 + c.irregularity * rng.uniform(-1, 1) for _ in range(nunit)])
    amp = u_amp[unit]

    flat = np.zeros((nz, ncol, 3))
    preview = np.zeros((nz, ncol, 3))
    pin = np.zeros((nz, ncol), dtype=bool)
    # fold data of the band rows; edge i runs from vertex i to i + 1
    head = np.zeros((nz, ncol))             # final heading of the edge
    len0 = np.zeros((nz, ncol))             # its flat length
    len1 = np.zeros((nz, ncol))             # its final length
    base = np.zeros((nz, ncol, 3))          # final row centre x, first vertex y
    head1 = np.zeros((nz, ncol))            # the same for the open curtain
    len2 = np.zeros((nz, ncol))
    first = np.zeros((nz, ncol))            # its first vertex y
    eps = 0.25 * dz_head
    for j, d in enumerate(depths):
        prof = section_at(d, res)
        # Blender: X along the rail, -Y toward the room, Z up; top edge at z = 0
        flat[j, :, 0] = s - L / 2.0
        flat[j, :, 1] = ry[j]
        flat[j, :, 2] = rz[j]
        tx, ty = prof[:, 0], -prof[:, 1] * amp * size[j]
        shown = (tx, ty)
        if hd.opened:
            # the depth of open folds follows from their uneven gaps
            prof1 = section_at(d, open_res)
            ox, oy = shown = prof1[:, 0], -prof1[:, 1] * size[j]
        preview[j, :, 0] = shown[0] - flat[j, :, 0]
        preview[j, :, 1:] = shown[1][:, None] * way[j, 1:]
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
        # minus: y is mirrored in ty
        head[j, :-1], len1[j, :-1] = _edges(tx, ty, -section_at(d, heads))
        len0[j, :-1] = L / nx
        base[j, :, 0] = 0.5 * (tx[0] + tx[-1])
        base[j, :, 1] = ty[0]
        if hd.opened:
            head1[j, :-1], len2[j, :-1] = _edges(ox, oy, -section_at(d, open_heads))
            first[j] = oy[0]

    verts = flat.reshape(-1, 3)
    faces = []
    for j in range(nz - 1):
        a, b = j * ncol, (j + 1) * ncol
        faces += [(a + i, b + i, b + i + 1, a + i + 1) for i in range(nx)]

    me = bpy.data.meshes.new("Curtain")
    me.from_pydata(verts.tolist(), [], faces)
    me.update()
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
    # a closed curtain just keeps its headings in the second step
    if not hd.opened:
        head1, len2, first = head, len1, base[:, :, 1]
    start1 = GATHER_START + c.gather_frames + OPEN_REST
    for name, typ, data in (("cg_preview", "FLOAT_VECTOR", preview),
                            ("cg_t1", "FLOAT", np.full((nz, ncol), start1)),
                            ("cg_dur1", "FLOAT", np.full((nz, ncol), float(max(1, open_frames(c))))),
                            ("cg_head1", "FLOAT", head1),
                            ("cg_len2", "FLOAT", len2),
                            ("cg_first", "FLOAT", first),
                            ("cg_side", "FLOAT", np.full((nz, ncol), 0.5 * hd.side)),
                            ("cg_wide", "FLOAT", np.full((nz, ncol), secs[0][1][-1][0] - secs[0][1][0][0])),
                            ("cg_t0", "FLOAT", np.full((nz, ncol), GATHER_START)),
                            ("cg_dur", "FLOAT", np.full((nz, ncol), float(c.gather_frames))),
                            ("cg_row", "INT", np.repeat(np.arange(nz), ncol)),
                            ("cg_pin", "FLOAT", pin.astype(float)),
                            ("cg_base", "FLOAT_VECTOR", base),
                            ("cg_head", "FLOAT", head),
                            ("cg_way", "FLOAT_VECTOR", np.repeat(way, ncol, axis=0)),
                            ("cg_len0", "FLOAT", len0),
                            ("cg_len1", "FLOAT", len1)):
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

    # The Bend weights span the fabric's own range, and up to the stiffened
    # header if it is stiffer: full at the top, fading out below STIFF_DEPTH.
    lo, hi = _bend_range(c)
    if hi > lo:
        own = weights["Bend"] * 1.6 * STIFF_NOISE * c.bending / (hi - lo)
        if c.header_stiffness > c.bending:
            fade = np.clip((STIFF_DEPTH + STIFF_FADE - np.repeat(depths, ncol)) / STIFF_FADE, 0.0, 1.0)
            own = np.maximum(own, fade)
        weights["Bend"] = own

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
    Preview off -> pinned vertices fold along their row, with
        f    = smoothstep(frame; cg_t0, cg_t0 + cg_dur)
        g    = smoothstep(frame; cg_t1, cg_t1 + cg_dur1), the opening
        edge = mix(mix(cg_len0, cg_len1, f), cg_len2, g)
               * (cos, sin)(mix(f * cg_head, cg_head1, g))
        x    = sum of the edges before the vertex - half the row's sum + f * cg_base.x
               + cg_side * max(0, cg_wide - the row's sum)
        q    = sum of the edges before the vertex + mix(f * cg_base.y, cg_first, g)
        y, z = the row's own place + q * cg_way
    (cg_way is the y axis, except in a sleeve around a rod)"""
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

    def node(kind, x, y, **props):
        n = N.new(kind)
        n.location = (x, y)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def feed(socket, v):
        if isinstance(v, bpy.types.NodeSocket):
            Lk.new(v, socket)
        else:
            socket.default_value = v

    def attr(name, typ, x, y):
        n = node("GeometryNodeInputNamedAttribute", x, y, data_type=typ)
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]

    def math_(op, x, y, *args):
        n = node("ShaderNodeMath", x, y, operation=op)
        for sock, v in zip(n.inputs, args):
            feed(sock, v)
        return n.outputs[0]

    def vec(op, x, y, *args):
        n = node("ShaderNodeVectorMath", x, y, operation=op)
        for sock, v in zip(n.inputs, args):
            feed(sock, v)
        return n.outputs["Vector"]

    def scale(x, y, v, factor):
        n = node("ShaderNodeVectorMath", x, y, operation="SCALE")
        feed(n.inputs[0], v)
        feed(n.inputs["Scale"], factor)
        return n.outputs["Vector"]

    gi, go = node("NodeGroupInput", 900, 300), node("NodeGroupOutput", 1500, 200)

    frame = node("GeometryNodeInputSceneTime", -1300, 350).outputs["Frame"]

    def progress(start, length, y):
        t0 = attr(start, "FLOAT", -1300, y)
        t1 = math_("ADD", -1100, y - 100, t0, attr(length, "FLOAT", -1300, y - 150))
        mr = node("ShaderNodeMapRange", -900, y + 50, data_type="FLOAT",
                  interpolation_type="SMOOTHSTEP", clamp=True)
        feed(mr.inputs["Value"], frame)
        feed(mr.inputs["From Min"], t0)
        feed(mr.inputs["From Max"], t1)
        return mr.outputs["Result"]

    def mix(x, y, a, b, factor):
        return math_("ADD", x, y, a,
                     math_("MULTIPLY", x - 150, y - 100, math_("SUBTRACT", x - 300, y - 100, b, a), factor))

    f = progress("cg_t0", "cg_dur", 200)
    g = progress("cg_t1", "cg_dur1", 700)

    # the edge after each vertex, turned to f x its closed heading, then on to
    # the open one
    ang = math_("MULTIPLY", -650, 50, attr("cg_head", "FLOAT", -900, -50), f)
    ang = mix(-500, 500, ang, attr("cg_head1", "FLOAT", -900, 500), g)
    ln = mix(-450, -200, attr("cg_len0", "FLOAT", -900, -200), attr("cg_len1", "FLOAT", -900, -350), f)
    ln = mix(-450, -450, ln, attr("cg_len2", "FLOAT", -900, -500), g)
    xy = node("ShaderNodeCombineXYZ", -300, 100)
    feed(xy.inputs["X"], math_("COSINE", -450, 100, ang))
    feed(xy.inputs["Y"], math_("SINE", -450, -50, ang))
    edge = scale(-100, 50, xy.outputs["Vector"], ln)

    # running sum along the row, centred on the rail
    acc = node("GeometryNodeAccumulateField", 80, 50, data_type="FLOAT_VECTOR", domain="POINT")
    feed(acc.inputs[0], edge)
    feed(acc.inputs[1], attr("cg_row", "INT", -100, -150))
    half = vec("MULTIPLY", 280, -50, acc.outputs["Total"], (0.5, 0.0, 0.0))
    pos = vec("SUBTRACT", 450, 50, acc.outputs["Trailing"], half)
    pos = vec("ADD", 600, 50, pos,
              scale(450, -150, attr("cg_base", "FLOAT_VECTOR", 280, -250), f))
    # opening: towards the stacking side, and the first vertex's own y
    total = node("ShaderNodeSeparateXYZ", 280, -400)
    feed(total.inputs[0], acc.outputs["Total"])
    closer = math_("MAXIMUM", 600, -400, 0.0,
                   math_("SUBTRACT", 450, -400, attr("cg_wide", "FLOAT", 280, -500), total.outputs["X"]))
    base = node("ShaderNodeSeparateXYZ", 280, -650)
    feed(base.inputs[0], attr("cg_base", "FLOAT_VECTOR", 100, -650))
    shift = node("ShaderNodeCombineXYZ", 900, -450)
    feed(shift.inputs["X"], math_("MULTIPLY", 750, -400, attr("cg_side", "FLOAT", 600, -550), closer))
    feed(shift.inputs["Y"], math_("MULTIPLY", 750, -600, g, math_(
        "SUBTRACT", 600, -700, attr("cg_first", "FLOAT", 450, -750), base.outputs["Y"])))
    pos = vec("ADD", 700, 50, pos, shift.outputs["Vector"])

    # the folds swing along the row's own direction instead of y
    part = node("ShaderNodeSeparateXYZ", 750, 250)
    feed(part.inputs[0], pos)
    along = node("ShaderNodeCombineXYZ", 900, 250)
    feed(along.inputs["X"], part.outputs["X"])
    pos = vec("ADD", 1050, 250, along.outputs["Vector"],
              scale(900, 400, attr("cg_way", "FLOAT_VECTOR", 750, 450), part.outputs["Y"]))

    # offset from the place in the sheet, in x and along the swing, for pinned vertices only
    flat = vec("MULTIPLY", 600, -150, node("GeometryNodeInputPosition", 450, -300).outputs[0],
               (1.0, 0.0, 0.0))
    off = scale(900, 50, vec("SUBTRACT", 750, 50, pos, flat),
                attr("cg_pin", "FLOAT", 750, -150))

    sw = node("GeometryNodeSwitch", 1100, 100, input_type="VECTOR")
    feed(sw.inputs["Switch"], gi.outputs["Preview"])
    feed(sw.inputs["False"], off)
    feed(sw.inputs["True"], attr("cg_preview", "FLOAT_VECTOR", 900, -150))
    sp = node("GeometryNodeSetPosition", 1300, 200)
    feed(sp.inputs["Geometry"], gi.outputs["Geometry"])
    feed(sp.inputs["Offset"], sw.outputs["Output"])
    feed(go.inputs["Geometry"], sp.outputs["Geometry"])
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
    secs0 = (hd.opened or hd.sections)[0][1]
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
            wire = profiles.RING_WIRE / 100.0
            bm = bmesh.new()
            for x in xs:
                # ring in the fabric plane at the crossing point
                k = min(range(len(secs0)), key=lambda i: abs(secs0[i][0] - x) + abs(secs0[i][1]))
                a, b = secs0[max(k - 1, 0)], secs0[min(k + 1, len(secs0) - 1)]
                ang = math.atan2(-(b[1] - a[1]), b[0] - a[0])
                _torus(bm, (x, 0.0, z), r + wire, wire, ang)
            _helper(ob, ob.name + "_Rings", bm)
        elif h[0] == "TABS":
            _, zc, pr, tw, xs = h
            bm = bmesh.new()
            ro = pr + 0.003
            # from the seam on the fabric's top edge, straight to the pole,
            # around it and back to the same seam
            n, low = 16, math.asin(min(1.0, ro / zc))
            path = [(0.0, 0.0)]
            for i in range(n + 1):
                a = -low + (math.pi + 2.0 * low) * i / n
                path.append((-ro * math.cos(a), zc + ro * math.sin(a)))
            path.append((0.0, 0.0))
            for x in xs:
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
            bm.faces.new((a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k]))


# ------------------------------------------------------------ cloth setup

def _bend_range(c):
    """Bending stiffness at weight 0 and 1 of the Bend group."""
    lo, hi = c.bending * (1 - 0.8 * STIFF_NOISE), c.bending * (1 + 0.8 * STIFF_NOISE)
    return lo, max(hi, c.header_stiffness)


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
    s.bending_stiffness, s.bending_stiffness_max = _bend_range(c)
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
    mod.point_cache.frame_end = total_frames(c)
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
    for m in [m for m in ob.modifiers if m.name in (CLOTH, GATHER, OLD_THICK)]:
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
    # ahead of the user's own modifiers (Solidify...): simulate the bare sheet
    ob.modifiers.move(len(ob.modifiers) - 1, 1)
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
    mod.point_cache.frame_end = total_frames(c)


def finish(ob):
    """Replace the cloth object by its current evaluated (settled) shape."""
    c = ob.curtain
    # the user's own modifiers stay on the object: keep them out of the mesh
    shown = [m for m in ob.modifiers if m.name not in (CLOTH, GATHER) and m.show_viewport]
    for m in shown:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    for m in shown:
        m.show_viewport = True
    for name in ATTRS:
        at = me.attributes.get(name)
        if at:
            me.attributes.remove(at)
    me.name = ob.name
    old = ob.data
    for m in [m for m in ob.modifiers if m.name in (CLOTH, GATHER)]:
        ob.modifiers.remove(m)
    _clear_keys(ob)
    ob.data = me
    ob.vertex_groups.clear()             # group names live on the mesh
    if old.users == 0:
        bpy.data.meshes.remove(old)
    c.state = "SETTLED"
