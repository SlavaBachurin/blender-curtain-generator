"""Side-by-side montage of PNG renders (run with Blender: -b --python montage.py -- OUT.png a.png b.png ...)."""
import sys
import bpy
import numpy as np
argv = sys.argv[sys.argv.index("--") + 1:]
out, files = argv[0], argv[1:]
imgs = []
for f in files:
    im = bpy.data.images.load(f)
    w, h = im.size
    a = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    imgs.append(a)
H = max(a.shape[0] for a in imgs)
row = np.concatenate([np.pad(a, ((0, H - a.shape[0]), (0, 0), (0, 0))) for a in imgs], axis=1)
o = bpy.data.images.new("m", row.shape[1], H, alpha=True)
o.pixels.foreach_set(row.ravel())
o.filepath_raw = out
o.file_format = "PNG"
o.save()
