"""Compare chibi outline renders against one another, and write a picture of where they differ.

    python Tools/compare_outline_routes.py --reference <nodes.png> --against <solid_one.png> [<solid_abc.png> ...]
        [--out <dir>] [--selftest]

`Tools/render_chibi_outline.py` produces the same view under different shell mechanisms; this says how far apart they
are. Two numbers per pair: the pixels that differ above `THRESHOLD`, and their bounding box - a broken line along a
silhouette and a whole model shifted look the same as a count and nothing alike as a box.

The diff picture is written with the reference in grey and the disagreement in red, so a reader can see *which* edge
moved rather than only that something did. `--selftest` builds synthetic pictures whose answer is known, including one
where the difference is a single thin line, which is the case that matters.
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

#: A pixel counts as differing above this, in 0-1 RGB units. The bar the other render comparisons in this repository use.
THRESHOLD = 0.05


def load(path):
    """An RGB float image over white: the renders are opaque, but a saved alpha must not decide the numbers."""
    image = Image.open(path).convert("RGBA")
    data = np.asarray(image, dtype=np.float32) / 255.0
    alpha = data[:, :, 3:4]
    return data[:, :, :3] * alpha + (1.0 - alpha)


def differing(reference, other):
    """`(count, fraction, box)` of pixels whose largest channel gap exceeds the threshold."""
    gap = np.abs(reference - other).max(axis=2)
    mask = gap > THRESHOLD
    count = int(mask.sum())
    fraction = count / float(mask.size) if mask.size else 0.0
    box = None
    if count:
        rows = np.where(mask.any(axis=1))[0]
        columns = np.where(mask.any(axis=0))[0]
        box = (int(columns[0]), int(rows[0]), int(columns[-1]), int(rows[-1]))
    return count, fraction, box, mask


def judge(count, fraction, size, limit):
    """The pair is called different when the disagreement is larger than a stray edge; `limit` is that bar."""
    if count <= 0:
        return True, "identical above the threshold"
    if fraction <= limit:
        return True, "%d pixel(s), %.3f%% of the frame - under the %.3f%% bar" % (count, fraction * 100.0, limit * 100.0)
    return False, "%d pixel(s), %.3f%% of the frame - over the %.3f%% bar" % (count, fraction * 100.0, limit * 100.0)


def overlay(reference, mask, path):
    """The reference in grey with every differing pixel in red."""
    base = np.clip(reference.mean(axis=2), 0.0, 1.0)
    picture = np.stack([base, base, base], axis=2)
    picture[mask] = (1.0, 0.05, 0.05)
    Image.fromarray((np.clip(picture, 0.0, 1.0) * 255.0).astype(np.uint8)).save(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", required=True)
    parser.add_argument("--against", nargs="+", required=True)
    parser.add_argument("--out", default=None)
    parser.add_argument("--limit", type=float, default=0.002,
                        help="fraction of the frame a pair may differ by and still be called the same")
    parser.add_argument("--selftest", action="store_true")
    arguments = parser.parse_args()
    if arguments.selftest:
        return selftest()

    reference = load(arguments.reference)
    stem = os.path.splitext(os.path.basename(arguments.reference))[0]
    failures = []
    print("reference %s  %dx%d" % (arguments.reference, reference.shape[1], reference.shape[0]))
    for path in arguments.against:
        other = load(path)
        if other.shape != reference.shape:
            print("  %s: %s against %s - not the same frame" % (path, other.shape, reference.shape))
            failures.append(path)
            continue
        count, fraction, box, mask = differing(reference, other)
        ok, detail = judge(count, fraction, reference.shape[:2], arguments.limit)
        print("  vs %-28s %s%s" % (os.path.basename(path), "same" if ok else "DIFFERENT", ": " + detail
                                   + ("  box %s" % (box,) if box else "")))
        if not ok:
            failures.append(path)
        if arguments.out:
            target = os.path.join(arguments.out, "diff_%s_vs_%s.png"
                                  % (stem, os.path.splitext(os.path.basename(path))[0]))
            overlay(reference, mask, target)
            print("     diff in %s" % target)
    print("")
    print("%d of %d pair(s) differ" % (len(failures), len(arguments.against)))
    return 0


# ------------------------------------------------------------------- selftest


def picture(kind):
    """Three synthetic frames whose answer is known by construction."""
    size = (200, 120)
    image = Image.new("RGB", size, (128, 128, 128))
    draw = ImageDraw.Draw(image)
    draw.rectangle([40, 20, 160, 100], fill=(200, 60, 50))
    if kind == "line":
        draw.line([(40, 20), (160, 20)], fill=(255, 255, 255), width=2)
    elif kind == "shifted":
        draw.rectangle([50, 20, 170, 100], fill=(200, 60, 50))
    elif kind == "blur":
        draw.rectangle([41, 21, 159, 99], fill=(190, 60, 50))
    return np.asarray(image, dtype=np.float32) / 255.0


def selftest():
    failures = 0

    def check(label, ok, detail=""):
        nonlocal failures
        print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
        if not ok:
            failures += 1

    print("selftest: the comparison on pictures whose answer is known")
    base = picture("base")
    count, fraction, box, _mask = differing(base, base)
    ok, detail = judge(count, fraction, base.shape[:2], 0.002)
    check("a frame against itself is identical", ok and count == 0, detail)

    # A 2-pixel white line along one edge: 121 x 2 = 242 pixels, which is 1.0% of a 200x120 frame.
    count, fraction, box, _mask = differing(base, picture("line"))
    ok, detail = judge(count, fraction, base.shape[:2], 0.002)
    check("a thin line across an edge is called a difference", not ok, detail)
    check("and its box is the line's own", box == (40, 20, 160, 21), str(box))

    count, fraction, _box, _mask = differing(base, picture("shifted"))
    ok, detail = judge(count, fraction, base.shape[:2], 0.002)
    check("a shifted model is called a difference", not ok, detail)

    # One RGB step on the whole rectangle: 121*81 pixels at 10/255 = 0.039, under the 0.05 bar.
    count, fraction, _box, _mask = differing(base, picture("blur"))
    ok, detail = judge(count, fraction, base.shape[:2], 0.002)
    check("a colour step under the threshold is not", ok, detail)

    print("")
    if failures:
        print("%d check(s) FAILED" % failures)
        return 1
    print("the comparison found the line, the shift and neither of the two it should ignore")
    return 0


if __name__ == "__main__":
    sys.exit(main())
