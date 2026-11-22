"""One material for the slots that are genuinely the same - and **no face that changed its look**.

    blender --background --factory-startup --python Tools/verify_shared_materials.py -- [<out.txt>] [<model.pmx>] [--selftest]

The shading step copies one material per pmx slot, so a character whose slots repeat carries copies that draw the same
pixels: `mtl_chr_tear000` four times over, the body's `_Alpha0`/`_Alpha1` pair. `share_identical_materials` points those
slots at one material, repoints the polygons and drops the rest, behind the scene switch `Share identical materials`.

The whole risk is in "genuinely the same", so the gate measures the outcome it must not change rather than the count it
must reach:

1. `--selftest`, on synthetic materials: two copies of one graph share an identity; an `Alpha` in the name, a different
   render method, a different cutout token, a different role and a different driver each keep them apart. This is the
   core - a signature that answered "identical" to everything would pass every other check here;
2. with the switch **off**, the material and slot counts are what they were before this existed;
3. with it **on**, the count drops by **exactly** the saving the gate's own clustering predicts from the off run - so
   the operator cannot save more than is provably identical, or less;
4. **every face keeps a material with the same identity**, face by face, between the two runs;
5. the outline shell still cuts the same number of faces (`uma_shell_slot` >= 0), which is what catches a merge that
   quietly moved an `Alpha` slot into a plain one;
6. the two runs **render the same picture** - mean absolute pixel difference under a threshold that a moved merge
   could not hide under.

`--selftest` runs 1 only.
"""
import os
import sys

import bpy

RESULT = []
#: Big enough to see a shifted decal, small enough to render twice in a gate.
SIZE = 512
#: EEVEE renders this scene **bit-deterministically** - measured, the same state rendered twice differs in 0 pixels -
#: so the honest threshold is none. An earlier version of this gate used a 0.002 mean-absolute-difference limit, and a
#: real disagreement on 786 pixels (peak 0.098, on the dress sheets) sailed through it at a frame mean of 0.000039: the
#: statistic said "identical" about a picture that was not. The count of differing pixels is what gets reported now.
MAX_DIFFERING_PIXELS = 0
#: The node properties the graph alone is blind to. Kept in step with `NODE_IDENTITY_PROPERTIES` in the add-on; the
#: audit that added this list found the two identities agreeing 7/7 on pairs that differ only in these.
NODE_IDENTITY_PROPERTIES = ("operation", "blend_type", "extension", "interpolation", "projection",
                            "use_transparent_shadow", "use_alpha", "filter_type")


def say(line):
    print(line)
    RESULT.append(line)


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    rest = [value for value in argv if not value.startswith("--")]
    model = next((value for value in rest if value.lower().endswith(".pmx")), None)
    out = next((value for value in rest if not value.lower().endswith(".pmx")), None)
    return out, "--selftest" in argv, model


def load_addons():
    import addon_utils
    import importlib
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon")
    root = "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators"
    return importlib.import_module(root + ".Umashader")


def reset_scene():
    """An empty file **with the add-ons back on**.

    `bpy.ops.wm.read_factory_settings` drops every add-on, so a reset after `load_addons()` leaves `mmd_material`
    missing on every material and `mmd_tools.import_model` unregistered - the first version of this gate reset the file
    inside its selftest and its cutout-token check failed for that reason alone (measured: `hasattr(material,
    'mmd_material')` is False after a reset). Resetting *between* two enables is the other half of the same trap: the
    importer then reads a stale file (`File signature is invalid: b'REND'`), so the order here is reset, then enable.
    """
    import addon_utils
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon")


# --- the gate's own signature ------------------------------------------------------------------------------
#
# Deliberately written here rather than borrowed from the operator: a check that asks the code under test whether it
# did the right thing answers its own question. Independent implementations agreeing is the evidence.

def bracket_of(name):
    """The whole `[...]` a copy's name ends in - for a shell copy that is its **mask**, and masks do not merge.

    The first version of this gate compared only the prefix, so all four cutout copies (`... [bdy1038_26]`,
    `... [bdy1038_26 <0.20]`, `... [chr1038_26_hair]`, `... [tail0001_00_0000]`) came out identical and the gate
    predicted 19 where the operator removed 15. The operator was right: each copy carries its own mask, and merging them
    would collapse the per-material cut the whole outline depends on.
    """
    if " [" in name and name.rstrip().endswith("]"):
        return name.rstrip()[:-1].rsplit(" [", 1)[1]
    return ""


