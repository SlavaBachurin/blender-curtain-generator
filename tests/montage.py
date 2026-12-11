"""Tile PNGs into one image: blender -b --python tests/montage.py -- out.png cols a.png b.png ..."""
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
out, cols, files = argv[0], int(argv[1]), argv[2:]
import os
ims = [bpy.data.images.load(os.path.abspath(f)) for f in files]
out = os.path.abspath(out)
w, h = ims[0].size
rows = (len(ims) + cols - 1) // cols
canvas = np.ones((rows * h, cols * w, 4), dtype=np.float32)
for k, im in enumerate(ims):
    a = np.array(im.pixels[:], dtype=np.float32).reshape(im.size[1], im.size[0], 4)[:h, :w]
    r, c = rows - 1 - k // cols, k % cols   # image rows are bottom-up
    canvas[r * h:r * h + a.shape[0], c * w:c * w + a.shape[1]] = a
o = bpy.data.images.new("m", cols * w, rows * h, alpha=True)
o.pixels[:] = canvas.ravel()
o.filepath_raw = out
o.file_format = "PNG"
o.save()
