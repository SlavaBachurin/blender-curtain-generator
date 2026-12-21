"""Generate top-view header cross-section sketches for curtain pleat types.

Geometry is built in centimetres, in plan view:
    x = along the rail, y = 0 on the rail line, +y = toward the room.
SVGs are written at 1:1 scale in millimetres, so they open at real size in
Inkscape/Illustrator and can be edited there.

Each profile is solved numerically so the drawn fabric length matches the
stated fullness (fabric length / rail length) or pleat allowance.

Run with any Python 3 (Blender's bundled one works):
    python make_sketches.py
Outputs (next to this script):
    svg/<key>.svg       one sketch per pleat type
    all_profiles.svg    contact sheet with every sketch
    profiles.json       the polylines in cm, for the generator prototype
"""

import json
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
SVG_DIR = os.path.join(HERE, "svg")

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


def alternating_waves(half_spacings, amps, exponent=1.0, samples=24):
    """Half-waves that alternate room side / wall side, crossing the rail
    at every attachment point. exponent < 1 gives rounder, fuller lobes."""
    pts, x = [], 0.0
    for i, (s, a) in enumerate(zip(half_spacings, amps)):
        sign = 1.0 if i % 2 == 0 else -1.0
        last = i == len(half_spacings) - 1
        for j in range(samples + (1 if last else 0)):
            t = j / samples
            pts.append((x + s * t, sign * a * math.sin(math.pi * t) ** exponent))
        x += s
    return pts, x


def jitter(rng, n, base, spread):
    return [base * (1.0 + spread * (2.0 * rng.random() - 1.0)) for _ in range(n)]


# ------------------------------------------------------- wave-like profiles


def with_tails(pts, length, samples=12):
    """Straight fabric ends past the first and the last attachment point. Each
    carries on in the direction in which the wave reaches the rail there."""
    def end(p, q):          # from p, away from its neighbour q
        k = length / math.dist(p, q) / samples
        return [(p[0] + (p[0] - q[0]) * k * j, p[1] + (p[1] - q[1]) * k * j)
                for j in range(1, samples + 1)]

    return end(pts[0], pts[1])[::-1] + pts + end(pts[-1], pts[-2])


def wave_profile(key, name, half_spacing, n_half, fullness, exponent, rail,
                 pole_d=0.0, attach_label="carrier", ends=False, note=""):
    """ends: straight ends back to the wall side of the waves."""
    spacings = [half_spacing] * n_half

    def make(a):
        pts, _ = alternating_waves(spacings, [a] * n_half, exponent)
        if ends:
            pts = with_tails(pts, math.dist(pts[0], pts[1]) * a / pts[1][1])
        return pts

    def ratio(pts):
        return arclen(pts) / (pts[-1][0] - pts[0][0])

    pts = make(solve(lambda a: ratio(make(a)), fullness, 0.01, 40.0))
    attach = [(i * half_spacing, 0.0) for i in range(n_half + 1)]
    return dict(key=key, name=name, rail=rail, pole_d=pole_d, pts=pts,
                attach=attach, attach_label=attach_label,
                repeat=2 * half_spacing, span=pts[-1][0] - pts[0][0],
                fullness=ratio(pts), note=note)


