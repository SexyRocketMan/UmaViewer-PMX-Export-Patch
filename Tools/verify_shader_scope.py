"""Does the shader's scope hold: one set of values per character, one cheap driver each, and copy buttons that stay
inside their shader?

    blender --background --factory-startup --python Tools/verify_shader_scope.py -- <model.pmx | folder> \\
        [--addon <path to the add-on repo>] [--out report.txt]
    python Tools/verify_shader_scope.py --selftest [--addon <path>]

A look belongs to the character, not to the scene. Every material copy a `Shading` run makes is driven from the root
empty of the uma wearing it, so three characters on three shaders are three independently editable looks in one file,
and one edit plus a depsgraph update costs no measurable time. What that arrangement can lose, it loses quietly:

1. **One variable, and not `SCRIPTED`.** A driver reading a custom property through a scripted expression costs a
   Python call per setting per copy per frame - the old `local if local >= 0 else glob` over two variables, which is
   what the per-character values replaced. A setting added later that reaches for the same expression brings the frame
   drops back and nothing else notices.
2. **The control recognises what it wrote.** "One variable, not `SCRIPTED`" is satisfied by an empty set, so the
   drivers have to be found at all and the signature check the panel counts with has to agree with the drivers the
   same build wrote. When it does not, `status()` reports a driven character as `baked` and the panel tells the user
   the sliders do nothing until Hook up is run again.
3. **Three characters on three shaders carry only their own shader's keys.** A root holding another shader's keys
   reads as one table's rows on a character wearing a different one, and the write that puts them there does not
   raise: assigning an ID property creates it.
4. **A value set by hand survives a re-shade.** Otherwise the one thing a user does to a character is the one thing a
   later Shading run throws away.
5. **`uma.shader_copy_to_all`** touches every other character on this shader and nobody else.
6. **`uma.shader_copy_to_selected`** touches only the selected ones, which its own docstring limits to "the selected
   characters that wear this shader".
7. **Both copy buttons copy this shader's keys even when the table was last left pointing at another shader.** The
   table is module-global and rebound at each entry point, so a button pressed after a draw of a different shader's
   block copies whatever that block's key list was - and since a copy of no value writes nothing, the button reports
   that it copied nothing and looks like a no-op rather than a fault.

The fixture is the model named, imported four times: two characters on the first shader, one on the second, one on the
third. Two on one shader is what the copy scopes are about; three shaders is what the key scoping is about.

Exit 1 on any failure. `--selftest` proves each judgement can go red on synthetic answers, with no Blender and no
model.
"""
import importlib
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..",
                             "uma_addon_agemasen")

try:
    import bpy
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

import probe_mini_uma as P  # noqa: E402

STATE = {"failures": [], "lines": []}

#: The four characters, in the order they are imported: two on one shader so a copy has somewhere to go, and one on
#: each of the other two so a copy has someone it must leave alone. Written out rather than discovered - a gate that
#: quietly ran on two shaders would stop asking questions 3, 6 and 7.
FIXTURE = (("A", "umashader-0.2.6"), ("B", "umashader-0.2.6"), ("C", "spork-1.0"), ("D", "example-1.0"))

#: What two values are allowed to differ by, a slider's own precision.
TOLERANCE = 1e-6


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


def judge_driver(kind, variables):
    """Question 1: one driver is `AVERAGE` over exactly one `SINGLE_PROP` variable.

    `SCRIPTED` is failed by name rather than as "not AVERAGE", because it is the one that comes back: it is how a
    driver reading two properties has to be built, and it is what this control used to write.
    """
    if kind == 'SCRIPTED':
        return False, "is SCRIPTED - a Python call per setting per copy per frame"
    if kind != 'AVERAGE':
        return False, "is %s, and AVERAGE over one variable is what a copy costs" % kind
    if len(variables) != 1:
        return False, "carries %d variable(s) (%s), and one is the whole point" % (
            len(variables), ", ".join(variables) or "none")
    if variables[0] != 'SINGLE_PROP':
        return False, "its one variable is %s, not SINGLE_PROP" % variables[0]
    return True, "AVERAGE over one SINGLE_PROP"


