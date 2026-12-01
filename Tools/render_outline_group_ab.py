"""Render one export under whichever outline group the manifest names, from three stated cameras.

    blender -b --factory-startup --python Tools/render_outline_group_ab.py -- \
        --pmx HeadlessExports/1038_26.pmx --out HeadlessExports/outline_ab/v2 --tag v2 [--probe]

The question this answers is not "which direction source is better" (that is `render_outline_views.py`,
which switches the group's own sockets) but "does the group the manifest now names draw the same
picture as the one it replaced". Nothing here sets a socket: the add-on reads its manifest, wires the
group it names, and this renders what came out. Which group that was is read back off the modifiers and
printed, because a run that trusted the manifest could not tell a group swap from a no-op.

**One process per configuration.** A geometry-nodes result is not re-evaluated when the graph or its
sockets change later in the same background session (measured in `verify_static_outline_group.py`), and
the add-on resolves the group once, at shading time. Two configurations in one process would compare a
value against itself.

`--probe` stops after the shading step and prints what it found, so a run can be checked before it
spends three renders.
"""
import argparse
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import outline_frame

#: The three framings, and why each. `full` is the whole character at the distance the existing
#: comparisons use; `head` is the upper sixth where the face's own cutout and the outline normal set
#: disagree most; `veil` is placed on the `Alpha*` geometry by its own bounds rather than by a guess,
#: because a see-through part is where a shell that reads the wrong width or hides behind a blend shows
#: first.
VIEWS = ("full", "head", "veil", "tips")

RESOLUTION = 1024
LENS = 50.0
SENSOR = 36.0


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(prog="render_outline_group_ab.py")
    parser.add_argument("--pmx", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--tag", required=True, help="what this configuration is, in the file names")
    parser.add_argument("--views", nargs="*", default=list(VIEWS), choices=list(VIEWS))
    parser.add_argument("--no-outline", action="store_true",
                        help="mute every shell: the control a comparison has to differ from")
    parser.add_argument("--shader", default="",
                        help="manifest id to shade with (`umashader-0.2.6`, `spork-1.0`); empty is the add-on's default")
    parser.add_argument("--probe", action="store_true")
    return parser.parse_args(argv)


def choose_shader(manifest_id):
    """Point the scene at one shader manifest, and read back which one the add-on will use.

    The choice is a scene property (`scene.uma_scene.shader`), not a preference, so it is set before the
    shading run rather than passed to it. Read back through the add-on's own resolver, because a scene that asks
    for a shader that is not installed falls back to the default - and a run that printed the id it *asked* for
    would then look like a success while shading with the other one.
    """
    if not manifest_id:
        return ""
    bpy.context.scene.uma_scene.shader = manifest_id
    package = next((name for name in sys.modules if "uma_addon" in name and name.endswith(".operators")), None)
    if package is None:
        raise SystemExit("STOP the add-on's operators package is not loaded, so the shader cannot be checked")
    import importlib
    shader_manifest = importlib.import_module(package + ".ShaderManifest")
    manifest, problems = shader_manifest.active(bpy.context)
    resolved = (manifest or {}).get("id")
    print("SHADER asked %r, the add-on resolves %r (%s), %d problem(s)%s"
          % (manifest_id, resolved, (manifest or {}).get("name"), len(problems),
             ": " + "; ".join(problems) if problems else ""))
    if resolved != manifest_id:
        raise SystemExit("STOP asked for %r and the add-on resolved %r, which is a fallback - the outlines below "
                         "would be the other shader's" % (manifest_id, resolved))
    return manifest_id


def enable_addons():
    """mmd_tools brings the model in; the uma add-on is what shades it and what this compares."""
    for module in ("bl_ext.blender_org.mmd_tools", "bl_ext.user_default.uma_addon"):
        bpy.ops.preferences.addon_enable(module=module)
        print("ADDON %s" % module)


def clear_scene():
    """Empty the startup scene before importing, so nothing but the export is measured.

    `--factory-startup` arrives with a cube, a camera and a light; the cube would be shaded as if it
    were part of the character and would stand in every frame.
    """
    removed = []
    for obj in list(bpy.context.scene.objects):
        removed.append(obj.name)
        bpy.data.objects.remove(obj, do_unlink=True)
    print("CLEAR removed %d startup object(s)%s" % (len(removed), ": %s" % removed if removed else ""))


def import_model(path):
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'},
                                   clean_model=False, remove_doubles=False)
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
    print("IMPORT %s -> %d mesh(es), %d material(s)"
          % (os.path.basename(path), len(meshes), len(bpy.data.materials)))
    return meshes


def shade(meshes):
    """Shade each part of the character on its own, with the outline wired in the same pass.

    `uma.apply_shading_with_outlines` polls on exactly one selected object, so a character whose body and
    face piece are separate parts takes one call per part - each builds that part's own copy of the
    outline group, which is what a model carries and what the viewport draws. A part with no UV layer is
    skipped: the operator needs one and nothing in the picture comes from such a part.
    """
    results = []
    for obj in meshes:
        if not obj.data.uv_layers:
            print("SHADE skip %r: no UV layer" % obj.name)
            continue
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        result = bpy.ops.uma.apply_shading_with_outlines()
        print("SHADE apply_shading_with_outlines on %r -> %s" % (obj.name, set(result)))
        results.append(result)
    return results


