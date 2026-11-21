"""What a `.blend` append brings along, measured ID by ID.

    blender --background --factory-startup --python Tools/probe_append_side_effects.py -- <file.blend> [<name> ...]

`bpy.data.libraries.load` is asked for *one* thing and Blender brings its dependencies too, which is why a material
count can rise by more than the code appears to append. The question this answers: appending the node group
`Uma Outlines` out of a shader library - does the shell's material come with it? If it does, then the separate
`ensure_material` in `wire_outline_shell` is appending a second copy of a material the same file already provided,
and the orphan is the duplicate rather than a leak from somewhere unaccounted for.

Each pass prints the IDs that were not in the file before, by type, so "+1 material, +3 node groups" cannot be
misread as one thing.
"""
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
#: `--together` asks for every name in **one** `libraries.load` block instead of one block per name. That is the
#: difference the fix depends on: Blender resolves a group and the material it was built against together, so one
#: block should bring one material where two blocks bring two. A flag rather than a separate tool because the
#: question is the same one, and it has to be asked of the same file.
TOGETHER = "--together" in argv
argv = [item for item in argv if item != "--together"]
BLEND = os.path.abspath(argv[0])
#: Defaults are the two the outline shell asks for, so the bare invocation is the question worth asking.
NAMES = argv[1:] or ["Uma Outlines", "Uma Outline Material"]


def before():
    return (set(bpy.data.materials), set(bpy.data.node_groups), set(bpy.data.images),
            set(bpy.data.objects), set(bpy.data.collections))


def report(label, state, header=True):
    old_materials, old_groups, old_images, old_objects, old_collections = state
    fresh = {
        "material": [item.name for item in bpy.data.materials if item not in old_materials],
        "node group": [item.name for item in bpy.data.node_groups if item not in old_groups],
        "image": [item.name for item in bpy.data.images if item not in old_images],
        "object": [item.name for item in bpy.data.objects if item not in old_objects],
        "collection": [item.name for item in bpy.data.collections if item not in old_collections],
    }
    if header:
        print("--- %s" % label)
    for kind, names in fresh.items():
        if names:
            print("  +%-2d %-11s %s" % (len(names), kind, ", ".join(sorted(names))))
    if not any(fresh.values()):
        print("  nothing arrived")
    return fresh


def main():
    if not os.path.exists(BLEND):
        print("no file at %s" % BLEND)
        return 2
    print("FILE %s" % BLEND)
    with bpy.data.libraries.load(BLEND, link=False) as (data_from, data_to):
        print("  the file holds %d material(s), %d node group(s): %s"
              % (len(data_from.materials), len(data_from.node_groups),
                 ", ".join(sorted(data_from.node_groups))))

    # One name at a time, and it is asked for by whatever type it actually lives in, so a name that exists as a
    # group is not silently reported as absent because the material list was searched.
    if TOGETHER:
        state = before()
        asked = []
        with bpy.data.libraries.load(BLEND, link=False) as (data_from, data_to):
            for name in NAMES:
                if name in data_from.node_groups:
                    data_to.node_groups.append(name)
                    asked.append("%s (node group)" % name)
                elif name in data_from.materials:
                    data_to.materials.append(name)
                    asked.append("%s (material)" % name)
        print("--- asked for %s in one block" % ", ".join(asked))
        report("one block", state, header=False)
        return 0

    for name in NAMES:
        state = before()
        with bpy.data.libraries.load(BLEND, link=False) as (data_from, data_to):
            if name in data_from.node_groups:
                data_to.node_groups.append(name)
                asked = "node group"
            elif name in data_from.materials:
                data_to.materials.append(name)
                asked = "material"
            else:
                print("--- %r is in neither list" % name)
                continue
        fresh = report("%r appended as a %s" % (name, asked), state)
        for material in fresh["material"]:
            made = bpy.data.materials[material]
            print("    %-46r users=%d fake=%s slots=%s"
                  % (made.name, made.users, made.use_fake_user,
                     ", ".join("%s[%d]" % (obj.name, index)
                               for obj in bpy.data.objects if obj.type == 'MESH'
                               for index, slot in enumerate(obj.material_slots) if slot.material is made)
                     or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
