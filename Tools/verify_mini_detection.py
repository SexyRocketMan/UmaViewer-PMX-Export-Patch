"""Does the add-on's mini detection fire on every mini, and on no full-size model?

    blender --background --factory-startup --python Tools/verify_mini_detection.py -- <model.pmx | folder> ... \\
        [--big <model.pmx | folder> ...] [--out report.txt]
    python Tools/verify_mini_detection.py --selftest

`is_mini_model` is one function over three signals, and the routing that depends on it is only as good as the signals:
a mini that is not detected keeps the full-size outline (built from a `UV4` normal set a mini export does not carry),
and a full-size model that is detected as a mini gets a `Solidify` shell instead of the shader's own group. So both
directions are checked, and a model that trips one or two of the three is a failure in its own right - not a mini, and
not a clean full-size model either.

The signals, written out here rather than imported from the add-on: a bone or a material substring renamed in the
add-on has to fail this gate, not quietly redefine it.

1. the armature has no `Spine` bone;
2. some material name contains `mchr`;
3. some material name contains `face0`.

Four questions per model, each able to say no:

* the signals that fired are exactly the three (a mini) or exactly none (a full-size model);
* `is_mini_model` agrees with them;
* `describe_mini` names the verdict and the signals - the log line is what a bug report is read against;
* after `separate_by_materials` the same model still reads the same way, because "Fix mini" separates a model into one
  object per material before anything is routed on it.

A synthetic fifth check: a mesh wearing both material markers and **no armature at all** must not count the bone
signal, or every unrigged mesh in a file would be a mini.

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
# The questions above, as functions of numbers, so `--selftest` can feed each one a case it has to reject.

#: What the add-on must report, in this order. Copied rather than imported: see the module docstring.
SIGNAL_TOKENS = ("no Spine bone", "mchr material", "face0 material")

#: How many of them a mini trips and a full-size model trips.
MINI_COUNT = len(SIGNAL_TOKENS)
BIG_COUNT = 0


def judge_signals(fired, expected):
    """Question 1: the count is the expected one, and the tokens are the gate's."""
    if fired is None:
        return False, "the add-on has no mini_signals to ask"
    unknown = [token for token in fired if token not in SIGNAL_TOKENS]
    if unknown:
        return False, "unrecognised signal(s) %s" % unknown
    if len(fired) != expected:
        return False, "%d of %d signal(s) fired (%s), expected %d" % (
            len(fired), MINI_COUNT, ", ".join(fired) or "none", expected)
    return True, "%d of %d: %s" % (len(fired), MINI_COUNT, ", ".join(fired) or "none")


def judge_verdict(is_mini, expected_mini):
    """Question 2: the function's verdict is the one the signals imply."""
    if is_mini is None:
        return False, "the add-on has no is_mini_model to ask"
    if bool(is_mini) != bool(expected_mini):
        return False, "is_mini_model said %s, expected %s" % (bool(is_mini), bool(expected_mini))
    return True, "is_mini_model says %s" % bool(is_mini)


def judge_line(line, expected_mini, fired=()):
    """Question 3: the log line names the verdict, and on a mini it names every signal that fired."""
    if not line:
        return False, "describe_mini said nothing"
    wants = "is a mini" if expected_mini else "is full-size"
    if wants not in line:
        return False, "the line does not say %r: %s" % (wants, line)
    if expected_mini:
        missing = [token for token in fired if token not in line]
        if missing:
            return False, "the line does not name %s: %s" % (missing, line)
    return True, line


def judge_panel_rows(rows, expected_mini):
    """Question 6: the Model info box says which class the model is, and names it.

    The panel is where a user meets the distinction, so it cannot be the one place that keeps it quiet - and the two
    words it uses are the two a user already uses, `chibi` and `big uma`.
    """
    by_label = {label: value for label, value, _warning in rows or []}
    if "Type" not in by_label:
        return False, "the panel draws no Type row: %s" % sorted(by_label)
    wanted = "chibi" if expected_mini else "big uma"
    if by_label["Type"] != wanted:
        return False, "the Type row reads %r, expected %r" % (by_label["Type"], wanted)
    if not by_label.get("Model"):
        return False, "the Model row is empty"
    return True, "Model %r, Type %r" % (by_label["Model"], by_label["Type"])


