"""Measure and lay out the engine-vs-Blender outline comparison.

    python Tools/compare_outline_renders.py --game <dir> --blender <dir> --out <dir>

Both sides are captured so that the outline can be isolated *by subtraction*, the same way on each:

  * engine  - `<view>_game.png` minus `<view>_game_nooutline.png`, where the second render has the game's own
              `_GlobalOutlineWidth` set to 0 (`Tools/capture_outline_views.ps1`);
  * Blender - `<view>_<mode>.png` minus `<view>_none.png`, where `none` renders with the outline modifier off
              (`Tools/render_outline_views.py`), for both the shipped direction (`geometry`) and the exported set
              (`exported`).

That symmetry is the point: neither renderer gets to define what counts as "the outline", so the numbers are
comparable and a difference in the pictures is a difference in the line, not in the estimator.

Per view it writes `compare_<view>.png` - engine beauty, engine outline, Blender beauty, Blender geometry outline,
Blender exported outline - and prints a table of what each outline covers: pixels above a 0.05 difference, the
fraction of the frame, and the median run of consecutive outline pixels along rows and columns, which is a proxy for
how thick the line is where it is near vertical or near horizontal.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

THRESHOLD = 0.05
MODES = ("geometry", "exported")
#: What each mode *is*, in the words a reader needs to judge the comparison fairly. `geometry` is not a strawman: it
#: is the shipped group's own arithmetic with the switches the old add-on had, so the montage calls it the old system
#: rather than "the other mode".
MODE_LABELS = {
    "geometry": "Blender, geometry normals (old system)",
    "exported": "Blender, exported normals (current)",
    "none": "Blender, no shell",
}


def load(path):
    """An RGBA float image, composited over white - both renderers wrote transparent backgrounds."""
    image = Image.open(path).convert("RGBA")
    data = np.asarray(image, dtype=np.float32) / 255.0
    alpha = data[:, :, 3:4]
    rgb = data[:, :, :3] * alpha + (1.0 - alpha)
    return rgb


def difference(a, b):
    if a.shape != b.shape:
        raise SystemExit("images differ in size: %s against %s" % (a.shape, b.shape))
    return np.abs(a - b).max(axis=2)


def runs(mask_1d):
    """Lengths of the runs of True in a 1-D boolean array."""
    if not mask_1d.any():
        return np.zeros(0, dtype=np.int64)
    padded = np.concatenate(([False], mask_1d, [False]))
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    return edges[1::2] - edges[::2]


def load_alpha(path):
    """The drawn-model mask, from the render's own alpha (both sides render onto nothing)."""
    return np.asarray(Image.open(path).convert("RGBA"), dtype=np.float32)[:, :, 3] > 0.5


def boundary(mask):
    """How long the silhouette's edge is, in pixels: the mask minus its erosion, counted.

    Without a distance transform (no scipy here) this is the cheapest honest width estimate available: an outline
    that traces a silhouette of perimeter `p` and covers `n` pixels is `n / p` pixels thick on average, whatever the
    frame size or the pose. It is a mean - a line that is 3 px one place and 1 px another averages to 2 - which is
    exactly what "does our line look as thick as theirs" is asking.
    """
    if not mask.any():
        return 0
    padded = np.zeros((mask.shape[0] + 2, mask.shape[1] + 2), dtype=bool)
    padded[1:-1, 1:-1] = mask
    core = (padded[1:-1, 1:-1] & padded[:-2, 1:-1] & padded[2:, 1:-1]
            & padded[1:-1, :-2] & padded[1:-1, 2:])                 # a 4-neighbour erosion, zero padded
    return int(mask.sum() - core.sum())


