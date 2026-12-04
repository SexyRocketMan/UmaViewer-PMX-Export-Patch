"""Does a manifest's `supports` list decide whether `Shading` runs on a model?

    blender --background --factory-startup --python Tools/verify_shader_supports.py -- <mini.pmx | folder> \\
        [--big <full-size.pmx | folder>] [--addon <path to the add-on repo>] [--out report.txt]
    python Tools/verify_shader_supports.py --selftest [--addon <path>]

A mini's export carries `_diff` textures and none of the `_ctrl`/`_base`/`_shad_c`/`_emi` maps the uma shader reads, so
shading one does not fail - it produces nonsense. `supports` is how a manifest says which class of model it can shade,
**absent meaning `["big"]`**, so a manifest that forgets the field cannot enable a mini.

A declaration nothing reads is a comment, and this is the kind that rots quietly: `bind_texture` returns False without
raising, so a shader bound against the wrong class looks like a shader with missing textures. The questions here are
therefore about the *decision*, and each can say no:

1. every shipped manifest **declares** `supports`, and the reader returns what the file says;
2. the `Shading` button's `poll` **allows** the class a manifest declares;
3. it **refuses** the undeclared class, and `poll_message_set` says which shader and why - a greyed-out button on its
   own is the silent failure this replaces;
4. the direction **reverses** for a manifest declaring `["mini"]`: that one is refused on a full-size model. Without
   this, a poll that refused every mini would pass questions 2 and 3 while reading nothing from the manifest;
5. the same decision is reachable from the run itself, not only from the button (`unsupported_class`), because a poll
   is a UI state that a keymap or a script steps around;
6. a shader that claims **both** classes really shades the smaller one: the diffuse-only example declares
   `["big", "mini"]` and is then run on a mini, where it must finish, leave its material on the slots, and bind the
   mini's `_diff` image. A claim is not evidence - this is the only question that asks for some.

The two toon manifests stay pinned as full-size only: they are built around `_base`/`_shad_c`/`_ctrl`/`_emi`, and a mini
export is `_diff` and nothing else. `MINI_CAPABLE` names the one manifest allowed to say otherwise.

The `["mini"]` fixture is written into the add-on's `shaders/` folder for the length of the run and removed afterwards;
the gate asserts it is gone.

Exit 1 on any failure. `--selftest` proves each judgement can go red on synthetic answers, with no Blender and no model.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
#: This folder, for the tools a gate shares with the migration - the TOML writer the planted probe is built with.
TOOLS = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..",
                             "uma_addon_agemasen")

try:
    import bpy
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

import probe_mini_uma as P  # noqa: E402

STATE = {"failures": [], "lines": []}


def say(text=""):
    STATE["lines"].append(text)
    print(text)


def check(label, ok, detail=""):
    STATE["checks"] = STATE.get("checks", 0) + 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


# ------------------------------------------------------------------ judgements

#: The classes the field is written in, and what a manifest that omits it is taken to support. Written out here rather
#: than imported: a default changed in the add-on has to fail this gate, not quietly redefine what is checked.
CLASSES = ("big", "mini")
DEFAULT_SUPPORTED = ("big",)

#: The one shipped manifest allowed to claim a mini. A shader can serve both classes only if every map it reads is a
#: map both exports carry: this group reads the **diffuse** alone, which is all a mini's export has, where the two
#: shipped shaders are built around `_base`/`_shad_c`/`_ctrl`/`_emi` and none of those exists in a mini export. So a
#: mini claim by either of those two is still the failure this pins, and the example claiming one is the shape of a
#: dual-support shader rather than a hole in the check.
MINI_CAPABLE = "example-1.0"

#: What a refusal has to name: the shader that refused, and where a mini's line and face come from instead.
REFUSAL_WORDS = ("Outlines", "Fix mini")


def judge_declared(declared, read_back):
    """Question 1: the shipped manifest states its classes, and the reader returns them."""
    if declared is None:
        return False, "the manifest declares no 'supports' - absent means big, which is a fallback and not a statement"
    if not isinstance(declared, list) or not declared:
        return False, "'supports' is %r, not a non-empty list" % (declared,)
    unknown = [value for value in declared if str(value).lower() not in CLASSES]
    if unknown:
        return False, "'supports' names %s, and the classes are %s" % (unknown, list(CLASSES))
    if tuple(read_back) != tuple(class_name for class_name in CLASSES if class_name in declared):
        return False, "the reader says %r for a manifest declaring %r" % (tuple(read_back), declared)
    return True, "declares %s, reads %s" % (declared, list(read_back))


def judge_default(declared, read_back):
    """The fallback itself: a manifest with no field supports the full-size class and nothing else."""
    if declared is not None:
        return False, "the fixture declares %r, so it is not testing the absent field" % (declared,)
    if tuple(read_back) != DEFAULT_SUPPORTED:
        return False, "absent 'supports' reads %r, expected %r" % (tuple(read_back), DEFAULT_SUPPORTED)
    return True, "absent reads %s" % list(read_back)


def judge_poll(allowed, expected_allowed, message, model_class, manifest_id, words=REFUSAL_WORDS):
    """Questions 2 and 3: the button allows the declared class and refuses the other one, saying why.

    What the message has to name depends on which way round it is: a mini refused by a full-size shader is told where
    its line and face come from instead, and a full-size model refused by a mini-only shader is told only that the
    shader is not for it. Both name the shader, because "wrong shader" without which one is the message that sends
    someone to the wrong panel.
    """
    if bool(allowed) != bool(expected_allowed):
        return False, "poll said %s for a %s model under %s, expected %s" % (
            bool(allowed), model_class, manifest_id, bool(expected_allowed))
    if expected_allowed:
        if message:
            return False, "poll allowed the run and set a refusal message anyway: %r" % message[:120]
        return True, "allowed on a %s model, no message" % model_class
    if not message:
        return False, "poll refused a %s model and set no poll_message_set - a greyed-out button says nothing" % model_class
    missing = [word for word in words if word not in message]
    if manifest_id not in message:
        missing.append(manifest_id)
    if missing:
        return False, "the refusal message does not name %s: %r" % (missing, message[:200])
    return True, "refused on a %s model, naming the shader and %s" % (model_class, list(words))


def judge_reverse(shipped_allowed_on_mini, planted_allowed_on_mini, planted_allowed_on_big):
    """Question 4: the answer follows the declaration, not the class alone.

    `shipped` is a manifest declaring `["big"]` and `planted` one declaring `["mini"]`; both must allow their own class
    and refuse the other. A poll that refused every mini would satisfy questions 2 and 3 without reading the field.
    """
    if shipped_allowed_on_mini:
        return False, "a manifest declaring ['big'] was allowed on a mini"
    if not planted_allowed_on_mini:
        return False, "a manifest declaring ['mini'] was refused on a mini too - the class is deciding, not the field"
    if planted_allowed_on_big:
        return False, "a manifest declaring ['mini'] was allowed on a full-size model"
    return True, "('big') refuses a mini and ('mini') refuses a full-size model, both allowed the other way"


def judge_run_side(refused, expected_refused):
    """Question 5: the run's own answer is the poll's, so a script cannot step around the refusal."""
    if bool(refused) != bool(expected_refused):
        return False, "the run's class check said %r where the poll said %r" % (bool(refused), bool(expected_refused))
    return True, "the run agrees with the poll (%s)" % ("refused" if refused else "allowed")


def judge_selector_kept(selectors):
    """Question 6b: the atlas classifier `Fix mini` appends is still on the face materials after a shading pass.

    `Fix mini` puts `MiniUma Face Selector` *inside* each face material, and a `Shading` pass replaces those materials
    with copies of the library master - so the group leaves with the original and the eyes, mouth and brows sample the
    skin disc again. That is the "face controller is wiped by a shading pass" report, and no picture shows it: the
    parts stay separate and the seams move.
    """
    problems = []
    if not selectors:
        problems.append("no shaded face material carries the selector: the pass took it with the material it replaced")
    elif len(selectors) < 2:
        problems.append("only %d material(s) kept it: %s" % (len(selectors), selectors))
    detail = "; ".join(problems) or "kept on %d shaded face material(s): %s" % (
        len(selectors), ", ".join(sorted(selectors)[:4]))
    return (not problems), detail


def judge_dual(status, copies, images):
    """Question 5: a manifest claiming both classes shades the smaller one for real.

    `status` is what the run returned, `copies` the materials wearing the shader's name afterwards, `images` the image
    names its texture nodes hold. A run that reports FINISHED while binding no image has shaded nothing - which is what
    the example did before `source_image_nodes` was named, and the reason a claim about a class is not evidence of one.
    """
    problems = []
    if "FINISHED" not in str(status):
        problems.append("the run returned %s" % (status,))
    if not copies:
        problems.append("no material wears the shader afterwards")
    if not images:
        problems.append("no texture node in those copies holds an image: it bound nothing")
    detail = "; ".join(problems) or "%d material(s), image(s) bound: %s" % (
        len(copies), ", ".join(sorted(set(images))[:3]))
    return (not problems), detail


def judge_decals(rows):
    """Question 7: a mini's overlay sheets come out as unlit, textured, alpha-kept decal copies.

    `rows` is `(material, role, has_map, keeps_alpha, blended, image)` per overlay material - the cheek, the two brows
    and the mouth. Each one needs the shader's `decal` role, a map bound, and the map's own alpha wired into the mix:
    a decal is an overlay with a transparency in its art, so a copy without the alpha paints the area the sheet was
    meant to leave clear, and one without the role is a lit surface sitting at a different brightness from the face
    under it. The cheek is the one whose map is the shipped blush, because `blend=multiply` keeps its colour only in
    the map's own values.
    """
    problems = []
    if not rows:
        problems.append("no overlay material was treated as a decal at all")
    for name, role, has_map, keeps_alpha, blended, image in rows:
        if role != "decal":
            problems.append("%s wears %r, not the decal role" % (name, role or "no role"))
        if not has_map:
            problems.append("%s samples no map: the copy is a grey sheet" % name)
        if not keeps_alpha:
            problems.append("%s does not draw with its map's alpha" % name)
        if str(blended).upper() not in ("BLEND", "BLENDED"):
            problems.append("%s is %s, so its soft edge is hashed" % (name, blended))
    cheeks = [row for row in rows if "_cheek" in row[0].lower()]
    for name, _role, has_map, _alpha, _blended, image in cheeks:
        if has_map and "blush" not in (image or ""):
            problems.append("%s samples %r, not the shipped blush" % (name, image))
    detail = "; ".join(problems[:6]) or "%d overlay(s) on the decal role with a map and its alpha: %s" % (
        len(rows), ", ".join(sorted(row[0] for row in rows)))
    return (not problems), detail


def candidate_library(path, shading, manifests, mini):
    """Append a library that is *about to* be installed and ask it the overlay question, without installing it.

    The operator always reads the library its manifest names, so a rebuilt example cannot be tried through `Shading`
    until it replaces the shipped file - which is the one thing that must not happen before it is known to work. This
    appends the candidate under its own collection, takes its masters through the same `library_masters` the operator
    uses, and calls `apply_decal_material` on the overlays the run left alone.
    """
    manifest, _problems = manifests.load(MINI_CAPABLE)
    # Which collection is the candidate's: the installed library was appended by the run above and carries the *same*
    # collection name, so Blender has given the candidate a `.001` suffix and `get(<name>)` would hand back the
    # installed one - the trap `library_masters` exists to avoid between two libraries.
    before = set(bpy.data.collections.keys())
    with bpy.data.libraries.load(os.path.abspath(path), link=False) as (data_from, data_to):
        wanted = next((name for name in data_from.collections if "Icosphere" in name), None)
        if wanted is not None:
            data_to.collections.append(wanted)
    added = [name for name in bpy.data.collections.keys() if name not in before]
    collection = bpy.data.collections.get(added[-1]) if added else None
    if collection is None:
        return False, "%s has no collection to read masters from" % os.path.basename(path), []
    if collection.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(collection)
    masters = shading.library_masters(collection, manifest)
    if "decal" not in masters:
        return False, "%s carries no material for the decal role" % os.path.basename(path), []
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    names = {slot.material.name.split(" [")[0]
             for mesh in meshes for slot in mesh.material_slots if slot.material is not None
             if any(token in slot.material.name.lower() for token in ("_cheek", "_mayu", "_mouth"))}
    shading.apply_decal_material(manifest, masters, names, meshes)
    rows = overlay_rows(meshes)
    ok, detail = judge_decals(rows)
    return ok, detail, rows


def overlay_rows(meshes):
    """`(material, role, has_map, keeps_alpha, blended, image)` for every overlay sheet on these meshes."""
    rows = []
    for mesh in meshes:
        for slot in mesh.material_slots:
            material = slot.material
            if material is None or material.node_tree is None:
                continue
            bare = material.name.split(" [")[0].lower()
            if not any(token in bare for token in ("_cheek", "_mayu", "_mouth")):
                continue
            image = next((node for node in material.node_tree.nodes
                          if node.type == 'TEX_IMAGE' and node.image), None)
            keeps_alpha = any(link.from_node.type == 'TEX_IMAGE' and link.from_socket.name == 'Alpha'
                              for link in material.node_tree.links)
            rows.append((material.name, material.get("uma_shader_role") or "", image is not None, keeps_alpha,
                         getattr(material, "blend_method", "-"),
                         image.image.name if image is not None and image.image else ""))
    return rows


def judge_cleanup(exists):
    """The planted fixture is gone: a gate that leaves a shader in the folder changes what a user is offered."""
    return (not exists), "the planted manifest is %s" % ("still there" if exists else "removed")


# ---------------------------------------------------------------- Blender side


def addon_operators(addon_repo):
    """`(Umashader, ShaderManifest, ModelInfo)` from the add-on, by import or from the repo's path."""
    import importlib
    try:
        return (importlib.import_module(ADDON + "." + OPERATORS + ".Umashader"),
                importlib.import_module(ADDON + "." + OPERATORS + ".ShaderManifest"),
                importlib.import_module(ADDON + "." + OPERATORS + ".ModelInfo"))
    except ImportError:
        sys.path.insert(0, os.path.join(addon_repo, "uma_addon", "addons", "uma_addon", "operators"))
        return (importlib.import_module("Umashader"), importlib.import_module("ShaderManifest"),
                importlib.import_module("ModelInfo"))