def tab_profile(key, name, spacing, tab, n_half, fullness, pole_d, seed=1, samples=24, note=""):
    """The fabric runs flat along the pole under each tab and swings out between
    the tabs. Nothing makes neighbouring folds alternate, so the side of each
    one is random (a little more often the room side), and the tabs are not
    quite evenly spaced. Every fold has the same fabric. The outer tabs end
    flush with the side edges."""
    span = spacing * n_half + tab
    rng = random.Random(seed)
    sides = [1.0 if rng.random() < 0.6 else -1.0 for _ in range(n_half)]
    if len(set(sides)) == 1:
        sides[n_half // 2] *= -1.0
    gaps = jitter(rng, n_half, spacing - tab, 0.12)
    gaps = [g * (spacing - tab) * n_half / sum(gaps) for g in gaps]
    length = (span * fullness - tab * (n_half + 1)) / n_half      # fabric of one fold

    def fold(gap, a):
        return [(gap * j / samples, a * math.sin(math.pi * j / samples) ** 2)
                for j in range(samples + 1)]

    pts, attach, x = [(0.0, 0.0)], [(tab / 2.0, 0.0)], tab
    for g, side in zip(gaps, sides):
        amp = solve(lambda a: arclen(fold(g, a)), length, 0.0, 40.0)
        pts += [(x + u, side * v) for u, v in fold(g, amp)]
        x += g + tab
        attach.append((x - tab / 2.0, 0.0))
    pts.append((span, 0.0))
    return dict(key=key, name=name, rail="pole", pole_d=pole_d, pts=pts, tab=tab,
                attach=attach, attach_label="tab", repeat=spacing, span=span,
                fullness=arclen(pts) / span, note=note, sides=sides, fold_length=length)


def gathered_profile(key, name, half_period, span_target, fullness, seed, rail,
                     pole_d=0.0, hook_every=None, attach_label="hook",
                     period_spread=0.3, amp_spread=0.35, note=""):
    """Irregular small gathers (pencil, rod pocket). Seeded, so repeatable."""
    rng = random.Random(seed)
    # odd, so the first and last gathers lie on the same (room) side
    n = max(3, 2 * round((span_target / half_period - 1.0) / 2.0) + 1)
    spacings = jitter(rng, n, half_period, period_spread)
    rel_amps = jitter(rng, n, 1.0, amp_spread)
    span = sum(spacings)
    f = lambda a: arclen(alternating_waves(spacings, [a * r for r in rel_amps])[0]) / span
    amp = solve(f, fullness, 0.01, 20.0)
    pts, _ = alternating_waves(spacings, [amp * r for r in rel_amps])
    attach = []
    if hook_every:
        x = hook_every / 2.0
        while x < span:
            attach.append((x, 0.0))
            x += hook_every
    return dict(key=key, name=name, rail=rail, pole_d=pole_d, pts=pts,
                attach=attach, attach_label=attach_label,
                repeat=hook_every or span, span=span,
                fullness=arclen(pts) / span, note=note, waves=n)


def rod_pocket(p, ruffle=0.0):
    """Turn a gathered profile into a sleeve hanging on the pole: the front and
    the back layer at the height of the pole, and the cross-section."""
    wave = p["pts"]
    swing = max(abs(y) for _, y in wave)
    path, z_rod = sleeve(p["pole_d"] / 2.0, swing, ruffle)

    def layer(side):
        """The outermost fabric on one side, exactly at the pole's centre."""
        out = []
        for x, w in wave:
            at = [(y + w * dy, z + w * dz - z_rod) for y, z, dy, dz in path]
            cuts = [a[0] + (b[0] - a[0]) * a[1] / (a[1] - b[1])
                    for a, b in zip(at[:-1], at[1:]) if a[1] * b[1] <= 0.0 and a[1] != b[1]]
            out.append((x, side * max(side * y for y in cuts)))
        return out

    p.update(pts=layer(1), back=layer(-1), section=path, swing=swing, rod_z=z_rod,
             level="the pole")
    return p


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


# ------------------------------------------------------ pinch-type profiles


def lobes(x0, base, k, angles_deg, depth, valley=0.3, r_factor=0.45):
    """k narrow fabric loops fanning out from one pinch point of width base.
    The point count depends only on k, so a fanned and a closed version of the
    same pleat correspond vertex by vertex and can be lofted directly."""
    w = base / k
    r = w * r_factor
    pts = [(x0, 0.0)]
    for j in range(k):
        cx = x0 + w * (j + 0.5)
        th = math.radians(angles_deg[j])
        u = (math.sin(th), math.cos(th))   # loop direction (toward room)
        n = (math.cos(th), -math.sin(th))  # across the loop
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


def pinch_profile(key, name, space, allowance, base, group, n_rep=2, bow=0.4,
                  note="", level="the header (top edge)", below_top=0.0):
    """group(x0, size) -> polyline from (x0, 0) to (x0 + base, 0).
    The size parameter is solved so the pleat uses exactly `allowance` cm."""
    size = solve(lambda s: arclen(group(0.0, s)), allowance, 0.05, 30.0)
    pts, attach, x = [], [], 0.0
    for _ in range(n_rep):
        pts += flat(x, x + space / 2.0, bow, 0.5, 1.0)
        x += space / 2.0
        pts += group(x, size)[1:]
        attach.append((x + base / 2.0, 0.0))
        x += base
        pts += flat(x, x + space / 2.0, bow, 0.0, 0.5)[1:]
        x += space / 2.0
    return dict(key=key, name=name, rail="track", pole_d=0.0, pts=pts,
                attach=attach, attach_label="hook", repeat=space + base,
                span=x, fullness=arclen(pts) / x, note=note, level=level,
                below_top=below_top, space=space, allowance=allowance, base=base, bow=bow)


def box_profile(key, name, face, fold_depth, n_box=3, gap=0.35, inverted=False,
                note=""):
    """Box pleat: flat faces, fabric folded back behind each joint.
    Layer gaps are exaggerated for legibility."""
    d, e, sgn = 0.25, 0.15, (-1.0 if inverted else 1.0)
    g = gap * sgn
    pts, attach = [(d, g)], []
    for i in range(n_box):
        ox = i * face
        right = ox + face
        pts.append((right - d, g))
        if i == n_box - 1:
            break
        q = fold_depth
        pts += [(right - d + e, g / 2), (right - d, 0.0),
                (right - q, 0.0), (right - q - e, -g / 2), (right - q, -g),
                (right + q, -g), (right + q + e, -g / 2), (right + q, 0.0),
                (right + d, 0.0), (right + d - e, g / 2), (right + d, g)]
        attach.append((right, -g))
    pts = chaikin(pts, 3)
    span = n_box * face
    # per repeat: one face plus four fold-depths of fabric behind the joint
    return dict(key=key, name=name, rail="track", pole_d=0.0, pts=pts,
                attach=attach, attach_label="hook", repeat=face, span=span,
                fullness=(face + 4.0 * fold_depth) / face, note=note)


# ---------------------------------------------------------- the open state
#
# An open curtain is the closed one pushed together: the same fabric and the
# same pleats, only the fixings are closer. Each function takes a closed
# profile and returns the open one.


def strip(length, gap, cap=88.0, n=48):
    """A strip of fabric of this length between two points `gap` apart, bulging
    to +y. The heading follows a cosine; where that would need more than `cap`
    degrees, the sides stay straight at that angle and only the tip is round."""
    cap = math.radians(cap)

    def run(top, straight):
        pts, x, y = [(0.0, 0.0)], 0.0, 0.0
        for i in range(n):
            t = (i + 0.5) / n
            if t < straight / 2.0:
                h = top
            elif t > 1.0 - straight / 2.0:
                h = -top
            else:
                h = top * math.cos(math.pi * (t - straight / 2.0) / (1.0 - straight))
            x += length / n * math.cos(h)
            y += length / n * math.sin(h)
            pts.append((x, y))
        return pts

    if run(cap, 0.0)[-1][0] < gap:
        pts = run(solve(lambda h: -run(h, 0.0)[-1][0], -gap, 0.0, cap), 0.0)
    else:
        pts = run(cap, solve(lambda p: -run(cap, p)[-1][0], -gap, 0.0, 0.97))
    return pts


def strips(lengths, gaps, sides, cap=88.0):
    pts, x = [(0.0, 0.0)], 0.0
    for length, gap, side in zip(lengths, gaps, sides):
        pts += [(x + u, side * v) for u, v in strip(length, gap, cap)[1:]]
        x = pts[-1][0]
    return pts


def as_open(p, pts, attach, repeat, **more):
    """The open version of profile p, starting at x = 0."""
    x0 = min(x for x, _ in pts)
    pts = [(x - x0, y) for x, y in pts]
    span = max(x for x, _ in pts)
    q = dict(p, key=p["key"].replace("_closed", "") + "_open", name=p["name"] + ", open", pts=pts,
             attach=[(x - x0, y) for x, y in attach], repeat=repeat, span=span,
             fullness=p["fullness"] * p["span"] / span, state="open",
             stack=repeat / p["repeat"])
    q.update(more)
    return q


def open_wave(p, spacing):
    """Waves on carriers or eyelets. Straight side ends keep their length."""
    n = len(p["attach"]) - 1
    closed = p["repeat"] / 2.0
    tail = math.dist(p["pts"][0], p["attach"][0])
    fabric = (arclen(p["pts"]) - 2.0 * tail) / n
    pts = strips([fabric] * n, [spacing] * n, [1.0 if i % 2 == 0 else -1.0 for i in range(n)])
    end = pts[-1][0]
    if tail > 1e-6:
        pts = with_tails(pts, tail)
    return as_open(p, pts, [(i * end / n, 0.0) for i in range(n + 1)], 2.0 * spacing)


def open_pinch(p, gap, group):
    """The stitched pleats stay as they are and move together; the flat spaces
    between them fold back to the window. A side edge is half a space."""
    space, allowance, base, bow = p["space"], p["allowance"], p["base"], p["bow"]
    n = len(p["attach"])
    size = solve(lambda s: arclen(group(0.0, s)), allowance, 0.05, 30.0)
    flat_len = (arclen(p["pts"]) - n * arclen(group(0.0, size))) / n
    loop = [(x, -y) for x, y in strip(flat_len, gap, cap=94.0)]
    mid = len(loop) // 2
    pts, attach, x = [], [], 0.0
    for i in range(n):
        half = [(x + u, v) for u, v in loop[mid:]]
        pts += half if i == 0 else half[1:]
        x = pts[-1][0]
        pts += group(x, size)[1:]
        attach.append((x + base / 2.0, 0.0))
        x += base
        pts += [(x + u, v) for u, v in loop[1:mid + 1]]
        # the next pleat continues the same loop
    return as_open(p, pts, attach, gap + base)


def carry(pts, macro, step):
    """Bend a flat strip along the curve `macro`: x becomes the distance along
    the curve, y the distance from it."""
    at = [0.0]
    for a, b in zip(macro[:-1], macro[1:]):
        at.append(at[-1] + math.dist(a, b))

    def place(u):
        u = min(max(u, 0.0), at[-1] - 1e-9)
        lo, hi = 0, len(at) - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            lo, hi = (m, hi) if at[m] <= u else (lo, m)
        t = (u - at[lo]) / (at[hi] - at[lo])
        return tuple(a + (b - a) * t for a, b in zip(macro[lo], macro[hi]))

    out = []
    for x, y in pts:
        a, b, c = place(x - step), place(x + step), place(x)
        d = math.dist(a, b) or 1.0
        out.append((c[0] - (b[1] - a[1]) / d * y, c[1] + (b[0] - a[0]) / d * y))
    return out


def dense(pts, step=0.1):
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        k = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(1, k + 1)]
    return out


