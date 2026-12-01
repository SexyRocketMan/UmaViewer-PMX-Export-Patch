#!/usr/bin/env python3
"""Check that a loaded prop is actually grabbable in pose mode.

Pose mode moves things through one mechanism: the transform gizmo raycasts the `UIHandle` layer, requires a
`UIHandle` on whatever it hits, and then moves that handle's `Target` (`TransformGizmo.GetTarget`). A
character has carried those handles since pose mode shipped (`UmaContainerCharacter.SetupBoneHandles`); a
prop gets them from `UmaContainerProp.SetupPropHandles`.

Every way that can silently not work looks identical from the outside - the prop sits there, unresponsive:

  * no handle at all (the feature was never wired to `UmaViewerBuilder.LoadProp`);
  * a handle on the wrong layer, or with a `Target` the raycast never reaches - the gizmo's `selectionMask`
    is the `UIHandle` layer *and nothing else*, so a handle one layer off is invisible and unpickable;
  * handles built from the wrong bone list - the transform tree instead of the skins - which offers mesh
    nodes and locators as if they were joints.

The scan line the CLI already writes per prop carries the numbers, so this reads a `-umaScanProps` log and
asserts them. It runs against the real load path, because `-umaScanProps` loads props through
`UmaViewerBuilder.LoadProp`, the same call the prop panel makes.

    python Tools/verify_pose_props.py --log Logs/headless_export_20261113_232643.log
    python Tools/verify_pose_props.py --scan            # runs one, slower: one editor boot
    python Tools/verify_pose_props.py --scan --filter prop1003 --count 4
"""

import argparse
import glob
import os
import re
import subprocess
import sys

WRAPPER = os.path.join("Tools", "headless_export.ps1")

# One scan line:
#   [UmaHeadlessExport] [13/45] 3d/chara/prop/prop1003_00/pfb_chr_prop1003_00  renderers=1 ... textureSet=none
#     skinned 1 of 1 renderer(s), 9 bone ref(s), 9 distinct, animator 0, spring 0, dynamicbone 0,
#     handles 10 (root 1, bones 9), no hand bones | other 9: Root,Page0_0,...
SCAN = re.compile(r"\[UmaHeadlessExport\]\s+\[\d+/\d+\]\s+(\S+)\s+.*?"
                  r"(\d+)\s+distinct,\s+"
                  r"animator\s+(\d+),\s+spring\s+(\d+),\s+dynamicbone\s+(\d+),\s+"
                  r"(.*)$")

HANDLES = re.compile(r"handles\s+(\d+)\s+\(root\s+(\d+),\s+bones\s+(\d+)(?:,\s+(\d+)\s+OFF-LAYER)?\)")

# The families `UmaViewerUI.IsPropAsset` answers true for; a scene is everything else that loads the same way.
PROP_PREFIXES = ("pfb_chr_prop", "pfb_toon_prop", "pfb_rich_prop")
SCENE_PREFIXES = ("3d/env", "cutt/")


def is_prop(path):
    """The prop panel's question, spelled the same way: the family's prefab, not its clothes."""
    name = path.rsplit("/", 1)[-1]
    return "clothes" not in path and name.startswith(PROP_PREFIXES)


def is_scene(path):
    return path.startswith(SCENE_PREFIXES)


def scan_lines(text):
    """One dict per scanned asset that carries the rig summary."""
    for raw in text.splitlines():
        match = SCAN.search(raw)
        if not match:
            continue
        path, distinct, animator, spring, dynamic = match.group(1, 2, 3, 4, 5)
        tail = match.group(6)
        handles = HANDLES.search(tail)
        yield {
            "path": path,
            "distinct": int(distinct),
            "animator": int(animator),
            "spring": int(spring),
            "dynamic": int(dynamic),
            "handles": int(handles.group(1)) if handles else None,
            "roots": int(handles.group(2)) if handles else None,
            "bones": int(handles.group(3)) if handles else None,
            "off_layer": int(handles.group(4) or 0) if handles else 0,
        }


