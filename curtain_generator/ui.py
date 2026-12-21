"""Sidebar panel (View3D > Sidebar > Curtain) and the Add menu entry."""

import bpy

from .ops import settling
from .props import FIELDS


class CURTAIN_PT_main(bpy.types.Panel):
    bl_label = "Curtain"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Curtain"

    def draw(self, context):
        lay = self.layout
        ob = context.active_object
        if not (ob and ob.type == "MESH" and ob.curtain.is_curtain):
            lay.operator_menu_enum("object.curtain_add", "type", text="Add Curtain", icon="ADD")
            return
        c = ob.curtain
        lay.use_property_split = True
        lay.use_property_decorate = False

        lay.prop(c, "type")
        col = lay.column(align=True)
        col.prop(c, "width")
        col.prop(c, "height")
        lay.row().prop(c, "position", expand=True)
        if c.position == "OPEN":
            lay.row().prop(c, "stack", expand=True)
            lay.prop(c, "tightness", slider=True)
            lay.label(text=f"Covers {c.hung_width:.2f} m of the rail")

        box = lay.box()
        box.label(text="Heading")
        col = box.column(align=True)
        for name, label in FIELDS[c.type]:
            if name == "seed":
                continue
            col.prop(c, name, text=label) if label else col.prop(c, name)
        if c.type in ("EYELET", "TAB_TOP", "ROD_POCKET"):
            box.prop(c, "add_hardware")

        box = lay.box()
        box.label(text="Variation")
        col = box.column(align=True)
        col.prop(c, "seed")
        col.prop(c, "unevenness")
        col.prop(c, "irregularity")

        box = lay.box()
        box.label(text="Mesh")
        col = box.column(align=True)
        col.prop(c, "resolution")
        col.prop(c, "row_spacing")
        box.label(text=f"{c.vert_count:,} vertices · fabric width {c.fabric_width:.2f} m")
        for n in filter(None, c.notes.split(" | ")):
            box.label(text=n, icon="INFO")

        box = lay.box()
        box.label(text="Simulation")
        col = box.column(align=True)
        col.prop(c, "frames")
        col.prop(c, "gather_frames")
        col.prop(c, "damping")
        col.prop(c, "quality")
        col = box.column(align=True)
        col.prop(c, "mass")
        col.prop(c, "bending")
        col.prop(c, "header_stiffness")
        col.prop(c, "tension")
        box.prop(c, "self_collision")

        lay.prop(c, "auto_update")

        if tuple(round(s, 4) for s in ob.scale) != (1.0, 1.0, 1.0):
            lay.label(text="Apply the object scale: sizes are real-world", icon="ERROR")
        if settling["on"]:
            lay.label(text="Paused: choose in the 3D view" if settling["paused"]
                      else "Simulating: press Esc to stop", icon="INFO")
            return
        col = lay.column(align=True)
        col.scale_y = 1.4
        if c.state == "SETTLED":
            col.label(text="Settled" + (" - settings changed" if c.outdated else ""),
                      icon="ERROR" if c.outdated else "CHECKMARK")
        col.operator("object.curtain_settle", text="Settle" if c.state == "PRISM" else "Settle Again",
                     icon="PLAY")
        row = lay.row(align=True)
        row.operator("object.curtain_rebuild", text="Preview", icon="FILE_REFRESH")
        row.operator("object.curtain_reset_type", text="Type Defaults", icon="LOOP_BACK")


def menu_add(self, context):
    self.layout.operator_menu_enum("object.curtain_add", "type", text="Curtain", icon="MOD_CLOTH")


classes = (CURTAIN_PT_main,)
