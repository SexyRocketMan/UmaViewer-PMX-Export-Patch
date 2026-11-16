"""The outline shell covers the texels the character's material cuts away.

    blender --background --factory-startup --python Tools/verify_outline_cutout.py -- [<out.txt>] [--library <blend>]
                                                                                      [--mask <png>] [--selftest]

The shell `Uma Outlines` makes is **geometry**: a displaced, flipped copy of the mesh. A hole the *material*
cuts - Rice Shower's dress hem is a `_CutoffType = 3` discard on the `*_base` map's blue channel, measured in
`docs/OUTLINES.md` - is a hole the shell knows nothing about, so the shell is drawn across it and the
transparent section fills with the outline's colour. The game has no such problem: its outline is a second
pass in the same shader and re-runs the same discard.

The fix under test cuts the shell per texel instead of per material - the group samples the character's own
mask at the shell's UVs and deletes the shell faces over a hole. The cut is in the geometry, so it applies to
the near and the far side of the shell alike, and the outline material stays one shared datablock.

**The mask cannot be set on the modifier.** Measured on 5.2: a datablock socket lives in
`modifier.properties.inputs[identifier]` as an `IDPropertyGroup`, and `entry["value"] = image` reports success
while binding nothing (`Camera` and `Outline Material` behave the same way). Values do set that way, so the
image is bound one level up: the group is **copied per mask** and the copy's interface carries it. That is what
the fixture does, and what the shading step has to do.

The instrument is a **render**, because the evaluated geometry is not the whole story: the surface branch rides
through a `Geometry to Instance`, which `to_mesh()` drops, and the shell's material slot comes back empty, so
counting faces answers the wrong question. A plane whose UVs cover the mask, a transparent surface material so
only the shell draws, a full-coverage orthographic camera and `film_transparent` make the shell's covered area
a number: alpha > 0.5 over the frame.

Five checks, all of them able to fail:

1. **The group offers the cutout path** - sockets plus `UMA Outline Cutout`. Before the change none of it
   exists; the check names what is missing instead of pretending the shell is fine.
2. **The surface branch is still joined** - the patch must not take the model's own geometry with it.
3. **The shell covers the cut-out texels** - with the cut off, its covered area is the whole plane.
4. **With the cut on the covered area drops by the mask's share** - the holes are see-through.
5. **The cut is surgical** - most of the shell survives, so "deleted everything" cannot pass as a fix.

`--selftest` checks the instrument with synthetic masks whose answer is known: all-white must not change the
coverage, all-black must empty the frame, and all-black with `Mask Cutout` off must look like all-white.
"""
import os
import sys
import tempfile

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon")
LIBRARY = os.path.join(ADDON, "operators", "shaders", "Umashaders-0.2.6.blend")
#: The map that carries the cut-out for Rice Shower's dress; blue is the channel the design article calls Cutoff.
MASK = os.path.join(os.path.expanduser("~"), "Desktop", "transparent_uma_test", "Texture2D",
                    "tex_bdy1030_00_base.png")
MASK_CHANNEL = 2
THRESHOLD = 0.5
GROUP = "Uma Outlines"
CUTOUT = "UMA Outline Cutout"
SURFACE = "Uma Outline Material"
SUBDIVISIONS = 97      # 97 x 97 faces over the sheet: each face spans ~21 texels of a 2048 map
RESOLUTION = 256
#: A cut that hides 4% of the shell must show up as at least this much of a drop, well clear of edge noise.
MIN_DROP = 1.5


def arguments():
    global LIBRARY, MASK
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    selftest = "--selftest" in argv
    rest = []
    index = 0
    while index < len(argv):
        if argv[index] == "--library" and index + 1 < len(argv):
            LIBRARY = argv[index + 1]
            index += 2
        elif argv[index] == "--mask" and index + 1 < len(argv):
            MASK = argv[index + 1]
            index += 2
        else:
            if not argv[index].startswith("--"):
                rest.append(argv[index])
            index += 1
    return (rest[0] if rest else None), selftest


def append(kind, name):
    bpy.ops.wm.append(directory=os.path.join(os.path.abspath(LIBRARY), kind), filename=name)


def socket_identifier(node_group, name):
    for item in node_group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == name:
            return item.identifier
    return None