def load(path):
    """Import one model and make its body the only selected mesh."""
    P.blender_setup()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    body = max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    return body


def ask(shading, manifests, manifest_id):
    """`(poll allowed, the message poll set, the run's own answer)` for one manifest on the loaded model."""
    scene = bpy.context.scene
    if hasattr(scene, "uma_scene"):
        scene.uma_scene.shader = manifest_id
    manifest, _problems = manifests.active(bpy.context)
    recorded = []
    original = shading.ApplyShader.poll_message_set
    shading.ApplyShader.poll_message_set = classmethod(lambda cls, message: recorded.append(message))
    try:
        allowed = bool(shading.ApplyShader.poll(bpy.context))
    finally:
        shading.ApplyShader.poll_message_set = original
    refused = shading.unsupported_class(manifest, bpy.context)
    return allowed, (recorded[0] if recorded else ""), refused


def plant(addon_repo, manifests):
    """Write a `["mini"]` shader beside the shipped ones, for the length of the run.

    Planted as a **directory**, like every shader now: a TOML manifest whose `blend` borrows the shipped Looper library
    rather than copying 5 MB of it, since what the gate needs is a shader that declares `["mini"]`, not a working one.
    The declaration is read through the loader, so this follows the format instead of restating a path into it.
    """
    source_id = "umashader-0.2.6"
    data, source_problems = manifests.stated(source_id)
    if not isinstance(data, dict):
        say("  cannot plant: %s does not read (%s)" % (source_id, "; ".join(source_problems)))
        return None, None
    planted_id = "zz-gate-probe-mini-only"
    folder = os.path.join(manifests.DIRECTORY, planted_id)
    os.makedirs(folder, exist_ok=True)
    probe = dict(data)
    probe["id"] = planted_id
    probe["name"] = "Gate probe: mini only"
    probe["supports"] = ["mini"]
    probe["blend"] = "%s/%s" % (source_id, (manifests.load(source_id)[0] or {}).get("blend", "").split("/")[-1])
    if not os.path.exists(manifests.blend_path(probe["blend"])):
        say("  cannot plant: %r is not a library that exists" % (probe["blend"],))
        return None, None
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    import manifest_to_toml
    text, _dropped = manifest_to_toml.convert(probe, "gate probe", drop=("notes",))
    path = os.path.join(folder, manifests.MANIFEST_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    manifests.available(refresh=True)
    return planted_id, path


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    addon_repo = DEFAULT_ADDON
    if "--addon" in argv:
        index = argv.index("--addon")
        addon_repo = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    out = None
    if "--out" in argv:
        index = argv.index("--out")
        out = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    bigs = []
    while "--big" in argv:
        index = argv.index("--big")
        bigs += [argv[index + 1]]
        argv = argv[:index] + argv[index + 2:]
    library = None
    if "--library" in argv:
        index = argv.index("--library")
        library = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    minis = P.models([value for value in argv if not value.startswith("--")])
    bigs = P.models(bigs)
    if not minis or not bigs:
        say("name a mini and a full-size model (or the folders holding them): both classes are the whole question")
        return 1

    shading, manifests, model_info = addon_operators(addon_repo)
    say("=" * 100)

    # 1 and the fallback: the files themselves, before any Blender state.
    # The shaders are the ones the add-on offers, not the JSON files in the folder: a manifest may inherit most of
    # itself from `uma-shader.interface.json`, and the interface file is not a shader at all. `available()` is what the
    # chooser lists, so this asks the same question the chooser asks - reading the files raw found none of them.
    shipped = []
    for manifest_id, expanded in sorted(manifests.available(refresh=True).items()):
        # The file as written, through the loader's own decoder: a manifest is TOML when it lives in its own directory
        # and JSON while it is still flat, and this check is about the declaration rather than the format.
        declared = (manifests.stated(manifest_id)[0] or {}).get("supports")
        shipped.append(manifest_id)
        read_back = manifests.supports(expanded)
        ok, detail = judge_declared(declared, read_back)
        check("%s declares the classes it can shade" % manifest_id, ok, detail)
    ok, detail = judge_default(None, manifests.supports({"id": "a manifest that says nothing"}))
    check("a manifest that says nothing supports the full-size class only", ok, detail)
    ok, detail = judge_default(None, manifests.supports({"id": "forgetful", "supports": None}))
    check("'supports': null reads the same as absent", ok, detail)
    ok = manifests.supports({"supports": ["mini", "monster"]}) == ("mini",)
    check("a class the add-on does not know is dropped rather than honoured", ok,
          "%r" % (manifests.supports({"supports": ["mini", "monster"]}),))
    reported = [problem for problem in manifests.validate({"supports": ["monster"]})
                if "supports" in problem]
    check("...and validate() reports the unknown class", bool(reported), "; ".join(reported) or "nothing said")
    reported = [problem for problem in manifests.validate({"supports": []}) if "supports" in problem]
    check("...and reports an empty list, which would shade nothing", bool(reported),
          "; ".join(reported) or "nothing said")

    planted_id, planted_path = plant(addon_repo, manifests)
    shipped_on_mini = planted_on_mini = planted_on_big = None
    try:
        for label, paths, expected_mini in (("mini", minis, True), ("full-size", bigs, False)):
            load(paths[0])
            model_class = model_info.model_class(bpy.context)
            say("")
            say("== a %s model (%s), %s" % (label, model_class, os.path.basename(paths[0])))
            for manifest_id in shipped:
                allowed, message, refused = ask(shading, manifests, manifest_id)
                declared = manifests.supports(manifests.load(manifest_id)[0])
                expected = model_class in declared
                ok, detail = judge_poll(allowed, expected, message, label, manifest_id)
                check("%s %s a %s model" % (manifest_id, "allows" if expected else "refuses", label), ok, detail)
                ok, detail = judge_run_side(refused, not expected)
                check("%s and the run's own check agree" % manifest_id, ok, detail)
                if label == "mini" and manifest_id != MINI_CAPABLE:
                    # Any *other* shipped manifest allowing a mini is the failure, so this is an OR and not the last
                    # one's answer: with two manifests, one wrong would otherwise be overwritten by the other. The
                    # diffuse-only example is exempt because it is the one that can serve both classes - the check
                    # below asks whether it really does.
                    shipped_on_mini = bool(shipped_on_mini or allowed)
            allowed, message, refused = ask(shading, manifests, planted_id)
            planted_allowed = allowed
            ok, detail = judge_poll(allowed, expected_mini, message, label, planted_id,
                                    REFUSAL_WORDS if label == "mini" else ("full-size",))
            check("the ['mini'] fixture %s a %s model" % ("allows" if expected_mini else "refuses", label),
                  ok, detail)
            if label == "mini":
                planted_on_mini = planted_allowed
            else:
                planted_on_big = planted_allowed
        ok, detail = judge_reverse(shipped_on_mini, planted_on_mini, planted_on_big)
        check("the declaration decides, not the class alone", ok, detail)
    finally:
        if planted_path and os.path.exists(planted_path):
            os.unlink(planted_path)
            folder = os.path.dirname(planted_path)
            try:
                os.rmdir(folder)          # the planted shader is a directory, so removing its file leaves one behind
            except OSError:
                pass
        manifests.available(refresh=True)
    ok, detail = judge_cleanup(os.path.exists(planted_path))
    check("the planted fixture is removed afterwards", ok, detail)

    # 6: the dual claim is not just permitted, it *works*. The example says it can shade a mini, and what that means is
    # measurable: the run finishes, the slots come out wearing its copies, and the diffuse map a mini does carry is
    # bound - a shader that binds nothing shades nothing, which is the failure the whole gate exists for.
    #
    # The copies are found by the tag the run writes on them (`uma_shader_source`), not by their name: a copy is named
    # after the *model's* material with a role suffix (`mtl_mbdy1062_00 [bdy]`), so a name search for the shader finds
    # nothing while the run went perfectly - which is what this check reported before it was corrected.
    #
    # The flow is `Fix mini` and *then* shade, which is the order a user works in and the order that exposes the second
    # half: the classifier `Fix mini` appends lives inside the face materials, and a Shading pass replaces them.
    load(minis[0])
    bpy.ops.uma.fixmini()
    parts = [obj for obj in bpy.data.objects if obj.type == 'MESH' and not obj.name.endswith("_outline")]
    first = sorted(parts, key=lambda item: item.name)[0] if parts else None
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj is first)                        # the button's poll wants exactly one
    if first is not None:
        bpy.context.view_layer.objects.active = first
    bpy.context.scene.uma_scene.shader = MINI_CAPABLE
    status = ""
    try:
        status = bpy.ops.uma.apply_shader()
    except RuntimeError as error:
        status = "raised: %s" % str(error)[:160]
    copies, bound, selectors = [], [], []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        for slot in obj.material_slots:
            material = slot.material
            if material is None or material.get("uma_shader_source") != MINI_CAPABLE:
                continue
            copies.append(material.name)
            if not material.use_nodes or material.node_tree is None:
                continue
            if any(node.type == 'GROUP' and node.node_tree is not None
                   and node.node_tree.name.startswith("MiniUma Face Selector")
                   for node in material.node_tree.nodes):
                selectors.append(material.name)
            for node in material.node_tree.nodes:
                if node.type == 'TEX_IMAGE' and node.image is not None:
                    bound.append(node.image.name)
    ok, detail = judge_dual(status, copies, bound)
    check("the diffuse-only example really shades a mini", ok, detail)

    ok, detail = judge_selector_kept(selectors)
    check("the mini face selector survives the shading pass", ok, detail)

    # The overlay sheets - the cheek, the two brows and the mouth - are not body surfaces. A part shader paints the
    # area their art leaves transparent, which is why they used to be left on mmd's material and why leaving them there
    # is not neutral either: that material lights from the scene's lights while the face under it lights from the
    # shader's own sun.
    overlays = overlay_rows([obj for obj in bpy.data.objects if obj.type == 'MESH'])
    ok, detail = judge_decals(overlays)
    check("a mini's overlay sheets come out as decal copies", ok, detail)

    if library is not None:
        # A library that is about to ship can be asked the same question before it replaces the one installed, which is
        # the difference between finding this after a release and finding it now: append the candidate, take its
        # masters, and put its decal material on the overlays the run left alone.
        ok, detail, rows = candidate_library(library, shading, manifests, minis[0])
        check("the candidate library's decal master draws a mini's overlays", ok, detail)
        for row in rows:
            say("     %-38s %-8s map=%-5s alpha=%-5s %s" % (row[0][:38], row[1] or "-", row[2], row[3], row[5]))

    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
    else:
        say("RESULT: PASS - %d check(s), 0 failure(s)" % total)
    # Written after the verdict is said, so a saved run carries the answer it reached - a failing one too.
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(STATE["lines"]) + "\n")
        say("the run is in %s" % out)
    return 1 if STATE["failures"] else 0


