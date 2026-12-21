"""Plan-view header cross-sections for every pleat type.

Pure Python (no bpy), so it can be tested on its own.

Geometry is built in centimetres (as in pleat_types/make_sketches.py) and
returned in metres. Plan-view axes: x along the rail, y = 0 on the rail line,
+y toward the room.

`header(p)` is the entry point. It takes a parameter dict (see DEFAULTS) and
returns a Header with:
    sections   [(depth below top, polyline)] - lofted top to bottom; rows below
               the last section use the last one (the preview)
    band       depth of the held header, m
    pin        pinning rule: ("band",) or ("spots", depth, [x...], half_width)
    wrap       cross-section of a sleeve the top of the sheet is bent into, from
               its first row to the end of the band: (y, z, dy, dz), see
               sleeve(); None = a flat sheet
    helpers    rod / tab geometry to add next to the curtain
    notes      simulation proxies the user should know about
    opened     the same sections pushed together (an open curtain), or None;
               helpers then belong to this state

With position = "OPEN" the closed sections stay as they are: the curtain is
gathered closed first and then opened. See opened.py.
"""

import math
import random
from dataclasses import dataclass, field

# --------------------------------------------------------------- the types

TYPES = [
    ("WAVE", "Wave / Ripplefold", "Regular S-curve; the fabric crosses the track at every carrier"),
    ("PENCIL", "Pencil pleat", "Tight irregular gathers from corded heading tape"),
    ("PINCH_SINGLE", "Single pinch", "One loop per pleat, stitched below the top"),
    ("PINCH_DOUBLE", "Double pinch", "Two folds, fanned at the top edge and pinched below"),
    ("PINCH_TRIPLE", "Triple pinch (French)", "Three folds, fanned at the top edge and pinched below"),
    ("GOBLET", "Goblet pleat", "Round open cup above a pinched base"),
    ("BOX", "Box pleat", "Flat faces, fabric folded back behind each joint"),
    ("BOX_INVERTED", "Inverted box pleat", "Folds meet on the room side, flat back"),
    ("EYELET", "Eyelet / Grommet", "Deep soft waves through rings on a pole"),
    ("TAB_TOP", "Tab top", "Fabric loops over a pole, soft scallops between tabs"),
    ("ROD_POCKET", "Rod pocket", "Sleeve bunched on a rod"),
]

# Per-type presets (cm unless stated), applied when the type changes:
# heading values, then the mesh (res = spacing along the fabric, row = row
# spacing below the header) and the simulation (frames; gather_frames = frames one
# pleat takes to gather). Simple wave-like headings settle well on a coarse
# mesh; pinches, goblets, boxes and gathers need about 1 cm along the fabric
# for a clean header.
DEFAULTS = {
    "WAVE": dict(fullness=2.0, spacing=6.0, roundness=0.75, header_depth=3.0,
                 res=2.0, row=3.5, frames=200, gather_frames=50),
    "PENCIL": dict(fullness=2.5, gather=0.8, spacing=8.0, header_depth=7.5,
                   res=0.7, row=3.5, frames=250, gather_frames=60),
    "PINCH_SINGLE": dict(spacing=10.0, allowance=12.0, pinch_width=1.0,
                         header_depth=10.0, res=1.0, row=3.5, frames=300, gather_frames=60),
    "PINCH_DOUBLE": dict(spacing=10.0, allowance=14.0, pinch_width=1.2, fan_angle=18.0,
                         pinch_height=9.0, res=1.0, row=3.5, frames=300, gather_frames=60),
    "PINCH_TRIPLE": dict(spacing=10.0, allowance=18.0, pinch_width=1.5, fan_angle=32.0,
                         pinch_height=9.0, res=1.0, row=3.5, frames=300, gather_frames=60),
    "GOBLET": dict(spacing=12.0, cup_diameter=4.5, pinch_width=1.2, header_depth=10.0,
                   res=1.0, row=3.5, frames=300, gather_frames=60),
    "BOX": dict(face=10.0, fold_depth=4.0, header_depth=12.0, res=1.0, row=3.5,
                frames=300, gather_frames=60),
    "BOX_INVERTED": dict(face=10.0, fold_depth=4.0, header_depth=12.0, res=1.0, row=3.5,
                         frames=300, gather_frames=60),
    "EYELET": dict(fullness=1.9, spacing=9.0, pole_diameter=2.8, eyelet_diameter=4.0,
                   eyelet_margin=2.5, roundness=0.75,
                   res=2.0, row=4.0, frames=200, gather_frames=50,
                   mass=1.0, bending=2.0, tension=80.0, header_stiffness=100.0),
    "TAB_TOP": dict(fullness=1.35, spacing=12.0, pole_diameter=2.5, tab_width=4.0,
                    tab_length=6.0, res=2.0, row=4.0, frames=200, gather_frames=50,
                    mass=1.0, bending=2.0, tension=80.0, header_stiffness=100.0),
    "ROD_POCKET": dict(fullness=2.6, gather=1.3, pole_diameter=1.6, ruffle=0.0,
                       res=0.8, row=3.5, frames=250, gather_frames=60),
}

