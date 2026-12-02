"""Does `Outlines` build the right shell for the class of model it is pressed on?

    blender --background --factory-startup --python Tools/verify_outline_routing.py -- <mini.pmx> [more minis ...] \\
        [--big <full-size.pmx>] [--out report.txt]
    python Tools/verify_outline_routing.py --selftest

A mini's export carries no `UMA_OutlineWidth` and no `UV4` normal set, and the shader library's geometry group
answers both: with no normal set it falls back to the mesh's own normals, and with no width attribute it takes the
thickener's own value. So **a chibi wears the same group a full-size model does** - one mechanism, and the switches
that differ are derived from the model rather than from its class. Two things stay a chibi's own: the flat cards
over the face are skipped, and the face is *sealed* into a welded copy whose `Mask` draws its line at the silhouette
instead of inside the face, which is the one thing the group has no equivalent of.

Five questions, each able to say no:

1. a **mini whose parts are separate** gets the library's own shell on every part that should carry one, none on the
   flat cards laid over the face, and its face sealed with `Mini Outline`;
2. a **mini that has not been fixed** is refused - its parts are one object, so a shell would be drawn inside its own
   face - and the model is left with no modifier at all;
3. `Fix mini` and `Outlines` build **the same shell**: after `Fix mini`, a press of `Outlines` leaves exactly one shell
   per part and one sealed face copy, not a second of either;
4. a **full-size model** still gets the library's geometry group, and no `Mini Outline`; nothing about the unified
   chibi route may change what a big uma is built with;
5. the sealed face copy's stack stays `Armature -> Mini Outline -> Mini Outline Shell Only` after `Outlines` rebuilt it.

Exit 1 on any failure. `--selftest` proves each judgement can go red, on synthetic numbers, without Blender.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"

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
#
# The questions above, as functions of what the run found, so `--selftest` can feed each one a case it must reject.

#: What a chibi's shell is called, and what the library's is. Written out rather than imported: a modifier or a group
#: renamed in the add-on or a manifest has to fail this gate, not quietly redefine which mechanism is being checked.
MINI_SHELL = "Mini Outline"
MINI_WELD = "Mini Outline Weld"
SEALED_STACK = ("Armature", MINI_SHELL, "Mini Outline Shell Only")
BIG_MODIFIER = "Uma Outlines"

#: Parts that must carry a shell of their own, and the flat cards that must not: the eyes, brows and blush are laid
#: over the face, so a shell behind them draws a line inside it.
MINI_SKIPPED = ("_eye", "_mayu", "_cheek")


def judge_route_mini(shelled, skipped_shelled, library_modifiers, sealed_stack):
    """Question 1: the library's shell landed on every part that wants one, and on none that must not have it.

    The parts and the library are both expected now: a chibi wearing the group a full-size model wears is the point,
    so a part that took no library modifier is the failure, not the passing case it used to be.
    """
    problems = []
    if not library_modifiers:
        problems.append("no part was drawn from a shader library, so nothing built these shells")
    if not shelled:
        problems.append("no part carries the library's %r" % BIG_MODIFIER)
    if skipped_shelled:
        problems.append("a shell on a flat card: %s" % sorted(skipped_shelled))
    if not sealed_stack:
        problems.append("no sealed face copy")
    elif tuple(sealed_stack) != SEALED_STACK:
        problems.append("the sealed copy's stack is %s" % (list(sealed_stack),))
    detail = "; ".join(problems) or "%d part(s) shelled, %d skipped, face sealed" % (
        len(shelled), len(skipped_shelled))
    return (not problems), detail


def judge_refused(status, message, modifiers_after):
    """Question 2: an unfixed mini is refused with a reason, and nothing was built on it."""
    problems = []
    if "CANCELLED" not in (status or []):
        problems.append("the operator returned %s" % (sorted(status) if status else "nothing",))
    if "Fix mini" not in (message or ""):
        problems.append("the message does not say to run Fix mini: %r" % (message or "")[:160])
    if modifiers_after:
        problems.append("%d modifier(s) were added anyway: %s" % (len(modifiers_after), sorted(modifiers_after)))
    detail = "; ".join(problems) or "refused, and the model is untouched"
    return (not problems), detail


def judge_same_shell(fixed, rebuilt):
    """Question 3: `Outlines` over a fixed mini refreshes the shell rather than stacking a second one."""
    problems = []
    if not fixed or not rebuilt:
        problems.append("a run shelled no part at all (%d then %d)" % (len(fixed), len(rebuilt)))
    if sorted(fixed) != sorted(rebuilt):
        problems.append("the parts differ: %s then %s" % (sorted(fixed), sorted(rebuilt)))
    stacked = sorted(name for name, count in rebuilt.items() if count != 1)
    if stacked:
        problems.append("a part carries more than one shell: %s" % stacked)
    detail = "; ".join(problems) or "%d part(s), one shell each, before and after" % len(rebuilt)
    return (not problems), detail


def judge_route_big(library_modifiers, mini_shelled):
    """Question 4: a full-size model kept the library's geometry group."""
    problems = []
    if not library_modifiers:
        problems.append("no modifier drawn from a shader library")
    if mini_shelled:
        problems.append("the chibi shell on a full-size model: %s" % sorted(mini_shelled))
    detail = "; ".join(problems) or "the library's group on %s" % sorted(library_modifiers)
    return (not problems), detail


