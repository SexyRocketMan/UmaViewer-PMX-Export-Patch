"""Render the Blender side of an engine-vs-Blender outline comparison, from one stated camera spec.

    blender --background <file.blend> --python Tools/render_outline_views.py -- <specs.json> <out dir> [--thickness N]

The specs are the ones `Tools/capture_outline_views.ps1` hands the viewer, so both sides are the same camera stated
the same way: an azimuth around the model, an elevation above the target, a distance as a multiple of the model's
height, and a 50 mm lens on a 36 mm sensor (39.6 degrees), which is exactly what the viewer's `--screenshot` uses.
Three modes per view, because the question is not only "does ours look like theirs" but "what does each direction
source contribute":

  * `none`      - the outline modifier switched off entirely: the shaded surface on its own;
  * `geometry`  - `Use Exported Outline Normals` off: the shipped group's own arithmetic (a view-ray term plus a
                  normal term), i.e. what the add-on did before 2.38.0;
  * `exported`  - on: the offset the add-on wires from the game's outline normal set.

The pair (`none`, X) is also how the outline pass is isolated on this side: the difference between the two is the
shell and nothing else, which is the same estimator the engine side uses (`_OutlineWidth = 0` versus the normal
draw), so neither renderer gets to define the outline differently from the other.

**Every render's path is verified after it is written.** A file's output directory is not the renderer's to trust -
an add-on in the user's setup is known to redirect it - so each render checks that a fresh file of the expected
size exists where it was asked for, and if not, saves the `Render Result` datablock itself and says where the
missing one went. Silent redirects are the failure mode this whole tool exists to avoid on the other side of the
comparison, and it would be absurd to be caught by it here.
"""
import json
import math
import os
import sys
import time

import bpy
from mathutils import Matrix, Vector

# the one definition of where the character is, shared with `Tools/probe_outline_cameras.py` so a stated camera means
# the same thing whichever tool is reading it
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outline_frame

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SPECS, OUT = argv[0], argv[1]
MODES = ("none", "geometry", "exported")
if "--modes" in argv:
    MODES = tuple(part.strip() for part in argv[argv.index("--modes") + 1].split(",") if part.strip())
    if "none" not in MODES:
        MODES = ("none",) + MODES               # every mode is measured against `none`
FIT = argv[argv.index("--fit") + 1] if "--fit" in argv else ""
#: Render through the file's own compositor, which is what its author built it for: an `outline` AOV drives a mix
#: between white and black (so the line image is black on white) and a second mix labelled "Toggle Outline Pass"
#: selects between that and the beauty render. Two passes per mode, both opaque on white - the same two images the
#: engine side is asked for. Without this the tool isolates the line by subtracting two alpha renders instead, which
#: is a different instrument: it reconstructs the line numerically rather than reading the renderer's own pass.
COMPOSITOR = "--compositor" in argv
THICKNESS = None
if "--thickness" in argv:
    THICKNESS = float(argv[argv.index("--thickness") + 1])

LENS, SENSOR = 50.0, 36.0
RESOLUTION = 1080


def load_specs():
    with open(SPECS, encoding="utf-8") as handle:
        data = json.load(handle)
    return data["views"] if isinstance(data, dict) else data


def outline_objects():
    """The character's meshes: everything wearing a copy of the outline group, not the library's own carrier."""
    found = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        for modifier in obj.modifiers:
            if modifier.type != 'NODES' or modifier.node_group is None:
                continue
            name = modifier.node_group.name
            if name.startswith("Uma Outlines") and ("[" in name):
                found.append(obj)
                break
    return found


def character_bounds(objects):
    """The meshes' own box - what the *formula* framing below has always measured, kept for its documented numbers."""
    return outline_frame.mesh_bounds(objects)


