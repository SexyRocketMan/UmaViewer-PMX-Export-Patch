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
def find_node(group, name, depth=0):
    """A node by name in ``group`` **or in a sub-group it instances**, so one check reads both routes.

    The mechanism lives in the tree itself when the library builds it (the default now, as sub-groups) and in the
    group's top level when the add-on injected it - the check that the shell is cut where the material cuts should not
    care which.
    """
    if group is None:
        return None
    node = group.nodes.get(name)
    if node is not None:
        return node
    if depth >= 3:
        return None
    for child in group.nodes:
        if child.type == 'GROUP' and child.node_tree is not None:
            found = find_node(child.node_tree, name, depth + 1)
            if found is not None:
                return found
    return None


def find_frames(group, phrase, depth=0):
    """Every frame labelled ``phrase`` in ``group`` or a sub-group it instances."""
    if group is None:
        return []
    found = [node for node in group.nodes
             if node.type == 'FRAME' and phrase in (node.label or "") or phrase in (node.name or "") and node.type == 'FRAME']
    if depth < 3:
        for child in group.nodes:
            if child.type == 'GROUP' and child.node_tree is not None:
                found.extend(find_frames(child.node_tree, phrase, depth + 1))
    return found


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
    """The add-on's own shading module, so this gate calls the wiring the operator calls.

    `mmd_tools` comes with it: the tokens this gate is about live on `material.mmd_material.comment`, which that
    add-on registers - reading them off a mock would test the mock.
    """
    try:
        import addon_utils
        addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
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


def ensure_mmd():
    """`bpy.ops.wm.read_factory_settings` drops every add-on, and `mmd_material` comes back only when mmd_tools is
    enabled again - so each fixture that resets the file asks for it before writing a comment."""
    import addon_utils
    if hasattr(bpy.types.Material, "mmd_material"):
        return True
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    return hasattr(bpy.types.Material, "mmd_material")


def token_material(name, comment, group=None, image=None):
    """A material with a pmx comment on it, and optionally our shader group and an image behind its base socket.

    `mmd_material` is a pointer mmd_tools registers, so this needs that add-on enabled - which is the point: the
    tokens are read off the *real* place the exporter writes them, not off a mock.
    """
    material = flat_material(name, transparent=True)
    material.mmd_material.comment = comment
    if group is not None:
        tree = material.node_tree
        group_node = tree.nodes.new("ShaderNodeGroup")
        group_node.node_tree = group
        if image is not None:
            image_node = tree.nodes.new("ShaderNodeTexImage")
            image_node.image = image
            tree.links.new(image_node.outputs["Color"], group_node.inputs["Base Texture"])
    return material