def run_scan(filt, count):
    """Boots the editor once and returns the log text. Nothing here calls Unity; the wrapper does."""
    print(f"running one scan ({count} assets matching '{filt}') - this takes an editor boot...")
    completed = subprocess.run(
        ["pwsh", "-NoProfile", "-File", WRAPPER, "-ScanProps", filt, "-ScanCount", str(count)],
        capture_output=True, text=True)
    if completed.returncode != 0:
        print(completed.stdout[-4000:])
        print(completed.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f"RESULT: FAIL - the scan exited {completed.returncode}")
    return completed.stdout


def _scan_line(path, distinct, handles, roots, bones, off_layer=0, animator=0):
    """One synthetic scan line, in the exact shape the CLI writes."""
    tail = (f"handles {handles} (root {roots}, bones {bones}"
            + (f", {off_layer} OFF-LAYER" if off_layer else "") + ")")
    return (f"[UmaHeadlessExport] [1/1] {path}  renderers=1 slots=1 textureSet=none  "
            f"skinned 1 of 1 renderer(s), {distinct} bone ref(s), {distinct} distinct, "
            f"animator {animator}, spring 0, dynamicbone 0, {tail}, no hand bones")


def selftest():
    """Does the gate actually fail? Four logs, four verdicts, no editor involved."""
    book = "3d/chara/prop/prop1003_00/pfb_chr_prop1003_00"
    rock = "3d/chara/prop/prop1001_00/pfb_chr_prop1001_00"
    scene = "3d/env/race/race0001/pfb_env_race0001"

    cases = [
        ("a prop with parts and a scene that has no handles",
         [_scan_line(book, 9, 10, 1, 9), _scan_line(rock, 1, 2, 1, 1), _scan_line(scene, 0, 0, 0, 0)],
         0),
        ("handles never created (a build without the feature)", [_scan_line(book, 9, 0, 0, 0)], 1),
        ("a handle one layer off - the gizmo cannot see it",
         [_scan_line(book, 9, 10, 1, 9, off_layer=10)], 1),
        ("a scene was given handles", [_scan_line(book, 9, 10, 1, 9),
                                       _scan_line(scene, 3, 4, 1, 3)], 1),
        ("one bone handle short of the skin", [_scan_line(book, 9, 9, 1, 8)], 1),
        ("no rigged prop, so the bone half proved nothing", [_scan_line(rock, 1, 2, 1, 1)], 1),
    ]

    ok = True
    for title, lines, expected in cases:
        text = "\n".join(lines)
        failures = []
        props = [r for r in scan_lines(text) if is_prop(r["path"])]
        scenes = [r for r in scan_lines(text) if is_scene(r["path"])]
        for row in props:
            if row["handles"] is None:
                failures.append("no handle inventory")
                continue
            if row["roots"] != 1:
                failures.append("root handles")
            if row["bones"] != row["distinct"]:
                failures.append("bones")
            if row["off_layer"]:
                failures.append("off layer")
        for row in scenes:
            if row["handles"]:
                failures.append("scene handled")
        if props and not [r for r in props if r["distinct"] > 1]:
            failures.append("nothing rigged")
        verdict = 0 if not failures else 1
        good = verdict == expected
        ok = ok and good
        print(f"  {'ok  ' if good else 'FAIL'}  {title}: exit {verdict}, expected {expected}")
    print("RESULT: " + ("PASS - the gate passes what it should and fails what it should"
                        if ok else "FAIL - the gate does not agree with itself"))
    return 0 if ok else 1


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="check the gate can fail, without an editor")
    parser.add_argument("--log", nargs="+", help="one or more -umaScanProps logs to read instead of running one")
    parser.add_argument("--scan", action="store_true", help="run a fresh scan (one editor boot)")
    parser.add_argument("--filter", default="prop10", help="what a fresh scan should match")
    parser.add_argument("--count", type=int, default=40, help="how many assets a fresh scan should load")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    if args.log:
        text = "\n".join(open(path, encoding="utf-8", errors="replace").read() for path in args.log)
        source = ", ".join(args.log)
    elif args.scan:
        text = run_scan(args.filter, args.count)
        source = f"a fresh scan of {args.count} asset(s) matching '{args.filter}'"
    else:
        newest = sorted(glob.glob(os.path.join("Logs", "headless_export_*.log")))
        if not newest:
            parser.error("no log to read - pass --log <path> or --scan")
        text = open(newest[-1], encoding="utf-8", errors="replace").read()
        source = newest[-1] + " (newest in Logs/)"

    rows = list(scan_lines(text))
    props = [r for r in rows if is_prop(r["path"])]
    scenes = [r for r in rows if is_scene(r["path"])]

    print(f"read {len(rows)} scanned asset(s) from {source}")
    print(f"  {len(props)} prop(s), {len(scenes)} scene(s)")

    failures = []

    if not rows:
        failures.append("no scanned assets in this log - nothing was measured")
    if not props:
        failures.append("no prop among the scanned assets, so the prop half of this gate proved nothing")

    # 1. Every prop has exactly one object handle, and one bone handle per bone its skins name.
    for row in props:
        if row["handles"] is None:
            failures.append(f"{row['path']}: no handle inventory in the log - the build predates the feature, "
                            f"or the scan line changed")
            continue
        if row["roots"] != 1:
            failures.append(f"{row['path']}: root handles {row['roots']}, expected exactly 1")
        if row["bones"] != row["distinct"]:
            failures.append(f"{row['path']}: {row['bones']} bone handle(s) for {row['distinct']} bone(s)")
        if row["handles"] != row["bones"] + row["roots"]:
            failures.append(f"{row['path']}: {row['handles']} handle(s) is not {row['roots']} root(s) "
                            f"+ {row['bones']} bone(s)")

    # 2. Every handle is on the layer the gizmo's selectionMask is.
    for row in props + scenes:
        if row["off_layer"]:
            failures.append(f"{row['path']}: {row['off_layer']} handle(s) off the UIHandle layer - "
                            f"the gizmo cannot see them")

    # 3. A scene stays un-grabbable, deliberately: selecting one would outline every renderer in it.
    for row in scenes:
        if row["handles"]:
            failures.append(f"{row['path']}: a scene got {row['handles']} handle(s); the feature is prop-only")

    # 4. The bone half has to be exercised, or "a prop's parts are posable" is a claim about nothing.
    rigged = [r for r in props if r["distinct"] > 1]
    if props and not rigged:
        failures.append("every scanned prop has a single bone, so nothing here proves a prop's own parts "
                        "get handles - scan a family with parts (a book, a prop with fragments)")

    print("\nper prop:")
    for row in props:
        print(f"  {row['handles'] if row['handles'] is not None else '?':>3} handle(s)"
              f"  root {row['roots']}  bones {row['bones']:>2}/{row['distinct']:<2}"
              f"  animator {row['animator']}  {row['path']}")

    if rigged:
        print(f"\n{len(rigged)} prop(s) have parts to pose "
              f"(up to {max(r['distinct'] for r in rigged)} bones)")
    if props:
        moving_rigs = [r for r in props if r["animator"] or r["spring"] or r["dynamic"]]
        if moving_rigs:
            print(f"\n{len(moving_rigs)} prop(s) carry something that writes their rig - a drag may not hold:")
            for row in moving_rigs:
                print(f"  animator {row['animator']}  spring {row['spring']}  dynamicbone {row['dynamic']}"
                      f"  {row['path']}")

    if failures:
        print(f"\n{len(failures)} failure(s):")
        for failure in failures:
            print(f"  - {failure}")
        print("RESULT: FAIL - a prop in pose mode would not behave")
        return 1

    print(f"RESULT: PASS - {len(props)} prop(s) carry one object handle and one handle per bone, all on the "
          f"UIHandle layer; {len(scenes)} scene(s) carry none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