def judge_host_idle(carried_on_sun, variables_pointing_at_it):
    """Question 8: the sun carries no settings, and no driver reads it.

    The values are the character's own, so a setting on the sun is a control that moves a number nothing follows -
    the slider moves, the character does not, and nothing raises. Two halves, because either alone can be true while
    the sun is still load-bearing: values left on it with no reader (the state a file from before the change is in)
    and a reader with no values (a driver that would then read 0).
    """
    if carried_on_sun:
        return False, "the sun carries %d setting(s): %s" % (len(carried_on_sun), sorted(carried_on_sun)[:6])
    if variables_pointing_at_it:
        return False, "%d driver variable(s) still read the sun" % variables_pointing_at_it
    return True, "no settings on the sun, and no driver reading it"


def judge_signature(recognised, total):
    """Question 2a: the signature check recognises the drivers this build wrote.

    A total of 0 fails even though question 1 holds over it vacuously. That is the shape of the defect this question
    exists for: the drivers are on the material and the check cannot see them.
    """
    if total == 0:
        return False, "no driver was found on this character at all, so question 1 held over nothing"
    if recognised != total:
        return False, "the signature check recognises %d of %d driver(s)" % (recognised, total)
    return True, "all %d recognised" % total


def judge_status(mode, counted, total):
    """Question 2b: `status()` says `driven`, and counts the same drivers."""
    if total == 0:
        return False, "no drivers to count"
    if mode != "driven":
        return False, "status() says %r for a character with %d driver(s) - the panel reads that as baked" % (
            mode, total)
    if counted != total:
        return False, "status() counts %d of the %d driver(s) on the character" % (counted, total)
    return True, "driven, %d of %d counted" % (counted, total)


def judge_scope(carried, own, label):
    """Question 3: a root carries exactly its own shader's keys - no stranger's, and none of its own missing.

    A missing key matters as much as a foreign one and is quieter: the row's driver reads a property that is not
    there, so it does nothing on that character while the panel still draws it.
    """
    carried, own = set(carried), set(own)
    foreign = sorted(carried - own)
    missing = sorted(own - carried)
    if foreign:
        return False, "%s carries %d key(s) its shader does not have: %s" % (label, len(foreign), foreign[:6])
    if missing:
        return False, "%s is missing %d of its own shader's key(s): %s" % (label, len(missing), missing[:6])
    return True, "%d key(s), all its own shader's" % len(carried)


def judge_survives(key, before, after):
    """Question 4: a value written by hand is still there after a Shading run."""
    if after is None:
        return False, "%s is gone from the root after the re-shade" % key
    if not near(before, after):
        return False, "%s was %r and the re-shade made it %r" % (key, before, after)
    return True, "%s is still %r" % (key, before)


def judge_touched(touched, expected, label):
    """Questions 5, 6 and 7a: exactly the characters the button should reach, and nobody else."""
    touched, expected = set(touched), set(expected)
    unexpected = sorted(touched - expected)
    missed = sorted(expected - touched)
    if unexpected:
        return False, "%s also changed %s" % (label, unexpected)
    if missed:
        return False, "%s did not change %s" % (label, missed)
    return True, "%s touched %s" % (label, sorted(expected))


def judge_copied(names, arrived, expected_value, label):
    """Questions 5, 6 and 7b: the value that arrived is the source's."""
    if not names:
        return False, "%s had no target to check" % label
    wrong = [name for name in sorted(names) if not near(expected_value, arrived.get(name))]
    if wrong:
        return False, "%s left %s at %s, not the source's %r" % (
            label, wrong, [arrived.get(name) for name in wrong], expected_value)
    return True, "%s took %r" % (", ".join(sorted(names)), expected_value)


def near(left, right):
    """Two values equal to a slider's tolerance, colours compared channel by channel."""
    if left is None or right is None:
        return left is right
    if isinstance(left, str) or isinstance(right, str):
        return left == right
    try:
        return abs(float(left) - float(right)) <= TOLERANCE
    except (TypeError, ValueError):
        pass
    try:
        left = [float(value) for value in left]
        right = [float(value) for value in right]
    except (TypeError, ValueError):
        return left == right
    return len(left) == len(right) and all(abs(a - b) <= TOLERANCE for a, b in zip(left, right))


