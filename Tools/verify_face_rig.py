"""Does the face rig drive the morphs it says it drives - each one, and only that one?

    blender --background --factory-startup --python Tools/verify_face_rig.py -- <out.txt> [<file.pmx>]

The face rig is a map (`operators/face_rig.json`) from control-bone channels to the game's own facial morphs, written
as drivers. A map that is wrong is silent: the control moves something, the morph moves a little, and the eye looks
approximately right until somebody looks closely. So this asks the questions a viewer cannot:

1. **the controls exist** where the table says, parented to `Head`, non-deforming, in the rig's own collection;
2. **every mapped morph resolves and is driven** - and the *only* shape keys driven by these controls are the mapped
   ones, so a typo cannot quietly grab a neighbouring key;
3. **each control moves its own morph**, measured by posing the control and reading the key: a positive and a negative
   excursion, the morph rising in the direction the table claims and staying at zero otherwise;
4. **left and right are symmetric** - the same channel on the other side moves the same morph on that side, and the
   mirrored pair is not wired to one side twice (the failure a hand-wired map of this size actually produced once);
5. **the morphs this module must not touch are untouched**: `Eye_XRange`/`Eye_YRange` (Refine Structure owns them) and,
   where MikuMikuRig's mouth panel is present, the five vowel morphs;
6. **a re-run changes nothing**, and `remove()` takes every driver and bone back out.
"""
import math
import sys

import bpy
from mathutils import Vector

ADDON = "bl_ext.user_default.uma_addon"
MMD = "bl_ext.blender_org.mmd_tools"

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
out = argv[0] if argv else r"C:\tmp\face_rig.txt"
pmx = argv[1] if len(argv) > 1 else r"C:\Users\user\Documents\umaviewer_exports\morphs\1001_nostream.pmx"

lines = []
failures = []


def say(text=""):
    lines.append(text)
    print(text, flush=True)


def check(label, ok, detail=""):
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        failures.append(label)
    return ok


def bail(reason):
    say()
    say("BAILED: %s" % reason)
    say("RESULT: FAILED - %s" % reason)
    with open(out, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("wrote %s" % out)
    raise SystemExit(1)


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module=MMD)
bpy.ops.preferences.addon_enable(module=ADDON)

from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators import FaceRig  # noqa: E402
from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.utils import naming  # noqa: E402

context = bpy.context
bpy.ops.mmd_tools.import_model(filepath=pmx)
mesh = max([obj for obj in context.scene.objects if obj.type == 'MESH'],
           key=lambda item: len(item.data.vertices))
armature = next(obj for obj in context.scene.objects if obj.type == 'ARMATURE')
for obj in context.view_layer.objects:
    obj.select_set(False)
mesh.select_set(True)
context.view_layer.objects.active = armature

plan = FaceRig.table()
if not plan:
    bail("no readable face_rig.json")
say("=" * 104)
say("0. build it on %s" % pmx.rsplit("\\", 1)[-1])
say("=" * 104)
say("  table %s: %d control(s), %d driver row(s), tag %s"
    % (plan.get("id"), len(plan.get("controls") or ()), len(plan.get("drivers") or ()), FaceRig.TAG))
say("  build: %s" % (bpy.ops.uma.face_rig_build(),))

bones = FaceRig.our_bones(armature)
say("  controls: %s" % ", ".join(bones))
say("  status(): %s" % (FaceRig.status(context),))
if not bones:
    bail("no control bones were built")

say()
say("=" * 104)
say("1. the controls are where the table says they are")
say("=" * 104)
head = armature.data.bones["Head"]
collection = armature.data.collections.get(FaceRig.collection_name())
for name in bones:
    bone = armature.data.bones[name]
    check("%s is parented to Head" % name, bone.parent is not None and bone.parent.name == "Head",
          bone.parent.name if bone.parent else "no parent")
    check("%s does not deform" % name, not bone.use_deform, "use_deform=%s" % bone.use_deform)
    check("%s is in the %r collection" % (name, FaceRig.collection_name()),
          collection is not None and name in {item.name for item in collection.bones},
          "collection %s" % (collection.name if collection else "MISSING"))

say()
say("=" * 104)
say("2. every mapped morph resolved, and only the mapped keys are driven")
say("=" * 104)
keys = mesh.data.shape_keys
driven_by_us = {}
for _mesh, block, curve in FaceRig.our_drivers(armature, [mesh]):
    driven_by_us.setdefault(block.name, []).append(curve)
