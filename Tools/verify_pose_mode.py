#!/usr/bin/env python3
"""Check pose mode's round trip: leaving it, coming back, and the keys that drive it.

Pose mode is a switch over the character's `Animator`, and both directions of it are silent when they go
wrong. Nothing throws, and a still frame cannot say whether the pose on screen came from the clip or from
the rig's bind pose. Three things have actually broken here:

  * **the gizmo outlived the mode** - nothing told it the mode had ended, so it kept its selection and kept
    drawing its axes and the object's highlight over a character whose handles were already unpickable;
  * **a re-entry froze a T-pose** - adding the pose IK writes the arms to the rig's bind pose, one frame
    after it goes on, so the *second* visit to pose mode froze that instead of the clip the user was
    looking at when they left;
  * **the mode keys did nothing** - they need a modifier, and the scene's modifier was the same key
    `ActionKey` uses in the editor, so `SetSpaceAndType` returned before reading a single key.

The first two are measured by `UMA_POSE_PROBE=1`, which makes the viewer drive pose mode itself (a batch
run has no mouse) and print what each step of the switch did to a pair of bones. The third is a
configuration fact and is read straight out of the scene.

    python Tools/verify_pose_mode.py --scan          # one editor boot, then every check
    python Tools/verify_pose_mode.py --log Logs/headless_export_20261114_132541.log
    python Tools/verify_pose_mode.py --selftest      # proves each check can fail, no editor needed
"""

import argparse
import glob
import os
import re
import subprocess
import sys

SCENE = os.path.join("Assets", "Scenes", "Version2.unity")

STEP = re.compile(r"\[pose-step\]\s+(.+?):\s+Arm_L=(\S+)\s+Arm_R=(\S+)\s+animator=(on|off)")
PROBE = re.compile(r"\[pose-probe\]\s+(.+?):\s+poseMode=(\w+)\s+animator=(\w+)\s+clip=(\S+).*?"
                   r"Arm_L=(\S+)\s+Arm_R=(\S+)")
GIZMO = re.compile(r"\[gizmo-probe\]\s+poseMode=(\w+)\s+target=(\S+)")

# KeyCode values, from UnityEngine.CoreModule: LeftShift 304, LeftControl 306, LeftAlt 308. The gizmo's
# mode keys are `changeModeHotkey` + W/E/R/Y, and `ActionKey` is LeftShift in the editor and forced to
# LeftControl in a player (`TransformGizmo.Awake`), so the modifier may be neither of those two.
KEY_LEFT_SHIFT = 304
KEY_LEFT_CONTROL = 306
KEY_LEFT_ALT = 308


def step_lines(text):
    """Every `[pose-step]` line, in order: one per thing entering or leaving pose mode does.

    `phase` is which direction of the switch the step belongs to. Steps are only ever compared inside one
    phase: between leaving pose mode and entering it again the clip is playing, so the arms are *meant* to
    have moved by the time the next `enable:` step prints.
    """
    out = []
    for m in STEP.finditer(text):
        what = m.group(1).strip()
        out.append({"what": what, "phase": what.split(":")[0].strip(), "arm_l": m.group(2),
                    "arm_r": m.group(3), "animator": m.group(4)})
    return out


def probe_lines(text):
    """The named checkpoints of the round trip, with the pose on each."""
    out = []
    for m in PROBE.finditer(text):
        time_match = re.search(r"t=([0-9.]+)", m.group(0))
        look = re.search(r"lookAt=(\w+)", m.group(0))
        physics = re.search(r"physics=(\w+)", m.group(0))
        out.append({"what": m.group(1).strip(), "posing": m.group(2), "animator": m.group(3),
                    "clip": m.group(4), "arm_l": m.group(5), "arm_r": m.group(6),
                    "time": time_match.group(1) if time_match else "",
                    "look_at": look.group(1) if look else "",
                    "physics": physics.group(1) if physics else ""})
    return out