def stated_placement(camera_block, frame):
    """Place a camera from the viewer's own `--shot-camera` numbers: position, forward, and optionally up.

    Nothing is fitted and nothing is inferred here. A stated camera is the whole point of the exercise - it is the
    one form of framing both renderers can be held to - so it is used as given, and the camera it produces can be
    compared against the inspection file's own camera by `Tools/verify_shot_camera.py`.

    `frame` comes from `Tools/outline_frame.py`, which is the same measurement the viewer makes for itself: the
    skeleton's own box, its centre and its height. Uses `--shot-camera`'s basis, so component *a* is the character's
    right on both sides.
    """
    position = frame["centre"] + frame["height"] * outline_frame.read(camera_block["position"], frame)
    look = outline_frame.read(camera_block["forward"], frame).normalized()
    world_up = (outline_frame.read(camera_block["up"], frame).normalized()
                if camera_block.get("up") else frame["up"])

    # a Blender camera looks down its own -Z, and its +Y is the top of the frame. Build that basis directly rather
    # than with to_track_quat, which keeps +Y as close to the world's up as it can and so cannot express a roll.
    z_axis = -look
    y_axis = (world_up - z_axis * world_up.dot(z_axis))
    if y_axis.length < 1e-6:                      # a stated up parallel to the view: no roll it can mean
        y_axis = Vector((0.0, 0.0, 1.0)) - z_axis * Vector((0.0, 0.0, 1.0)).dot(z_axis)
    y_axis.normalize()
    x_axis = y_axis.cross(z_axis).normalized()
    rotation = Matrix((x_axis, y_axis, z_axis)).transposed().to_euler()
    return position, rotation, look, frame["centre"], frame["height"]


def place_camera(scene, spec, low, high, frame):
    """The viewer's own placement, in Blender's axes: up is +Z, the model faces -Y, so yaw 0 stands in front of it.

    The axis matters and got measured the hard way: the imported pmx maps the game's up onto Blender's **Z**, so the
    model's height is `high.z - low.z` (1.5915 on this character), not its Y extent - which is its depth, and gave a
    camera nearly twice too close on the first run.

    A spec carrying a `camera` block skips the formula: that camera is stated in the character's own frame and is
    placed verbatim (see `stated_placement`), because it came from a camera somebody composed against this model.
    The two paths measure the character differently on purpose: the formula below keeps the mesh box its documented
    numbers were taken with, while a *stated* camera is scaled by `frame` - the skeleton - because that is the box the
    viewer can measure for itself.
    """
    camera = bpy.data.objects.get("UmaCompareCamera")
    if camera is None:
        data = bpy.data.cameras.new("UmaCompareCamera")
        camera = bpy.data.objects.new("UmaCompareCamera", data)
        scene.collection.objects.link(camera)
    camera.data.lens = float(spec.get("lens", LENS))
    camera.data.sensor_width = float(spec.get("sensor_width", SENSOR))
    camera.data.sensor_fit = 'AUTO'
    camera.data.type = 'PERSP'
    camera.data.clip_start = 0.01

    if spec.get("camera"):
        position, rotation, look, centre, height = stated_placement(spec["camera"], frame)
        camera.location = position
        camera.rotation_euler = rotation
        scene.camera = camera
        print("STATED %r: position %s, looking %s, %.4f heights from the centre %s (%s, %.4f tall)"
              % (spec.get("name"), tuple(round(v, 4) for v in position), tuple(round(v, 4) for v in look),
                 (position - centre).length / height, tuple(round(v, 4) for v in centre),
                 frame["source"], frame["height"]))
        return camera, centre, (position - centre).length, height

    height = max(high.z - low.z, 1e-4)
    centre = (low + high) * 0.5
    if spec.get("view", "full") == "upper":
        target = Vector((centre.x, centre.y, low.z + height * 0.82))
    else:
        target = centre
    if spec.get("_target") is not None:                  # the fit pass sliding the model up or down the frame
        target = spec["_target"]
    distance = height * float(spec.get("distance", 1.9))
    yaw = math.radians(float(spec.get("yaw", 0.0)))
    elevation = math.radians(float(spec.get("elevation", 0.0)))
    # in front of the character is -Y; +yaw turns the camera the same way the viewer's Quaternion.AngleAxis does
    flat = Vector((math.sin(yaw), -math.cos(yaw), 0.0))
    direction = (flat * math.cos(elevation) + Vector((0.0, 0.0, 1.0)) * math.sin(elevation)).normalized()
    position = target + direction * distance

    camera.location = position
    camera.rotation_euler = (target - position).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    return camera, target, distance, height


