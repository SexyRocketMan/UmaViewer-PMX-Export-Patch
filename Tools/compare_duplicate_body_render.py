"""Measure what dropping a duplicated submesh does to the imported picture, and what the importer accounts for.

    python Tools/compare_duplicate_body_render.py --before <dir> --after <dir> [--stem <name>] [--out <dir>] [--selftest]

`Tools/probe_duplicate_body_render.py` renders each pmx twice: as mmd_tools imports it, and with every repeated
material's render method set to its earlier copy's. This reads those three pictures - before, before-equalised,
after - and answers the question the trim has to answer: *is the change the geometry, or the importer?*

Three comparisons, and the third is the one that decides:

| comparison | what it means |
|---|---|
| before vs after, as imported | the change a user sees when a model is re-exported |
| before vs before-equalised | how much of that is the importer giving two copies of one material different render methods |
| before-equalised vs after | what is left once that is taken out: one dithered surface drawn twice against drawn once |

A trim that deleted real geometry would show up in the third row as a silhouette difference; a trim that only stops a
surface being drawn twice cannot. `--selftest` builds synthetic pictures whose answer is known, so the maths and the
threshold can be shown to work - and to fail.
"""
import argparse
import glob
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

#: A pixel counts as differing above this, in 0-1 RGB units. The same bar `compare_outline_renders.py` uses.
THRESHOLD = 0.05


def load(path):
    """An RGB float image over white: the renders are opaque, but a saved alpha must not decide the numbers."""
    image = Image.open(path).convert("RGBA")
    data = np.asarray(image, dtype=np.float32) / 255.0
    alpha = data[:, :, 3:4]
    return data[:, :, :3] * alpha + (1.0 - alpha)


def difference(first, second):
    """`(differing pixels, fraction of the frame, max abs delta)` between two loaded images."""
    if first.shape != second.shape:
        raise SystemExit("the two pictures are different sizes: %s vs %s" % (first.shape, second.shape))
    delta = np.abs(first - second).max(axis=2)
    differing = int((delta > THRESHOLD).sum())
    return differing, differing / float(delta.size), float(delta.max())


