"""Write a .blend's node trees out as JSON, so a picture of them can be drawn without Blender.

    blender -b --factory-startup --python Tools/dump_node_tree.py -- <file.blend> <out.json> \
        [--groups "Uma Outlines" "Uma Outline |"]

Blender is only needed to read the file: the drawing is `Tools/draw_node_tree.py`, which runs under plain python
with matplotlib (Blender's own python has no matplotlib here). Sizes are estimated, because `node.dimensions` is 0
until a tree has been drawn - the same estimate `Tools/arrange_node_trees.py` lays out with, so a picture and the
arrangement agree.
"""
import json
import sys

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
FILES = [argument for argument in ARGS if not argument.startswith("--")]
BLEND = FILES[0] if FILES else None
OUT = FILES[1] if len(FILES) > 1 else "node_tree.json"


def say(*parts):
    print("[dump]", *parts, flush=True)


def wanted_groups():
    if "--groups" not in ARGS:
        return ["Uma Outlines", "Uma Outline |"]
    names = []
    for argument in ARGS[ARGS.index("--groups") + 1:]:
        if argument.startswith("--") or argument.lower().endswith(".blend"):
            break
        names.append(argument)
    return names


def node_size(node):
    if node.bl_idname == 'NodeReroute':
        return [8.0, 8.0]
    inputs = len([socket for socket in node.inputs if getattr(socket, "enabled", True)])
    outputs = len([socket for socket in node.outputs if getattr(socket, "enabled", True)])
    return [260.0 if node.bl_idname == 'GeometryNodeGroup' else 200.0, 30.0 + 22.0 * max(inputs, outputs, 1)]


def socket_rows(node):
    rows = {}
    for index, socket in enumerate([item for item in node.inputs if getattr(item, "enabled", True)]):
        rows[socket.identifier] = index + 1
    for index, socket in enumerate([item for item in node.outputs if getattr(item, "enabled", True)]):
        rows["out:" + socket.identifier] = index + 1
    return rows


def tree_json(tree):
    nodes = []
    for node in tree.nodes:
        if node.bl_idname == 'NodeFrame':
            continue
        rows = socket_rows(node)
        nodes.append({
            "name": node.name,
            "type": node.bl_idname,
            "location": [round(node.location.x, 2), round(node.location.y, 2)],
            "size": [round(value, 2) for value in node_size(node)],
            "group": node.node_tree.name if getattr(node, "node_tree", None) else "",
            "inputs": rows,
        })
    links = []
    for link in tree.links:
        if link.from_node.bl_idname == 'NodeFrame' or link.to_node.bl_idname == 'NodeFrame':
            continue
        links.append({
            "from": link.from_node.name,
            "from_socket": link.from_socket.identifier,
            "to": link.to_node.name,
            "to_socket": link.to_socket.identifier,
        })
    return {"name": tree.name, "nodes": nodes, "links": links,
            "sockets": [item.name for item in tree.interface.items_tree
                        if item.item_type == 'SOCKET' and item.in_out == 'INPUT']}


def main():
    if BLEND is None:
        raise SystemExit("pass a .blend: --python Tools/dump_node_tree.py -- <file.blend> <out.json>")
    bpy.ops.wm.open_mainfile(filepath=BLEND)
    names = wanted_groups()
    trees = [tree for tree in bpy.data.node_groups
             if tree.bl_idname == 'GeometryNodeTree'
             and any(tree.name == name or tree.name.startswith(name) for name in names)]
    trees.sort(key=lambda tree: (len(tree.nodes), tree.name))
    say("trees:", [tree.name for tree in trees])
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump([tree_json(tree) for tree in trees], handle)
    say("wrote", OUT)
    return 0


main()
