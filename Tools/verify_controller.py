"""Does "Generate controller for umamusume" build a rig on a chibi - and stay silent on a full-size model?

    blender --background --factory-startup --python Tools/verify_controller.py -- <chibi.pmx> [--big <model.pmx>] \\
        [--out report.txt]
    python Tools/verify_controller.py --selftest

The operator raised on every mini: a chibi's spine is rebuilt from a five-bone map instead of six, the neck lands off
its parent's tail, and rigify refuses the chain - `Cannot connect chain - bone position is disjoint` - which loses the
whole generated rig rather than one bone. Three helpers carry the fix (add-on `29f2c3d`): `snap_chain_bones` moves the
bone onto its parent's tail, `generate_rigify` drops a connection rigify refuses and tries again, and
`deform_parent_bone` hangs a bone off the nearest deform bone instead of raising `KeyError` inside the binding loop.

All three are meant to be **no-ops on a well-formed rig**, and that is the half a gate has to hold: a fallback that
fires on a full-size model is a fault being papered over in silence, on a rig that used to build without it. So the
same run is asked of both classes, and the two answers are opposite.

Five questions, each able to say no:

1. the operator **finishes** on the chibi instead of raising (it did not, before the fix);
2. a rig really came out - bones generated, and mmd bones carrying the `COPY_TRANSFORMS` that make them follow the
   controls, which is the failure the `KeyError` produced: controls that exist and move on their own;
3. **at least one** of the three fixes fired on the chibi, and says which bones it touched - which one a given mini
   needs depends on where its metarig is wrong (1002 needs the retry, not the snap);
4. the operator finishes on a full-size model, and a rig comes out there too;
5. **none of the three fixes fired on the full-size model** - no snap, no retry, no fallback.

The lines are read from the run's own stdout: they are `print()` calls inside the operator, and the wording is what a
report of a rig going wrong arrives with, so the gate parses the shipped sentences rather than a private summary.

Exit 1 on any failure. `--selftest` feeds each judgement a case it has to reject, including log lines that look like
the fix lines and are not.

One run costs a full rigify generation per model - the chibi generated 723 bones when this was measured - so
`--big` is optional and the chibi alone is the quick answer.
"""
import contextlib
import io
import os
import re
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
# The questions above, as functions of what a run printed and left behind, so `--selftest` can feed each one a case it
# has to reject. The three sentences are the add-on's own, copied here: rewording one has to fail this gate.

SNAP_LINE = re.compile(r"\[uma_addon\] snapped (\d+) chain bone\(s\) onto their parent's tail: \[(.*)\]")
RETRY_LINE = re.compile(r"\[uma_addon\] rigify would not chain '([^']+)'.*dropped '([^']+)'")
FALLBACK_LINE = re.compile(r"\[uma_addon\] rigify made no ([^;]+); '([^']+)' hangs from '([^']+)'")

#: The three fixes, by the name this gate reports them under.
FIXES = ("snap", "retry", "fallback")


def fixes_from(lines):
    """`{"snap": [...], "retry": [...], "fallback": [...]}` - what the three fix lines named, from a run's output.

    Every entry is the *thing* that moved: the snapped bone, or the bone rigify refused to chain, or the deform bone a
    child was hung from. Empty lists mean the fix never fired, which is the answer for a well-formed rig.
    """
    summary = {name: [] for name in FIXES}
    for line in lines or []:
        found = SNAP_LINE.search(line)
        if found:
            summary["snap"] += re.findall(r"'([^']+)'", found.group(2))
        found = RETRY_LINE.search(line)
        if found:
            summary["retry"].append("%s/%s" % (found.group(1), found.group(2)))
        found = FALLBACK_LINE.search(line)
        if found:
            summary["fallback"].append(found.group(3))
    return summary


def judge_finished(status, error, label):
    """Question 1 and part of 4: the operator returns FINISHED rather than raising."""
    if error:
        return False, "the operator raised: %s" % " ".join(str(error).split())[:300]
    if "FINISHED" not in (status or []):
        return False, "the operator returned %s" % (sorted(status or []) or "nothing",)
    return True, "FINISHED on a %s model" % label


def judge_rig(bones, bound, mmd_bones):
    """Question 2: a rig came out, and the mmd bones follow it.

    The count that matters is not the bone total but the constraints: the `KeyError` in the binding loop left a rig
    whose controls existed and moved nothing, so a gate that only counted bones would have called that a success.
    """
    if bones <= 0:
        return False, "no bones were generated"
    if bound <= 0:
        return False, "%d bone(s) generated and no mmd bone follows them" % bones
    return True, "%d bone(s) generated, %d of %d mmd bone(s) carry copy-transforms" % (bones, bound, mmd_bones)


