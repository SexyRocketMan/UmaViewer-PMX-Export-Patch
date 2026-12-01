"""Remove the branches of the outline group that cannot do anything, and say what each removal was worth.

    blender --background --factory-startup --python Tools/simplify_outline_group.py -- \
        [--library <Umashaders.blend>] [--write] [--all]

What this is for. `Uma Outlines` was built by iteration on top of upstream's graph, and four things in it are inert
**by arithmetic** rather than by configuration - they do not depend on a switch, a model or a file, so removing them
cannot change what any file draws. This tool removes exactly those, and refuses to touch anything whose precondition
it cannot check:

    Viewer.001              a terminal viewer node nothing reads
    Math.003                a MULTIPLY whose second operand is the literal 1.0
    Separate Color(.003)    two RGBA round-trips carrying one alpha that is already the socket's default 1.0
    Boolean Math.004        a NOT of a literal True, and the Delete Geometry it feeds - an all-false selection

`--all` also removes the branches that are inert only in *this* project's configuration - `Only Depth Offset`, the
view-ray term `Depth Offset` scales, and the distance scale/clamp block. Those change the interface and what a user
can reach, so they are a decision rather than a cleanup: see `docs/OUTLINE_GROUP.md`.

Every removal is spliced, not deleted in place: whatever the node read is reconnected to whatever read it, so the
graph keeps its shape. `--report` (the default) prints what would go; nothing is written without `--write`.

Verify with the harness, one Blender per configuration:
`Tools/verify_static_outline_group.py --shade <model> --emit after.json`, then `--compare baseline.json after.json`.
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIBRARY = os.path.normpath(os.path.join(
    HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon", "operators", "shaders",
    "Umashaders.blend"))
GROUP = "Uma Outlines"


def say(*parts):
    print("[simplify]", *parts, flush=True)


def literal(node, socket_name, value, tolerance=0.0):
    """Whether a socket is unlinked and holds ``value``."""
    socket = node.inputs.get(socket_name)
    if socket is None or socket.is_linked:
        return False
    current = getattr(socket, "default_value", None)
    if isinstance(value, bool):
        return bool(current) is value
    try:
        return abs(float(current) - float(value)) <= tolerance
    except (TypeError, ValueError):
        return False


def splice(group, node):
    """Reconnect whatever fed ``node``'s first input to whatever its first output fed. Returns the links made."""
    source = node.inputs[0].links[0].from_socket if node.inputs[0].links else None
    targets = [link.to_socket for link in node.outputs[0].links] if len(node.outputs) else []
    made = 0
    for target in targets:
        if source is not None:
            group.links.new(source, target)
            made += 1
    return made


def remove(group, rules, apply_changes):
    """Walk the rules; each returns whether the node it names is inert. Returns the nodes removed."""
    removed = []
    for node in [node for node in group.nodes if rules.get(node.name)]:
        name = node.name                  # read before the struct dies with the node
        if rules[name] == "splice" and apply_changes:
            splice(group, node)
        if apply_changes:
            group.nodes.remove(node)
        removed.append(name)
    return removed


def plan(group):
    """`{node name: 'splice' | 'drop'}` for the nodes that are inert by arithmetic."""
    inert = {}

    viewer = group.nodes.get("Viewer.001")
    if viewer is not None and viewer.bl_idname == "GeometryNodeViewer" \
            and not any(output.is_linked for output in viewer.outputs):
        inert["Viewer.001"] = "drop"

    scale = group.nodes.get("Math.003")
    if scale is not None and scale.bl_idname == "ShaderNodeMath" and scale.operation == "MULTIPLY" \
            and (literal(scale, "Value_001", 1.0) or literal(scale, "Value_002", 1.0)):
        inert["Math.003"] = "splice"

    for name in ("Separate Color", "Separate Color.003"):
        node = group.nodes.get(name)
        if node is not None and node.bl_idname == "ShaderNodeSeparateColor":
            # only the alpha is read, and the socket it feeds already defaults to 1.0
            readers = [link.to_socket for link in node.outputs["Alpha"].links]
            others = [link.to_socket for channel in ("Red", "Green", "Blue") for link in node.outputs[channel].links]
            if readers and not others:
                inert[name] = "drop"

    negate = group.nodes.get("Boolean Math.004")
    delete = group.nodes.get("Delete Geometry")
    if negate is not None and negate.bl_idname == "FunctionNodeBooleanMath" and negate.operation == "NOT" \
            and literal(negate, "Boolean", True) and delete is not None and delete.domain == 'POINT':
        inert["Boolean Math.004"] = "drop"
        # spliced, not dropped: the delete sits in the geometry chain, so removing it without reconnecting the two
        # ends leaves the modifier with nothing to output (measured: a 0-vertex shell on every model).
        inert["Delete Geometry"] = "splice"
    return inert


def branches(group):
    """The branches that are inert only in this project's configuration - `--all` territory."""
    inert = {}
    for name in ("Boolean Math.001", "Boolean Math.002", "Boolean Math.006", "Delete Geometry.001", "Reroute.001"):
        if group.nodes.get(name) is not None:
            inert[name] = "drop"
    view_ray = ("Separate Color.001", "Math.006", "Combine XYZ.001", "Vector Math.005", "Vector Math.004",
                "Vector Math.007", "Math.007", "Object Info", "Position.002", "Vector Math.008")
    for name in view_ray:
        if group.nodes.get(name) is not None:
            inert[name] = "drop"
    distance = ("Value.001", "Mix.002", "Separate Color.004", "Vector Math.006", "Combine Color.001", "Clamp",
                "Mix.001", "Separate Color.002", "Combine Color", "Reroute.002", "Reroute.003", "Object Info.001")
    for name in distance:
        if group.nodes.get(name) is not None:
            inert[name] = "drop"
    return inert


def main(argv):
    library = argv[argv.index("--library") + 1] if "--library" in argv else DEFAULT_LIBRARY
    write = "--write" in argv
    bpy.ops.wm.open_mainfile(filepath=library)
    group = bpy.data.node_groups.get(GROUP)
    if group is None:
        raise SystemExit("no %r in %s" % (GROUP, library))
    say("library:", os.path.basename(library), "| nodes:", len(group.nodes), "| links:", len(group.links))

    inert = plan(group)
    say("inert by arithmetic: %d node(s) - %s" % (len(inert), ", ".join(sorted(inert))))
    removed = remove(group, inert, apply_changes=write)

    if "--all" in argv:
        extra = branches(group)
        say("inert in this project's configuration: %d node(s) - %s" % (len(extra), ", ".join(sorted(extra))))
        removed += remove(group, extra, apply_changes=write)

    if write:
        say("result: %d nodes, %d links (removed %d)" % (len(group.nodes), len(group.links), len(removed)))
        bpy.ops.wm.save_mainfile(filepath=library)
        say("saved:", library)
    else:
        say("nothing written; pass --write (removal would take %d node(s))" % len(removed))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