# Mesh spacing along the fabric (cm) of an open curtain, where it differs: the
# coarse meshes above can't follow folds this tight, and the hem tangles.
OPEN_RES = {"WAVE": 1.2, "EYELET": 1.35, "TAB_TOP": 1.35}

# The fabric (cloth settings, no unit conversion) of types that don't set their
# own above. Eyelet and tab top curtains are heavy, with a stiffened top.
FABRIC = dict(mass=0.3, bending=0.5, tension=40.0, header_stiffness=0.0)

RING_WIRE = 0.4  # radius of the eyelet ring's tube, cm

# The narrowest feature the mesh can carry, in mesh spacings. Pinned header
# loops are placed exactly, so they need few; smaller ones are widened (see
# Header.notes).
MIN_PINCH_SPACINGS = 1.0
MIN_GATHER_SPACINGS = 1.5


@dataclass
class Header:
    sections: list
    band: float
    pin: tuple = ("band",)
    helpers: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    repeat: float = 0.0
    fullness: float = 0.0
    waves: tuple = None         # x range of the repeating part, without straight ends
    wrap: list = None
    marks: list = None          # borders of uneven pleat units
    opened: list = None
    side: float = 0.0           # where an open curtain stacks: -1 left, 0 centre, 1 right


# ----------------------------------------------------------------- helpers

def arclen(pts):
    return sum(math.dist(a, b) for a, b in zip(pts[:-1], pts[1:]))


def chaikin(pts, iterations=2):
    """Corner-cutting smoothing that keeps both endpoints fixed."""
    for _ in range(iterations):
        out = [pts[0]]
        for a, b in zip(pts[:-1], pts[1:]):
            out.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            out.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        out.append(pts[-1])
        pts = out
    return pts


def solve(f, target, lo, hi, steps=60):
    """Bisection for monotonically increasing f."""
    for _ in range(steps):
        mid = 0.5 * (lo + hi)
        if f(mid) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def resample(pts, n):
    """n + 1 points evenly spaced along the polyline's arc length."""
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
    return out


def alternating_waves(half_spacings, amps, exponent=1.0, samples=24):
    """Half-waves alternating room side / wall side, crossing the rail at
    every attachment point. exponent < 1 gives rounder, fuller lobes."""
    pts, x = [], 0.0
    for i, (s, a) in enumerate(zip(half_spacings, amps)):
        sign = 1.0 if i % 2 == 0 else -1.0
        last = i == len(half_spacings) - 1
        for j in range(samples + (1 if last else 0)):
            t = j / samples
            pts.append((x + s * t, sign * a * math.sin(math.pi * t) ** exponent))
        x += s
    return pts, x


def odd_count(span, size, minimum=3):
    """Odd number of half-waves nearest span / size: the first and the last
    half-wave then lie on the same side (the room side), so both edges of the
    panel look alike. The attachment count (half-waves + 1) is even."""
    n = 2 * round((span / size - 1.0) / 2.0) + 1
    return max(minimum, n)


# ------------------------------------------------------------ the profiles

