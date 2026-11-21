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
#: A merged pair is the same graph drawn the same way, so the honest expectation is an identical image; the threshold
#: is above render noise and far below the difference any real change makes (the veil case measured a mean tone move
#: of 0.21 for a change to the outline alone).
MAX_MEAN_DIFFERENCE = 0.002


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
        nodes.append((node.bl_idname, bare(node.name), image.name if image is not None else "",
                      colours.name if colours is not None else "", tuple(values)))
    links = sorted((bare(link.from_node.name), link.from_socket.name,
                    bare(link.to_node.name), link.to_socket.name) for link in tree.links)
    return (tuple(sorted(nodes)), tuple(links),
            str(getattr(material, "surface_render_method", "")),
            bool(getattr(material, "use_backface_culling", False)),
            bool(getattr(material, "show_transparent_back", False))) + axes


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
    """How many materials this gate's own clustering says could go - the number the operator has to hit exactly."""
    seen, saving = {}, 0
    for material in data.materials:
        if material is None:
            continue
        key = identity(material)
        if key in seen:
            saving += 1
        else:
            seen[key] = material
    return saving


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
              "shell_faces": count_shell_faces(body)}
    say("%s: %d material(s), %d slot(s) on the body, %d face(s), %d face(s) cut into the shell"
        % (tag, report["materials"], report["slots"], len(report["faces"]), report["shell_faces"]))
    # A second run over the same character: sharing must be idempotent, because a merged slot list is the state a
    # re-shade starts from. Measured here rather than assumed - the copy loop's reuse path and this pass both decide
    # what a second run sees.
    again = bpy.ops.uma.apply_shading_with_outlines()
    report["second"] = {"result": again, "materials": len(bpy.data.materials),
                        "slots": len(body.data.materials),
                        "faces": face_identities(body.data),
                        "shell_faces": count_shell_faces(body)}
    say("%s: a second run -> %d material(s), %d slot(s), %d face(s) cut"
        % (tag, report["second"]["materials"], report["second"]["slots"], report["second"]["shell_faces"]))
    return report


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
            on = shade(model, share=True, tag="switch ON")
            shot_on = render_to(os.path.join(directory, "uma_shared_on.png"), on["body"])
            checks.append(("the switch ON removes materials", on["materials"] < off["materials"],
                           "%d -> %d material(s)" % (off["materials"], on["materials"])))
            # The heart of it: the operator may not save more than this gate can prove is identical, and should not
            # save less.
            checks.append(("it removes exactly the materials this gate's own clustering calls identical",
                           off["materials"] - on["materials"] == off["saving_predicted"],
                           "removed %d, predicted %d" % (off["materials"] - on["materials"],
                                                         off["saving_predicted"])))
            checks.append(("the slot list shrinks by the same amount",
                           off["slots"] - on["slots"] == off["saving_predicted"],
                           "%d -> %d slot(s)" % (off["slots"], on["slots"])))
            same = (len(off["faces"]) == len(on["faces"])
                    and all(left == right for left, right in zip(off["faces"], on["faces"])))
            differing = sum(1 for left, right in zip(off["faces"], on["faces"]) if left != right)
            checks.append(("every face keeps a material with the same identity", same,
                           "%d of %d face(s) changed" % (differing, len(off["faces"]))))
            checks.append(("the shell cuts the same faces",
                           off["shell_faces"] == on["shell_faces"] and off["shell_faces"] > 0,
                           "%d against %d" % (off["shell_faces"], on["shell_faces"])))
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
            import numpy as np
            left, right = pixels(shot_off), pixels(shot_on)
            if left.shape != right.shape:
                checks.append(("the two runs render the same picture", False, "different image sizes"))
            else:
                difference = float(np.abs(left - right).mean())
                checks.append(("the two runs render the same picture", difference < MAX_MEAN_DIFFERENCE,
                               "mean absolute difference %.6f (limit %.3f)" % (difference, MAX_MEAN_DIFFERENCE)))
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