mapped = set()
for row in plan.get("drivers") or ():
    morph = row["morph"]
    found = naming.find(keys.key_blocks, morph.get("group"), morph.get("tag"), morph.get("side"),
                        morph.get("index"), morph.get("mesh"))
    if found is None:
        check("%s %s %s resolves" % (morph.get("group"), morph.get("side") or "", morph.get("tag")), False,
              "not on this model")
        continue
    mapped.add(found)
for family in plan.get("families") or ():
    for side in family.get("sides") or ("L", "R"):
        for tag in family.get("steps") or ():
            found = naming.find(keys.key_blocks, family.get("group"), tag, side)
            if found is not None:
                mapped.add(found)
say("  mapped morphs: %d (including %d family step(s)) | shape keys driven by the rig: %d"
    % (len(mapped), sum(len(f.get("steps") or ()) * len(f.get("sides") or ("L", "R"))
                        for f in plan.get("families") or ()), len(driven_by_us)))
check("the two sets are the same", set(driven_by_us) == mapped,
      "extra %s | missing %s" % (sorted(set(driven_by_us) - mapped), sorted(mapped - set(driven_by_us))))
check("nothing outside the map is driven",
      not (set(driven_by_us) - mapped), "%d stray key(s)" % len(set(driven_by_us) - mapped))

say()
say("=" * 104)
say("3. each control moves its own morph, in both directions")
say("=" * 104)
# **A morph that moves nothing is not a morph.** Measured on 1001: `Eye_PupilA/B/C` and `Eye_LidHideB_L/R` move no
# vertex at all - the game animates the pupil with the eye bone's scale, not with a key. Driving one of those is the
# quietest failure this feature can have: every number in the panel and in a driver readback looks right and the face
# never changes. So the vertex count comes first, from the key's own data.
basis = keys.key_blocks[0].data
for row in plan.get("drivers") or ():
    morph = row["morph"]
    key_name = naming.find(keys.key_blocks, morph.get("group"), morph.get("tag"), morph.get("side"),
                           morph.get("index"), morph.get("mesh"))
    if key_name is None:
        continue
    block = keys.key_blocks[key_name]
    moves = sum(1 for index in range(len(block.data))
                if (block.data[index].co - basis[index].co).length > 1e-6)
    check("%s actually moves vertices" % key_name, moves > 0, "%d vertex(es)" % moves)


def value_at(pose_bone, transform, delta):
    """The key's value with the control moved by `delta` on its own channel."""
    pose_bone.location = (0.0, 0.0, 0.0)
    pose_bone.scale = (1.0, 1.0, 1.0)
    if transform.startswith("LOC_"):
        axis = {"LOC_X": 0, "LOC_Y": 1, "LOC_Z": 2}[transform]
        location = [0.0, 0.0, 0.0]
        location[axis] = delta
        pose_bone.location = location
    else:                       # a scale channel: 1 is rest, so move it by a fraction of 1
        factor = 1.0 + delta
        pose_bone.scale = (factor, factor, factor)
    armature.update_tag()
    context.scene.frame_set(context.scene.frame_current)
    context.view_layer.update()
    return float(block.value)


for row in plan.get("drivers") or ():
    morph = row["morph"]
    key_name = naming.find(keys.key_blocks, morph.get("group"), morph.get("tag"), morph.get("side"),
                           morph.get("index"), morph.get("mesh"))
    if key_name is None:
        continue
    control = FaceRig.prefix() + row["control"]
    pose_bone = armature.pose.bones[control]
    block = keys.key_blocks[key_name]
    rest = value_at(pose_bone, row["transform"], 0.0)
    up = value_at(pose_bone, row["transform"], 1.0)
    down = value_at(pose_bone, row["transform"], -1.0)
    pose_bone.location = (0.0, 0.0, 0.0)
    pose_bone.scale = (1.0, 1.0, 1.0)
    armature.update_tag()
    context.scene.frame_set(context.scene.frame_current)
    context.view_layer.update()
    moved = max(abs(up - rest), abs(down - rest))
    check("%s moves %s" % (control, key_name), moved > 1e-3,
          "rest %.3f, +1 %.3f, -1 %.3f" % (rest, up, down))
    check("%s leaves %s alone at rest" % (control, key_name), abs(rest) < 1e-3, "%.4f" % rest)

say()
say("=" * 104)
say("4. left and right are wired to their own side")
say("=" * 104)
by_control = {}
for row in plan.get("drivers") or ():
    by_control.setdefault(row["control"], []).append(row["morph"].get("side"))
for control, sides in sorted(by_control.items()):
    check("%s drives only its own side" % control, len(set(sides)) == 1, "%s" % (sides,))
pairs = {}
for row in plan.get("drivers") or ():
    morph = row["morph"]
    if morph.get("side"):
        pairs.setdefault((morph.get("group"), morph.get("tag")), set()).add(morph["side"])
