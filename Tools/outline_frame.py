"""The one definition of "where the character is", shared by the tools that state a camera and the tool that places it.

A camera in an engine-vs-Blender comparison cannot be shared as a world position: the viewer's world is Unity's (up is
+Y, the character faces wherever its head bone points) and the imported pmx's is Blender's (up is +Z, the model faces
-Y). So both sides share a **statement** instead - a position and two directions as components along the character's
own right / up / forward, in units of its height, from the centre of the thing that is being framed.

The open question is *what that thing is measured from*, and it was not a matter of taste. Measured on 1030:

* the character's **mesh** bounds in Blender are 1.59 tall and 0.68 deep;
* the engine's `M_Body` `SkinnedMeshRenderer.bounds` is **2.66 tall and 4.33 deep** - an asset-level box that spans
  every morph's reach rather than the posed model (probed with `UMA_SHOT_PROBE=1`, 25 renderers, that one box is the
  whole of it). A camera scaled by it stands 1.7x too far away and frames the tips of the ears;
* the **skeleton** spans 1.5444 in both - the pmx's bones are the one thing both renderers import from the same file.

So the unit is the skeleton, in the character's current pose. Both sides compute it from their own data - this module
for Blender, `UmaHeadlessExport.CaptureGameScreenshot` for the viewer - and `Tools/verify_shot_camera.py` asserts the
two agree rather than trusting it.

The basis is the character's own **right / up / forward**, and that word *right* is where this file earns its keep.
It is a physical direction - the side the character's right arm is on - and the two worlds are handed oppositely, so
the same cross-product does **not** produce it in both:

* Blender is right-handed, and a character facing `-Y` with up `+Z` has its right hand at **-X**; there
  `right = forward x up`;
* Unity's world is left-handed, and a character facing `+Z` with up `+Y` has its right hand at **+X**; there
  `right = up x forward`.

Both are the same direction on the same character. Using one formula in both places is what put the engine's camera on
the *opposite side* of the character from the blend's - a mirror that every self-consistent check passes, because
each side was mirrored relative to the other in exactly the same way. It was caught by eye, and
`Tools/verify_shot_camera.py` now anchors the vector to the skeleton's own arm bones rather than trusting a product.
"""
import math

from mathutils import Vector

UP = Vector((0.0, 0.0, 1.0))
FORWARD = Vector((0.0, -1.0, 0.0))
#: The character's right, in a right-handed world: `forward x up`, which is -X for a model facing -Y. See the docstring.
RIGHT = FORWARD.cross(UP).normalized()


def mesh_bounds(objects):
    """The world-space box around the given meshes, from their own bounding boxes."""
    low = Vector((1e18, 1e18, 1e18))
    high = Vector((-1e18, -1e18, -1e18))
    for obj in objects:
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            for axis in range(3):
                low[axis] = min(low[axis], world[axis])
                high[axis] = max(high[axis], world[axis])
    return low, high


def bone_bounds(armatures):
    """The box around the skeleton's own joints, which is the unit a camera is stated in.

    Bone *heads* only: a bone's tail is the next bone's head in almost every chain, and including both would count the
    tip of every leaf twice - it would still be a defensible box, but it would not be the same box the viewer can
    measure, because the viewer only has transforms.
    """
    low = Vector((1e18, 1e18, 1e18))
    high = Vector((-1e18, -1e18, -1e18))
    count = 0
    for armature in armatures:
        for bone in armature.data.bones:
            world = armature.matrix_world @ bone.head_local
            for axis in range(3):
                low[axis] = min(low[axis], world[axis])
                high[axis] = max(high[axis], world[axis])
            count += 1
    if count == 0:
        return None, None, 0
    return low, high, count


def character_frame(objects, armatures=()):
    """Where the character is and how big it is, from the skeleton when there is one, else from the meshes.

    The fallback is not a preference: a prop or a scene has no skeleton, and a camera statement about one has to keep
    meaning something. `source` says which was used, so a run's framing can always be traced to the thing it measured.
    """
    low, high, bones = bone_bounds(armatures)
    source = "skeleton"
    if low is None:
        low, high = mesh_bounds(objects)
        source = "mesh bounds (no armature)"
        bones = 0
    centre = (low + high) * 0.5
    height = max(high.z - low.z, 1e-4)
    return {
        "centre": centre,
        "height": height,
        "low": low,
        "high": high,
        "right": RIGHT,
        "up": UP,
        "forward": FORWARD,
        "source": source,
        "bones": bones,
    }


def armatures_for(objects):
    """The armature objects the given meshes are skinned to, in the order they appear."""
    found = []
    for obj in objects:
        for modifier in obj.modifiers:
            if modifier.type == 'ARMATURE' and modifier.object is not None:
                if modifier.object not in found:
                    found.append(modifier.object)
    if not found:                                  # not parented by modifier: fall back to any armature in the file
        import bpy
        found = [obj for obj in bpy.data.objects if obj.type == 'ARMATURE']
    return found


def normalise(point, frame):
    """A world point, as components along right / up / forward in units of the height, from the centre."""
    offset = Vector(point) - frame["centre"]
    return [offset.dot(axis) / frame["height"] for axis in (frame["right"], frame["up"], frame["forward"])]


def read(triple, frame):
    """The inverse: a stated triple back into a world offset (not yet added to the centre)."""
    values = [float(value) for value in triple]
    return (frame["right"] * values[0] + frame["up"] * values[1] + frame["forward"] * values[2])


def relative(position, look, frame):
    """What a camera is, said without reference to a world: the invariants both sides must agree on."""
    offset = Vector(position) - frame["centre"]
    flat = offset - frame["up"] * offset.dot(frame["up"])
    return {
        "distance_heights": offset.length / frame["height"],
        "elevation_degrees": math.degrees(math.atan2(offset.dot(frame["up"]), flat.length)),
        "azimuth_degrees": math.degrees(math.atan2(offset.dot(frame["right"]), offset.dot(frame["forward"]))),
        "look_forward": Vector(look).dot(frame["forward"]),
        "look_up": Vector(look).dot(frame["up"]),
    }
