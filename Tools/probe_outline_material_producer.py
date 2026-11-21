"""Which step appends each `Uma Outline Material`, counted per operator.

    blender --background --factory-startup --python Tools/probe_outline_material_producer.py -- <model.pmx>

`probe_material_count.py` answers "how many materials"; this answers "who made *this* one". A shaded character
holds three bare copies of the outline material and the handoff doc names the collection append as the producer -
that was a hypothesis read off the counts, and the counts cannot separate the two operators, because the combined
button runs both. So the census is taken three times: after the pmx import, after `uma.apply_shader` alone, and
after `uma.apply_outlines` alone.

Each copy is printed with the tag that decides whether the next run reuses it (`ShaderManifest.SOURCE_PROPERTY`,
which `ensure_material` keys on) and with the objects whose slots point at it, because "it is on the sphere" and
"it is on nothing" are the two answers that decide the fix: a copy nobody uses is a leak, a copy on the carrier is
the library's.
"""
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL = argv[0]

#: The tag `ensure_material` and `ensure_library` key their idempotency on. Read as a literal because the add-on
#: module is imported by Blender as `bl_ext.user_default.uma_addon`, not as anything importable from here.
TAG = "uma_shader_source"
PREFIX = "Uma Outline Material"


def owners(material):
    """The objects whose slots point at *material*, as `name[slot]`, so a copy on nothing is visible as such."""
    slots = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        for index, slot in enumerate(obj.material_slots):
            if slot.material is material:
                slots.append("%s[%d]" % (obj.name, index))
    return slots


def census(label):
    outline = [material for material in bpy.data.materials if material.name.startswith(PREFIX)]
    print("--- %s" % label)
    print("MATERIALS %d in the file, %d node group(s), %d image(s)"
          % (len(bpy.data.materials), len(bpy.data.node_groups), len(bpy.data.images)))
    print("OUTLINES %d named %r*" % (len(outline), PREFIX))
    for material in outline:
        slots = owners(material)
        print("  %-46r tag=%-18r users=%d fake=%s slots=%s"
              % (material.name, material.get(TAG), material.users, material.use_fake_user,
                 ", ".join(slots) if slots else "NONE - on no object"))
    return len(outline)


def main():
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(MODEL), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    counts = {"import": census("after the pmx import")}

    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    print("SHADER %r" % (bpy.ops.uma.apply_shader(),))
    counts["shader"] = census("after uma.apply_shader alone")

    print("OUTLINES %r" % (bpy.ops.uma.apply_outlines(),))
    counts["outlines"] = census("after uma.apply_outlines alone")

    print("SUMMARY outline materials: import %(import)d -> after shader %(shader)d -> after outlines "
          "%(outlines)d" % counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