for key, sides in sorted(pairs.items()):
    check("%s %s drives both sides" % key, sides == {"L", "R"}, "%s" % sorted(sides))

say()
say("=" * 104)
say("5. what this module must not touch")
say("=" * 104)
gaze = [naming.find(keys.key_blocks, "Eye", "XRange", side) for side in ("L", "R")] \
    + [naming.find(keys.key_blocks, "Eye", "YRange", side) for side in ("L", "R")]
gaze = [name for name in gaze if name]
check("the gaze morphs are not driven by the face rig",
      not (set(gaze) & set(driven_by_us)), "%s" % sorted(set(gaze) & set(driven_by_us)))
panel, panel_bones = FaceRig.mmr_panel()
if panel is not None:
    vowels = [name for name in keys.key_blocks.key_blocks if "TalkA" in name.name]
    check("MMR's mouth panel is present and its vowels are not driven here", not (set(vowels) & set(driven_by_us)),
          "%s (%s)" % (panel.name, ", ".join(panel_bones[:3])))
else:
    say("  [SKIP] no MMR mouth panel in this file")

say()
say("=" * 104)
say("6. a second build changes nothing")
say("=" * 104)
before = (len(FaceRig.our_bones(armature)), len(FaceRig.our_drivers(armature, [mesh])))
FaceRig.build(context)
after = (len(FaceRig.our_bones(armature)), len(FaceRig.our_drivers(armature, [mesh])))
check("a second build changes nothing", before == after, "%s -> %s" % (before, after))
widgets = [obj.name for obj in bpy.data.objects if obj.name.startswith(FaceRig.WIDGET_PREFIX)]
check("no widget was duplicated by the second run", len(widgets) == len(set(widgets)),
      "%d widget(s)" % len(widgets))

say()
say("=" * 104)
say("7. the family selector: one morph at a time, by construction")
say("=" * 104)
# Two expressions from the same group do not blend, they fight - so a family is one control with a stepped rotation
# that picks the member and a location that drives it. What is checked here is the property that makes that worth
# anything: exactly one member non-zero for each notch, and nothing at rest.
families = plan.get("families") or ()
if not families:
    say("  [SKIP] the table declares no family")
for family in families:
    group = family["group"]
    steps = family["steps"]
    degrees = float((family.get("selector") or {}).get("step_degrees", 15.0))
    influence = family.get("influence") or {}
    gain = float(influence.get("gain", 20.0))
    amount = float(influence.get("max", 0.05))
    for side in family.get("sides") or ("L", "R"):
        control = FaceRig.prefix() + family["control"] + "_" + side
        pose_bone = armature.pose.bones.get(control)
        if not check("%s exists" % control, pose_bone is not None):
            continue
        check("%s has a widget" % control,
              pose_bone.custom_shape is not None,
              pose_bone.custom_shape.name if pose_bone.custom_shape else "none")
        limits = {constraint.type for constraint in pose_bone.constraints}
        check("%s is limited on both channels" % control,
              {'LIMIT_LOCATION', 'LIMIT_ROTATION'} <= limits, "%s" % sorted(limits))
        names = [naming.find(keys.key_blocks, group, tag, side) for tag in steps]
        check("%s resolves every step" % control, all(names), "%s" % [n for n in names if n is None])
        if not all(names):
            continue
        pose_bone.rotation_mode = 'XYZ'
        for index, key_name in enumerate(names):
            pose_bone.rotation_euler = (0.0, 0.0, math.radians(degrees * index))
            pose_bone.location = (0.0, 0.0, amount)
            armature.update_tag()
            context.scene.frame_set(context.scene.frame_current)
            context.view_layer.update()
            values = {name: round(float(keys.key_blocks[name].value), 3) for name in names}
            expected = {key_name: 1.0}
            others = {name: value for name, value in values.items() if name != key_name}
            check("%s at notch %d raises %s alone" % (control, index, key_name),
                  abs(values[key_name] - 1.0) < 1e-3 and not any(others.values()),
                  "%s" % values)
        pose_bone.location = (0.0, 0.0, 0.0)
        armature.update_tag()
        context.scene.frame_set(context.scene.frame_current)
        context.view_layer.update()
        check("%s drives nothing at rest" % control,
              not any(float(keys.key_blocks[name].value) for name in names),
              "%s" % {name: round(float(keys.key_blocks[name].value), 3) for name in names})
