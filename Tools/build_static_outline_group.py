"""Build the outline group's two mechanisms into the library itself, as sub-groups, so nothing is injected per model.

    blender --background --factory-startup --python Tools/build_static_outline_group.py -- \
        [--library <Umashaders.blend>] [--write] [--arrange] [--selftest]

Why this exists. The add-on wires the cutout and the exported outline normal set by **injecting nodes into a
per-character copy** of `Uma Outlines` (25 nodes, measured on a shaded 1038/26: 67 -> 92). That is what makes the
group impossible to hand to anyone who does not run the add-on, and it is why the copy exists at all. Everything
injected has a fixed shape; the only things that vary per model are *values* - which the modifier's own inputs can
carry - and *data* - the mesh attributes and the material slots, which a `.blend` was never able to ship anyway.

So this script moves the mechanism into the library, behind four interface switches, and splits it into three
sub-groups so the top level stays readable:

    Uma Outline | Cutout            delete the shell's faces on a blended material, then set the shell's material
                                    slot per face from `uma_shell_slot`
    Uma Outline | Exported Offset   the exported set's offset: drop zero-width faces, then push along
                                    `UV4`/`_UV4` x width x Thickness x 0.03
      Uma Outline | Direction         UV4/_UV4 -> a unit direction (MMD axes mapped to Blender's)
      Uma Outline | Width             `UMA_OutlineWidth`.y x Thickness x 0.03, and the zero-width test

The four switches default to **off**, which is the shipped look: a file that is shaded with nothing configured draws
what upstream drew. The add-on turns them on and writes the attributes; a user who adds the modifier by hand gets the
old outline until they say otherwise.

Idempotent: the edit is undone from its own wiring before it is redone, so a second run rewires the same two places
and produces the same graph. `--selftest` runs the build twice and requires the second run to change nothing.
"""
import hashlib
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIBRARY = os.path.normpath(os.path.join(
    HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon", "operators", "shaders",
    "Umashaders.blend"))

GROUP = "Uma Outlines"
CUTOUT_GROUP = "Uma Outline | Cutout"
OFFSET_GROUP = "Uma Outline | Exported Offset"
DIRECTION_GROUP = "Uma Outline | Direction"
WIDTH_GROUP = "Uma Outline | Width"
SUBGROUPS = (CUTOUT_GROUP, OFFSET_GROUP, DIRECTION_GROUP, WIDTH_GROUP)

CUT_SWITCH = "Cut Shell At Material Cutouts"
NOSHELL_SWITCH = "No Shell On Transparent Materials"
NORMALS_SWITCH = "Use Exported Outline Normals"
WIDTH_SWITCH = "Use Exported Width"
SWITCHES = (CUT_SWITCH, NOSHELL_SWITCH, NORMALS_SWITCH, WIDTH_SWITCH)

#: What the add-on writes per model, and what these nodes read. Named in one place because the two repositories have
#: to agree on them: `operators/Umashader.py` is the other end.
SHELL_SLOT_ATTRIBUTE = "uma_shell_slot"
WIDTH_ATTRIBUTE = "UMA_OutlineWidth"
NORMAL_LAYER = "UV4"
NORMAL_LAYER_ZW = "_UV4"
NO_SHELL_SLOT = -1
OFFSET_SCALE = 0.03

#: Marks the built group, so a second run can tell "already built" from "shipped".
MARKER = "uma_static_mechanisms"
#: The phrase the mechanism is labelled with inside a saved file, and the property it is stamped into - the same pair
#: the add-on's injected wiring used (`Umashader.CUTOUT_NOTE` / `CUTOUT_NOTE_PROPERTY`), so one search finds it.
NOTE = "outline transparent section fix"
NOTE_PROPERTY = "uma_note"


def say(*parts):
    print("[static]", *parts, flush=True)


def new_group(name, modifier=False):
    """A fresh geometry-nodes group with the sockets `name` needs, replacing any previous build of it.

    `modifier` marks the group as one a GeometryNodes modifier can wear (`is_modifier`), which is the flag the Geometry
    Nodes editor's group picker lists. A script-made group defaults to **False**, so a built shell that is not marked
    works when the add-on assigns it to a modifier and cannot be opened by a user - `Uma Outline v2` shipped that way.
    Only the group that *is* the shell takes the mark: the sub-groups are reached by tabbing into it, and the ones
    `Uma Outlines` nests are unmarked too.
    """
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    group = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    group.is_modifier = bool(modifier)
    return group