# ------------------------------------------------------------------- selftest


def selftest():
    """Each judgement, given a case it has to reject. No Blender, no model."""
    say("=" * 100)
    say("selftest: the judgements on synthetic declarations")
    refusal = "umashader-0.2.6 shades big models, and this is a mini: ... Its line comes from Outlines, and Fix mini gives it its face"

    ok, _ = judge_declared(["big"], ("big",))
    check("a manifest declaring big passes", ok)
    ok, _ = judge_declared(None, ("big",))
    check("a manifest declaring nothing fails", not ok)
    ok, _ = judge_declared([], ())
    check("an empty declaration fails", not ok)
    ok, _ = judge_declared(["big"], ("mini",))
    check("a reader that disagrees with the file fails", not ok)
    ok, _ = judge_declared(["monster"], ())
    check("a declaration of an unknown class fails", not ok)

    ok, _ = judge_default(None, ("big",))
    check("an absent field reading big passes", ok)
    ok, _ = judge_default(None, ("big", "mini"))
    check("an absent field reading both classes fails", not ok)
    ok, _ = judge_default(["mini"], ("mini",))
    check("a fixture that declares something is not testing the default", not ok)

    ok, _ = judge_poll(True, True, "", "full-size", "umashader-0.2.6")
    check("an allowed run with no message passes", ok)
    ok, _ = judge_poll(False, True, "", "full-size", "umashader-0.2.6")
    check("a refused declared class fails", not ok)
    ok, _ = judge_poll(True, False, "", "mini", "umashader-0.2.6")
    check("an allowed undeclared class fails", not ok)
    ok, _ = judge_poll(False, False, "", "mini", "umashader-0.2.6")
    check("a refusal with no message fails", not ok)
    ok, _ = judge_poll(False, False, "this shader cannot do minis", "mini", "umashader-0.2.6")
    check("a refusal that names neither the shader nor where to go fails", not ok)
    ok, _ = judge_poll(False, False, refusal, "mini", "umashader-0.2.6")
    check("a refusal naming the shader, Outlines and Fix mini passes", ok)
    ok, _ = judge_poll(True, True, refusal, "full-size", "umashader-0.2.6")
    check("an allowed run that set a message anyway fails", not ok)
    reverse_refusal = "zz-gate-probe shades mini models only, and this is a full-size one"
    ok, _ = judge_poll(False, False, reverse_refusal, "full-size", "zz-gate-probe", ("full-size",))
    check("a full-size refusal naming the shader and the class passes", ok)
    ok, _ = judge_poll(False, False, "not for this model", "full-size", "zz-gate-probe", ("full-size",))
    check("a full-size refusal naming neither fails", not ok)

    ok, _ = judge_reverse(False, True, False)
    check("a refusal that reverses with the declaration passes", ok)
    ok, _ = judge_reverse(True, True, False)
    check("a shipped manifest that allowed a mini fails the reversal", not ok)
    ok, _ = judge_reverse(False, False, False)
    check("a mini-only manifest refused on a mini fails", not ok)
    ok, _ = judge_reverse(False, True, True)
    check("a mini-only manifest allowed on a full-size model fails", not ok)

    ok, _ = judge_run_side(("mini", ("big",)), True)
    check("a run that refuses what the poll refused passes", ok)
    ok, _ = judge_run_side(None, True)
    check("a run that would have proceeded fails", not ok)

    ok, _ = judge_cleanup(False)
    check("a removed fixture passes", ok)
    ok, _ = judge_cleanup(True)
    check("a fixture left behind fails", not ok)

    ok, _ = judge_dual({"FINISHED"}, ["Example Shader [bdy]"], ["tex_mbdy1062_00_diff"])
    check("a dual shader that finished and bound its map passes", ok)
    ok, detail = judge_dual({"FINISHED"}, ["Example Shader [bdy]"], [])
    check("a run that finished without binding any image fails", not ok, detail)
    ok, _ = judge_dual({"FINISHED"}, [], [])
    check("a run that left no material of its own fails", not ok)
    ok, _ = judge_dual({"CANCELLED"}, ["Example Shader"], ["tex_mbdy1062_00_diff"])
    ok, _ = judge_selector_kept(["mtl_x_eye_L [eye]", "mtl_x_mouth [mouth]"])
    check("a selector kept on the shaded face materials passes", ok)
    ok, detail = judge_selector_kept([])
    check("a pass that takes the selector with the material fails", not ok, detail)
    ok, _ = judge_selector_kept(["mtl_x_eye_L [eye]"])
    check("one material keeping it fails - the mouth and brows are face materials too", not ok)
    check("a run that was refused fails", not ok)

    good = [("mtl_x_cheek [decal]", "decal", True, True, 'BLEND', "blush.png"),
            ("mtl_x_mayu_l [decal]", "decal", True, True, 'BLEND', "tex_mayu_diff.png"),
            ("mtl_x_mouth [decal]", "decal", True, True, 'BLEND', "tex_mouth_diff.png")]
    ok, detail = judge_decals(good)
    check("overlay sheets on the decal role, textured and keeping their alpha, pass", ok, detail)
    ok, detail = judge_decals([])
    check("overlays nothing treated as a decal fails", not ok, detail)
    ok, detail = judge_decals([("mtl_x_mouth [stock]", "", True, True, 'BLEND', "tex_mouth_diff.png")])
    check("an overlay left on mmd's material fails", not ok, detail)
    ok, detail = judge_decals([("mtl_x_cheek [decal]", "decal", False, False, 'BLEND', "")])
    check("a decal copy with no map fails - the grey sheet", not ok, detail)
    ok, detail = judge_decals([("mtl_x_mayu_l [decal]", "decal", True, False, 'BLEND', "tex_mayu_diff.png")])
    check("a decal copy that drops the map's alpha fails", not ok, detail)
    ok, detail = judge_decals([("mtl_x_cheek [decal]", "decal", True, True, 'BLEND', "tex_cheek_diff.png")])
    check("a cheek sampling its own multiply map fails - it wants the shipped blush", not ok, detail)

    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("%d check(s) FAILED:" % len(STATE["failures"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("all judgements rejected the case they were given, and passed the one they should")
    return 0


if __name__ == "__main__":
    sys.exit(main())