# ---------------------------------------------------------------- Blender side


def addon_module():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".AddonOperators")


def model_info():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".ModelInfo")


def import_model(path):
    """Import one model and make its body the active mesh - what an operator sees when it is pressed."""
    P.blender_setup()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    return body


def split_by_materials():
    """`Fix mini`'s first step, so the parts the chibi shell keys off exist as objects."""
    bpy.ops.mmd_tools.separate_by_materials()
    parts = [obj for obj in bpy.context.selected_objects if obj.type == 'MESH']
    if parts:
        bpy.context.view_layer.objects.active = parts[0]
    return parts


def shells(parts):
    """`{object name: how many of the library's outline modifiers}` over the given parts.

    The sealed face copy is not one of these: it carries `Mini Outline`, which is the chibi's own mechanism and is
    checked on its own as a stack.
    """
    found = {}
    for obj in parts:
        count = sum(1 for modifier in obj.modifiers if modifier.name == BIG_MODIFIER)
        if count:
            found[obj.name] = count
    return found


def chibi_shells(parts):
    """`{object name: how many Mini Outline modifiers}` - the chibi mechanism, which a full-size model must not have.

    Separate from `shells`, which counts the library's modifier: since the chibi route wears that one too, counting it
    here would report a full-size model's own shell as a chibi shell.
    """
    found = {}
    for obj in parts:
        count = sum(1 for modifier in obj.modifiers if modifier.name == MINI_SHELL)
        if count:
            found[obj.name] = count
    return found


def library_modifiers(parts):
    """Every modifier whose type is a geometry node tree - the full-size mechanism, by its nature rather than its name."""
    return ["%s:%s" % (obj.name, modifier.name)
            for obj in parts for modifier in obj.modifiers if modifier.type == 'NODES']


def sealed_stack():
    """The modifier stack of the sealed face copy, if one was made.

    Read over every mesh in the scene rather than over the model's parts: the copy is named `<face>_outline`, and a
    part list that filters those out would report the copy missing however well the build went.
    """
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or not obj.name.endswith("_outline"):
            continue
        names = [modifier.name for modifier in obj.modifiers]
        if names:
            return names
    return None


def run_outlines():
    """`bpy.ops.uma.apply_outlines`, with its refusal caught: an ERROR report raises in Python."""
    try:
        return bpy.ops.uma.apply_outlines(), ""
    except RuntimeError as error:
        return {"CANCELLED"}, str(error)


def parts_now():
    return [obj for obj in bpy.data.objects if obj.type == 'MESH' and not obj.name.endswith("_outline")]


def modifier_names():
    """Every modifier name on every mesh in the scene - what a press added is the difference of two of these."""
    return {modifier.name for obj in bpy.data.objects if obj.type == 'MESH' for modifier in obj.modifiers}


