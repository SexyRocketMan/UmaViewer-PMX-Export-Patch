#!/usr/bin/env python3
"""Check that a recording survives the UI being hidden, and that the folders it asks for are honoured.

"Record PNG Sequence stops working after using Hide UI" was reported without a reproduction, and it is real.
The recorder's coroutine ran on the `Screenshot` component, which lives at `Canvas/UI/Panels/Settings/.../Screenshot`
- and the **Hide UI** button toggles its own ancestor, `Canvas/UI`. A coroutine does not run while its
GameObject is inactive, so hiding the UI mid-recording killed the loop where it stood: `recording` stayed
true, the button stayed `interactable = false`, and every later press returned immediately.

Three things are checked here:

* **measured** - `UMA_HIDEUI_PROBE=1` starts two identical counters, one on the `Screenshot` component and one
  on `ViewerMain`, hides `Canvas/UI`, and reports the counts. The UI-tree host must not advance while the root
  host does. This is measured rather than assumed because the whole fix rests on it;
* **static** - both recorders start through `Host` (which resolves to `ViewerMain`) and restore their state in
  a `finally`, so a later edit that goes back to `StartCoroutine` on the component - or that drops the
  restoration - is caught;
* **the dialog** - the PNG sequence asks for a folder the way the VMD button asks for a file, through
  `StandaloneFileBrowser.OpenFolderPanel`, and remembers it in `Config.LastSequenceFolder`.

    python Tools/verify_hide_ui.py --scan          # one editor boot, then every check
    python Tools/verify_hide_ui.py --log Logs/headless_export_20261114_142047.log
    python Tools/verify_hide_ui.py --selftest      # no editor needed
"""

import argparse
import glob
import os
import re
import subprocess
import sys

SCREENSHOT = os.path.join("Assets", "Scripts", "Screenshot.cs")
CONFIG = os.path.join("Assets", "Scripts", "Config.cs")

START = re.compile(r"\[hideui-probe\]\s+start: ui root '([^']+)' active=(\w+)")
HID = re.compile(r"\[hideui-probe\]\s+hid '([^']+)' \(uiActive=(\w+)\)")
AFTER = re.compile(r"\[hideui-probe\]\s+after hiding: uiTreeHostTicks=(\d+)\s+viewerMainTicks=(\d+)")
RESTORED = re.compile(r"\[hideui-probe\]\s+restored '([^']+)' \(uiActive=(\w+)\)")


def probe_lines(text):
    """The four checkpoints of the Hide UI probe, as a dict of what was measured."""
    out = {}
    for match in START.finditer(text):
        out["start"] = {"root": match.group(1), "active": match.group(2)}
    for match in HID.finditer(text):
        out["hid"] = {"root": match.group(1), "active": match.group(2)}
    for match in AFTER.finditer(text):
        out["after"] = {"ui_tree": int(match.group(1)), "viewer_main": int(match.group(2))}
    for match in RESTORED.finditer(text):
        out["restored"] = {"root": match.group(1), "active": match.group(2)}
    return out


def check_measured(lines, failures):
    """The reason the fix exists: a coroutine under Canvas/UI does not run while that tree is off."""
    if not lines:
        failures.append("no [hideui-probe] line - the build predates the probe, or it never ran")
        return
    if "after" not in lines:
        failures.append("the probe never reported the tick counts")
        return
    if lines["after"]["viewer_main"] <= 0:
        failures.append("the counter on ViewerMain never ran, so this run proves nothing about either host")
    if lines["after"]["ui_tree"] != 0:
        failures.append(f"a coroutine on the UI tree kept running while the UI was hidden "
                        f"({lines['after']['ui_tree']} ticks) - the reason the recorder moved hosts no "
                        f"longer holds, so re-check where recorders run")
    if lines.get("hid", {}).get("active") != "False":
        failures.append("the probe did not actually hide the UI")
    if lines.get("restored", {}).get("active") != "True":
        failures.append("the probe did not put the UI back")


def check_recorder_source(source, failures):
    """Both recorders have to run on a host outside the UI, and have to restore their state no matter what."""
    if "Host.StartCoroutine(" not in source:
        failures.append(f"{SCREENSHOT}: no recorder starts through `Host` - a coroutine on this component "
                        f"stops the moment the UI is hidden")
    # a plain StartCoroutine on this component is the bug coming back
    bare = [line.strip() for line in source.splitlines()
            if "StartCoroutine(" in line and "Host.StartCoroutine(" not in line
            and "CaptureToGIFCustom" not in line and "///" not in line]
    if bare:
        failures.append(f"{SCREENSHOT}: {len(bare)} recorder(s) still start on this component: {bare[0]}")
    if source.count("finally") < 2:
        failures.append(f"{SCREENSHOT}: a recorder has no `finally` - a coroutine that dies leaves "
                        f"`recording` true and the button disabled")


def check_folder_dialog(source, failures):
    """The sequence asks where to put its frames, the way the VMD button asks where to put the motion."""
    if "OpenFolderPanel" not in source:
        failures.append(f"{SCREENSHOT}: the PNG sequence never asks for a folder")
    if "SequenceSaveFolder" not in source:
        failures.append(f"{SCREENSHOT}: the PNG sequence does not read the remembered folder")
    config = open(CONFIG, encoding="utf-8", errors="replace").read() if os.path.exists(CONFIG) else ""
    if "LastSequenceFolder" not in config:
        failures.append(f"{CONFIG}: no `LastSequenceFolder`, so the dialog would forget the choice")