def check_settings_restored(probes, failures):
    """Pose mode borrows "look at camera" and the dynamic bones; it has to hand them back as it found them.

    This is the reported "after going out of pose mode the character looks at the camera though it is
    disabled": the switch used to *enable* both on the way out instead of restoring what the user had, and
    the viewer's own default for the look-at row is off, so every session saw it.
    """
    by_what = {p["what"]: p for p in probes}
    before = by_what.get("animating")
    after = by_what.get("well after leaving pose mode (the clip should have moved on)")
    if before is None or after is None:
        failures.append("the probe did not report the model settings on both sides of pose mode")
        return
    for name in ("look_at", "physics"):
        if not before[name] or not after[name]:
            failures.append(f"the probe did not report '{name}', so nothing here says it was restored")
        elif before[name] != after[name]:
            failures.append(f"{name} was {before[name]} before pose mode and {after[name]} after it - "
                            f"the switch is turning it on rather than putting it back")


def gizmo_lines(text):
    return [{"posing": m.group(1), "target": m.group(2)} for m in GIZMO.finditer(text)]


def scene_gizmo_keys(path):
    """The gizmo's serialized key settings, read from the scene the viewer ships.

    The scene is the truth, not the C# defaults: a field written into the scene stops tracking the code,
    which is how the mode key came to sit on LeftShift while the code and the docs both said LeftAlt.
    """
    if not os.path.exists(path):
        return None
    text = open(path, encoding="utf-8", errors="replace").read()
    start = text.find("changeModeHotkey:")
    if start < 0:
        return None
    block = text[start:start + 400]
    keys = {}
    for name in ("changeModeHotkey", "SetMoveType", "SetRotateType", "SetScaleType", "SetAllTransformType",
                 "ActionKey"):
        match = re.search(rf"{name}:\s*(\d+)", block)
        if match:
            keys[name] = int(match.group(1))
    return keys


def run_scan():
    wrapper = os.path.join("Tools", "headless_export.ps1")
    print("running the pose probe - one editor boot...")
    env = dict(os.environ, UMA_POSE_PROBE="1")
    completed = subprocess.run(
        ["pwsh", "-NoProfile", "-File", wrapper, "-Char", "1001", "-Costume", "00",
         "-Motion", "anm_rac_type01_run02_stride", "-Out", os.path.join("HeadlessExports", "pose_gate.pmx")],
        capture_output=True, text=True, env=env)
    if completed.returncode != 0:
        print(completed.stdout[-4000:])
        print(completed.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f"RESULT: FAIL - the probe run exited {completed.returncode}")
    newest = sorted(glob.glob(os.path.join("Logs", "headless_export_*.log")))
    text = open(newest[-1], encoding="utf-8", errors="replace").read()
    return text, newest[-1]


def check_parsed(text, steps, probes, gizmo, failures):
    """Every probe line has to parse, or a check that reads them proves nothing by finding nothing.

    A `[pose-step]` label carries a second colon, so a pattern that takes the whole prefix as one field
    matches nothing and the run passes on a log full of breaks. Counting each tag against what parsed is
    what makes the absence of a failure mean something.
    """
    for tag, parsed in (("[pose-step]", steps), ("[pose-probe]", probes), ("[gizmo-probe]", gizmo)):
        found = text.count(tag)
        if found != len(parsed):
            failures.append(f"{found} {tag} line(s) in the log, {len(parsed)} parsed - the probe's format "
                            f"changed under this gate")


def check_resumes(probes, failures):
    """The restore holds the clip for a few frames; it has to let go, or the character is frozen in place."""
    by_what = {p["what"]: p for p in probes}
    settled = by_what.get("settled after leaving pose mode")
    later = by_what.get("well after leaving pose mode (the clip should have moved on)")
    if settled is None or later is None:
        failures.append("the probe did not report the clip after leaving pose mode, so nothing here says "
                        "the animation resumed")
        return
    if settled.get("time") == later.get("time") and settled["arm_l"] == later["arm_l"] \
            and settled["arm_r"] == later["arm_r"]:
        failures.append(f"the clip is still on frame {settled.get('time')} well after leaving pose mode - "
                        f"the restore never released it")