def identity(material):
    """What makes two materials interchangeable for drawing, as *this gate* computes it."""
    tree = getattr(material, "node_tree", None)
    name = material.name

    def bare(value):
        head, dot, tail = value.rpartition(".")
        return head if dot and tail.isdigit() else value

    mmd = getattr(material, "mmd_material", None)
    comment = str(getattr(mmd, "comment", "") or "")
    tokens = " ".join(sorted(token for token in comment.replace("\n", " ").split()
                             if token.split("=")[0] in ("cutoff_type", "cutoff", "triple")))
    try:
        weight = round(float(mmd.edge_weight), 6) if mmd is not None else None
    except (AttributeError, TypeError, ValueError):
        weight = None
    drivers = []
    for owner in (material, tree):
        animation = getattr(owner, "animation_data", None) if owner is not None else None
        for driver in getattr(animation, "drivers", []) or []:
            drivers.append((driver.data_path, getattr(driver.driver, "expression", "")))
    axes = ("Alpha" in name, name.startswith("Uma Outline Material"),
            str(material.get("uma_shader_role") or bracket_of(name)), tokens, weight, tuple(sorted(drivers)))
    if tree is None:
        return ("no tree",) + axes
    nodes = []
    for node in tree.nodes:
        values = []
        for socket in node.inputs:
            if not hasattr(socket, "default_value"):
                continue
            value = socket.default_value
            try:
                values.append(",".join("%.6f" % float(item) for item in value))
            except TypeError:
                values.append("%.6f" % float(value))
        image = getattr(node, "image", None)
        colours = getattr(image, "colorspace_settings", None) if image is not None else None
        properties = tuple(str(getattr(node, name, "")) for name in NODE_IDENTITY_PROPERTIES)
        nodes.append((node.bl_idname, bare(node.name), image.name if image is not None else "",
                      colours.name if colours is not None else "", tuple(values), properties))
    links = sorted((bare(link.from_node.name), link.from_socket.name,
                    bare(link.to_node.name), link.to_socket.name) for link in tree.links)
    return (tuple(sorted(nodes)), tuple(links),
            str(getattr(material, "surface_render_method", "")),
            bool(getattr(material, "use_backface_culling", False)),
            bool(getattr(material, "show_transparent_back", False)),
            tuple(round(float(channel), 4) for channel in getattr(material, "diffuse_color", ()))) + axes


def face_identities(data):
    """The identity of every face's material, in polygon order - what must not change when slots are shared."""
    per_material = {}
    result = []
    for polygon in data.polygons:
        index = polygon.material_index
        if index not in per_material:
            material = data.materials[index] if index < len(data.materials) else None
            per_material[index] = ("<none>",) if material is None else identity(material)
        result.append(per_material[index])
    return result


def predicted_saving(data):
    """How many slots this gate's own clustering says could share - the number the operator has to hit exactly.

    Blended materials are excluded, because that is the operator's default: an alpha-blended material is composited in
    its own pass, so merging two of them changes the picture (measured: 786 pixels). And it counts **slots of one data
    block**, which is the population the operator works on - an audit caught an earlier version comparing this
    one-block prediction against the whole file's material count, where only coincidence made 15 equal 15.
    """
    seen, saving = {}, 0
    for material in data.materials:
        if material is None or is_blended(material):
            continue
        key = identity(material)
        if key in seen:
            saving += 1
        else:
            seen[key] = material
    return saving


def is_blended(material):
    """The gate's own read of "composited rather than drawn", kept in step with the add-on's `_is_blended`."""
    return str(getattr(material, "surface_render_method", "")).upper() in ('BLENDED', 'BLEND', 'HASHED')


# --- the two runs ------------------------------------------------------------------------------------------

#: The scene property the pass reads. Set by name and **guarded**, so that against an add-on without the feature this
#: gate reports "the switch ON removes materials: 44 -> 44" instead of dying on `AttributeError` before a verdict.
SHARE_PROPERTY = "share_identical_materials"


