"""Plot top-view slices of a settled curtain: blender -b file.blend --python slice_rows.py -- out.svg depth_cm..."""
import bpy, sys
argv = sys.argv[sys.argv.index("--") + 1:]
out, depths = argv[0], [float(d) for d in argv[1:]]
ob = bpy.data.objects["Curtain_settled"]
src = bpy.data.objects["Curtain"]
n = src["n_sheet"]
co = [v.co for v in ob.data.vertices][:n]
top = max(v.z for v in co)
# rows: consecutive vertices with equal original z; find nx from flat layout
zs = [round(v.co.z, 5) for v in src.data.vertices][:n]
nx = zs.index(next(z for z in zs if z != zs[0]))
nz = n // nx
dz = (zs[0] - zs[-1]) / (nz - 1)
S = 1000.0  # m -> mm
colors = ["#1f3b73", "#2e7d32", "#d9480f", "#7b1fa2", "#00838f", "#6d4c41"]
xs = [v.x for v in co]; ys = [-v.y for v in co]
x0, y0 = min(xs), min(ys)
W = (max(xs) - x0) * S + 20; H = (max(ys) - y0) * S + 20 + 8 * len(depths)
parts = [f'<rect width="{W}" height="{H}" fill="white"/>']
for k, d in enumerate(depths):
    j = min(nz - 1, round(d / 100.0 / dz))
    row = co[j * nx:(j + 1) * nx]
    pts = " ".join(f"{(v.x - x0) * S + 10:.2f},{(-v.y - y0) * S + 10:.2f}" for v in row)
    parts.append(f'<polyline points="{pts}" fill="none" stroke="{colors[k % 6]}" stroke-width="0.6"/>')
    parts.append(f'<text x="10" y="{(max(ys) - y0) * S + 18 + 8 * k}" font-size="5" fill="{colors[k % 6]}">{d:g} cm below top</text>')
open(out, "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">' + "".join(parts) + "</svg>")
print("nx", nx, "nz", nz)