def open_strip(p, length, spacing, shift, back=False):
    """A heading that is itself a flat strip (gathered by a tape, or pressed
    into box pleats) folds as a whole, in waves of `length` per half-wave; it
    crosses the rail `shift` from the edge. back=True hangs it by the folds on
    the room side, so that everything lies behind the rail."""
    n = round(p["span"] / length) + 2
    flat_pts, target = dense(p["pts"]), arclen(p["pts"])

    def move(q, deep=1.0, long=1.0):
        """Fold the strip; deep and long scale its depth and its length."""
        macro = strips([length * long] * n, [spacing] * n, [1.0 if i % 2 == 0 else -1.0 for i in range(n)])
        off = max(y for _, y in macro) if back else 0.0
        macro = [(x, y - off) for x, y in macro]
        lead = length - shift                   # the strip starts inside a half-wave
        return carry([((x + lead) * long, y * deep) for x, y in q], macro, 0.15)

    # layers on the outside of a bend take up fabric and those inside give some
    # back: a gathered strip evens that out in its depth, a pressed one in its length
    name = "long" if back else "deep"
    k = {name: solve(lambda v: arclen(move(flat_pts, **{name: v})), target, 0.3, 1.5, steps=30)}
    pts = move(flat_pts, **k)
    return as_open(p, pts, move(p["attach"], **k), p["repeat"] * spacing / length)


