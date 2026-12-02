"""Render a pmx exactly as mmd_tools imports it, for the duplicate-submesh trim's picture measurement.

    blender --background --factory-startup --python Tools/probe_duplicate_body_render.py -- <pmx> <out dir> [--equalise]

The trim writes a surface once where a mesh carried it twice (`docs/BODY_MESH_DUPLICATION.md`). The geometry it removes
is a second copy of the same triangles, so nothing about the model's shape changes - what changes is the *Blender*
picture, because the importer gives each material copy its own render method and a blended surface drawn twice is more
opaque than the same surface drawn once. Measured on 1038/26: two copies of one slot arrive as `DITHERED` and
`BLENDED` respectively.

That is the explanation to test rather than assume, so this renders two pictures of the same file:

* `<stem>_as_imported.png` - the file as it stands;
* `<stem>_equalised.png` - the same file with every repeated material's render method set to its earlier copy's, i.e.
  what the model would look like if the importer had not differentiated them (`--equalise`).

Comparing the two isolates the promotion's share of the difference; comparing `as_imported` against another file's
`as_imported` is the headline change. `Tools/compare_duplicate_body_render.py` does both and prints the three numbers.

It also writes `<stem>_materials.txt`: one line per material slot with its polygon count and its render-method
properties, so the promotion is a reading rather than an inference. Camera, sun and resolution are fixed and copied
from `Tools/render_shell_compare.py`, so the two tools show the same picture.
"""
import os
import re
import sys

import addon_utils
import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
args = [item for item in argv if not item.startswith("--")]
OPTIONS = {item for item in argv if item.startswith("--")}
PMX, OUT = os.path.abspath(args[0]), os.path.abspath(args[1])
RESOLUTION = 512

#: Blender's rename of a second material slot with the same name: `mtl_bdy1001_00` -> `mtl_bdy1001_00.001`.
SUFFIX = re.compile(r"\.\d{3}$")


def base_name(name):
    """A material's name with Blender's own `.NNN` suffix taken off, which is the name the pmx wrote."""
    return SUFFIX.sub("", name)


def setup():
    """An empty scene with the camera, sun, world and engine every render here shares."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
    scene = bpy.context.scene
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    # a still is one frame, so the sample count is what decides how a dithered surface resolves: fixing it is what
    # makes two runs of the same file comparable at all
    for holder in (getattr(scene, "eevee", None), getattr(scene, "render", None)):
        if holder is not None and hasattr(holder, "taa_render_samples"):
            holder.taa_render_samples = 16
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.12, 0.12, 0.13, 1.0)
    scene.world = world

    bpy.ops.object.camera_add(location=(0.0, -2.60, 0.95), rotation=(1.5707963267948966, 0.0, 0.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 1.55
    scene.camera = camera

    bpy.ops.object.light_add(type='SUN', location=(0.6, -1.8, 2.2), rotation=(0.55, 0.15, 0.35))
    bpy.context.object.data.energy = 3.0
    return scene


def render_method(material):
    """The properties that decide how a surface is composited, as a dict, for the material table and `--equalise`."""
    found = {}
    for attribute in ("surface_render_method", "blend_method", "shadow_method", "use_transparency_overlap",
                      "use_backface_culling", "show_transparent_back"):
        if hasattr(material, attribute):
            found[attribute] = getattr(material, attribute)
    return found


def apply_method(material, method):
    """Give a material another's render method."""
    for attribute, value in method.items():
        if hasattr(material, attribute):
            try:
                setattr(material, attribute, value)
            except (TypeError, ValueError):
                print("SKIP %s = %r refused on %s" % (attribute, value, material.name))


def equalise_materials(mesh_obj):
    """Point every repeated material's render method at its earlier copy's, and report what that changed."""
    seen, changed = {}, []
    for slot in mesh_obj.material_slots:
        material = slot.material
        if material is None:
            continue
        base = base_name(material.name)
        if base not in seen:
            seen[base] = material
            continue
        earlier = render_method(seen[base])
        if render_method(material) == earlier:
            continue
        changed.append("%s %s -> %s" % (material.name, render_method(material), earlier))
        apply_method(material, earlier)
    return changed


def main():
    if not os.path.isfile(PMX):
        print("STOP no such file: %s" % PMX)
        return 2
    setup()
    bpy.ops.mmd_tools.import_model(filepath=PMX, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')

    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    if not meshes:
        print("STOP the import produced no mesh")
        return 2
    os.makedirs(OUT, exist_ok=True)
    stem = os.path.splitext(os.path.basename(PMX))[0]

    lines = []
    for obj in sorted(meshes, key=lambda item: -len(item.data.polygons)):
        for index, slot in enumerate(obj.material_slots):
            material = slot.material
            if material is None:
                lines.append("%s[%d] <no material>" % (obj.name, index))
                continue
            polygons = sum(1 for polygon in obj.data.polygons if polygon.material_index == index)
            method = render_method(material)
            lines.append("%s[%d] %s polygons=%d %s" % (obj.name, index, material.name, polygons,
                                                       " ".join("%s=%s" % item for item in sorted(method.items()))))
    table = os.path.join(OUT, "%s_materials.txt" % stem)
    with open(table, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    for line in lines:
        print("MATERIAL %s" % line)

    scene = bpy.context.scene
    picture = os.path.join(OUT, "%s_as_imported.png" % stem)
    scene.render.filepath = picture
    bpy.ops.render.render(write_still=True)
    print("RENDER %s" % picture)

    if "--equalise" in OPTIONS:
        body = max(meshes, key=lambda item: len(item.data.polygons))
        changed = equalise_materials(body)
        for line in changed:
            print("EQUALISED %s" % line)
        equalised = os.path.join(OUT, "%s_equalised.png" % stem)
        scene.render.filepath = equalised
        bpy.ops.render.render(write_still=True)
        print("RENDER %s" % equalised)
    return 0


if __name__ == "__main__":
    sys.exit(main())
