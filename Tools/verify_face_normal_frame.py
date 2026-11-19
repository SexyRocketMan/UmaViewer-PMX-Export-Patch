"""Does the face's shading stay attached to its surface when the character is posed?

    blender --background --factory-startup --python Tools/verify_face_normal_frame.py -- <out.txt> [<file.pmx>]

The defect this guards (2.35.38 and earlier): the normal transfer sat at the very top of the face's stack, above
`mmd_armature`, while the static donor is bone-parented to `Head`. The transfer runs in world space and writes custom
normals in whatever frame the destination is in when it runs, so the head's rotation landed on them twice - once from
the donor's follow, once from the armature. Nothing at rest could see it: at rest the two rotations are identity. Any
posed bone made the face's shading lag its geometry, and at 180 degrees the lag reads as an inverted face (lit from
where it used to face), which a user reports as "the shading is inverted when I turn the character" and "it goes away
when I switch the normal transfer off".

What is checked, on a real `Shading` run:

1. **the order is built, not patched by hand** - the transfer sits below the armature modifier and above the outline
   shell (`FaceNormals.transfer_index`), and the donor is still bone-parented to `Head`;
2. **the shading normals turn with the geometry.** The character is turned 180 degrees on its root bone, about world
   Z, and two medians are compared: how far each polygon's geometric normal turned, and how far each corner's shading
   normal turned. They must agree. `0.05 deg` and `0.56 deg` were measured for the good pairing; the bad one measures
   `16.9 deg` at 90 degrees and `97.0 deg` at 180;
3. **the same at 90 degrees**, because an error that only shows at a half turn would still be shipped;
4. **the measurement can fail**: with the transfer forced back to the top of the stack, the same numbers must go bad.
   A gate that cannot fail is not a gate;
5. **a re-run changes nothing** - the order is idempotent, so pressing Shading twice does not shuffle the stack.
"""
import math
import sys

import bpy
from mathutils import Matrix

ADDON = "bl_ext.user_default.uma_addon"
MMD = "bl_ext.blender_org.mmd_tools"

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
out = argv[0] if argv else r"C:\tmp\face_normal_frame.txt"
pmx = argv[1] if len(argv) > 1 else r"C:\Users\user\Documents\umaviewer_exports\morphs\1001_nostream.pmx"

#: The pose that shows the defect. Beyond this the linear-blend matrix of a blended-weight face starts to collapse,
#: so the half turn is the informative one and 90 degrees is the safe one.
TURNS = (90.0, 180.0)
#: Degrees of disagreement between the geometry and the shading that counts as a failure. The good pairing measures
#: 0.56 at a half turn and the bad one 97.0, so this is not a close call.
TOLERANCE = 5.0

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


def read(obj):
    """(shading normals, geometric normals) of an evaluated mesh, both world space."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    matrix = evaluated.matrix_world
    normal_matrix = matrix.to_3x3().inverted().transposed()
    shading = [(normal_matrix @ item.vector).normalized() for item in mesh.corner_normals]
    geometric = [((normal_matrix @ polygon.normal).normalized()) for polygon in mesh.polygons]
    evaluated.to_mesh_clear()
    return shading, geometric


def median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else float("nan")


def root_bone(armature):
    """The bone a user turns the character with: the rig's own root, `Position` on an mmd_tools rig."""
    for name in ("Position", "全ての親", "master", "Root"):
        if name in armature.pose.bones:
            return name
    roots = [bone.name for bone in armature.data.bones if bone.parent is None]
    return roots[0] if roots else None


def turn(armature, bone_name, degrees):
    """Turn the character about world Z on `bone_name`, so a 180 is a 180 whatever the bone's own axes are."""
    bone = armature.pose.bones[bone_name]
    rest = armature.data.bones[bone_name].matrix_local.copy()
    if abs(degrees) < 1e-9:
        bone.matrix = rest
    else:
        rotation = Matrix.Rotation(math.radians(degrees), 4, 'Z')
        bone.matrix = armature.matrix_world.inverted() @ rotation @ armature.matrix_world @ rest
    armature.update_tag()
    bpy.context.view_layer.update()


