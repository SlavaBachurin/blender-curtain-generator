"""Compare gather_proto.py runs: plan-view slices side by side + numbers.

  python gather_compare.py OUT.svg out/run_a out/run_b ... [--depths 0,18,50,120,240]

For every run, one column of top-view slices at the given depths (cm below
the top). Prints how far the runs differ from the first one (mean distance of
matching vertices below the header) and the hem width / depth.
Pure numpy: runs with any Python that has numpy (Blender's bundled one works).
"""

import json
import os
import sys

import numpy as np


def load(run):
    st = json.load(open(os.path.join(run, "stats.json")))
    co = np.load(os.path.join(run, "final.npy")).reshape(st["nz"], st["nx"], 3)
    return st, co


def main():
    argv = sys.argv[1:]
    depths = [0, 18, 50, 120, 240]
    if "--depths" in argv:
        i = argv.index("--depths")
        depths = [float(v) for v in argv[i + 1].split(",")]
        del argv[i:i + 2]
    out, runs = argv[0], argv[1:]
    data = [load(r) for r in runs]

    ref_st, ref = data[0]
    print(f"{'run':28s} {'verts':>6s} {'time s':>7s} {'diff cm':>8s} {'hem w':>6s} {'hem d':>6s}")
    for r, (st, co) in zip(runs, data):
        diff = ""
        if co.shape == ref.shape:
            below = co[:, :, 2].mean(axis=1) < -(st["band"] + 0.05)
            d = np.linalg.norm(co[below] - ref[below], axis=-1)
            diff = f"{100 * d.mean():8.1f}"
        print(f"{os.path.basename(r):28s} {st['verts']:6d} {st['sim_seconds']:7.1f} {diff:>8s} "
              f"{100 * st['hem_width']:6.1f} {100 * st['hem_depth']:6.1f}")

    # SVG: columns = runs, rows = depths; plan view, room side down
    sc = 400.0                     # px per m
    colw = max(st["rail"] for st, _ in data) * sc * 1.25 + 40
    rowh = 0.30 * sc + 30
    W = 80 + colw * len(runs)
    H = 50 + rowh * len(depths)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W:.0f} {H:.0f}" '
         f'font-family="Segoe UI,Arial" font-size="13"><rect width="100%" height="100%" fill="white"/>']
    for ci, (r, (st, co)) in enumerate(zip(runs, data)):
        cx = 80 + colw * (ci + 0.5)
        s.append(f'<text x="{cx:.0f}" y="22" text-anchor="middle" font-weight="600">'
                 f'{os.path.basename(r)}</text>')
        rowz = co[:, :, 2].mean(axis=1)
        for ri, dcm in enumerate(depths):
            j = int(np.argmin(np.abs(rowz + dcm / 100.0)))
            cy = 50 + rowh * ri + 0.12 * sc
            if ci == 0:
                s.append(f'<text x="10" y="{cy:.0f}">{dcm:g} cm</text>')
            s.append(f'<line x1="{cx - colw / 2 + 10:.0f}" y1="{cy:.0f}" x2="{cx + colw / 2 - 10:.0f}" '
                     f'y2="{cy:.0f}" stroke="#ccc" stroke-dasharray="4 3"/>')
            pts = co[j]
            d = " ".join(f"{'M' if k == 0 else 'L'}{cx + x * sc:.1f},{cy - y * sc:.1f}"
                         for k, (x, y, _) in enumerate(pts))
            s.append(f'<path d="{d}" fill="none" stroke="#1f3b73" stroke-width="1.3"/>')
    s.append("</svg>")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(s))
    print("wrote", out)


main()