def open_tabs(p, gap, seed=1):
    """The tabs close up until they nearly touch. The folds between them keep
    their sides and lean a little this way and that."""
    rng = random.Random(seed)
    tab, n = p["tab"], len(p["sides"])
    gaps = [gap * (1.0 + 0.5 * (2.0 * rng.random() - 1.0)) for _ in range(n)]
    pts, attach, x = [(0.0, 0.0)], [(tab / 2.0, 0.0)], tab
    for g, side in zip(gaps, p["sides"]):
        lean, cap = 0.22 * (2.0 * rng.random() - 1.0), rng.uniform(94.0, 102.0)
        shape = lambda length: [(u + lean * v, v) for u, v in strip(length, g, cap)]
        fold = shape(solve(lambda l: arclen(shape(l)), p["fold_length"], 1.0, 40.0))
        pts += [(x + u, side * v) for u, v in fold]
        x += g + tab
        attach.append((x - tab / 2.0, 0.0))
    pts.append((x, 0.0))
    return as_open(p, pts, attach, gap + tab)


def open_gathers(p, squeeze):
    """Loose gathers on a rod, pushed together: every one keeps its fabric."""
    k = len(p["pts"]) // p["waves"]
    halves = [p["pts"][i * k:(i + 1) * k + 1] for i in range(p["waves"])]
    gaps = [(h[-1][0] - h[0][0]) * squeeze for h in halves]
    amps = [solve(lambda a: arclen(alternating_waves([g], [a], 0.6)[0]), arclen(h), 0.01, 20.0)
            for g, h in zip(gaps, halves)]
    pts, _ = alternating_waves(gaps, amps, 0.6)
    return as_open(p, pts, [], p["repeat"] * squeeze)