def turn_measurements(face, armature, bone_name):
    """{degrees: (geometry turned, shading normals turned)} over the whole set of turns."""
    turn(armature, bone_name, 0.0)
    rest_shading, rest_geo = read(face)
    results = {}
    for degrees in TURNS:
        turn(armature, bone_name, degrees)
        posed_shading, posed_geo = read(face)
        geo = median([math.degrees(rest_geo[i].angle(posed_geo[i]))
                      for i in range(min(len(rest_geo), len(posed_geo)))])
        shade = median([math.degrees(rest_shading[i].angle(posed_shading[i]))
                        for i in range(min(len(rest_shading), len(posed_shading)))])
        results[degrees] = (geo, shade)
    turn(armature, bone_name, 0.0)
    return results


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module=MMD)
bpy.ops.preferences.addon_enable(module=ADDON)

from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators import FaceNormals  # noqa: E402

context = bpy.context
bpy.ops.mmd_tools.import_model(filepath=pmx)
mesh = max([obj for obj in context.scene.objects if obj.type == 'MESH'],
           key=lambda item: len(item.data.vertices))
for obj in context.view_layer.objects:
    obj.select_set(False)
mesh.select_set(True)
context.view_layer.objects.active = mesh

say("=" * 108)
say("1. a real Shading run builds the pairing")
say("=" * 108)
say("  add-on: %s | tag %s" % (ADDON, FaceNormals.TAG))
# shading and the outline shell are two operators since 2.39 (`uma.apply_outlines`), and this gate reads the face's
# *modifier stack order*, which the shell is part of - so it asks for both halves explicitly
say("  shading + outlines: %s" % (bpy.ops.uma.apply_shading_with_outlines(),))

donor = next((obj for obj in bpy.data.objects if obj.get(FaceNormals.COPY_MARKER)), None)
if donor is None:
    bail("the shading run made no static face copy")
face = bpy.data.objects.get(donor.get("uma_face_normals_for"))
if face is None:
    bail("the donor's face %r is not in the scene" % donor.get("uma_face_normals_for"))
armature = face.find_armature()
if armature is None:
    bail("the face has no armature")
bone_name = root_bone(armature)
if bone_name is None:
    bail("the rig has no root bone to turn")

transfer = next((modifier for modifier in face.modifiers if modifier.type == 'DATA_TRANSFER'), None)
if transfer is None:
    bail("no data transfer on %r" % face.name)
stack = [modifier.type for modifier in face.modifiers]
index = face.modifiers.find(transfer.name)
armature_indices = [i for i, modifier in enumerate(face.modifiers) if modifier.type == 'ARMATURE']
outline_index = next((i for i, modifier in enumerate(face.modifiers) if modifier.name == FaceNormals.OUTLINE_MODIFIER_NAME), None)

say("  face %s | donor %s | armature %s | root bone %r" % (face.name, donor.name, armature.name, bone_name))
say("  stack: %s   (transfer at %d)" % (", ".join(stack), index))
say()
check("the donor is bone-parented to the head",
      donor.parent_type == 'BONE' and donor.parent_bone == "Head",
      "%r on %r" % (donor.parent_type, donor.parent_bone))
check("the transfer is below the armature modifier",
      bool(armature_indices) and index > max(armature_indices),
      "transfer %d, armature %s" % (index, armature_indices))
check("the transfer is above the outline shell",
      outline_index is None or index < outline_index,
      "transfer %d, outline %s" % (index, outline_index))
check("the transfer pairs corner for corner",
      transfer.loop_mapping == 'TOPOLOGY' and transfer.use_loop_data,
      "mapping %s, loop data %s" % (transfer.loop_mapping, transfer.use_loop_data))
check("its source is the donor", transfer.object is donor,
      transfer.object.name if transfer.object is not None else "NONE")