def panel(image, label):
    """A loaded image as a labelled PIL panel."""
    picture = Image.fromarray((np.clip(image, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8))
    draw = ImageDraw.Draw(picture)
    draw.rectangle([0, 0, picture.width, 14], fill=(0, 0, 0))
    draw.text((4, 2), label, fill=(255, 255, 255))
    return picture


def montage(paths, labels, out):
    """The pictures side by side, each named - the thing a reader is entitled to trust over the numbers."""
    panels = [panel(load(path), label) for path, label in zip(paths, labels)]
    sheet = Image.new("RGB", (sum(item.width for item in panels), max(item.height for item in panels)),
                      (24, 24, 26))
    x = 0
    for item in panels:
        sheet.paste(item, (x, 0))
        x += item.width
    sheet.save(out)
    print("wrote %s" % out)


def find(directory, suffix):
    """The one file matching `<dir>/*<suffix>`, or None."""
    matches = sorted(glob.glob(os.path.join(directory, "*%s" % suffix)))
    return matches[0] if matches else None


def report(before, equalised, after):
    """The three comparisons, as `[(label, differing, fraction, max delta)]`, and the verdict line."""
    rows = []
    total, fraction, delta = difference(before, after)
    rows.append(("as imported: before vs after", total, fraction, delta))
    if equalised is not None:
        total, fraction, delta = difference(before, equalised)
        rows.append(("before vs before-equalised", total, fraction, delta))
        total, fraction, delta = difference(equalised, after)
        rows.append(("before-equalised vs after", total, fraction, delta))
    return rows


def selftest():
    """The detector on pictures whose answer is known: identical, a moved block, and a sub-threshold tint."""
    import tempfile
    failed = 0

    def judge(label, first, second, want_differing):
        got = difference(first, second)[0]
        ok = (got == 0) if want_differing == 0 else (got > 0)
        print("CHECK %-46s %s   %d differing pixel(s), wanted %s"
              % (label, "PASS" if ok else "FAIL", got,
                 "none" if want_differing == 0 else "some"))
        return 0 if ok else 1

    blank = np.full((64, 64, 3), 0.5, dtype=np.float32)
    moved = blank.copy()
    moved[16:32, 16:32] = 0.9
    moved[40:56, 40:56] = 0.9
    tinted = blank + 0.01          # below THRESHOLD, so it must not count
    failed += judge("two identical pictures differ nowhere", blank, blank.copy(), 0)
    failed += judge("a moved block differs", blank, moved, 1)
    failed += judge("a tint under the threshold is not a difference", blank, tinted, 0)

    with tempfile.TemporaryDirectory() as folder:
        saved = os.path.join(folder, "probe_as_imported.png")
        Image.fromarray((moved * 255).astype(np.uint8)).save(saved)
        got = load(saved)
        same = np.abs(got - moved).max() < 0.01
        print("CHECK %-46s %s   %s" % ("a saved picture reads back as the picture", "PASS" if same else "FAIL",
                                       "round trip within 1/255" if same else "round trip lost the values"))
        failed += 0 if same else 1

        before = os.path.join(folder, "x_before_as_imported.png")
        equalised = os.path.join(folder, "x_before_equalised.png")
        after = os.path.join(folder, "x_after_as_imported.png")
        for path, data in ((before, moved), (equalised, blank), (after, blank)):
            Image.fromarray((data * 255).astype(np.uint8)).save(path)
        rows = report(load(before), load(equalised), load(after))
        ok = len(rows) == 3 and rows[0][1] > 0 and rows[1][1] > 0 and rows[2][1] == 0
        print("CHECK %-46s %s   %s" % ("three rows, and the equalised pair agrees", "PASS" if ok else "FAIL",
                                       "; ".join("%s=%d" % (label, differing) for label, differing, _f, _d in rows)))
        failed += 0 if ok else 1
    print("")
    print("selftest: %d case(s) rejected" % failed if failed else "selftest: every case judged as it should be")
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--before", help="directory holding the pre-trim renders")
    parser.add_argument("--after", help="directory holding the post-trim renders")
    parser.add_argument("--stem", default=None, help="the model's file stem; inferred when only one is present")
    parser.add_argument("--out", default=None, help="where to write the montage; defaults to --after")
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args()
    if options.selftest:
        return selftest()
    if not options.before or not options.after:
        parser.error("--before and --after are both required")

    before = (os.path.join(options.before, "%s_as_imported.png" % options.stem) if options.stem
              else find(options.before, "_as_imported.png"))
    equalised = (os.path.join(options.before, "%s_equalised.png" % options.stem) if options.stem
                 else find(options.before, "_equalised.png"))
    after = (os.path.join(options.after, "%s_as_imported.png" % options.stem) if options.stem
             else find(options.after, "_as_imported.png"))
    for path in (before, after):
        if path is None or not os.path.isfile(path):
            raise SystemExit("no as-imported render found (looked in %s and %s)"
                             % (options.before, options.after))
    if equalised is not None and not os.path.isfile(equalised):
        equalised = None

    rows = report(load(before), load(equalised) if equalised else None, load(after))
    frame = load(before).shape[0] * load(before).shape[1]
    print("")
    print("frame %d pixels, a pixel differs above %.2f in any channel" % (frame, THRESHOLD))
    for label, differing, fraction, delta in rows:
        print("  %-34s %7d differing (%5.2f%%)  max abs delta %.4f"
              % (label, differing, 100.0 * fraction, delta))

    verdict = None
    if len(rows) == 3:
        headline = rows[0][2]
        promotion = rows[1][2]
        residual = rows[2][2]
        verdict = ("%.2f%% of the frame changes as imported: %.2f%% is the importer's own render method on the "
                   "second copy, leaving %.2f%% for the surface being drawn twice instead of once"
                   % (100.0 * headline, 100.0 * promotion, 100.0 * residual))
        print("")
        print("VERDICT %s" % verdict)
    else:
        print("")
        print("VERDICT %.2f%% of the frame changes as imported; render the before file with --equalise to split "
              "that between the importer and the draw" % (100.0 * rows[0][2]))

    out = options.out or options.after
    os.makedirs(out, exist_ok=True)
    paths = [before] + ([equalised] if equalised else []) + [after]
    labels = ["before, as imported"] + (["before, render methods equalised"] if equalised else []) + \
             ["after the trim"]
    montage(paths, labels, os.path.join(out, "compare_duplicate_body.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