def with_tails(pts, length, samples=12):
    """Straight fabric ends past the first and the last attachment point. Each
    carries on in the direction in which the wave reaches the rail there."""
    def end(p, q):          # from p, away from its neighbour q
        k = length / math.dist(p, q) / samples
        return [(p[0] + (p[0] - q[0]) * k * j, p[1] + (p[1] - q[1]) * k * j)
                for j in range(1, samples + 1)]

    return end(pts[0], pts[1])[::-1] + pts + end(pts[-1], pts[-2])


def wave_profile(span, half_spacing, fullness, exponent, ends=False, samples=24):
    """ends: straight ends (with_tails) back to the wall side of the waves,
    inside the same span."""
    # a straight end is this long along the rail, in half-waves
    run = 1.0 / (samples * math.sin(math.pi / samples) ** exponent) if ends else 0.0
    n = odd_count(span / half_spacing - 2.0 * run, 1.0)
    hs = span / (n + 2.0 * run)

    def make(a):
        pts, _ = alternating_waves([hs] * n, [a] * n, exponent, samples)
        if ends:
            pts = with_tails(pts, math.dist(pts[0], pts[1]) * a / pts[1][1])
        return pts

    amp = solve(lambda a: arclen(make(a)) / span, fullness, 0.01, 60.0)
    return make(amp), [i * hs for i in range(n + 1)], 2 * hs