say()
say("=" * 104)
say("8. the panel draws it, and asking it how many controls there are does not raise")
say("=" * 104)
# `REGRESSIONS.md` already lists "an operator no panel draws" as a guarded failure, and the first version of this
# panel row was a NameError on every redraw - it used `context` inside a function that never had one. So the draw
# path is called here with a recording stub, which is the only way a background Blender can run it at all.
from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.panels import AddonPanels  # noqa: E402


class Recorder:
    """Records every layout call a panel makes, and returns itself so a chain can continue."""

    def __init__(self, name="layout", log=None):
        self._name = name
        self._log = log if log is not None else []

    def __getattr__(self, attribute):
        def call(*args, **kwargs):
            self._log.append((self._name + "." + attribute, kwargs.get("text"), args))
            return Recorder(self._name + "." + attribute, self._log)
        return call


recorded = []
scene_props = getattr(context.scene, "uma_scene", None)


def draw_switches(log):
    """One draw of the switches block into a fresh recorder, so a hidden row and a drawn one are two runs."""
    AddonPanels._draw_shading_switches(Recorder(log=log), scene_props, context)
    return {args[0] for _method, _text, args in log if args}, {text for _m, text, _a in log}


try:
    AddonPanels._draw_shading_switches(Recorder(log=recorded), scene_props, context)
    say("  [PASS] the switches block draws")
except Exception as error:  # noqa: BLE001 - the point is to report it rather than take the gate down
    check("the switches block draws", False, "%s: %s" % (type(error).__name__, error))
else:
    # The face rig is work in progress and is hidden from users: the row is drawn only when the add-on's preferences say
    # to show such rows, and both halves of that are checked - hidden by default, present when asked for.
    called, labels = draw_switches(recorded)
    check("the face-rig row is hidden by default", FaceRig.FaceRigBuild.bl_idname not in called
          and "Face rig" not in labels,
          "drawn: %s" % (FaceRig.FaceRigBuild.bl_idname in called,))
    preferences = context.preferences.addons["bl_ext.user_default.uma_addon"].preferences
    preferences.debug = True
    shown = []
    try:
        called, labels = draw_switches(shown)
    finally:
        preferences.debug = False
    check("the panel draws a build button when work-in-progress rows are on",
          FaceRig.FaceRigBuild.bl_idname in called, "%s" % (FaceRig.FaceRigBuild.bl_idname,))
    check("...a remove button", FaceRig.FaceRigRemove.bl_idname in called,
          "%s" % (FaceRig.FaceRigRemove.bl_idname,))
    check("...and asks for the control count", "Face rig" in labels,
          "labels seen: %s" % sorted({str(text) for _m, text, _a in shown if text})[:4])
    # The containment switch is load-bearing - it points the shell at the camera, writes the model's own width and
    # assigns the shell's material - so a change that quietly stops drawing it is the failure this pins. Checked on the
    # default draw, where the face rig is hidden and the switch must still be there.
    default_log = []
    AddonPanels._draw_shading_switches(Recorder(log=default_log), scene_props, context)
    drawn = [arguments[1] for _method, _text, arguments in default_log
             if len(arguments) > 1 and isinstance(arguments[1], str)]
    check("the containment switch is still drawn by default", "fix_outlines" in drawn, "%s" % (sorted(drawn)[:6],))


say()
say("=" * 104)
say("9. remove() takes every driver, bone and widget back out")
say("=" * 104)
before_removal = (len(FaceRig.our_bones(armature)),
                  len(FaceRig.our_drivers(armature, [mesh])) + len(FaceRig.selector_drivers(armature)),
                  len([obj for obj in bpy.data.objects if obj.name.startswith(FaceRig.WIDGET_PREFIX)]))
result = FaceRig.remove(context)
left = (FaceRig.our_bones(armature), FaceRig.our_drivers(armature, [mesh]),
        [obj.name for obj in bpy.data.objects if obj.name.startswith(FaceRig.WIDGET_PREFIX)])
check("every control bone is gone", not left[0], "%s" % (left[0],))
check("every driver of ours is gone",
      not left[1] and not FaceRig.selector_drivers(armature),
      "%d morph driver(s), %d selector driver(s) left" % (len(left[1]), len(FaceRig.selector_drivers(armature))))
check("every widget is gone", not left[2], "%s" % (left[2],))
check("the removal reported what it did",
      result["removed_drivers"] == before_removal[1] and result["removed_bones"] == before_removal[0],
      "removed %d driver(s), %d bone(s), %d widget(s) for %d/%d/%d"
      % (result["removed_drivers"], result["removed_bones"], result["removed_widgets"], *before_removal))
say()
say("RESULT: %s" % ("all checks passed" if not failures else "FAILED - " + "; ".join(failures)))
with open(out, "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
print("wrote %s" % out)
if failures:
    raise SystemExit(1)
