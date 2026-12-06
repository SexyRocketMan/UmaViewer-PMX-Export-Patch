"""Promote the controls a role material hides inside itself onto a group's interface.

    blender --background --factory-startup --python Tools/promote_role_controls.py -- \
        --library <file.blend> [--roles eye decal ...] [--write] [--addon <repo>] [--shader <id>]

A settings row may target a node *inside* a material - `{"node": "Cry Switch"}` or `{"group": "NoiseGenerator"}` - which
no group interface can describe, so such a row has to stay written out in the manifest. That is fine for one shader and
hopeless as a contract for authors, so the fix is on the library side: give the role material a group whose **interface**
is those controls, and the row goes away.

What this does, per role:

1. reads the inner-target rows of that role from the shader's manifest and builds a group - `<Role> Controls` - whose
   input sockets are those rows: the row's `name` is the label, its `kind` picks the socket type, its `default` the
   default, its `min`/`max` the range, its `description` the tooltip. Nothing is retyped; the manifest is the source.
2. echoes each input to an output of the same name inside the group, so a knob has somewhere to go.
3. places the group in the material and re-points what the control fed: a `Value`/`RGB` source node's consumers now read
   the group's output, and for a control that is an *input* of another group node (`NoiseGenerator.TimeScale`) the
   output links straight onto it.
4. deletes the source nodes. One place for the value is the point: a driver on the old node's output would be shadowed
   by the group socket anyway, and two live copies of one knob is how a panel and a graph disagree.

Idempotent: a group that is already there is reused, and a source node that is already gone is not an error.

Everything is reported as it happens, and `--write` is required to save: the libraries are shipped artwork, so the
default is to say what would change and stop.
"""
import os
import sys

import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             os.pardir, "uma_addon_agemasen")

#: `kind` in a settings row -> the socket type a group interface needs for it.
SOCKET_TYPES = {"number": "NodeSocketFloat", "colour": "NodeSocketColor", "toggle": "NodeSocketBool"}

failures = []


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + str(detail)) if detail else ""), flush=True)
    if not ok:
        failures.append(label)
    return ok


def manifest_module(addon):
    import importlib
    operators = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators")
    if operators not in sys.path:
        sys.path.insert(0, operators)
    return importlib.import_module("ShaderManifest")


def material_in_library(name):
    """The material this library's own file holds, by exact name - no two libraries are loaded in one run."""
    material = bpy.data.materials.get(name)
    if material is not None:
        return material
    return next((item for item in bpy.data.materials if item.name.startswith(name + ".")), None)


def find_group_node(tree, group_name):
    """The node instance whose node *tree* is named `group_name` - a target may address a group, not a node."""
    for node in tree.nodes:
        if node.type == 'GROUP' and node.node_tree is not None and node.node_tree.name.split(".")[0] == group_name:
            return node
    return None


def ensure_control_group(name, rows):
    """`(group, created)` - a shader group whose interface is `rows`, echoing each input to an output of its name."""
    group = bpy.data.node_groups.get(name)
    created = group is None
    if created:
        group = bpy.data.node_groups.new(name, 'ShaderNodeTree')
        inputs = group.nodes.new('NodeGroupInput')
        inputs.location = (-300.0, 0.0)
        outputs = group.nodes.new('NodeGroupOutput')
        outputs.location = (300.0, 0.0)
    for index, row in enumerate(rows):
        label = row.get("name") or row.get("input") or row.get("key")
        socket_type = SOCKET_TYPES.get(row.get("kind") or "number", "NodeSocketFloat")
        existing = group.interface.items_tree.get(label)
        if existing is None:
            entry = group.interface.new_socket(label, in_out='INPUT', socket_type=socket_type)
            if isinstance(row.get("default"), (int, float, bool)):
                entry.default_value = row["default"]
            elif isinstance(row.get("default"), list) and len(row["default"]) == 4:
                entry.default_value = row["default"]
            for field in ("min_value", "max_value"):
                if isinstance(row.get("min" if field == "min_value" else "max"), (int, float)):
                    setattr(entry, field, row.get("min" if field == "min_value" else "max"))
            if row.get("description"):
                entry.description = row["description"]
            else:
                # A control with no tooltip is not a failure, but it is the thing a user reads first, so it is said.
                say("      note: %r has no description in the manifest, so its socket has no tooltip" % label)
        if created:
            group.interface.new_socket(label, in_out='OUTPUT', socket_type=socket_type)
            group.links.new(group.nodes['Group Input'].outputs[label], group.nodes['Group Output'].inputs[label])
    return group, created


