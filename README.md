# Curtain Generator for Blender 5.x

Pleated curtains for ArchViz. The add-on starts from a flat sheet of fabric and gathers its top edge into the header of the chosen pleat type, the way a curtain maker would. The cloth simulation does the rest: the folds below the header and the hem come from the simulation, not from a drawn shape. A seed gives each curtain its own variant.

## Install

1. Build the extension zip from the `curtain_generator` folder (it lands in `dist/`):

```bash
"C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" --factory-startup --command extension build --source-dir curtain_generator --output-dir dist
```

2. In Blender 5.0 or later: **Edit › Preferences › Get Extensions › ⌄ (top right) › Install from Disk…**, and pick `dist/curtain_generator-3.0.0.zip`.

## Use

1. Put the 3D cursor where the **top edge of the curtain, centred on the rail** should be.
2. **Add › Mesh › Curtain** and pick a pleat type. The object's origin is that top-centre point; the curtain hangs down −Z with the room side toward −Y. Rotate the object about Z to face your window.
3. Set the curtain up in **Sidebar (N) › Curtain**. Until it is settled, the curtain shows a **preview**: the header extruded straight down. With **Live update** on, the preview rebuilds as you change settings.
4. Press **Settle**. The viewport shows the flat fabric gathering into the header and settling, and the status bar shows progress. If the curtain already looks right, press **Esc** to stop early: the simulation pauses, and buttons at the bottom of the viewport let you keep the current shape (**Enter**), go back to the preview (**Backspace**) or continue (**Esc** again). While it is paused you can rotate, pan and zoom the view to inspect the curtain; this does not affect the simulation. When it finishes, the curtain mesh is replaced by the settled shape: a single layer of faces with no thickness (see [Adding thickness](#adding-thickness)).
5. Changing settings on a settled curtain marks it as outdated. Press **Settle Again** to redo it, or **Preview** to go back to the preview.

Each curtain object is one panel. For a pair, add two curtains. Any objects in the scene with a Collision modifier (sills, walls, a floor) take part in the settle.

**UVs:** U is the distance along the fabric and V is the height, both in metres, so a fabric texture at real scale maps without stretching. Stretch in the settled fabric stays around 1%.

## Closed and open

**Position** switches between a closed curtain, drawn across the window, and an open one, pushed together. **Rail width** is always the width of the closed curtain: it sets the fabric and the number of pleats, and an open curtain is the same curtain with its fixings closer together. The rod keeps its full length.

- **Stack:** where the open curtain goes: the left end of the rail, the right end (as seen from the room), or the centre.
- **Tightness:** 100% is as tight as the pleat type gets, 0% is as wide as closed. The panel shows how much of the rail the curtain covers.

**Settle** gathers an open curtain closed first and then pushes it together, so it takes longer than a closed one. The result is one mesh, in the position you chose.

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
| Eyelet | a patch around each eyelet | fullness, eyelet spacing, pole and eyelet diameter, fabric above the eyelets |
| Tab top | the top edge (2 cm) | fullness, tab spacing, pole diameter, tab width and drop |
| Rod pocket | the sleeve around the rod (+ ruffle) | fullness, gather size, pole diameter, ruffle |

Double and triple pinch headers are lofted through three cross-sections: the fanned top edge, the closed pinch at the stitching, and the fanned profile again at the header's lower edge. The cross-sections are drawn in [pleat_types/pleat_types.md](pleat_types/pleat_types.md).

The number of pleats/waves is fitted to the rail width, and the spacing is adjusted slightly so they fit exactly. Wave, eyelet, tab-top, pencil and rod-pocket headers always have an odd number of half-waves (so an even number of carriers, eyelets or tabs): the first and last fold both bulge toward the room, and both side edges turn back toward the wall the same way. On eyelet curtains the fabric runs on past the outer eyelets: a straight end carries on to the wall side, in the direction in which the wave reaches the pole. The rail width includes these ends. **Fabric above eyelets** (default 2.5 cm) is the distance from the eyelet ring to the top edge; the curtain height is measured from the top edge, so a larger value lowers the pole, not the hem. On tab top curtains the fabric runs flat along the pole under each tab and folds between the tabs, each fold to the room or the wall side at random (change the **Seed** for another pattern); the outer tabs end flush with the side edges. The top of a rod pocket curtain is a real sleeve: the fabric goes up behind the rod, over it and down the front to a seam below. It gathers along the rod and hangs on it: the folds are shallow where the weight presses them on the rod and reach their full depth at the seam. With a **Ruffle height** a second seam closes it above the rod, and both layers stand on up.

## Settings worth knowing

- **Variation:** two curtains with the same settings and seed come out the same; a different **Seed** gives a different variant. **Fabric unevenness** is the largest local shrink of the fabric (default 0.015 = 1.5%); uneven fabric is what makes curtains hang differently, and above ~0.03 it looks crumpled. **Pleat irregularity** varies the depth of each pleat. Seeded noise in bending and stretch stiffness is always on.
- **Resolution / Row spacing:** vertex spacing along the fabric and from the header to the hem. Each type sets its own: 2 cm × 3.5–4 cm for wave, eyelet and tab top; 0.7–1 cm × 3.5 cm for pinches, goblets, boxes and gathers. **Open** wave, eyelet and tab top curtains default to a finer mesh (1.2–1.35 cm along the fabric), because a coarser one tangles at the hem. The header band always uses the resolution (at most 1.5 cm) for its rows. Halving the resolution roughly doubles the vertex count and more than doubles the settle time.
- **Frames, Gather frames, Damping:** simulation length; how long one pleat takes to gather from the flat sheet; and the air damping after the gather, which stops the curtain swinging (it starts out much wider than the rail). Pinch pleats need ~300 frames.
- **Fabric weight, Bending stiffness, Stretch stiffness:** the usual cloth settings. Stretch stiffness is set high (40) on purpose, so the hem barely drops under the fabric's weight. The fabric is cut longer by half the unevenness, so after it shrinks the hem lands at the set height. These settings belong to the pleat type and are reset when you change it: eyelet and tab top curtains default to a heavier fabric.
- **Header stiffness:** bending stiffness of the top 10 cm, like a sewn-in stiffening band. It keeps the top edge from sagging between the fixings while the fabric below stays soft. Only eyelet and tab top curtains use it by default (100); 0 means the same as the fabric.

## Adding thickness

The curtain is a single layer of faces, to keep the triangle count low for real-time use. Two things follow from that:

- **In a game engine,** back faces are usually hidden, so the curtain disappears from one side. Make its material two-sided (in Unreal Engine: the **Two Sided** option in the material's details).
- **For close-up renders,** where the hem and side edges should look solid, add the thickness yourself after settling:
  1. Select the curtain and choose **Properties › Modifiers › Add Modifier › Generate › Solidify**.
  2. Set **Thickness** to 0.001 m (1 mm) and **Offset** to 0, so it grows equally to both sides.
  3. Leave **Even Thickness** off: it makes spikes at tight folds.

Solidify more than doubles the triangles. Skip it for sheers: light would pass through two surfaces instead of one, and the fabric would look darker. The modifier stays on the object through **Settle Again** and does not affect the simulation.

## Known limitations

- **Features smaller than the mesh can carry are widened.** The panel shows a note when this happens, for example 8 mm pencil gathers are simulated as 1.1 cm at 7 mm resolution.
- **Box and inverted box pleats:** the folded-back layers are only ~3.5 mm apart. Pleats can still crumple just below the stitched band, where the fabric turns free.
- **Settle time:** these times are for 0.6 m × 2.5 m test panels, three running at once:

  | Type | Vertices | Time |
  |---|---|---|
  | Eyelet, tab top | 2.7–3.9k | 0.5–1 min |
  | Wave | 4.5k | 1 min |
  | Single, double and triple pinch, goblet, box, inverted box | 9–12k | 2.7–3.8 min |
  | Pencil | 18k | 4 min |
  | Rod pocket | 18k | 6 min |

  Time scales roughly with rail width. Lower the resolution for drafts. These are closed curtains. Open ones take longer: 2.5–11 min for 0.6–0.9 m panels, and about 11 min for a 1.4 m wave (five running at once).
- **Open curtains:** the folds are very close together, so now and then one catches on its neighbour near the hem. Another **Seed** or a slightly lower **Tightness** can clear it.
- **The object scale must be 1.** Sizes are real-world.
- **Rings, tabs and the rod are simple helper objects** parented to the curtain (toggle *Rod, rings and tabs*). They are rebuilt with the curtain, so model your own hardware if you need detail.

## Why it works this way

Version 1 extruded the header straight down as a start shape and let it relax toward a flat rest state. It was slow (up to 18 min per panel), every seed gave practically the same curtain, and pinch pleats stayed as narrow separate folds. Version 2 gathers a flat sheet instead:

- The curtain mesh is the **flat sheet**, which is also the cloth's rest state. (Blender's cloth Rest Shape Key does nothing in Blender 5.0–5.2, so a flat rest state can't be given any other simple way.)
- Only the header band is **pinned**. The *Curtain Gather* Geometry Nodes modifier, before the cloth, folds the band from the flat sheet into the header profile. It animates the fold angle, not the vertex positions: every mesh edge along the band turns towards its final heading, so the fabric keeps its length on the way (apart from turns tighter than the mesh). The whole band folds in step, so pleats never overtake each other.
- For an open curtain the same modifier then turns every edge on, from its heading in the closed header to its heading in the open one.
- The same modifier shows the preview before a settle.
- **Variation** comes from the seed: the cloth's Shrink, Bend and Stretch vertex groups hold smooth seeded noise, and pleat depth varies slightly.
- The cloth solver itself is deterministic: identical inputs give identical curtains, so all variation has to be put into the inputs.

The [prototype](prototype/README.md) shows the experiments behind this.