def check_enter(probes, failures):
    """Entering pose mode must not move a bone: the frozen pose is the pose that was on screen.

    The `[pose-step]` lines are a diagnostic, not an assertion: they are printed *inside* the switch, and
    the writes this check is about land a frame or two later (they are why `PoseManager` holds the pose
    instead of restoring it once). The checkpoints are printed a couple of frames after each action, which
    is when a person would be looking at the result.
    """
    by_what = {p["what"]: p for p in probes}
    animating = by_what.get("animating")
    frozen = by_what.get("in pose mode (animator should be off, pose frozen)")
    if animating is None or frozen is None:
        failures.append("the probe did not report the pose on both sides of entering pose mode")
        return
    if frozen["arm_l"] != animating["arm_l"] or frozen["arm_r"] != animating["arm_r"]:
        failures.append(f"entering pose mode moved the character: "
                        f"{animating['arm_l']}/{animating['arm_r']} became "
                        f"{frozen['arm_l']}/{frozen['arm_r']}")


def check_steps(steps, failures):
    """Every `[pose-step]` line has to parse; the values in them are a diagnostic, not an assertion.

    They are printed inside the switch, and the writes under test land a frame or two after it - so a step
    line can legitimately show a pose that is corrected later in the same frame. What they are good for is
    saying *where* the switch happens to be when the pose is wrong, which is how the two faults behind the
    T-pose report were found. `check_enter` and `check_reentry` are the assertions.
    """
    for step in steps:
        if step["animator"] not in ("on", "off"):
            failures.append(f"unreadable animator state in '{step['what']}'")


def check_reentry(probes, failures):
    """Coming back into pose mode must freeze the pose that was on screen when it was left."""
    by_what = {p["what"]: p for p in probes}
    before = by_what.get("well after leaving pose mode (the clip should have moved on)")
    back = by_what.get("back in pose mode (the pose above is what it froze)")
    if before is not None and back is not None:
        if back["arm_l"] != before["arm_l"] or back["arm_r"] != before["arm_r"]:
            failures.append(f"re-entering pose mode moved the character: "
                            f"{before['arm_l']}/{before['arm_r']} became {back['arm_l']}/{back['arm_r']}")
    same_frame = by_what.get("left and re-entered in the same frame")
    reference = back if back is not None else before
    if reference is not None and same_frame is not None:
        if same_frame["arm_l"] != reference["arm_l"] or same_frame["arm_r"] != reference["arm_r"]:
            failures.append(f"leaving and re-entering in the same frame moved the character: "
                            f"{reference['arm_l']}/{reference['arm_r']} became "
                            f"{same_frame['arm_l']}/{same_frame['arm_r']}")


def check_animator(probes, failures):
    """The animator is the thing pose mode switches, and it has to end up on the right side of it."""
    for p in probes:
        want = "off" if p["posing"] == "True" else "on"
        if p["animator"] != want:
            failures.append(f"animator is {p['animator']} while poseMode={p['posing']} ({p['what']})")
        if not p["clip"] or p["clip"].startswith("NO CLIP"):
            failures.append(f"the animator carries no clip ({p['what']}) - the motion was lost")


def check_gizmo(lines, failures):
    """A gizmo selection that outlives pose mode is the axes drawn over an unpickable character."""
    if not any(line["posing"] == "on" and line["target"] != "none" for line in lines):
        failures.append("the probe never got a target into the gizmo, so nothing here proves it is dropped")
    for line in lines:
        if line["posing"] == "off" and line["target"] != "none":
            failures.append(f"the gizmo still targets '{line['target']}' with pose mode off")


def check_hotkeys(keys, failures):
    """The mode keys need a modifier that is not already `ActionKey`, in the editor or in a player."""
    if not keys:
        failures.append(f"no TransformGizmo key block in {SCENE}")
        return
    modifier = keys.get("changeModeHotkey")
    if modifier is None:
        failures.append("the scene sets no changeModeHotkey")
        return
    if modifier == KEY_LEFT_ALT:
        return
    conflict = []
    if modifier == keys.get("ActionKey"):
        conflict.append("the scene's own ActionKey")
    if modifier == KEY_LEFT_SHIFT:
        conflict.append("LeftShift, which ActionKey is in the editor")
    if modifier == KEY_LEFT_CONTROL:
        conflict.append("LeftControl, which ActionKey is forced to in a player")
    reason = (" - it is " + " and ".join(conflict)) if conflict else ""
    failures.append(f"the gizmo's mode modifier is {modifier}, not LeftAlt ({KEY_LEFT_ALT}){reason}")