def promote(material, role, rows, write):
    say("")
    say("-- role %s: material %r" % (role, material.name))
    tree = material.node_tree
    if tree is None:
        say("   no node tree")
        return
    group_name = "%s Controls" % role.replace("_", " ").title().replace(" ", " ")
    group, created = ensure_control_group(group_name, rows)
    say("   group %r %s, %d socket(s)" % (group.name, "created" if created else "reused", len(rows)))
    node = find_group_node(tree, group_name)
    if node is None:
        node = tree.nodes.new('ShaderNodeGroup')
        node.node_tree = group
        node.name = group_name
        node.location = (-200.0, -400.0)
        say("   placed the group node in the material")
    for row in rows:
        label = row.get("name") or row.get("input") or row.get("key")
        target = row.get("target") or {}
        if target.get("group"):
            consumer_node = find_group_node(tree, target["group"])
            if consumer_node is None:
                check("%r: the group it targets is in the material" % label, False, target["group"])
                continue
            socket = consumer_node.inputs.get(target.get("socket"))
            if socket is None:
                check("%r: %s has that input" % (label, target["group"]), False,
                      [item.name for item in consumer_node.inputs])
                continue
            tree.links.new(node.outputs[label], socket)
            check("%r: linked onto %s.%s" % (label, target["group"], socket.name), True)
            continue
        source = tree.nodes.get(target.get("node") or "")
        if source is None:
            check("%r: its source node is already gone" % label, True, target.get("node"))
            continue
        socket_name = target.get("socket") or ""
        output = source.outputs.get(socket_name) or (source.outputs[0] if source.outputs else None)
        if output is None:
            check("%r: the source node has an output to re-point" % label, False, source.name)
            continue
        consumers = [(link.to_node, link.to_socket) for link in list(output.links)]
        for to_node, to_socket in consumers:
            tree.links.remove(next(link for link in list(output.links) if link.to_socket == to_socket))
            tree.links.new(node.outputs[label], to_socket)
        say("   %-22s re-pointed %d consumer(s): %s" % (label, len(consumers),
                                                        ", ".join("%s.%s" % (item.name, socket.name)
                                                                  for item, socket in consumers)))
        # Checked on the socket that was re-pointed, not by looking a name up again: a Math node has several inputs
        # called `Value`, so `inputs["Value"]` finds the first one - the map's alpha, in the decal material - and a
        # name lookup would call a correct re-point a failure.
        check("%r: every consumer now reads the group" % label,
              all(any(link.from_node == node for link in socket.links) for _item, socket in consumers)
              if consumers else True,
              "" if not consumers else "sources now: %s" % [
                  ["%s -> %s" % (link.from_node.name, link.to_socket.name) for link in socket.links]
                  for _item, socket in consumers])
        tree.nodes.remove(source)
        check("%r: the source node is gone" % label, tree.nodes.get(target.get("node") or "") is None)
    return group


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    library = argv[argv.index("--library") + 1] if "--library" in argv else None
    addon = argv[argv.index("--addon") + 1] if "--addon" in argv else DEFAULT_ADDON
    shader_id = argv[argv.index("--shader") + 1] if "--shader" in argv else "umashader-0.2.6"
    roles = argv[argv.index("--roles") + 1:] if "--roles" in argv else ["eye", "decal"]
    roles = [role for role in roles if not role.startswith("--")]
    write = "--write" in argv
    if not library or not os.path.exists(library):
        say("name a library with --library <file.blend>")
        return 2

    shaders = manifest_module(addon)
    manifest, problems = shaders.load(shader_id)
    if manifest is None:
        say("%s does not load: %s" % (shader_id, "; ".join(problems)))
        return 2
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(library))
    say("== %s, promoting %s" % (os.path.basename(library), ", ".join(roles)))
    for role in roles:
        rows = [row for row in manifest.get("settings") or []
                if isinstance(row, dict) and row.get("target") and row.get("material", "default") == role]
        if not rows:
            say("")
            say("-- role %s: no inner-target rows in this manifest, nothing to promote" % role)
            continue
        material = material_in_library((manifest.get("role_materials") or {}).get(role) or "")
        if material is None:
            check("role %s: its material is in this library" % role, False,
                  (manifest.get("role_materials") or {}).get(role))
            continue
        promote(material, role, rows, write)

    say("")
    if failures:
        say("RESULT: FAIL - %d problem(s)" % len(failures))
        for label in failures:
            say("  - %s" % label)
        return 1
    if not write:
        say("nothing written: pass --write")
        return 0
    bpy.ops.wm.save_mainfile()
    say("written: %s" % os.path.abspath(library))
    return 0


if __name__ == "__main__":
    sys.exit(main())