def sockets(group, inputs, outputs):
    for name, kind, default in inputs:
        item = group.interface.new_socket(name, in_out='INPUT', socket_type=kind)
        if default is not None:
            item.default_value = default
    for name, kind in outputs:
        group.interface.new_socket(name, in_out='OUTPUT', socket_type=kind)


def add(nodes, bl_idname, name, label=None, location=(0.0, 0.0)):
    node = nodes.new(bl_idname)
    node.name = name
    if label:
        node.label = label
    node.location = location
    return node


def named_attribute(nodes, name, attribute, data_type, location, note=None):
    """An `Input Named Attribute` node, named with one of the marks the containment step leaves alone.

    `contain_outline` repoints every attribute-reading node in the group it is handed - recursing into nested groups
    - except the ones whose names start with `UMA_Cutout` or `UMA_OutlineNormals`. A reader named anything else is
    silently redirected to the width attribute, which reads 0 into an INT slot test and turns the direction into a
    width. Every reader in these sub-groups therefore carries a mark.
    """
    node = add(nodes, "GeometryNodeInputNamedAttribute", name, note or attribute, location)
    node.data_type = data_type
    node.inputs["Name"].default_value = attribute
    return node


def build_direction():
    """`UV4`/`_UV4` -> the exported set, or the mesh's own normal, chosen by a switch."""
    group = new_group(DIRECTION_GROUP)
    sockets(group, [("Use Exported Set", 'NodeSocketBool', False),
                    ("Shipped Normal", 'NodeSocketVector', None)],
            [("Direction", 'NodeSocketVector')])
    nodes, links = group.nodes, group.links
    group_in = add(nodes, "NodeGroupInput", "Group Input", location=(-1200.0, 0.0))
    group_out = add(nodes, "NodeGroupOutput", "Group Output", location=(800.0, 0.0))

    xy = named_attribute(nodes, "UMA_OutlineNormals XY", NORMAL_LAYER, 'FLOAT_VECTOR', (-1000.0, 200.0),
                    "%s: x, y" % NORMAL_LAYER)
    z = named_attribute(nodes, "UMA_OutlineNormals Z", NORMAL_LAYER_ZW, 'FLOAT_VECTOR', (-1000.0, 40.0),
                    "%s: x is z" % NORMAL_LAYER_ZW)
    split_xy = add(nodes, "ShaderNodeSeparateXYZ", "Split XY", location=(-800.0, 220.0))
    split_z = add(nodes, "ShaderNodeSeparateXYZ", "Split Z", location=(-800.0, 20.0))
    links.new(xy.outputs["Attribute"], split_xy.inputs["Vector"])
    links.new(z.outputs["Attribute"], split_z.inputs["Vector"])
    # The pmx stores the set in MMD's axes and the importer bakes the MMD -> Blender conversion into the geometry
    # only, so a UV layer arrives untouched: measured on a real round trip, (x, y, z) -> (-x, -z, y) puts the set back
    # onto the mesh's normals (median 7.4 degrees, against 56, 97 and 173 for the candidates that leave an axis alone).
    negate_x = add(nodes, "ShaderNodeMath", "Negate X", "MMD x -> Blender -x", (-600.0, 260.0))
    negate_x.operation = 'MULTIPLY'
    negate_x.inputs[1].default_value = -1.0
    negate_z = add(nodes, "ShaderNodeMath", "Negate Z", "MMD z -> Blender -y", (-600.0, 60.0))
    negate_z.operation = 'MULTIPLY'
    negate_z.inputs[1].default_value = -1.0
    links.new(split_xy.outputs["X"], negate_x.inputs[0])
    links.new(split_z.outputs["X"], negate_z.inputs[0])
    combine = add(nodes, "ShaderNodeCombineXYZ", "Combine", "the set, back as one direction", (-400.0, 160.0))
    links.new(negate_x.outputs[0], combine.inputs["X"])
    links.new(negate_z.outputs[0], combine.inputs["Y"])
    links.new(split_xy.outputs["Y"], combine.inputs["Z"])
    normalise = add(nodes, "ShaderNodeVectorMath", "Normalise", "a direction, whatever the export's rounding",
                    (-200.0, 160.0))
    normalise.operation = 'NORMALIZE'
    links.new(combine.outputs["Vector"], normalise.inputs[0])

    choose = add(nodes, "GeometryNodeSwitch", "Choose", "the exported set, or the mesh's own normal", (200.0, 0.0))
    choose.input_type = 'VECTOR'
    links.new(group_in.outputs["Use Exported Set"], choose.inputs["Switch"])
    links.new(group_in.outputs["Shipped Normal"], choose.inputs["False"])
    links.new(normalise.outputs["Vector"], choose.inputs["True"])
    links.new(choose.outputs[0], group_out.inputs["Direction"])
    return group


