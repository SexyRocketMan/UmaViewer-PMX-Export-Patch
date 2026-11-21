"""Which identity axis makes a second Shading run merge materials the first run left alone.

    blender --background --factory-startup --python Tools/probe_share_idempotency.py -- <model.pmx>

`share_identical_materials` runs last in a Shading pass, and a second pass over the same character still merges a few
more materials (measured on Curren Chan 1038/26: 29 -> 26). That is a defect in the ordering or in the identity, and
either way the answer is in *which component* of `material_identity` changed between the runs - so this censuses the
slot list before and after a re-shade and prints, for every material the re-run merged away, the component that
differs from its survivor's.

Component order is `material_identity`'s own: `nodes, links, render method, backface cull, show_transparent_back,
Alpha, shell prefix, role, cutout tokens, edge weight, drivers`.
"""
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MODEL = next((value for value in argv if not value.startswith("--")), None)
NAMES = ("nodes", "links", "render method", "backface cull", "show transparent back", "Alpha in name",
         "shell prefix", "role", "cutout tokens", "edge weight", "drivers")


def load_shading():
    import addon_utils
    import importlib
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon")
    return importlib.import_module(
        "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")


def reset():
    import addon_utils
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon")


def snapshot(module, data):
    """`{material name: identity}` for the slots of one mesh data block."""
    return {material.name: module.material_identity(material)
            for material in data.materials if material is not None}


def explain(left, right):
    """The components where two identities differ, named."""
    if len(left) != len(right):
        return "different shapes (%d against %d)" % (len(left), len(right))
    differing = [NAMES[index] if index < len(NAMES) else "component %d" % index
                 for index, (one, other) in enumerate(zip(left, right)) if one != other]
    return ", ".join(differing) if differing else "none - they are identical by this identity"


def main():
    if not MODEL:
        print("no model given: pass a .pmx after `--`")
        return 2
    module = load_shading()
    reset()
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(MODEL), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    if getattr(bpy.context.scene, "uma_scene", None) is not None:
        bpy.context.scene.uma_scene.share_identical_materials = True
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body

    print("FIRST %r" % (bpy.ops.uma.apply_shading_with_outlines(),))
    before = snapshot(module, body.data)
    print("BEFORE %d material(s) on %d slot(s)" % (len(before), len(body.data.materials)))

    print("SECOND %r" % (bpy.ops.uma.apply_shading_with_outlines(),))
    after = snapshot(module, body.data)
    print("AFTER  %d material(s) on %d slot(s)" % (len(after), len(body.data.materials)))

    vanished = [name for name in before if name not in after]
    print("MERGED AWAY %d: %s" % (len(vanished), ", ".join(vanished) or "none"))
    for name in vanished:
        left = before[name]
        # the survivor is whichever material in `after` the re-run decided this one equals
        survivor = next((other for other, key in after.items() if key == left), None)
        if survivor is not None:
            print("  %-46r equals %-46r" % (name, survivor))
            continue
        ranked = sorted(after.items(), key=lambda item: sum(1 for one, two in zip(item[1], left) if one != two))
        other, key = ranked[0][0], ranked[0][1]
        print("  %-46r most like %-46r differs in: %s" % (name, other, explain(left, key)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