def outline_groups(meshes):
    """Every geometry-nodes modifier that carries a copy of the outline group, as `(object, modifier, name)`.

    The per-character copy is named `<group> [<something>]`; the bracket is how `render_outline_views.py`
    tells a copy from the library's own group, and the name before it is the group the manifest named.
    """
    found = []
    for obj in meshes:
        for modifier in obj.modifiers:
            if modifier.type == 'NODES' and modifier.node_group is not None:
                name = modifier.node_group.name
                if "[" in name or "Outline" in name:
                    found.append((obj.name, modifier.name, name))
    return found


def report_groups(found):
    """Print which group each shell wears, and the distinct group names - the configuration in one line."""
    for obj_name, modifier_name, group in found:
        print("SHELL %s/%s wears %r" % (obj_name, modifier_name, group))
    names = sorted({group.split(" [")[0] for _, _, group in found})
    print("CONFIG group(s) %s over %d shell(s)" % (names, len(found)))
    return names


def veil_target(meshes):
    """The world centre and size of the see-through part, and the rule that found it.

    Two rules, tried in order, because the part is identified differently in different exports and a
    guess would frame whatever happened to be in front of the camera:

    * the geometry weighted to a vertex group whose name carries `Veil` - the bones the part is skinned
      to, which are there whether or not a material was renamed;
    * otherwise a material with `Alpha` in its name, which is what a see-through part is drawn with.
      Second because that family also covers hair, so on a costume that has both it frames a larger
      region than the lace itself.

    `(None, None, None)` when neither rule matches, and the caller skips the framing rather than aiming
    the camera at the character's centre and calling it a close-up.
    """
    low = Vector((1e18, 1e18, 1e18))
    high = Vector((-1e18, -1e18, -1e18))

    groups_found = 0
    for obj in meshes:
        indices = {group.index for group in obj.vertex_groups if "Veil" in group.name}
        if not indices:
            continue
        groups_found += len(indices)
        matrix = obj.matrix_world
        for vertex in obj.data.vertices:
            if any(entry.group in indices and entry.weight > 0.0 for entry in vertex.groups):
                world = matrix @ vertex.co
                for axis in range(3):
                    low[axis] = min(low[axis], world[axis])
                    high[axis] = max(high[axis], world[axis])
    if groups_found:
        return (low + high) * 0.5, (high - low), "%d Veil vertex group(s)" % groups_found

    low = Vector((1e18, 1e18, 1e18))
    high = Vector((-1e18, -1e18, -1e18))
    slots_found = 0
    for obj in meshes:
        slots = [index for index, material in enumerate(obj.data.materials)
                 if material is not None and "Alpha" in material.name]
        if not slots:
            continue
        slots_found += len(slots)
        matrix = obj.matrix_world
        for polygon in obj.data.polygons:
            if polygon.material_index in slots:
                for vertex_index in polygon.vertices:
                    world = matrix @ obj.data.vertices[vertex_index].co
                    for axis in range(3):
                        low[axis] = min(low[axis], world[axis])
                        high[axis] = max(high[axis], world[axis])
    if slots_found:
        return (low + high) * 0.5, (high - low), "%d Alpha material slot(s)" % slots_found
    return None, None, None


def tips_target(meshes):
    """The world centre of the model's highest point, and a box just around it.

    A tip is where a shell forks if it forks at all: the game stores one vertex per (position, normal, uv), and the
    per-vertex width can be near zero at a point. Framed from the highest vertex rather than from a bone or a
    material name, because what matters is the geometry's own sharpest point.
    """
    best = None
    for obj in meshes:
        matrix = obj.matrix_world
        for vertex in obj.data.vertices:
            world = matrix @ vertex.co
            if best is None or world.z > best.z:
                best = world
    if best is None:
        return None, None
    size = Vector((0.06, 0.06, 0.06))
    return best, size