def toggle_node(scene):
    """The compositor's own switch between the beauty render and the line image.

    Found by its label first ("Toggle Outline Pass"), because that is the name a person gave it and a graph can be
    re-wired without renaming it; otherwise by structure - the mix whose Result feeds the group output. Returns
    `(node, socket)` or `(None, None)`, and the caller says so rather than rendering something else quietly.
    """
    group = getattr(scene, "compositing_node_group", None)
    if group is None:
        return None, None
    mixes = [node for node in group.nodes if node.bl_idname == "ShaderNodeMix"]
    labelled = [node for node in mixes if "outline" in (node.label or "").lower()]
    chosen = labelled[0] if labelled else None
    if chosen is None:
        for link in group.links:
            if link.to_node.bl_idname == "NodeGroupOutput" and link.from_node.bl_idname == "ShaderNodeMix":
                chosen = link.from_node
                break
    if chosen is None:
        return None, None
    # the RGBA mix has two "Factor" sockets (a float and a vector); the float one is the one that decides a colour mix
    for socket in chosen.inputs:
        if socket.name == "Factor" and socket.type == 'VALUE':
            return chosen, socket
    return None, None


def set_toggle(node, socket, value):
    """Set a stated camera's pass: 0 is the beauty render, 1 is the line image. Read back, never assumed."""
    node.mute = False
    socket.default_value = float(value)
    try:
        return float(socket.default_value)
    except TypeError:
        return None


def render_compositor_passes(scene, node, socket, base):
    """The two images the compositor is built to make, per mode: the beauty pass and the line pass, both on white."""
    written = []
    for fraction, suffix in ((0.0, "beauty"), (1.0, "outline")):
        actual = set_toggle(node, socket, fraction)
        if actual is None:
            print("COMPOSITOR the toggle's Factor did not take the value %g" % fraction)
        path = "%s_%s.png" % (base, suffix)
        result, why = render(scene, path)
        print("PASS %-10s toggle %.0f (reads back %s) %s" % (suffix, fraction, actual, why))
        if result:
            written.append(result)
    return written


def set_switch(modifier, name, value):
    """Set one of the group copy's boolean inputs, the same way the add-on does (re-point the group, then read back)."""
    group = modifier.node_group
    identifier = None
    for item in group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            identifier = item.identifier
            break
    if identifier is None:
        return None
    modifier.node_group = None
    modifier.node_group = group
    modifier.properties.inputs[identifier]["value"] = value
    try:
        return bool(modifier.properties.inputs[identifier]["value"])
    except (TypeError, KeyError):
        return None


#: Which switches each mode stands for, and this table is the difference between a comparison and a scoreboard.
#: `geometry` is the **old** system's arithmetic - the shipped group, a normal term plus a view-ray term - and the old
#: system had no cutout step at all, so `Cut Shell At Material Cutouts` is off there. `exported` is the current one,
#: which does cut the shell where the character's own material cuts, so it is on. Switching both together would flatter
#: whichever system happens to be rendered with the other's switches.
MODE_SWITCHES = {
    "geometry": {"Use Exported Outline Normals": False, "Cut Shell At Material Cutouts": False},
    "exported": {"Use Exported Outline Normals": True, "Cut Shell At Material Cutouts": True},
}


def apply_mode(objects, modifiers, mode):
    """Put the meshes into one mode's switches, and return what they read back as."""
    settings = MODE_SWITCHES.get(mode, {})
    read_back = {}
    for obj, modifier in zip(objects, modifiers):
        modifier.show_render = mode != "none"
        if mode == "none":
            continue
        for name, value in settings.items():
            got = set_switch(modifier, name, value)
            read_back.setdefault(name, set()).add(got)
    return read_back


def render(scene, path):
    """Render to `path`, then check that the file landed there: an add-on may redirect the output directory."""
    if os.path.exists(path):
        os.remove(path)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path, "written"
    # the hijack case: save the result ourselves, and report where the file we asked for went missing
    elsewhere = []
    for candidate in bpy.data.images:
        if candidate.name.startswith("Render Result"):
            image = bpy.data.images.new("uma compare save", image_width := candidate.size[0],
                                        image_height := candidate.size[1], alpha=True)
            image.pixels = list(candidate.pixels)
            image.filepath_raw = path
            image.file_format = 'PNG'
            image.save()
            bpy.data.images.remove(image)
            break
    recent = os.path.abspath(scene.render.filepath)
    if os.path.exists(path):
        return path, "saved from the Render Result (the render was redirected)"
    elsewhere.append(recent)
    return None, "MISSING: %r (render reported %r)" % (path, elsewhere)


