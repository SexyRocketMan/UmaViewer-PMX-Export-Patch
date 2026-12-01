#!/usr/bin/env python3
"""Check that a shared race outfit exports reproducibly, and says which bib it carries.

The shared outfits - Race Shorts (`0001_00_01`), Race Bloomers (`0001_00_02`), the tracksuits and the rest -
are not character bodies. Their textures are assigned by material index out of the shared `tex_bdy0*` pool, and
the race bib is picked there with `UnityEngine.Random.Range`: one of five colour variants, and one of seventeen
numbers. That is right for a viewer showing a costume (the game randomises the bib per race) and wrong for an
export, where two runs of the same command must not write different files.

What goes wrong without this:

  * **the export is different every run** - the bib colour lands on the material that draws most of the outfit,
    so the whole outfit changes colour between two identical commands;
  * **the bib's number is silently lost** - it is a map of its own (`_ZekkenNumberTex`), not the albedo, so
    nothing named it in the material comment and a consumer could not apply it;
  * **the outliers are unsayable** - "which bib did I get?" had no answer and no way to ask for a particular
    one.

`--bib-colour 0..3` and `--bib-number 1..17` pin both; -1 (the default) keeps the game's random pick.

    python Tools/verify_race_bib.py --scan          # three editor boots, see below
    python Tools/verify_race_bib.py --log LOG --pmx A.pmx B.pmx --bib 0:7
    python Tools/verify_race_bib.py --selftest      # no editor needed
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys

COUNT_STATE = re.compile(r"race bib pinned: colour (-?\d+) \(0-3, -1 random\), number (-?\d+) \(1-17, -1 random\)")
ZEKKEN = re.compile(r"zekken=(\S+)")
BIB_DIFF = re.compile(r"texture=Texture2D/(tex_bdy0001_00_zekken(\d)_\d+_diff\.png)")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def scan(log_text, pmx_paths, expected_colour, expected_number, failures):
    """The measurements: two runs agree, a pinned run says so, and the bib is named in the file."""
    pinned = COUNT_STATE.search(log_text)
    if expected_colour >= 0 or expected_number >= 0:
        if not pinned:
            failures.append("the run did not report a pinned bib, so the flag did not reach the loader")
        else:
            got_colour, got_number = int(pinned.group(1)), int(pinned.group(2))
            if expected_colour >= 0 and got_colour != expected_colour:
                failures.append(f"asked for bib colour {expected_colour}, the run reported {got_colour}")
            if expected_number >= 0 and got_number != expected_number:
                failures.append(f"asked for bib number {expected_number}, the run reported {got_number}")

    if len(pmx_paths) >= 2:
        first = sha256(pmx_paths[0])
        for other in pmx_paths[1:]:
            if sha256(other) != first:
                failures.append(f"{os.path.basename(pmx_paths[0])} and {os.path.basename(other)} differ - the "
                                f"same command must write the same file")
                break

    if pmx_paths and expected_number >= 0:
        comment = material_comments(pmx_paths[0])
        wanted = f"zekken=tex_bdy0001_00_num{expected_number:02d}"
        if wanted not in comment:
            failures.append(f"the material comment does not name the bib number ('{wanted[7:]}'): "
                            f"{'no zekken token at all' if 'zekken=' not in comment else 'a different one'}")
        bib = BIB_DIFF.search(comment)
        if not bib:
            failures.append("no bib diffuse in the exported materials")
        elif expected_colour >= 0 and int(bib.group(2)) != expected_colour:
            failures.append(f"the bib diffuse is variant {bib.group(2)}, not the {expected_colour} asked for")


def material_comments(path):
    """Every material comment in a pmx, as one string - the tokens are only readable there."""
    result = subprocess.run(["uv", "run", "Tools/pmx_inspect.py", "summary", path, "--materials"],
                            capture_output=True, text=True)
    return result.stdout


def run_export(out_path, colour=None, number=None):
    wrapper = os.path.join("Tools", "headless_export.ps1")
    print(f"exporting {os.path.basename(out_path)}"
          + (f" with bib {colour}:{number}" if colour is not None else " with the game's random bib"))
    arguments = ["pwsh", "-NoProfile", "-File", wrapper, "-Char", "1001", "-Costume", "0001_00_01",
                 "-Out", out_path]
    if colour is not None:
        arguments += ["-BibColour", str(colour)]
    if number is not None:
        arguments += ["-BibNumber", str(number)]
    completed = subprocess.run(arguments, capture_output=True, text=True)
    if completed.returncode != 0:
        print(completed.stdout[-3000:])
        raise SystemExit(f"RESULT: FAIL - the export exited {completed.returncode}")
    logs = sorted(f for f in os.listdir("Logs") if f.startswith("headless_export_"))
    with open(os.path.join("Logs", logs[-1]), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def scan_all(workdir):
    os.makedirs(workdir, exist_ok=True)
    first = os.path.join(workdir, "bib_a.pmx")
    second = os.path.join(workdir, "bib_b.pmx")
    log = run_export(first, 0, 7)
    run_export(second, 0, 7)
    return log, [first, second]


FIXTURE = """
[UmaHeadlessExport] race bib pinned: colour 0 (0-3, -1 random), number 7 (1-17, -1 random)
"""

GOOD_COMMENTS = """
   [ 2] 'mtl_bdy0001_00_2'
        texture=Texture2D/tex_bdy0001_00_zekken0_2_diff.png sphere=None (mode 0) toon=None
        comment=uma1 toon_step=0.4 zekken=tex_bdy0001_00_num07 wet=x
