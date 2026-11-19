"""The outline shell is cut where the character's own material cuts.

    blender --background --factory-startup --python Tools/verify_outline_cutout.py -- [<out.txt>] [--mask <png>] [--selftest]

Rice Shower's dress hem is a `_CutoffType = 3` discard on the `*_base` map's blue channel (3.6% of its texels
below 0.5 - the scalloped lace, measured in `../uma_addon_agemasen/docs/OUTLINES.md`). The shell `Uma Outlines`
builds is geometry, so it drew straight across that hole and the hem came out filled with the outline's colour.
The game has no such problem because its outline is a second pass in the same shader and re-runs the same
`discard`.

The fix under test does it in the **material**: the shading step copies `Uma Outline Material`, copies the
`Umaviewer Outline material` group inside it, and wraps the socket that decides the shell's transparency

    Mix Shader.Factor  ◀── MAXIMUM ──┬── whatever the material already put there
                                     └── MULTIPLY ◀── LESS_THAN(mask.blue, 0.5)
                                               ◀── Attribute('uma_cutout')

so a marked face over a hole is forced fully transparent and everything else is left exactly as the library
decided. An unmarked face forces 0 through the `MULTIPLY` and never reaches the factor at all, which is what
keeps one mask per character: the character is *one mesh*, so a body mask sampled at the hair's UVs would
otherwise punch holes in the hair.

Three measurements this gate rests on, all taken on 5.2 and none of them guessable from the graph:

* **The polarity.** `Factor = 1` is the Transparent BSDF, so 1 is invisible and 0 is drawn - a constant pinned
  on the factor draws 82.13% of a plane at `0.0`, 79.32% (alpha 0.415) at `0.5` and **0.00%** at `1.0`, in
  `Umashaders.blend` and `Umashaders-0.2.6.blend` alike.
* **The shell that is seen is its far side.** `Uma Outline Material` culls backfaces and `Uma Outlines` flips the
  shell, so the near side is culled and a hole in the surface shows the *inside* of the shell. A flat plane
  therefore draws **nothing** - which is what made the earlier fixture's numbers untrustworthy - and the closed
  shape below is not a detail of style.
* **The material cannot ride on the modifier.** `properties.inputs[...]` is an `IDPropertyGroup` (writing a
  datablock reports success and binds nothing) and the group's `Set Material` node does not resolve its material
  in the evaluated result. It goes on the object's material slot, and the group copy gets a `Set Material Index`
  node between `Flip Faces` and the join. That join socket is multi-input, so the old link has to be *removed*:
  measured, leaving it in joined the shell twice and the unstyled duplicate drew over the cut - 82.13% of the
  frame with the mask wired and with it cut off alike.

The library is the one both manifests name as their shell's source (`outline.blend` = `Umashaders.blend`), not the
shader library beside it: the two carry different transparency graphs, and the shipped shell wears this one.

The checks, all of them able to fail:

1. **The material's pipe responds** - all-white draws the plane, all-black draws nothing. This is the instrument.
2. **The shading step marks only the faces that carry the mask**, on the CORNER domain (a FACE attribute reads 0
   in a shader).
3. **It binds a copy of the group whose `Set Material Index` *replaces* the `Flip Faces` link**, at the slot the
   cutout material actually sits in - the double-shell bug fails here.
4. **A second run reuses the copy** instead of nesting `Uma Outlines [map] [map]`.
5. **Through the modifier, on a closed shape, the mask's holes are see-through** - the coverage drops by the
   mask's share - and **an unmarked face is never cut**.

`--selftest` runs the instrument alone, with synthetic masks whose answer is known: all-white must draw the
plane, all-black must not.
"""
import os
import sys
import tempfile

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon")
LIBRARY = os.path.join(ADDON, "operators", "shaders", "Umashaders.blend")
#: The map that carries the cut-out for Rice Shower's dress; blue is the channel the design article calls Cutoff.
MASK = os.path.join(os.path.expanduser("~"), "Desktop", "transparent_uma_test", "Texture2D",
                    "tex_bdy1030_00_base.png")
