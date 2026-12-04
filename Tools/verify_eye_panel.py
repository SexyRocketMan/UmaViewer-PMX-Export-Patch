"""Does the panel *draw* the selected uma's own rows? A recording layout, so no UI is needed.

    blender --background --factory-startup --python Tools/verify_eye_panel.py -- <out.txt> [<file.pmx>]

`draw_shading_control` is the panel's whole body; it reaches into `layout` with `row`, `box`, `label`, `prop`,
`operator`, `menu`. Recording those calls is enough to prove what the panel offers - and that nothing in the drawing
path assumed every row has an `input`, which is the specific way an earlier change could break the panel.

The values belong to the character, so the panel has one state and not two: with a uma selected it draws **her** rows,
read and written on her root empty; with nothing selected it draws a hint and no values at all. The checks are that
nothing of the old model survives - no `global` / `follows` wording, no padlock, no `uma.shader_override`, no row on
the sun - and that the two copy buttons are drawn, since they are the only way values move between characters.
"""
import sys

import bpy

ADDON = "bl_ext.user_default.uma_addon"

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
out = argv[0]
pmx = argv[1] if len(argv) > 1 else r"C:\Users\user\Documents\umaviewer_exports\morphs\1001_nostream.pmx"

lines = []
failures = []


def say(text=""):
    lines.append(text)


def check(label, ok, detail=""):
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        failures.append(label)
    return ok


class Recording:
    """Stands in for `bpy.types.UILayout`: every call is recorded and returns another recorder.

    Blender's layout methods return either a sub-layout (`row()`, `box()`, `column()`) or None (`label()`, `prop()`),
    so returning `self` everywhere is what a chained call expects. `prop` keeps the datablock it drew, because which
    object a row writes is the whole question this gate asks.
    """

    def __init__(self, log, depth=0):
        self.log = log
        self.depth = depth

    def _record(self, kind, text=None, **_kwargs):
        self.log.append((kind, text, self.depth))
        return Recording(self.log, self.depth + 1)

    def row(self, **_kwargs):
        return self._record("row")

    def box(self):
        return self._record("box")

    def column(self, **_kwargs):
        return self._record("column")

    def label(self, text="", **_kwargs):
        return self._record("label", text)

    def prop(self, owner, name="", **kwargs):
        self.log.append(("prop_owner", owner, kwargs.get("text") or name))
        return self._record("prop", kwargs.get("text") or name)

    def operator(self, idname, **kwargs):
        self.log.append(("operator_id", idname, kwargs.get("text")))
        return self._record("operator", kwargs.get("text"))

    def menu(self, _idname, text="", **_kwargs):
        return self._record("menu", text)

    def separator(self, **_kwargs):
        return self._record("separator")

    def split(self, **_kwargs):
        return self._record("split")


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mmd_tools")
bpy.ops.preferences.addon_enable(module=ADDON)

from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators import (  # noqa: E402
    ShaderManifest, UmaShaderControl as Control)

context = bpy.context

bpy.ops.mmd_tools.import_model(filepath=pmx)
mesh = max([obj for obj in context.scene.objects if obj.type == 'MESH'], key=lambda item: len(item.data.vertices))
for obj in context.view_layer.objects:
    obj.select_set(False)
mesh.select_set(True)
context.view_layer.objects.active = mesh
bpy.ops.uma.apply_shader()
Control.hook(context)
character = Control.root_object(mesh)
host = Control.shader_host(context, ShaderManifest.active(context)[0])

say("=" * 100)

# ---- with nothing selected there are no values to show: one hint, and no row for anybody
for obj in context.view_layer.objects:
    obj.select_set(False)
context.view_layer.objects.active = None
log = []
Control.draw_shading_control(Recording(log), context)
props = [text for kind, text, _depth in log if kind == "prop"]
labels = [str(text) for kind, text, _depth in log if kind == "label" and text]
say("no selection: %d call(s), %d value row(s)" % (len(log), len(props)))
check("draws no value row at all", not props, "%d row(s): %s" % (len(props), props[:4]))
check("asks for a uma to select instead", any("select a uma" in text.lower() for text in labels),
      "%s" % [text for text in labels if "select" in text.lower()][:2])
check("the shader chooser is still drawn", any(kind == "menu" for kind, _t, _d in log))