# ----------------------------------------------------------- the catalogue


def build_profiles():
    """Closed profiles, each followed by its open state."""
    P = []

    def pair(closed, opened):
        P.extend((closed, opened(closed)))

    pair(wave_profile(
        "01_wave", "Wave / Ripplefold", half_spacing=6.0, n_half=7,
        fullness=2.0, exponent=0.75, rail="track",
        note="Carriers alternate the fabric to the room side and the wall side."),
        lambda p: open_wave(p, 1.3))
    pair(gathered_profile(
        "02_pencil", "Pencil pleat", half_period=0.8, span_target=40.0,
        fullness=2.5, seed=7, rail="track", hook_every=8.0,
        note="Tight, slightly irregular gathers from corded heading tape."),
        lambda p: open_strip(p, 8.0, 2.6, 4.0))
    # (key, name, allowance, base, fold angles closed and open, open gap between pleats)
    for key, name, allowance, base, fan, fan_open, gap in (
            ("03_pinch_single", "Single pinch pleat", 12.0, 1.0, [0], [0], 1.2),
            ("04_pinch_double", "Double pinch pleat", 14.0, 1.2, [-18, 18], [-5, 5], 1.3),
            ("05_pinch_triple", "Triple pinch (French) pleat", 18.0, 1.5, [-32, 0, 32], [-7, 0, 7], 1.3)):
        k = len(fan)
        top = lambda a: lambda x, s: lobes(x, base, k, a, s)
        pair(pinch_profile(key, name, space=10.0, allowance=allowance, base=base, n_rep=4, group=top(fan)),
             lambda p: open_pinch(p, gap, top(fan_open)))
        if k > 1:
            shut = lambda x, s: lobes(x, base, k, [0] * k, s, r_factor=0.35)
            pair(pinch_profile(
                key.replace("_", "b_", 1) + "_closed", name + " at the stitching", space=10.0,
                allowance=allowance, base=base, n_rep=4, group=shut,
                level="the pinch stitching (9 cm below the top)", below_top=9.0),
                lambda p: open_pinch(p, gap, shut))
    pair(pinch_profile(
        "06_goblet", "Goblet pleat", space=12.0, allowance=16.0, base=1.2, n_rep=4,
        group=lambda x, s: goblet(x, 1.2, s)),
        lambda p: open_pinch(p, 3.8, lambda x, s: goblet(x, 1.2, s)))
    for key, name, inverted in (("07_box", "Box pleat", False),
                                ("08_inverted_box", "Inverted box pleat", True)):
        pair(box_profile(key, name, face=10.0, fold_depth=4.0, n_box=4, inverted=inverted),
             lambda p: open_strip(p, 5.0, 1.6, 2.5, back=True))
    pair(wave_profile(
        "09_eyelet", "Eyelet / Grommet", half_spacing=9.0, n_half=5,
        fullness=1.9, exponent=0.75, rail="pole", pole_d=2.8,
        attach_label="eyelet", ends=True,
        note="Fabric passes through the rings, alternately in front of and behind the pole."),
        lambda p: open_wave(p, 1.6))
    pair(tab_profile(
        "10_tab_top", "Tab top", spacing=12.0, tab=4.0, n_half=5, fullness=1.35, pole_d=2.5,
        note="Flat along the pole under each tab, soft folds between the tabs."),
        lambda p: open_tabs(p, 0.8))
    gathers = gathered_profile(
        "11_rod_pocket", "Rod pocket", half_period=1.3, span_target=24.0,
        fullness=2.6, seed=11, rail="pole", pole_d=1.6,
        attach_label="", period_spread=0.45, amp_spread=0.5,
        note="Sleeve bunched on the rod, which runs between the front and the back layer.")
    P += [rod_pocket(dict(gathers)), rod_pocket(open_gathers(gathers, 0.5))]
    for p in P:
        p.setdefault("state", "closed")
    return P


