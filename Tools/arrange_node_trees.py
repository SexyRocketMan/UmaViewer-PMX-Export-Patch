"""Tidy node trees with the Node Arrange extension, from `--background`, and report how tidy they came out.

    blender --background --factory-startup --python Tools/arrange_node_trees.py -- \
        <file.blend> [--groups "Uma Outlines" "Uma Shader" ...] [--write] [--report]

Run this after any edit that lays nodes out by hand or by script: a graph wired by code arrives as a pile, and the
next reader cannot see its shape. The layout is the extension's own (Sugiyama columns, crossing minimisation), not a
grid.

Three things a background session has to work around, each measured rather than guessed:

* the extension reads the tree from `context.space_data`, which does not exist without a window - the tree is handed
  over by patching `get_ntree` in the four modules that import it;
* it sizes a node with `node.dimensions` and a socket with its drawn position in the node editor's runtime, and
  neither exists until the tree has been **drawn**: headless every node reports (0, 0) and the layout dies on a
  division by zero. Both are estimated here (`node_size`, `socket_row_y`), so spacing is approximate;
* its `add_reroutes` setting inserts a reroute into every long link - measured on `Uma Outlines`: 69 -> 89 nodes. That
  is a larger graph for no behaviour, and it makes a second identical run produce a different file, so it is off. So
  are `stack_collapsed` and `optimize_sizes`, which change node geometry rather than place it.

What `--report` measures, and what makes a layout acceptable: **no two nodes over each other**, and **no link running
backwards** (source left of target). Both are counted per tree and printed; both are 0 on the trees this repository
has arranged.
"""
import sys

import bpy
from mathutils import Vector

#: The trees this repository ships, by the prefix each family is named with. `Uma Outline v2` is a prefix of
#: its own because the rebuilt group and its sub-groups do not carry the old family's ` | ` after "Outline" -
#: matching on `"Uma Outline |"` alone reported a file as tidy while the group a manifest names had never been
#: arranged at all.
DEFAULT_GROUPS = ("Uma Outlines", "Uma Outline v2", "Uma Outline |")


def say(*parts):
    print("[arrange]", *parts, flush=True)


def node_size(node):
    """A node's box, estimated from what it holds - `dimensions` is only set once the node has been drawn."""
    if node.bl_idname == 'NodeFrame':
        return Vector((400.0, 300.0))
    if node.bl_idname == 'NodeReroute':
        return Vector((8.0, 8.0))
    scale = max(getattr(bpy.context.preferences.system, "ui_scale", 1.0), 1e-6)
    size = node.dimensions / scale
    if size.x > 0.0 and size.y > 0.0:
        return size
    inputs = len([socket for socket in node.inputs if getattr(socket, "enabled", True)])
    outputs = len([socket for socket in node.outputs if getattr(socket, "enabled", True)])
    rows = max(inputs, outputs, 1)
    width = 260.0 if node.bl_idname == 'GeometryNodeGroup' else 200.0
    return Vector((width, 30.0 + 22.0 * rows))


def socket_row_y(socket):
    """A socket's y inside its node, estimated from its row - the drawn position is 0 for every one, headless."""
    tree = getattr(socket, "id_data", None)
    if tree is None:
        return 0.0
    for node in tree.nodes:
        for collection in (node.inputs, node.outputs):
            for index, candidate in enumerate(collection):
                if candidate.as_pointer() == socket.as_pointer():
                    return 30.0 + 22.0 * index
    return 0.0


def layout_report(tree):
    """`(nodes, overlaps, backwards)`: what a tidy graph looks like, measured with the layout's own sizes."""
    boxes = []
    for node in tree.nodes:
        if node.bl_idname == 'NodeFrame':
            continue
        size = node_size(node)
        boxes.append((node.location.x, node.location.y, node.location.x + size.x,
                      node.location.y - size.y))
    overlaps = 0
    for index, (left, top, right, bottom) in enumerate(boxes):
        for other in boxes[index + 1:]:
            if left < other[2] and other[0] < right and bottom < other[1] and other[3] < top:
                overlaps += 1
    backwards = 0
    for link in tree.links:
        if link.from_node.bl_idname == 'NodeFrame' or link.to_node.bl_idname == 'NodeFrame':
            continue
        if link.from_node.location.x > link.to_node.location.x:
            backwards += 1
    return len(boxes), overlaps, backwards


