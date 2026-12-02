"""Build the worked example a user copies: `ExampleShader.blend` and `operators/shaders/example-1.0.json`.

    blender --background --factory-startup --python Tools/build_example_shader.py -- [--addon <repo>] [--write]

A shader of your own is **a `.blend` and a manifest beside it**, in the folder the add-on reads - that is what this
file demonstrates, end to end and with nothing else in it. The look is deliberately the least interesting one there
is: the model's diffuse map into a Principled BSDF, and nothing else wired.

What it builds in the `.blend` beside the manifest:

| datablock | why the manifest needs it |
|---|---|
| `Example Shader` (node group) | the group `group_hints` names: `Diffuse` into a Principled, the other four inputs unused |
| `Example Shader` (material) | the `materials` role `default`, and the five **map nodes** a recipe can address |
| `Uma Decal`, `Uma Brows`, `Uma Outline Material`, `Uma Eyes` | the interface's other roles, present here so a manifest naming them resolves inside this library |
| `Icosphere of Materials Collection` | the `collection` the append step reads, with the carrier sphere in it |

Two rules the file has to obey, both learned by breaking them:

* **the map nodes live in the material, not inside the group.** A recipe addresses a node of the *material*
  (`bind_texture`), so a group carrying its own image node shades and binds nothing - silently.
* **the five names are the convention** (`Diffuse Map`, `Ctrl Map`, `Shaded Map`, `Base Map`, `Emi Map`). Only the
  first is wired here; the rest exist so the recipes' node names are the usual ones and a user can see where a second
  map would go.

The manifest states only what this shader does differently from `uma-shader.interface.json`. `supports` is
`["big", "mini"]`: the one map this group reads is the diffuse, which is the map **both** classes carry - a mini's
export is `_diff` and nothing else, while the shipped shaders are built around `_base`/`_shad_c`/`_ctrl`/`_emi`, which
no mini has. That is the whole reason a diffuse-only shader can be dual and they cannot, and it is the lesson the example
exists to pass on. (Absent means `["big"]`, so a manifest that forgets the field still cannot enable minis.)
`"settings": null` means it inherits none of the interface's rows: they address nodes a diffuse-only shader has not got.

Run with `--write` to save both. Idempotent: it rewrites the group, the material, the carrier and the manifest.
"""
import argparse
import json
import os
import sys

import bpy

#: The manifest's id, which is also the file name (`<id>.json`) and what a scene stores.
SHADER_ID = "example-1.0"
#: Its own library, beside the manifest - a new shader is a new file, not a group added to somebody else's.
LIBRARY = "ExampleShader.blend"
COLLECTION = "Icosphere of Materials Collection"
GROUP = "Example Shader"
MATERIAL = "Example Shader"
CARRIER = "Example Carrier"
#: The image slots a uma shader is handed, in the convention the shipped manifests use.
MAPS = ("Diffuse Map", "Ctrl Map", "Shaded Map", "Base Map", "Emi Map")
#: The group's inputs, one per map, in the same order.
SOCKETS = ("Diffuse", "Ctrl", "Shaded", "Base", "Emi")


def say(*parts):
    print("[example]", *parts, flush=True)


def build_group():
    """`Diffuse` into a Principled BSDF; `Ctrl`, `Shaded`, `Base` and `Emi` arrive and go nowhere."""
    old = bpy.data.node_groups.get(GROUP)
    if old is not None:
        bpy.data.node_groups.remove(old)
    group = bpy.data.node_groups.new(GROUP, 'ShaderNodeTree')
    for name in SOCKETS:
        group.interface.new_socket(name, in_out='INPUT', socket_type='NodeSocketColor')
    group.interface.new_socket("Shader", in_out='OUTPUT', socket_type='NodeSocketShader')
    nodes, links = group.nodes, group.links
    inputs = nodes.new('NodeGroupInput')
    inputs.location = (-320.0, 0.0)
    principled = nodes.new('ShaderNodeBsdfPrincipled')
    principled.name = "Diffuse Only"
    principled.location = (0.0, 0.0)
    output = nodes.new('NodeGroupOutput')
    output.location = (300.0, 0.0)
    links.new(inputs.outputs["Diffuse"], principled.inputs["Base Color"])
    links.new(principled.outputs["BSDF"], output.inputs["Shader"])
    return group


