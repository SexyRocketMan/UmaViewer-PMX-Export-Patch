"""Read the user's own cameras out of an inspection .blend, stated so the viewer can place its own camera from them.

    blender --background <file.blend> --python Tools/probe_outline_cameras.py -- [--json <out.json>] [--views <out.json>]

The problem this solves is that the two renderers have no coordinate system in common. The viewer's world is Unity's
(up is +Y, the character faces wherever its head bone points); the imported pmx in Blender has up on **+Z** and the
model facing **-Y**. Converting a camera between the two means committing to a guess about how the character is
*turned*, and a guess that is off by a few degrees reframes every view silently.

So nothing is converted. A camera is stated in **normalised character space**: components along the character's own
**right / up / forward** triple, measured from the centre of its skeleton, in units of its height. Each side then
multiplies those components by its own basis and its own bounds, so each side keeps its own world and only the
*number* is shared. `Tools/outline_frame.py` is that definition, and it explains why the unit is the skeleton rather
than a mesh box - the engine's own mesh box is 2.66 tall by 4.33 deep for a 1.59-unit character, and scaling a camera
by it frames the tips of the ears.

The output is the shape `Tools/render_outline_views.py` reads: a `{"views": [...]}` document in which each view
carries a `camera` block. Handed to `Tools/capture_outline_views.ps1` as a spec, the same numbers reach the viewer's
`--shot-camera`; handed to the Blender renderer unchanged, they are the Blender side - which is the point, since these
cameras are the Blender side.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outline_frame as frame_module

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def _arg(name, default=""):
    return argv[argv.index(name) + 1] if name in argv else default


JSON_OUT = _arg("--json")
VIEWS_OUT = _arg("--views")


def outline_objects():
    """The character's meshes: the same predicate `render_outline_views.py` uses, so both agree on what the model is."""
    found = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        for modifier in obj.modifiers:
            if modifier.type != 'NODES' or modifier.node_group is None:
                continue
            if modifier.node_group.name.startswith("Uma Outlines") and "[" in modifier.node_group.name:
                found.append(obj)
                break
    return found