def build_width():
    """`UMA_OutlineWidth`.y x Thickness x 0.03, and the zero-width test the drop gate needs."""
    group = new_group(WIDTH_GROUP)
    sockets(group, [("Thickness", 'NodeSocketFloat', 0.1),
                    ("Use Exported Width", 'NodeSocketBool', False)],
            [("Distance", 'NodeSocketFloat'), ("No Width", 'NodeSocketBool')])
    nodes, links = group.nodes, group.links
    group_in = add(nodes, "NodeGroupInput", "Group Input", location=(-1000.0, 0.0))
    group_out = add(nodes, "NodeGroupOutput", "Group Output", location=(800.0, 0.0))

    width = named_attribute(nodes, "UMA_OutlineNormals Width", WIDTH_ATTRIBUTE, 'FLOAT_VECTOR', (-800.0, 200.0),
                    "%s: y" % WIDTH_ATTRIBUTE)
    split = add(nodes, "ShaderNodeSeparateXYZ", "Split Width", location=(-600.0, 200.0))
    links.new(width.outputs["Attribute"], split.inputs["Vector"])
    # A model with no width attribute reads (0, 0, 0) here, which would drop every shell face through the gate below -
    # so the switch picks a neutral 1.0 instead, which is the line such a model used to get.
    choose = add(nodes, "GeometryNodeSwitch", "Use Exported Width", "no attribute: a neutral 1.0", (-400.0, 200.0))
    choose.input_type = 'FLOAT'
    choose.inputs["False"].default_value = 1.0
    links.new(group_in.outputs["Use Exported Width"], choose.inputs["Switch"])
    links.new(split.outputs["Y"], choose.inputs["True"])

    scale = add(nodes, "ShaderNodeMath", "Scale", "width x Thickness", (-200.0, 240.0))
    scale.operation = 'MULTIPLY'
    links.new(choose.outputs[0], scale.inputs[0])
    links.new(group_in.outputs["Thickness"], scale.inputs[1])
    distance = add(nodes, "ShaderNodeMath", "Distance", "x %g" % OFFSET_SCALE, (0.0, 240.0))
    distance.operation = 'MULTIPLY'
    links.new(scale.outputs[0], distance.inputs[0])
    distance.inputs[1].default_value = OFFSET_SCALE

    no_width = add(nodes, "ShaderNodeMath", "No Width", "width is 0: this face is not part of a shell", (-200.0, 40.0))
    no_width.operation = 'LESS_THAN'
    links.new(choose.outputs[0], no_width.inputs[0])
    no_width.inputs[1].default_value = 1e-6

    links.new(distance.outputs[0], group_out.inputs["Distance"])
    links.new(no_width.outputs[0], group_out.inputs["No Width"])
    return group