def build_material(group):
    """The master material: the map nodes **in the material**, feeding the group."""
    material = bpy.data.materials.get(MATERIAL)
    if material is None:
        material = bpy.data.materials.new(MATERIAL)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    images = {}
    for index, name in enumerate(MAPS):
        node = tree.nodes.new('ShaderNodeTexImage')
        node.name = name
        node.label = name
        node.location = (-420.0, 220.0 - 180.0 * index)
        images[name] = node
    shader = tree.nodes.new('ShaderNodeGroup')
    shader.node_tree = group
    shader.location = (0.0, 0.0)
    output = tree.nodes.new('ShaderNodeOutputMaterial')
    output.location = (300.0, 0.0)
    for socket, name in zip(SOCKETS, MAPS):
        tree.links.new(images[name].outputs["Color"], shader.inputs[socket])
    tree.links.new(shader.outputs["Shader"], output.inputs["Surface"])
    return material


def build_carrier(material):
    """The carrier sphere the append step reads its masters from, in the collection the manifest names."""
    collection = bpy.data.collections.get(COLLECTION)
    if collection is None:
        collection = bpy.data.collections.new(COLLECTION)
        bpy.context.scene.collection.children.link(collection)
    carrier = bpy.data.objects.get(CARRIER)
    if carrier is None:
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0, location=(0.0, 0.0, 0.0))
        carrier = bpy.context.active_object
        carrier.name = CARRIER
        carrier.data.name = CARRIER
        for owner in list(carrier.users_collection):
            owner.objects.unlink(carrier)
        collection.objects.link(carrier)
    carrier.data.materials.clear()
    carrier.data.materials.append(material)
    for name in ("Uma Decal", "Uma Brows", "Uma Outline Material", "Uma Eyes"):
        if bpy.data.materials.get(name) is None:
            filler = bpy.data.materials.new(name)
            filler.use_nodes = True
        carrier.data.materials.append(bpy.data.materials[name])
    return carrier


MANIFEST = {
    "extends": "uma-shader.interface",
    "id": SHADER_ID,
    "name": "Example (diffuse only)",
    "supports": ["big", "mini"],
    "blend": LIBRARY,
    "key_prefix": "example_",
    "group_hints": [GROUP],
    "materials": {"default": MATERIAL, "eye": MATERIAL},
    # The node names the shading run looks for in the *model's* material to derive a texture path from. Without this
    # the run skips every slot with "no source image node to derive the texture path from" - which is what happened
    # the first time this example was tried: it shaded nothing at all.
    "source_image_nodes": ["mmd_base_tex", "Image Texture"],
    "parts": [
        {"id": "bdy", "match": ["bdy", "body"]},
        {"id": "hair", "match": ["hair"]},
        {"id": "face", "match": ["face"]},
        {"id": "tail", "match": ["tail"]},
        {"id": "eye", "match": ["eye"], "material": "eye"},
    ],
    "textures": {
        "default": [{"node": "Diffuse Map", "replace": ["diff", "diff"], "colorspace": "sRGB"}],
        "eye": [{"node": "Diffuse Map", "replace": ["diff", "diff"], "colorspace": "sRGB"}],
    },
    "settings": None,
}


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
    say("built %r (%d node(s)) and %r with %d map slot(s), carrier in %r"
        % (group.name, len(group.nodes), material.name, len(MAPS), COLLECTION))
    say("manifest: %d key(s), %d part rule(s), %d recipe(s)"
        % (len(MANIFEST), len(MANIFEST["parts"]), len(MANIFEST["textures"])))
    if not options.write:
        say("nothing written: pass --write")
        return 0
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(shaders, LIBRARY))
    with open(os.path.join(shaders, SHADER_ID + ".json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(MANIFEST, indent=2, ensure_ascii=False) + "\n")
    stale = os.path.join(shaders, "ExampleShaders.blend")
    if os.path.exists(stale):
        os.remove(stale)
        say("removed the old ExampleShaders.blend")
    say("written: %s and %s.json beside it" % (LIBRARY, SHADER_ID))
    return 0


if __name__ == "__main__":
    sys.exit(main())