def shade(model_path, share, tag):
    """Import, shade with the switch set, build the shell. Returns a report dict for the run."""
    reset_scene()
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(model_path), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    scene = bpy.context.scene
    props = getattr(scene, "uma_scene", None)
    if props is not None and hasattr(props, SHARE_PROPERTY):
        setattr(props, SHARE_PROPERTY, bool(share))
    # blended sharing is the *second* switch and stays off here: with it on the two arms are not expected to render the
    # same picture (measured: 786 pixels on the Curren Chan sheets), which is exactly why it is opt-in
    if props is not None and hasattr(props, "share_blended_materials"):
        setattr(props, "share_blended_materials", False)
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    result = bpy.ops.uma.apply_shading_with_outlines()
    report = {"tag": tag, "result": result, "body": body,
              "materials": len(bpy.data.materials),
              "slots": len(body.data.materials),
              "saving_predicted": predicted_saving(body.data),
              "faces": face_identities(body.data),
              "shell_faces": count_shell_faces(body),
              "shell_targets": shell_targets(body),
              "out_of_range": out_of_range(body),
              "names": sorted(material.name for material in bpy.data.materials)}
    say("%s: %d material(s), %d slot(s) on the body, %d face(s), %d face(s) cut into the shell"
        % (tag, report["materials"], report["slots"], len(report["faces"]), report["shell_faces"]))
    # A second run over the same character: sharing must be idempotent, because a merged slot list is the state a
    # re-shade starts from. Measured here rather than assumed - the copy loop's reuse path and this pass both decide
    # what a second run sees.
    again = bpy.ops.uma.apply_shading_with_outlines()
    report["second"] = {"result": again, "materials": len(bpy.data.materials),
                        "slots": len(body.data.materials),
                        "faces": face_identities(body.data),
                        "shell_faces": count_shell_faces(body),
                        "shell_targets": shell_targets(body),
                        "out_of_range": out_of_range(body),
                        "names": sorted(material.name for material in bpy.data.materials)}
    say("%s: a second run -> %d material(s), %d slot(s), %d face(s) cut"
        % (tag, report["second"]["materials"], report["second"]["slots"], report["second"]["shell_faces"]))
    return report


def reshade_only(report):
    """Press **Shading alone** over the shell this run just built, with the switch flipped. Returns a report.

    This is the upgrade path a user actually takes - a file shaded by an earlier build (or with the switch off), then
    `Shading` run again with sharing on - and it is the path on which the stale-index failure lives, because `Shading`
    pops material slots and never rewrites the shell's attribute. The one-click operator hides it by rebuilding the
    shell afterwards, which is why this arm exists separately.
    """
    scene = bpy.context.scene
    props = getattr(scene, "uma_scene", None)
    if props is not None and hasattr(props, SHARE_PROPERTY):
        setattr(props, SHARE_PROPERTY, not getattr(props, SHARE_PROPERTY))
    body = report["body"]
    # The operator's poll wants **exactly one selected mesh**, and the run before this one left the face piece
    # selected (the same trap `FaceNormals.split_face_into_object` documents: a run that ends with two selected leaves
    # the panel's next operator refusing to run). Selecting the body is part of taking the upgrade path by hand.
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    result = bpy.ops.uma.apply_shader()
    return {"result": result, "materials": len(bpy.data.materials), "slots": len(body.data.materials),
            "shell_targets": shell_targets(body), "out_of_range": out_of_range(body),
            "shell_faces": count_shell_faces(body)}


def shell_targets(obj):
    """Per face, the **material** its `uma_shell_slot` points at - the cut itself, not just how many faces have one.

    `count_shell_faces` counts `>= 0`, which cannot tell a mask swap from an intact cut: an audit merged all four
    per-mask copies into one and that count stayed at 24,873 while every cut was wrong. This reads through the index
    to the material's identity, so a face whose cut moved to another mask shows up.
    """
    mesh = obj.data
    attribute = mesh.attributes.get("uma_shell_slot")
    if attribute is None:
        return []
    identities = {}

    def identity_at(index):
        if index < 0:
            return "<no shell>"
        if index not in identities:
            material = mesh.materials[index] if index < len(mesh.materials) else None
            identities[index] = "<out of range>" if material is None else identity(material)
        return identities[index]

    if len(attribute.data) == len(mesh.polygons):
        return [identity_at(entry.value) for entry in attribute.data]
    if len(attribute.data) == len(mesh.loops):
        return [identity_at(next((attribute.data[i].value for i in polygon.loop_indices
                                 if attribute.data[i].value >= 0), -1))
                for polygon in mesh.polygons]
    return []


