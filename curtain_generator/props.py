"""Curtain settings stored on each curtain object (Object.curtain)."""

import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import profiles

_guard = {"busy": False}


def _changed(self, context):
    """Any setting changed: rebuild the preview, or mark a settled curtain outdated."""
    if _guard["busy"] or not self.is_curtain:
        return
    ob = self.id_data
    if self.state == "PRISM" and self.auto_update and ob.mode == "OBJECT":
        from . import build
        build.rebuild(ob)
    else:
        self.outdated = True


def apply_type_defaults(c):
    d = {**profiles.FABRIC, **profiles.DEFAULTS[c.type]}
    _guard["busy"] = True
    try:
        for k, v in d.items():
            if k in profiles.FABRIC or k in ("frames", "gather_frames", "fullness", "roundness"):
                setattr(c, k, v)
            elif k == "fan_angle":
                c.fan_angle = math.radians(v)
            elif k == "res":
                c.resolution = v / 100.0
            elif k == "row":
                c.row_spacing = v / 100.0
            else:
                setattr(c, k, v / 100.0)
        c.quality = 6
    finally:
        _guard["busy"] = False


def _type_changed(self, context):
    if _guard["busy"] or not self.is_curtain:
        return
    apply_type_defaults(self)
    _changed(self, context)


def L(name, default, mn, mx, desc="", **kw):
    return FloatProperty(name=name, default=default, min=mn, soft_max=mx, unit="LENGTH",
                         subtype="DISTANCE", precision=3, description=desc, update=_changed, **kw)


class CurtainSettings(bpy.types.PropertyGroup):
    is_curtain: BoolProperty(default=False, options={"HIDDEN"})
    type: EnumProperty(name="Pleat type", items=profiles.TYPES, default="WAVE", update=_type_changed)

    width: L("Rail width", 1.4, 0.1, 6.0, "Finished width of the curtain on the rail")
    height: L("Height", 2.5, 0.3, 6.0, "From the top edge to the hem")

    # heading
    fullness: FloatProperty(name="Fullness", default=2.0, min=1.05, soft_max=3.5, precision=2,
                            description="Fabric width / rail width", update=_changed)
    spacing: L("Spacing", 0.06, 0.02, 0.4)
    roundness: FloatProperty(name="Roundness", default=0.75, min=0.4, max=1.0, precision=2,
                             description="Lower = rounder, fuller lobes", update=_changed)
    header_depth: L("Header depth", 0.03, 0.005, 0.3, "Depth of the stiffened, held header band")
    gather: L("Gather size", 0.008, 0.003, 0.05, "Half-width of one gather")
    allowance: L("Pleat allowance", 0.18, 0.04, 0.4, "Fabric used by one pleat")
    pinch_width: L("Pinch width", 0.015, 0.005, 0.06, "Width of the pinched base of a pleat")
    fan_angle: FloatProperty(name="Fan angle", default=math.radians(32), min=0.0, max=math.radians(60),
                             subtype="ANGLE", description="Fan of the outer folds at the top edge",
                             update=_changed)
    pinch_height: L("Pinch height", 0.09, 0.03, 0.2, "Stitching below the top edge. The held "
                    "header ends twice as far down, where the folds fan again")
    cup_diameter: L("Cup diameter", 0.045, 0.02, 0.1)
    face: L("Face width", 0.10, 0.03, 0.3)
    fold_depth: L("Fold depth", 0.04, 0.01, 0.15)
    pole_diameter: L("Pole diameter", 0.028, 0.008, 0.08)
    eyelet_diameter: L("Eyelet diameter", 0.04, 0.02, 0.1)
    eyelet_margin: L("Fabric above eyelets", 0.025, 0.0, 0.1,
                     "From the top edge of the fabric to the eyelet ring")
    edge: L("Edge offset", 0.03, 0.005, 0.1, "How far past the outer eyelet the side edge ends, along "
            "the pole. The fabric runs straight from the eyelet to the back of the curtain")
    tab_width: L("Tab width", 0.04, 0.015, 0.12)
    tab_length: L("Tab drop", 0.06, 0.02, 0.2, "Pole centre above the top edge")
    ruffle: L("Ruffle height", 0.0, 0.0, 0.15, "Heading above the rod")
    seed: IntProperty(name="Seed", default=1, min=0, update=_changed,
                      description="Change for a different variant of the same curtain")
    unevenness: FloatProperty(name="Fabric unevenness", default=0.015, min=0.0, soft_max=0.05,
                              max=0.2, subtype="FACTOR", precision=3, update=_changed,
                              description="Largest local shrink of the fabric (0.015 = 1.5%). "
                              "Uneven fabric is what makes two curtains hang differently; "
                              "above ~0.03 it looks crumpled")
    irregularity: FloatProperty(name="Pleat irregularity", default=0.15, min=0.0, max=0.5,
                                subtype="FACTOR", update=_changed,
                                description="Random +- change of each pleat's depth")

    # mesh
    resolution: L("Resolution", 0.02, 0.002, 0.05, "Vertex spacing along the fabric")
    row_spacing: L("Row spacing", 0.035, 0.005, 0.1, "Vertex spacing from the header to the hem "
                   "(the header band uses the resolution, up to 1.5 cm)")

    # simulation
    frames: IntProperty(name="Frames", default=200, min=20, soft_max=600, update=_changed,
                        description="Simulation length. Pinch pleats need ~300")
    gather_frames: IntProperty(name="Gather frames", default=50, min=10, soft_max=200,
                               update=_changed,
                               description="Frames the header takes to fold from the flat sheet")
    damping: FloatProperty(name="Damping", default=4.0, min=0.0, soft_max=20.0, update=_changed,
                           description="Air damping after the gather; stops the curtain swinging")
    quality: IntProperty(name="Quality", default=6, min=1, soft_max=15, update=_changed)
    mass: FloatProperty(name="Fabric weight", default=0.3, min=0.01, soft_max=2.0, unit="MASS",
                        description="Vertex mass (cloth setting)", update=_changed)
    bending: FloatProperty(name="Bending stiffness", default=0.5, min=0.0, soft_max=20.0,
                           update=_changed)
    header_stiffness: FloatProperty(
        name="Header stiffness", default=0.0, min=0.0, soft_max=200.0, update=_changed,
        description="Bending stiffness of the top 10 cm, like a sewn-in stiffening band. It keeps "
        "the top edge from sagging between the fixings. 0 = the same as the fabric")
    tension: FloatProperty(name="Stretch stiffness", default=40.0, min=1.0, soft_max=200.0,
                           update=_changed)
    self_collision: BoolProperty(name="Self collision", default=True, update=_changed)

    # output
    add_hardware: BoolProperty(name="Rod, rings and tabs", default=True, update=_changed,
                               description="Add simple pole, eyelet rings and tab loops")
    auto_update: BoolProperty(name="Live update", default=True,
                              description="Rebuild the preview whenever a setting changes")

    # state
    state: EnumProperty(items=[("PRISM", "Start shape", ""), ("SETTLED", "Settled", "")],
                        default="PRISM", options={"HIDDEN"})
    outdated: BoolProperty(default=False, options={"HIDDEN"})
    n_sheet: IntProperty(options={"HIDDEN"})
    vert_count: IntProperty(options={"HIDDEN"})
    fabric_width: FloatProperty(options={"HIDDEN"}, unit="LENGTH")
    notes: StringProperty(options={"HIDDEN"})


