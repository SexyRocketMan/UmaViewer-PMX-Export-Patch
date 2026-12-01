"""Build the worked example a user copies: `ExampleShaders.blend` and `operators/shaders/example-1.0.json`.

    blender --background --factory-startup --python Tools/build_example_shader.py -- [--addon <repo>] [--write]

The smallest shader that is a real one under the manifest schema: **one image into an Emission**, so a material wears
the model's `_diff` map and nothing else. It exists to be read - the point is the shape of the manifest and the five
things a shader file has to name, not the look.

What it builds in the `.blend` beside the manifest:

| datablock | why the manifest needs it |
|---|---|
| `Example Image` (node group) | the group `group_hints` names: one `Image Texture` into an `Emission`, into the output |
| `Example Shader` (material) | the `materials` role `default`, and it sits in a slot on the carrier |
| `Uma Decal`, `Uma Brows` | the interface's own roles, copied here so a manifest that inherits them resolves locally |
| `Icosphere of Materials Collection` | the `collection` the append step reads, with the carrier sphere in it |

The manifest states only what this shader does differently from `uma-shader.interface.json`: its own blend, its
materials, one texture recipe and one part rule. `supports` is `["big"]` - a shader for minis would say so, and absent
means big, which is what keeps a manifest that forgets the field from enabling minis.

Run with `--write` to save both. Idempotent: it rewrites the group, the material and the manifest from scratch.
"""
import argparse
import json
import os
import sys

import bpy

#: The manifest's id, which is also the file name (`<id>.json`) and what a scene stores.
SHADER_ID = "example-1.0"
LIBRARY = "ExampleShaders.blend"
COLLECTION = "Icosphere of Materials Collection"
GROUP = "Example Image"
MATERIAL = "Example Shader"
CARRIER = "Example Carrier"


def say(*parts):
    print("[example]", *parts, flush=True)


def build_group():
    """One image into an emission: the whole shader."""
    old = bpy.data.node_groups.get(GROUP)
    if old is not None:
        bpy.data.node_groups.remove(old)
    group = bpy.data.node_groups.new(GROUP, 'ShaderNodeTree')
    group.interface.new_socket("Diffuse", in_out='INPUT', socket_type='NodeSocketColor')
    group.interface.new_socket("Strength", in_out='INPUT', socket_type='NodeSocketFloat')
    group.interface.new_socket("Shader", in_out='OUTPUT', socket_type='NodeSocketShader')
    nodes, links = group.nodes, group.links
    inputs = nodes.new('NodeGroupInput')
    inputs.location = (-420.0, 0.0)
    emission = nodes.new('ShaderNodeEmission')
    emission.location = (100.0, 0.0)
    output = nodes.new('NodeGroupOutput')
    output.location = (320.0, 0.0)
    links.new(inputs.outputs["Diffuse"], emission.inputs["Color"])
    links.new(inputs.outputs["Strength"], emission.inputs["Strength"])
    links.new(emission.outputs["Emission"], output.inputs["Shader"])
    interface = group.interface
    for item in interface.items_tree:
        if item.item_type != 'SOCKET':
            continue
        if item.name == "Strength":
            item.default_value = 1.0
        elif item.name == "Diffuse":
            item.default_value = (0.8, 0.8, 0.8, 1.0)
    return group


def build_material(group):
    """The master material: the image node **in the material**, feeding the group.

    The map has to sit here rather than inside the group, because that is where the shading run binds it: a recipe
    names a node of the *material* (`bind_texture`), so a shader whose group carried its own image node would shade
    and bind nothing - silently, which is how it went the first time this example was built.
    """
    material = bpy.data.materials.get(MATERIAL)
    if material is None:
        material = bpy.data.materials.new(MATERIAL)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    image = tree.nodes.new('ShaderNodeTexImage')
    image.name = "Diffuse Map"
    image.label = "the model's _diff map, bound by the manifest"
    image.location = (-360.0, 0.0)
    shader = tree.nodes.new('ShaderNodeGroup')
    shader.node_tree = group
    shader.location = (0.0, 0.0)
    output = tree.nodes.new('ShaderNodeOutputMaterial')
    output.location = (280.0, 0.0)
    tree.links.new(image.outputs["Color"], shader.inputs["Diffuse"])
    tree.links.new(shader.outputs["Shader"], output.inputs["Surface"])
    return material


def build_carrier(material):
    collection = bpy.data.collections.get(COLLECTION)
    if collection is None:
        collection = bpy.data.collections.new(COLLECTION)
        bpy.context.scene.collection.children.link(collection)
    carrier = bpy.data.objects.get(CARRIER)
    if carrier is None:
        mesh = bpy.data.meshes.new(CARRIER)
        carrier = bpy.data.objects.new(CARRIER, mesh)
        collection.objects.link(carrier)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0, location=(0.0, 0.0, 0.0))
        sphere = bpy.context.active_object
        carrier.data = sphere.data
        bpy.data.objects.remove(sphere, do_unlink=True)
    carrier.data.materials.clear()
    carrier.data.materials.append(material)
    for name in ("Uma Decal", "Uma Brows"):
        existing = bpy.data.materials.get(name)
        if existing is None:
            filler = bpy.data.materials.new(name)
            filler.use_nodes = True
            carrier.data.materials.append(filler)
    return carrier


MANIFEST = {
    "extends": "uma-shader.interface",
    "id": SHADER_ID,
    "name": "Example (one image)",
    "supports": ["big"],
    "blend": LIBRARY,
    "key_prefix": "example_",
    "group_hints": [GROUP],
    "materials": {"default": MATERIAL, "eye": MATERIAL},
    # No rows of its own, and none of the interface's either: a one-image shader has no `Cry Switch` to drive, and
    # seven controls that address nodes it has not got would be seven dead rows in its panel.
    "settings": None,
    "parts": [
        {"id": "bdy", "match": ["bdy", "body"]},
        {"id": "hair", "match": ["hair"]},
        {"id": "face", "match": ["face"]},
        {"id": "tail", "match": ["tail"]},
        {"id": "eye", "match": ["eye"], "material": "eye"},
    ],
    "textures": {
        "default": [
            {"node": "Diffuse Map", "source": True, "colorspace": "sRGB"},
        ],
        "eye": [
            {"node": "Diffuse Map", "source": True, "colorspace": "sRGB"},
        ],
    },
}


def render(manifest):
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--addon", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                        "..", "uma_addon_agemasen"))
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    shaders = os.path.join(options.addon, "uma_addon", "addons", "uma_addon", "operators", "shaders")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    group = build_group()
    material = build_material(group)
    build_carrier(material)
    say("built %r (%d node(s)), %r, and the carrier in %r" % (group.name, len(group.nodes), material.name, COLLECTION))

    manifest = dict(MANIFEST)
    say("manifest: %d key(s), %d part rule(s), %d recipe(s)" % (len(manifest), len(manifest["parts"]),
                                                               len(manifest["textures"])))
    if not options.write:
        say("nothing written: pass --write")
        return 0
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(shaders, LIBRARY))
    with open(os.path.join(shaders, SHADER_ID + ".json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render(manifest))
    say("written: %s and %s.json beside it" % (LIBRARY, SHADER_ID))
    return 0


if __name__ == "__main__":
    sys.exit(main())