def judge_fixes(summary, expected_loud, label):
    """Questions 3 and 5: a chibi needs at least one of the three fixes, and a full-size model needs none.

    **Not "all three" on a chibi.** Which of them a given mini needs depends on where its metarig is wrong, and 1002
    needs the retry and not the snap: the reported refusal names `spine.004`, and the snap moves nothing there because
    that bone's head already sits on its parent's tail. A chibi that generates with none of them firing is still a
    failure - it means the path the fix is on no longer runs - so the call is "at least one", loudly, and "none at
    all" in the other direction.
    """
    fired = [name for name in FIXES if summary.get(name)]
    if expected_loud:
        if not fired:
            return False, "none of the three fired on a chibi that cannot generate without them"
        return True, "; ".join("%s %s" % (name, summary[name][:8]) for name in fired)
    if fired:
        detail = "; ".join("%s %s" % (name, summary[name][:8]) for name in fired)
        return False, "a %s model took a fallback it does not need, and silently: %s" % (label, detail)
    return True, "snap, retry and fallback all silent on a %s model" % label


# ---------------------------------------------------------------- Blender side


def addon_module():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".Controller")


def import_model(path):
    """Import one model and hand back its armature, active and alone - what the operator's poll asks for."""
    P.blender_setup()
    try:
        import addon_utils
        addon_utils.enable("rigify", default_set=True, persistent=False)
    except Exception as error:                        # noqa: BLE001 - the operator enables it too, and says so
        print("  rigify could not be enabled up front (%s); the operator will try" % error)
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    armatures = [obj for obj in bpy.data.objects if obj.type == 'ARMATURE']
    if not armatures:
        return None
    armature = max(armatures, key=lambda obj: len(obj.data.bones))
    for obj in bpy.data.objects:
        obj.select_set(False)
    armature.select_set(True)
    bpy.context.view_layer.objects.active = armature
    return armature


def generated_rig(model_armature):
    """The armature the run generated: the one that is not the model's own, with the most bones."""
    others = [obj for obj in bpy.data.objects
              if obj.type == 'ARMATURE' and obj is not model_armature]
    return max(others, key=lambda obj: len(obj.data.bones)) if others else None


def bound_bones(model_armature):
    """How many of the model's own bones carry a `COPY_TRANSFORMS` - what makes them follow the controls."""
    return sum(1 for bone in model_armature.pose.bones
               if any(constraint.type == 'COPY_TRANSFORMS' for constraint in bone.constraints))


def run(path, label, expected_loud):
    """One full press, with its output captured. Returns what the judgements want, or None when there is no armature."""
    say("")
    say("== %s (%s)" % (os.path.basename(path), label))
    model_armature = import_model(path)
    if model_armature is None:
        check("%s imports an armature" % os.path.basename(path), False, "the import produced none")
        return None
    mmd_bones = len(model_armature.data.bones)
    say("   %d mmd bone(s) before the run" % mmd_bones)

    captured = io.StringIO()
    status, error = None, ""
    try:
        with contextlib.redirect_stdout(captured):
            status = bpy.ops.uma.mmr_rig()
    except RuntimeError as raised:
        error = str(raised)
    output = captured.getvalue().splitlines()
    for line in output:
        if "[uma_addon]" in line or "生成" in line:
            say("   | " + line.strip()[:200])

    ok, detail = judge_finished(status, error, label)
    check("%s finishes instead of raising" % os.path.basename(path), ok, detail)
    rig = generated_rig(model_armature)
    bones = len(rig.data.bones) if rig is not None else 0
    bound = bound_bones(model_armature)
    ok, detail = judge_rig(bones, bound, mmd_bones)
    check("%s comes out with a rig the mmd bones follow" % os.path.basename(path), ok, detail)
    summary = fixes_from(output)
    ok, detail = judge_fixes(summary, expected_loud, label)
    check("%s takes %s" % (os.path.basename(path),
                           "at least one of the three fixes a chibi needs" if expected_loud
                           else "no fallback at all"), ok, detail)
    return {"bones": bones, "bound": bound, "mmd": mmd_bones, "fixes": summary, "status": status}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    out = None
    if "--out" in argv:
        index = argv.index("--out")
        out = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    big = None
    if "--big" in argv:
        index = argv.index("--big")
        big = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    minis = P.models([value for value in argv if not value.startswith("--")])
    if not minis:
        say("no chibi given: name one .pmx, or the folder holding them")
        return 1
    bigs = P.models([big]) if big else []

    say("=" * 100)
    say("the controller operator on %d chibi(s)%s" % (len(minis), " and %d full-size model(s)" % len(bigs) if bigs else ""))
    module = addon_module()
    for name in FIXES:
        check("the add-on still carries the %r helper" % name,
              hasattr(module, {"snap": "snap_chain_bones", "retry": "generate_rigify",
                              "fallback": "deform_parent_bone"}[name]),
              "")
    for path in minis:
        run(path, "chibi", expected_loud=True)
    for path in bigs:
        run(path, "full-size", expected_loud=False)

    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
    else:
        say("RESULT: PASS - %d check(s), 0 failure(s)" % total)
    # Written after the verdict is said, so a saved run carries the answer it reached rather than only its checks.
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(STATE["lines"]) + "\n")
        say("the run is in %s" % out)
    return 1 if STATE["failures"] else 0