def silhouette_fraction(path):
    """How tall the drawn model is inside the frame, and where its centre sits, from a render with alpha.

    The two sides cannot be framed by the same formula, and measurement says why: the viewer frames from the bounds
    of every renderer on the character, and on 1030 those are 2.66 tall by 4.33 deep - the tail and the hair reach
    far past the body - so `distance = 1.9 x bounds height` leaves the model filling barely a third of the frame,
    where the Blender side (1.59 tall) fills most of it. What both sides *can* be held to is what the camera
    actually sees: the model's own silhouette. This reads it from a PNG and returns (height fraction, centre
    fraction), which is what `fit_camera` matches.
    """
    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        pixels = list(image.pixels)
    finally:
        bpy.data.images.remove(image)
    alpha = pixels[3::4]
    rows = [index for index in range(height) if any(alpha[index * width:(index + 1) * width])]
    if not rows:
        return None
    low, high = min(rows), max(rows)
    if low == 0 or high == height - 1:
        # a clipped silhouette has no size to match: the `upper` view runs off the bottom of the frame on purpose
        return None
    return (high - low + 1) / float(height), (low + high) * 0.5 / float(height)


def fit_camera(scene, spec, low, high, frame, reference, tolerance=0.02, attempts=4):
    """Place the camera by the formula, then move it until the model fills the frame like the reference does.

    Distance scales the silhouette roughly as `1/distance`, so the first correction is the ratio of the two
    fractions; the vertical centre is corrected by sliding the target along `up`, which moves the model the same
    way. Two or three attempts converge to within a couple of percent, and the loop reports every step, so a fitted
    camera is auditable rather than hand-tuned.
    """
    camera, target, distance, height = place_camera(scene, spec, low, high, frame)
    if not reference:
        return camera, target, distance, height
    for attempt in range(attempts):
        scene.render.filepath = os.path.join(OUT, "_fit.png")
        bpy.ops.render.render(write_still=True)
        measured = silhouette_fraction(scene.render.filepath)
        if measured is None:
            print("FIT %r: nothing drawn, leaving the formula's framing" % spec.get("name"))
            return camera, target, distance, height
        mine, centre = measured
        want, want_centre = reference
        if abs(mine - want) < tolerance and abs(centre - want_centre) < tolerance:
            print("FIT %r: %.3f of the frame against %.3f after %d attempt(s)" % (spec.get("name"), mine, want, attempt))
            return camera, target, distance, height
        if mine > 0.995 and attempt > 0:
            print("FIT %r: the silhouette reads %.3f of the frame, which is a measurement failure - keeping the "
                  "distance from the previous attempt" % (spec.get("name"), mine))
            return camera, target, distance, height
        # the silhouette shrinks as the camera backs off, so shrinking it to `want` means dividing by the ratio
        distance *= mine / max(want, 1e-4)
        # vertical framing: the centre moved by (centre - want_centre) of the frame; at this distance the frame's
        # height in world units is 2 * distance * tan(fov/2), so the shift is that fraction of it
        frame_height = 2.0 * distance * math.tan(math.radians(19.8))
        # aiming higher slides the model *down* the frame, so the correction is (measured - wanted), not its inverse
        target = target + Vector((0.0, 0.0, (centre - want_centre) * frame_height))
        camera, target, distance, height = place_camera(scene,
                                                        dict(spec, distance=distance / height, _target=target),
                                                        low, high, frame)
        print("FIT %r: %.3f against %.3f, centre %.3f against %.3f -> distance %.4f"
              % (spec.get("name"), mine, want, centre, want_centre, distance))
    return camera, target, distance, height