# ---------------------------------------------------------------- drawing

INK, ACCENT, RAIL, GREY = "#1f3b73", "#d9480f", "#9aa0a6", "#5f6368"


def fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def render(p):
    """Return (svg_fragment, width_mm, height_mm). 1 user unit = 1 mm."""
    S = 10.0  # cm -> mm
    xs = [x for x, _ in p["pts"]]
    ys = [y for _, y in p["pts"] + p.get("back", [])]
    r = p["pole_d"] / 2.0
    ymin = min(min(ys), -r)
    ymax = max(max(ys), r)
    left, top = 10.0, 26.0
    ox = left - min(xs) * S
    oy = top - ymin * S
    W = (max(xs) - min(xs)) * S + left + 40.0
    if "section" in p:
        reach = max(abs(y) + abs(p["swing"] * dy) for y, _, dy, _ in p["section"]) * S
        sx = W + max(reach, 20.0)                  # the pole in the side view
        W = sx + max(reach, 20.0) + 10.0
    if p["state"] == "open":
        W = max(W, 165.0)                          # room for the title
    H = (ymax - ymin) * S + top + 24.0
    if "section" in p:
        H = max(H, top + 8.0 + (2.0 - p["section"][-1][1]) * S + 8.0)
    X = lambda x: ox + x * S
    Y = lambda y: oy + y * S
    out = []
    a = out.append
    a(f'<rect x="0" y="0" width="{fmt(W)}" height="{fmt(H)}" fill="#ffffff"/>')
    a(f'<text x="6" y="8" font-family="Segoe UI, Arial, sans-serif" font-size="5" '
      f'font-weight="600" fill="#202124">{p["name"]}</text>')
    a(f'<text x="6" y="13" font-family="Segoe UI, Arial, sans-serif" font-size="2.8" '
      f'fill="{GREY}">Top view at {p.get("level", "the header (top edge)")} · 1:1 (mm) · fullness ≈ {p["fullness"]:.2f}'
      f' · repeat {fmt(p["repeat"])} cm</text>')
    # wall
    wy = top - 6.0
    x0, x1 = X(min(xs)) - 4, X(max(xs)) + 4
    a(f'<line x1="{fmt(x0)}" y1="{fmt(wy)}" x2="{fmt(x1)}" y2="{fmt(wy)}" '
      f'stroke="{GREY}" stroke-width="0.5"/>')
    hatch = "".join(f"M{fmt(x)},{fmt(wy)} l2,-2 " for x in
                    [x0 + 3 * i for i in range(int((x1 - x0) / 3) + 1)])
    a(f'<path d="{hatch}" stroke="{GREY}" stroke-width="0.3"/>')
    a(f'<text x="{fmt(x1)}" y="{fmt(wy - 3)}" text-anchor="end" font-family="Segoe UI, Arial, sans-serif" '
      f'font-size="2.4" fill="{GREY}">WALL / WINDOW</text>')
    # rail
    if p["rail"] == "pole":
        a(f'<rect id="rail" x="{fmt(x0)}" y="{fmt(Y(-r))}" width="{fmt(x1 - x0)}" '
          f'height="{fmt(2 * r * S)}" fill="#e8eaed" stroke="{RAIL}" stroke-width="0.4"/>')
    else:
        a(f'<line id="rail" x1="{fmt(x0)}" y1="{fmt(Y(0))}" x2="{fmt(x1)}" y2="{fmt(Y(0))}" '
          f'stroke="{RAIL}" stroke-width="1.2" stroke-dasharray="3 1.5"/>')
    # fabric
    d = " ".join(f"{fmt(X(x))},{fmt(Y(y))}" for x, y in p["pts"])
    a(f'<polyline id="fabric" points="{d}" fill="none" stroke="{INK}" '
      f'stroke-width="0.7" stroke-linejoin="round" stroke-linecap="round"/>')
    if "back" in p:
        d = " ".join(f"{fmt(X(x))},{fmt(Y(y))}" for x, y in p["back"])
        a(f'<polyline id="fabric_back" points="{d}" fill="none" stroke="{INK}" '
          f'stroke-width="0.7" stroke-linejoin="round" stroke-linecap="round"/>')
    if "section" in p:
        # side view: the sleeve at a ridge and at a valley of the gathers (thin)
        # and half-way; the room is on the right
        sy = top + 8.0
        a(f'<text x="{fmt(sx)}" y="{fmt(top - 4)}" text-anchor="middle" font-family="Segoe UI, Arial, '
          f'sans-serif" font-size="2.8" fill="{GREY}">Side view (wall left, room right)</text>')
        a(f'<circle cx="{fmt(sx)}" cy="{fmt(sy - p["rod_z"] * S)}" r="{fmt(r * S)}" fill="#e8eaed" '
          f'stroke="{RAIL}" stroke-width="0.4"/>')
        for q, width in ((-p["swing"], 0.25), (0.0, 0.7), (p["swing"], 0.25)):
            line = [(y + q * dy, z + q * dz) for y, z, dy, dz in p["section"]]
            line.append((line[-1][0], line[-1][1] - 2.0))
            d = " ".join(f"{fmt(sx + y * S)},{fmt(sy - z * S)}" for y, z in line)
            a(f'<polyline points="{d}" fill="none" stroke="{INK}" stroke-width="{width}" '
              f'stroke-linejoin="round" stroke-linecap="round"/>')
    # attachments
    a('<g id="attachments">')
    for x, y in p["attach"]:
        if "tab" in p:
            a(f'<line x1="{fmt(X(x - p["tab"] / 2))}" y1="{fmt(Y(y))}" x2="{fmt(X(x + p["tab"] / 2))}" '
              f'y2="{fmt(Y(y))}" stroke="{ACCENT}" stroke-width="1.2"/>')
        a(f'<circle cx="{fmt(X(x))}" cy="{fmt(Y(y))}" r="0.9" fill="{ACCENT}"/>')
    a("</g>")
    # repeat dimension
    dy = Y(ymax) + 7.0
    start = p["attach"][0][0] if p["key"] in ("09_eyelet", "10_tab_top") else min(xs)
    rx0, rx1 = X(start), X(start + p["repeat"])
    a(f'<path d="M{fmt(rx0)},{fmt(dy)} H{fmt(rx1)} M{fmt(rx0)},{fmt(dy - 1.5)} v3 '
      f'M{fmt(rx1)},{fmt(dy - 1.5)} v3" stroke="#202124" stroke-width="0.3" fill="none"/>')
    a(f'<text x="{fmt((rx0 + rx1) / 2)}" y="{fmt(dy - 1.2)}" text-anchor="middle" '
      f'font-family="Segoe UI, Arial, sans-serif" font-size="2.6" fill="#202124">'
      f'repeat {fmt(p["repeat"])} cm</text>')
    # depth dimension
    fy0, fy1 = Y(min(ys)), Y(max(ys))
    dx = X(max(xs)) + 7.0
    a(f'<path d="M{fmt(dx)},{fmt(fy0)} V{fmt(fy1)} M{fmt(dx - 1.5)},{fmt(fy0)} h3 '
      f'M{fmt(dx - 1.5)},{fmt(fy1)} h3" stroke="#202124" stroke-width="0.3" fill="none"/>')
    a(f'<text x="{fmt(dx + 2)}" y="{fmt((fy0 + fy1) / 2 + 1)}" font-family="Segoe UI, Arial, sans-serif" '
      f'font-size="2.6" fill="#202124">depth {max(ys) - min(ys):.1f} cm</text>')
    # legend + room label
    ly = H - 4.0
    a(f'<text x="6" y="{fmt(ly)}" font-family="Segoe UI, Arial, sans-serif" font-size="2.4" '
      f'fill="{GREY}">ROOM ↓</text>')
    if p["attach_label"] and p["attach"]:
        a(f'<circle cx="24" cy="{fmt(ly - 0.8)}" r="0.9" fill="{ACCENT}"/>')
        a(f'<text x="26" y="{fmt(ly)}" font-family="Segoe UI, Arial, sans-serif" font-size="2.4" '
          f'fill="{GREY}">{p["attach_label"]}</text>')
    rail_txt = f"pole Ø{fmt(p['pole_d'])} cm" if p["rail"] == "pole" else "track"
    a(f'<text x="48" y="{fmt(ly)}" font-family="Segoe UI, Arial, sans-serif" font-size="2.4" '
      f'fill="{GREY}">rail: {rail_txt}</text>')
    return "\n".join(out), W, H