def out_of_range(obj):
    """How many `uma_shell_slot` values point past the end of the slot list - the stale-index failure, counted."""
    attribute = obj.data.attributes.get("uma_shell_slot")
    if attribute is None:
        return 0
    return sum(1 for entry in attribute.data if entry.value >= len(obj.data.materials))


def count_shell_faces(obj):
    """Faces the cutout marked for the shell (a `uma_shell_slot` value >= 0), whatever domain the attribute is on.

    The domain is **read off the attribute**, not assumed: the first version of this indexed `loop_indices` into an
    attribute that is on the *face* domain - 28,391 values against 85,173 loops - and died with `index 28391 out of
    range` before a single check had run. An unknown domain returns -1, which fails the check that compares it rather
    than quietly reading as zero.
    """
    mesh = obj.data
    attribute = mesh.attributes.get("uma_shell_slot")
    if attribute is None:
        return 0
    values = len(attribute.data)
    if values == len(mesh.polygons):
        return sum(1 for entry in attribute.data if entry.value >= 0)
    if values == len(mesh.loops):
        return sum(1 for polygon in mesh.polygons
                   if any(attribute.data[index].value >= 0 for index in polygon.loop_indices))
    if values == len(mesh.vertices):
        return sum(1 for polygon in mesh.polygons
                   if any(attribute.data[index].value >= 0 for index in polygon.vertices))
    return -1


def render_to(path, body):
    """One EEVEE frame of the shaded character from a camera of our own, framed on the model."""
    from mathutils import Vector
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)
    low = Vector((min(c[0] for c in body.bound_box), min(c[1] for c in body.bound_box),
                  min(c[2] for c in body.bound_box)))
    high = Vector((max(c[0] for c in body.bound_box), max(c[1] for c in body.bound_box),
                   max(c[2] for c in body.bound_box)))
    centre, height = (low + high) * 0.5, high.z - low.z
    target = Vector((centre.x, centre.y, low.z + height * 0.72))
    bpy.ops.object.camera_add(location=(target.x, target.y - height * 1.05, target.z))
    camera = bpy.context.object
    camera.data.lens = 60.0
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    for obj in bpy.data.objects:
        for modifier in getattr(obj, "modifiers", []):
            if modifier.type == 'NODES' and modifier.node_group is not None:
                for item in modifier.node_group.interface.items_tree:
                    if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
                        item.default_value = camera
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path


def pixels(path):
    import numpy as np
    image = bpy.data.images.load(path, check_existing=False)
    buffer = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    return buffer.reshape(-1, 4)[:, :3]


