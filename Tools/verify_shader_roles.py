"""Whose copy is this? A character wearing one shader must not be answered for by another's.

    blender --background --factory-startup --python Tools/verify_shader_roles.py -- [<model.pmx>]

Both shipped libraries carry a group called `Eye Controls` and another called `Decal Controls` - they are the same two
roles, promoted onto the same two interfaces - so a group **name** cannot say whose copy a material is. Asked for
Looper's panel on a character shaded with Spork, the name alone matched: her eye and decal roles resolved from Spork's
groups, Looper's six stated rows were then reported as naming sockets no group offers, and the panel drew 7 rows for a
shader she does not wear. Nothing raised, and the warnings it printed pointed at the manifest rather than at the
question being wrong.

`ShaderManifest.belongs_to` is the answer, from the tag `Shading` writes on every copy; its three cases run without a
scene in `Tools/verify_setting_derivation.py --selftest`. This gate asks it where it matters: a scene shaded with one
shader and then asked about the other, and a file whose copies carry no tag at all.
"""
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators."
DEFAULT_MODEL = os.path.join(HERE, "..", "HeadlessExports", "1001_00.pmx")
SHADERS = ("umashader-0.2.6", "spork-1.0")
failures = []


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + str(detail)) if detail else ""), flush=True)
    if not ok:
        failures.append(label)
    return ok


def shade_for(control, shaders, model, shader_id):
    """Import the model, shade it with `shader_id`, and hand back the character's copies."""
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mmd_tools")
    bpy.ops.preferences.addon_enable(module="bl_ext.user_default.uma_addon")
    bpy.context.scene.uma_scene.shader = shader_id
    bpy.ops.mmd_tools.import_model(filepath=model, scale=0.08, types={'MESH', 'ARMATURE'},
                                   clean_model=False, remove_doubles=False)
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
    target = next((obj for obj in meshes if obj.parent is not None), meshes[0])
    bpy.ops.object.select_all(action='DESELECT')
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    result = bpy.ops.uma.apply_shader()
    root = control.root_object(target)
    return result, root, control.character_materials_at(root, bpy.context)


def against_a_scene(control, shaders, model):
    import bpy

    say("")
    say("=" * 100)
    say("a character shaded with %s, asked for each shader in turn" % SHADERS[1])
    result, root, copies = shade_for(control, shaders, model, SHADERS[1])
    check("%s shaded her" % SHADERS[1], result == {'FINISHED'}, result)
    tagged = sorted({material.get(shaders.SOURCE_PROPERTY) for material in copies})
    check("every copy says which shader it was made from", tagged == [SHADERS[1]], tagged)

    control._TABLES.clear()
    hers, _problems = shaders.load(SHADERS[1])
    control.use_table(bpy.context, manifest=hers, materials=copies)
    check("her own shader's panel derives", (control.TABLE_MODE, len(control.SETTINGS)) == ("derived", 12),
          control.describe())
    check("...and reports nothing", not control.TABLE_PROBLEMS, control.TABLE_PROBLEMS)

    other, _problems = shaders.load(SHADERS[0])
    control._TABLES.clear()
    control.use_table(bpy.context, manifest=other, materials=copies)
    roles = control.roles_for(copies, other)
    check("the other shader takes no role from her copies", not roles, "%s" % ([(role, n) for role, n, _f in roles],))
    check("...so its table is the manifest's own, not a derivation of her materials",
          control.TABLE_MODE == "stated", control.describe())
    check("...and it is not reported as a fault", not control.TABLE_PROBLEMS, control.TABLE_PROBLEMS)

    # the premise: the two libraries really do share the group names, which is why the tag has to decide
    control._TABLES.clear()
    control.use_table(bpy.context, manifest=hers, materials=copies)
    shared = sorted({node.node_tree.name for material in copies for node in (material.node_tree.nodes if material.node_tree else [])
                     if node.type == 'GROUP' and node.node_tree is not None and "Controls" in node.node_tree.name})
    check("the two libraries' control groups share their names, so a name cannot decide", bool(shared), shared)

    say("")
    say("an untagged copy is what a file saved before the tag holds")
    untagged = 0
    for material in copies:
        if material.get(shaders.SOURCE_PROPERTY):
            del material[shaders.SOURCE_PROPERTY]
            untagged += 1
    check("the tag was removed from every copy", untagged == len(copies), "%d of %d" % (untagged, len(copies)))
    control._TABLES.clear()
    control.use_table(bpy.context, manifest=hers, materials=copies)
    check("her own panel derives from copies that carry no tag at all",
          (control.TABLE_MODE, len(control.SETTINGS)) == ("derived", 12), control.describe())
    check("...and still reports nothing", not control.TABLE_PROBLEMS, control.TABLE_PROBLEMS)


def main():
    import bpy
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    model = next((item for item in argv if item.lower().endswith(".pmx")), DEFAULT_MODEL)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mmd_tools")
    bpy.ops.preferences.addon_enable(module="bl_ext.user_default.uma_addon")
    shaders = importlib.import_module(ROOT + "ShaderManifest")
    control = importlib.import_module(ROOT + "UmaShaderControl")
    if not os.path.exists(model):
        say("no model at %s" % model)
        return 2
    against_a_scene(control, shaders, model)
    say("")
    say("=" * 100)
    if failures:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(failures), len(failures)))
        for label in failures:
            say("  - %s" % label)
        return 1
    say("RESULT: PASS - a copy answers only for the shader it was made from")
    return 0


if __name__ == "__main__":
    sys.exit(main())