def token_fixture(shading, mask_source):
    """`material_cutout` against the tokens the exporter writes - no mesh, no render, so this runs in `--selftest`.

    Three rules, and each one is a defect this file has had or would have had:

    * `cutoff_type=3` with `cutoff=` is the material's own threshold, per material - one number for the whole
      character cut the body's `Alpha` sheets at 0.5 where the export says 0.2;
    * `cutoff_type=1` is the diffuse alpha, which the shell cannot sample, so it is **skipped** rather than
      approximated by a base-map test nobody asked for;
    * the mask is found from the export's `triple=` token alone, so a material wearing someone else's shader - or no
      shader of ours at all - still contributes its cut.
    """
    checks = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ensure_mmd()
    cut_of = getattr(shading, "material_cutout", None)
    if cut_of is None:
        # the pre-fix add-on decided the cut from one hardcoded channel and threshold for the whole character, so the
        # tokens were not read at all: report that as the failure rather than letting an AttributeError stand in
        return [("the tokens decide the cut", False,
                 "the add-on has no material_cutout - it reads no cutoff_type= / cutoff= token, and `triple=` only "
                 "for nothing at all")]
    image = mask_source()
    image.name = "tex_selftest_00_base.png"
    cases = [
        ("type 3 with a threshold", "uma1 triple=tex_selftest_00_base cutoff_type=3 cutoff=0.2", True,
         "tex_selftest_00_base.png", 2, 0.2),
        ("type 3, no threshold token", "uma1 triple=tex_selftest_00_base cutoff_type=3", True,
         "tex_selftest_00_base.png", 2, 0.5),
        # the tail on Curren Chan 1038 carries `cutoff=` and no type at all
        ("no type, a threshold", "uma1 triple=tex_selftest_00_base cutoff=0.35", True,
         "tex_selftest_00_base.png", 2, 0.35),
        ("type 1 is the diffuse alpha", "uma1 triple=tex_selftest_00_base cutoff_type=1 cutoff=0.5", False,
         "", 0, 0.0),
        ("no tokens at all, no base map", "uma1 toon_step=0.4", False, "", 0, 0.0),
    ]
    verdicts = []
    for label, comment, wanted, wanted_image, wanted_channel, wanted_threshold in cases:
        material = token_material("selftest %s" % label, comment)
        spec = cut_of(material, None)
        if spec is None:
            got = (False, "", 0, 0.0)
        else:
            got = (True, spec[0].name, spec[1], spec[2])
        ok = (got[0] == wanted
              and (not wanted or (got[1] == wanted_image and got[2] == wanted_channel
                                  and abs(got[3] - wanted_threshold) < 1e-6)))
        verdicts.append((label, ok, "%s" % (("none" if not got[0] else
                                             "%s channel %d below %.2f (%s)" % (got[1], got[2], got[3],
                                                                                spec[3])))))
    for label, ok, detail in verdicts:
        checks.append(("the tokens decide the cut: %s" % label, ok, detail))
    # a material named after its mask, with nothing else to go on
    named = token_material("mtl_selftest_00", "uma1 toon_step=0.4")
    spec = cut_of(named, None)
    checks.append(("a material named after its mask finds it with no tokens",
                   spec is not None and spec[0] is image,
                   "none" if spec is None else "%s channel %d below %.2f (%s)"
                   % (spec[0].name, spec[1], spec[2], spec[3])))

    # the unshaded-character route: the mask exists only as a file beside the model, named by the token alone.
    # Measured, this is the normal case - `mmd_tools` imports no `*_base` map at all.
    folder = os.path.join(tempfile.gettempdir(), "uma_outline_cutout_gate_textures")
    os.makedirs(folder, exist_ok=True)
    beside = os.path.join(folder, "tex_selftest_00_diff.png")
    wanted_file = os.path.join(folder, "tex_selftest_onfile_base.png")
    for path in (beside, wanted_file):
        scratch = bpy.data.images.new("scratch %s" % os.path.basename(path), width=8, height=8)
        scratch.pixels.foreach_set([0.3] * (8 * 8 * 4))
        scratch.filepath_raw = path
        scratch.file_format = 'PNG'
        scratch.save()
        bpy.data.images.remove(scratch)
    # only the diffuse map is "imported"; the mask stays on disk, exactly as a real import leaves it
    bpy.data.images.load(beside, check_existing=False)
    onfile = token_material("selftest on disk", "uma1 triple=tex_selftest_onfile_base cutoff_type=3 cutoff=0.4")
    spec = cut_of(onfile, None)
    checks.append(("a mask that is only a file beside the model is loaded",
                   spec is not None and spec[0].name.startswith("tex_selftest_onfile_base")
                   and abs(spec[2] - 0.4) < 1e-6
                   and spec[0].colorspace_settings.name == 'Non-Color',
                   "none" if spec is None else "%s channel %d below %.2f, colorspace %r (%s)"
                   % (spec[0].name, spec[1], spec[2], spec[0].colorspace_settings.name, spec[3])))
    return checks


def exclude_switch_ok(group, delete_node):
    """Whether the delete node's `Selection` is driven by the switch this mechanism adds, not left on a constant."""
    selection = delete_node.inputs["Selection"]
    for link in selection.links:
        node = link.from_node
        if node.type == 'MATH' and node.operation == 'MULTIPLY':
            for socket in node.inputs:
                if socket.is_linked and socket.links[0].from_node.type == 'GROUP_INPUT':
                    return True
    return False


