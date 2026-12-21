"""Plan-view header cross-sections of an open (stacked) curtain.

Pure Python, in centimetres, with the axes of profiles.py. An open curtain is
the closed one pushed together: the same fabric and the same pleats, only the
fixings are closer. So every function here returns a polyline with the fabric
length of its closed profile, point for point along the fabric, together with
the new places of the fixings.

`t` is the tightness: 0 = the fixings as far apart as in the closed curtain,
1 = as close as the layers allow. `rnd` is a list of numbers in -1..1 that
makes the gaps uneven.
"""

import math
from functools import lru_cache

from .profiles import alternating_waves, arclen, solve

# The closest the fixings can get, cm
WAVE_TIGHT = 1.3
EYELET_TIGHT = 1.6          # two thicknesses of the ring
PINCH_GAP = 1.3             # between the bases of two pleats
CUP_GAP = 0.5               # between two goblet cups
TAB_GAP = 0.8               # between two tabs
TAPE_GAP = 0.4              # between two layers of gathered tape
ROD_SQUEEZE = 0.5           # gathers bunched on a rod

STEPS = 48                  # pieces of one fold


@lru_cache(maxsize=4096)
def _unit_strip(ratio, cap):
    """strip() for a strip of length 1; ratio = gap / length."""
    top = math.radians(cap)

    def run(top, straight):
        pts, x, y = [(0.0, 0.0)], 0.0, 0.0
        for i in range(STEPS):
            t = (i + 0.5) / STEPS
            if t < straight / 2.0:
                h = top
            elif t > 1.0 - straight / 2.0:
                h = -top
            else:
                h = top * math.cos(math.pi * (t - straight / 2.0) / (1.0 - straight))
            x += math.cos(h) / STEPS
            y += math.sin(h) / STEPS
            pts.append((x, y))
        return pts

    if run(top, 0.0)[-1][0] < ratio:
        return run(solve(lambda h: -run(h, 0.0)[-1][0], -ratio, 0.0, top, 30), 0.0)
    return run(top, solve(lambda p: -run(top, p)[-1][0], -ratio, 0.0, 0.97, 30))


def strip(length, gap, cap=88.0):
    """Fabric of this length between two points `gap` apart, bulging to +y.
    The heading follows a cosine; where that would need more than `cap`
    degrees, the sides stay straight at that angle and only the tip is round."""
    pts = _unit_strip(round(min(gap / length, 1.0), 3), round(cap, 1))
    return [(x * length, y * length) for x, y in pts]


def strips(lengths, gaps, sides):
    """Strips side by side. Returns (pts, x of their ends)."""
    pts, ends, x = [(0.0, 0.0)], [0.0], 0.0
    for length, gap, side in zip(lengths, gaps, sides):
        pts += [(x + u, side * v) for u, v in strip(length, gap)[1:]]
        x = pts[-1][0]
        ends.append(x)
    return pts, ends


def _between(closed, tight, t):
    return closed + (min(closed, tight) - closed) * t


def wave(pts, attach, tight, t, rnd, with_tails):
    """Waves on carriers or eyelets. Straight ends keep their length."""
    n = len(attach) - 1
    tail = math.dist(pts[0], (attach[0], 0.0))
    fabric = (arclen(pts) - 2.0 * tail) / n
    gap = _between(attach[1] - attach[0], tight, t)
    out, ends = strips([fabric] * n, [gap * (1.0 + 0.5 * t * rnd[i]) for i in range(n)],
                       [1.0 if i % 2 == 0 else -1.0 for i in range(n)])
    return (with_tails(out, tail) if tail > 1e-6 else out), ends


def pinch(n, space, base, flat_len, gap, t, rnd, groups):
    """The stitched pleats stay as they are and move together; the flat spaces
    between them fold back to the window. A side edge is half a space. groups:
    one pleat (polyline from x = 0) per cross-section; they share the rest.
    Returns ([pts per cross-section], pleat centres)."""
    gap = _between(space, gap, t)
    gaps = [gap * (1.0 + 0.5 * t * rnd[i]) for i in range(n + 1)]
    loops = [[(x, -y) for x, y in strip(flat_len, g, cap=94.0)] for g in gaps]
    mid = STEPS // 2
    out = []
    for group in groups:
        x = -loops[0][mid][0]
        pts, attach = [(x + u, v) for u, v in loops[0][mid:]], []
        for i in range(n):
            x = pts[-1][0]
            pts += [(x + u, v) for u, v in group[1:]]
            attach.append(x + base / 2.0)
            x += base
            loop = loops[i + 1]
            pts += [(x + u, v) for u, v in (loop[1:] if i < n - 1 else loop[1:mid + 1])]
        out.append(pts)
    return out, attach