def judge_straddle(fired):
    """The fifth check: with no armature, the bone signal cannot fire - a mesh wearing both materials is not a mini."""
    bone_fired = SIGNAL_TOKENS[0] in (fired or ())
    return (not bone_fired,
            "%d of %d signal(s) with no armature (%s)" % (len(fired or ()), MINI_COUNT,
                                                          ", ".join(fired or ()) or "none"))


# ---------------------------------------------------------------- Blender side


def addon_module():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".ModelInfo")


def activate(obj):
    """Make `obj` the active, only-selected mesh - what the operators see when they are pressed."""
    for other in bpy.data.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def measure(path):
    """Import one model, ask the add-on, and hand back everything the judgements want."""
    module = addon_module()
    P.blender_setup()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    if not meshes:
        return None
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    activate(body)
    return module, describe(module, body)


def describe(module, obj):
    """One measurement of the model `obj` belongs to, as the add-on reads it."""
    import mathutils
    meshes = module.model_meshes(obj)
    armature = module.model_armature(meshes)
    corners = [(mesh.matrix_world @ mathutils.Vector(corner)).z
               for mesh in meshes for corner in mesh.bound_box]
    return {
        "meshes": len(meshes),
        "materials": len(module.model_materials(meshes)),
        "bones": len(armature.data.bones) if armature is not None else 0,
        "height": (max(corners) - min(corners)) if corners else 0.0,
        "fired": module.mini_signals(meshes, armature),
        "verdict": module.is_mini_model(bpy.context),
        "line": module.describe_mini(bpy.context),
        "rows": module.facts(bpy.context),
        "shape": list(module.MINI_SIGNALS),
    }


def verify_model(path, expected):
    """The four questions on one model. `expected` is `MINI_COUNT` for a mini and `BIG_COUNT` for a full-size one."""
    name = os.path.basename(path)
    say("")
    say("== %s" % name)
    measured = measure(path)
    if measured is None:
        check("%s imports a mesh" % name, False, "the import produced no mesh")
        return
    module, row = measured
    say("   %d mesh(es), %d material(s), %d bone(s), %.3f tall"
        % (row["meshes"], row["materials"], row["bones"], row["height"]))

    ok, detail = judge_signals(row["fired"], expected)
    check("%s trips %d of the %d signals" % (name, expected, MINI_COUNT), ok, detail)
    ok, detail = judge_verdict(row["verdict"], expected == MINI_COUNT)
    check("%s reads as %s" % (name, "a mini" if expected == MINI_COUNT else "full-size"), ok, detail)
    ok, detail = judge_line(row["line"], expected == MINI_COUNT, row["fired"])
    check("%s says so in one line" % name, ok, detail)
    ok, detail = judge_panel_rows(row["rows"], expected == MINI_COUNT)
    check("%s says so in the Model info panel" % name, ok, detail)

    body = max((obj for obj in bpy.data.objects if obj.type == 'MESH'),
               key=lambda obj: len(obj.data.polygons))
    activate(body)
    bpy.ops.mmd_tools.separate_by_materials()
    split = [obj for obj in bpy.context.selected_objects if obj.type == 'MESH']
    if not split:
        check("%s survives a material split" % name, False, "the split left nothing selected")
        return
    activate(split[0])
    after = describe(module, split[0])
    ok = after["fired"] == row["fired"] and bool(after["verdict"]) == (expected == MINI_COUNT)
    check("%s reads the same after separate_by_materials" % name, ok,
          "%d of %d signal(s) over %d part(s)" % (len(after["fired"]), MINI_COUNT, after["meshes"]))