def wrap(body, W, H):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(W)}mm" height="{fmt(H)}mm" '
            f'viewBox="0 0 {fmt(W)} {fmt(H)}">\n{body}\n</svg>\n')


def main():
    os.makedirs(SVG_DIR, exist_ok=True)
    profiles = build_profiles()
    blocks = []
    for p in profiles:
        body, W, H = render(p)
        with open(os.path.join(SVG_DIR, p["key"] + ".svg"), "w", encoding="utf-8") as fh:
            fh.write(wrap(body, W, H))
        blocks.append((body, W, H))
        print(f'{p["key"]:<30} fullness {p["fullness"]:.2f}  repeat {p["repeat"]:5.1f} cm  '
              f'depth {max(y for _, y in p["pts"]) - min(y for _, y in p["pts"]):5.2f} cm')

    # contact sheet: one row per drawing, closed on the left, open on the right
    gap, y, parts, col = 6.0, 0.0, [], [max(W for _, W, _ in blocks[c::2]) for c in (0, 1)]
    for row in zip(blocks[0::2], blocks[1::2]):
        for c, (body, W, H) in enumerate(row):
            parts.append(f'<g transform="translate({fmt(c * (col[0] + gap))},{fmt(y)})">\n{body}\n</g>')
        y += max(H for _, _, H in row) + gap
    sheet_w, sheet_h = sum(col) + gap, y
    with open(os.path.join(HERE, "all_profiles.svg"), "w", encoding="utf-8") as fh:
        fh.write(wrap(f'<rect width="{fmt(sheet_w)}" height="{fmt(sheet_h)}" fill="#f1f3f4"/>\n'
                      + "\n".join(parts), sheet_w, sheet_h))

    data = [{k: p[k] for k in ("key", "name", "rail", "pole_d", "repeat", "span",
                               "fullness", "attach", "pts")} for p in profiles]
    for d, p in zip(data, profiles):
        d["below_top"] = p.get("below_top", 0.0)
        d["state"] = p["state"]
        if p["state"] == "open":
            d["stack"] = p["stack"]         # spacing of the fixings, open / closed
        if "section" in p:      # (y, z, dy, dz), see sleeve()
            d.update(pts_back=p["back"], section=p["section"], swing=p["swing"], rod_z=p["rod_z"])
    # fanned and closed pinch profiles must correspond vertex by vertex
    by_key = {p["key"]: p for p in profiles}
    for fan, closed in (("04_pinch_double", "04b_pinch_double_closed"),
                        ("05_pinch_triple", "05b_pinch_triple_closed"),
                        ("04_pinch_double_open", "04b_pinch_double_open"),
                        ("05_pinch_triple_open", "05b_pinch_triple_open")):
        a, b = by_key[fan], by_key[closed]
        assert len(a["pts"]) == len(b["pts"]), (fan, len(a["pts"]), len(b["pts"]))
        print(f"{fan} / {closed}: {len(a['pts'])} points each, fabric length "
              f"{arclen(a['pts']):.2f} / {arclen(b['pts']):.2f} cm")
    with open(os.path.join(HERE, "profiles.json"), "w", encoding="utf-8") as fh:
        json.dump({"units": "cm", "axes": "x along rail, y toward room",
                   "profiles": data}, fh, indent=1)


if __name__ == "__main__":
    main()