# ---------------------------------------------------------------- Blender side


def addon_operators(addon_repo):
    """`(UmaShaderControl, ShaderManifest)` from the add-on, by import or from the repository's path."""
    try:
        return (importlib.import_module(ADDON + "." + OPERATORS + ".UmaShaderControl"),
                importlib.import_module(ADDON + "." + OPERATORS + ".ShaderManifest"))
    except ImportError:
        sys.path.insert(0, os.path.join(addon_repo, "uma_addon", "addons", "uma_addon", "operators"))
        return importlib.import_module("UmaShaderControl"), importlib.import_module("ShaderManifest")


def select(objects):
    """Make `objects` the whole selection, with the first active."""
    for obj in bpy.data.objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0] if objects else None


def import_character(model, control):
    """Import one more character and make its body the only selected mesh, as a user would before Shading."""
    bpy.ops.mmd_tools.import_model(filepath=model, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    body = max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda obj: len(obj.data.polygons))
    select([body])
    return body, control.root_object(body)


def shade(context, body, shader_id):
    """Run `Shading` on one character and return what the operator returned."""
    context.scene.uma_scene.shader = shader_id
    select([body])
    return bpy.ops.uma.apply_shader()


def meshes_of(root):
    """Every mesh of the character whose root empty is `root`."""
    return [obj for obj in bpy.context.scene.objects if obj.type == 'MESH' and root_object(obj) is root]


def root_object(obj):
    """The top of an object's parent chain, the way the control's own `root_object` reads it."""
    top = obj
    seen = set()
    while top.parent is not None and top.parent.name not in seen:
        seen.add(top.name)
        top = top.parent
    return top


def keys_under_table(control, context, manifest):
    """One shader's key list, read under its own table - the table is module-global, so this is the only way to ask."""
    control.use_table(context, manifest=manifest)
    return tuple(control.KEYS)


def numeric_keys(control, keys):
    """The settings of `kind: number` among `keys`, for value checks a single comparison can settle."""
    return [key for key in keys if control.SETTING_BY_KEY[key]["kind"] == "number"]


def carried(root, universe):
    """The shader keys a root empty actually holds."""
    return tuple(name for name in root.keys() if name in universe)


def drivers_on(materials):
    """`[(driver kind, [variable types])]` and the curves themselves, per copy."""
    found, curves = [], []
    for material in materials:
        tree = getattr(material, "node_tree", None)
        if tree is None or tree.animation_data is None:
            continue
        for curve in tree.animation_data.drivers:
            curves.append(curve)
            found.append((curve.driver.type, [variable.type for variable in curve.driver.variables]))
    return found, curves


