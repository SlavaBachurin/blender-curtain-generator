# Pleat types: draft catalogue

My draft for you to correct. Every sketch is a **top view of the header** (rail along the drawing, wall at the top, room at the bottom) at **1:1 scale in mm**. You can open and edit them in Inkscape or Illustrator. The drawn fabric length is solved to match the stated fullness exactly. [make_sketches.py](make_sketches.py) regenerates all sketches and [profiles.json](profiles.json), so values can also be changed there.

Following the revised hybrid approach, there are **no hem drawings**: the hem comes from the simulation. The extra field **Pin band** gives the part of the curtain that is stiffened in reality and gets pinned in the simulation.

**Priority** was my guess for typical ArchViz work; you've confirmed it. Each type is drawn in **two states**: closed and open (see below).

Double and triple pinch have **three cross-sections**: the fanned top edge, the closed pinch at the stitching (9 cm below), and the fanned profile again at the header's lower edge (18 cm below). All have the same fabric length and the same number of points, so the header is a direct loft through them. The whole header is held; the simulation starts below it.

Overview, closed on the left and open on the right: [all_profiles.svg](all_profiles.svg)

## Closed and open

**Closed** means drawn across the window, **open** means pushed together at the side. Opening a curtain changes neither the fabric nor the number of pleats: only the fixings move closer, so every open drawing has exactly the fabric length and the pleats of its closed one.

| Type | What moves | Spacing closed → open | Open width |
|---|---|---|---|
| Wave | carriers; the waves get deeper | 6 → 1.3 cm | 22% |
| Pencil | hooks; the taped gathers stay, the tape folds between the hooks | 8 → 2.6 cm | 34% |
| Single pinch | pleats; the flat spaces fold back to the window | 11 → 2.2 cm | 20% |
| Double pinch | the same, and the fan closes from 18° to 5° | 11.2 → 2.5 cm | 22% |
| Triple pinch | the same, and the fan closes from 32° to 7° | 11.5 → 2.8 cm | 24% |
| Goblet | the same, until the cups nearly touch | 13.2 → 5 cm | 38% |
| Box, inverted box | joints; each face folds back to the window along its middle | 10 → 3.2 cm | 30–31% |
| Eyelet | eyelets; the waves get deeper | 9 → 1.6 cm | 17% |
| Tab top | tabs, until they nearly touch | 12 → 4.8 cm | 44% |
| Rod pocket | the whole sleeve bunches up on the rod | gathers × 0.5 | 50% |

Open width is the share of the closed width, for the panels drawn here. The open spacings are my estimates, as small as the layers allow without touching.

Some types can also be pulled **wider** than the closed drawing, which flattens the folds:
- **Wave:** up to about 11 cm between the carriers (fullness 1.1).
- **Eyelet:** up to about 14 cm. Beyond that the 4 cm rings would tilt more than 45° and jam on the 2.8 cm pole.
- **Tab top:** up to about 15 cm between the tabs.

Pinch, goblet and pencil headings are already almost flat when closed, and box pleats are stitched, so they don't stretch.

---

## 01 · Wave / Ripplefold
Closed:
![wave, closed](svg/01_wave.svg)

Open:
![wave, open](svg/01_wave_open.svg)

```
Name: Wave / Ripplefold
Priority: high (the default in modern interiors and offices)
Top view: svg/01_wave.svg
Typical values: carrier spacing 6 cm (repeat 12 cm), fullness 2.0, depth ~10 cm
Controls in UI: fullness (1.6–2.6), carrier spacing (5–10 cm), lobe roundness, randomness
Pin band: only the top edge at the carriers (snap tape is soft, ~3 cm); folds hold by fullness, not stiffness
Notes: very regular, symmetrical S-curve; the fabric crosses the rail at every carrier.
       Odd number of half-waves (even carrier count): both edge waves bulge toward the room.
       Depth follows from fullness and carrier spacing.
       Hangs as clean vertical columns; the hem barely flares.
```

## 02 · Pencil pleat
Closed:
![pencil, closed](svg/02_pencil.svg)

Open:
![pencil, open](svg/02_pencil_open.svg)

```
Name: Pencil pleat
Priority: medium-high (very common in residential work)
Top view: svg/02_pencil.svg
Typical values: gathers ~1.6 cm, fullness 2.0–2.5, hook every ~8 cm, header depth ~2 cm
Controls in UI: fullness, gather size, irregularity (seed), hook spacing
Pin band: heading tape 7.5 cm, pinned at the hooks; tape stiffness keeps the tight gathers
Notes: tight, slightly irregular tubes at the top only. Below the tape they relax into
       large soft folds roughly at hook spacing, which is a pure simulation result and a
       good test of the flat rest shape idea.
```