def camera_forward(camera):
    """Where the camera looks: its own -Z, in world space."""
    return (camera.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()


def camera_up(camera):
    return (camera.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()


def describe(camera, frame):
    position = camera.matrix_world.translation
    look = camera_forward(camera)
    world_up = camera_up(camera)
    offset = position - frame["centre"]
    flat = Vector((offset.x, offset.y, 0.0))
    return {
        "name": camera.name,
        "position": [round(value, 6) for value in frame_module.normalise(position, frame)],
        "forward": [round(look.dot(axis), 6) for axis in (frame["right"], frame["up"], frame["forward"])],
        # the roll travels with the camera: a direction is not enough to rebuild one that is tilted sideways
        "up": [round(world_up.dot(axis), 6) for axis in (frame["right"], frame["up"], frame["forward"])],
        # what the camera is pointed at, for a human reading the dump
        "world_position": [round(value, 4) for value in position],
        "world_forward": [round(value, 4) for value in look],
        "world_up": [round(value, 4) for value in world_up],
        "lens": round(camera.data.lens, 4),
        "sensor_width": round(camera.data.sensor_width, 4),
        "sensor_fit": camera.data.sensor_fit,
        "clip": [round(camera.data.clip_start, 4), round(camera.data.clip_end, 4)],
        "distance_heights": round(offset.length / frame["height"], 4),
        "elevation_degrees": round(math.degrees(math.atan2(offset.z, flat.length)), 3),
        # how much the camera is rolled: the stated up's component along the character's up is the cosine of it
        "roll_degrees": round(math.degrees(math.acos(max(-1.0, min(1.0, world_up.dot(frame["up"]))))), 3),
    }


def main():
    scene = bpy.context.scene
    objects = outline_objects()
    if not objects:
        print("STOP no object in this file wears a copy of the outline group, so there is no character to frame")
        return 2

    armatures = frame_module.armatures_for(objects)
    frame = frame_module.character_frame(objects, armatures)
    mesh_low, mesh_high = frame_module.mesh_bounds(objects)
    print("OBJECTS %s" % [obj.name for obj in objects])
    print("ARMATURES %s (%d bones)" % ([arm.name for arm in armatures], frame["bones"]))
    print("MESH BOUNDS low %s high %s, height %.4f"
          % (tuple(round(v, 4) for v in mesh_low), tuple(round(v, 4) for v in mesh_high), mesh_high.z - mesh_low.z))
    # the frame is the skeleton's, and it is printed beside the mesh box because the two disagree by 1.7x on this
    # character in the viewer and the whole point of the unit is that the far side can measure the same one
    print("FRAME %s: centre %s height %.4f, low %s high %s, right %s up %s forward %s"
          % (frame["source"], tuple(round(v, 4) for v in frame["centre"]), frame["height"],
             tuple(round(v, 4) for v in frame["low"]), tuple(round(v, 4) for v in frame["high"]),
             tuple(frame["right"]), tuple(frame["up"]), tuple(frame["forward"])))

    resolution = [scene.render.resolution_x, scene.render.resolution_y]

    cameras = [obj for obj in bpy.data.objects if obj.type == 'CAMERA']
    if not cameras:
        print("STOP this file has no cameras")
        return 2

    views = []
    for camera in cameras:
        stated = describe(camera, frame)
        # the file's own render resolution, so a spec rendered from this camera lands in the same frame shape
        stated["resolution"] = [scene.render.resolution_x, scene.render.resolution_y]
        views.append(stated)
        print("CAMERA %s: position %s forward %s up %s lens %g sensor %g fit %s distance %.4f heights "
              "elevation %.3f deg roll %.3f deg"
              % (camera.name, stated["position"], stated["forward"], stated["up"], stated["lens"],
                 stated["sensor_width"], stated["sensor_fit"], stated["distance_heights"],
                 stated["elevation_degrees"], stated["roll_degrees"]))

    payload = {"character": {key: ([round(v, 6) for v in value] if isinstance(value, Vector) else value)
                             for key, value in frame.items()},
               "mesh_bounds": {"low": [round(v, 6) for v in mesh_low], "high": [round(v, 6) for v in mesh_high]},
               "cameras": views}
    if JSON_OUT:
        with open(JSON_OUT, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
        print("WROTE %s" % JSON_OUT)

    if VIEWS_OUT:
        # the spec `render_outline_views.py` and `capture_outline_views.ps1` both read: one view per camera, each with
        # the nine numbers the viewer's --shot-camera takes. The up triple travels too, because a rolled camera
        # straightened out by a six-number spec would frame a different picture and say nothing about it
        document = {
            "_comment": [
                "The user's own inspection cameras, stated in normalised character space by",
                "Tools/probe_outline_cameras.py: position, forward and up as components along the character's own",
                "right / up / forward, in units of its height, from the centre of its skeleton. Each renderer",
                "multiplies them by its own basis and its own frame, so neither converts the other's world.",
                "pos_x,pos_y,pos_z,fwd_x,fwd_y,fwd_z,up_x,up_y,up_z is the viewer's --shot-camera argument.",
                "The unit is the skeleton (Tools/outline_frame.py says why it is not a mesh box).",
            ],
            "resolution": scene.render.resolution_x,
            "character": {"source": frame["source"], "bones": frame["bones"],
                          "height": round(frame["height"], 6),
                          "centre": [round(v, 6) for v in frame["centre"]]},
            "views": [{"name": view["name"].lower().replace(".", ""),
                       "camera": {"position": view["position"], "forward": view["forward"], "up": view["up"]},
                       "lens": view["lens"], "sensor_width": view["sensor_width"],
                       "resolution": view["resolution"][0] if view["resolution"][0] == view["resolution"][1]
                       else max(view["resolution"])}
                      for view in views],
        }
        with open(VIEWS_OUT, "w", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
        print("WROTE %s" % VIEWS_OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
