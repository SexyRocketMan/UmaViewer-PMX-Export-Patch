"""Make a file's `Uma Outlines` groups safe to enter Edit Mode with in Blender 5.3, and save a copy.

    blender -b <file>.blend --python Tools/fix_outline_realize_instances.py [-- --mute]

The outline group ends in `Geometry to Instance -> Join Geometry`, so the modifier's result carries instances. When
that result has no mesh component, Blender 5.3's edit cage resolver returns null and the UV editor's mesh batch
cache path dereferences it (`mesh_render_data_create`) - a hard crash on Edit Mode. Inserting `Realize Instances`
before the group output gives the cage a real mesh again.

`--mute` instead disables every object's outline modifier: cruder, keeps the instance, loses the shell while editing.
Without arguments the default is the group fix, which is idempotent (a second run inserts nothing).

Writes `<file>_fixed.blend`; the input is never touched. See `BLENDER_53_OUTLINE_EDITMODE_CRASH.md` in the add-on's
`docs/` (`../uma_addon_agemasen`).
"""

import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
MUTE = "--mute" in argv
GROUP_PATTERN = 'Uma Outlines'
source = bpy.data.filepath
target = os.path.splitext(source)[0] + '_fixed.blend'


def say(*parts):
    print("[fix]", *parts, flush=True)


def outline_groups():
    return [group for group in bpy.data.node_groups
            if group.bl_idname == 'GeometryNodeTree' and GROUP_PATTERN in group.name]


def realize_group_output(group):
    """Insert Realize Instances between whatever feeds the group output and the output socket."""
    inserted = 0
    for group_out in [node for node in group.nodes if node.bl_idname == 'NodeGroupOutput']:
        for socket in [s for s in group_out.inputs if s.name == 'Geometry' and s.enabled]:
            for link in list(socket.links):
                upstream = link.from_socket
                if upstream.node.bl_idname == 'GeometryNodeRealizeInstances':
                    continue
                group.links.remove(link)
                realize = group.nodes.new('GeometryNodeRealizeInstances')
                realize.name = 'Cage Fix Realize'
                realize.label = 'real geometry so edit mode gets a cage'
                realize.location = (group_out.location.x - 200.0, group_out.location.y)
                group.links.new(upstream, realize.inputs['Geometry'])
                group.links.new(realize.outputs['Geometry'], socket)
                inserted += 1
    return inserted


def mute_outline_modifiers():
    muted = 0
    for ob in bpy.data.objects:
        for modifier in ob.modifiers:
            if modifier.type == 'NODES' and modifier.node_group and GROUP_PATTERN in modifier.node_group.name:
                modifier.show_viewport = False
                muted += 1
    return muted


if not source:
    raise RuntimeError("open a .blend first: blender -b <file>.blend --python Tools/fix_outline_realize_instances.py")

groups = outline_groups()
say("input:", source)
say("groups:", [group.name for group in groups])
if not groups:
    raise RuntimeError("no geometry-nodes group matching %r" % GROUP_PATTERN)

if MUTE:
    say("outline modifiers muted:", mute_outline_modifiers())
else:
    total = 0
    for group in groups:
        count = realize_group_output(group)
        say("%r: inserted %d" % (group.name, count))
        total += count
    say("total inserts:", total)

for group in groups:
    group.update_tag()
bpy.context.view_layer.update()

bpy.ops.wm.save_as_mainfile(filepath=target, copy=True)
say("saved:", target)
bpy.ops.wm.quit_blender()