## 03 · Single pinch pleat
Closed:
![single pinch, closed](svg/03_pinch_single.svg)

Open:
![single pinch, open](svg/03_pinch_single_open.svg)

```
Name: Single pinch pleat
Priority: medium
Top view: svg/03_pinch_single.svg
Typical values: space 10 cm, pleat allowance 12 cm, fullness ~2.0, pleat depth ~6 cm
Controls in UI: space between pleats, pleat allowance (or fullness), pleat count auto-fit to rail
Pin band: buckram 10 cm; pleat stitched 10 cm down from the top
Notes: flat spaces bow slightly toward the room. One loop per pleat; below the stitching
       the loop opens into one deep soft fold. Contemporary, tailored look.
```

## 04 · Double pinch pleat
Closed, top edge (fanned):
![double pinch, closed, top edge](svg/04_pinch_double.svg)

Closed, at the stitching 9 cm below the top:
![double pinch, closed, at the stitching](svg/04b_pinch_double_closed.svg)

Open, top edge (the fan is pressed together):
![double pinch, open, top edge](svg/04_pinch_double_open.svg)

Open, at the stitching:
![double pinch, open, at the stitching](svg/04b_pinch_double_open.svg)

```
Name: Double pinch pleat
Priority: medium
Top view: svg/04_pinch_double.svg (top edge, and again at 18 cm) + svg/04b_pinch_double_closed.svg (pinch, 9 cm down)
Typical values: space 10 cm, pleat allowance 14 cm, fullness ~2.15,
                depth ~3.6 cm at the top edge, ~4.0 cm at the pinch
Controls in UI: space, allowance, fan angle at the top edge, pinch height (default 9 cm)
Pin band: whole header, 2 × pinch height (18 cm); lofted fanned top edge → closed pinch → fanned lower edge
Notes: two folds fan slightly at the top edge and are pressed parallel at the stitching.
       Below the pin band, the pleat is free to open up in the simulation.
```

## 05 · Triple pinch (French) pleat
Closed, top edge (fanned):
![triple pinch, closed, top edge](svg/05_pinch_triple.svg)

Closed, at the stitching 9 cm below the top:
![triple pinch, closed, at the stitching](svg/05b_pinch_triple_closed.svg)

Open, top edge (the fan is pressed together):
![triple pinch, open, top edge](svg/05_pinch_triple_open.svg)

Open, at the stitching:
![triple pinch, open, at the stitching](svg/05b_pinch_triple_open.svg)

```
Name: Triple pinch (French) pleat
Priority: high (the classic one for hotels and traditional interiors)
Top view: svg/05_pinch_triple.svg (top edge, and again at 18 cm) + svg/05b_pinch_triple_closed.svg (pinch, 9 cm down)
Typical values: space 10 cm, pleat allowance 18 cm, fullness ~2.45,
                depth ~3.5 cm at the top edge, ~3.6 cm at the pinch
Controls in UI: space, allowance (or fullness), fan angle at the top edge,
                pinch height (default 9 cm), pleat count auto-fit to rail
Pin band: whole header, 2 × pinch height (18 cm); lofted fanned top edge → closed pinch → fanned lower edge
Notes: three folds fan out at the top edge and are pressed parallel at the stitching.
       Below the pin band, each pleat opens into one large rounded fold, which is
       left to the simulation.
       The closed-pinch gaps are fabric thickness in reality; the drawing keeps a
       small gap (~1.5 mm) that the mesh also needs for collisions.
```

## 06 · Goblet pleat
Closed:
![goblet, closed](svg/06_goblet.svg)

Open:
![goblet, open](svg/06_goblet_open.svg)

```
Name: Goblet pleat
Priority: low (formal, theatrical interiors)
Top view: svg/06_goblet.svg
Typical values: space 12 cm, pleat allowance 16 cm, fullness ~2.1, cup Ø ~4.5 cm
Controls in UI: space, cup diameter (sets the allowance)
Pin band: buckram 10 cm; the cup is often stuffed with wadding to keep it round
Notes: open cylinder above a pinched base. The cup must stay rigid, so the cup itself is
       part of the pin band and only the fabric below it is simulated.
```

## 07 · Box pleat
Closed:
![box, closed](svg/07_box.svg)

Open:
![box, open](svg/07_box_open.svg)

```
Name: Box pleat
Priority: low-medium (tailored, also valances and pelmets)
Top view: svg/07_box.svg
Typical values: face 10 cm, fold depth 4 cm each side, fullness ~2.6
Controls in UI: face width, fold depth
Pin band: full header, pressed pleats often stitched 10–15 cm down
Notes: pressed pleats stack badly, so the open state is a first try without a reference photo.
       The gaps between layers are exaggerated in the sketch; in reality they are fabric
       thickness. Three stacked layers need a small but real gap in the mesh for
       collisions. Folds can be pressed all the way down (crisp) or released (soft),
       which could be a toggle in the UI.
```

