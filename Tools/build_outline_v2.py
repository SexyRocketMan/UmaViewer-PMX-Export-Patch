"""Build `Uma Outline v2` from scratch: the job only, with the two mechanisms behind four switches.

    blender --background --factory-startup --python Tools/build_outline_v2.py -- [--library <blend>] [--write] [--arrange]

Why a second group and not an edit. `Uma Outlines` reached 65 nodes by iteration on upstream's graph; ~45 of them
either compute a constant (`Only Depth Offset`, the view ray at `Depth Offset` 0, the distance scale/clamp block), read
the interface fourteen times, or are dead (a viewer tap, a `NOT` of a literal). `docs/OUTLINE_GROUP.md` has the census.
The manifest names the group it uses, so a rebuild can ship **beside** the old one and switching is one string in
`operators/shaders/umashader-0.2.6.json` - and switching back is the same string, which is what makes this safe to try.

What v2 keeps, and why each one is a measurement rather than a habit:

* the shell is the mesh welded, displaced, flipped, and joined with the model **as an instance** - that shape is what
  the Blender 5.3 Edit-Mode crash note depends on;
* the offset is `direction x width x Thickness x scale`, where `direction` is the exported set or the mesh normal and
  `width` is the game's per-corner width;
* `scale` is **0.03 with the exported set** and **0.001 without it**. The second number is upstream's, and it is here
  because a model exported before the set existed draws a visibly thinner line (measured: 30x) - reproducing that is
  the difference between "a new group" and "a new look for old models";
* faces whose width is 0 are dropped, but only while the exported set is in play, so a model with no width attribute can
  never be dropped;
* every attribute reader carries a `UMA_OutlineNormals` / `UMA_Cutout` mark, because `contain_outline` repoints the
  unmarked ones.

What it drops: `Camera`, `Depth Offset`, `Only Depth Offset`, `Enable Distance Scaling`, `Enable Distance Clamp`,
`Min`/`Max Distance Size`, the `Face` object input, the unused `Value` socket, and thirteen of the fourteen
`Group Input` nodes. Sixteen interface sockets become seven.
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import build_static_outline_group as base            # noqa: E402  (the shared constants and node helpers)

DEFAULT_LIBRARY = base.DEFAULT_LIBRARY
GROUP = "Uma Outline v2"
CUTOUT_GROUP = "Uma Outline v2 | Cutout"
OFFSET_GROUP = "Uma Outline v2 | Offset"
DIRECTION_GROUP = "Uma Outline v2 | Direction"
TREES = (GROUP, CUTOUT_GROUP, OFFSET_GROUP, DIRECTION_GROUP)

#: The offset scale with the exported set, and upstream's own without it - `Normal x 0.001 x (Thickness + Thickness)`
#: at the shipped `Depth Offset` of 0, which is `Thickness x 0.002` and is what a model without the set draws today.
SCALE_EXPORTED = base.OFFSET_SCALE                    # 0.03
SCALE_SHIPPED = 0.002
#: The library's own `Thickness` default, which is what `contain_outline` writes anyway.
THICKNESS = 0.1


def say(*parts):
    print("[v2]", *parts, flush=True)


def build_direction():
    """`UV4`/`_UV4` -> the exported set, or the mesh's own normal, chosen by a switch."""
    group = base.new_group(DIRECTION_GROUP)
    base.sockets(group, [("Use Exported Set", 'NodeSocketBool', False),
                         ("Shipped Normal", 'NodeSocketVector', None)],
                 [("Direction", 'NodeSocketVector')])
    nodes, links = group.nodes, group.links
    group_in = base.add(nodes, "NodeGroupInput", "Group Input", location=(-1000.0, 0.0))
    group_out = base.add(nodes, "NodeGroupOutput", "Group Output", location=(700.0, 0.0))
    xy = base.named_attribute(nodes, "UMA_OutlineNormals XY", base.NORMAL_LAYER, 'FLOAT_VECTOR', (-800.0, 200.0),
                              "%s: x, y" % base.NORMAL_LAYER)
    z = base.named_attribute(nodes, "UMA_OutlineNormals Z", base.NORMAL_LAYER_ZW, 'FLOAT_VECTOR', (-800.0, 20.0),
                             "%s: x is z" % base.NORMAL_LAYER_ZW)
    split_xy = base.add(nodes, "ShaderNodeSeparateXYZ", "Split XY", location=(-600.0, 220.0))
    split_z = base.add(nodes, "ShaderNodeSeparateXYZ", "Split Z", location=(-600.0, 20.0))
    links.new(xy.outputs["Attribute"], split_xy.inputs["Vector"])
    links.new(z.outputs["Attribute"], split_z.inputs["Vector"])
    negate_x = base.add(nodes, "ShaderNodeMath", "Axis X", "MMD x -> -x", (-400.0, 260.0))
    negate_x.operation = 'MULTIPLY'
    negate_x.inputs[1].default_value = -1.0
    negate_y = base.add(nodes, "ShaderNodeMath", "Axis Y", "MMD z -> -y", (-400.0, 60.0))
    negate_y.operation = 'MULTIPLY'
    negate_y.inputs[1].default_value = -1.0
    links.new(split_xy.outputs["X"], negate_x.inputs[0])
    links.new(split_z.outputs["X"], negate_y.inputs[0])
    combine = base.add(nodes, "ShaderNodeCombineXYZ", "Axis Swap", "MMD (x,y,z) -> (-x,-z,y)", (-200.0, 160.0))
    links.new(negate_x.outputs[0], combine.inputs["X"])
    links.new(negate_y.outputs[0], combine.inputs["Y"])
    links.new(split_xy.outputs["Y"], combine.inputs["Z"])
    normalise = base.add(nodes, "ShaderNodeVectorMath", "Unit Length", location=(0.0, 160.0))
    normalise.operation = 'NORMALIZE'
    links.new(combine.outputs["Vector"], normalise.inputs[0])
    choose = base.add(nodes, "GeometryNodeSwitch", "Direction Source", "exported or mesh normal", (300.0, 0.0))
    choose.input_type = 'VECTOR'
    links.new(group_in.outputs["Use Exported Set"], choose.inputs["Switch"])
    links.new(group_in.outputs["Shipped Normal"], choose.inputs["False"])
    links.new(normalise.outputs["Vector"], choose.inputs["True"])
    links.new(choose.outputs[0], group_out.inputs["Direction"])
    return group