def verify_unrigged():
    """The synthetic fifth check: two material markers and no armature is two signals, not three."""
    say("")
    say("== synthetic: a mesh with no armature")
    module = addon_module()
    P.blender_setup()
    mesh = bpy.data.meshes.new("unrigged")
    obj = bpy.data.objects.new("unrigged", mesh)
    bpy.context.scene.collection.objects.link(obj)
    for name in ("mtl_mchr0001_00_bdy", "mtl_mchr0001_00_face0"):
        material = bpy.data.materials.new(name)
        mesh.materials.append(material)
    activate(obj)
    fired = module.mini_signals(module.model_meshes(obj), module.model_armature(module.model_meshes(obj)))
    ok, detail = judge_straddle(fired)
    check("a mesh with no armature trips no bone signal", ok, detail)
    ok, detail = judge_signals(fired, MINI_COUNT - 1)
    check("it trips the two material signals and is not a mini", ok, detail)
    ok, detail = judge_verdict(module.is_mini_model(bpy.context), False)
    check("is_mini_model does not call it a mini", ok, detail)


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
        say("no model given: name a mini .pmx or the folder holding them")
        return 1

    module = addon_module()
    say("=" * 100)
    say("%d mini(s), %d full-size model(s); the add-on's signal tokens and the gate's"
        % (len(minis), len(bigs)))
    tokens = getattr(module, "MINI_SIGNALS", None)
    ok = tuple(tokens or ()) == SIGNAL_TOKENS
    check("the add-on names the three signals the gate expects", ok, "%r" % (tokens,))

    for path in minis:
        verify_model(path, MINI_COUNT)
    for path in bigs:
        verify_model(path, BIG_COUNT)
    verify_unrigged()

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
    say("selftest: the judgements on synthetic signals")

    ok, _ = judge_signals(list(SIGNAL_TOKENS), MINI_COUNT)
    check("all three signals on a mini pass", ok)
    ok, _ = judge_signals([], BIG_COUNT)
    check("no signal on a full-size model passes", ok)
    ok, _ = judge_signals(list(SIGNAL_TOKENS), BIG_COUNT)
    check("a full-size model that trips all three fails", not ok)
    ok, _ = judge_signals([], MINI_COUNT)
    check("a mini that trips nothing fails", not ok)
    ok, _ = judge_signals(list(SIGNAL_TOKENS[:2]), MINI_COUNT)
    check("a model that trips two of three fails", not ok)
    ok, _ = judge_signals(list(SIGNAL_TOKENS[:1]), BIG_COUNT)
    check("a full-size model that trips one fails", not ok)
    ok, _ = judge_signals(["a renamed signal"], MINI_COUNT)
    check("a signal token the gate does not know fails", not ok)
    ok, _ = judge_signals(None, MINI_COUNT)
    check("an add-on with no mini_signals fails", not ok)

    ok, _ = judge_verdict(True, True)
    check("a verdict matching the signals passes", ok)
    ok, _ = judge_verdict(False, True)
    check("a mini the function does not call a mini fails", not ok)
    ok, _ = judge_verdict(True, False)
    check("a full-size model the function calls a mini fails", not ok)
    ok, _ = judge_verdict(None, True)
    check("an add-on with no is_mini_model fails", not ok)

    ok, _ = judge_line("1001 is a mini (no Spine bone, mchr material, face0 material; 150 bone(s), 10 material(s))",
                       True, SIGNAL_TOKENS)
    check("a mini's line naming every signal passes", ok)
    ok, _ = judge_line("1001 is a mini (no Spine bone)", True, SIGNAL_TOKENS)
    check("a mini's line naming one of three signals fails", not ok)
    ok, _ = judge_line("1001 is full-size (none of 3 mini signals; 437 bone(s))", False)
    check("a full-size model's line passes", ok)
    ok, _ = judge_line("1001 is a mini (none)", False)
    check("a full-size model announced as a mini fails", not ok)
    ok, _ = judge_line("", True, SIGNAL_TOKENS)
    check("an empty line fails", not ok)

    ok, _ = judge_straddle(SIGNAL_TOKENS[1:])
    check("two material signals with no armature pass the straddle check", ok)
    ok, _ = judge_straddle(list(SIGNAL_TOKENS))
    check("a bone signal with no armature fails", not ok)

    rows = [("Model", "1002_Silence Suzuka", False), ("Type", "chibi", False)]
    ok, _ = judge_panel_rows(rows, True)
    check("a chibi named in the panel passes", ok)
    ok, _ = judge_panel_rows([("Model", "1002", False), ("Type", "big uma", False)], True)
    check("a mini the panel calls a big uma fails", not ok)
    ok, _ = judge_panel_rows([("Type", "chibi", False)], True)
    check("a panel with no Model row fails", not ok)
    ok, _ = judge_panel_rows([("Model", "1001", False)], False)
    check("a panel with no Type row fails", not ok)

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
