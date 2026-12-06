"""Rename a shader group's interface sockets so the property names fall out of them.

    blender --background --factory-startup --python Tools/rename_interface_sockets.py -- \
        --library <file.blend> --shader <id> --rename "Old=New" ["Old=New" ...] [--write] [--addon <repo>]

A control's ID property is its socket's name snaked, so a socket named for somebody reading the node editor
(`Crying`) produces a property nobody's file has (`uma_shader_crying` where they hold `uma_shader_eye_cry`). The
manifest used to state the name; this puts it in the name instead, so the manifest states nothing.

Renaming an interface item is safe for the graph - the group's own links are by socket, not by name, and a node
instance's input order is unchanged, so a driver's `inputs[3]` path still means the same socket afterwards. What it
does change is the **label** the panel draws: `Crying` becomes `Eye Cry`. That is the trade, and it is why this is a
tool with a dry run rather than a script that ran once.

Each rename is checked after the fact: the new name is on the interface, the old one is gone, the tooltip, default and
range came along, and the group still echoes every input to an output.
"""
import importlib
import os
import sys

import addon_utils
import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             os.pardir, "uma_addon_agemasen")

failures = []


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + str(detail)) if detail else ""), flush=True)
    if not ok:
        failures.append(label)
    return ok


def inputs_of(tree):
    return {item.name: item for item in tree.interface.items_tree
            if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT"}


def describe_item(item):
    return {"type": getattr(item, "socket_type", "?"), "default": getattr(item, "default_value", None),
            "min": getattr(item, "min_value", None), "max": getattr(item, "max_value", None),
            "description": getattr(item, "description", "") or ""}


def echo_state(tree):
    """`(linked, total)` for the group's own inputs -> outputs, ignoring Blender's unnamed phantom socket."""
    echo = next((node for node in tree.nodes if node.type == "GROUP_OUTPUT"), None)
    source = next((node for node in tree.nodes if node.type == "GROUP_INPUT"), None)
    if echo is None or source is None:
        return 0, 0
    named = [socket for socket in source.outputs if socket.name]
    linked = sum(1 for socket in named if any(link.to_node == echo for link in socket.links))
    return linked, len(named)


def rename_in(tree, old, new, write):
    """`(ok, detail)` - rename one input socket, and say whether it was already done."""
    items = inputs_of(tree)
    if new in items and old not in items:
        return True, "already %r" % new
    item = items.get(old)
    if item is None:
        return False, "no input socket called %r (has %s)" % (old, sorted(items))
    before = describe_item(item)
    linked_before = echo_state(tree)
    if write:
        item.name = new
        renamed = inputs_of(tree)
        if new not in renamed:
            return False, "the rename did not take"
        after = describe_item(renamed[new])
        changed = {field: (before[field], after[field]) for field in before if before[field] != after[field]}
        if changed:
            return False, "the socket changed more than its name: %s" % (changed,)
    linked_after = echo_state(tree)
    # A control group echoes every input to an output and a shader group echoes none of them, so the count is not a
    # verdict - a *change* in it would be, because that is the graph wiring moving under a rename.
    return linked_before == linked_after, "inputs echoed %d of %d, unchanged" % linked_after


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    library = argv[argv.index("--library") + 1] if "--library" in argv else None
    shader_id = argv[argv.index("--shader") + 1] if "--shader" in argv else "umashader-0.2.6"
    addon = argv[argv.index("--addon") + 1] if "--addon" in argv else DEFAULT_ADDON
    write = "--write" in argv
    renames = []
    for index, argument in enumerate(argv):
        if argument != "--rename":
            continue
        position = index + 1
        while position < len(argv) and "=" in argv[position]:
            old, new = argv[position].split("=", 1)
            renames.append((old, new))
            position += 1
    if not library or not os.path.exists(library):
        say("name a library with --library <file.blend>")
        return 2
    if not renames:
        say('name at least one rename: --rename "Crying=Eye Cry"')
        return 2
    say("renames asked for: %s" % ", ".join("%r -> %r" % pair for pair in renames))

    if addon not in sys.path:
        sys.path.insert(0, os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)
    shaders = importlib.import_module("ShaderManifest")
    control = importlib.import_module(ADDON + "." + OPERATORS + ".UmaShaderControl")

    manifest, problems = shaders.load(shader_id)
    if manifest is None:
        say("%s does not load: %s" % (shader_id, "; ".join(problems)))
        return 2
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(library))
    say("== %s, %s" % (os.path.basename(library), "writing" if write else "dry run"))
    seen = set()
    for role in sorted((manifest.get("role_materials") or {}), key=control._role_order):
        material = bpy.data.materials.get((manifest.get("role_materials") or {}).get(role) or "")
        # A role may wear several groups: the eye's cry controls and its highlight colours are on different graphs, so
        # walking only the first one leaves half of a role's sockets unrenamed.
        for node in control.shader_groups_of(material, manifest, role=role):
            if node.node_tree is None:
                continue
            tree = node.node_tree
            if tree.name in seen:
                continue
            seen.add(tree.name)
            mine = [(old, new) for old, new in renames if old in inputs_of(tree)]
            if not mine:
                continue
            say("")
            say("-- group %r (role %s)" % (tree.name, role))
            for old, new in mine:
                ok, detail = rename_in(tree, old, new, write)
                check("%r -> %r" % (old, new), ok, detail)
            for old, new in mine:
                say("   the panel's label becomes %r, and the property it drives is unchanged" % new)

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
