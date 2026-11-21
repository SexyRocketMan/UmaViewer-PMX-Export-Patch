"""Where a shaded character's materials come from, counted by kind.

    blender --background --factory-startup --python Tools/probe_material_count.py -- <model.pmx> [--keep]

Imports a pmx, prints what the import alone made, runs `Shading + Outlines`, and prints what is there afterwards -
materials, the object's slot list, node groups, images - grouped so the answer to "why are there so many" is a
category with a number rather than a shrug.

Reported as the user sees it: the outliner's material list is `bpy.data.materials`, while the dropdown they actually
pick from when they edit a face is the object's slot list, and those two are not the same length.
"""
import os
import re
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL = argv[0]


def census(label, mesh):
    materials = list(bpy.data.materials)
    print("--- %s" % label)
    print("MATERIALS %d in the file, %d on the mesh's slots, %d node group(s), %d image(s)"
          % (len(materials), len(mesh.material_slots), len(bpy.data.node_groups), len(bpy.data.images)))
    groups = {}
    for material in materials:
        name = material.name
        if " [" in name and name.rstrip("]").rsplit(" [", 1)[1].split(" ")[0] in (
                "tex", "umat", "Uma") or " [" in name:
            key = "a bracketed copy (%s)" % name[name.rindex(" [") + 2:name.rindex("]")].split(" ")[0]
        else:
            key = "a slot material"
        groups.setdefault(key, []).append(name)
    for key in sorted(groups, key=lambda item: -len(groups[item])):
        names = groups[key]
        print("  %-46s %3d  %s" % (key, len(names), ", ".join(names[:4]) + (" …" if len(names) > 4 else "")))
    print("  SLOTS %s" % ", ".join((slot.material.name if slot.material else "-")
                                   for slot in mesh.material_slots))
    print("  NODE GROUPS %d: %s" % (len(bpy.data.node_groups),
                                    ", ".join(sorted(group.name for group in bpy.data.node_groups))[:300]))
    for material in bpy.data.materials:
        if material.name.startswith("Uma Outline Material"):
            print("  OUTLINE %-46r blend=%s render=%s backface_cull=%s slots=%d"
                  % (material.name,
                     getattr(material, "surface_render_method", getattr(material, "blend_method", "?")),
                     getattr(material, "surface_render_method", "?"), material.use_backface_culling,
                     len(material.node_tree.nodes) if material.node_tree else 0))


def main():
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(MODEL), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    census("after the pmx import", body)
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    print("SHADING %r" % (bpy.ops.uma.apply_shading_with_outlines(),))
    census("after Shading + Outlines", body)
    # the same question about the surfaces only: is one material shared by several slots?
    shared = {}
    for slot in body.material_slots:
        if slot.material is not None:
            shared[slot.material.name] = shared.get(slot.material.name, 0) + 1
    print("SHARED %d material(s) sit in more than one slot: %s"
          % (sum(1 for count in shared.values() if count > 1),
             ", ".join("%s x%d" % (name, count) for name, count in shared.items() if count > 1) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