FIXTURE = """
[gizmo-probe] poseMode=off target=none
[pose-probe] animating: poseMode=False animator=on clip=run state=1 t=0.000 lookAt=False physics=False Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0)
[pose-step] enable: start: Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0) animator=on
[pose-step] enable: pose IK created: Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0) animator=on
[pose-step] enable: animator off: Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0) animator=off
[gizmo-probe] poseMode=on target=Sp_Hi_Tail0_B_00
[pose-probe] in pose mode (animator should be off, pose frozen): poseMode=True animator=off clip=run state=1 t=0.000 lookAt=False physics=False Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0)
[pose-step] disable: start: Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0) animator=off
[pose-step] disable: animator on: Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0) animator=on
[pose-step] disable: animator pose restored: Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0) animator=on
[gizmo-probe] poseMode=off target=none
[pose-probe] left pose mode (animator should be back on): poseMode=False animator=on clip=run state=1 t=0.000 lookAt=False physics=False Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0)
[pose-probe] settled after leaving pose mode: poseMode=False animator=on clip=run state=1 t=0.000 lookAt=False physics=False Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0)
[pose-probe] well after leaving pose mode (the clip should have moved on): poseMode=False animator=on clip=run state=1 t=0.200 lookAt=False physics=False Arm_L=(302.0,181.0,201.0) Arm_R=(12.0,181.0,331.0)
[gizmo-probe] poseMode=on target=Sp_Hi_Tail0_B_00
[pose-probe] back in pose mode (the pose above is what it froze): poseMode=True animator=off clip=run state=1 t=0.200 lookAt=False physics=False Arm_L=(302.0,181.0,201.0) Arm_R=(12.0,181.0,331.0)
[gizmo-probe] poseMode=off target=none
[pose-probe] left and re-entered in the same frame: poseMode=True animator=off clip=run state=1 t=0.200 lookAt=False physics=False Arm_L=(302.0,181.0,201.0) Arm_R=(12.0,181.0,331.0)
"""

GOOD_KEYS = {"changeModeHotkey": 308, "SetMoveType": 119, "ActionKey": 304}