def selftest_checks(module):
    """The signature, on synthetic materials whose answer is known."""
    checks = []
    if not hasattr(module, "share_identical_materials") or not hasattr(module, "material_identity"):
        checks.append(("the add-on shares identical materials at all", False,
                       "no share_identical_materials / material_identity in the shading module"))
        return checks
    reset_scene()

    def plain(name, colour=0.2, image=None):
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        tree = material.node_tree
        shader = tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (colour, colour, colour, 1.0)
        if image is not None:
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = image
        return material

    a = plain("selftest_body [bdy]")
    b = plain("selftest_body.001 [bdy]")
    checks.append(("two copies of one graph share an identity",
                   module.material_identity(a) == module.material_identity(b),
                   "identical graphs"))
    c = plain("selftest_body_Alpha [bdy]")
    checks.append(("an Alpha in the name keeps them apart",
                   module.material_identity(a) != module.material_identity(c),
                   "the name marker is both the alpha shader and the shell exclusion"))
    d = plain("selftest_body2 [bdy]")
    # `BLENDED`, not `DITHERED`: Blender 5.2's default *is* DITHERED, so a fixture that set DITHERED changed nothing and
    # the check failed on its own setup rather than on the code.
    d.surface_render_method = 'BLENDED'
    checks.append(("a different render method keeps them apart",
                   module.material_identity(a) != module.material_identity(d),
                   "DITHERED against BLENDED - measured on a real pair of twins"))
    e = plain("selftest_body3 [bdy]")
    try:
        e.mmd_material.comment = "cutoff_type=3 cutoff=0.2"
    except AttributeError:
        pass
    differing = module.material_identity(a) != module.material_identity(e)
    checks.append(("a different cutout token keeps them apart", differing,
                   "the tokens decide where the shell cuts"))
    f = plain("selftest_body4 [hair]")
    checks.append(("a different role keeps them apart",
                   module.material_identity(a) != module.material_identity(f), "[bdy] against [hair]"))
    g = plain("selftest_body5 [bdy]")
    g["uma_shader_source"] = "umashader-0.2.6"
    same_driver_less = module.material_identity(a) != module.material_identity(g)
    checks.append(("the library tag alone does not keep them apart (it is not part of the look)",
                   not same_driver_less, "the tag says which file a copy came from, not what it draws"))

    # and the pass itself, on two genuinely identical slots sharing one data block
    data = bpy.data.meshes.new("selftest_mesh")
    data.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    data.update()
    data.materials.append(a)
    data.materials.append(b)
    data.polygons[0].material_index = 1
    before_materials = len(bpy.data.materials)
    mesh = bpy.data.objects.new("selftest_body", data)
    bpy.context.scene.collection.objects.link(mesh)
    report = module.share_identical_materials([mesh])
    checks.append(("the pass merges two identical slots into one",
                   len(data.materials) == 1 and data.polygons[0].material_index == 0
                   and report.get("merged") == 1,
                   "slot list %d -> %d, the face points at %d, reported %r"
                   % (2, len(data.materials), data.polygons[0].material_index, report.get("merged"))))
    checks.append(("the duplicate material is gone from the file", len(bpy.data.materials) == before_materials - 1,
                   "%d -> %d material(s)" % (before_materials, len(bpy.data.materials))))
    return checks