def shell_fixture(shading, mask_path):
    """`apply_cutout` on a three-slot mesh, inside a closed shape, then the render and the wiring's own numbers.

    Three slots on purpose: one cut by a mask found through our shader group (the default 0.5), one cut by a mask
    named in its own `triple=` token at the material's own 0.2, and one that says nothing and must never be cut. A
    sphere on purpose too: the shell's far side is what a hole exposes, and a flat sheet has none.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    engine(scene)
    ensure_mmd()
    append("NodeTree", GROUP)
    append("NodeTree", SHADER)
    image, pixels = load_mask(mask_path)
    other = bpy.data.images.new("tex_selftest_hugette_base", width=8, height=8)
    other.pixels.foreach_set([1.0] * (8 * 8 * 4))
    other.pack()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32)
    obj = bpy.context.object
    obj.name = "cutout fixture"
    mesh = obj.data
    # slot 0: our shader carries the image; slot 1: a token names a different one at 0.2; slot 2: says nothing
    shaded = token_material("shaded", "uma1 toon_step=0.4", group=bpy.data.node_groups[SHADER], image=image)
    tokenised = token_material("tokenised", "uma1 triple=tex_selftest_hugette_base cutoff_type=3 cutoff=0.2")
    bare = flat_material("bare", transparent=True)
    # a fourth slot whose material *blends* - the viewer's own marker for an alpha-shaded part is the word in the name,
    # and a hull over such a part is what filled Curren Chan's lace veil, so it must get no shell at all
    blended = flat_material("mtl_selftest_Alpha0", transparent=True)
    for material in (shaded, tokenised, bare, blended):
        mesh.materials.append(material)
    for polygon in mesh.polygons:
        polygon.material_index = polygon.index % 4
    counts = {index: sum(1 for polygon in mesh.polygons if polygon.material_index == index) for index in range(4)}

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

    # 2. the mark, on the domain a shader reads, and only on the slots that cut
    attribute = mesh.attributes.get(shading.CUTOUT_ATTRIBUTE)
    values = [0.0] * len(attribute.data) if attribute is not None else []
    if values:
        attribute.data.foreach_get("value", values)
    marked_loops = sum(1 for value in values if value)
    expected_loops = sum(len(polygon.loop_indices) for polygon in mesh.polygons if polygon.material_index in (0, 1))
    checks.append(("the shading step marks only the faces that carry a mask",
                   attribute is not None and attribute.domain == 'CORNER' and marked_loops == expected_loops,
                   "%s/%s corner(s) marked of %d expected (slots 0 and 1: %d + %d face(s)), domain %s"
                   % (marked_loops, len(values), expected_loops, counts[0], counts[1],
                      attribute.domain if attribute is not None else "no attribute")))

    # 3. one group copy, and the slot read per face from a face attribute
    slot_node = find_node(bound, shading.CUTOUT_MARK + " Slot")
    source = find_node(bound, shading.CUTOUT_MARK + " Slots")
    linked = (slot_node is not None
              and [link.from_node.name for link in slot_node.inputs["Material Index"].links]
              == [source.name] if source is not None else False)
    name_socket = source.inputs["Name"].default_value if source is not None else ""
    # the attribute name the add-on uses, read off the module so a rename cannot leave this check testing a constant
    slot_attribute = getattr(shading, "SHELL_SLOT_ATTRIBUTE", "uma_shell_slot")
    slots = mesh.attributes.get(slot_attribute)
    per_face = [0] * len(mesh.polygons)
    if slots is not None:
        slots.data.foreach_get("value", per_face)
    cut_materials = {}
    for index, material in enumerate(mesh.materials):
        if material is not None and material.name.startswith(shading.CUTOUT_MATERIAL + " ["):
            cut_materials[index] = material
    # each face points at a cutout material when its own material cuts, and at one plain slot when it does not
    consistent = True
    detail = []
    for polygon in mesh.polygons:
        slot = per_face[polygon.index] if per_face else -1
        if polygon.material_index in (0, 1):
            material = cut_materials.get(slot)
            if material is None:
                consistent = False
                detail.append("face %d (slot %d) -> %d, not a cutout" % (polygon.index, polygon.material_index, slot))
        elif slot == getattr(shading, "NO_SHELL_SLOT", -1):
            # only a blended material may say -1, and it must be pointed at no cutout
            if polygon.material_index != 3:
                consistent = False
                detail.append("face %d (slot %d) -> -1, but that material does not blend"
                              % (polygon.index, polygon.material_index))
        elif slot in cut_materials:
            consistent = False
            detail.append("face %d (bare) -> %d, a cutout" % (polygon.index, slot))
    # the hole test lives inside the group copy the cutout material wears, not beside its output
    thresholds = set()
    for material in cut_materials.values():
        for node in material.node_tree.nodes:
            if node.type != 'GROUP' or node.node_tree is None:
                continue
            for inner in node.node_tree.nodes:
                if inner.name == "UMA_Cutout Hole":
                    thresholds.add(round(inner.inputs[1].default_value, 4))
    thresholds = sorted(thresholds)
    # the blended material's faces must carry the sentinel, and the group copy must have the node that deletes them
    excluded_faces = sum(1 for polygon in mesh.polygons if per_face and per_face[polygon.index] == -1)
    delete_node = find_node(bound, shading.CUTOUT_MARK + " NoShell")
    deleted = (delete_node is not None and delete_node.bl_idname == "GeometryNodeDeleteGeometry"
               and exclude_switch_ok(bound, delete_node))
    checks.append(("a blended material's faces are deleted from the shell",
                   excluded_faces == counts[3] and counts[3] > 0 and deleted,
                   "%d face(s) marked %d, of %d on the blended slot; delete node %r gated by a switch: %s"
                   % (excluded_faces, getattr(shading, "NO_SHELL_SLOT", -1), counts[3],
                      delete_node.bl_idname if delete_node is not None else None, deleted)))
    checks.append(("each shell face is pointed at its own material's cutout",
                   bound is not None and slot_node is not None and linked and consistent
                   and name_socket == slot_attribute
                   and len(cut_materials) == 2 and thresholds == [0.2, 0.5],
                   "group %s reads %r (%s), %d cutout slot(s) %s at thresholds %s%s"
                   % (bound.name if bound is not None else "none", name_socket,
                      "linked" if linked else "NOT linked to the attribute node",
                      len(cut_materials), sorted(cut_materials), thresholds,
                      "" if consistent else " | " + "; ".join(detail[:3]))))

    # 4. a second run must not nest the copy
    shading.apply_cutout(None, modifier, obj, manifest, GROUP)
    copies = sorted(entry.name for entry in bpy.data.node_groups if entry.name.startswith(GROUP + " ["))
    checks.append(("a second run reuses the copy", len(copies) == 1 and modifier.node_group.name == copies[0],
                   "copies: %s" % (", ".join(copies) or "none")))

    # 5. the note: the phrase a future reader searches for, in the frame and on the datablocks
    phrase = getattr(shading, "CUTOUT_NOTE", PHRASE)
    note_property = getattr(shading, "CUTOUT_NOTE_PROPERTY", NOTE_PROPERTY)
    frames = find_frames(bound, phrase)
    in_frame = slot_node is not None and any(slot_node.parent is not None
                                             and slot_node.parent.name == frame.name for frame in frames)
    on_group = bound is not None and phrase in str(bound.get(note_property, ""))
    on_material = bool(cut_materials) and all(phrase in str(material.get(note_property, ""))
                                              for material in cut_materials.values())
    checks.append(("the fix is labelled where a reader will find it",
                   in_frame and on_group and on_material,
                   "%r: %d frame(s) around the slot node, on the group %s, on every cutout material %s"
                   % (phrase, len(frames), "yes" if on_group else "NO", "yes" if on_material else "NO")))

    # 6. the cut, through the modifier, on the closed shape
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
        bpy.ops.wm.read_factory_settings(use_empty=True)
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
        ] + manifest_checks(shading) + token_fixture(shading, lambda: flat_mask(1.0)))

    checks = [] + manifest_checks(shading) + token_fixture(shading, lambda: flat_mask(1.0))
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
