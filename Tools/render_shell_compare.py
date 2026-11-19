"""Show the shell itself, green, with the exported set off and on.

    blender --background --factory-startup --python Tools/render_shell_compare.py -- <pmx> <out dir>

At the shipping thickness the hull sits about a pixel outside a 1.65-unit model, so a normal render of the character
cannot show whether it expanded or slid - and "the two pictures look the same" is the least useful evidence there
is. So the shell's material is swapped for a flat green emission and the model's own surface is pushed out of the
way with `hide_render` on its other slots' faces... which Blender cannot do per slot, so the surface is instead made
almost transparent: what remains is the hull's **shape**, which is the thing under test.

Four renders: shipped offset (before) and the exported-set offset (after), each at the default Thickness and at
Thickness 4.0 - the second pair is there because the shipped group ignores `Thickness` entirely (measured: 0.35,
2.0 and 6.0 identical), which is itself the point.
"""
import math
import os
import sys

import addon_utils
import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PMX, OUT = argv[0], argv[1]
RESOLUTION = 900


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True)
    scene = bpy.context.scene
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.12, 0.12, 0.13, 1.0)
    scene.world = world
    return scene


def main():
    import importlib
    setup()
    bpy.ops.mmd_tools.import_model(filepath=PMX, scale=0.08, log_level='ERROR')
    mesh_obj = max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda item: len(item.data.polygons))
    bpy.ops.object.camera_add(location=(0.0, -2.60, 0.95), rotation=(math.radians(90.0), 0.0, 0.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 1.55
    bpy.context.scene.camera = camera
    for candidate in bpy.data.objects:
        candidate.select_set(candidate is mesh_obj)
    bpy.context.view_layer.objects.active = mesh_obj
    print("SHADING %s" % (bpy.ops.uma.apply_shading_with_outlines(),))

    shading = importlib.import_module(
        "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    modifier = mesh_obj.modifiers["Uma Outlines"]
    copy = modifier.node_group
    base = os.path.splitext(os.path.basename(PMX))[0]
    os.makedirs(OUT, exist_ok=True)

    # the shell's slot wears a flat green instead of the library's dark outline material, and every other slot is
    # made see-through so the hull's silhouette is the only thing drawn
    shell_index = None
    for index, slot in enumerate(mesh_obj.material_slots):
        if slot.material is not None and "Outline" in slot.material.name:
            shell_index = index
    if shell_index is None:
        print("STOP no outline material slot on this model")
        return 2
    green = bpy.data.materials.new("shell debug green")
    green.use_nodes = True
    tree = green.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (0.05, 0.85, 0.12, 1.0)
    emission.inputs["Strength"].default_value = 1.4
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    clear = bpy.data.materials.new("shell debug clear")
    clear.use_nodes = True
    clear.blend_method = 'BLEND'
    clear_tree = clear.node_tree
    clear_tree.nodes.clear()
    clear_output = clear_tree.nodes.new("ShaderNodeOutputMaterial")
    transparent = clear_tree.nodes.new("ShaderNodeBsdfTransparent")
    clear_tree.links.new(transparent.outputs[0], clear_output.inputs["Surface"])

    original = [slot.material for slot in mesh_obj.material_slots]
    for index, material in enumerate(original):
        mesh_obj.material_slots[index].material = green if index == shell_index else clear

    thickness_input = next(item for item in copy.interface.items_tree
                           if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Thickness")
    for thickness in (0.35, 4.0):
        modifier.properties.inputs[thickness_input.identifier]["value"] = thickness
        for state in (False, True):
            shading.switch_on(modifier, copy, shading.OUTLINE_SWITCH, state)
            bpy.context.view_layer.update()
            path = os.path.join(OUT, "%s_shell_thickness%g_%s.png"
                                % (base, thickness, "after" if state else "before"))
            bpy.context.scene.render.filepath = path
            bpy.ops.render.render(write_still=True)
            print("RENDER %s" % path)
    for index, material in enumerate(original):
        mesh_obj.material_slots[index].material = material
    return 0


if __name__ == "__main__":
    sys.exit(main())
