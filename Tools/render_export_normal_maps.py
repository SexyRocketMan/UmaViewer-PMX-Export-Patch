"""Render an exported model's two normal sets as pictures, from one fixed camera (runs inside Blender).

    blender --background --factory-startup --python Tools/render_export_normal_maps.py -- <model.pmx> <out dir>

The question this answers is the one a number cannot: *what does the outline normal set look like next to the
normals the surface actually shades with, and how far apart are they?* Three pictures per model, plus a montage:

  * `nmap_geometry.png` - the mesh's own normals, encoded `(n * 0.5 + 0.5)` into RGB, flat and unlit;
  * `nmap_exported.png` - the exported outline set, same encoding, same camera, same framing;
  * `angle.png`         - blue where the two agree, green around 45 degrees, red at 90 and beyond;
  * `comparison.png`    - the three side by side, geometry / exported / angle.

The set is read from `UV4` (`x`, `y`) and `_UV4` (`x` holds `z`), which is where the exporter writes it, and put
back into the mesh's frame with the mapping measured on a real round trip, `(x, y, z) -> (-x, -z, y)`. That
mapping is the whole reason this picture can be trusted: with it the set sits **7.4 degrees** median off the
surface normals; the wrong candidates are 56, 97 and 173 degrees off, which a picture shows at a glance.

A model exported without `--outline-normals` has no `UV4`, and this says so and stops rather than rendering a set
that is not there.
"""
import math
import os
import sys

import bpy
import numpy as np

RESOLUTION = 640
MAPPING = "(-x, -z, y)"


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("give a model and an output directory: -- <model.pmx> <out dir>")
    return argv[0], argv[1]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.0, 0.0, 0.0, 1.0)
    scene.world = world
    return scene


def import_model(path):
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, log_level='ERROR')
    return max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda item: len(item.data.polygons))


def exported_set(mesh_obj):
    """The outline normal set as a unit vector per vertex, in the mesh's frame, or None."""
    mesh = mesh_obj.data
    xy = mesh.uv_layers.get("UV4")
    if xy is None:
        return None
    zw = mesh.uv_layers.get("_UV4")
    per_vertex = np.zeros((len(mesh.vertices), 3), dtype=np.float64)
    seen = np.zeros(len(mesh.vertices), dtype=bool)
    for index, loop in enumerate(mesh.loops):
        vertex = loop.vertex_index
        if seen[vertex]:
            continue
        x, y = xy.data[index].uv
        z = zw.data[index].uv[0] if zw is not None and index < len(zw.data) else 0.0
        per_vertex[vertex] = (-x, -z, y)                                  # MMD axes -> the mesh's own
        seen[vertex] = True
    length = np.linalg.norm(per_vertex, axis=1)
    good = length > 1e-6
    per_vertex[good] /= length[good][:, None]
    return per_vertex, float(good.mean())


def camera(mesh_obj):
    from mathutils import Vector
    corners = np.array([tuple(mesh_obj.matrix_world @ Vector(corner)) for corner in mesh_obj.bound_box])
    low, high = corners.min(axis=0), corners.max(axis=0)
    centre = (low + high) / 2.0
    size = float(np.max(high - low))
    bpy.ops.object.camera_add(location=(centre[0], centre[1] - size * 2.4, centre[2] + size * 0.06),
                              rotation=(math.radians(88.0), 0.0, 0.0))
    camera_object = bpy.context.object
    camera_object.data.type = 'ORTHO'
    camera_object.data.ortho_scale = size * 1.1
    bpy.context.scene.camera = camera_object


