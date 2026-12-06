"""What is actually inside the materials a settings row drives, so promoting those controls is planned, not guessed.

    blender --background --factory-startup --python Tools/probe_role_graphs.py -- [--addon <repo>]

The seven controls that no group interface describes live as nodes *inside* role materials - `Cry Switch`,
`NoiseGenerator`, `Highlight Colour 0/1` in the eye material, `UMA Decal Opacity/Tint` in the decal one. Exposing them at
the top layer means the material has to wear a group whose input sockets are those controls, which is a refactor of a
graph that ships. This prints the graph first: every node of every role material, what the settings rows address, the
current value and the upstream link of each addressed socket, and which of them are already driven by something.

Three facts decide the shape of the refactor and none is visible from the manifest:

* whether the addressed nodes even exist in that library's material (the rows are inherited, so a library that never had
  the eye graph still carries rows pointing at nodes it has not got);
* whether a socket is already linked - a control can only be promoted if nothing else is feeding it, or the driver would
  fight the link;
* whether it is a node, a node *group* (the noise generator is a group), or a socket whose value the material computes.
"""
import os
import sys

import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             os.pardir, "uma_addon_agemasen")


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def modules():
    import importlib
    root = ADDON + "." + OPERATORS + "."
    return importlib.import_module(root + "ShaderManifest")


def append_library(path):
    before = set(bpy.data.collections.keys())
    with bpy.data.libraries.load(path, link=False) as (data_from, data_to):
        wanted = next((name for name in data_from.collections if "Icosphere" in name), None)
        if wanted is not None:
            data_to.collections.append(wanted)
    added = [name for name in bpy.data.collections.keys() if name not in before]
    return bpy.data.collections.get(added[-1]) if added else None


def find_material(collection, name):
    for obj in collection.all_objects:
        for slot in obj.material_slots:
            material = slot.material
            if material is not None and (material.name == name or material.name.startswith(name + ".")):
                return material
    return None


def describe_node(node):
    if node.type == 'GROUP' and node.node_tree is not None:
        return "GROUP %r" % node.node_tree.name
    return node.bl_idname


def find_target(tree, node_name, depth=0):
    """`(tree, node)` for a node by name, looking through group nodes - a control is not always at the top level."""
    node = tree.nodes.get(node_name)
    if node is not None:
        return tree, node
    if depth > 2:
        return None, None
    for candidate in tree.nodes:
        if candidate.type == 'GROUP' and candidate.node_tree is not None:
            found_tree, found = find_target(candidate.node_tree, node_name, depth + 1)
            if found is not None:
                return found_tree, found
    return None, None


def consumers(tree, node):
    """Every socket the node's outputs feed, as `node.socket`, so a promotion knows what to re-point."""
    found = []
    for output in node.outputs:
        for link in output.links:
            found.append("%s.%s" % (link.to_node.name, link.to_socket.name))
    return found


def probe_material(role, material, targets):
    say("")
    say("   -- role %s: material %r, %d node(s)" % (role, material.name, len(material.node_tree.nodes)))
    for node in sorted(material.node_tree.nodes, key=lambda item: item.name):
        say("      %-34s %-28s %s" % (describe_node(node), node.name,
                                      "linked-output" if any(out.is_linked for out in node.outputs) else ""))
    for node_name, socket_name in targets:
        tree, node = find_target(material.node_tree, node_name)
        if node is None:
            say("      TARGET %-24s %-12s MISSING from this material and its groups" % (node_name, socket_name))
            continue
        where = "" if tree == material.node_tree else " (inside group %r)" % tree.name
        # A settings row addresses a socket by name, and for a source node that socket is an *output* - `Value` on a
        # Value node, `Color` on an RGB node - which is why looking only at inputs finds nothing to drive.
        holders = [("input", node.inputs.get(socket_name)) if hasattr(node, "inputs") else ("input", None),
                   ("output", node.outputs.get(socket_name)) if hasattr(node, "outputs") else ("output", None)]
        kind, socket = next(((kind, item) for kind, item in holders if item is not None), (None, None))
        if socket is None:
            say("      TARGET %-24s %-12s node (%s) has no socket of that name: inputs %s, outputs %s%s"
                % (node_name, socket_name, node.bl_idname,
                   [item.name for item in getattr(node, "inputs", [])],
                   [item.name for item in getattr(node, "outputs", [])], where))
            continue
        value = getattr(socket, "default_value", None)
        say("      TARGET %-24s %-12s %s %r = %r%s" % (node_name, socket_name, kind, socket.name, value, where))
        for consumer in consumers(tree, node):
            say("         feeds %s" % consumer)


def main():
    addon = DEFAULT_ADDON
    if "--addon" in sys.argv:
        addon = sys.argv[sys.argv.index("--addon") + 1]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shaders = modules()
    for shader_id in shaders.shader_ids():
        shaders._LOADED.clear()
        manifest, problems = shaders.load(shader_id)
        if manifest is None:
            say("%s does not load: %s" % (shader_id, "; ".join(problems)))
            continue
        say("")
        say("=" * 100)
        say("== %s  library %s" % (shader_id, manifest.get("blend")))
        library = append_library(shaders.blend_path(manifest["blend"]))
        if library is None:
            say("   no collection in that library")
            continue
        # What the rows address, grouped by role, so each material is probed for its own targets.
        by_role = {}
        for row in manifest.get("settings") or []:
            target = row.get("target") or {}
            if not target.get("node") and not target.get("group"):
                continue
            by_role.setdefault(row.get("material", "default"), []).append(
                (target.get("node") or target.get("group"), target.get("socket")))
        for role, material_name in sorted((manifest.get("role_materials") or {}).items()):
            material = find_material(library, material_name)
            if material is None:
                say("")
                say("   -- role %s: material %r is not in this library" % (role, material_name))
                continue
            probe_material(role, material, by_role.get(role) or [])
    return 0


if __name__ == "__main__":
    sys.exit(main())