# ------------------------------------------------------------------- selftest


def selftest():
    """Each judgement, given a case it has to reject. No Blender, no rig."""
    say("=" * 100)
    say("selftest: the judgements on captured output")

    chibi_lines = [
        "[uma_addon] snapped 1 chain bone(s) onto their parent's tail: ['spine.004']",
        "[uma_addon] rigify would not chain 'spine.004' (RIGIFY ERROR: Bone 'spine.004': Cannot connect chain - bone "
        "position is disjoint); dropped 'spine.004' from that chain and generating again",
        "[uma_addon] rigify made no 'DEF-spine.003'; 'DEF-上半身3' hangs from 'DEF-spine.002' instead",
    ]
    quiet_lines = [
        "当前活动骨骼名称: 1001_00_arm",
        "生成成功, 匹配骨骼数: 31",
    ]
    summary = fixes_from(chibi_lines)
    ok, _ = judge_fixes(summary, True, "chibi")
    check("a chibi's three lines are all read as fired", ok, str({k: len(v) for k, v in summary.items()}))
    check("the snapped bone is named", summary["snap"] == ["spine.004"], str(summary["snap"]))
    check("the refused chain and the dropped bone are both named",
          summary["retry"] == ["spine.004/spine.004"], str(summary["retry"]))
    check("the deform bone the child hangs from is named",
          summary["fallback"] == ["DEF-spine.002"], str(summary["fallback"]))

    ok, _ = judge_fixes(fixes_from(quiet_lines), False, "full-size")
    check("a run with none of the three lines passes the quiet case", ok)
    ok, _ = judge_fixes(fixes_from(quiet_lines), True, "chibi")
    check("the same run fails the chibi case", not ok)

    ok, _ = judge_fixes(fixes_from(chibi_lines), False, "full-size")
    check("a full-size model that took all three fails the quiet case", not ok)
    ok, _ = judge_fixes(fixes_from([chibi_lines[1]]), False, "full-size")
    check("a full-size model that took only the retry fails too", not ok)
    ok, _ = judge_fixes(fixes_from([chibi_lines[1]]), True, "chibi")
    check("a chibi that needed only the retry passes - 1002's own case", ok)
    ok, _ = judge_fixes(fixes_from([chibi_lines[0]]), True, "chibi")
    check("a chibi that needed only the snap passes too", ok)

    looks_like = ["[uma_addon] the rig options that ship with this add-on are not on this object",
                  "snapped 4 chain bones onto their parent's tail",                      # no tag, not our line
                  "[uma_addon] rigify made no deform bones for the skirt"]
    ok, _ = judge_fixes(fixes_from(looks_like), False, "full-size")
    check("lines that only look like the fix lines are not counted", ok, str(fixes_from(looks_like)))

    ok, _ = judge_finished({"FINISHED"}, "", "chibi")
    check("a finished run passes", ok)
    ok, _ = judge_finished({"CANCELLED"}, "", "chibi")
    check("a cancelled run fails", not ok)
    ok, _ = judge_finished(None, "RuntimeError: RIGIFY ERROR: Cannot connect chain", "chibi")
    check("a run that raised fails, and says what raised", not ok)

    ok, _ = judge_rig(723, 31, 150)
    check("bones and bound bones pass", ok)
    ok, _ = judge_rig(0, 31, 150)
    check("a run that generated no bones fails", not ok)
    ok, _ = judge_rig(723, 0, 150)
    check("a rig nothing follows fails - the KeyError's own symptom", not ok)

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