def colour_attribute(mesh_obj, name, colours):
    """A POINT colour attribute on a copy of the mesh, so nothing about the imported model is touched."""
    colours = np.asarray(colours, dtype=np.float64)
    if colours.shape[1] == 3:                       # FLOAT_COLOR wants RGBA, whatever the render needs is RGB
        colours = np.concatenate([colours, np.ones((len(colours), 1))], axis=1)
    copy = mesh_obj.copy()
    copy.data = mesh_obj.data.copy()
    copy.hide_render = False                       # the caller hides the original, and a copy inherits that
    bpy.context.scene.collection.objects.link(copy)
    attribute = copy.data.color_attributes.new(name, 'FLOAT_COLOR', 'POINT')
    attribute.data.foreach_set("color", colours.astype(np.float32).ravel())
    copy.data.color_attributes.active_color = attribute
    material = bpy.data.materials.new(name + "_mat")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = name
    tree.links.new(colour.outputs["Color"], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    copy.data.materials.clear()
    copy.data.materials.append(material)
    return copy


def render(path):
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("RENDER %s" % path)


def load(path):
    image = bpy.data.images.load(path, check_existing=False)
    width, height = image.size
    pixels = np.array(image.pixels[:], dtype=np.float32).reshape(height, width, 4)
    bpy.data.images.remove(image)
    return pixels


def save_montage(paths, out):
    """The three renders side by side. Rendered pixels are bottom-up, which is also how they are written back."""
    strips = [load(path) for path in paths]
    height = max(strip.shape[0] for strip in strips)
    total = sum(strip.shape[1] for strip in strips) + 8 * (len(strips) - 1)
    canvas = np.zeros((height, total, 4), dtype=np.float32)
    canvas[:, :, 3] = 1.0
    x = 0
    for strip in strips:
        canvas[:strip.shape[0], x:x + strip.shape[1], :] = strip
        x += strip.shape[1] + 8
    image = bpy.data.images.new("comparison", width=total, height=height, alpha=True)
    image.pixels = canvas.ravel().tolist()
    image.filepath_raw = out
    image.file_format = 'PNG'
    image.save()
    print("RENDER %s" % out)


def main():
    model, directory = arguments()
    os.makedirs(directory, exist_ok=True)
    reset()
    mesh_obj = import_model(model)
    mesh = mesh_obj.data
    found = exported_set(mesh_obj)
    if found is None:
        print("STOP %s carries no UV4 - export it with -umaOutlineNormals / --outline-normals first"
              % os.path.basename(model))
        return 2
    exported, coverage = found
    normals = np.array([tuple(vertex.normal) for vertex in mesh.vertices], dtype=np.float64)
    length = np.linalg.norm(normals, axis=1)
    normals = normals / np.where(length[:, None] == 0, 1.0, length[:, None])
    cosine = np.clip((normals * exported).sum(axis=1), -1.0, 1.0)
    angle = np.degrees(np.arccos(cosine))
    median = float(np.median(angle))
    print("PAIR vertices %d, usable set %.1f%%, median angle %.1f degrees, %.1f%% within 18, %.1f%% beyond 45"
          % (len(normals), 100.0 * coverage, median,
             100.0 * float((angle <= 18.0).mean()), 100.0 * float((angle > 45.0).mean())))
    histogram = np.histogram(angle, bins=(0, 5, 10, 18, 30, 45, 60, 90, 181))
    print("HISTOGRAM %s" % ", ".join("%d-%d: %d" % (histogram[1][index], histogram[1][index + 1], count)
                                     for index, count in enumerate(histogram[0])))

    camera(mesh_obj)
    base = os.path.splitext(os.path.basename(model))[0]
    ramps = {
        "nmap_geometry": (normals * 0.5 + 0.5).tolist(),
        "nmap_exported": (exported * 0.5 + 0.5).tolist(),
    }
    ramp = np.clip(angle / 90.0, 0.0, 1.0)
    ramps["angle"] = np.stack([ramp, (1.0 - np.abs(ramp - 0.5) * 2.0) * 0.85, 1.0 - ramp], axis=1).tolist()

    mesh_obj.hide_render = True
    rendered = []
    for label, colours in ramps.items():
        copy = colour_attribute(mesh_obj, label, np.array(colours, dtype=np.float64))
        path = os.path.join(directory, "%s_%s.png" % (base, label))
        render(path)
        rendered.append(path)
        bpy.data.objects.remove(copy, do_unlink=True)
    save_montage(rendered, os.path.join(directory, "%s_comparison.png" % base))
    return 0


if __name__ == "__main__":
    sys.exit(main())