def build_offset():
    """The exported set's offset as one stage: drop the zero-width faces and hand `Set Position` its offset."""
    group = new_group(OFFSET_GROUP)
    sockets(group, [("Geometry", 'NodeSocketGeometry', None),
                    ("Shipped Offset", 'NodeSocketVector', None),
                    ("Shipped Normal", 'NodeSocketVector', None),
                    ("Thickness", 'NodeSocketFloat', 0.1),
                    ("Use Exported Set", 'NodeSocketBool', False),
                    ("Use Exported Width", 'NodeSocketBool', False)],
            [("Geometry", 'NodeSocketGeometry'), ("Offset", 'NodeSocketVector')])
    nodes, links = group.nodes, group.links
    group_in = add(nodes, "NodeGroupInput", "Group Input", location=(-1200.0, 0.0))
    group_out = add(nodes, "NodeGroupOutput", "Group Output", location=(1000.0, 0.0))

    width = add(nodes, "GeometryNodeGroup", "Width", "width x Thickness x %g" % OFFSET_SCALE, (-1000.0, 320.0))
    width.node_tree = bpy.data.node_groups[WIDTH_GROUP]
    links.new(group_in.outputs["Thickness"], width.inputs["Thickness"])
    links.new(group_in.outputs["Use Exported Width"], width.inputs["Use Exported Width"])

    direction = add(nodes, "GeometryNodeGroup", "Direction", "the exported set, or the mesh's own normal",
                    (-1000.0, 60.0))
    direction.node_tree = bpy.data.node_groups[DIRECTION_GROUP]
    links.new(group_in.outputs["Use Exported Set"], direction.inputs["Use Exported Set"])
    links.new(group_in.outputs["Shipped Normal"], direction.inputs["Shipped Normal"])

    push = add(nodes, "ShaderNodeVectorMath", "Offset", "the exported set, scaled by the game's width", (-700.0, 160.0))
    push.operation = 'MULTIPLY'
    links.new(direction.outputs["Direction"], push.inputs[0])
    links.new(width.outputs["Distance"], push.inputs[1])

    choose = add(nodes, "GeometryNodeSwitch", "Whole Offset", "ours, or the library's own sum", (-400.0, 100.0))
    choose.input_type = 'VECTOR'
    links.new(group_in.outputs["Use Exported Set"], choose.inputs["Switch"])
    links.new(group_in.outputs["Shipped Offset"], choose.inputs["False"])
    links.new(push.outputs["Vector"], choose.inputs["True"])
    links.new(choose.outputs[0], group_out.inputs["Offset"])

    both = add(nodes, "FunctionNodeBooleanMath", "Drop Gate", "only while the exported set is in use", (-700.0, -220.0))
    both.operation = 'AND'
    links.new(width.outputs["No Width"], both.inputs[0])
    links.new(group_in.outputs["Use Exported Set"], both.inputs[1])
    delete = add(nodes, "GeometryNodeDeleteGeometry", "Drop Empty", "faces with no width are not part of a shell",
                 (-500.0, -160.0))
    delete.domain = 'FACE'
    delete.mode = 'ALL'
    links.new(group_in.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(both.outputs[0], delete.inputs["Selection"])
    links.new(delete.outputs[0], group_out.inputs["Geometry"])
    return group


def build_cutout():
    """No shell over a blended material, and the shell's own material slot read per face."""
    group = new_group(CUTOUT_GROUP)
    sockets(group, [("Geometry", 'NodeSocketGeometry', None),
                    ("Cut At Cutouts", 'NodeSocketBool', False),
                    ("No Shell On Blend", 'NodeSocketBool', False)],
            [("Geometry", 'NodeSocketGeometry')])
    nodes, links = group.nodes, group.links
    group_in = add(nodes, "NodeGroupInput", "Group Input", location=(-1000.0, 0.0))
    group_out = add(nodes, "NodeGroupOutput", "Group Output", location=(700.0, 0.0))

    slots = named_attribute(nodes, "UMA_Cutout Slots", SHELL_SLOT_ATTRIBUTE, 'INT', (-800.0, 60.0),
                    "%s: a slot per face" % SHELL_SLOT_ATTRIBUTE)
    transparent = add(nodes, "FunctionNodeCompare", "UMA_Cutout NoShell Test", "%d means this face's material is blended"
                      % NO_SHELL_SLOT, (-600.0, -160.0))
    transparent.data_type = 'INT'
    transparent.operation = 'EQUAL'
    transparent.inputs["B"].default_value = NO_SHELL_SLOT
    links.new(slots.outputs["Attribute"], transparent.inputs["A"])
    # A `MULTIPLY`, not a boolean `AND`: the same answer, and the shape the injected wiring uses, so one reader (and
    # one gate) sees the same mechanism whichever route built it.
    gate = add(nodes, "ShaderNodeMath", "UMA_Cutout NoShell Switch", "the switch: 0 puts every face back in the shell",
               (-400.0, -160.0))
    gate.operation = 'MULTIPLY'
    links.new(transparent.outputs[0], gate.inputs[0])
    links.new(group_in.outputs["No Shell On Blend"], gate.inputs[1])
    # Before `Flip Faces`, on the geometry the shell is built from: a hull over a blended part is not a line, it is
    # what you see through the part, so those faces leave the shell rather than being cut.
    delete = add(nodes, "GeometryNodeDeleteGeometry", "UMA_Cutout NoShell", "a blended material gets no shell at all",
                 (-200.0, -60.0))
    delete.domain = 'FACE'
    delete.mode = 'ALL'
    links.new(group_in.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(gate.outputs[0], delete.inputs["Selection"])

    set_slot = add(nodes, "GeometryNodeSetMaterialIndex", "UMA_Cutout Slot",
                   "the shell's material, read per face from the attribute", (200.0, 60.0))
    links.new(delete.outputs[0], set_slot.inputs["Geometry"])
    links.new(slots.outputs["Attribute"], set_slot.inputs["Material Index"])
    links.new(group_in.outputs["Cut At Cutouts"], set_slot.inputs["Selection"])
    links.new(set_slot.outputs[0], group_out.inputs["Geometry"])
    group[NOTE_PROPERTY] = "%s: the cut lives in this group" % NOTE
    return group


def frame_the_cutout():
    """Put the cutout's nodes in a labelled frame - after the layout, because the arranger cannot place a framed tree.

    The frame is the label a future reader searches for in the file they have open; the property stamped by `build` is
    the same phrase for a reader who would rather grep. Both say what the add-on's injected wiring said, so one search
    finds the mechanism whichever route built it.
    """
    sys.path.insert(0, HERE)
    from arrange_node_trees import node_size
    group = bpy.data.node_groups[CUTOUT_GROUP]
    nodes = [node for node in group.nodes if node.bl_idname != 'NodeFrame']
    if not nodes:
        return None
    frame = group.nodes.new("NodeFrame")
    frame.name = "%s: cutout" % NOTE
    frame.label = "Uma Outline | Cutout"
    left = min(node.location.x for node in nodes) - 40.0
    top = max(node.location.y for node in nodes) + 60.0
    right = max(node.location.x + node_size(node)[0] for node in nodes) + 40.0
    bottom = min(node.location.y - node_size(node)[1] for node in nodes) - 40.0
    frame.location = (left, top)
    frame.width = max(right - left, 100.0)
    frame.height = max(top - bottom, 100.0)
    for node in nodes:
        node.parent = frame
    return frame


# --- the edit to `Uma Outlines` -------------------------------------------------------------------------------

def find_one(group, bl_idname, prefer=None):
    candidates = [node for node in group.nodes if node.bl_idname == bl_idname]
    if prefer:
        candidates.sort(key=lambda node: 0 if prefer in node.name else 1)
    return candidates[0] if candidates else None


def restore(group):
    """Undo a previous build: put the shipped links back and drop the group instances. Returns what it removed."""
    removed = []
    position = find_one(group, 'GeometryNodeSetPosition', prefer="Set Position.001")
    for node in [node for node in group.nodes
                 if node.bl_idname == 'GeometryNodeGroup' and node.node_tree is not None
                 and node.node_tree.name in SUBGROUPS]:
        upstream = node.inputs["Geometry"].links[0].from_socket if node.inputs["Geometry"].links else None
        downstream = [link.to_socket for link in node.outputs["Geometry"].links]
        shipped = None
        if "Shipped Offset" in node.inputs and node.inputs["Shipped Offset"].links:
            shipped = node.inputs["Shipped Offset"].links[0].from_socket
        name = node.name
        group.nodes.remove(node)
        if position is not None and shipped is not None:
            # the offset stage: the shell's own `Set Position` gets its geometry and the library's sum back
            for link in list(position.inputs["Geometry"].links) + list(position.inputs["Offset"].links):
                group.links.remove(link)
            if upstream is not None:
                group.links.new(upstream, position.inputs["Geometry"])
            group.links.new(shipped, position.inputs["Offset"])
        else:
            # the cutout stage: `Flip Faces` takes whatever the stage took, less the faces it deleted
            for target in downstream:
                if upstream is not None:
                    group.links.new(upstream, target)
        removed.append(name)
    for name in SUBGROUPS:
        old = bpy.data.node_groups.get(name)
        if old is not None:
            bpy.data.node_groups.remove(old)
            removed.append(name)
    for name in SWITCHES:
        item = next((entry for entry in group.interface.items_tree
                     if entry.item_type == 'SOCKET' and entry.name == name), None)
        if item is not None:
            group.interface.remove(item)
            removed.append(name)
    return removed


def group_input_for(group):
    """A Group Input node whose outputs include every switch, and the switch sockets."""
    sources = {}
    for name in SWITCHES:
        found = None
        for node in group.nodes:
            if node.type == 'GROUP_INPUT' and name in node.outputs:
                found = node.outputs[name]
                break
        if found is None:
            node = group.nodes.new("NodeGroupInput")
            node.name = "Uma Static Switches"
            node.location = (-2400.0, -1400.0)
            found = node.outputs[name]
        sources[name] = found
    return sources


def build(library_path, write=False, arrange=False):
    bpy.ops.wm.open_mainfile(filepath=library_path)
    group = bpy.data.node_groups.get(GROUP)
    if group is None:
        raise RuntimeError("%r not found in %s" % (GROUP, library_path))
    say("library:", os.path.basename(library_path), "| group:", group.name, len(group.nodes), "nodes")

    removed = restore(group)
    if removed:
        say("undone first:", ", ".join(removed))

    for item in SWITCHES:
        group.interface.new_socket(item, in_out='INPUT', socket_type='NodeSocketBool').default_value = False

    build_direction()
    build_width()
    build_offset()
    build_cutout()
    say("sub-groups:", ", ".join("%s(%d)" % (name, len(bpy.data.node_groups[name].nodes)) for name in SUBGROUPS))

    position = find_one(group, 'GeometryNodeSetPosition', prefer="Set Position.001")
    if position is None:
        raise RuntimeError("no Set Position in %r: this is not the shipped outline group" % GROUP)
    if not position.inputs["Geometry"].links or not position.inputs["Offset"].links:
        raise RuntimeError("the shell's Set Position is not fed the way the shipped group feeds it")
    shipped_geometry = position.inputs["Geometry"].links[0].from_socket
    shipped_offset = position.inputs["Offset"].links[0].from_socket
    normal_node = next((node for node in group.nodes if node.type == 'INPUT_NORMAL'), None)
    if normal_node is None:
        raise RuntimeError("no Normal input in %r: this is not the shipped outline group" % GROUP)
    sources = group_input_for(group)
    thickness = next((node.outputs["Thickness"] for node in group.nodes
                      if node.type == 'GROUP_INPUT' and "Thickness" in node.outputs), None)

    for link in list(position.inputs["Geometry"].links) + list(position.inputs["Offset"].links):
        group.links.remove(link)
    offset_node = add(group.nodes, "GeometryNodeGroup", "Uma Exported Offset",
                      "the exported outline normal set, as its own stage",
                      (position.location.x - 400.0, position.location.y))
    offset_node.node_tree = bpy.data.node_groups[OFFSET_GROUP]
    group.links.new(shipped_geometry, offset_node.inputs["Geometry"])
    group.links.new(shipped_offset, offset_node.inputs["Shipped Offset"])
    group.links.new(normal_node.outputs[0], offset_node.inputs["Shipped Normal"])
    if thickness is not None:
        group.links.new(thickness, offset_node.inputs["Thickness"])
    group.links.new(sources[NORMALS_SWITCH], offset_node.inputs["Use Exported Set"])
    group.links.new(sources[WIDTH_SWITCH], offset_node.inputs["Use Exported Width"])
    group.links.new(offset_node.outputs["Geometry"], position.inputs["Geometry"])
    group.links.new(offset_node.outputs["Offset"], position.inputs["Offset"])

    set_material = find_one(group, 'GeometryNodeSetMaterial')
    flip = find_one(group, 'GeometryNodeFlipFaces')
    if set_material is None or flip is None:
        raise RuntimeError("no Set Material feeding a Flip Faces: this is not the shipped shell")
    cutout_node = add(group.nodes, "GeometryNodeGroup", "Uma Outline Cutout",
                      "the shell's cut and its material, read per face", (set_material.location.x + 300.0,
                                                                          set_material.location.y - 300.0))
    cutout_node.node_tree = bpy.data.node_groups[CUTOUT_GROUP]
    for link in list(flip.inputs[0].links):
        group.links.remove(link)
    group.links.new(set_material.outputs[0], cutout_node.inputs["Geometry"])
    group.links.new(cutout_node.outputs[0], flip.inputs[0])
    group.links.new(sources[CUT_SWITCH], cutout_node.inputs["Cut At Cutouts"])
    group.links.new(sources[NOSHELL_SWITCH], cutout_node.inputs["No Shell On Blend"])

    group[MARKER] = 1
    group[NOTE_PROPERTY] = "%s: the cut and the exported set live in this group" % NOTE
    for name in SUBGROUPS:
        bpy.data.node_groups[name][NOTE_PROPERTY] = "%s: %s" % (NOTE, name)
    describe(group)

    if arrange:
        arrange_trees([group] + [bpy.data.node_groups[name] for name in SUBGROUPS])
        frame_the_cutout()
    if write:
        bpy.ops.wm.save_mainfile(filepath=library_path)
        say("saved:", library_path)
    return group


def describe(group):
    say("result: %d nodes, %d links, %d sockets" % (len(group.nodes), len(group.links),
                                                    len([item for item in group.interface.items_tree
                                                         if item.item_type == 'SOCKET'])))
    for name in SUBGROUPS:
        sub = bpy.data.node_groups[name]
        say("  %-32s %2d nodes %2d links" % (name, len(sub.nodes), len(sub.links)))




def arrange_trees(trees):
    """Arrange the trees with the shared tool; see `Tools/arrange_node_trees.py` for what a background run has to
    work around (no window, no drawn node sizes, and reroute insertion that would grow the graph)."""
    sys.path.insert(0, HERE)
    import arrange_node_trees
    results = arrange_node_trees.arrange_trees(trees)
    if results is None:
        return False
    for name, nodes, overlaps, backwards in results:
        say("arranged: %-34s %3d node(s), %d overlap(s), %d link(s) running backwards"
            % (name, nodes, overlaps, backwards))
    return all(overlaps == 0 and backwards == 0 for _name, _nodes, overlaps, backwards in results)
def graph_signature(group):
    """A stable hash of the graph, so "the second build changed nothing" is a measurement."""
    parts = []
    for node in sorted(group.nodes, key=lambda node: node.name):
        tree = getattr(node, "node_tree", None)
        parts.append("%s:%s:%s" % (node.name, node.bl_idname, tree.name if tree is not None else ""))
    for link in sorted(group.links, key=lambda link: (link.from_node.name, link.from_socket.name,
                                                      link.to_node.name, link.to_socket.name)):
        parts.append("%s.%s>%s.%s" % (link.from_node.name, link.from_socket.name,
                                      link.to_node.name, link.to_socket.name))
    for item in group.interface.items_tree:
        if item.item_type == 'SOCKET':
            parts.append("%s:%s:%s" % (item.in_out, item.name, item.socket_type))
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def main(argv):
    library = DEFAULT_LIBRARY
    if "--library" in argv:
        library = argv[argv.index("--library") + 1]
    write = "--write" in argv
    arrange = "--arrange" in argv
    if not os.path.exists(library):
        raise SystemExit("no library at %s" % library)

    group = build(library, write=write, arrange=arrange)
    first = graph_signature(group)
    say("signature:", first[:16])

    if "--selftest" in argv:
        say("selftest: building the same library a second time")
        second_group = build(library, write=False, arrange=False)
        second = graph_signature(second_group)
        same = first == second
        say("selftest %s: %s vs %s" % ("ok" if same else "FAILED", first[:16], second[:16]))
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))