def setup_scene():
    """Lighting and world from `build_review_scene.py`, so a picture here is the kind of picture the
    review scene already produces: a dark world and two suns, which is what the game sheet is compared
    against."""
    scene = bpy.context.scene
    for obj in [obj for obj in scene.objects if obj.type == 'MESH' and not obj.data.polygons]:
        bpy.data.objects.remove(obj, do_unlink=True)
    world = bpy.data.worlds.new("outline-ab world")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.012, 0.012, 0.016, 1.0)
        background.inputs["Strength"].default_value = 1.0
    scene.world = world
    for name, energy, rotation in (("outline-ab key", 4.0, (1.0, 0.0, -0.6)),
                                   ("outline-ab fill", 1.5, (1.2, 0.0, 2.4))):
        data = bpy.data.lights.new(name, type='SUN')
        data.energy = energy
        light = bpy.data.objects.new(name, data)
        scene.collection.objects.link(light)
        light.rotation_euler = rotation
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    chosen = next((name for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE") if name in engines), None)
    if chosen is None:
        raise SystemExit("STOP no EEVEE engine in this build: %s" % sorted(engines))
    scene.render.engine = chosen
    if hasattr(scene, "eevee"):
        for field, value in (("taa_render_samples", 64), ("use_gtao", True)):
            if hasattr(scene.eevee, field):
                setattr(scene.eevee, field, value)
    scene.render.resolution_x = RESOLUTION
    scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.film_transparent = True
    scene.render.use_compositing = False
    print("ENGINE %s, %dx%d, view transform %s, %d samples"
          % (chosen, scene.render.resolution_x, scene.render.resolution_y,
             scene.view_settings.view_transform,
             getattr(getattr(scene, "eevee", None), "taa_render_samples", 0)))
    return scene


def place_camera(scene, target, distance, frame, low, high, elevation=0.0, yaw=0.0):
    """A camera at `distance` from `target`, in the character's own frame.

    The placement is `render_outline_views.place_camera`'s formula for a spec with no stated camera -
    up is +Z, the model faces -Y, so yaw 0 stands in front of it - repeated here because that tool reads
    `sys.argv` at import and cannot be imported as a library.
    """
    camera = bpy.data.objects.get("OutlineAbCamera")
    if camera is None:
        data = bpy.data.cameras.new("OutlineAbCamera")
        camera = bpy.data.objects.new("OutlineAbCamera", data)
        scene.collection.objects.link(camera)
    camera.data.lens = LENS
    camera.data.sensor_width = SENSOR
    camera.data.sensor_fit = 'AUTO'
    camera.data.type = 'PERSP'
    camera.data.clip_start = 0.01
    flat = Vector((0.0, -1.0, 0.0))
    direction = (flat * (1.0 - elevation) + Vector((0.0, 0.0, 1.0)) * elevation).normalized()
    position = target + direction * distance
    camera.location = position
    camera.rotation_euler = (target - position).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    print("CAMERA target %s distance %.4f position %s (%.4f heights from the frame centre)"
          % (tuple(round(v, 4) for v in target), distance,
             tuple(round(v, 4) for v in position),
             (position - frame["centre"]).length / frame["height"]))
    return camera


def render(scene, path):
    """Render to `path` and check the file landed there: an add-on may redirect the output directory."""
    if os.path.exists(path):
        os.remove(path)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        print("RENDER %s written (%d bytes)" % (path, os.path.getsize(path)))
        return path
    print("RENDER %s MISSING - the render reported %r" % (path, scene.render.filepath))
    return None


def main():
    options = parse_args()
    os.makedirs(options.out, exist_ok=True)
    enable_addons()
    clear_scene()
    choose_shader(options.shader)
    meshes = import_model(os.path.abspath(options.pmx))
    shade(meshes)
    found = outline_groups(meshes)
    names = report_groups(found)
    if not found:
        print("STOP no mesh wears an outline group, so there is nothing to compare")
        return 2

    frame = outline_frame.character_frame(meshes, outline_frame.armatures_for(meshes))
    low = frame["low"]
    high = frame["high"]
    print("FRAME %s (%d bones): centre %s height %.4f"
          % (frame["source"], frame["bones"], tuple(round(v, 4) for v in frame["centre"]), frame["height"]))

    print("MATERIALS %s" % sorted(material.name for material in bpy.data.materials if material))
    veil_centre, veil_size, veil_rule = veil_target(meshes)
    if veil_centre is None:
        print("VEIL nothing matched Alpha* or a Veil bone - the close-up is skipped, not guessed")
    else:
        print("VEIL centre %s extent %s, found by %s"
              % (tuple(round(v, 4) for v in veil_centre), tuple(round(v, 4) for v in veil_size), veil_rule))

    if options.probe:
        print("PROBE stopping after the shading step; no render was made")
        return 0

    scene = setup_scene()
    if options.no_outline:
        muted = []
        for obj_name, modifier_name, _ in found:
            obj = bpy.data.objects.get(obj_name)
            for modifier in obj.modifiers:
                if modifier.name == modifier_name:
                    modifier.show_render = False
                    muted.append("%s/%s" % (obj_name, modifier_name))
        print("CONTROL muted %d shell(s): %s" % (len(muted), muted))
    written = []
    for view in options.views:
        if view == "full":
            target, distance = frame["centre"], frame["height"] * 1.9
        elif view == "head":
            target = Vector((frame["centre"].x, frame["centre"].y, low.z + frame["height"] * 0.86))
            distance = frame["height"] * 0.55
        elif view == "veil":
            if veil_centre is None:
                continue
            target = veil_centre
            distance = max(veil_size) * 2.2
        else:
            tip_centre, tip_size = tips_target(meshes)
            if tip_centre is None:
                continue
            print("TIPS highest point %s" % (tuple(round(v, 4) for v in tip_centre),))
            target = tip_centre
            distance = max(tip_size) * 2.2
        place_camera(scene, target, distance, frame, low, high)
        path = os.path.join(options.out, "%s_%s.png" % (view, options.tag))
        result = render(scene, os.path.abspath(path))
        if result:
            written.append(result)
    print("WROTE %d image(s) for %r (group(s) %s) into %s" % (len(written), options.tag, names, options.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
