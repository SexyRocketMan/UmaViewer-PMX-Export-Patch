"""Does Blender 5.3 crash when Edit Mode is entered with a UV editor open? Build the smallest case that does.

    & "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --python Tools\\probe_outline_editmode_crash.py

This **cannot** run `--background`: the fault happens while an area is being drawn. What it builds is a grid, an
`Armature` modifier (a deform modifier, so the stack produces a real final mesh) and a geometry-nodes modifier whose
output is only `Geometry to Instance`; then a 3D viewport is turned into a UV editor and Edit Mode is toggled.

Expected on 5.3.0: the process dies (exit 11) or sits on a crash dialog, and `%LOCALAPPDATA%\\Temp\\blender.crash.txt`
carries

    blender::draw::mesh_render_data_create
    blender::draw::mesh_buffer_cache_create_requested
    ...
    blender::image_main_region_draw

`NO CRASH` means the fault is not reachable this way - 5.2 LTS, 4.5, or a build with the null-cage guard. An
instances-only output is the trigger; joining the mesh with instances is not. Kill `blender.exe` if a crash dialog
holds the process. See `BLENDER_53_OUTLINE_EDITMODE_CRASH.md` in the add-on's `docs/` (`../uma_addon_agemasen`).
"""

import sys
import traceback

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
jobs = []


def say(*parts):
    print("[probe]", *parts, flush=True)


def area_of(kind):
    for area in bpy.context.screen.areas:
        if area.type == kind:
            return area
    return None


def build():
    area = area_of('VIEW_3D')
    if area is None:
        raise RuntimeError("no 3D viewport to turn into a UV editor")
    area.ui_type = 'UV'
    say("areas now:", [(a.type, getattr(a.spaces[0], 'ui_type', None)) for a in bpy.context.screen.areas])

    scene = bpy.context.scene
    mesh = bpy.data.meshes.new('CanaryMesh')
    mesh.from_pydata(
        [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)],
        [(0, 1), (1, 2), (2, 3), (3, 0)],
        [(0, 1, 2, 3)],
    )
    mesh.uv_layers.new(name='UVMap')
    ob = bpy.data.objects.new('Canary', mesh)
    scene.collection.objects.link(ob)

    armature = bpy.data.armatures.new('CanaryArm')
    armature_ob = bpy.data.objects.new('CanaryArm', armature)
    scene.collection.objects.link(armature_ob)
    bpy.context.view_layer.objects.active = armature_ob
    bpy.ops.object.mode_set(mode='EDIT')
    bone = armature.edit_bones.new('b0')
    bone.head = (0, 0, 0)
    bone.tail = (0, 0, 1)
    bpy.ops.object.mode_set(mode='OBJECT')
    ob.parent = armature_ob
    armature_modifier = ob.modifiers.new('Armature', 'ARMATURE')
    armature_modifier.object = armature_ob

    group = bpy.data.node_groups.new('InstancesOnly', 'GeometryNodeTree')
    group.interface.new_socket(name='Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    group.interface.new_socket(name='Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    group_in = group.nodes.new('NodeGroupInput')
    group_out = group.nodes.new('NodeGroupOutput')
    to_instance = group.nodes.new('GeometryNodeGeometryToInstance')
    group.links.new(group_in.outputs['Geometry'], to_instance.inputs['Geometry'])
    group.links.new(to_instance.outputs['Instances'], group_out.inputs['Geometry'])

    modifier = ob.modifiers.new('Canary GN', 'NODES')
    modifier.node_group = group
    say("modifiers:", [(m.name, m.type) for m in ob.modifiers])
    say("GN output is Instances -> the evaluated geometry has no mesh component")


def enter_edit_mode():
    ob = bpy.data.objects['Canary']
    for other in bpy.context.view_layer.objects:
        try:
            other.select_set(False)
        except Exception:
            pass
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    say("toggling Edit Mode on", ob.name, "- the fault lands on the next redraw")
    bpy.ops.object.editmode_toggle()
    say("toggle returned, mode =", ob.mode)


def still_alive():
    say("alive, mode =", bpy.data.objects['Canary'].mode)


def finish():
    say("NO CRASH")
    bpy.ops.wm.quit_blender()


jobs.extend([build, enter_edit_mode, still_alive, still_alive, finish])


def runner():
    if not jobs:
        return None
    job = jobs.pop(0)
    try:
        job()
    except Exception:
        traceback.print_exc()
    # the redraw between steps is the point: the UV editor has to draw while Edit Mode is on
    return 0.7 if jobs else None


say("blender", bpy.app.version_string, "| args:", argv)
bpy.app.timers.register(runner, first_interval=1.5)
