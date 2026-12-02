"""Dump what a shader library holds, so a regeneration can be compared with what it replaced.

    blender --background --factory-startup --python Tools/dump_shader_library.py -- <library.blend> [--out report.txt]

A `.blend` is a binary, so "the rebuild changed nothing else" is not answerable by reading the file - and a rebuild
replaces the whole file, not the one datablock it meant to. This writes the structure a reader can compare: every
material with its node types, names and links, every image with its size and packed state, the node groups with their
interfaces, and the objects with their material slots. Two dumps and a diff say what a rebuild dropped.

Not a gate: it judges nothing. It exists because the alternative to a dump is regenerating somebody's file and hoping.
"""
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
lines = []


def say(text=""):
    lines.append(text)


def dump():
    say("FILE %s" % bpy.data.filepath)
    for group in sorted(bpy.data.node_groups, key=lambda item: item.name):
        say("GROUP %s (%d node(s))" % (group.name, len(group.nodes)))
        for item in sorted(group.interface.items_tree, key=lambda entry: (entry.item_type, entry.name)):
            if item.item_type == 'SOCKET':
                say("    socket %s %s %s" % (item.in_out, item.name, item.socket_type))
        for node in sorted(group.nodes, key=lambda item: item.name):
            say("    node %s %r" % (node.bl_idname, node.name))
        for link in group.links:
            say("    link %s.%s -> %s.%s" % (link.from_node.name, link.from_socket.name,
                                             link.to_node.name, link.to_socket.name))
    for material in sorted(bpy.data.materials, key=lambda item: item.name):
        slots = [slot.material.name if slot.material else "-"
                 for obj in bpy.data.objects for slot in obj.material_slots]
        say("MATERIAL %s nodes=%d blend=%s cull=%s render=%s" % (
            material.name, len(material.node_tree.nodes) if material.use_nodes else 0,
            getattr(material, "blend_method", "-"), material.use_backface_culling,
            getattr(material, "surface_render_method", "-")))
        if material.use_nodes:
            for node in sorted(material.node_tree.nodes, key=lambda item: item.name):
                image = getattr(node, "image", None)
                say("    node %s %r%s" % (node.bl_idname, node.name,
                                          " image=%s" % image.name if image is not None else ""))
            for link in material.node_tree.links:
                say("    link %s.%s -> %s.%s" % (link.from_node.name, link.from_socket.name,
                                                 link.to_node.name, link.to_socket.name))
    for image in sorted(bpy.data.images, key=lambda item: item.name):
        say("IMAGE %s size=%dx%d packed=%s file=%s"
            % (image.name, image.size[0], image.size[1], image.packed_file is not None,
               bpy.path.basename(image.filepath) if image.filepath else "-"))
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        say("OBJECT %s type=%s slots=%s" % (obj.name, obj.type,
                                            ",".join(slot.material.name if slot.material else "-"
                                                     for slot in obj.material_slots)))
    for collection in sorted(bpy.data.collections, key=lambda item: item.name):
        say("COLLECTION %s objects=%s" % (collection.name,
                                          ",".join(sorted(item.name for item in collection.objects))))


if __name__ == "__main__":
    dump()
    text = "\n".join(lines) + "\n"
    if "--out" in argv:
        target = argv[argv.index("--out") + 1]
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("wrote %s (%d line(s))" % (target, len(lines)))
    else:
        print(text)
    sys.exit(0)
