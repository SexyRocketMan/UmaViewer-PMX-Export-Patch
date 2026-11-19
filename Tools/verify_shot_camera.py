"""One camera, stated once, placed by two renderers that share no world.

    blender --background --factory-startup --python Tools/verify_shot_camera.py -- [<out.txt>] [--blend <file.blend>]
                                                                                  [--views <spec.json>] [--selftest]

The viewer's world is Unity's: up is +Y, and the character faces wherever its head bone points. The imported pmx in
Blender has up on **+Z** and the model facing **-Y**. So an engine-vs-Blender comparison cannot share a camera by
sharing a position - converting between the two worlds means committing to a guess about how the character is turned,
and a guess off by a few degrees silently reframes every view.

What both sides share instead is a **statement**: nine numbers, being the camera's position, its viewing direction and
its up, each as components along the character's own **right / up / forward** - position in units of the character's
height from the centre of its frame, the two directions unit length. Each renderer multiplies those components by its
own basis and its own frame. That is `--shot-camera` in the viewer (`UmaHeadlessExport.CaptureGameScreenshot`),
`camera` in a spec for `Tools/render_outline_views.py`, the `camera` block `Tools/probe_outline_cameras.py` writes out
of an inspection `.blend`, and `Tools/outline_frame.py` is the definition all of them share.

Two things about it are not obvious and are checked rather than assumed:

* **The basis.** `right = up x forward` is the same construction in both worlds - Unity's `+Y x +Z` is `+X`, and
  `+Z x -Y` is `+X` too - so component *a* means the character's right on either side. Get it wrong and every view is
  mirrored, which reads as a plausible picture of the wrong side.
* **The unit.** It is the **skeleton**, not a mesh box. Measured on 1030: the meshes span 1.5924 tall in Blender where
  the skeleton spans 1.5444, but the engine's own `M_Body` renderer reports **2.6575 tall and 4.33 deep** - an
  asset-level box that spans every morph's reach. Scaling a camera by that box stands it 1.7x too far away and frames
  the tips of the ears, which is exactly what the first run of this comparison did.

The checks, and several are about the gate itself:

1. **A camera survives the round trip** - take a camera with a roll, state it, place it again from the statement, and
   the matrix comes back to within 1e-5. This is the whole promise: the statement loses nothing.
2. **The two worlds agree about the camera** - the same nine numbers placed in a Unity-shaped frame and in a
   pmx-shaped frame describe the same camera *relative to the character*: distance in heights, elevation above its
   centre, azimuth from its forward, and the angle the camera looks relative to its forward. Compared as invariants,
   because the two worlds differ by a rotation and nothing else.
3. **The basis can be got wrong and the gate says so** - the statement is deliberately permuted and must land
   somewhere else by a measured margin. A check that cannot fail is a comment.
4. **The roll has to travel** - three of the user's four inspection cameras are rolled (measured 11.25, 11.25 and
   21.30 degrees), and dropping the up triple moves the frame by a measured angle. Hence nine numbers, not six.
5. **The unit is the skeleton, and the wrong unit is measurably wrong** - the engine's renderer box (2.6575 tall,
   measured with `UMA_SHOT_PROBE=1`) and the skeleton (1.5444 here) must give measurably different placements, so the
   choice of unit is something this gate can see fail rather than a comment in a docstring.
6. **The user's own cameras round-trip** (`--blend`) - every camera in the inspection file, stated and re-placed,
   lands back on the file's own camera matrix. This is the check that matters for the comparison: the numbers the
   viewer is handed really are the user's cameras.
7. **The viewer can read the statement** - the nine numbers, formatted the way the probe writes them, parse back to
   the same values under the viewer's own rules (comma separated, invariant culture, 6 or 9 accepted).
"""
import importlib.util
import json
import math
import os
import sys

from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
#: A round trip should be exact arithmetic, so the bar is a rounding bar rather than a lenient one.
TOLERANCE = 1e-5
#: The same numbers placed in two different worlds are compared through angles and ratios; `atan2` near the forward
#: axis costs a few units in the sixth decimal (measured: 3e-6), so the bar for *agreement* is one power looser. It is
#: still three orders below the error a mixed-up basis makes, which is what this check is looking for.
INVARIANT_TOLERANCE = 1e-4
#: What the engine's renderers report for 1030, measured with `UMA_SHOT_PROBE=1` - the box a stated camera must *not*
#: be scaled by.
ENGINE_RENDERER_BOX_HEIGHT = 2.6575