def selftest():
    """Does each check fail when it should? Synthetic logs, no editor."""
    cases = [
        ("a clean round trip", FIXTURE, GOOD_KEYS, 0),
        ("the gizmo keeps its target", FIXTURE.replace(
            "[gizmo-probe] poseMode=off target=none\n[pose-probe] left pose mode",
            "[gizmo-probe] poseMode=off target=Hip\n[pose-probe] left pose mode"), GOOD_KEYS, 1),
        ("a re-entry lands on the bind pose", FIXTURE.replace(
            "the pose above is what it froze): poseMode=True animator=off clip=run state=1 t=0.200 "
            "lookAt=False physics=False Arm_L=(302.0,181.0,201.0) Arm_R=(12.0,181.0,331.0)",
            "the pose above is what it froze): poseMode=True animator=off clip=run state=1 t=0.200 "
            "lookAt=False physics=False Arm_L=(355.9,179.5,270.0) Arm_R=(355.9,180.5,270.0)"), GOOD_KEYS, 1),
        ("the IK build moves the arms", FIXTURE.replace(
            "pose frozen): poseMode=True animator=off clip=run state=1 t=0.000 "
            "lookAt=False physics=False Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0)",
            "pose frozen): poseMode=True animator=off clip=run state=1 t=0.000 "
            "lookAt=False physics=False Arm_L=(355.9,179.5,270.0) Arm_R=(355.9,180.5,270.0)"), GOOD_KEYS, 1),
        ("the restore never lets the clip go", FIXTURE.replace(
            "the clip should have moved on): poseMode=False animator=on clip=run state=1 t=0.200 "
            "lookAt=False physics=False Arm_L=(302.0,181.0,201.0) Arm_R=(12.0,181.0,331.0)",
            "the clip should have moved on): poseMode=False animator=on clip=run state=1 t=0.000 "
            "lookAt=False physics=False Arm_L=(300.0,180.0,200.0) Arm_R=(10.0,180.0,330.0)"), GOOD_KEYS, 1),
        ("look at camera is switched on instead of restored", FIXTURE.replace(
            "the clip should have moved on): poseMode=False animator=on clip=run state=1 t=0.200 "
            "lookAt=False",
            "the clip should have moved on): poseMode=False animator=on clip=run state=1 t=0.200 "
            "lookAt=True"), GOOD_KEYS, 1),
        ("the animator is left off", FIXTURE.replace(
            "left pose mode (animator should be back on): poseMode=False animator=on",
            "left pose mode (animator should be back on): poseMode=False animator=off"), GOOD_KEYS, 1),
        ("the mode key sits on Shift", FIXTURE, {"changeModeHotkey": 304, "ActionKey": 304}, 1),
        ("nothing selected, so nothing proves the drop", FIXTURE.replace(
            "[gizmo-probe] poseMode=on target=Sp_Hi_Tail0_B_00", ""), GOOD_KEYS, 1),
        ("a probe line the gate cannot read", FIXTURE.replace(
            "[pose-step] enable: start:", "[pose-step] enable start ="), GOOD_KEYS, 1),
    ]

    ok = True
    for title, text, keys, expected in cases:
        failures = []
        steps, probes, gizmo = step_lines(text), probe_lines(text), gizmo_lines(text)
        check_parsed(text, steps, probes, gizmo, failures)
        check_steps(steps, failures)
        check_enter(probes, failures)
        check_reentry(probes, failures)
        check_animator(probes, failures)
        check_settings_restored(probes, failures)
        check_resumes(probes, failures)
        check_gizmo(gizmo, failures)
        check_hotkeys(keys, failures)
        verdict = 0 if not failures else 1
        good = verdict == expected
        ok = ok and good
        print(f"  {'ok  ' if good else 'FAIL'}  {title}: exit {verdict}, expected {expected}")
    print("RESULT: " + ("PASS - every check passes what it should and fails what it should"
                        if ok else "FAIL - a check does not agree with itself"))
    return 0 if ok else 1


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="check the checks can fail, with no editor")
    parser.add_argument("--log", nargs="+", help="a probe log to read instead of running one")
    parser.add_argument("--scan", action="store_true", help="run the probe (one editor boot)")
    parser.add_argument("--scene", default=SCENE, help="the scene whose gizmo keys are checked")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    if args.log:
        text = "\n".join(open(path, encoding="utf-8", errors="replace").read() for path in args.log)
        source = ", ".join(args.log)
    elif args.scan:
        text, source = run_scan()
    else:
        newest = sorted(glob.glob(os.path.join("Logs", "headless_export_*.log")))
        if not newest:
            parser.error("no log to read - pass --log <path> or --scan")
        text = open(newest[-1], encoding="utf-8", errors="replace").read()
        source = newest[-1] + " (newest in Logs/)"

    steps = step_lines(text)
    probes = probe_lines(text)
    gizmo = gizmo_lines(text)
    keys = scene_gizmo_keys(args.scene)

    print(f"read {len(steps)} switch step(s), {len(probes)} checkpoint(s) and {len(gizmo)} gizmo line(s) "
          f"from {source}")
    for probe in probes:
        print(f"  {probe['posing']:<5} animator={probe['animator']:<3} {probe['arm_l']:<22} "
              f"{probe['arm_r']:<22} {probe['what']}")
    if keys:
        print(f"scene: changeModeHotkey={keys.get('changeModeHotkey')} ActionKey={keys.get('ActionKey')}")

    failures = []
    check_parsed(text, steps, probes, gizmo, failures)
    if not steps or not probes:
        failures.append("no probe output in this log - the build predates the probe, or it never ran")
    if not gizmo:
        failures.append("no [gizmo-probe] line - the gizmo half of the probe did not run")

    check_steps(steps, failures)
    check_enter(probes, failures)
    check_reentry(probes, failures)
    check_animator(probes, failures)
    check_settings_restored(probes, failures)
    check_resumes(probes, failures)
    check_gizmo(gizmo, failures)
    check_hotkeys(keys, failures)

    if failures:
        print(f"\n{len(failures)} failure(s):")
        for failure in failures:
            print(f"  - {failure}")
        print("RESULT: FAIL - pose mode does not survive a round trip")
        return 1

    print(f"RESULT: PASS - the switch moves nothing, re-entry keeps the clip's pose, the gizmo drops its "
          f"target, and the mode keys sit on LeftAlt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