# Settings shown per type, with type-specific labels.
FIELDS = {
    "WAVE": [("fullness", None), ("spacing", "Carrier spacing"), ("roundness", None),
             ("header_depth", "Snap tape")],
    "PENCIL": [("fullness", None), ("gather", None), ("header_depth", "Tape height"), ("seed", None)],
    "PINCH_SINGLE": [("spacing", "Space between pleats"), ("allowance", None),
                     ("pinch_width", None), ("header_depth", "Buckram")],
    "PINCH_DOUBLE": [("spacing", "Space between pleats"), ("allowance", None), ("pinch_width", None),
                     ("fan_angle", None), ("pinch_height", None)],
    "PINCH_TRIPLE": [("spacing", "Space between pleats"), ("allowance", None), ("pinch_width", None),
                     ("fan_angle", None), ("pinch_height", None)],
    "GOBLET": [("spacing", "Space between pleats"), ("cup_diameter", None), ("pinch_width", None),
               ("header_depth", "Buckram")],
    "BOX": [("face", None), ("fold_depth", None), ("header_depth", "Stitched depth")],
    "BOX_INVERTED": [("face", None), ("fold_depth", None), ("header_depth", "Stitched depth")],
    "EYELET": [("fullness", None), ("spacing", "Eyelet spacing"), ("roundness", None),
               ("edge", None), ("pole_diameter", None), ("eyelet_diameter", None),
               ("eyelet_margin", None)],
    "TAB_TOP": [("fullness", None), ("spacing", "Tab spacing"), ("pole_diameter", None),
                ("tab_width", None), ("tab_length", None)],
    "ROD_POCKET": [("fullness", None), ("gather", None), ("pole_diameter", None),
                   ("ruffle", None), ("seed", None)],
}