def run_scan():
    wrapper = os.path.join("Tools", "headless_export.ps1")
    print("running the Hide UI probe - one editor boot...")
    env = dict(os.environ, UMA_HIDEUI_PROBE="1")
    completed = subprocess.run(
        ["pwsh", "-NoProfile", "-File", wrapper, "-Char", "1001", "-Costume", "00",
         "-Out", os.path.join("HeadlessExports", "hide_ui_gate.pmx")],
        capture_output=True, text=True, env=env)
    if completed.returncode != 0:
        print(completed.stdout[-3000:])
        raise SystemExit(f"RESULT: FAIL - the probe run exited {completed.returncode}")
    newest = sorted(glob.glob(os.path.join("Logs", "headless_export_*.log")))
    return open(newest[-1], encoding="utf-8", errors="replace").read(), newest[-1]


GOOD_PROBE = """
[hideui-probe] start: ui root 'UI' active=True, screenshot host 'Screenshot'
[hideui-probe] hid 'UI' (uiActive=False)
[hideui-probe] after hiding: uiTreeHostTicks=0 viewerMainTicks=3
[hideui-probe] restored 'UI' (uiActive=True), uiTreeHostTicks=0
"""

GOOD_SOURCE = "Host.StartCoroutine(RecordGif(x));\nfinally\nHost.StartCoroutine(RecordSequence(y));\nfinally\n"


def selftest():
    """Does each check fail when it should? Synthetic logs and source, no editor."""
    import tempfile

    cases = [
        ("a clean probe and source", GOOD_PROBE, GOOD_SOURCE, 0),
        ("the UI host kept running (the fix's premise is gone)", GOOD_PROBE.replace(
            "uiTreeHostTicks=0 viewerMainTicks=3", "uiTreeHostTicks=4 viewerMainTicks=3"), GOOD_SOURCE, 1),
        ("nothing ran at all, so nothing is proved", GOOD_PROBE.replace(
            "uiTreeHostTicks=0 viewerMainTicks=3", "uiTreeHostTicks=0 viewerMainTicks=0"), GOOD_SOURCE, 1),
        ("the UI was never hidden", GOOD_PROBE.replace("(uiActive=False)", "(uiActive=True)"), GOOD_SOURCE, 1),
        ("a recorder went back to StartCoroutine on the component",
         GOOD_PROBE, "StartCoroutine(RecordGif(x));\nfinally\nfinally\n", 1),
        ("a recorder lost its finally", GOOD_PROBE, "Host.StartCoroutine(RecordGif(x));\n", 1),
    ]

    ok = True
    for title, probe, source, expected in cases:
        failures = []
        check_measured(probe_lines(probe), failures)
        check_recorder_source(source, failures)
        verdict = 0 if not failures else 1
        good = verdict == expected
        ok = ok and good
        print(f"  {'ok  ' if good else 'FAIL'}  {title}: exit {verdict}, expected {expected}")
    print("RESULT: " + ("PASS - every check passes what it should and fails what it should"
                        if ok else "FAIL - a check does not agree with itself"))
    return 0 if ok else 1


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="check the checks can fail, no editor")
    parser.add_argument("--log", nargs="+", help="a probe log to read instead of running one")
    parser.add_argument("--scan", action="store_true", help="run the probe (one editor boot)")
    parser.add_argument("--source", default=SCREENSHOT, help="the recorder source to read")
    parser.add_argument("--config", default=CONFIG, help="the config source to read")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    if args.log:
        text = "\n".join(open(path, encoding="utf-8", errors="replace").read() for path in args.log)
        source_name = ", ".join(args.log)
    elif args.scan:
        text, source_name = run_scan()
    else:
        newest = sorted(glob.glob(os.path.join("Logs", "headless_export_*.log")))
        if not newest:
            parser.error("no log to read - pass --log <path> or --scan")
        text = open(newest[-1], encoding="utf-8", errors="replace").read()
        source_name = newest[-1] + " (newest in Logs/)"

    lines = probe_lines(text)
    print(f"read the probe from {source_name}")
    if "after" in lines:
        print(f"  while the UI was hidden: ui-tree host {lines['after']['ui_tree']} tick(s), "
              f"ViewerMain host {lines['after']['viewer_main']} tick(s)")

    failures = []
    check_measured(lines, failures)
    recorder = open(args.source, encoding="utf-8", errors="replace").read() if os.path.exists(args.source) else ""
    if not recorder:
        failures.append(f"{args.source} is missing")
    else:
        check_recorder_source(recorder, failures)
        check_folder_dialog(recorder, failures)

    if failures:
        print(f"\n{len(failures)} failure(s):")
        for failure in failures:
            print(f"  - {failure}")
        print("RESULT: FAIL - a recording would not survive the UI being hidden")
        return 1

    print("RESULT: PASS - the UI tree stops its coroutines and the recorders run on ViewerMain instead; "
          "both restore their state, and the sequence asks for its folder")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