def main():
    os.makedirs(OUT, exist_ok=True)
    scene = bpy.context.scene
    objects = outline_objects()
    if not objects:
        print("STOP no object in this file wears a copy of the outline group")
        return 2
    low, high = character_bounds(objects)
    # the frame a *stated* camera is measured in: the skeleton, which is what the viewer can measure for itself
    frame = outline_frame.character_frame(objects, outline_frame.armatures_for(objects))
    print("FRAME %s (%d bones): centre %s height %.4f; meshes are %.4f tall, so the two boxes differ by %.1f%%"
          % (frame["source"], frame["bones"], tuple(round(v, 4) for v in frame["centre"]), frame["height"],
             high.z - low.z, 100.0 * (frame["height"] / max(high.z - low.z, 1e-6) - 1.0)))
    modifiers = [next(modifier for modifier in obj.modifiers
                      if modifier.type == 'NODES' and modifier.node_group is not None
                      and "[" in modifier.node_group.name) for obj in objects]

    # anything that is not the character stays out of the frame: the library's carrier sphere arrives with every
    # append, and the viewer side of the comparison has no such thing
    hidden = []
    for obj in bpy.data.objects:
        if obj.type == 'MESH' and obj not in objects and not obj.hide_render:
            obj.hide_render = True
            hidden.append(obj.name)
    if hidden:
        print("HIDDEN %s" % hidden)

    started = time.time()
    scene.render.use_sequencer = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    toggle, toggle_socket = (None, None)
    if COMPOSITOR:
        # The file's own instrument, which is what it was built for: an `outline` AOV drives a white/black mix (so the
        # line image is black on white), and a mix labelled "Toggle Outline Pass" selects between that and the beauty
        # render. Both passes are opaque on white, which is exactly what the engine side is asked to produce - so the
        # two sides' pictures are the same kind of picture rather than one alpha render and one difference mask.
        scene.render.use_compositing = True
        scene.render.film_transparent = False
        toggle, toggle_socket = toggle_node(scene)
        if toggle is None:
            print("STOP --compositor was asked for, but this file has no mix feeding the group output to switch with")
            return 2
        print("COMPOSITOR %r (label %r) is the switch; its Result feeds the group output" % (toggle.name, toggle.label))
        if FIT:
            print("COMPOSITOR fitting is skipped: the fit measures a silhouette from alpha, and these passes are "
                  "opaque on white - a stated camera does not need it, and the formula framing can be run without "
                  "--compositor")
    else:
        scene.render.film_transparent = True
        # the plain render, for the subtraction estimator: `mode - none` on alpha. Kept because it is a *different*
        # instrument from the AOV - it recomputes the line instead of reading the renderer's own pass, which is what
        # makes the two worth comparing against each other
        scene.render.use_compositing = False
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    print("BLENDER %s, engine %s, resolution %dx%d, view transform %s"
          % (bpy.app.version_string, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
             scene.view_settings.view_transform))
    print("OBJECTS %s" % [obj.name for obj in objects])
    print("BOUNDS low %s high %s" % (tuple(round(v, 4) for v in low), tuple(round(v, 4) for v in high)))

    written = []
    for spec in load_specs():
        scene.render.resolution_x = int(spec.get("resolution", RESOLUTION))
        scene.render.resolution_y = int(spec.get("resolution", RESOLUTION))
        scene.render.resolution_percentage = 100
        reference = None
        reference_path = os.path.join(FIT, "%s_game.png" % spec.get("name")) if FIT else ""
        if reference_path and os.path.exists(reference_path):
            reference = silhouette_fraction(reference_path)
        if spec.get("camera"):
            # a stated camera is not fitted: fitting it would move exactly the thing the two sides were told to share.
            # `--fit` still means something in this run - it reports how far apart the two framings really are
            if reference:
                print("STATED %r: the engine's silhouette is %.3f of its frame; this camera is used as given, and the "
                      "difference is the measurement" % (spec.get("name"), reference[0]))
            camera, target, distance, height = place_camera(scene, spec, low, high, frame)
        else:
            camera, target, distance, height = fit_camera(scene, spec, low, high, frame, reference)
        print("CAMERA %r: target %s distance %.4f (height %.4f) position %s rotation %s lens %g"
              % (spec.get("name"), tuple(round(v, 4) for v in target), distance, height,
                 tuple(round(v, 4) for v in camera.location), tuple(round(v, 4) for v in camera.rotation_euler), LENS))
        if THICKNESS is not None:
            for modifier in modifiers:
                for item in modifier.node_group.interface.items_tree:
                    if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Thickness":
                        modifier.properties.inputs[item.identifier]["value"] = THICKNESS
        for mode in MODES:
            read_back = apply_mode(objects, modifiers, mode)
            if read_back:
                print("MODE %-9s %s" % (mode, {name: sorted(values) for name, values in read_back.items()}))
            bpy.context.view_layer.update()
            base = os.path.join(OUT, "%s_%s" % (spec.get("name"), mode))
            if COMPOSITOR:
                written.extend(render_compositor_passes(scene, toggle, toggle_socket, base))
                continue
            result, why = render(scene, base + ".png")
            print("RENDER %s %s" % (result or base, why))
            if result:
                written.append(result)
    print("WROTE %d image(s) into %s in %.1fs" % (len(written), OUT, time.time() - started))
    return 0


if __name__ == "__main__":
    sys.exit(main())
