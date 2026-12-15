"""Curtain Generator: a flat sheet gathered into a pleated header by cloth simulation.

Add > Mesh > Curtain, then View3D > Sidebar > Curtain > Settle.
"""

import bpy

from . import ops, props, ui

_classes = (props.CurtainSettings,) + ops.classes + ui.classes


def register():
    for c in _classes:
        bpy.utils.register_class(c)
    bpy.types.Object.curtain = bpy.props.PointerProperty(type=props.CurtainSettings)
    bpy.types.VIEW3D_MT_mesh_add.append(ui.menu_add)


def unregister():
    bpy.types.VIEW3D_MT_mesh_add.remove(ui.menu_add)
    del bpy.types.Object.curtain
    for c in reversed(_classes):
        bpy.utils.unregister_class(c)