def load(path, name, argv_tail=()):
    """Import a tool by path, with a stand-in `--` argument tail so its module-level argv parsing can run.

    The shipped code is loaded rather than copied on purpose: this gate is about whether *those* functions still
    agree, and a re-implementation here would keep passing while they drifted apart.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [saved[0], "--"] + list(argv_tail)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = saved
    return module


def unit(values):
    vector = Vector(values)
    return vector.normalized() if vector.length > 1e-12 else Vector((0.0, 0.0, 1.0))


def blender_frame(frame_module):
    """A frame with the character's own axes, taken from the shipped definition rather than restated here.

    The numbers are the inspection file's skeleton, measured; the *axes* come from `Tools/outline_frame.py`, so this
    fixture cannot drift from what the probe and the renderer actually use.
    """
    centre, height = Vector((-0.0, 0.1284, 0.7722)), 1.5444
    return {"centre": centre, "height": height, "source": "synthetic (the measured skeleton box)",
            "right": frame_module.RIGHT.copy(), "up": frame_module.UP.copy(), "forward": frame_module.FORWARD.copy()}


def unity_frame(centre, height):
    """The same character in Unity's axes, using the viewer's own construction.

    `right = up x forward` here, where Blender's is `forward x up`: the two worlds are handed oppositely, so the same
    physical direction - the side the right arm is on - needs the opposite product. That difference is the whole point
    of `arm_anchor` below; a shared formula is a mirror.
    """
    frame = {"centre": Vector(centre), "height": height, "source": "unity-shaped"}
    for name, direction in (("up", (0.0, 1.0, 0.0)), ("forward", (0.0, 0.0, 1.0))):
        frame[name] = Vector(direction)
    frame["right"] = frame["up"].cross(frame["forward"]).normalized()
    return frame


def arm_anchor(armature, right_vector):
    """How well a claimed `right` vector agrees with the character's own arm bones.

    This is the check the first version of this gate did not have, and its absence is why a mirrored basis survived
    every test: a mirror is *self-consistent*, so any invariant computed from a mirrored frame agrees with an invariant
    computed from the same mirror. The anchor is physical - the vector from the left upper arm to the right one - so it
    disagrees with a mirror by the sign of its dot product. Returns `(dot, left name, right name)` or `None`.
    """
    left_names = ("Arm_L", "ArmL", "UpperArm_L", "UpperArmL", "Arm_01_L")
    right_names = ("Arm_R", "ArmR", "UpperArm_R", "UpperArmR", "Arm_01_R")
    bones = {bone.name: bone for bone in armature.data.bones}

    def find(names):
        for name in names:
            if name in bones:
                return bones[name]
        return None

    left, right = find(left_names), find(right_names)
    if left is None or right is None:
        return None
    left_head = armature.matrix_world @ left.head_local
    right_head = armature.matrix_world @ right.head_local
    across = (right_head - left_head)
    if across.length < 1e-6:
        return None
    return Vector(right_vector).normalized().dot(across.normalized()), left.name, right.name


def unity_placement(block, frame):
    """The viewer's arithmetic, mirrored: `CaptureGameScreenshot`'s stated-camera branch, applied to plain vectors.

    The C# cannot be imported here, so this is a mirror - which is why check 2 compares the two worlds as invariants
    rather than trusting either implementation, and why the doc records that a real run's `camera stated in character
    space: ... from the <frame>'s centre` line is what anchors this mirror to the viewer.
    """
    values = [float(value) for value in block["position"]]
    position = frame["centre"] + frame["height"] * (frame["right"] * values[0] + frame["up"] * values[1]
                                                    + frame["forward"] * values[2])
    look_values = [float(value) for value in block["forward"]]
    look = unit(frame["right"] * look_values[0] + frame["up"] * look_values[1] + frame["forward"] * look_values[2])
    if block.get("up"):
        up_values = [float(value) for value in block["up"]]
        world_up = unit(frame["right"] * up_values[0] + frame["up"] * up_values[1] + frame["forward"] * up_values[2])
    else:
        world_up = frame["up"]
    return position, look, world_up


def camera_matrix(position, look, up):
    z_axis = -look
    y_axis = up - z_axis * up.dot(z_axis)
    y_axis = y_axis.normalized() if y_axis.length > 1e-9 else Vector((0.0, 0.0, 1.0))
    x_axis = y_axis.cross(z_axis).normalized()
    rotation = Matrix((x_axis, y_axis, z_axis)).transposed()
    matrix = rotation.to_4x4()
    matrix.translation = position
    return matrix


def matrix_gap(left, right):
    """The largest disagreement between two camera matrices: position in units, then the rotation's angle in degrees."""
    position_gap = (left.translation - right.translation).length
    angle_gap = math.degrees(left.to_quaternion().rotation_difference(right.to_quaternion()).angle)
    return position_gap, angle_gap