def verify_mini(path):
    """Questions 1, 2, 3 and 5 on one mini."""
    say("")
    say("== %s" % os.path.basename(path))

    # 2 first, on a model straight out of the importer: one object, every material, no _face0 among the names.
    import_model(path)
    before = modifier_names()
    status, message = run_outlines()
    added = [name for name in modifier_names() - before]
    ok, detail = judge_refused(status, message, added)
    check("an unfixed mini is refused, and says to run Fix mini", ok, detail)

    # 1: the parts Fix mini would have made, then the same press.
    import_model(path)
    split_by_materials()
    status, message = run_outlines()
    after = parts_now()
    shelled = shells(after)
    skipped = [name for name in shelled if any(key in name.lower() for key in MINI_SKIPPED)]
    ok, detail = judge_route_mini(shelled, skipped, library_modifiers(after), sealed_stack())
    check("the library's shell went on the parts and not on the cards", ok, detail)
    check("the operator reported rather than refusing", "FINISHED" in status,
          "returned %s%s" % (sorted(status), (": " + message[:120]) if message else ""))

    # The shell must be drawn with its own material. The group's `Set Material` does not resolve one in the evaluated
    # result, so a part that never had the shell material appended evaluates to `None` and the outline draws white -
    # which is what every chibi did once the unified route started skipping the cutout's material wiring, and nothing
    # above reports it: the modifier is there, the parts are right, and only the picture is wrong.
    bare = []
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in after:
        if not any(modifier.name == BIG_MODIFIER for modifier in obj.modifiers):
            continue
        evaluated = obj.evaluated_get(depsgraph)
        shell = evaluated.to_mesh()
        try:
            names = [material.name for material in shell.materials if material is not None]
        finally:
            evaluated.to_mesh_clear()
        if not any("Outline" in name for name in names):
            bare.append("%s: %s" % (obj.name, names))
    check("every shelled part's evaluated shell carries an outline material", not bare, "; ".join(bare) or "all of them")

    # Blender 5.3 derives the Edit Mode cage from the evaluated geometry set, and a set carrying instances with no mesh
    # component leaves the cage null - which the UV editor dereferences (see the outline crash document). Realizing
    # before the group output is what hands the cage a mesh, and it has to be on the object's *copy* of the group.
    unrealized = []
    for obj in after:
        for modifier in obj.modifiers:
            group = getattr(modifier, "node_group", None)
            if group is None or modifier.name != BIG_MODIFIER:
                continue
            output = next((node for node in group.nodes if node.bl_idname == 'NodeGroupOutput'), None)
            source = output.inputs[0].links[0].from_node if output is not None and output.inputs[0].is_linked else None
            if source is None or source.bl_idname != 'GeometryNodeRealizeInstances':
                unrealized.append(obj.name)
    check("every shelled part realizes its instances before the group output", not unrealized,
          ", ".join(unrealized) or "all of them")

    # 5: the sealed copy's stack, which the routing must have left in the order the mask depends on.
    stack = sealed_stack()
    check("the sealed face copy's stack is Armature -> Mini Outline -> Shell Only",
          tuple(stack or ()) == SEALED_STACK, "%s" % (list(stack) if stack else "no sealed copy",))

    # 3: the flow the two buttons make - `Fix mini`, then `Outlines` - and a second `Outlines` refreshes that shell
    # instead of stacking a second one. `Fix mini` itself builds no shell, which is the split this gate keeps.
    import_model(path)
    try:
        bpy.ops.uma.fixmini()
    except RuntimeError as error:
        check("Fix mini runs on %s" % os.path.basename(path), False, str(error)[:160])
        return
    check("Fix mini leaves the outline to Outlines", not shells(parts_now()),
          "%s" % (sorted(shells(parts_now())),))
    try:
        bpy.ops.uma.apply_outlines()
    except RuntimeError as error:
        say("   apply_outlines after Fix mini: %s" % str(error)[:160])
    first = shells(parts_now())
    try:
        bpy.ops.uma.apply_outlines()
    except RuntimeError as error:
        say("   the second apply_outlines: %s" % str(error)[:160])
    rebuilt = shells(parts_now())
    ok, detail = judge_same_shell(first, rebuilt)
    check("a second Outlines refreshes the shell instead of stacking one", ok, detail)
    sealed_copies = [obj.name for obj in bpy.data.objects if obj.name.endswith("_outline") and obj.type == 'MESH']
    check("there is one sealed face copy after both presses", len(sealed_copies) == 1,
          "%d: %s" % (len(sealed_copies), sorted(sealed_copies)))


