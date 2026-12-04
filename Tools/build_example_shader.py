"""Build the worked example a user copies: `ExampleShader.blend` and `operators/shaders/example-1.0.json`.

    blender --background --factory-startup --python Tools/build_example_shader.py -- [--addon <repo>] [--write]

A shader of your own is **a `.blend` and a manifest beside it**, in the folder the add-on reads - that is what this
file demonstrates, end to end and with nothing else in it. The look is deliberately the least interesting one there
is: the model's diffuse map straight into the group output, and nothing else wired.

What it builds in the `.blend` beside the manifest:

| datablock | why the manifest needs it |
|---|---|
| `Example Shader` (node group) | the group `group_hints` names: `Diffuse` into the output, the other four inputs unused |
| `Example Shader` (material) | the `materials` role `default`, and the five **map nodes** a recipe can address |
| `Uma Decal` | the `decal` role, built with nodes: map into an Emission, mixed over Transparent by the map's alpha |
| `Uma Brows`, `Uma Outline Material`, `Uma Eyes` | the interface's other roles, present here so a manifest naming them resolves inside this library |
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
#: The overlay material the interface's `decal` role names. Built with nodes rather than left as a stub: see
#: `build_decal_material`.
DECAL = "Uma Decal"
DECAL_MAP = "Decal Map"
CARRIER = "Example Carrier"
#: The image slots a uma shader is handed, in the convention the shipped manifests use.
MAPS = ("Diffuse Map", "Ctrl Map", "Shaded Map", "Base Map", "Emi Map")
#: The group's inputs, one per map, in the same order.
SOCKETS = ("Diffuse", "Ctrl", "Shaded", "Base", "Emi")


def say(*parts):
    print("[example]", *parts, flush=True)


def build_group():
    """`Diffuse` straight into the group output: a flat, unlit sample. `Ctrl`, `Shaded`, `Base` and `Emi` arrive unused.

    A colour linked into a shader socket is how Blender spells "no lighting model" - it renders the map as it is, which
    is what makes this example legible: one input, one output, nothing to read. It is also what a fragment shader
    author sees before they build anything, and it keeps the example honest about being diffuse-only.

    A Principled BSDF was here before, and it is the better *model* of a lit surface - but the library the owner works
    in carries the flat graph, and a builder that emits something else silently reverts them on the next `--write`.
    """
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
    output = nodes.new('NodeGroupOutput')
    output.location = (300.0, 0.0)
    links.new(inputs.outputs["Diffuse"], output.inputs["Shader"])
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


def build_decal_material():
    """`Uma Decal`: the map into an Emission, mixed over Transparent by the map's own alpha - the overlay, unlit.

    A decal is not a body surface. mmd's own material lights from the *scene's* lights while everything around it
    lights from the `Uma Sun` empty, so an overlay shaded with a part shader sits at a different brightness from the
    face under it; and the sheet's transparency lives in its map's alpha, which a Principled copy drops, painting the
    transparent area instead of showing what is beneath. The emission is what makes it lighting-independent, and the
    `Decal Map` node is the name the interface's recipe binds into.
    """
    material = bpy.data.materials.get(DECAL)
    if material is None:
        material = bpy.data.materials.new(DECAL)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new('ShaderNodeOutputMaterial')
    output.location = (400.0, 0.0)
    image = tree.nodes.new('ShaderNodeTexImage')
    image.name = DECAL_MAP
    image.label = DECAL_MAP
    image.location = (-400.0, 0.0)
    emission = tree.nodes.new('ShaderNodeEmission')
    emission.name = "Decal Emission"
    emission.location = (0.0, 160.0)
    clear = tree.nodes.new('ShaderNodeBsdfTransparent')
    clear.location = (0.0, -160.0)
    mix = tree.nodes.new('ShaderNodeMixShader')
    mix.location = (200.0, 0.0)
    tree.links.new(image.outputs["Color"], emission.inputs["Color"])
    tree.links.new(image.outputs["Alpha"], mix.inputs["Fac"])
    tree.links.new(clear.outputs["BSDF"], mix.inputs[1])
    tree.links.new(emission.outputs["Emission"], mix.inputs[2])
    tree.links.new(mix.outputs["Shader"], output.inputs["Surface"])
    # Blended rather than dithered: a decal's edge is a soft alpha, and hashed transparency speckles it. The property
    # is named differently either side of Blender 4.2. No backface culling, because a mirrored overlay's winding is
    # reversed and a culled backface makes half of it vanish in a render while still showing in the viewport.
    for name, value in (("blend_method", 'BLEND'), ("surface_render_method", 'BLENDED'), ("shadow_method", 'NONE')):
        if hasattr(material, name):
            try:
                setattr(material, name, value)
            except (AttributeError, TypeError):
                pass
    material.use_backface_culling = False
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
    carrier.data.materials.append(build_decal_material())
    # The remaining roles of the interface, so a manifest naming one resolves inside this library. A decal is the
    # exception above: it is a material this library actually builds, because an overlay is drawn by different rules
    # from a body surface and an empty copy of one is a grey sheet.
    for name in ("Uma Brows", "Uma Outline Material", "Uma Eyes"):
        if bpy.data.materials.get(name) is None:
            filler = bpy.data.materials.new(name)
            filler.use_nodes = True
        carrier.data.materials.append(bpy.data.materials[name])
    return carrier


#: The manifest, written the way a user reads it: TOML with the reasoning in comments beside the keys. It is a template
#: rather than a dict because this file *is* the example - the thing somebody copies to start their own shader - so the
#: comments are part of the artifact and cannot live only in this script. `manifest_dict()` parses it, so the template
#: is proved loadable rather than assumed, and there is one copy of the content.
#:
#: `%`-substitution is used for the three names that come from this script's own constants; there are no other `%`
#: characters in the text.
MANIFEST_TOML = '''# Example shader: one map, straight through.
#
# This file is a shader. Its folder is its id (`%(shader)s`) and the single `.blend` beside it is the library it draws
# from, so neither is written down here. Everything this file does not state comes from `uma-shader.interface.json` -
# the shared half: the collection to append, the sun the settings live on, the outline, and the roles every library is
# expected to carry.
#
# Note the order: every plain key is above the first table. In TOML a bare `key = value` written *after* `[a_table]`
# belongs to that table, which is how a manifest ends up with `materials.settings` and no `settings` at all.

extends = "uma-shader.interface"

# What the shader list shows.
name = "Example (diffuse only)"

# The node group inside the library that a shaded material wears. If it is not found, the shader silently shades nothing
# - `Tools/verify_shader_supports.py` in the exporter repository is what asks.
group_hints = ["%(group)s"]

# `big` is the default; this one can also shade a mini, because the only map it reads is the diffuse, which is the one
# map a mini's export carries.
supports = ["big", "mini"]

# The namespace this shader's settings properties live in, so two shaders in one scene keep their values apart.
key_prefix = "example_"

# Where a model's own texture is looked for when a slot is shaded, **in the model's own material**. Without this the run
# skips every slot with "no source image node to derive the texture path from" and shades nothing at all.
source_image_nodes = ["mmd_base_tex", "Image Texture"]

# None of the shared half's controls apply: they address nodes this one-map shader has not got. In JSON this was
# `"settings": null`; TOML has no null, so `false` says the same thing. Leaving the key out would *inherit* them.
settings = false

# The materials inside the library, by role. `default` is required; `eye` is what the eye parts copy. Written inline so
# it cannot swallow the keys that follow it.
materials = { default = "%(material)s", eye = "%(material)s" }

# Which part of a model is which, in first-match order. A rule with no `material` wears `default`.
[[parts]]
id = "bdy"
match = ["bdy", "body"]

[[parts]]
id = "hair"
match = ["hair"]

[[parts]]
id = "face"
match = ["face"]

[[parts]]
id = "tail"
match = ["tail"]

[[parts]]
id = "eye"
match = ["eye"]
material = "eye"

# The map nodes in this library, and the filename substitution feeding each. `diff` to `diff` keeps the model's own
# diffuse map - this shader adds nothing to it.
[[textures.default]]
node = "Diffuse Map"
replace = ["diff", "diff"]
colorspace = "sRGB"

[[textures.eye]]
node = "Diffuse Map"
replace = ["diff", "diff"]
colorspace = "sRGB"
'''


def manifest_text():
    return MANIFEST_TOML % {"shader": SHADER_ID, "group": GROUP, "material": MATERIAL}


def manifest_dict():
    """The template as data, parsed by the standard library so the file that ships is the file that was checked."""
    import tomllib
    return tomllib.loads(manifest_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--addon", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                        "..", "uma_addon_agemasen"))
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    shaders = os.path.join(options.addon, "uma_addon", "addons", "uma_addon", "operators", "shaders")
    # A shader is a directory: its manifest, and the library it draws from, in one place. The id is the directory name
    # and the library is the one `.blend` in it, so the manifest states neither.
    target = os.path.join(shaders, SHADER_ID)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    group = build_group()
    material = build_material(group)
    build_carrier(material)
    manifest = manifest_dict()
    say("built %r (%d node(s)) and %r with %d map slot(s), carrier in %r"
        % (group.name, len(group.nodes), material.name, len(MAPS), COLLECTION))
    say("manifest: %d key(s), %d part rule(s), %d recipe(s), parses as TOML"
        % (len(manifest), len(manifest["parts"]), len(manifest["textures"])))
    if not options.write:
        say("nothing written: pass --write")
        return 0
    os.makedirs(target, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(target, LIBRARY))
    with open(os.path.join(target, "manifest.toml"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(manifest_text())
    # What the old layout left behind, so a half-migrated folder cannot keep loading the file this replaced.
    for stale in (os.path.join(shaders, SHADER_ID + ".json"), os.path.join(shaders, LIBRARY),
                  os.path.join(shaders, "ExampleShaders.blend")):
        if os.path.exists(stale):
            os.remove(stale)
            say("removed %s" % os.path.basename(stale))
    say("written: %s/manifest.toml and %s/%s" % (SHADER_ID, SHADER_ID, LIBRARY))
    return 0


if __name__ == "__main__":
    sys.exit(main())
