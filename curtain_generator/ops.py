"""Operators: add a curtain, rebuild its preview, settle it."""

import time

import bpy
from bpy.props import EnumProperty

from . import build, hud, profiles
from .props import _guard, apply_type_defaults

# The running interactive settle, for the panel.
settling = {"on": False, "paused": False, "frame": 0}


def _curtain(context):
    ob = context.active_object
    return ob if ob and ob.type == "MESH" and ob.curtain.is_curtain else None


class CURTAIN_OT_add(bpy.types.Operator):
    """Add a curtain at the 3D cursor (the origin is the top edge, centred on the rail)"""
    bl_idname = "object.curtain_add"
    bl_label = "Curtain"
    bl_options = {"REGISTER", "UNDO"}

    type: EnumProperty(name="Pleat type", items=profiles.TYPES, default="WAVE")

    def execute(self, context):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        me = bpy.data.meshes.new("Curtain")
        ob = bpy.data.objects.new("Curtain", me)
        context.collection.objects.link(ob)
        ob.location = context.scene.cursor.location
        c = ob.curtain
        _guard["busy"] = True
        c.is_curtain = True
        c.type = self.type
        _guard["busy"] = False
        apply_type_defaults(c)
        build.rebuild(ob)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        return {"FINISHED"}


class CURTAIN_OT_rebuild(bpy.types.Operator):
    """Rebuild the curtain from the settings and show the preview (discards a settled result)"""
    bl_idname = "object.curtain_rebuild"
    bl_label = "Rebuild Preview"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _curtain(context) is not None and context.mode == "OBJECT"

    def execute(self, context):
        ob = _curtain(context)
        build.rebuild(ob)
        ob.curtain.outdated = False
        return {"FINISHED"}


class CURTAIN_OT_reset_type(bpy.types.Operator):
    """Reset the heading and simulation settings to this pleat type's defaults"""
    bl_idname = "object.curtain_reset_type"
    bl_label = "Reset to Type Defaults"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _curtain(context) is not None and context.mode == "OBJECT"

    def execute(self, context):
        ob = _curtain(context)
        apply_type_defaults(ob.curtain)
        if ob.curtain.state == "PRISM":
            build.rebuild(ob)
        else:
            ob.curtain.outdated = True
        return {"FINISHED"}


class CURTAIN_OT_settle(bpy.types.Operator):
    """Gather the flat fabric into the header and let it settle with the cloth simulation.
    The result replaces the curtain mesh. Esc pauses: keep the shape so far or discard it"""
    bl_idname = "object.curtain_settle"
    bl_label = "Settle"
    bl_options = {"REGISTER", "UNDO"}

    _timer = None

    @classmethod
    def poll(cls, context):
        return _curtain(context) is not None and context.mode == "OBJECT"

    # -- shared steps
    def _start(self, context):
        self.ob = _curtain(context)
        self.scene = context.scene
        self.frame0 = self.scene.frame_current
        c = self.ob.curtain
        build.rebuild(self.ob)
        build.prepare_settle(self.ob)
        self.frames = build.total_frames(c)
        self.f = 1
        self.t0 = time.time()

    def _step(self):
        self.scene.frame_set(self.f)
        self.f += 1
        return self.f > self.frames

    def _finish(self, context):
        build.finish(self.ob)
        self.ob.curtain.outdated = False
        self.scene.frame_set(self.frame0)
        early = f" (stopped at frame {self.f - 1} of {self.frames})" if self.f <= self.frames else ""
        self.report({"INFO"}, f"Curtain settled in {time.time() - self.t0:.0f} s{early}")

    def _cancel(self, context):
        self.scene.frame_set(self.frame0)
        build.rebuild(self.ob)

    # -- blocking (scripts, headless)
    def execute(self, context):
        self._start(context)
        while not self._step():
            pass
        self._finish(context)
        return {"FINISHED"}

    # -- interactive: one frame per timer tick, so the viewport shows progress
    def invoke(self, context, event):
        self._start(context)
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.001, window=context.window)
        wm.modal_handler_add(self)
        wm.progress_begin(0, self.frames)
        settling.update(on=True, paused=False, frame=0)
        self._redraw(context)
        return {"RUNNING_MODAL"}

    def _pause(self, context):
        """Stop stepping and ask, in the viewport, what to do with the shape so far."""
        settling["paused"] = True
        self.paused_at = time.time()
        lines = [f"Simulation paused at frame {self.f - 1} of {self.frames}. "
                 "You can rotate and zoom the view."]
        end = build.gather_end(self.ob.curtain)
        if self.f - 1 < end:
            lines.append(f"The header is still moving (until frame {end}).")
        hud.show(context, lines)
        context.workspace.status_text_set(
            "Curtain simulation paused: Enter keeps this shape, Backspace goes back to the preview, "
            "Esc continues")
        self._redraw(context)

    def _modal_paused(self, context, event):
        answer = None
        if event.type in {"MOUSEMOVE", "LEFTMOUSE"}:
            button = hud.button_under(context, event)
            if button and event.type == "LEFTMOUSE":
                if event.value != "PRESS":
                    return {"RUNNING_MODAL"}
                answer = button
        elif event.value == "PRESS" and not event.is_repeat:
            answer = {"RET": "KEEP", "NUMPAD_ENTER": "KEEP", "BACK_SPACE": "PREVIEW",
                      "ESC": "CONTINUE"}.get(event.type)
        if not answer:
            return {"PASS_THROUGH"} if hud.is_navigation(context, event) else {"RUNNING_MODAL"}

        settling["paused"] = False
        hud.hide(context)
        self.t0 += time.time() - self.paused_at          # the pause is not settle time
        if self.scene.frame_current != self.f - 1:       # the cloth goes on from the last frame
            self.scene.frame_set(self.f - 1)
        if answer == "KEEP":
            self._end(context)
            self._finish(context)
            return {"FINISHED"}
        if answer == "PREVIEW":
            self._end(context)
            self._cancel(context)
            self.report({"WARNING"}, "Settle cancelled")
            return {"CANCELLED"}
        self._redraw(context)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if settling["paused"]:
            return self._modal_paused(context, event)
        if event.type == "ESC" and event.value == "PRESS" and not event.is_repeat and self.f > 1:
            self._pause(context)
            return {"RUNNING_MODAL"}
        if event.type != "TIMER":
            return {"RUNNING_MODAL"}
        wm = context.window_manager
        done = self._step()
        settling["frame"] = self.f - 1
        wm.progress_update(self.f)
        el = time.time() - self.t0
        left = el / max(self.f - 1, 1) * (self.frames - self.f + 1)
        context.workspace.status_text_set(
            f"Settling curtain: frame {self.f - 1}/{self.frames}, ~{left:.0f} s left (Esc to stop)")
        if done:
            self._end(context)
            self._finish(context)
            return {"FINISHED"}
        return {"RUNNING_MODAL"}

    @staticmethod
    def _redraw(context):
        """The panel swaps its buttons for a hint while the settle runs."""
        for area in context.screen.areas:
            area.tag_redraw()

    def _end(self, context):
        settling["on"] = False
        self._redraw(context)
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        wm.progress_end()
        context.workspace.status_text_set(None)


classes = (CURTAIN_OT_add, CURTAIN_OT_rebuild, CURTAIN_OT_reset_type, CURTAIN_OT_settle)
