"""Write the engine's outline pass from the two draws it already takes: the line as black on white.

    python Tools/compose_outline_pass.py --beauty <on.png> --noline <off.png> --out <pass.png> [--threshold 8]

The Blender side gets this image straight from the file's compositor: an `outline` AOV drives a mix between white and
black, so the renderer itself says where the line is. The viewer has no such buffer - its outline is a second pass in
the same shader, not an output anyone can read - so the same picture has to be *reconstructed*: the character is drawn
twice, once with the game's `_GlobalOutlineWidth` at its own value and once with it at zero, and everything that
changed between those two frames is the Outline pass and nothing else. That is the same estimator the protocol has
always used for this side, written out as an image instead of left as a numpy mask inside the comparison.

It is not the same instrument as an AOV, and the difference is worth stating where it will be read: an AOV reports the
line the shader drew, while this reports the pixels whose colour the line changed. A line drawn over a dark part of the
character moves those pixels less than one drawn over a bright part, so a threshold that is too high eats ink on dark
fur; the default is deliberately low (8 of 255) and the count of pixels above it is printed, so a run says what it
judged rather than leaving it to the reader.
"""
import argparse
import os

import numpy as np
from PIL import Image


def load_rgb(path):
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--beauty", required=True, help="the frame drawn with the outline pass on")
    parser.add_argument("--noline", required=True, help="the same frame with the outline width zeroed")
    parser.add_argument("--out", required=True, help="where to write the line image, black on white")
    parser.add_argument("--threshold", type=int, default=8, help="0-255; how much a channel must move to count as ink")
    arguments = parser.parse_args()

    beauty, noline = load_rgb(arguments.beauty), load_rgb(arguments.noline)
    if beauty.shape != noline.shape:
        print("STOP the two frames are different sizes: %s against %s" % (beauty.shape, noline.shape))
        return 2
    difference = np.abs(beauty - noline).max(axis=2)
    # Greyscale ink rather than a binary mask, because the other side of this comparison is an antialiased AOV: a
    # binary pass would compare a hard edge against a soft one and the thresholds would decide the answer. Here the
    # ink is the *magnitude* of what the Outline pass changed, so a pixel the line barely touched stays pale - and a
    # threshold applied to either side afterwards means the same thing.
    ink = np.clip(255 - difference, 0, 255).astype(np.uint8)
    image = np.repeat(ink[:, :, None], 3, axis=2)
    Image.fromarray(image, "RGB").save(arguments.out)
    core = int((difference > 128).sum())
    fringe = int((difference > arguments.threshold).sum())
    print("OUTLINE %s: %d px of ink over %d (%.4f%% of the frame) at threshold %d, %d px of it solid; "
          "largest channel move %d"
          % (os.path.basename(arguments.out), fringe, ink.size, 100.0 * fringe / ink.size, arguments.threshold,
             core, int(difference.max())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
