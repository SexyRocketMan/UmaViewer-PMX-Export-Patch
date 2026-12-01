"""Mark the outline group both manifests name as a geometry modifier, so a user can open it.

    blender --background --factory-startup --python Tools/fix_outline_modifier_flag.py -- <Umashaders.blend> \\
        [--group "Uma Outline v2"] [--write]

A geometry-nodes group carries `is_modifier` - *"the node group is used as a geometry modifier"* - and the Geometry
Nodes editor's group picker offers only the groups that have it. `bpy.data.node_groups.new()` leaves it **False**, so
a group built by script (this repository's `build_outline_v2.py` and `build_static_outline_group.py`) works as a shell
when the add-on assigns it to a modifier and is **invisible in the editor**, where a user who wants to change the line
has to look. `Uma Outlines` was made in the UI and is flagged; the whole `Uma Outline v2` family was not.

This sets it on the group a manifest names and reports every other outline group's state, so the next script-built
shell is visible too. Sub-groups are left alone on purpose: they are reached by tabbing into the group node, and a
sub-group attached straight to a modifier is not a shell - which is also how `Uma Outlines`' own sub-groups are.

Idempotent: a run over an already-flagged file changes nothing and says so.
"""
import os
import sys

import bpy

#: The group the shipped manifests name (`outline.group` in `operators/shaders/*.json`).
DEFAULT_GROUP = "Uma Outline v2"
#: Every outline group this repository builds, by the prefix each family is named with - the same three
#: `Tools/arrange_node_trees.py` uses.
FAMILIES = ("Uma Outlines", "Uma Outline v2", "Uma Outline |")


def outline_groups():
    """Every geometry-nodes group in the file that belongs to an outline family."""
    found = []
    for group in bpy.data.node_groups:
        if group.bl_idname != 'GeometryNodeTree':
            continue
        if any(group.name == family or group.name.startswith(family) for family in FAMILIES):
            found.append(group)
    return found


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    write = "--write" in argv
    argv = [value for value in argv if value != "--write"]
    group_name = DEFAULT_GROUP
    if "--group" in argv:
        index = argv.index("--group")
        group_name = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    if not argv:
        print("name a .blend: the library that carries the outline group")
        return 1
    path = argv[0]
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(path))
    print("%s: %s" % (os.path.basename(path), bpy.app.version_string))

    target = bpy.data.node_groups.get(group_name)
    if target is None:
        print("no group named %r in this file, so there is nothing to mark" % group_name)
        return 1

    print("\noutline groups before:")
    for group in outline_groups():
        print("  %-32r is_modifier=%-5s users=%d" % (group.name, group.is_modifier, group.users))

    if target.bl_idname != 'GeometryNodeTree':
        print("\n%r is a %s, not a geometry-nodes tree: the editor would not offer it either way"
              % (group_name, target.bl_idname))
        return 1
    changed = not target.is_modifier
    if changed:
        target.is_modifier = True

    print("\noutline groups after:")
    for group in outline_groups():
        print("  %-32r is_modifier=%-5s users=%d" % (group.name, group.is_modifier, group.users))

    if not changed:
        print("\n%r was already a modifier group; nothing written" % group_name)
        return 0
    if not write:
        print("\n%r is marked in memory only - pass --write to save it" % group_name)
        return 0
    bpy.ops.wm.save_mainfile(filepath=os.path.abspath(path))
    print("\nsaved: %r is now offered by the Geometry Nodes group picker" % group_name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
