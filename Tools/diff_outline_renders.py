"""Compare two renders of the same export, camera and framing, pixel for pixel.

    python Tools/diff_outline_renders.py --a <dir> --tag-a v1 --b <dir> --tag-b v2 [--out <dir>] [--views full head veil]

Both sides come from `render_outline_group_ab.py`, so the only thing that differs between them is the
outline group the add-on wore - which makes an exact equality the interesting answer and any difference a
finding. The threshold is stated rather than implied: `--exact` (the default) is 1/255 per channel, which
catches a one-step colour change; `--threshold 0.05` is the loose reading
`compare_outline_renders.py` uses for a difference mask.

The control case matters as much as the comparison. Two pictures with **no shell in either** are also
identical, so a run that reports 0 differ-pixels proves nothing on its own - pass `--against` with a
render that has the outline switched off and this reports how many pixels that pair differs by, which is
what makes "the two groups agree" mean something.

Exit 0 when every requested pair is identical, 1 when one differs - so it can be run as a check - and 2
when a file is missing, because a missing picture is not a passing comparison.
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageChops

VIEWS = ("full", "head", "veil")


def parse_args():
    parser = argparse.ArgumentParser(prog="diff_outline_renders.py")
    parser.add_argument("--a", required=True, help="folder of the first configuration")
    parser.add_argument("--tag-a", required=True)
    parser.add_argument("--b", required=True)
    parser.add_argument("--tag-b", required=True)
    parser.add_argument("--out", default="", help="where to write the amplified diff images")
    parser.add_argument("--views", nargs="*", default=list(VIEWS))
    parser.add_argument("--threshold", type=float, default=None,
                        help="per-channel tolerance; default is exact (1/255)")
    parser.add_argument("--against", nargs="*", default=[], metavar="VIEW",
                        help="also compare the two configurations against a control render")
    parser.add_argument("--control", default="", help="folder holding the control, one per configuration")
    parser.add_argument("--control-tag", default="none")
    return parser.parse_args()


def load(path):
    """An image as float RGB, plus whether it carries any transparency at all."""
    image = Image.open(path).convert("RGBA")
    data = np.asarray(image, dtype=np.float32) / 255.0
    return data[:, :, :3], data[:, :, 3]


def compare(path_a, path_b, threshold):
    """Pixels that differ, the largest channel delta, and what fraction of the frame that is."""
    a, alpha_a = load(path_a)
    b, alpha_b = load(path_b)
    if a.shape != b.shape:
        return None
    delta = np.abs(a - b)
    worst = float(delta.max())
    masks = {}
    for name, limit in (("exact", 1.0 / 255.0), ("loose", 0.05)):
        masks[name] = int(np.count_nonzero(delta.max(axis=2) > limit))
    alpha_delta = int(np.count_nonzero(np.abs(alpha_a - alpha_b) > (threshold if threshold else 1.0 / 255.0)))
    total = a.shape[0] * a.shape[1]
    return {
        "total": total,
        "exact": masks["exact"],
        "loose": masks["loose"],
        "alpha": alpha_delta,
        "worst": worst,
        "delta": delta,
    }


def write_diff(delta, path):
    """The difference, amplified 16x and on its own, so a one-step shift is visible at a glance."""
    amplified = np.clip(delta * 16.0, 0.0, 1.0)
    Image.fromarray((amplified * 255).astype(np.uint8)).save(path)


def main():
    options = parse_args()
    threshold = options.threshold
    failures = []
    missing = []
    for view in options.views:
        path_a = os.path.join(options.a, "%s_%s.png" % (view, options.tag_a))
        path_b = os.path.join(options.b, "%s_%s.png" % (view, options.tag_b))
        if not (os.path.exists(path_a) and os.path.exists(path_b)):
            missing.append("%s (%s, %s)" % (view, path_a if not os.path.exists(path_a) else "",
                                            path_b if not os.path.exists(path_b) else ""))
            continue
        result = compare(path_a, path_b, threshold)
        if result is None:
            failures.append("%s: the two pictures are different sizes" % view)
            continue
        if options.out:
            os.makedirs(options.out, exist_ok=True)
            write_diff(result["delta"], os.path.join(options.out, "diff_%s.png" % view))
        verdict = "IDENTICAL" if result["exact"] == 0 else "DIFFERS"
        print("%-6s %-9s %d of %d px above 1/255, %d above 0.05, %d in alpha, worst channel delta %.5f"
              % (view, verdict, result["exact"], result["total"], result["loose"], result["alpha"],
                 result["worst"]))
        if result["exact"]:
            failures.append("%s: %d pixel(s) differ (worst %.5f)" % (view, result["exact"], result["worst"]))

    for view in options.against:
        if not options.control:
            failures.append("%s: --against was asked for without --control" % view)
            continue
        for folder, tag in ((options.a, options.tag_a), (options.b, options.tag_b)):
            path = os.path.join(folder, "%s_%s.png" % (view, tag))
            control = os.path.join(options.control, "%s_%s.png" % (view, options.control_tag))
            if not (os.path.exists(path) and os.path.exists(control)):
                missing.append("%s control for %r" % (view, tag))
                continue
            result = compare(path, control, threshold)
            print("CONTROL %-6s %-9s %d of %d px against %r, worst channel delta %.5f"
                  % (view, tag, result["exact"], result["total"], options.control_tag, result["worst"]))
            if result["exact"] == 0:
                failures.append("%s %r is identical to the outline-off control, so the shell is not in "
                                "the picture and the comparison proves nothing" % (view, tag))

    if missing:
        for item in missing:
            print("MISSING %s" % item.strip())
        return 2
    if failures:
        for item in failures:
            print("FAIL %s" % item)
        return 1
    print("RESULT: IDENTICAL - every requested pair matches to 1/255, and each differs from the control")
    return 0


if __name__ == "__main__":
    sys.exit(main())