MASK_CHANNEL = 2
THRESHOLD = 0.5
GROUP = "Uma Outlines"
SURFACE = "Uma Outline Material"
SHADER = "Uma Shader"
MARK = "uma_cutout"
#: The phrase the fix is labelled with inside a saved file - a frame title in the node trees and an ID property on
#: the datablocks. It is the string a person searches for in a `.blend` months later, so it is spelled here as
#: well as in the add-on: the gate asserts it is still attached, and the two have to agree.
PHRASE = "outline transparent section fix"
NOTE_PROPERTY = "uma_note"
RESOLUTION = 256
#: A cut that hides 3.6% of the mask must show up as at least this much of a drop, in **mean alpha** percentage
#: points. Measured across runs the drop is 1.3-2.4 points - the cut frame's own antialiasing moves it, while the
#: uncut frame lands on 46.46 every time - so the bar sits at 0.5: a third of the smallest honest run, and still
#: fatal for "the cut did nothing", which reads 0.00.
MIN_DROP = 0.5


def arguments():
    global MASK, LIBRARY
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    selftest = "--selftest" in argv
    rest = []
    index = 0
    while index < len(argv):
        if argv[index] == "--mask" and index + 1 < len(argv):
            MASK = argv[index + 1]
            index += 2
        elif argv[index] == "--library" and index + 1 < len(argv):
            LIBRARY = argv[index + 1]
            index += 2
        else:
            if not argv[index].startswith("--"):
                rest.append(argv[index])
            index += 1
    return (rest[0] if rest else None), selftest


def append(kind, name):
    bpy.ops.wm.append(directory=os.path.join(os.path.abspath(LIBRARY), kind), filename=name)


def engine(scene):
    engines = {item.identifier for item in scene.render.bl_rna.properties['engine'].enum_items}
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True


def coverage(label):
    """Share of the frame whose alpha is above 0.5 - what the shell actually draws."""
    path = os.path.join(tempfile.gettempdir(), "uma_outline_cutout_gate_%s.png" % label)
    scene = bpy.context.scene
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    alpha = pixels.reshape(-1, 4)[:, 3]
    bpy.data.images.remove(image)
    # two numbers, because they answer different questions: the share of the frame with anything drawn, and the
    # mean alpha, which is what stays steady when the cut's own edges land on the 0.5 boundary (measured: the
    # count moved 1.2-2.4 points between identical runs, the mean did not)
    return 100.0 * (alpha > 0.5).mean(), 100.0 * float(alpha.mean())


def load_mask(path):
    image = bpy.data.images.load(os.path.abspath(path), check_existing=False)
    width, height = image.size
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return image, pixels.reshape(height, width, 4)


def flat_mask(value, size=16):
    image = bpy.data.images.new("selftest %s" % ("white" if value else "black"), width=size, height=size)
    image.pixels.foreach_set(np.full(size * size * 4, value, dtype=np.float32).tolist())
    image.update()
    image.pack()
    return image