def verify_big(path):
    """Question 4: the full-size route is untouched."""
    say("")
    say("== %s (full-size)" % os.path.basename(path))
    import_model(path)
    status, message = run_outlines()
    after = parts_now()
    ok, detail = judge_route_big(library_modifiers(after), chibi_shells(after))
    check("%s keeps the library's geometry group" % os.path.basename(path), ok, detail)
    check("the full-size run finished", "FINISHED" in status,
          "returned %s%s" % (sorted(status), (": " + message[:120]) if message else ""))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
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
    minis = P.models([value for value in argv if not value.startswith("--")])
    bigs = P.models(bigs)
    if not minis:
        say("no mini given: name a mini .pmx, or the folder holding them")
        return 1

    say("=" * 100)
    say("%d mini(s), %d full-size model(s)" % (len(minis), len(bigs)))
    for path in minis:
        verify_mini(path)
    for path in bigs:
        verify_big(path)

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
    say("selftest: the judgements on synthetic shells")
    stack = list(SEALED_STACK)

    ok, _ = judge_route_mini(["a_bdy"], [], ["a_bdy:Uma Outlines"], stack)
    check("a body shelled, no card, face sealed passes", ok)
    ok, _ = judge_route_mini([], [], [], stack)
    check("nothing shelled fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], ["a_eye"], [], stack)
    check("a shell on a flat card fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], [], ["a_bdy:Uma Outlines"], stack)
    check("a mini wearing the library's shell passes", ok)
    ok, _ = judge_route_mini(["a_bdy"], [], [], stack)
    check("a shell that no library built fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], [], [], None)
    check("no sealed face copy fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], [], [], ["Mini Outline", "Armature", "Mini Outline Shell Only"])
    check("a sealed copy whose stack is in another order fails", not ok)

    ok, _ = judge_refused({"CANCELLED"}, "Run \"Fix mini umamusume model\" first", [])
    check("a refusal naming Fix mini passes", ok)
    ok, _ = judge_refused({"FINISHED"}, "Run \"Fix mini\" first", [])
    check("an unfixed mini that was shelled anyway fails", not ok)
    ok, _ = judge_refused({"CANCELLED"}, "no shader manifest", [])
    check("a refusal for the wrong reason fails", not ok)
    ok, _ = judge_refused({"CANCELLED"}, "Run \"Fix mini\" first", [MINI_SHELL])
    check("a refusal that added a modifier anyway fails", not ok)

    ok, _ = judge_same_shell({"a_bdy": 1, "a_hair": 1}, {"a_bdy": 1, "a_hair": 1})
    check("the same parts once each before and after passes", ok)
    ok, _ = judge_same_shell({"a_bdy": 1}, {"a_bdy": 2})
    check("a second shell stacked on one part fails", not ok)
    ok, _ = judge_same_shell({"a_bdy": 1}, {})
    check("a re-run that shelled nothing fails", not ok)
    ok, _ = judge_same_shell({"a_bdy": 1}, {"a_bdy": 1, "a_leg": 1})
    check("a re-run that shelled a new part fails", not ok)

    ok, _ = judge_route_big(["a_bdy:Uma Outlines"], {})
    check("a full-size model with the library's group passes", ok)
    ok, _ = judge_route_big([], {})
    check("a full-size model with no shell fails", not ok)
    ok, _ = judge_route_big(["a_bdy:Uma Outlines"], {"a_bdy": 1})
    check("the chibi shell on a full-size model fails", not ok)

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