def as_hashable(value):
    """An ID property value in a shape two snapshots can be compared through."""
    if value is None or isinstance(value, (str, bool)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        pass
    try:
        return tuple(float(component) for component in value)
    except (TypeError, ValueError):
        return repr(value)


def snapshot(roots, universe):
    """Every shader key's value on every root, so "who did this button change" is a comparison and not an opinion."""
    return {name: {key: as_hashable(root.get(key)) for key in universe} for name, root in roots.items()}


def changed(before, after):
    """Which characters differ between two snapshots."""
    return [name for name in sorted(before)
            if any(not near(before[name].get(key), after[name].get(key)) for key in before[name])]


def set_value(control, root, key, value):
    """Write one value onto a root that already holds the key - never create it, which is what is being tested."""
    if key in root.keys():
        control.write_value(root, key, value)


# ----------------------------------------------------------------------- main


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
    models = P.models([value for value in argv if not value.startswith("--")])
    if not models:
        say("name a model (or a folder holding them): the four characters are four imports of it")
        return 1
    if not IN_BLENDER:
        say("this half needs Blender: run it with --python inside Blender, or use --selftest for the judgements")
        return 1

    control, manifests = addon_operators(addon_repo)
    shipped = manifests.available(refresh=True)
    absent = [shader_id for _name, shader_id in FIXTURE if shader_id not in shipped]
    say("=" * 100)
    if absent:
        say("the add-on offers no %s, and the fixture needs all three shaders" % absent)
        return 1

    try:
        drive(control, shipped, models[0])
    except Exception:
        traceback.print_exc()
        check("the run reached the verdict without raising", False,
              traceback.format_exc(limit=2).strip().splitlines()[-1])
    return verdict(out)


def drive(control, shipped, model):
    """The fixture and the questions. A raise here is recorded and the verdict still said: a gate that dies silently
    reads as a gate with nothing to say."""
    P.blender_setup()
    context = bpy.context
    say("fixture: %s imported %d times - %s" % (os.path.basename(model), len(FIXTURE),
                                                ", ".join("%s on %s" % pair for pair in FIXTURE)))

    # ---- the fixture: four characters, three shaders
    roots, bodies, intended = {}, {}, {}
    for name, shader_id in FIXTURE:
        body, root = import_character(model, control)
        roots[name], bodies[name], intended[name] = root, body, shader_id
        result = shade(context, body, shader_id)
        check("%s shades with %s" % (name, shader_id), "FINISHED" in result, str(sorted(result)))

    tables = {shader_id: keys_under_table(control, context, shipped[shader_id])
              for _name, shader_id in FIXTURE}
    universe = set()
    for keys in tables.values():
        universe.update(keys)
    say("")
    say("keys per shader: %s" % ", ".join("%s %d" % (shader_id, len(keys))
                                          for shader_id, keys in sorted(tables.items())))
    if len(tables) < 3:
        check("the fixture holds three distinct shaders", False, "%d found" % len(tables))
        return

    # ---- which shader each character is actually wearing, before anything is asked about its keys
    say("")
    say("== what each character wears")
    worn = {}
    for name in sorted(roots):
        copies = control.character_materials(meshes_of(roots[name]))
        manifest = control.shader_of(copies[0], context) if copies else None
        worn[name] = (manifest or {}).get("id")
        check("%s wears %s" % (name, intended[name]), worn[name] == intended[name],
              "shader_of says %r over %d copy(ies)" % (worn[name], len(copies)))

    # ---- questions 1 and 2: the drivers
    say("")
    say("== the drivers")
    for name in ("A", "C"):
        materials = control.character_materials(meshes_of(roots[name]))
        found, curves = drivers_on(materials)
        bad = []
        for kind, variables in found:
            ok, detail = judge_driver(kind, variables)
            if not ok:
                bad.append(detail)
        check("%s's %d driver(s) are one AVERAGE variable each" % (name, len(found)), bool(found) and not bad,
              "; ".join(bad[:4]) if bad else ("all AVERAGE over one SINGLE_PROP" if found else "none found"))
        recognised = sum(1 for curve in curves if control._is_our_driver(curve))
        ok, detail = judge_signature(recognised, len(curves))
        check("%s's drivers are recognised by the control's own signature check" % name, ok, detail)
        select(meshes_of(roots[name]))
        mode, counted = control.status(context)
        ok, detail = judge_status(mode, counted, len(curves))
        check("status() reports %s as driven, and counts them" % name, ok, detail)

    # ---- question 3: no root carries another shader's keys
    say("")
    say("== the keys each root carries")
    for name in sorted(roots):
        ok, detail = judge_scope(carried(roots[name], universe), tables[worn[name]], name)
        check("%s carries only %s's keys" % (name, worn[name]), ok, detail)

    # ---- question 8: the sun carries no settings, and no driver reads it
    say("")
    say("== the sun")
    suns = [obj for obj in context.scene.objects if obj.type == 'EMPTY' and "Uma Sun" in obj.name]
    on_sun = sorted({name for obj in suns for name in obj.keys() if name in universe})
    reading_sun = 0
    for name in sorted(roots):
        materials = control.character_materials(meshes_of(roots[name]))
        _found, curves = drivers_on(materials)
        for curve in curves:
            for variable in curve.driver.variables:
                for target in variable.targets:
                    if any(target.id is sun for sun in suns):
                        reading_sun += 1
    ok, detail = judge_host_idle(on_sun, reading_sun)
    check("the Uma Sun carries no settings of the shader's, and no driver reads it", ok, detail)

    # ---- question 4: a value set by hand survives a re-shade
    say("")
    say("== a value set by hand")
    mine = worn["A"]
    control.use_table(context, manifest=shipped[mine])
    key = numeric_keys(control, tables[mine])[0]
    set_value(control, roots["A"], key, 0.42)
    shade(context, bodies["A"], mine)
    control.use_table(context, manifest=shipped[mine])
    ok, detail = judge_survives(key, 0.42, control.read_value(roots["A"], key, control.SETTING_BY_KEY[key]))
    check("the value a user set survives another Shading run", ok, detail)

    # ---- questions 5 and 6: the copy scopes, with the table where the panel would leave it
    say("")
    say("== the copy buttons")
    for label, targets, run in (("copy to all", ["B"], lambda: bpy.ops.uma.shader_copy_to_all()),
                                ("copy to selected", ["B"], lambda: bpy.ops.uma.shader_copy_to_selected())):
        control.use_table(context, manifest=shipped[mine])
        set_value(control, roots["A"], key, 0.33)
        for name in ("B", "C", "D"):
            set_value(control, roots[name], key, 0.11)
        before = snapshot(roots, universe)
        select([bodies["A"]] + ([bodies[n] for n in targets] if label == "copy to selected" else []))
        run()
        after = snapshot(roots, universe)
        ok, detail = judge_touched(changed(before, after), targets, label)
        check("%s changes the other character on this shader and nobody else" % label, ok, detail)
        ok, detail = judge_copied(targets, {name: after[name].get(key) for name in targets}, 0.33, label)
        check("...and the value that arrived is the source's", ok, detail)
        for name in ("C", "D"):
            ok, detail = judge_scope(carried(roots[name], universe), tables[worn[name]], name)
            check("%s, off this shader, is left alone by %s" % (name, label), ok, detail)

    # ---- question 7a: a character on another shader selected alongside - a target the description excludes
    control.use_table(context, manifest=shipped[mine])
    set_value(control, roots["A"], key, 0.66)
    before = snapshot(roots, universe)
    select([bodies["A"], bodies["C"]])
    result = bpy.ops.uma.shader_copy_to_selected()
    after = snapshot(roots, universe)
    ok, detail = judge_touched(changed(before, after), [], "copy to selected, C selected too")
    check("a selected character on another shader is not a copy target", ok, detail)
    check("...and the button says there was nobody on this shader rather than copying anyway",
          "CANCELLED" in result, str(sorted(result)))
    ok, detail = judge_scope(carried(roots["C"], universe), tables[worn["C"]], "C")
    check("...and C gains none of %s's keys" % mine, ok, detail)

    # ---- question 7b: the table left on another shader, and a legitimate target
    control.use_table(context, manifest=shipped[mine])
    only_mine = [key for key in numeric_keys(control, tables[mine]) if key not in tables[worn["C"]]]
    stale_key = only_mine[0] if only_mine else key
    set_value(control, roots["A"], stale_key, 0.77)
    # the table now sits where a panel drawing C's block would have left it, which is the state the button has to
    # cope with: the value above is written under the table that owns the key, and the copy runs under the other one
    control.use_table(context, manifest=shipped[worn["C"]])
    before = snapshot(roots, universe)
    select([bodies["A"]])
    bpy.ops.uma.shader_copy_to_all()
    after = snapshot(roots, universe)
    ok, detail = judge_copied(["B"], {"B": after["B"].get(stale_key)}, 0.77,
                              "copy to all with the table left on %s" % worn["C"])
    check("the copy still copies this shader's keys when the table was left on another", ok, detail)
    ok, detail = judge_scope(carried(roots["B"], universe), tables[worn["B"]], "B")
    check("...and B gains none of %s's keys" % worn["C"], ok, detail)


def verdict(out):
    """The one exit: verdict first, then the file, so a saved run carries the answer it reached - a failing one too."""
    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
    else:
        say("RESULT: PASS - %d check(s), 0 failure(s)" % total)
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(STATE["lines"]) + "\n")
        say("the run is in %s" % out)
    return 1 if STATE["failures"] else 0