def fan_angle(fan, k, base, allowance, t):
    """The fan of a double or triple pinch closes until its tips fit between
    the neighbours."""
    depth = allowance / (2.0 * k)
    fits = math.degrees(math.asin(min(1.0, (PINCH_GAP - 0.5) / (2.0 * depth))))
    return _between(fan, fits, t)


def _carry(pts, macro, step=0.15):
    """Bend a flat strip along the curve `macro`: x becomes the distance along
    the curve, y the distance from it. pts are in order of x, give or take."""
    at = [0.0]
    for a, b in zip(macro[:-1], macro[1:]):
        at.append(at[-1] + math.dist(a, b))
    k = (len(at) - 1) / at[-1]                  # the pieces are equally long

    def place(u):
        u = min(max(u, 0.0), at[-1])
        i = min(max(int(u * k), 0), len(at) - 2)
        t = (u - at[i]) / (at[i + 1] - at[i])
        (ax, ay), (bx, by) = macro[i], macro[i + 1]
        return ax + (bx - ax) * t, ay + (by - ay) * t

    out = []
    for x, y in pts:
        a, b, c = place(x - step), place(x + step), place(x)
        d = math.dist(a, b) or 1.0
        out.append((c[0] - (b[1] - a[1]) / d * y, c[1] + (b[0] - a[0]) / d * y))
    return out


def _dense(pts, step):
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        k = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(1, k + 1)]
    return out


def tape(pts, span, length, tight, t, back):
    """A heading that is itself a flat strip (gathered by a tape, or pressed
    into box pleats) folds as a whole, in waves of `length` per half-wave; it
    starts at the top of one. back: it hangs by the folds on the room side, so
    that everything lies behind the rail."""
    n = round(span / length) + 2
    spacing = _between(length, tight, t)
    flat, target = _dense(pts, 0.25), arclen(pts)

    def move(deep=1.0, long=1.0):
        macro, _ = strips([length * long] * n, [spacing] * n,
                          [1.0 if i % 2 == 0 else -1.0 for i in range(n)])
        off = max(y for _, y in macro) if back else 0.0
        macro = [(x, y - off) for x, y in macro]
        return _carry([((x + length / 2.0) * long, y * deep) for x, y in flat], macro)

    # layers on the outside of a bend take up fabric and those inside give some
    # back: a gathered strip evens that out in its depth, a pressed one in its length
    name = "long" if back else "deep"
    return move(**{name: solve(lambda v: arclen(move(**{name: v})), target, 0.3, 1.5, 18)})


def tabs(attach, tab, sides, fold_length, t, rnd):
    """The tabs close up until they nearly touch. The folds between them keep
    their sides and lean a little this way and that."""
    n = len(sides)
    pts, out, x = [(0.0, 0.0)], [tab / 2.0], tab
    for i, side in enumerate(sides):
        gap = _between(attach[i + 1] - attach[i] - tab, TAB_GAP * (1.0 + 0.5 * rnd[i]), t)
        lean, cap = 0.22 * t * rnd[n + i], 98.0 + 4.0 * rnd[2 * n + i]

        def fold(length):
            return [(u + lean * v, v) for u, v in strip(length, gap, cap)]

        shape = fold(solve(lambda v: arclen(fold(v)), fold_length, 0.5 * fold_length,
                           1.2 * fold_length, 20))
        pts += [(x + u, side * v) for u, v in shape]
        x = pts[-1][0] + tab
        out.append(x - tab / 2.0)
    pts.append((x, 0.0))
    return pts, out


def gathers(pts, samples, t):
    """Loose gathers on a rod, pushed together: every one keeps its fabric."""
    n = (len(pts) - 1) // samples
    halves = [pts[i * samples:(i + 1) * samples + 1] for i in range(n)]
    gaps = [(h[-1][0] - h[0][0]) * (1.0 - (1.0 - ROD_SQUEEZE) * t) for h in halves]
    exponent = 1.0 - 0.4 * t
    amps = [solve(lambda a: arclen(alternating_waves([g], [a], exponent, samples)[0]),
                  arclen(h), 0.0, 20.0, 30) for g, h in zip(gaps, halves)]
    return alternating_waves(gaps, amps, exponent, samples)[0]