def describe(mask, perimeter=None):
    pixels = int(mask.sum())
    rows = np.concatenate([runs(row) for row in mask]) if pixels else np.zeros(0)
    columns = np.concatenate([runs(column) for column in mask.T]) if pixels else np.zeros(0)
    out = {
        "pixels": pixels,
        "share_of_frame": pixels / float(mask.size),
        "median_run_rows": float(np.median(rows)) if len(rows) else 0.0,
        "median_run_columns": float(np.median(columns)) if len(columns) else 0.0,
        "max_run": int(max(rows.max() if len(rows) else 0, columns.max() if len(columns) else 0)),
    }
    if perimeter:
        out["width_px"] = pixels / float(perimeter)
        out["perimeter_px"] = int(perimeter)
    return out


#: The montage is read at a glance, so its labels are set in a real font at a real size rather than Pillow's built-in
#: bitmap font, which is unreadable once four 1080-wide panels sit side by side.
LABEL_SIZE = 38
LABEL_BAR = 52
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
)


def label_font(size=LABEL_SIZE):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)      # Pillow 10+ can scale the built-in face
    except TypeError:
        return ImageFont.load_default()


def badge(kind, height=44):
    """A small marker for the renderer a row belongs to, so a montage says "engine" and "Blender" without reading.

    Drawn rather than loaded, so the tool needs no binary assets: if real logo files are put in `Tools/logos/`
    (`unity.png`, `blender.png`) they are used instead, which is the only change needed to swap in the real artwork.
    The colours are the two brands' own - Blender's orange and a near-black for the viewer.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logos", "%s.png" % kind)
    if os.path.exists(path):
        logo = Image.open(path).convert("RGBA")
        scale = height / float(logo.height)
        logo = logo.resize((max(1, int(logo.width * scale)), height), Image.LANCZOS)
        canvas = Image.new("RGBA", (logo.width + 16, height), (0, 0, 0, 0))
        canvas.paste(logo, (8, 0), logo)
        return canvas

    style = {"unity": ((24, 24, 28), (255, 255, 255)), "blender": ((234, 118, 13), (255, 255, 255))}
    background, ink = style.get(kind, ((90, 90, 90), (255, 255, 255)))
    word = kind.upper()
    font = label_font(int(height * 0.52))
    text_width = int(font.getbbox(word)[2] - font.getbbox(word)[0])
    width = maybe = text_width + height + 22
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=height // 5, fill=background + (255,))
    centre = (height // 2 + 5, height // 2)
    radius = int(height * 0.28)
    if kind == "blender":
        # a dot inside a ring, the shape its icon is built from
        draw.ellipse((centre[0] - radius, centre[1] - radius, centre[0] + radius, centre[1] + radius),
                     outline=ink + (255,), width=max(2, height // 14))
        dot = radius // 2
        draw.ellipse((centre[0] - dot, centre[1] - dot, centre[0] + dot, centre[1] + dot), fill=ink + (255,))
    else:
        # three diamonds, as the viewer's own mark is built from
        size = max(3, int(radius * 0.7))
        for dx, dy in ((0, -radius), (-radius, radius // 2), (radius, radius // 2)):
            cx, cy = centre[0] + dx, centre[1] + dy
            draw.polygon([(cx, cy - size), (cx + size, cy), (cx, cy + size), (cx - size, cy)], fill=ink + (255,))
    draw.text((height + 8, int((height - font.size) * 0.42)), word, fill=ink + (255,), font=font)
    return canvas


def label(image, text, kind=None):
    """A panel with its caption in a bar above it, big enough to read at a glance, and a renderer badge."""
    font = label_font()
    bar = max(LABEL_BAR, int(font.size * 1.35))
    canvas = Image.new("RGB", (image.width, image.height + bar), (255, 255, 255))
    canvas.paste(image, (0, bar))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, canvas.width, bar), fill=(20, 20, 20))
    text_x = 14
    if kind:
        mark = badge(kind, height=max(24, bar - 12))
        canvas.paste(mark, (10, (bar - mark.height) // 2), mark)
        text_x = 10 + mark.width + 12
    draw.text((text_x, int((bar - font.size) * 0.45)), text, fill=(255, 255, 255), font=font)
    return canvas


def grid_sheet(cells, title=""):
    """Lay the panels out in a grid - one column per list - under a title strip naming the view.

    The view name lives in the title rather than in every caption: six captions each repeating "camera003" is what made
    them run off the edge of a 1080-wide panel and get clipped.
    """
    if not cells or not cells[0]:
        return None
    cell_width = max(image.width for column in cells for image in column)
    row_heights = [max(column[row].height for column in cells) for row in range(len(cells[0]))]
    font = label_font(LABEL_SIZE + 4)
    title_bar = title and max(LABEL_BAR, int(font.size * 1.4))
    sheet = Image.new("RGB", (cell_width * len(cells), sum(row_heights) + (title_bar or 0)), (255, 255, 255))
    y = 0
    if title_bar:
        draw = ImageDraw.Draw(sheet)
        draw.rectangle((0, 0, sheet.width, title_bar), fill=(0, 0, 0))
        draw.text((16, int((title_bar - font.size) * 0.4)), title, fill=(255, 255, 255), font=font)
        y = title_bar
    for row, height in enumerate(row_heights):
        x = 0
        for column in cells:
            sheet.paste(column[row], (x, y))
            x += cell_width
        y += height
    return sheet


def to_image(rgb, mask=None):
    if mask is None:
        data = rgb
    else:
        # the isolated pass, shown as the line itself: dark where the renderers disagreed
        data = np.repeat((1.0 - mask)[:, :, None], 3, axis=2)
    return Image.fromarray((np.clip(data, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")


def framing(engine_alpha, blender_alpha):
    """How closely the two renderers framed the same picture - the check that a stated camera was placed alike.

    A stated camera is the one form of framing both sides can be held to (`docs/OUTLINE_COMPARISON.md`), so a
    comparison run has to be able to say that they were: this reads each side's silhouette from its own alpha and
    reports how much of the frame each fills, where its centre sits, and how far the two outlines overlap (IoU). A
    pair that is a couple of percent apart is the same camera; one that is 70% apart is two cameras, and every number
    below it is then about the framing rather than about the line.
    """
    result = {"engine_share": float(engine_alpha.mean()), "blender_share": float(blender_alpha.mean()),
              "iou": 0.0, "centre_offset": [0.0, 0.0]}
    union = np.logical_or(engine_alpha, blender_alpha)
    if union.any():
        result["iou"] = float(np.logical_and(engine_alpha, blender_alpha).sum() / union.sum())
    rows = np.where(engine_alpha.any(axis=1))[0]
    other_rows = np.where(blender_alpha.any(axis=1))[0]
    if len(rows) and len(other_rows):
        result["centre_offset"] = [float((rows.mean() - other_rows.mean()) / engine_alpha.shape[0]), 0.0]
    columns = np.where(engine_alpha.any(axis=0))[0]
    other_columns = np.where(blender_alpha.any(axis=0))[0]
    if len(columns) and len(other_columns):
        result["centre_offset"][1] = float((columns.mean() - other_columns.mean()) / engine_alpha.shape[1])
    return result


def silhouette(path):
    """The drawn character's mask, from an *opaque* render on a plain background.

    The compositor's passes are opaque on white, so there is no alpha to read. What separates the character from the
    background is not brightness - a highlight can be as white as the paper - but *connection*: the background is the
    near-white region a flood from the frame's corners reaches. That is exact for a character that does not touch the
    edge, and a view that does touch it is reported rather than guessed at.

    The flood runs on an **RGB** image on purpose: on Pillow 12.3 an `"L"` image's `floodfill` returns without filling
    anything and without complaint (measured: 0 of 64 pixels filled on an all-white probe), which would have made every
    silhouette read "1.000 of the frame" - the same silent failure the compositor trap is about.
    """
    image = Image.open(path).convert("RGB")
    width, height = image.size
    data = np.asarray(image, dtype=np.int16)
    white = np.where(np.all(data >= 250, axis=2), 255, 0).astype(np.uint8)
    probe = Image.fromarray(np.repeat(white[:, :, None], 3, axis=2), "RGB")
    corners = [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]
    touched = False
    for corner in corners:
        if probe.getpixel(corner) == (255, 255, 255):
            ImageDraw.floodfill(probe, corner, (255, 0, 0), thresh=0)
        else:
            touched = True
    background = np.all(np.asarray(probe) == (255, 0, 0), axis=2)
    return ~background, touched


def ink_masks(path):
    """The line pass as two masks at *stated* thresholds, because the two sides are not the same instrument.

    The compositor writes the line as black on white with antialiased edges, so `core` (luma < 128) is the line's
    body and `total` (luma < 224) includes its fringe. Comparing one side's core against the other's total is how a
    tool flatters or condemns itself, so both are reported and both sides are measured by the same pair of rules.
    """
    data = np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)
    luma = data.mean(axis=2)
    return luma < 128, luma < 224


def near(mask, radius=2):
    """`mask` grown by `radius` pixels, so "is the line in the same place" survives a couple of pixels of offset.

    An exact pixel IoU is the wrong question for a two-pixel line: measured, two sides drawing the *same* line half a
    line-width apart overlap at 0.29 while their silhouettes overlap at 0.955. A line that is present but shifted is a
    framing fact; a line that is absent is a different fact, and this separates them.
    """
    grown = mask.copy()
    for _ in range(radius):
        shifted = grown.copy()
        shifted[1:, :] |= grown[:-1, :]
        shifted[:-1, :] |= grown[1:, :]
        shifted[:, 1:] |= grown[:, :-1]
        shifted[:, :-1] |= grown[:, 1:]
        grown = shifted
    return grown


def tone_levels(path):
    """How many distinct greys a line pass contains - a picture, or a mask pretending to be one.

    The montage once displayed `luma < 224` instead of the pass, and the result was reported as "missing parts, like
    they were passed through a threshold". Counting the levels is the cheapest way for a run to say which of the two it
    is looking at: an antialiased render has dozens, a binary mask has two.
    """
    data = np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)
    return int(len(np.unique((data.mean(axis=2)).astype(np.uint8))))


def pass_mode(arguments, view):
    """Compare the two sides as two pictures of the same pass - beauty and line - rather than by subtraction.

    Both sides write `<view>_...beauty` (the character as the renderer draws it) and `<view>_...outline` (that
    renderer's own outline pass, black on white): on the Blender side the compositor's `outline` AOV produces it, on
    the engine side it is composed from the width-on and width-off draws. The numbers that matter are therefore
    direct: how much ink each one puts down, how long its runs are, and - the new one - whether the two put the ink in
    the *same place* (IoU), which a per-side count can never say.
    """
    engine_beauty = os.path.join(arguments.game, "%s_beauty.png" % view)
    engine_line = os.path.join(arguments.game, "%s_outline.png" % view)
    if not (os.path.exists(engine_beauty) and os.path.exists(engine_line)):
        return None
    engine_silhouette, engine_edge = silhouette(engine_beauty)
    engine_core, engine_total = ink_masks(engine_line)
    entry = {"mode": "passes",
             "engine": describe(engine_core),
             "engine_total_ink": int(engine_total.sum()),
             "engine_tone_levels": tone_levels(engine_line),
             "engine_framing": {"share": float(engine_silhouette.mean()), "touches_edge": bool(engine_edge)}}
    entry["engine"]["perimeter_px"] = boundary(engine_silhouette)
    entry["engine"]["width_px"] = entry["engine"]["pixels"] / max(entry["engine"]["perimeter_px"], 1)
    print("%-13s engine  ink %6d core / %6d with fringe (%.4f%% of the frame) = %.2f px thick (median run %.0f x "
          "%.0f), silhouette %.3f of its frame"
          % (view, entry["engine"]["pixels"], entry["engine_total_ink"],
             100.0 * entry["engine"]["share_of_frame"], entry["engine"]["width_px"],
             entry["engine"]["median_run_rows"], entry["engine"]["median_run_columns"], engine_silhouette.mean()))

    for mode in MODES:
        beauty = os.path.join(arguments.blender, "%s_%s_beauty.png" % (view, mode))
        line = os.path.join(arguments.blender, "%s_%s_outline.png" % (view, mode))
        if not (os.path.exists(beauty) and os.path.exists(line)):
            continue
        blender_silhouette, _ = silhouette(beauty)
        core, total = ink_masks(line)
        described = describe(core)
        described["total_ink"] = int(total.sum())
        described["perimeter_px"] = boundary(blender_silhouette)
        described["width_px"] = described["pixels"] / max(described["perimeter_px"], 1)
        union = np.logical_or(engine_core, core)
        intersection = np.logical_and(engine_core, core)
        described["ink_iou"] = float(intersection.sum() / union.sum()) if union.any() else 0.0
        # a line is thin, so exact-pixel overlap punishes a half-line misregistration; within two pixels is "the same
        # line, drawn in the same place" and the two numbers together separate "shifted" from "missing"
        described["ink_within_2px"] = (float(core[near(engine_core, 2)].sum() / max(core.sum(), 1)))
        described["engine_within_2px"] = (float(engine_core[near(core, 2)].sum() / max(engine_core.sum(), 1)))
        silhouette_union = np.logical_or(engine_silhouette, blender_silhouette)
        described["silhouette_iou"] = (float(np.logical_and(engine_silhouette, blender_silhouette).sum()
                                             / silhouette_union.sum()) if silhouette_union.any() else 0.0)
        described["share_of_engine_ink"] = (described["pixels"] / entry["engine"]["pixels"]
                                            if entry["engine"]["pixels"] else 0.0)
        described["framing_share"] = float(blender_silhouette.mean())
        described["tone_levels"] = tone_levels(line)
        entry[mode] = described
        print("%-13s %-9s ink %6d core / %6d with fringe (%+5.1f%% of the engine's core) = %.2f px thick "
              "(median run %.0f x %.0f), %.0f%% of it within 2px of the engine's line, silhouette %.3f of its frame, "
              "%d tone levels"
              % ("", mode, described["pixels"], described["total_ink"],
                 100.0 * (described["share_of_engine_ink"] - 1.0), described["width_px"],
                 described["median_run_rows"], described["median_run_columns"],
                 100.0 * described["ink_within_2px"], described["framing_share"], described["tone_levels"]))

    # Two columns, so the two questions sit side by side: what the picture looks like, and what the line alone looks
    # like. Rows are the two renderers - engine, then each Blender mode - in that order down each column.
    #
    # The line column shows the **pass itself**, not a mask of it: thresholding the display is how faint and
    # antialiased ink disappeared from whole areas of the picture (reported as "missing parts, like they were passed
    # through a threshold" - they were). The thresholds survive only where they belong, in the numbers, and they are
    # printed with the numbers so a reader knows what was counted.
    rows = [("engine", engine_beauty, engine_line, "unity")]
    for mode in MODES:
        beauty = os.path.join(arguments.blender, "%s_%s_beauty.png" % (view, mode))
        line = os.path.join(arguments.blender, "%s_%s_outline.png" % (view, mode))
        if os.path.exists(beauty) and os.path.exists(line):
            rows.append((MODE_LABELS.get(mode, "Blender, %s normals" % mode), beauty, line, "blender"))
    cells = [
        [label(Image.open(beauty).convert("RGB"), "%s - beauty" % caption, kind)
         for caption, beauty, _, kind in rows],
        [label(Image.open(line).convert("RGB"), "%s - outline pass" % caption, kind)
         for caption, _, line, kind in rows],
    ]
    return entry, cells, "%s - beauty (left) against the renderer's own outline pass (right)" % view


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True)
    parser.add_argument("--blender", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--views", default="front,threequarter,side,upper")
    arguments = parser.parse_args()
    os.makedirs(arguments.out, exist_ok=True)

    summary = {}
    for view in [name.strip() for name in arguments.views.split(",") if name.strip()]:
        # the composited-pass layout first: it is what the file was built for, and it needs no subtraction anywhere
        composed = pass_mode(arguments, view)
        if composed is not None:
            entry, cells, title = composed
            summary[view] = entry
            sheet = grid_sheet(cells, title)
            if sheet is not None:
                path = os.path.join(arguments.out, "compare_%s.png" % view)
                sheet.save(path)
                print("WROTE %s" % path)
            continue

        game_path = os.path.join(arguments.game, "%s_game.png" % view)
        game_off_path = os.path.join(arguments.game, "%s_game_nooutline.png" % view)
        none_path = os.path.join(arguments.blender, "%s_none.png" % view)
        missing = [path for path in (game_path, game_off_path, none_path) if not os.path.exists(path)]
        if missing:
            print("SKIP %s: missing %s" % (view, [os.path.basename(path) for path in missing]))
            continue
        game = load(game_path)
        game_outline = difference(game, load(game_off_path))
        blender_none = load(none_path)
        # the perimeter each outline has to trace, which turns coverage into a width in pixels
        game_perimeter = boundary(load_alpha(game_off_path))
        blender_perimeter = boundary(load_alpha(none_path))
        modes = {}
        for mode in MODES:
            path = os.path.join(arguments.blender, "%s_%s.png" % (view, mode))
            if os.path.exists(path):
                modes[mode] = difference(load(path), blender_none)

        entry = {"game": describe(game_outline > THRESHOLD, game_perimeter)}
        for mode, mask in modes.items():
            entry[mode] = describe(mask > THRESHOLD, blender_perimeter)
        # the framing first: everything below is about the line only if the two sides are looking at the same picture
        entry["framing"] = framing(load_alpha(game_off_path), load_alpha(none_path))
        summary[view] = entry
        print("%-13s framing  engine %.3f of its frame, Blender %.3f, overlap %.3f, centre off by %.3f x %.3f"
              % (view, entry["framing"]["engine_share"], entry["framing"]["blender_share"],
                 entry["framing"]["iou"], entry["framing"]["centre_offset"][0],
                 entry["framing"]["centre_offset"][1]))
        print("%-13s engine  outline %6d px over a %5d px perimeter = %.2f px thick (median run %.0f x %.0f)"
              % (view, entry["game"]["pixels"], entry["game"]["perimeter_px"], entry["game"]["width_px"],
                 entry["game"]["median_run_rows"], entry["game"]["median_run_columns"]))
        for mode in modes:
            print("%-13s blender %-9s %6d px over a %5d px perimeter = %.2f px thick (median run %.0f x %.0f)"
                  % ("", mode, entry[mode]["pixels"], entry[mode]["perimeter_px"], entry[mode]["width_px"],
                     entry[mode]["median_run_rows"], entry[mode]["median_run_columns"]))

        panels = [
            label(to_image(game), "%s: engine, beauty" % view),
            label(to_image(None, game_outline), "engine: outline pass (isolated)"),
            label(to_image(blender_none), "Blender: no shell"),
        ]
        for mode in MODES:
            if mode in modes:
                panels.append(label(to_image(None, modes[mode]), "Blender: %s outline" % mode))
        width = sum(panel.width for panel in panels)
        height = max(panel.height for panel in panels)
        sheet = Image.new("RGB", (width, height), (255, 255, 255))
        x = 0
        for panel in panels:
            sheet.paste(panel, (x, 0))
            x += panel.width
        path = os.path.join(arguments.out, "compare_%s.png" % view)
        sheet.save(path)
        print("WROTE %s" % path)

    with open(os.path.join(arguments.out, "compare.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
