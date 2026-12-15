"""The question a paused settle asks, drawn in the 3D viewport.

Blender's own dialogs take every mouse event, so the view can't be rotated
behind them. This one is only drawn; the settle operator handles the clicks
and lets the view navigation through.
"""

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

# (answer, label)
BUTTONS = (("KEEP", "Keep this shape (Enter)"),
           ("PREVIEW", "Back to preview (Backspace)"),
           ("CONTINUE", "Continue (Esc)"))

NAVIGATION = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM",
              "MOUSEROTATE", "MOUSESMARTZOOM", "NDOF_MOTION",
              "NUMPAD_0", "NUMPAD_1", "NUMPAD_2", "NUMPAD_3", "NUMPAD_4", "NUMPAD_5", "NUMPAD_6",
              "NUMPAD_7", "NUMPAD_8", "NUMPAD_9", "NUMPAD_PERIOD", "NUMPAD_PLUS", "NUMPAD_MINUS"}

_state = {"handle": None, "hover": None, "lines": ()}


def _scale():
    return bpy.context.preferences.system.ui_scale


def _region(area):
    return next(r for r in area.regions if r.type == "WINDOW")


def _side_widths(area, region):
    """Width covered by the toolbar and the sidebar when they overlap the view."""
    left = right = 0
    for r in area.regions:
        if r.type in {"TOOLS", "UI"} and r.width > 1 and region.x <= r.x < region.x + region.width:
            if r.x + r.width / 2 < region.x + region.width / 2:
                left = max(left, r.x + r.width - region.x)
            else:
                right = max(right, region.x + region.width - r.x)
    return left, right


def _layout(area):
    """Box, text positions and button boxes (x0, y0, x1, y1) in region pixels."""
    region, s = _region(area), _scale()
    lo, right = _side_widths(area, region)
    hi = region.width - right
    pad, row, gap = 12 * s, 26 * s, 6 * s
    blf.size(0, 12 * s)
    wide = max(blf.dimensions(0, label)[0] for _, label in BUTTONS) + 24 * s
    ncol = 3 if 3 * wide + 2 * gap + 2 * pad <= hi - lo - 20 * s else 1
    nrow = len(BUTTONS) // ncol
    text = max(blf.dimensions(0, t)[0] for t in _state["lines"])
    inner = max(ncol * wide + (ncol - 1) * gap, text)
    wide = (inner - (ncol - 1) * gap) / ncol
    x0 = max(lo + 10 * s, (lo + hi - inner) / 2 - pad)
    y0 = 24 * s
    top = y0 + pad + nrow * row + (nrow - 1) * gap
    buttons = {}
    for i, (key, _) in enumerate(BUTTONS):
        bx = x0 + pad + (i % ncol) * (wide + gap)
        by = top - row - (i // ncol) * (row + gap)
        buttons[key] = (bx, by, bx + wide, by + row)
    line = 20 * s
    texts = [(x0 + pad, top + 10 * s + (len(_state["lines"]) - 1 - i) * line)
             for i in range(len(_state["lines"]))]
    box = (x0, y0, x0 + inner + 2 * pad, top + len(texts) * line + pad)
    return box, texts, buttons


def _rect(box, colour):
    x0, y0, x1, y1 = box
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    shader.uniform_float("color", colour)
    batch_for_shader(shader, "TRIS", {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]},
                     indices=[(0, 1, 2), (0, 2, 3)]).draw(shader)


def _text(x, y, s, colour):
    blf.color(0, *colour)
    blf.position(0, x, y, 0)
    blf.draw(0, s)


def _draw():
    area = bpy.context.area
    box, texts, buttons = _layout(area)
    s = _scale()
    gpu.state.blend_set("ALPHA")
    _rect(box, (0.09, 0.09, 0.09, 0.92))
    for i, ((x, y), line) in enumerate(zip(texts, _state["lines"])):
        _text(x, y, line, (1, 1, 1, 1) if i == 0 else (0.75, 0.75, 0.75, 1))
    for key, label in BUTTONS:
        b = buttons[key]
        colour = (0.28, 0.45, 0.70, 1) if key == "KEEP" else (0.33, 0.33, 0.33, 1)
        if key == _state["hover"]:
            colour = tuple(min(1.0, v + 0.12) for v in colour[:3]) + (1,)
        _rect(b, colour)
        w = blf.dimensions(0, label)[0]
        _text((b[0] + b[2] - w) / 2, b[1] + 9 * s, label, (1, 1, 1, 1))
    gpu.state.blend_set("NONE")


def _redraw(context):
    for area in context.screen.areas:
        if area.type == "VIEW_3D":
            area.tag_redraw()


def show(context, lines):
    hide(context)
    _state.update(lines=tuple(lines), hover=None)
    _state["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_PIXEL")
    _redraw(context)


def hide(context):
    if _state["handle"]:
        bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], "WINDOW")
        _state["handle"] = None
        _redraw(context)


def _view_under(context, event):
    """The 3D view whose main region is under the mouse, sidebars excluded."""
    x, y = event.mouse_x, event.mouse_y
    for area in context.screen.areas:
        if area.type != "VIEW_3D":
            continue
        over = [r for r in area.regions if r.width > 1 and r.height > 1
                and r.x <= x < r.x + r.width and r.y <= y < r.y + r.height]
        if over and all(r.type == "WINDOW" for r in over):
            return area
    return None


def button_under(context, event):
    """Answer of the button under the mouse, or None. Also updates the highlight."""
    key, area = None, _view_under(context, event)
    if area:
        region = _region(area)
        x, y = event.mouse_x - region.x, event.mouse_y - region.y
        for k, (x0, y0, x1, y1) in _layout(area)[2].items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                key = k
    if key != _state["hover"]:
        _state["hover"] = key
        _redraw(context)
    return key


def is_navigation(context, event):
    """Events that only move the view, and only over a 3D view: elsewhere the
    same wheel or keys could change the frame or the scene."""
    area = _view_under(context, event)
    if not area:
        return False
    if event.type == "MOUSEMOVE":
        return True
    if event.type in NAVIGATION:
        return not (event.alt and event.type.startswith("WHEEL"))      # Alt+wheel: frame change
    if event.type == "LEFTMOUSE":
        prefs = context.preferences
        if event.alt:           # rotate without a middle button
            return (prefs.inputs.use_mouse_emulate_3_button
                    or prefs.keymap.active_keyconfig.startswith("Industry"))
        # the navigation gizmo, top right beside the sidebar
        region, s = _region(area), _scale()
        _, right = _side_widths(area, region)
        x, y = event.mouse_x - region.x, event.mouse_y - region.y
        return (region.width - right - 130 * s <= x <= region.width - right
                and y >= region.height - 290 * s)
    return False