# ------------------------------------------------------------------- selftest


def selftest():
    """Each judgement, given a case it has to reject. No Blender, no model."""
    say("=" * 100)
    say("selftest: the judgements on synthetic answers")

    ok, _ = judge_driver('AVERAGE', ['SINGLE_PROP'])
    check("an AVERAGE driver over one property passes", ok)
    ok, _ = judge_driver('SCRIPTED', ['SINGLE_PROP'])
    check("a SCRIPTED driver fails", not ok)
    ok, _ = judge_driver('AVERAGE', ['SINGLE_PROP', 'SINGLE_PROP'])
    check("two variables fail", not ok)
    ok, _ = judge_driver('AVERAGE', [])
    check("a driver with no variable fails", not ok)
    ok, _ = judge_driver('AVERAGE', ['TRANSFORMS'])
    check("a variable that is not SINGLE_PROP fails", not ok)
    ok, _ = judge_driver('SUM', ['SINGLE_PROP'])
    check("a type that is neither AVERAGE nor SCRIPTED fails", not ok)

    ok, _ = judge_signature(414, 414)
    check("every driver recognised passes", ok)
    ok, _ = judge_signature(0, 257)
    check("drivers the signature check cannot see fail", not ok)
    ok, _ = judge_signature(413, 414)
    check("one unrecognised driver fails", not ok)
    ok, _ = judge_signature(0, 0)
    check("no drivers at all fails rather than passing vacuously", not ok)

    ok, _ = judge_host_idle([], 0)
    check("a sun with no settings and no reader passes", ok)
    ok, _ = judge_host_idle(["uma_shader_x"], 0)
    check("a setting left on the sun fails", not ok)
    ok, _ = judge_host_idle([], 257)
    check("a driver still reading the sun fails", not ok)

    ok, _ = judge_status("driven", 414, 414)
    check("driven with the whole count passes", ok)
    ok, _ = judge_status("baked", 0, 257)
    check("baked on a driven character fails", not ok)
    ok, _ = judge_status("driven", 413, 414)
    check("driven with an undercount fails", not ok)
    ok, _ = judge_status("driven", 0, 0)
    check("nothing to count fails", not ok)

    ok, _ = judge_scope(["a", "b"], ("a", "b"), "A")
    check("a root with exactly its own keys passes", ok)
    ok, _ = judge_scope(["a", "b", "z"], ("a", "b"), "A")
    check("a root carrying a stranger's key fails", not ok)
    ok, _ = judge_scope(["a"], ("a", "b"), "A")
    check("a root missing one of its own keys fails", not ok)
    ok, _ = judge_scope([], (), "A")
    check("a shader with no settings and a root with none passes", ok)
    ok, _ = judge_scope(["a"], (), "A")
    check("a root holding a key for a shader with no settings fails", not ok)

    ok, _ = judge_survives("ker", 0.42, 0.42)
    check("a value that survives passes", ok)
    ok, _ = judge_survives("ker", 0.42, 0.11)
    check("a value the re-shade overwrote fails", not ok)
    ok, _ = judge_survives("ker", 0.42, None)
    check("a key the re-shade removed fails", not ok)

    ok, _ = judge_touched(["A", "B"], ("A", "B"), "copy")
    check("exactly the expected characters passes", ok)
    ok, _ = judge_touched(["A", "B", "C"], ("A", "B"), "copy")
    check("one character too many fails", not ok)
    ok, _ = judge_touched(["A"], ("A", "B"), "copy")
    check("one character too few fails", not ok)

    ok, _ = judge_copied(["B"], {"B": 0.33}, 0.33, "copy")
    check("the source's value arriving passes", ok)
    ok, _ = judge_copied(["B"], {"B": 0.11}, 0.33, "copy")
    check("a value that did not arrive fails", not ok)
    ok, _ = judge_copied([], {}, 0.33, "copy")
    check("a copy with no target fails", not ok)

    ok = near((1.0, 0.5, 0.0, 1.0), [1.0, 0.5, 0.0, 1.0])
    check("a colour compares channel by channel", ok)
    ok = near((1.0, 0.5, 0.0, 1.0), (1.0, 0.5, 0.0, 0.9))
    check("a colour with one channel off does not compare equal", not ok)
    ok = near(None, None)
    check("two absent values compare equal", ok)
    ok = near(None, 0.0)
    check("absent and zero do not compare equal", not ok)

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