## 08 · Inverted box pleat
Closed:
![inverted box, closed](svg/08_inverted_box.svg)

Open:
![inverted box, open](svg/08_inverted_box_open.svg)

```
Name: Inverted box pleat
Priority: low-medium (contemporary tailored look)
Top view: svg/08_inverted_box.svg
Typical values: same as box pleat: face 10 cm, fold depth 4 cm, fullness ~2.6
Controls in UI: face width, fold depth
Pin band: as box pleat
Notes: the mirror image of the box pleat: the folds meet on the room side, the back is flat.
       Could be the same type with a "facing: room / wall" toggle.
```

## 09 · Eyelet / Grommet
Closed:
![eyelet, closed](svg/09_eyelet.svg)

Open:
![eyelet, open](svg/09_eyelet_open.svg)

```
Name: Eyelet / Grommet
Priority: high (residential, very common with ready-made curtains)
Top view: svg/09_eyelet.svg
Typical values: pole Ø 2.8 cm, eyelet spacing on the pole 9 cm (repeat 18 cm), fullness 1.9, depth ~12 cm,
          2.5 cm of fabric above the eyelet rings
Controls in UI: fullness, eyelet spacing, pole diameter, eyelet diameter, fabric above eyelets, even eyelet count enforced
Pin band: a ring of fabric around each eyelet (~4 cm interlining); fabric between eyelets is free,
          but the top 10 cm is stiffened (interlining), so it doesn't sag
Notes: large, deep, soft waves. The eyelet count must be even (an odd number of half-waves), so the first and last
       waves both bulge toward the room and both edges turn back to the wall.
       Past the first and last eyelet the fabric runs straight to the back of the curtain, in the direction
       in which the wave reaches the pole.
```

## 10 · Tab top
Closed:
![tab top, closed](svg/10_tab_top.svg)

Open:
![tab top, open](svg/10_tab_top_open.svg)

```
Name: Tab top
Priority: low (casual residential)
Top view: svg/10_tab_top.svg
Typical values: pole Ø 2.5 cm, tab spacing 12 cm, fullness 1.35, depth ~9 cm
Controls in UI: fullness, tab spacing, tab width and length, pole diameter
Pin band: the stitched top edge (2 cm); the top 10 cm is stiffened (interlining), so it doesn't sag
Notes: a tab hangs flat on the pole, so the fabric runs along the pole under each tab and the tab meets it
       over its whole width; the folds are between the tabs. Nothing makes neighbouring folds alternate, so
       the side of each fold is random (more often the room side), the tabs are not quite evenly spaced, and
       the open folds lean a little this way and that. The outer tabs end flush with the side edges.
       The tab loops themselves are separate small geometry around the pole.
```

## 11 · Rod pocket
Closed:
![rod pocket, closed](svg/11_rod_pocket.svg)

Open:
![rod pocket, open](svg/11_rod_pocket_open.svg)

```
Name: Rod pocket
Priority: low (sheers, café curtains)
Top view: svg/11_rod_pocket.svg
Typical values: rod Ø 1.6 cm, fullness 2.5–3, irregular gathers ~2.6 cm
Controls in UI: fullness, irregularity (seed), rod diameter, optional ruffle height above the rod
Pin band: the sleeve around the rod
Notes: a two-layer sleeve that hangs on the rod: the fabric goes up behind the rod, over it and down the front,
       to a seam under the rod. The curtain's weight pulls it taut, so the valleys of the gathers lie on the
       rod, the ridges stand off it only a little, and both layers drop straight to the seam, where the folds
       reach their full depth. The drawing shows both layers from above, and the sleeve from the side, with a
       ridge and a valley as thin lines. The bunching is irregular and varies from
       photo to photo, so a seeded random profile suits it best.
```

---

## Decisions (13 Nov 2026)

1. **Priorities:** as listed. Prototype **wave** and **triple pinch** first.
2. **Pinch pleats:** double and triple pinch get three cross-sections: the fanned top edge, the closed pinch below it, and the fanned profile again at the header's lower edge (same distance below the pinch). The whole header is held (revised 17 Nov 2026).
3. **Open/closed:** each type has a closed and an open state with the same fabric and pleats. The flat spaces between pinch pleats fold back to the window (revised 20 Dec 2026; it was out of scope before).
4. **Types:** these 11 are the full set; no roman blinds, double-layer tracks or valances.