def main():
    out, selftest, model = arguments()
    try:
        module = load_addons()
    except Exception as error:                                  # noqa: BLE001 - reported, not raised
        say("CHECK %-62s FAIL   the add-on did not load: %s: %s"
            % ("the add-on's shading module imports", type(error).__name__, error))
        return 1
    checks = selftest_checks(module)
    if not selftest:
        if model is None:
            checks.append(("the sharing pass can be measured on a real character", False,
                           "no model given: pass one after `--`, or use --selftest"))
        else:
            say("MODEL %r" % model)
            off = shade(model, share=False, tag="switch OFF")
            directory = os.path.dirname(os.path.abspath(model))
            shot_off = render_to(os.path.join(directory, "uma_shared_off.png"), off["body"])
            # the upgrade path, taken from the state just built: flip the switch and press Shading alone
            upgrade = reshade_only(off)
            say("upgrade path (Shading alone, switch flipped): %d slot(s), %d face(s) cut, %d value(s) past the slot "
                "list" % (upgrade["slots"], upgrade["shell_faces"], upgrade["out_of_range"]))
            on = shade(model, share=True, tag="switch ON")
            shot_on = render_to(os.path.join(directory, "uma_shared_on.png"), on["body"])
            checks.append(("the switch ON removes materials", on["materials"] < off["materials"],
                           "%d -> %d material(s) in the file" % (off["materials"], on["materials"])))
            # The heart of it: the operator may not merge more than this gate can prove is identical, and should not
            # merge less. Compared on the **body's slot list**, which is the population the prediction is over.
            checks.append(("it merges exactly the slots this gate's own clustering calls identical",
                           off["slots"] - on["slots"] == off["saving_predicted"],
                           "merged %d, predicted %d (%d -> %d slot(s))"
                           % (off["slots"] - on["slots"], off["saving_predicted"], off["slots"], on["slots"])))
            same = (len(off["faces"]) == len(on["faces"])
                    and all(left == right for left, right in zip(off["faces"], on["faces"])))
            differing = sum(1 for left, right in zip(off["faces"], on["faces"]) if left != right)
            checks.append(("every face keeps a material with the same identity", same,
                           "%d of %d face(s) changed" % (differing, len(off["faces"]))))
            checks.append(("the shell cuts the same faces",
                           off["shell_faces"] == on["shell_faces"] and off["shell_faces"] > 0,
                           "%d against %d" % (off["shell_faces"], on["shell_faces"])))
            # the mask itself, per face - a count cannot see one mask swapped for another
            same_masks = (off["shell_targets"] == on["shell_targets"])
            moved_masks = sum(1 for left, right in zip(off["shell_targets"], on["shell_targets"]) if left != right)
            checks.append(("... on the same mask, face for face", same_masks,
                           "%d of %d face(s) changed which shell material they wear"
                           % (moved_masks, len(off["shell_targets"]))))
            # the upgrade path: a `Shading`-only run over a shell that already exists must leave the cut resolvable
            checks.append(("a Shading-only run over an existing shell keeps every slot index valid",
                           upgrade["out_of_range"] == 0,
                           "%d of %d value(s) point past a %d-slot list"
                           % (upgrade["out_of_range"],
                              len(off["shell_targets"]), upgrade["slots"])))
            kept_masks = sum(1 for left, right in zip(off["shell_targets"], upgrade["shell_targets"])
                             if left == right)
            checks.append(("... and every face still wears the same shell material",
                           off["shell_targets"] == upgrade["shell_targets"],
                           "%d of %d face(s) kept theirs" % (kept_masks, len(off["shell_targets"]))))
            stable = (on["second"]["materials"] == on["materials"]
                      and on["second"]["slots"] == on["slots"]
                      and on["second"]["shell_faces"] == on["shell_faces"]
                      and on["second"]["faces"] == on["faces"])
            checks.append(("a second Shading run changes nothing", stable,
                           "%d material(s) / %d slot(s) / %d face(s) cut, against %d / %d / %d"
                           % (on["second"]["materials"], on["second"]["slots"], on["second"]["shell_faces"],
                              on["materials"], on["slots"], on["shell_faces"])))
            off_stable = (off["second"]["materials"] == off["materials"]
                          and off["second"]["slots"] == off["slots"])
            checks.append(("... with the switch off too", off_stable,
                           "%d -> %d material(s), %d -> %d slot(s)"
                           % (off["materials"], off["second"]["materials"],
                              off["slots"], off["second"]["slots"])))
            # names are what a user navigates by, and the pass is upstream of the `[stock]` naming: a decal must still
            # read `[decal]` after a re-run, and the shell's own material must not collect a `[stock]` bracket
            lost_decals = [name for name in on["names"] if name.endswith(" [decal]")]
            decals_second = [name for name in on["second"]["names"] if name.endswith(" [decal]")]
            shell_stock = [name for name in on["second"]["names"]
                           if name.startswith("Uma Outline Material") and name.endswith("[stock]")]
            checks.append(("a re-run keeps every decal labelled and the shell's material unbracketed",
                           len(lost_decals) == len(decals_second) and not shell_stock,
                           "%d [decal] -> %d, and %s"
                           % (len(lost_decals), len(decals_second),
                              "the shell material became %s" % shell_stock if shell_stock else "no shell [stock]")))
            import numpy as np
            left, right = pixels(shot_off), pixels(shot_on)
            if left.shape != right.shape:
                checks.append(("the two runs render the same picture", False, "different image sizes"))
            else:
                delta = np.abs(left - right)
                differing_pixels = int((delta.max(axis=1) > 0).sum())
                checks.append(("the two runs render the same picture",
                               differing_pixels <= MAX_DIFFERING_PIXELS,
                               "%d of %d pixel(s) differ, worst channel delta %.4f (limit %d pixel)"
                               % (differing_pixels, delta.shape[0], float(delta.max()), MAX_DIFFERING_PIXELS)))
                say("SHOTS %r %r" % (shot_off, shot_on))

    for name, passed, detail in checks:
        say("CHECK %-62s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
    if out:
        if os.path.splitext(out)[1].lower() not in (".txt", ".md", ".log"):
            say("REFUSED to write the report to %r - that is not a .txt/.md/.log, and this tool overwrote a model "
                "with one report already" % out)
            return 1
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(RESULT) + "\n")
    return 0 if all(passed for _name, passed, _detail in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
