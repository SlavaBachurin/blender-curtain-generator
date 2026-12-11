# Curtain Generator for Blender 5.x

Pleated curtains for ArchViz. The add-on builds the header from a top-view cross-section, extrudes it straight down as a start shape, and lets the cloth simulation settle the fabric. The fabric's rest state is the flat sheet, so it wants to unfold, and the folds and hem come from the simulation rather than a drawn shape.

## Install

1. Build the extension zip from the `curtain_generator` folder (it lands in `dist/`):

```bash
"C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" --factory-startup --command extension build --source-dir curtain_generator --output-dir dist
```

2. In Blender 5.0 or later: **Edit › Preferences › Get Extensions › ⌄ (top right) › Install from Disk…**, and pick `dist/curtain_generator-1.0.0.zip`.

## Use

1. Put the 3D cursor where the **top edge of the curtain, centred on the rail** should be.
2. **Add › Mesh › Curtain** and pick a pleat type. The object's origin is that top-centre point; the curtain hangs down −Z with the room side toward −Y. Rotate the object about Z to face your window.
3. Set the curtain up in **Sidebar (N) › Curtain**. With **Live update** on, the start shape rebuilds as you change settings.
4. Press **Settle**. The viewport shows the fabric settling, the status bar shows progress, and **Esc** cancels. When it finishes, the curtain mesh is replaced by the settled shape, with a Solidify modifier for thickness.
5. Changing settings on a settled curtain marks it as outdated. Press **Settle Again** to redo it, or **Start Shape** to go back to the start shape.

Each curtain object is one panel. For a pair, add two curtains. Any objects in the scene with a Collision modifier (sills, walls, a floor) take part in the settle.

**UVs:** U is the distance along the fabric and V is the height, both in metres, so a fabric texture at real scale maps without stretching. Stretch in the settled fabric stays around 1%.

## Pleat types

| Type | Held during the settle | Heading settings |
|---|---|---|
| Wave / Ripplefold | top 3 cm (snap tape) | fullness, carrier spacing, roundness |
| Pencil pleat | heading tape (7.5 cm) | fullness, gather size, seed |
| Single pinch | buckram (10 cm) | space, allowance, pinch width |
| Double pinch | whole header, 2 × pinch height | space, allowance, pinch width, fan angle, pinch height |
| Triple pinch | whole header, 2 × pinch height | space, allowance, pinch width, fan angle, pinch height |
| Goblet | buckram (10 cm), including the cup | space, cup diameter, pinch width |
| Box / Inverted box | stitched depth (12 cm) | face width, fold depth |
| Eyelet | a patch around each eyelet | fullness, eyelet spacing, pole and eyelet diameter |
| Tab top | the top edge at each tab | fullness, tab spacing, pole diameter, tab width and drop |
| Rod pocket | the sleeve around the rod (+ ruffle) | fullness, gather size, pole diameter, ruffle |

Double and triple pinch headers are lofted through three cross-sections: the fanned top edge, the closed pinch at the stitching, and the fanned profile again at the header's lower edge. The cross-sections are drawn in [pleat_types/pleat_types.md](pleat_types/pleat_types.md).

The number of pleats/waves is fitted to the rail width, and the spacing is adjusted slightly so they fit exactly. Eyelet, tab-top and wave counts are kept even so both side edges return to the wall.

## Settings worth knowing

- **Resolution:** vertex spacing along the fabric. Each type sets its own default: 2 cm for waves, 4–5 mm for pinches, boxes and gathers. Halving it roughly doubles the vertex count and more than doubles the settle time.
- **Frames:** simulation length. Pinch pleats keep changing until about 300 frames.
- **Fabric weight, Bending stiffness, Stretch stiffness:** the usual cloth settings. Stretch stiffness is set high (40) on purpose, so the hem drops only ~1 cm under the fabric's weight.
- **Imperfections + Seed:** small seeded irregularities below the header, so repeats don't look cloned. Change the seed for a different variant.

## Known limitations

- **Features smaller than the mesh can carry are widened for the simulation.** The panel shows a note when this happens. For example, a 1.5 cm triple pinch is simulated as 3 cm at 4 mm resolution, and 8 mm pencil gathers as 2 cm at 5 mm.
- **Pinch pleats (double and triple):** the header is correct, but below it each pleat tends to stay as two or three separate narrow folds for a long way down. In real curtains they merge into one large rounded fold. Raising **Bending stiffness** is the first thing to try.
- **Settle time:** fine meshes are slow. These times are for 0.6 m × 2.5 m test panels, three running at once:

  | Type | Vertices | Time |
  |---|---|---|
  | Wave, eyelet, tab top | 5–8k | 0.7–2 min |
  | Goblet, rod pocket | 29–40k | 7 min |
  | Single pinch, pencil, box, inverted box | 24–38k | 9–10 min |
  | Double pinch | 37k | 11 min |
  | Triple pinch | 43k | 18 min |

  Time scales roughly with rail width. Lower the resolution for drafts.
- **The object scale must be 1.** Sizes are real-world.
- **Rings, tabs and the rod are simple helper objects** parented to the curtain (toggle *Rod, rings and tabs*). They are rebuilt with the curtain, so model your own hardware if you need detail.

## Why it works this way

Blender's cloth **Rest Shape Key** does nothing in Blender 5.0–5.2. The modifier only uses it in a case that no longer happens. The add-on works around it:

- **Dynamic Mesh** is on, so rest lengths and bending angles follow the base mesh on every frame.
- A **Flat** shape key is animated from 0 to 1 over the first 10 frames. The cloth starts as the pleated prism, and then its rest state becomes the flat sheet.
- The header is held by pinned **anchor** vertices that never move. They are joined to the header with sewing springs and removed after the settle.

The [prototype](prototype/README.md) shows the experiments behind this.