def arrange_trees(trees, margin=(60, 60)):
    """Arrange each tree in place. Returns `[(name, nodes, overlaps, backwards)]`, or None without the extension."""
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.node_arrange", default_set=True, handle_error=None)
    try:
        from bl_ext.blender_org.node_arrange import config as arrange_config
        from bl_ext.blender_org.node_arrange import utils as arrange_utils
        from bl_ext.blender_org.node_arrange.arrange import graph as arrange_graph
        from bl_ext.blender_org.node_arrange.arrange import realize as arrange_realize
        from bl_ext.blender_org.node_arrange.arrange import sugiyama as arrange
    except ImportError:
        say("Node Arrange is not installed: layouts left as they are")
        return None

    current = [None]
    for module in (arrange, arrange_graph, arrange_utils, arrange_realize):
        module.get_ntree = lambda: current[0]
    arrange_utils.dimensions = node_size
    arrange_graph.dimensions = node_size
    arrange_graph.get_socket_y = socket_row_y
    # `frame_padding()` divides by `preferences.system.ui_scale`, which a background session leaves at 0 - and it is
    # only reached when the tree carries a **frame**, so a framed tree died there while every other tree arranged.
    padding = 1.5 * (int(18 * 1.0) + 2 * 1) / 1.0
    for module in (arrange_utils, arrange_graph):
        if hasattr(module, "frame_padding"):
            module.frame_padding = lambda: padding

    settings = bpy.context.scene.na_settings
    settings.add_reroutes = False
    settings.stack_collapsed = False
    settings.optimize_sizes = False
    settings.margin = margin

    results = []
    for tree in trees:
        current[0] = tree
        arrange_config.selected = [node for node in tree.nodes if node.bl_idname != 'NodeFrame']
        arrange_config.SETTINGS = settings
        arrange_config.MARGIN = Vector((settings.margin[0], settings.margin[1])).freeze()
        try:
            arrange.sugiyama_layout(tree)
            results.append((tree.name,) + layout_report(tree))
        except Exception as error:                      # noqa: BLE001 - a layout is not worth losing a build for
            say("could not arrange %r: %s: %s" % (tree.name, type(error).__name__, error))
            import traceback
            traceback.print_exc()
            results.append((tree.name, -1, -1, -1))
        finally:
            arrange_config.reset()
    return results


def main(argv):
    path = next((argument for argument in argv if argument.lower().endswith(".blend")), None)
    names = DEFAULT_GROUPS
    if "--groups" in argv:
        names = []
        for argument in argv[argv.index("--groups") + 1:]:
            if argument.startswith("--") or argument.lower().endswith(".blend"):
                break
            names.append(argument)
    if path is None:
        raise SystemExit("pass a .blend to arrange: --python Tools/arrange_node_trees.py -- <file.blend>")
    bpy.ops.wm.open_mainfile(filepath=path)

    def matches(name):
        return any(name == item or name.startswith(item) for item in names)

    trees = [group for group in bpy.data.node_groups
             if group.bl_idname == 'GeometryNodeTree' and matches(group.name)]
    if not trees:
        say("no geometry-nodes tree matches", list(names))
        return 1
    results = arrange_trees(trees)
    if results is None:
        return 1
    for name, nodes, overlaps, backwards in results:
        say("%-36s %3d node(s), %d overlap(s), %d link(s) running backwards"
            % (name, nodes, overlaps, backwards))
    tidy = all(overlaps == 0 and backwards == 0 for _name, _nodes, overlaps, backwards in results)
    say("tidy: %s" % ("yes" if tidy else "NO"))
    if "--write" in argv:
        bpy.ops.wm.save_mainfile(filepath=path)
        say("saved", path)
    return 0 if tidy else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
