"""Where does `Thickness` put our outline width, relative to the game's? A sweep, measured the same way.

    python Tools/sweep_outline_thickness.py --game <dir> --sweep <dir with blender_t* subdirs> --reference <dir>

`Tools/compare_outline_renders.py` answers "how close are the two pictures at this thickness". This answers the
question behind it - *which thickness agrees with the game* - by reading every `blender_t<thickness>/` directory the
renderer wrote, measuring the same isolated-outline coverage the comparison uses, and printing the ratio to the
engine's own outline for each view. The engine's numbers are the reference and are measured once, from its own pair
of renders.

Coverage is linear in thickness for a line this thin, so the ratio is also the factor to move `Thickness` by; the
sweep exists to check that rather than assume it, and the table shows whether one value satisfies every view (it
will not, quite: a world-space offset's apparent width depends on the surface's angle to the viewer, and the game's
is screen-constant).
"""
import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare_outline_renders as compare  # noqa: E402 - the same estimators, deliberately


def coverage(directory, view, mode="exported"):
    none_path = os.path.join(directory, "%s_none.png" % view)
    mode_path = os.path.join(directory, "%s_%s.png" % (view, mode))
    if not (os.path.exists(none_path) and os.path.exists(mode_path)):
        return None
    mask = compare.difference(compare.load(mode_path), compare.load(none_path)) > compare.THRESHOLD
    return compare.describe(mask)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True)
    parser.add_argument("--sweep", required=True)
    parser.add_argument("--views", default="front,threequarter,side,upper")
    parser.add_argument("--json", default="")
    arguments = parser.parse_args()
    views = [name.strip() for name in arguments.views.split(",") if name.strip()]

    engine = {}
    for view in views:
        game = os.path.join(arguments.game, "%s_game.png" % view)
        off = os.path.join(arguments.game, "%s_game_nooutline.png" % view)
        if os.path.exists(game) and os.path.exists(off):
            mask = compare.difference(compare.load(game), compare.load(off)) > compare.THRESHOLD
            engine[view] = compare.describe(mask)

    table = {}
    for directory in sorted(glob.glob(os.path.join(arguments.sweep, "blender_t*"))):
        match = re.search(r"blender_t([0-9.]+)$", directory)
        if not match:
            continue
        thickness = float(match.group(1))
        row = {}
        for view in views:
            blender = coverage(directory, view)
            if blender is None or view not in engine:
                continue
            row[view] = {
                "thickness": thickness,
                "blender_pixels": blender["pixels"],
                "blender_share": blender["share_of_frame"],
                "engine_share": engine[view]["share_of_frame"],
                "ratio": (blender["share_of_frame"] / engine[view]["share_of_frame"]
                          if engine[view]["share_of_frame"] else float("nan")),
            }
        if row:
            table["%.3f" % thickness] = row

    print("engine outline, share of frame: %s"
          % ", ".join("%s %.4f" % (view, engine[view]["share_of_frame"]) for view in views if view in engine))
    print("")
    header = "%-10s" % "thickness" + "".join("%-22s" % view for view in views)
    print(header)
    for thickness in sorted(table):
        line = "%-10s" % thickness
        for view in views:
            entry = table[thickness].get(view)
            if not entry:
                line += "%-22s" % "-"
            else:
                line += "%-22s" % ("%.3f (ratio %.2f)" % (entry["blender_share"], entry["ratio"]))
        print(line)

    # the thickness each view would want on its own, from a straight line through the sweep
    print("")
    for view in views:
        points = [(table[thickness][view]["thickness"], table[thickness][view]["ratio"])
                  for thickness in table if view in table[thickness]]
        if len(points) < 2:
            continue
        points.sort()
        # ratio = k * thickness, through the origin: k from the least-squares slope
        numerator = sum(t * r for t, r in points)
        denominator = sum(t * t for t, _ in points) or 1.0
        slope = numerator / denominator
        want = 1.0 / slope if slope else float("nan")
        print("%-14s would match at Thickness ~ %.3f (ratio/thickness = %.2f)"
              % (view, want, slope))
    if arguments.json:
        with open(arguments.json, "w", encoding="utf-8") as handle:
            json.dump({"engine": engine, "sweep": table}, handle, indent=2)
        print("WROTE %s" % arguments.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