def build_offset():
    """The displacement as one stage: drop the faces with no width, then push the rest along the direction."""
    group = base.new_group(OFFSET_GROUP)
    base.sockets(group, [("Geometry", 'NodeSocketGeometry', None),
                         ("Thickness", 'NodeSocketFloat', THICKNESS),
                         ("Use Exported Set", 'NodeSocketBool', False),
                         ("Use Exported Width", 'NodeSocketBool', False)],
                 [("Geometry", 'NodeSocketGeometry')])
    nodes, links = group.nodes, group.links
    group_in = base.add(nodes, "NodeGroupInput", "Group Input", location=(-1200.0, 0.0))
    group_out = base.add(nodes, "NodeGroupOutput", "Group Output", location=(900.0, 0.0))

    width = base.named_attribute(nodes, "UMA_OutlineNormals Width", base.WIDTH_ATTRIBUTE, 'FLOAT_VECTOR',
                                 (-1000.0, 320.0), "%s: y" % base.WIDTH_ATTRIBUTE)
    split = base.add(nodes, "ShaderNodeSeparateXYZ", "Split Width", location=(-800.0, 320.0))
    links.new(width.outputs["Attribute"], split.inputs["Vector"])
    source = base.add(nodes, "GeometryNodeSwitch", "Width Source", "absent: a neutral 1.0", (-600.0, 320.0))
    source.input_type = 'FLOAT'
    source.inputs["False"].default_value = 1.0
    links.new(group_in.outputs["Use Exported Width"], source.inputs["Switch"])
    links.new(split.outputs["Y"], source.inputs["True"])

    # The distance is switched as a whole, not a scale factor: with the exported set the width is the game's
    # per-corner number, and without it upstream draws a uniform line - measured from its own chain, `Normal x 0.001 x
    # (Thickness + Thickness)` at the shipped `Depth Offset` of 0, i.e. `Thickness x 0.002` everywhere. Reproducing
    # that is what keeps a model exported before the set existed drawing exactly what it drew.
    ours = base.add(nodes, "ShaderNodeMath", "Our Distance", "width x Thickness x %g" % SCALE_EXPORTED,
                    (-200.0, 320.0))
    ours.operation = 'MULTIPLY'
    links.new(source.outputs[0], ours.inputs[0])
    links.new(group_in.outputs["Thickness"], ours.inputs[1])
    ours_scaled = base.add(nodes, "ShaderNodeMath", "Our Scale", location=(0.0, 320.0))
    ours_scaled.operation = 'MULTIPLY'
    links.new(ours.outputs[0], ours_scaled.inputs[0])
    ours_scaled.inputs[1].default_value = SCALE_EXPORTED
    shipped = base.add(nodes, "ShaderNodeMath", "Shipped Distance", "Thickness x %g" % SCALE_SHIPPED,
                       (-200.0, 520.0))
    shipped.operation = 'MULTIPLY'
    links.new(group_in.outputs["Thickness"], shipped.inputs[0])
    shipped.inputs[1].default_value = SCALE_SHIPPED
    scaled = base.add(nodes, "GeometryNodeSwitch", "Distance", "the set's width, or the uniform shipped line",
                      (250.0, 400.0))
    scaled.input_type = 'FLOAT'
    links.new(group_in.outputs["Use Exported Set"], scaled.inputs["Switch"])
    links.new(shipped.outputs[0], scaled.inputs["False"])
    links.new(ours_scaled.outputs[0], scaled.inputs["True"])

    no_width = base.add(nodes, "ShaderNodeMath", "No Width", "0: no shell on this face", (-600.0, 100.0))
    no_width.operation = 'LESS_THAN'
    links.new(source.outputs[0], no_width.inputs[0])
    no_width.inputs[1].default_value = 1e-6
    gate = base.add(nodes, "FunctionNodeBooleanMath", "Drop Gate", "only while the set is in use", (-400.0, 100.0))
    gate.operation = 'AND'
    links.new(no_width.outputs[0], gate.inputs[0])
    links.new(group_in.outputs["Use Exported Set"], gate.inputs[1])
    delete = base.add(nodes, "GeometryNodeDeleteGeometry", "Zero-Width Faces", "a face with no width is no shell",
                      (-200.0, 0.0))
    delete.domain = 'FACE'
    delete.mode = 'ALL'
    links.new(group_in.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(gate.outputs[0], delete.inputs["Selection"])

    direction = base.add(nodes, "GeometryNodeGroup", "Direction", "the exported set, or the mesh's own normal",
                         (-600.0, -200.0))
    direction.node_tree = bpy.data.node_groups[DIRECTION_GROUP]
    links.new(group_in.outputs["Use Exported Set"], direction.inputs["Use Exported Set"])
    normal_node = base.add(nodes, "GeometryNodeInputNormal", "Mesh Normal", location=(-800.0, -200.0))
    links.new(normal_node.outputs[0], direction.inputs["Shipped Normal"])
    offset = base.add(nodes, "ShaderNodeVectorMath", "Direction x Width", location=(200.0, 20.0))
    offset.operation = 'MULTIPLY'
    links.new(direction.outputs["Direction"], offset.inputs[0])
    links.new(scaled.outputs[0], offset.inputs[1])
    position = base.add(nodes, "GeometryNodeSetPosition", "Push", location=(450.0, 0.0))
    links.new(delete.outputs[0], position.inputs["Geometry"])
    links.new(offset.outputs["Vector"], position.inputs["Offset"])
    links.new(position.outputs[0], group_out.inputs["Geometry"])
    return group


def build_cutout():
    """No shell on a blended part, and the shell's own material read per face."""
    group = base.new_group(CUTOUT_GROUP)
    base.sockets(group, [("Geometry", 'NodeSocketGeometry', None),
                         ("Cut At Cutouts", 'NodeSocketBool', False),
                         ("No Shell On Blend", 'NodeSocketBool', False)],
                 [("Geometry", 'NodeSocketGeometry')])
    nodes, links = group.nodes, group.links
    group_in = base.add(nodes, "NodeGroupInput", "Group Input", location=(-900.0, 0.0))
    group_out = base.add(nodes, "NodeGroupOutput", "Group Output", location=(700.0, 0.0))
    slots = base.named_attribute(nodes, "UMA_Cutout Slots", base.SHELL_SLOT_ATTRIBUTE, 'INT', (-700.0, 60.0),
                                 "%s: a slot per face" % base.SHELL_SLOT_ATTRIBUTE)
    test = base.add(nodes, "FunctionNodeCompare", "UMA_Cutout NoShell Test", "%d means blended" % base.NO_SHELL_SLOT,
                    (-500.0, -160.0))
    test.data_type = 'INT'
    test.operation = 'EQUAL'
    test.inputs["B"].default_value = base.NO_SHELL_SLOT
    links.new(slots.outputs["Attribute"], test.inputs["A"])
    gate = base.add(nodes, "ShaderNodeMath", "UMA_Cutout NoShell Switch", "0: every face stays",
                    (-300.0, -160.0))
    gate.operation = 'MULTIPLY'
    links.new(test.outputs[0], gate.inputs[0])
    links.new(group_in.outputs["No Shell On Blend"], gate.inputs[1])
    delete = base.add(nodes, "GeometryNodeDeleteGeometry", "UMA_Cutout NoShell", "a blended part gets no shell",
                      (-100.0, -60.0))
    delete.domain = 'FACE'
    delete.mode = 'ALL'
    links.new(group_in.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(gate.outputs[0], delete.inputs["Selection"])
    set_slot = base.add(nodes, "GeometryNodeSetMaterialIndex", "UMA_Cutout Slot", "the shell's slot, per face",
                        (300.0, 60.0))
    links.new(delete.outputs[0], set_slot.inputs["Geometry"])
    links.new(slots.outputs["Attribute"], set_slot.inputs["Material Index"])
    links.new(group_in.outputs["Cut At Cutouts"], set_slot.inputs["Selection"])
    links.new(set_slot.outputs[0], group_out.inputs["Geometry"])
    return group


def build_top(library_group):
    """The group itself: weld, displace, paint, cut, flip, and join the model back in as an instance."""
    group = base.new_group(GROUP, modifier=True)
    base.sockets(group, [("Geometry", 'NodeSocketGeometry', None),
                         ("Thickness", 'NodeSocketFloat', THICKNESS),
                         ("Outline Material", 'NodeSocketMaterial', None),
                         ("Cut Shell At Material Cutouts", 'NodeSocketBool', False),
                         ("No Shell On Transparent Materials", 'NodeSocketBool', False),
                         ("Use Exported Outline Normals", 'NodeSocketBool', False),
                         ("Use Exported Width", 'NodeSocketBool', False)],
                 [("Geometry", 'NodeSocketGeometry')])
    nodes, links = group.nodes, group.links
    group_in = base.add(nodes, "NodeGroupInput", "Inputs", location=(-1200.0, 0.0))
    group_out = base.add(nodes, "NodeGroupOutput", "Group Output", location=(1400.0, 0.0))

    weld = base.add(nodes, "GeometryNodeMergeByDistance", "Weld Surface", "the shell must weld before it moves",
                    (-900.0, 0.0))
    weld.inputs["Distance"].default_value = 0.0001
    links.new(group_in.outputs["Geometry"], weld.inputs["Geometry"])

    offset = base.add(nodes, "GeometryNodeGroup", "Exported Offset", "the displacement, as one stage", (-600.0, 0.0))
    offset.node_tree = bpy.data.node_groups[OFFSET_GROUP]
    links.new(weld.outputs[0], offset.inputs["Geometry"])
    links.new(group_in.outputs["Thickness"], offset.inputs["Thickness"])
    links.new(group_in.outputs["Use Exported Outline Normals"], offset.inputs["Use Exported Set"])
    links.new(group_in.outputs["Use Exported Width"], offset.inputs["Use Exported Width"])

    paint = base.add(nodes, "GeometryNodeSetMaterial", "Outline Material", location=(-300.0, 0.0))
    links.new(offset.outputs[0], paint.inputs["Geometry"])
    links.new(group_in.outputs["Outline Material"], paint.inputs["Material"])

    cutout = base.add(nodes, "GeometryNodeGroup", "Cutout", "the cut and the slot, per face", (0.0, 0.0))
    cutout.node_tree = bpy.data.node_groups[CUTOUT_GROUP]
    links.new(paint.outputs[0], cutout.inputs["Geometry"])
    links.new(group_in.outputs["Cut Shell At Material Cutouts"], cutout.inputs["Cut At Cutouts"])
    links.new(group_in.outputs["No Shell On Transparent Materials"], cutout.inputs["No Shell On Blend"])

    flip = base.add(nodes, "GeometryNodeFlipFaces", "Flip Faces", location=(300.0, 0.0))
    links.new(cutout.outputs[0], flip.inputs["Mesh"])
    instance = base.add(nodes, "GeometryNodeGeometryToInstance", "Model Instance", location=(300.0, -260.0))
    links.new(group_in.outputs["Geometry"], instance.inputs["Geometry"])
    join = base.add(nodes, "GeometryNodeJoinGeometry", "Shell + Model", location=(700.0, 0.0))
    links.new(flip.outputs[0], join.inputs["Geometry"])
    links.new(instance.outputs[0], join.inputs["Geometry"])
    links.new(join.outputs[0], group_out.inputs["Geometry"])
    group[base.NOTE_PROPERTY] = "%s: v2 - the displacement and the cut, nothing else" % base.NOTE
    return group


def main(argv):
    library = argv[argv.index("--library") + 1] if "--library" in argv else DEFAULT_LIBRARY
    write = "--write" in argv
    arrange = "--arrange" in argv
    bpy.ops.wm.open_mainfile(filepath=library)
    say("library:", os.path.basename(library))

    for name in TREES:
        old = bpy.data.node_groups.get(name)
        if old is not None:
            bpy.data.node_groups.remove(old)

    build_direction()
    build_offset()
    build_cutout()
    group = build_top(None)
    template = bpy.data.node_groups.get("Uma Outlines")
    if template is not None:
        # carry the manifest tag, so `outline_template()` resolves v2 the same way it resolves the old group
        tag = template.get("uma_shader_source")
        if tag:
            group["uma_shader_source"] = tag
    for name in TREES:
        tree = bpy.data.node_groups[name]
        # A group nothing uses is dropped when the file is saved and cannot be appended from it: the fake user is what
        # makes v2 shippable, and the manifest's `outline.blend` lookup needs it to be appendable at all.
        tree.use_fake_user = True
        if name != GROUP:
            tree[base.NOTE_PROPERTY] = "%s: v2 - %s" % (base.NOTE, name)
    say("built:", "; ".join("%s(%d)" % (name, len(bpy.data.node_groups[name].nodes)) for name in TREES))
    say("top level: %d nodes, %d links, %d sockets"
        % (len(group.nodes), len(group.links),
           len([item for item in group.interface.items_tree if item.item_type == 'SOCKET'])))

    if arrange:
        try:
            import arrange_node_trees
            for name, nodes, overlaps, backwards in arrange_node_trees.arrange_trees(
                    [bpy.data.node_groups[item] for item in TREES]) or []:
                say("arranged %-30s %2d nodes, %d overlap(s), %d backwards" % (name, nodes, overlaps, backwards))
        except Exception as problem:                    # noqa: BLE001 - a layout is not worth losing the build
            say("could not arrange: %s: %s" % (type(problem).__name__, problem))
    if write:
        bpy.ops.wm.save_mainfile(filepath=library)
        say("saved:", library)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