say()
say("=" * 108)
say("2. the shading normals turn with the geometry, on the root bone %r" % bone_name)
say("=" * 108)
good = turn_measurements(face, armature, bone_name)
for degrees in TURNS:
    geo, shade = good[degrees]
    check("at %.0f degrees the shading turns with the geometry" % degrees,
          abs(geo - shade) <= TOLERANCE,
          "geometry %.2f deg, shading %.2f deg, gap %.2f (tolerance %.1f)" % (geo, shade, abs(geo - shade), TOLERANCE))

say()
say("=" * 108)
say("3. a re-run changes nothing (the fix must be idempotent)")
say("=" * 108)
before = ([modifier.type for modifier in face.modifiers], face.modifiers.find(transfer.name))
FaceNormals.apply_face_normals(context)
transfer = next((modifier for modifier in face.modifiers if modifier.type == 'DATA_TRANSFER'), None)
after = ([modifier.type for modifier in face.modifiers], face.modifiers.find(transfer.name))
copies = [obj for obj in bpy.data.objects if obj.get(FaceNormals.COPY_MARKER)]
check("the stack is unchanged by a second run", before == after, "%s -> %s" % (before, after))
check("still exactly one donor", len(copies) == 1, "%d" % len(copies))

say()
say("=" * 108)
say("3b. and it repairs a file an older build wrote (the transfer on top)")
say("=" * 108)
transfer.object = None
face.modifiers.move(face.modifiers.find(transfer.name), 0)
transfer.object = donor
bpy.context.view_layer.update()
say("  stack forced back to the old order: %s" % ", ".join(modifier.type for modifier in face.modifiers))
FaceNormals.apply_face_normals(context)
transfer = next((modifier for modifier in face.modifiers if modifier.type == 'DATA_TRANSFER'), None)
armature_indices = [i for i, modifier in enumerate(face.modifiers) if modifier.type == 'ARMATURE']
outline_index = next((i for i, modifier in enumerate(face.modifiers)
                      if modifier.name == FaceNormals.OUTLINE_MODIFIER_NAME), None)
check("a re-run migrates the old stack",
      transfer is not None and bool(armature_indices)
      and face.modifiers.find(transfer.name) > max(armature_indices),
      ", ".join(modifier.type for modifier in face.modifiers))
# and the position it migrates to is the whole rule, not half of it: below the armature AND above the shell
check("it migrates to above the outline shell as well",
      outline_index is None or (transfer is not None and face.modifiers.find(transfer.name) < outline_index),
      "transfer %s, outline %s"
      % (face.modifiers.find(transfer.name) if transfer is not None else None, outline_index))
repaired = turn_measurements(face, armature, bone_name)
for degrees in TURNS:
    geo, shade = repaired[degrees]
    check("and the shading turns with the geometry again at %.0f degrees" % degrees,
          abs(geo - shade) <= TOLERANCE,
          "geometry %.2f deg, shading %.2f deg, gap %.2f" % (geo, shade, abs(geo - shade)))

say()
say("=" * 108)
say("4. the gate can fail: the transfer forced back to the top of the stack")
say("=" * 108)
transfer.object = None
face.modifiers.move(face.modifiers.find(transfer.name), 0)
transfer.object = donor
bpy.context.view_layer.update()
say("  stack now: %s" % ", ".join(modifier.type for modifier in face.modifiers))
bad = turn_measurements(face, armature, bone_name)
for degrees in TURNS:
    geo, shade = bad[degrees]
    say("  at %.0f degrees: geometry %.2f deg, shading %.2f deg, gap %.2f"
        % (degrees, geo, shade, abs(geo - shade)))
check("with the transfer on top the measurement goes bad",
      any(abs(bad[degrees][0] - bad[degrees][1]) > TOLERANCE for degrees in TURNS),
      "; ".join("%.0f deg gap %.2f" % (degrees, abs(bad[degrees][0] - bad[degrees][1])) for degrees in TURNS))

say()
say("RESULT: %s" % ("all checks passed" if not failures else "FAILED - " + "; ".join(failures)))
with open(out, "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
print("wrote %s" % out)
if failures:
    raise SystemExit(1)