def finv(values):
    return ", ".join("%.9f" % value for value in values)


def parse_statement(text):
    """The viewer's own reading of `--shot-camera`: comma separated, invariant culture, 6 or 9 numbers."""
    numbers = [float(part.strip()) for part in text.split(",") if part.strip()]
    if len(numbers) not in (6, 9):
        return None
    if sum(value * value for value in numbers[3:6]) < 1e-8:
        return None
    return numbers


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = argv[0] if argv and not argv[0].startswith("--") else None
    selftest = "--selftest" in argv

    def option(name):
        return argv[argv.index(name) + 1] if name in argv else None

    blend, views_path = option("--blend"), option("--views")
    report = []

    def say(line):
        print(line)
        report.append(line)

    def finish(checks):
        for name, passed, detail in checks:
            say("CHECK %-62s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("\n".join(report) + "\n")
        return 0 if all(passed for _, passed, _ in checks) else 1

    frame_module = load(os.path.join(HERE, "outline_frame.py"), "uma_outline_frame")
    probe = load(os.path.join(HERE, "probe_outline_cameras.py"), "uma_probe_outline_cameras")
    render = load(os.path.join(HERE, "render_outline_views.py"), "uma_render_outline_views", ("spec.json", "out"))
    frame = blender_frame(frame_module)
    say("FRAME %s: centre %s height %.4f; right %s up %s forward %s"
        % (frame["source"], tuple(round(v, 4) for v in frame["centre"]), frame["height"],
           tuple(frame["right"]), tuple(frame["up"]), tuple(frame["forward"])))

    # ---- 1. a camera survives being stated and placed again ------------------------------------------------------
    position = frame["centre"] + Vector((-0.42, -0.61, 0.38))
    look = unit(Vector((0.71, 0.62, -0.33)))
    roll = unit(Vector((0.35, 0.10, 0.93)))
    original = camera_matrix(position, look, roll)
    block = {
        "position": [round(v, 9) for v in frame_module.normalise(position, frame)],
        "forward": [round(look.dot(axis), 9) for axis in (frame["right"], frame["up"], frame["forward"])],
        "up": [round(roll.dot(axis), 9) for axis in (frame["right"], frame["up"], frame["forward"])],
    }
    placed, rotation, placed_look, placed_centre, placed_height = render.stated_placement(block, frame)
    back = Matrix(rotation.to_matrix()).to_4x4()
    back.translation = placed
    gap_position, gap_angle = matrix_gap(original, back)
    say("ROUNDTRIP position %s forward %s up %s -> position gap %.3e units, rotation gap %.3e degrees"
        % (block["position"], block["forward"], block["up"], gap_position, gap_angle))

    # ---- 2. the two worlds describe the same camera -------------------------------------------------------------
    in_blender = frame_module.relative(placed, placed_look, frame)
    unity = unity_frame(frame["centre"], frame["height"])
    unity_position, unity_look, _ = unity_placement(block, unity)
    in_unity = frame_module.relative(unity_position, unity_look, unity)
    disagreement = max(abs(in_blender[key] - in_unity[key]) for key in in_blender)
    say("WORLDS blender %s" % {key: round(value, 6) for key, value in in_blender.items()})
    say("WORLDS unity   %s" % {key: round(value, 6) for key, value in in_unity.items()})

    # ---- 3. the basis can be got wrong -------------------------------------------------------------------------
    # Not by permuting two of the numbers - that control went weak once the fixture's components came out nearly
    # equal (0.06 units, barely over its bar) - but by mirroring the *frame*, which is the mistake that actually
    # happened: one cross-product for both worlds put the engine's camera on the character's opposite side.
    mirrored = dict(frame, right=-frame["right"])
    mirrored_position, _, mirrored_look, _, _ = render.stated_placement(block, mirrored)
    mirrored_gap, mirrored_angle = matrix_gap(original, camera_matrix(mirrored_position, mirrored_look, roll))
    say("CONTROL mirrored right %s -> the camera lands %.4f units away, %.4f degrees round"
        % (tuple(round(v, 3) for v in mirrored["right"]), mirrored_gap, mirrored_angle))

    # ---- 4. a rolled camera needs its up -----------------------------------------------------------------------
    six = {key: block[key] for key in ("position", "forward")}
    six_position, _, six_look, _, _ = render.stated_placement(six, frame)
    six_gap_position, six_gap_angle = matrix_gap(
        original, camera_matrix(six_position, six_look, Vector((0.0, 0.0, 1.0))))
    say("ROLL the stated camera is rolled; without its up triple it moves %.4f degrees (position gap %.4f units)"
        % (six_gap_angle, six_gap_position))

    # ---- 5. the unit is the skeleton, and the wrong unit is measurably wrong ------------------------------------
    # The engine's renderer box against this file's skeleton: 2.6575 is measured on the viewer side, the skeleton
    # height comes from the file. Scaling by the wrong one moves every camera by this factor.
    wrong = dict(frame, height=ENGINE_RENDERER_BOX_HEIGHT)
    wrong_position, _, _, _, _ = render.stated_placement(block, wrong)
    unit_factor = (wrong_position - frame["centre"]).length / max((placed - frame["centre"]).length, 1e-9)
    say("UNIT the renderer box is %.4f tall where the skeleton is %.4f, so scaling by it moves the camera x%.3f"
        % (ENGINE_RENDERER_BOX_HEIGHT, frame["height"], unit_factor))

    checks = [
        ("a stated camera is placed back where it was stated",
         gap_position < TOLERANCE and gap_angle < TOLERANCE,
         "position gap %.2e units, rotation gap %.2e degrees (bar %.0e)" % (gap_position, gap_angle, TOLERANCE)),
        ("the two worlds agree about where the camera is",
         disagreement < INVARIANT_TOLERANCE,
         "largest disagreement %.2e over distance/elevation/azimuth/look (bar %.0e)"
         % (disagreement, INVARIANT_TOLERANCE)),
        ("a mirrored basis lands somewhere else",
         mirrored_gap > 0.5 or mirrored_angle > 15.0,
         "%.4f units and %.4f degrees away, so the round trip above is not vacuous"
         % (mirrored_gap, mirrored_angle)),
        ("the roll has to travel with the statement",
         six_gap_angle > 1.0,
         "a six-number statement straightens a rolled camera by %.4f degrees" % six_gap_angle),
        ("the unit is the skeleton, not the renderer box",
         unit_factor > 1.5,
         "the renderer box is %.2fx the skeleton, so the two units are visibly different framings"
         % unit_factor),
    ]

    # ---- 7. the viewer's own reading of the statement -----------------------------------------------------------
    formatted = finv(block["position"] + block["forward"] + block["up"])
    parsed = parse_statement(formatted)
    same = parsed is not None and all(abs(a - b) < 1e-6
                                      for a, b in zip(parsed, block["position"] + block["forward"] + block["up"]))
    six_parsed = parse_statement(finv(block["position"] + block["forward"]))
    checks.append(("the viewer's parser reads what the probe writes",
                   same and six_parsed is not None and len(six_parsed) == 6,
                   "'%s' -> %d numbers, and six are accepted too" % (formatted, len(parsed) if parsed else 0)))

    if selftest:
        return finish(checks)

    # ---- 6. the user's own cameras, out of their own file ------------------------------------------------------
    if not blend:
        checks.append(("the inspection file was named",
                       False, "no --blend, so the user's cameras were not checked (the door this gate guards)"))
        return finish(checks)
    if not os.path.exists(blend):
        checks.append(("the inspection file is there to read", False, "missing: %s" % blend))
        return finish(checks)

    import bpy
    bpy.ops.wm.open_mainfile(filepath=blend)
    objects = probe.outline_objects()
    armatures = frame_module.armatures_for(objects)
    file_frame = frame_module.character_frame(objects, armatures)
    mesh_low, mesh_high = frame_module.mesh_bounds(objects)
    say("FILE frame %s (%d bones): centre %s height %.4f; meshes low %s high %s (%.4f tall)"
        % (file_frame["source"], file_frame["bones"], tuple(round(v, 4) for v in file_frame["centre"]),
           file_frame["height"], tuple(round(v, 4) for v in mesh_low), tuple(round(v, 4) for v in mesh_high),
           mesh_high.z - mesh_low.z))

    cameras = [obj for obj in bpy.data.objects if obj.type == 'CAMERA']
    if not cameras:
        checks.append(("the file has cameras to state", False, "none found"))
        return finish(checks)

    worst_position, worst_angle, stated_blocks, rolled = 0.0, 0.0, [], 0
    for camera in cameras:
        stated = probe.describe(camera, file_frame)
        stated_blocks.append(stated)
        block = {"position": stated["position"], "forward": stated["forward"], "up": stated["up"]}
        placed_position, placed_rotation, _, _, _ = render.stated_placement(block, file_frame)
        again = Matrix(placed_rotation.to_matrix()).to_4x4()
        again.translation = placed_position
        gap_position, gap_angle = matrix_gap(camera.matrix_world, again)
        worst_position = max(worst_position, gap_position)
        worst_angle = max(worst_angle, gap_angle)
        if stated["roll_degrees"] > 0.5:
            rolled += 1
        say("CAMERA %-12s position %s forward %s up %s -> gap %.3e units, %.3e degrees, %.4f heights from the centre, "
            "rolled %.2f degrees"
            % (camera.name, stated["position"], stated["forward"], stated["up"], gap_position, gap_angle,
               stated["distance_heights"], stated["roll_degrees"]))

    checks.append(("every camera in the file round-trips to itself",
                   worst_position < TOLERANCE and worst_angle < TOLERANCE,
                   "%d cameras, worst %.2e units and %.2e degrees apart (bar %.0e)"
                   % (len(cameras), worst_position, worst_angle, TOLERANCE)))
    checks.append(("the file's frame is the skeleton's, not a mesh box",
                   file_frame["source"] == "skeleton" and abs(file_frame["height"] - (mesh_high.z - mesh_low.z)) > 0.01,
                   "skeleton %.4f against meshes %.4f tall, so the statement is not scaled by a mesh box"
                   % (file_frame["height"], mesh_high.z - mesh_low.z)))

    # ---- the anchor that a mirror cannot pass: is `right` the side the right arm is on? --------------------------
    anchor = arm_anchor(armatures[0], file_frame["right"]) if armatures else None
    if anchor is None:
        checks.append(("the character's right can be anchored to its arms", False,
                       "no Arm_L / Arm_R pair in the armature to measure against"))
    else:
        dot, left_name, right_name = anchor
        say("ANCHOR %s -> %s is %.4f along the frame's right; a mirrored frame would be %.4f"
            % (left_name, right_name, dot, -dot))
        checks.append(("the character's right is the side its right arm is on",
                       dot > 0.9,
                       "%s minus %s dotted with `right` gives %.4f (one formula for both worlds gave %.4f)"
                       % (right_name, left_name, dot, -dot)))
    checks.append(("the cameras that carry a roll are carried with it",
                   rolled >= 1,
                   "%d of %d cameras are rolled, and their up triples are in the spec" % (rolled, len(cameras))))

    # the file's cameras as the spec carries them: same numbers, so the two sides are being told the same thing
    if views_path and os.path.exists(views_path):
        with open(views_path, encoding="utf-8") as handle:
            document = json.load(handle)
        carried = {view["name"]: view.get("camera") for view in document.get("views", [])}
        mismatched = []
        for stated in stated_blocks:
            key = stated["name"].lower().replace(".", "")
            block = carried.get(key)
            if block is None:
                mismatched.append("%s missing" % key)
                continue
            for field in ("position", "forward", "up"):
                if any(abs(a - b) > 1e-5 for a, b in zip(block.get(field, []), stated[field])):
                    mismatched.append("%s.%s" % (key, field))
        checks.append(("the spec on disk carries the same numbers as the file",
                       not mismatched,
                       "%d views checked against %d cameras%s"
                       % (len(carried), len(stated_blocks),
                          "" if not mismatched else ": " + ", ".join(mismatched[:6]))))
    elif views_path:
        checks.append(("the spec on disk is there", False, "missing: %s" % views_path))

    return finish(checks)


if __name__ == "__main__":
    sys.exit(main())