def flat_material(name, colour=(1.0, 0.0, 1.0, 1.0), transparent=False):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    tree.nodes.new("ShaderNodeOutputMaterial")
    if transparent:
        shader = tree.nodes.new("ShaderNodeBsdfTransparent")
    else:
        shader = tree.nodes.new("ShaderNodeEmission")
        shader.inputs["Color"].default_value = colour
    tree.links.new(shader.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return material


def mark_faces(obj, value):
    """The attribute the shading step writes: 1 means "this face may be cut". CORNER, because a shader reads 0
    from a FACE attribute."""
    mesh = obj.data
    attribute = mesh.attributes.get(MARK) or mesh.attributes.new(MARK, 'FLOAT', 'CORNER')
    attribute.data.foreach_set("value", [float(value)] * len(attribute.data))


def load_shading_module():
    """The add-on's own shading module, so this gate calls the wiring the operator calls."""
    try:
        import addon_utils
        addon_utils.enable("bl_ext.user_default.uma_addon")
        import importlib
        return importlib.import_module(
            "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    except Exception as error:                       # noqa: BLE001 - reported as a failed check, not raised
        print("[cutout] the add-on's shading module did not import: %s: %s" % (type(error).__name__, error))
        return None


def material_fixture(shading, mask_source):
    """The instrument: the wired material on a plane, where its own alpha is the whole answer.

    A plane is right *here* and wrong behind the modifier - the material is being asked whether it responds, and
    no shell is involved. (Behind `Uma Outlines` a plane draws nothing at all, because the flipped shell's only
    side faces away from the camera and the material culls backfaces.)
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    engine(bpy.context.scene)
    append("Material", SURFACE)
    image = mask_source()
    cutout = shading.outline_cutout_material(bpy.data.materials[SURFACE], image, "cutout-gate")
    if cutout is None:
        return None
    bpy.ops.mesh.primitive_plane_add(size=2.0)
    plane = bpy.context.object
    plane.data.materials.append(cutout)
    mark_faces(plane, 1.0)
    bpy.ops.object.camera_add(location=(0.0, 0.0, 5.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 2.2
    bpy.context.scene.camera = camera
    return coverage("material_%s" % image.name.replace(" ", "_"))


def shell_fixture(shading, mask_path):
    """`apply_cutout` on a two-slot mesh, inside a closed shape, then the render and the wiring's own numbers.

    Two slots on purpose: one wears the shader and one does not, so "the mask is scoped to the faces that carry
    it" is a number rather than a hope. A sphere on purpose too: the shell's far side is what a hole exposes, and
    a flat sheet has none.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    engine(scene)
    append("NodeTree", GROUP)
    append("NodeTree", SHADER)
    image, pixels = load_mask(mask_path)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32)
    obj = bpy.context.object
    obj.name = "cutout fixture"
    mesh = obj.data
    shaded, bare = flat_material("shaded", transparent=True), flat_material("bare", transparent=True)
    mesh.materials.append(shaded)
    mesh.materials.append(bare)
    tree = shaded.node_tree
    group_node = tree.nodes.new("ShaderNodeGroup")
    group_node.node_tree = bpy.data.node_groups[SHADER]
    image_node = tree.nodes.new("ShaderNodeTexImage")
    image_node.image = image
    tree.links.new(image_node.outputs["Color"], group_node.inputs["Base Texture"])
    for polygon in mesh.polygons:
        polygon.material_index = polygon.index % 2            # slot 0 on the even faces, slot 1 on the odd ones
    on_shader = sum(1 for polygon in mesh.polygons if polygon.material_index == 0)

    bpy.ops.object.camera_add(location=(0.0, 0.0, 5.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 2.6
    scene.camera = camera
    group = bpy.data.node_groups[GROUP]
    for item in group.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
            item.default_value = camera
    modifier = obj.modifiers.new(GROUP, 'NODES')
    modifier.node_group = group
    manifest = {"id": "umashader-0.2.6", "parts": [{"group": SHADER}], "outline": {"group": GROUP}}

    report = shading.apply_cutout(None, modifier, obj, manifest, GROUP)
    bound = modifier.node_group
    checks = []

    # 2. the mark, on the domain a shader reads
    attribute = mesh.attributes.get(shading.CUTOUT_ATTRIBUTE)
    values = [0.0] * len(attribute.data) if attribute is not None else []
    if values:
        attribute.data.foreach_get("value", values)
    marked_loops = sum(1 for value in values if value)
    expected_loops = sum(len(polygon.loop_indices) for polygon in mesh.polygons if polygon.material_index == 0)
    checks.append(("the shading step marks only the faces that carry the mask",
                   attribute is not None and attribute.domain == 'CORNER' and marked_loops == expected_loops,
                   "%s/%s corner(s) marked of %d expected, domain %s"
                   % (marked_loops, len(values), expected_loops,
                      attribute.domain if attribute is not None else "no attribute")))

    # 3. the binding: the slot node replaces the Flip Faces link, and points at the material's own slot
    slot_node = bound.nodes.get(shading.CUTOUT_MARK + " Slot") if bound is not None else None
    cutout_material = (mesh.materials[-1] if len(mesh.materials) > 2 else None)
    index = (int(slot_node.inputs["Material Index"].default_value) if slot_node is not None else -1)
    at_material = 0 <= index < len(mesh.materials) and mesh.materials[index] == cutout_material
    joins = [node for node in (bound.nodes if bound is not None else []) if node.type == 'JOIN_GEOMETRY']
    flip = [node for node in (bound.nodes if bound is not None else []) if node.type == 'FLIP_FACES']
    replaced = False
    if slot_node is not None and flip:
        for join in joins:
            for socket in join.inputs:
                sources = [link.from_node.name for link in socket.links]
                if slot_node.name in sources:
                    replaced = flip[0].name not in sources
    checks.append(("the copy hands the shell the material's own slot",
                   bound is not None and slot_node is not None and at_material and replaced,
                   "group %s, index %d (%s), %s where Flip Faces fed the join"
                   % (bound.name if bound is not None else "none", index,
                      mesh.materials[index].name if at_material else "not the cutout material",
                      "slot node replaces it" if replaced else "BOTH - the shell is joined twice")))

    # 4. a second run must not nest the copy
    shading.apply_cutout(None, modifier, obj, manifest, GROUP)
    copies = sorted(entry.name for entry in bpy.data.node_groups if entry.name.startswith(GROUP + " ["))
    checks.append(("a second run reuses the copy", len(copies) == 1 and modifier.node_group.name == copies[0],
                   "copies: %s" % (", ".join(copies) or "none")))

    # 5. the note: the phrase a future reader searches for, in the frame and on the datablocks
    phrase = getattr(shading, "CUTOUT_NOTE", PHRASE)
    note_property = getattr(shading, "CUTOUT_NOTE_PROPERTY", NOTE_PROPERTY)
    frames = [node for node in (bound.nodes if bound is not None else [])
              if node.type == 'FRAME' and phrase in (node.label or "")]
    in_frame = slot_node is not None and any(slot_node.parent is not None
                                             and slot_node.parent.name == frame.name for frame in frames)
    on_group = bound is not None and phrase in str(bound.get(note_property, ""))
    on_material = cutout_material is not None and phrase in str(
        cutout_material.get(note_property, ""))
    checks.append(("the fix is labelled where a reader will find it",
                   in_frame and on_group and on_material,
                   "%r: %d frame(s) around the slot node, on the group %s, on the material %s"
                   % (phrase, len(frames), "yes" if on_group else "NO", "yes" if on_material else "NO")))

    # 5. the cut, through the modifier, on the closed shape
    share = 100.0 * (pixels[:, :, MASK_CHANNEL] < THRESHOLD).mean()
    cut_share, cut_mean = coverage("shell_cut")
    mark_faces(obj, 0.0)
    uncut_share, uncut_mean = coverage("shell_uncut")
    mark_faces(obj, 1.0)
    drop = uncut_mean - cut_mean
    checks.append(("through the modifier the mask's holes are see-through",
                   drop >= MIN_DROP and drop <= share * 2 + 1.0,
                   "mean alpha %.2f against %.2f uncut, a %.2f point drop (%.2f%% of the frame against "
                   "%.2f%%; the mask is %.1f%% of its texels)"
                   % (cut_mean, uncut_mean, drop, cut_share, uncut_share, share)))
    checks.append(("an unmarked face is never cut", uncut_mean > cut_mean + MIN_DROP,
                   "mean alpha %.2f with the faces unmarked, against %.2f cut" % (uncut_mean, cut_mean)))
    if report is None:
        checks.append(("apply_cutout reports what it did", False, "it returned nothing"))
    else:
        checks.append(("apply_cutout reports what it did", True, report))
    return checks


def manifest_checks(shading):
    """The two facts that decide *whether* the cutout - and the offset that rides behind it - applies at all.

    Both were literals in the add-on: the shader's group name defaulted to `"Uma Shader"` (right for the 0.2.6 library,
    wrong for Spork's `Simple Diff + Shaded`), and the base map was looked up as a *group input* called `Base Texture`
    (which Spork's group does not have - its inputs are `Diffuse`, `Shaded`, `Base`). With either wrong, every slot
    resolved to no image, `cutout_mask_for` returned no mask, and `apply_cutout` returned before `bind_cutout` - so the
    cutout *and the whole exported-normal offset* silently did not apply, while the one console line complained about a
    missing base map and said nothing about normals.

    No fixtures needed, so this runs in `--selftest` too. Measured on a Spork-shaded character before the fix: 0
    direction nodes and no offset switch; after: "outline direction now UV4 (100% unit, 88% signed)", the offset
    replacement, and 17,506 faces marked on `tex_bdy1030_00_base.png`.
    """
    manifest_module = getattr(shading, "ShaderManifest", None)
    group_names_of = getattr(shading, "shader_group_names", None)
    base_node_of = getattr(shading, "base_map_node_name", None)
    if group_names_of is None or base_node_of is None:
        # the pre-fix add-on had a single hardcoded group name and no notion of a declared base node, so this check has
        # nothing to read: report it red rather than letting an AttributeError stand in for a verdict
        return [("the shader's group and base map come from its manifest", False,
                 "the add-on exposes no manifest-driven group name / base node (shader_group_names=%r, "
                 "base_map_node_name=%r)" % (group_names_of, base_node_of))]
    expected = {"umashader-0.2.6": ("Uma Shader", "Base Map"), "spork-1.0": ("Simple Diff + Shaded", "Base Map")}
    wanted, problems = {}, []
    for shader_id, (wanted_group, wanted_node) in expected.items():
        manifest = None
        if manifest_module is not None:
            try:
                manifest, _ = manifest_module.load(shader_id)
            except Exception as error:                        # noqa: BLE001 - reported, not raised
                problems.append("%s: %s" % (shader_id, error))
        if manifest is None:
            problems.append("%s: no manifest" % shader_id)
            continue
        wanted[shader_id] = (tuple(group_names_of(manifest)), base_node_of(manifest))
    wrong = [shader for shader, (names, base_node) in wanted.items()
             if not names or names[0] != expected[shader][0] or base_node != expected[shader][1]]
    return [("the shader's group and base map come from its manifest",
             len(wanted) == len(expected) and not wrong and not problems,
             " / ".join("%s -> %s, %r" % (shader, names, base_node)
                        for shader, (names, base_node) in sorted(wanted.items()))
             + ("" if not problems else " | problems: %s" % "; ".join(problems)))]


def main():
    out, selftest = arguments()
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

    shading = load_shading_module()
    if shading is None:
        return finish([("the add-on's operators import", False,
                        "is it installed as an extension (bl_ext.user_default.uma_addon)?")])

    if selftest:
        white = material_fixture(shading, lambda: flat_mask(1.0))
        black = material_fixture(shading, lambda: flat_mask(0.0))
        if white is None or black is None:
            return finish([("the material's pipe responds", False,
                            "outline_cutout_material returned nothing - no transparency pipe to feed")])
        # `coverage()` returns two numbers - the share of the frame drawn and the mean alpha - and printing the tuple
        # with one placeholder raised `TypeError: not all arguments converted` on the line after the fixtures had
        # already rendered. The gate therefore crashed before it could report anything, which is the failure mode
        # docs/REGRESSIONS.md calls out for gates nobody runs: it looked like a tool that had nothing to say.
        say("SELFTEST all-white mask: the material draws %.2f%% of the plane (mean alpha %.2f)"
            % (white[0], white[1]))
        say("SELFTEST all-black mask: the material draws %.2f%% of the plane (mean alpha %.2f)"
            % (black[0], black[1]))
        return finish([
            ("an all-white mask leaves the shell drawn", white[0] > 50.0, "%.2f%% of the frame" % white[0]),
            ("an all-black mask draws nothing", black[0] < 0.5, "%.2f%% of the frame" % black[0]),
        ] + manifest_checks(shading))

    checks = [] + manifest_checks(shading)
    # 9: the two facts that decide *whether* the cutout - and the exported-normal offset that rides behind it - applies
    # the manifest check is a function so it runs in --selftest too - it needs no fixtures, and it is the check that
    # would have caught Spork's shader silently losing the cutout *and* the offset
    white = material_fixture(shading, lambda: flat_mask(1.0))
    black = material_fixture(shading, lambda: flat_mask(0.0))
    checks.append(("the material's pipe responds to the mask",
                   white is not None and black is not None and white[0] > 50.0 and black[0] < 0.5 and white[1] > 50.0 and black[1] < 0.5,
                   "all-white draws %.2f%%, all-black draws %.2f%% of the plane"
                   % (white[0] if white is not None else -1.0, black[0] if black is not None else -1.0)))

    if not os.path.exists(MASK):
        checks.append(("the mask is there to sample", False, "missing: %s" % MASK))
        return finish(checks)
    _, pixels = load_mask(MASK)
    say("MASK %s channel %d: %.1f%% of its texels are below %.2f"
        % (os.path.basename(MASK), MASK_CHANNEL, 100.0 * (pixels[:, :, MASK_CHANNEL] < THRESHOLD).mean(),
           THRESHOLD))
    return finish(checks + shell_fixture(shading, MASK))


if __name__ == "__main__":
    sys.exit(main())


