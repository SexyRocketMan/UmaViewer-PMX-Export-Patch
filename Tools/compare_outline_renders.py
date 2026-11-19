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
from PIL import Image, ImageDraw

THRESHOLD = 0.05
MODES = ("geometry", "exported")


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


def label(image, text):
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, image.width, 18), fill=(255, 255, 255))
    draw.text((6, 4), text, fill=(0, 0, 0))
    return image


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
