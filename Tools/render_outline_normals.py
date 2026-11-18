"""Render the two normal sets of a character mesh, so the difference can be looked at (runs inside Blender).

    blender --background --factory-startup --python Tools/render_outline_normals.py -- <directory of .npz files>

`Tools/inspect_outline_normals.py --render <dir>` writes those `.npz` files and then calls this. Each mesh gets, from
one fixed camera:

  * `<mesh>_shading.png`        - the surface lit with the game's own normals
  * `<mesh>_outline.png`        - the same surface lit with the outline normal set (the `tangent` channel)
  * `<mesh>_angle.png`          - blue where the two agree, red where they diverge, by angle
  * `<mesh>_shell_shading.png`  - an inverted-hull outline pushed along the shading normals
  * `<mesh>_shell_outline.png`  - the same shell pushed along the outline normal set

The shells are cull-front and un-biased, which is what makes the pair comparable: the game adds a `(1, -1)` depth
offset on top, and this does not. Read them as a qualitative comparison - "does the authored set hug the surface
better" - not as a match of the game's line.
"""
import glob
import math
import os
import sys

import bpy
import numpy as np

RESOLUTION = 640


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv:
        raise SystemExit("give a directory of .npz files: --python Tools/render_outline_normals.py -- <dir>")
    return argv[0]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1.0)
    scene.world = world

    light = bpy.data.lights.new("sun", 'SUN')
    light.energy = 4.0
    sun = bpy.data.objects.new("sun", light)
    scene.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(55.0), 0.0, math.radians(35.0))
    return scene


def build(positions, triangles, normals, name):
    """A mesh wearing `normals` as its custom split normals, so the shading follows exactly that set."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(positions.tolist(), [], triangles.tolist())
    mesh.validate()
    mesh.update()
    if normals is not None:
        mesh.normals_split_custom_set_from_vertices([tuple(vector) for vector in normals])
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def lit(name, colour=(0.78, 0.76, 0.74, 1.0)):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    diffuse = tree.nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.inputs["Color"].default_value = colour
    tree.links.new(diffuse.outputs[0], output.inputs["Surface"])
    return material


def outline(name):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.use_backface_culling = True                 # the game's Outline pass is cull=1 (front)
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (0.02, 0.02, 0.03, 1.0)
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    return material


def camera(positions, scene):
    low, high = positions.min(axis=0), positions.max(axis=0)
    centre = (low + high) / 2.0
    size = float(np.max(high - low))
    bpy.ops.object.camera_add(location=(centre[0], centre[1] - size * 2.2, centre[2] + size * 0.12),
                              rotation=(math.radians(87.0), 0.0, 0.0))
    camera_object = bpy.context.object
    camera_object.data.type = 'ORTHO'
    camera_object.data.ortho_scale = size * 1.15
    scene.camera = camera_object


def render(directory, label):
    path = os.path.join(directory, "%s.png" % label)
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    if os.path.exists(path):
        bpy.data.images.remove(bpy.data.images.load(path, check_existing=False))
    print("RENDER %s" % path)


def angle_map(positions, triangles, angle, name):
    """Blue where the sets agree, yellow at 45 degrees, red at 90 and beyond."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(positions.tolist(), [], triangles.tolist())
    mesh.validate()
    ramp = np.clip(angle / 90.0, 0.0, 1.0)
    colours = np.stack([ramp, (1.0 - np.abs(ramp - 0.5) * 2.0) * 0.85, 1.0 - ramp, np.ones_like(ramp)], axis=1)
    attribute = mesh.color_attributes.new("angle", 'FLOAT_COLOR', 'POINT')
    attribute.data.foreach_set("color", colours.astype(np.float32).ravel())
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    material = bpy.data.materials.new(name + "_mat")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "angle"
    tree.links.new(colour.outputs["Color"], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    obj.data.materials.append(material)
    return obj


def shell(positions, triangles, normals, thickness, name):
    """The game's outline geometry: the same mesh, flipped, pushed along `normals`."""
    pushed = positions + normals * thickness
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(pushed.tolist(), [], triangles[:, ::-1].tolist())      # reversed winding = inverted faces
    mesh.validate()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(outline(name + "_mat"))
    return obj


def main():
    directory = arguments()
    files = sorted(glob.glob(os.path.join(directory, "*.npz")))
    if not files:
        raise SystemExit("no .npz files in %s - run inspect_outline_normals.py --export first" % directory)
    for path in files:
        data = np.load(path)
        base = os.path.splitext(os.path.basename(path))[0]
        positions, triangles = data["positions"], data["triangles"].astype(np.int64)
        shading, outline_normals, angle = data["shading"], data["outline"], data["angle"]
        if len(triangles) < 10:
            print("SKIP %s (too few triangles to look at)" % base)
            continue
        extent = float(np.max(positions.max(axis=0) - positions.min(axis=0)))
        thickness = extent * 0.012

        scene = reset()
        camera(positions, scene)
        surface = build(positions, triangles, shading, "shading")
        surface.data.materials.append(lit("lit"))
        render(directory, "%s_shading" % base)

        surface.hide_render = True
        other = build(positions, triangles, outline_normals, "outline")
        other.data.materials.append(lit("lit2"))
        render(directory, "%s_outline" % base)

        other.hide_render = True
        angle_map(positions, triangles, angle, base + "_angle")
        render(directory, "%s_angle" % base)

        for label, normals in (("shell_shading", shading), ("shell_outline", outline_normals)):
            scene = reset()
            camera(positions, scene)
            body = build(positions, triangles, shading, "surface")
            body.data.materials.append(lit("lit3"))
            shell(positions, triangles, normals, thickness, label)
            render(directory, "%s_%s" % (base, label))
    return 0


if __name__ == "__main__":
    sys.exit(main())