def set_value(modifier, name, value):
    """Set a *value* input, the route that does work on 5.2's `modifier.properties.inputs`."""
    identifier = socket_identifier(modifier.node_group, name)
    if identifier is None:
        return False
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    if inputs is None or identifier not in inputs.keys():
        return False
    entry = inputs[identifier]
    try:
        entry["value"] = value
        return True
    except (TypeError, KeyError):
        pass
    for attribute in ("value", "default_value"):
        if hasattr(entry, attribute):
            setattr(entry, attribute, value)
            return True
    return False


def flat_mask(value, size=16):
    image = bpy.data.images.new("selftest %s" % ("white" if value else "black"), width=size, height=size)
    image.pixels.foreach_set(np.full(size * size * 4, value, dtype=np.float32).tolist())
    image.update()
    image.pack()
    return image, np.full((size, size, 4), value, dtype=np.float32)


def load_mask(path):
    image = bpy.data.images.load(os.path.abspath(path), check_existing=False)
    width, height = image.size
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return image, pixels.reshape(height, width, 4)


def outline_group(image, cutout, camera, outline_material):
    """A copy of the group carrying what a modifier cannot: the mask image, the camera, the shell's material.

    The image does **not** go on the copy's `Mask` socket: a modifier stores a value for every input it has,
    `None` for an image, and that stored `None` shadows the group's own default - measured, the shell was cut
    away entirely because the sample came back 0 everywhere (0.00% of the frame covered against 82.13% when
    bound one level in). Unhooking the `UMA Outline Cutout` instance from the outer socket and setting the
    image on the *instance* is the route that works.
    """
    group = bpy.data.node_groups[GROUP].copy()
    group.name = "%s [%s]" % (GROUP, image.name)
    for item in group.interface.items_tree:
        if item.item_type != 'SOCKET' or item.in_out != 'INPUT':
            continue
        if item.name == "Mask Channel":
            item.default_value = MASK_CHANNEL
        elif item.name == "Mask Threshold":
            item.default_value = THRESHOLD
        elif item.name == "Mask Cutout":
            item.default_value = cutout
        elif item.name == "Camera":
            item.default_value = camera
        elif item.name == "Outline Material":
            item.default_value = outline_material
    for node in group.nodes:
        if node.type != 'GROUP' or node.node_tree is None or node.node_tree.name != CUTOUT:
            continue
        for link in list(node.inputs["Mask"].links):
            group.links.remove(link)
        node.inputs["Mask"].default_value = image
    return group


def coverage():
    """Share of the frame whose alpha is above 0.5."""
    path = os.path.join(tempfile.gettempdir(), "uma_outline_cutout_gate.png")
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    alpha = pixels.reshape(-1, 4)[:, 3]
    bpy.data.images.remove(image)
    return 100.0 * (alpha > 0.5).mean()