# ---- with her selected: her own rows, on her own root empty
for obj in context.view_layer.objects:
    obj.select_set(obj is mesh)
context.view_layer.objects.active = mesh
log = []
Control.draw_shading_control(Recording(log), context)
props = [text for kind, text, _depth in log if kind == "prop"]
owners = [owner for kind, owner, _text in log if kind == "prop_owner"]
labels = [str(text) for kind, text, _depth in log if kind == "label" and text]
operators = [idname for kind, idname, _text in log if kind == "operator_id"]
say()
say("her selection: %d call(s), %d value row(s), %d operator(s)" % (len(log), len(props), len(operators)))
say("  mentions: %s" % [text for text in labels if "shading for" in text.lower()][:2])

for want in ("Eye Cry", "Eye Tremble Rate", "Eye Tremble Amount", "Eye Color Hi0", "Eye Color Hi1"):
    check("draws %r" % want, want in props)
check("also draws the old rows", "Diffuse Intensity" in props and "Emission Intensity" in props)
check("every row is drawn on the character's own values group",
      props and all(getattr(owner, "id_data", None) is character for owner in owners),
      "%d of %d on %s" % (sum(1 for owner in owners if getattr(owner, "id_data", None) is character), len(owners),
                          character.name))
check("every setting has a row", len(props) == len(Control.SETTINGS),
      "%d row(s) for %d setting(s)" % (len(props), len(Control.SETTINGS)))
check("names her and her shader", any("shading for" in text.lower() for text in labels), "%s" % labels[:4])
check("no empty label was drawn", "" not in [text for kind, text, _d in log if kind in ("prop", "label")])

# ---- and nothing of the old model is left in it
words = [text.lower() for text in labels]
check("no row says 'global' or 'follows'", not [text for text in words if "global" in text or "follows" in text],
      "%s" % [text for text in words if "global" in text or "follows" in text][:3])
check("the override tickbox is gone", not hasattr(Control, "ShaderControlOverrideAll")
      and "uma.shader_override_all" not in operators, "%s" % [o for o in operators if "override" in o])
check("the per-row padlock is gone", "uma.shader_override" not in operators)
check("no row is drawn on the sun", host is None or not [owner for owner in owners if owner is host])
check("both copy buttons are drawn", "uma.shader_copy_to_all" in operators
      and "uma.shader_copy_to_selected" in operators, "%s" % operators)

# ---- a row that is not the shader's default draws a reset, and only those rows do
Control.write_value(character, next(key for key in Control.KEYS if key.endswith("eye_cry")), 1.0)
log = []
Control.draw_shading_control(Recording(log), context)
resets = sum(1 for kind, idname, _text in log if kind == "operator_id" and idname == "uma.shader_reset_row")
manifest = ShaderManifest.active(context)[0]
Control.use_table(context, manifest=manifest)
expected = 0
for setting in Control.SETTINGS:
    value = Control.read_value(character, setting["key"], setting)
    if Control._differs(value, setting["default"], setting):
        expected += 1
say()
say("her rows with one value set: %d reset(s) drawn, %d row(s) off the default" % (resets, expected))
check("a reset is drawn for each row that is not the shader's default", resets == expected,
      "%d drawn, %d expected" % (resets, expected))
check("...and there is at least one such row, so the check is not vacuous", expected > 0, "%d" % expected)

# ---- a row left holding the inherit sentinel is given a value rather than drawn as -1
# No driver falls back to the global any more, so a leftover -1 reaches the socket as -1. The panel repairs it.
probe = next(key for key in Control.KEYS if Control.SETTING_BY_KEY[key]["kind"] == "number")
Control.write_value(character, probe, Control.INHERIT)
log = []
Control.draw_shading_control(Recording(log), context)
setting = Control.SETTING_BY_KEY[probe]
repaired = Control.read_value(character, probe, setting)
say()
say("a row left at the sentinel: %s reads %r after a draw" % (probe, repaired))
check("a row left at the inherit sentinel is given a real value, not drawn as -1",
      repaired is not None and not Control.is_inheriting(repaired, setting), repr(repaired))

say()
say("RESULT: %s" % ("all checks passed" if not failures else "FAILED - " + "; ".join(failures)))
with open(out, "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
print("wrote %s" % out)
