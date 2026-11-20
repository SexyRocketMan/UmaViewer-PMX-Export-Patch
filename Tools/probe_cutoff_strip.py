"""Put three renders of the same ornament side by side, cropped to it - a strip a person can judge at a glance.

    python Tools/probe_cutoff_strip.py <out.png> <label:path:l,t,r,b> ...

Each argument is `label:path:left,top,right,bottom` in the source image's own pixels; the crops are scaled to a
common height, labelled, and written to `out.png`. It exists because the question "is the veil blocked" is answered by
looking, and because a full-frame render at 700 px puts the ornament under a hundred pixels wide.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HEIGHT = 560
FONT_SIZE = 30


def font():
    for candidate in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(candidate):
            return ImageFont.truetype(candidate, FONT_SIZE)
    return ImageFont.load_default()


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    out = sys.argv[1]
    panels = []
    for argument in sys.argv[2:]:
        # `label:path:l,t,r,b` - split from the right, because a Windows path has a colon of its own
        label, rest = argument.split(":", 1)
        path, box = rest.rsplit(":", 1)
        left, top, right, bottom = (int(value) for value in box.split(","))
        image = Image.open(path).convert("RGB").crop((left, top, right, bottom))
        width = int(round(image.width * HEIGHT / image.height))
        panels.append((label, image.resize((width, HEIGHT), Image.LANCZOS)))
    strip = Image.new("RGB", (sum(panel.width for _label, panel in panels), HEIGHT + FONT_SIZE + 10), (24, 24, 24))
    draw = ImageDraw.Draw(strip)
    x = 0
    for label, panel in panels:
        strip.paste(panel, (x, FONT_SIZE + 10))
        draw.text((x + 8, 6), label, fill=(255, 255, 255), font=font())
        x += panel.width
    strip.save(out)
    print("WROTE %s (%dx%d)" % (out, strip.width, strip.height))
    return 0


if __name__ == "__main__":
    sys.exit(main())