def fixture(mask_source, cutout):
    """A plane that covers the mask, with only the shell visible, and its covered area in percent."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    append("NodeTree", GROUP)
    image, _ = mask_source()          # after the reset: it drops datablocks loaded before it
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in {
        item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items} else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True

    bpy.ops.mesh.primitive_grid_add(x_subdivisions=SUBDIVISIONS, y_subdivisions=SUBDIVISIONS)
    obj = bpy.context.object
    obj.name = "cutout fixture"
    hidden = bpy.data.materials.new("hidden surface")
    hidden.use_nodes = True
    hidden.node_tree.nodes.clear()
    hidden.node_tree.nodes.new("ShaderNodeOutputMaterial")
    hidden.node_tree.nodes.new("ShaderNodeBsdfTransparent")
    hidden.node_tree.links.new(hidden.node_tree.nodes["Transparent BSDF"].outputs[0],
                               hidden.node_tree.nodes["Material Output"].inputs["Surface"])
    obj.data.materials.append(hidden)                     # the surface draws nothing, so only the shell shows

    visible = bpy.data.materials.new("visible shell")
    visible.use_nodes = True
    visible.node_tree.nodes.clear()
    visible.node_tree.nodes.new("ShaderNodeOutputMaterial")
    emission = visible.node_tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (1.0, 0.0, 1.0, 1.0)
    visible.node_tree.links.new(emission.outputs[0], visible.node_tree.nodes["Material Output"].inputs["Surface"])

    bpy.ops.object.camera_add(location=(0.0, 0.0, 5.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 2.2
    scene.camera = camera

    modifier = obj.modifiers.new(GROUP, 'NODES')
    modifier.node_group = outline_group(image, cutout, camera, visible)
    for name, value in (("Mask Channel", MASK_CHANNEL), ("Mask Threshold", THRESHOLD), ("Mask Cutout", cutout)):
        if not set_value(modifier, name, value):
            raise SystemExit("could not set %r - the group has no such socket" % name)
    return coverage()


def surface_branch_links():
    """How many links the shell's join socket takes, and whether the model's own geometry is still one of them."""
    group = bpy.data.node_groups[GROUP]
    for node in group.nodes:
        if node.type == 'JOIN_GEOMETRY' and any("Geometry to Instance" in (link.from_node.name for link in socket.links)
                                               for socket in node.inputs):
            for socket in node.inputs:
                sources = [link.from_node.name for link in socket.links]
                if "Geometry to Instance" in sources:
                    return len(sources), sources
    return 0, []


def main():
    out, selftest = arguments()
    report = []

    def say(line):
        print(line)
        report.append(line)

    def finish(checks):
        for name, passed, detail in checks:
            say("CHECK %-52s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("\n".join(report) + "\n")
        return 0 if all(passed for _, passed, _ in checks) else 1

    if selftest:
        results = {}
        for label, value, cutout in (("white, cut on", 1.0, True),
                                     ("black, cut on", 0.0, True),
                                     ("black, cut off", 0.0, False)):
            results[label] = fixture(lambda v=value: flat_mask(v), cutout)
            say("SELFTEST %-14s shell covers %.2f%% of the frame" % (label, results[label]))
        white, black_on, black_off = (results["white, cut on"], results["black, cut on"], results["black, cut off"])
        return finish([
            ("an all-white mask changes nothing", abs(white - black_off) < 0.5,
             "%.2f%% against %.2f%%" % (white, black_off)),
            ("an all-black mask empties the frame", black_on < 0.5, "%.2f%% covered" % black_on),
            ("a mask with the cut off covers the frame", black_off > 50.0, "%.2f%% covered" % black_off),
        ])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    append("NodeTree", GROUP)
    wanted = ("Mask", "Mask Channel", "Mask Threshold", "Mask Cutout")
    present = [name for name in wanted if socket_identifier(bpy.data.node_groups[GROUP], name) is not None]
    missing = sorted(set(wanted) - set(present))
    if CUTOUT not in bpy.data.node_groups:
        missing.append(CUTOUT)
    if missing:
        say("MISSING " + ", ".join(missing))
        return finish([
            ("the group offers the cutout path", False, "missing: " + ", ".join(missing)),
            ("the surface branch is still joined", False, "not checked - the group was not patched"),
            ("the shell covers the cut-out texels", False, "not checked - nothing can cut the shell"),
            ("the cut-on frame drops by the mask's share", False, "not checked - nothing can cut the shell"),
            ("the cut is surgical", False, "not checked - nothing can cut the shell"),
        ])

    links, sources = surface_branch_links()
    _, pixels = load_mask(MASK)
    share = 100.0 * (pixels[:, :, MASK_CHANNEL] < THRESHOLD).mean()
    say("MASK %s channel %d: %.1f%% of its texels are below %.2f"
        % (os.path.basename(MASK), MASK_CHANNEL, share, THRESHOLD))
    off = fixture(lambda: load_mask(MASK), cutout=False)
    on = fixture(lambda: load_mask(MASK), cutout=True)
    drop = off - on
    say("FIXTURE shell covers %.2f%% with the cut off, %.2f%% with it on (drop %.2f points)"
        % (off, on, drop))
    kept = 100.0 * on / off if off else 0.0

    return finish([
        ("the group offers the cutout path", True, "all four sockets plus " + CUTOUT),
        ("the surface branch is still joined", links >= 2 and "Geometry to Instance" in sources,
         "join takes %d links: %s" % (links, ", ".join(sources))),
        ("the shell covers the cut-out texels", off > 50.0, "%.2f%% of the frame" % off),
        ("the cut-on frame drops by the mask's share", drop >= MIN_DROP and drop <= share * 3 + 1.0,
         "%.2f points against the mask's %.1f%%" % (drop, share)),
        ("the cut is surgical", kept > 80.0, "%.1f%% of the shell kept" % kept),
    ])


if __name__ == "__main__":
    sys.exit(main())