def tab_profile(span, spacing, tab, fullness, seed, samples=24):
    """The fabric runs flat along the rail under each tab, so a tab meets it
    over its whole width, and swings out between the tabs. Nothing makes
    neighbouring folds alternate, so the side of each one is random (a little
    more often the room side), and the tabs are not quite evenly spaced. Every
    fold has the same fabric. The outer tabs end flush with the side edges.
    Returns (pts, tab centres, mean spacing, tab width, sides, fold length)."""
    n = odd_count(span - tab, spacing)
    tab = min(tab, 0.6 * span / (n + 1))        # leave room for the waves
    hs = (span - tab) / n
    rng = random.Random(seed)
    sides = [1.0 if rng.random() < 0.6 else -1.0 for _ in range(n)]
    if len(set(sides)) == 1:
        sides[n // 2] *= -1.0
    gaps = [1.0 + 0.12 * (2.0 * rng.random() - 1.0) for _ in range(n)]
    gaps = [g * (hs - tab) * n / sum(gaps) for g in gaps]
    length = max((span * fullness - tab * (n + 1)) / n, 1.001 * max(gaps))

    def fold(gap, a):
        return [(gap * j / samples, a * math.sin(math.pi * j / samples) ** 2)
                for j in range(samples + 1)]

    pts, attach, x = [(0.0, 0.0)], [tab / 2.0], tab
    for g, side in zip(gaps, sides):
        amp = solve(lambda a: arclen(fold(g, a)), length, 0.0, 60.0, 40)
        pts += [(x + u, side * v) for u, v in fold(g, amp)]
        x += g + tab
        attach.append(x - tab / 2.0)
    pts.append((span, 0.0))
    return pts, attach, hs, tab, sides, length


def gathered_profile(span, half_period, fullness, seed, period_spread=0.3, amp_spread=0.35):
    """Irregular gathers (pencil, rod pocket). Seeded, so repeatable."""
    rng = random.Random(seed)
    n = odd_count(span, half_period)
    sp = [1.0 + period_spread * (2.0 * rng.random() - 1.0) for _ in range(n)]
    k = span / sum(sp)
    sp = [s * k for s in sp]
    rel = [1.0 + amp_spread * (2.0 * rng.random() - 1.0) for _ in range(n)]
    f = lambda a: arclen(alternating_waves(sp, [a * r for r in rel], samples=12)[0]) / span
    amp = solve(f, fullness, 0.01, 30.0)
    pts, _ = alternating_waves(sp, [amp * r for r in rel], samples=12)
    return pts


def _taut(rho, start, seam, side, n=24):
    """Fabric pulled taut from `start` over a circle of radius rho round the
    origin down to `seam`, on the room side (side = 1) or the wall side (-1).
    start None = the top of the circle. Always the same number of points."""
    def touch(p, turn):     # angle where the line from p touches the circle
        return (math.atan2(p[1], side * p[0]) +
                turn * math.acos(min(1.0, rho / math.hypot(*p))))
    t0 = math.pi / 2 if start is None else touch(start, -1.0)
    t1 = touch(seam, 1.0)
    arc = [(side * rho * math.cos(t0 + (t1 - t0) * i / n), rho * math.sin(t0 + (t1 - t0) * i / n))
           for i in range(n + 1)]
    return ([start] if start else []) + arc + [seam]


def sleeve(pole_r, swing, ruffle, clear=0.15, gap=0.15, top=0.3):
    """Cross-section of a rod pocket that hangs on its rod. Returns
    (path, height of the rod's centre). The path runs from the seam under the
    rod up the back, over the rod and down the front to the same seam; the
    top is at z = 0. Its points are (y, z, dy, dz): where the gathers swing by
    q (-swing..swing, + to the room), the fabric is at (y + q dy, z + q dz).

    Both extremes are fabric pulled taut by the curtain's weight, from the
    top of the rod to the seam. The valleys (q = -swing) lie on the rod, the
    ridges (q = swing) stand off it, only `top` of the full swing where the
    weight presses them down. Below the seam the fabric swings in full. A
    ruffle stands on a second seam, just above the rod."""
    R = pole_r + clear
    rise = 2.0 * top * swing                    # ridges above valleys, on the rod
    low = -max(R + rise + 1.0, R + 1.2 * swing)
    high = R + rise + 0.3

    def half(q, side):
        rho = R + (rise if q > 0 else 0.0)
        g = side * gap
        if ruffle <= 0.0:
            return _taut(rho, None, (q + g, low), side)
        return ([(0.8 * q, high + ruffle + gap), (0.8 * q + g, high + ruffle)] +
                _taut(rho, (top * q + g, high), (q + g, low), side))

    def loop(q):
        return half(q, -1.0)[:0:-1] + half(q, 1.0)

    valley, ridge = loop(-swing), loop(swing)
    z0 = max(z for _, z in ridge)
    path = [((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0 - z0,
             (b[0] - a[0]) / (2.0 * swing), (b[1] - a[1]) / (2.0 * swing))
            for a, b in zip(valley, ridge)]
    return path, -z0


def lobes(x0, base, k, angles_deg, depth, valley=0.3, r_factor=0.45):
    """k narrow loops fanning out from one pinch point of width `base`.
    The point count depends only on k, so fanned and closed versions of the
    same pleat correspond point by point and can be lofted directly."""
    w = base / k
    r = w * r_factor
    pts = [(x0, 0.0)]
    for j in range(k):
        cx = x0 + w * (j + 0.5)
        th = math.radians(angles_deg[j])
        u = (math.sin(th), math.cos(th))
        n = (math.cos(th), -math.sin(th))
        c = (cx + u[0] * depth, u[1] * depth)
        for m in range(13):
            phi = math.pi * (1.0 - m / 12.0)
            pts.append((c[0] + r * (math.cos(phi) * n[0] + math.sin(phi) * u[0]),
                        c[1] + r * (math.cos(phi) * n[1] + math.sin(phi) * u[1])))
        if j < k - 1:
            pts.append((x0 + w * (j + 1), valley))
    pts.append((x0 + base, 0.0))
    return chaikin(pts, 2)


def goblet(x0, base, radius, neck=1.5, samples=48):
    """Pinched base with a round open cup above it."""
    cx = x0 + base / 2.0
    half = min(base / 2.0, radius * 0.99)
    cy = neck + math.sqrt(radius ** 2 - half ** 2)
    a_left = math.atan2(neck - cy, x0 - cx)
    sweep = 2.0 * math.pi - 2.0 * math.asin(half / radius)
    pts = [(x0, 0.0), (x0, neck)]
    for m in range(1, samples):
        a = a_left - sweep * m / samples
        pts.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    pts += [(x0 + base, neck), (x0 + base, 0.0)]
    return chaikin(pts, 1)


def flat(x0, x1, bow, t0, t1, samples=12):
    """Part of the flat space between pleats, bowing slightly toward the room."""
    return [(x0 + (x1 - x0) * j / samples,
             bow * math.sin(math.pi * (t0 + (t1 - t0) * j / samples)))
            for j in range(samples + 1)]


def pinch_row(span, space, base, group, size, bow=0.4):
    """Flats and pleat groups across the rail. group(x0, size) -> polyline."""
    n = max(1, round(span / (space + base)))
    space = span / n - base
    pts, attach, x = [], [], 0.0
    for _ in range(n):
        pts += flat(x, x + space / 2.0, bow, 0.5, 1.0)
        x += space / 2.0
        pts += group(x, size)[1:]
        attach.append(x + base / 2.0)
        x += base
        pts += flat(x, x + space / 2.0, bow, 0.0, 0.5)[1:]
        x += space / 2.0
    return pts, attach, space + base


def box_profile(span, face, fold_depth, inverted=False, gap=0.35):
    """Box pleat: flat faces, fabric folded back behind each joint."""
    n = max(1, round(span / face))
    face = span / n
    d, e, sgn = 0.25, 0.15, (-1.0 if inverted else 1.0)
    g = gap * sgn
    pts = [(0.0, g), (d, g)]
    for i in range(n):
        right = (i + 1) * face
        pts.append((right - d, g))
        if i == n - 1:
            break
        q = fold_depth
        pts += [(right - d + e, g / 2), (right - d, 0.0),
                (right - q, 0.0), (right - q - e, -g / 2), (right - q, -g),
                (right + q, -g), (right + q + e, -g / 2), (right + q, 0.0),
                (right + d, 0.0), (right + d - e, g / 2), (right + d, g)]
    pts.append((span, g))
    return chaikin(pts, 3), face


# ------------------------------------------------------------ entry point

def header(p):
    """p: dict with 'type', 'width' and 'res' in metres; the rest in cm as
    DEFAULTS. For an open curtain also position = "OPEN", tightness (0..1) and
    stack = "LEFT", "CENTER" or "RIGHT"."""
    from . import opened as op                  # it needs this module first
    t = p["type"]
    span = p["width"] * 100.0
    res = p["res"] * 100.0           # mesh spacing along the fabric, cm
    notes = []

    def proxy(value, minimum, what):
        if value < minimum - 1e-6:
            notes.append(f"{what} {value:.1f} cm is simulated as {minimum:.1f} cm "
                         f"(mesh resolution {res:.1f} cm)")
            return minimum
        return value

    band = p.get("header_depth", 10.0)
    pin = ("band",)
    helpers = []
    sections = None
    waves = None
    wrap = None
    marks = None
    is_open = p.get("position") == "OPEN"
    tight = p.get("tightness", 1.0)
    rng = random.Random(p["seed"] * 31 + 5)
    rnd = [p.get("irregularity", 0.0) * 2.0 * (2.0 * rng.random() - 1.0) for _ in range(3000)]
    opened = new_attach = None

    if t in ("WAVE", "EYELET"):
        pts, attach, repeat = wave_profile(span, p["spacing"], p["fullness"],
                                           p.get("roundness", 1.0),
                                           ends=(t == "EYELET"))
        waves = (attach[0], attach[-1])
        if t == "EYELET":
            r = p["eyelet_diameter"] / 2.0
            # eyelet centre below the top edge: the fabric above, then the ring
            drop = p["eyelet_margin"] + 2.0 * RING_WIRE + r
            band = drop + r + 1.0
            pin = ("spots", band, attach, r + 1.0)
            helpers.append(("ROD", -drop, p["pole_diameter"] / 2.0))
            helpers.append(("RINGS", -drop, r, [x for x in attach]))
        sections = [(0.0, pts)]
        if is_open:
            pts, new_attach = op.wave(pts, attach, op.EYELET_TIGHT if t == "EYELET" else op.WAVE_TIGHT,
                                      tight, rnd, with_tails)
            opened = [(0.0, pts)]

    elif t == "TAB_TOP":
        pts, attach, repeat, tw, sides, length = tab_profile(
            span, p["spacing"], p["tab_width"], p["fullness"], p["seed"])
        marks = attach[1:-1]
        if tw < p["tab_width"] - 1e-6:
            notes.append(f"Tab width {p['tab_width']:.1f} cm is reduced to {tw:.1f} cm "
                         f"to leave room between the tabs")
        waves = (attach[0], attach[-1])
        # Held along the whole top edge, not only at the tabs: next to a tab
        # the fabric runs along the rail, so free fabric between two tabs
        # could swing to either side.
        band = 2.0
        pole_r = p["pole_diameter"] / 2.0
        helpers.append(("ROD", p["tab_length"], pole_r))
        helpers.append(("TABS", p["tab_length"], pole_r, tw, attach))
        sections = [(0.0, pts)]
        if is_open:
            pts, new_attach = op.tabs(attach, tw, sides, length, tight,
                                      [max(-1.0, min(1.0, 3.0 * v)) for v in rnd])
            opened = [(0.0, pts)]

    elif t in ("PENCIL", "ROD_POCKET"):
        hp = proxy(p["gather"], MIN_GATHER_SPACINGS * res, "Gather size")
        spread = (0.3, 0.35) if t == "PENCIL" else (0.45, 0.5)
        pts = gathered_profile(span, hp, p["fullness"], p["seed"], *spread)
        repeat = 2 * hp
        sections = [(0.0, pts)]
        swing = max(abs(y) for _, y in pts) * (1.0 + p.get("irregularity", 0.0))
        if is_open and t == "PENCIL":
            # the hooks, and the folds of the tape between them
            hook = span / max(1, round(span / p["spacing"]))
            peaks = [abs(y) for (_, a), (_, y), (_, b) in zip(pts, pts[1:], pts[2:])
                     if abs(y) > max(abs(a), abs(b))]
            thick = 1.5 * 2.0 * sum(peaks) / len(peaks)     # the gathers are uneven
            opened = [(0.0, op.tape(pts, span, hook, thick + op.TAPE_GAP, tight, back=False))]
        elif is_open:
            opened = [(0.0, op.gathers(pts, 12, tight))]
            swing = max(swing, max(abs(y) for _, y in opened[0][1]))
        if t == "ROD_POCKET":
            wrap, z_rod = sleeve(p["pole_diameter"] / 2.0, swing, p["ruffle"])
            band = arclen([q[:2] for q in wrap])
            helpers.append(("ROD", z_rod, p["pole_diameter"] / 2.0))

    elif t in ("PINCH_SINGLE", "PINCH_DOUBLE", "PINCH_TRIPLE"):
        k = {"PINCH_SINGLE": 1, "PINCH_DOUBLE": 2, "PINCH_TRIPLE": 3}[t]
        b = proxy(p["pinch_width"], MIN_PINCH_SPACINGS * res, "Pinch width")
        fan = p.get("fan_angle", 0.0)
        angles = [0.0] if k == 1 else [-fan + 2 * fan * j / (k - 1) for j in range(k)]
        top_group = lambda x, s: lobes(x, b, k, angles, s)
        closed_group = lambda x, s: lobes(x, b, k, [0.0] * k, s, r_factor=0.35)
        alw = p["allowance"]
        s_top = solve(lambda s: arclen(top_group(0.0, s)), alw, 0.05, 40.0)
        top, attach, repeat = pinch_row(span, p["spacing"], b, top_group, s_top)
        if k == 1:
            sections = [(0.0, top)]
        else:
            s_cl = solve(lambda s: arclen(closed_group(0.0, s)), alw, 0.05, 40.0)
            closed, _, _ = pinch_row(span, p["spacing"], b, closed_group, s_cl)
            h = p["pinch_height"]
            # fixed header: fanned top edge -> closed pinch -> fanned lower edge
            sections = [(0.0, top), (h, closed), (2.0 * h, top)]
            band = 2.0 * h
        if is_open:
            fan = op.fan_angle(fan, k, b, alw, tight) if k > 1 else 0.0
            angles = [0.0] if k == 1 else [-fan + 2 * fan * j / (k - 1) for j in range(k)]
            groups = [lobes(0.0, b, k, angles,
                            solve(lambda s: arclen(lobes(0.0, b, k, angles, s)), alw, 0.05, 40.0))]
            if k > 1:
                groups.append(closed_group(0.0, s_cl))
            n = len(attach)
            rows, new_attach = op.pinch(n, span / n - b, b, arclen(top) / n - alw, op.PINCH_GAP,
                                        tight, rnd, groups)
            opened = [(d, rows[i % 2]) for i, (d, _) in enumerate(sections)]

    elif t == "GOBLET":
        b = proxy(p["pinch_width"], MIN_PINCH_SPACINGS * res * 0.5, "Pinch width")
        radius = max(p["cup_diameter"] / 2.0, b / 2.0 + 0.2)
        pts, attach, repeat = pinch_row(span, p["spacing"], b, lambda x, s: goblet(x, b, s), radius)
        sections = [(0.0, pts)]
        if is_open:
            cup, n = goblet(0.0, b, radius), len(attach)
            rows, new_attach = op.pinch(n, span / n - b, b, arclen(pts) / n - arclen(cup),
                                        2.0 * radius + op.CUP_GAP - b, tight,
                                        [abs(v) for v in rnd], [cup])
            opened = [(0.0, rows[0])]

    elif t in ("BOX", "BOX_INVERTED"):
        pts, repeat = box_profile(span, p["face"], p["fold_depth"], inverted=(t == "BOX_INVERTED"),
                                  gap=p.get("layer_gap", 0.35))
        sections = [(0.0, pts)]
        if is_open:
            # every face folds along its middle; three layers meet at each joint
            packet = 4.0 * p.get("layer_gap", 0.35) + 0.2
            opened = [(0.0, op.tape(pts, span, repeat / 2.0, packet, tight, back=True))]
    else:
        raise ValueError(t)

    # centre on the rail and convert to metres
    lo = min(x for x, _ in sections[0][1])
    hi = max(x for x, _ in sections[0][1])
    cx = 0.5 * (lo + hi)
    m = lambda v: v / 100.0
    sections = [(m(d), [(m(x - cx), m(y)) for x, y in pts]) for d, pts in sections]
    side = {"LEFT": -1.0, "RIGHT": 1.0}.get(p.get("stack"), 0.0)
    at = cx                                     # the x of the open sections that becomes 0
    if opened:
        x0, x1 = opened[0][1][0][0], opened[0][1][-1][0]
        c0, c1 = sections[0][1][0][0], sections[0][1][-1][0]
        at = (x0 + x1) / 2.0 - 50.0 * side * ((c1 - c0) - (x1 - x0) / 100.0)
        if new_attach:
            helpers = [h[:-1] + (new_attach,) if h[0] in ("RINGS", "TABS") else h for h in helpers]
        opened = [(m(d), [(m(x - at), m(y)) for x, y in pts]) for d, pts in opened]
    if pin[0] == "spots":
        pin = ("spots", m(pin[1]), [m(x - cx) for x in pin[2]], m(pin[3]))
    hs = []
    for h in helpers:
        if h[0] == "ROD":
            hs.append(("ROD", m(h[1]), m(h[2])))
        elif h[0] == "RINGS":
            hs.append(("RINGS", m(h[1]), m(h[2]), [m(x - at) for x in h[3]]))
        elif h[0] == "TABS":
            hs.append(("TABS", m(h[1]), m(h[2]), m(h[3]), [m(x - at) for x in h[4]]))
    if waves:
        waves = tuple(m(x - cx) for x in waves)
    if marks:
        marks = [m(x - cx) for x in marks]
    if wrap:
        wrap = [(m(y), m(z), dy, dz) for y, z, dy, dz in wrap]
    L = arclen(sections[0][1])
    return Header(waves=waves, wrap=wrap, marks=marks, opened=opened, side=side, sections=sections, band=m(band), pin=pin, helpers=hs, notes=notes,
                  repeat=m(repeat), fullness=L / p["width"])