"""


def selftest():
    """Each check must fail on the input it is written to catch."""
    import tempfile

    def check(log, comments, identical, colour=0, number=7):
        failures = []
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for index, payload in enumerate((identical or ("a", "b"))):
                path = os.path.join(folder, f"p{index}.pmx")
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                paths.append(path)
            original = globals()["material_comments"]
            globals()["material_comments"] = lambda _path: comments
            try:
                scan(log, paths, colour, number, failures)
            finally:
                globals()["material_comments"] = original
        return failures

    cases = [
        ("a pinned, reproducible export", FIXTURE, GOOD_COMMENTS, ("same", "same"), 0),
        ("two runs differ", FIXTURE, GOOD_COMMENTS, ("one", "two"), 1),
        ("the flag never reached the loader", "", GOOD_COMMENTS, ("same", "same"), 1),
        ("the comment does not name the bib number", FIXTURE, GOOD_COMMENTS.replace(
            "zekken=tex_bdy0001_00_num07", "zekken=tex_bdy0001_00_num09"), ("same", "same"), 1),
        ("the bib diffuse is the wrong variant", FIXTURE, GOOD_COMMENTS.replace(
            "zekken0_2_diff", "zekken1_2_diff"), ("same", "same"), 1),
    ]

    ok = True
    for title, log, comments, payloads, expected in cases:
        failures = check(log, comments, payloads)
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
    parser.add_argument("--scan", action="store_true", help="run the exports (three editor boots)")
    parser.add_argument("--log", help="a log from a pinned run")
    parser.add_argument("--pmx", nargs="+", help="the exported files, two or more to compare")
    parser.add_argument("--bib", default="0:7", help="the colour:number that was asked for")
    parser.add_argument("--workdir", default=os.path.join("HeadlessExports", "bib_gate"))
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    if args.scan:
        log, pmx_paths = scan_all(args.workdir)
        colour, number = (int(v) for v in args.bib.split(":"))
    elif args.log and args.pmx:
        log = open(args.log, encoding="utf-8", errors="replace").read()
        pmx_paths = args.pmx
        colour, number = (int(v) for v in args.bib.split(":"))
    else:
        parser.error("pass --scan, or --log with --pmx")

    print(f"comparing {len(pmx_paths)} export(s) of the same race outfit")
    for path in pmx_paths:
        print(f"  {os.path.basename(path)}: {sha256(path)[:16]}")

    failures = []
    scan(log, pmx_paths, colour, number, failures)
    if failures:
        print(f"\n{len(failures)} failure(s):")
        for failure in failures:
            print(f"  - {failure}")
        print("RESULT: FAIL - a race outfit does not export reproducibly")
        return 1

    print("RESULT: PASS - the same command writes the same race outfit, and the bib it carries is named in "
          "the file")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
