"""What each channel of an export's maps actually holds - the numbers behind docs/TEXTURES_AND_CHANNELS.md.

    python Tools/probe_texture_channels.py <model.pmx | Texture2D folder> [--under <material substring>]

Every claim about "which channel drives what" has to survive the map's own statistics, so this reports them per file:
size, colour mode, whether the alpha is a constant, and for R, G, B, A the mean, the spread, the share of texels at
each end, the share below the two thresholds an export actually tests (0.2 and 0.5 - `cutoff=`), and how many distinct
8-bit levels the channel uses. A *mask* is bimodal and uses few levels; a *soft* mask is a mid-grey with a small spread
and uses many; a **fill** has no spread at all, which is the reading a histogram needs to be told apart from the two
others (`GAME_SHADER_GROUND_TRUTH.md`: a soft mask looks like a flat fill in a histogram).

Three things it does that a single-map dump cannot:

* **families** - the files are grouped by the suffix the pipeline derives them from (`_base`, `_ctrl`, `_diff`,
  `_shad_c`, ...), because the family is what the add-on's manifest rows key on and what a reader wants listed together;
* **twins** - files that are byte-identical are named as one group. On a real export `_diff`, `_ctrl` and `_shad_c` can
  be the same image three times over, which changes what "the ctrl map" means for that character;
* **`--under`** - the same statistics taken only at the texels the named material's own UV triangles cover, per UV
  channel. That is the difference between "the map is bimodal" and "the material draws the bimodal part of it".

No threshold in here decides anything: the numbers are printed and the document quotes them.
"""
import argparse
import hashlib
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmx_inspect as p  # noqa: E402

#: Longest first: `_shad_c` has to win over a hypothetical `_c`, and `_eyehi00` over `_eye`.
FAMILIES = ("_shad_c_wet", "_shad_c", "_base_wet", "_base", "_ctrl_wet", "_ctrl", "_diff_wet", "_diff",
            "_dirt", "_wet", "_area", "_emi", "_mask", "_env", "_mayu", "_cheek", "_eyehi", "_eye", "_tear",
            "_all", "_num")

CHANNELS = ("R", "G", "B", "A")


def family_of(name):
    """The suffix a file belongs to, or `(none)` when it matches no family this pipeline derives."""
    stem = os.path.splitext(os.path.basename(name))[0]
    for suffix in FAMILIES:
        if stem.endswith(suffix):
            return suffix
    # `tex_chr_tear00` / `tex_chr_tear000` / `mtl_eff_chr_emo_eye_002` carry the number in the stem rather than a suffix
    for needle, label in (("_eyehi", "_eyehi"), ("_tear", "_tear"), ("_cheek", "_cheek"), ("_eye", "_eye")):
        if needle in stem:
            return label
    return "(none)"


def load(path):
    """The image as float RGBA in 0..1, plus its mode - a greyscale PNG is expanded, which is why the mode is kept."""
    image = Image.open(path)
    mode = image.mode
    array = np.asarray(image.convert("RGBA"), dtype=np.float32) / 255.0
    return array, mode


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:12]


def channel_row(values):
    """One channel's statistics, in the order the document's tables use."""
    flat = values.ravel()
    distinct = len(np.unique(np.round(flat * 255.0).astype(np.uint8)))
    return {
        "mean": float(flat.mean()),
        "sd": float(flat.std()),
        "lo": 100.0 * float((flat < 0.05).mean()),
        "hi": 100.0 * float((flat > 0.95).mean()),
        "lt02": 100.0 * float((flat < 0.2).mean()),
        "lt05": 100.0 * float((flat < 0.5).mean()),
        "levels": distinct,
    }


def describe(array):
    return [channel_row(array[:, :, index]) for index in range(4)]


def correlations(array):
    """Pairwise correlation of R, G and B: a colour map's channels track each other, three masks' do not."""
    flat = array[:, :, :3].reshape(-1, 3)
    if flat.shape[0] < 2:
        return (0.0, 0.0, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        matrix = np.corrcoef(flat, rowvar=False)
    return tuple(0.0 if not np.isfinite(value) else float(value) for value in (matrix[0, 1], matrix[0, 2], matrix[1, 2]))


def print_table(files, folder):
    print()
    print("%-40s %-10s %-9s %-8s %7s %7s %7s %7s %6s"
          % ("file", "size", "mode", "channel", "mean", "sd", "<0.2", "<0.5", "levels"))
    for name in files:
        path = os.path.join(folder, name)
        array, mode = load(path)
        height, width = array.shape[:2]
        rows = describe(array)
        for index, label in enumerate(CHANNELS):
            row = rows[index]
            if index == 3 and row["sd"] < 1e-6:
                # an alpha of one everywhere is the ordinary case and says nothing; printing it four times a file does
                print("%-40s %-10s %-9s %-8s %7.3f %7s %7s %7s %6s"
                      % ("", "", "", "A", row["mean"], "flat", "-", "-", "1"))
                continue
            print("%-40s %-10s %-9s %-8s %7.3f %7.3f %6.1f%% %6.1f%% %6d"
                  % (name if index == 0 else "", "%dx%d" % (width, height) if index == 0 else "",
                     mode if index == 0 else "", label, row["mean"], row["sd"], row["lt02"], row["lt05"],
                     row["levels"]))
        rg, rb, gb = correlations(array)
        print("%-40s r/g %.3f  r/b %.3f  g/b %.3f"
              % ("%s correlation" % name, rg, rb, gb))


def find_pmx(target):
    if os.path.isfile(target):
        return target
    candidates = sorted(name for name in os.listdir(target) if name.lower().endswith(".pmx"))
    return os.path.join(target, candidates[0]) if candidates else None


def material_report(model):
    """Per material: the map in its texture slot, and every token that names another map."""
    print()
    print("%-32s %-34s %s" % ("material", "texture slot", "tokens naming a map"))
    for material in model.materials:
        slot = ""
        index = material.texture
        if 0 <= index < len(model.textures):
            slot = os.path.basename(str(model.textures[index]).replace("\\", "/"))
        tokens = []
        for token in str(material.comment or "").split():
            if token.split("=")[0] in ("triple", "option", "toon", "env", "emissive", "zekken", "wet", "dirt"):
                tokens.append(token)
        print("%-32s %-34s %s" % (material.name, slot, " ".join(tokens)))


def footprint(model, needle, budget=120000):
    """The texels a matching material's own UV triangles cover, per UV channel, as (channel, (u, v) array)."""
    targets = [m for m in model.materials if needle.lower() in (m.name or "").lower()]
    if not targets:
        return []
    indices = []
    for material in targets:
        start = material.index
        indices.extend(model.surfaces[start:start + material.face_count])
    faces = [indices[i:i + 3] for i in range(0, len(indices) - 2, 3)]
    per_face = max(2, int((budget / max(1, len(faces))) ** 0.5))
    rng = np.random.default_rng(7)
    points = []
    for face in faces:
        corners = [model.vertices[index].texcoords(0) for index in face]
        for row in range(per_face):
            for column in range(per_face - row):
                a = (row + rng.random()) / per_face
                b = (column + rng.random()) / per_face
                if a + b > 1.0:
                    continue
                points.append((corners[0][0] + a * (corners[1][0] - corners[0][0]) + b * (corners[2][0] - corners[0][0]),
                               corners[0][1] + a * (corners[1][1] - corners[0][1]) + b * (corners[2][1] - corners[0][1])))
    return targets, np.array(points) if points else np.zeros((0, 2))


def sample(array, points):
    height, width = array.shape[:2]
    x = np.clip((np.mod(points[:, 0], 1.0) * (width - 1)).astype(int), 0, width - 1)
    y = np.clip(((1.0 - np.mod(points[:, 1], 1.0)) * (height - 1)).astype(int), 0, height - 1)
    return array[y, x]


def pairs_report(files, folder):
    """Each `_wet` map against its dry twin, per channel.

    The game swaps the whole texture set when a race is rained on, so the difference between the two is a statement
    about what rain changes - and therefore about which channel of a map carries the rain's property. A channel that
    moves between dry and wet is one the effect writes; a channel that is identical is one it does not.
    """
    print()
    print("== dry/wet pairs, per-channel mean (wet - dry) ==")
    found = 0
    for name in files:
        if not name[:-4].endswith("_wet"):
            continue
        dry_name = name[:-4][:-len("_wet")] + ".png"
        if dry_name not in files:
            print("%-44s (no dry twin: %s absent)" % (name, dry_name))
            continue
        dry, _ = load(os.path.join(folder, dry_name))
        wet, _ = load(os.path.join(folder, name))
        if dry.shape != wet.shape:
            print("%-44s size differs: %s %dx%d against %dx%d"
                  % (name, dry_name, dry.shape[1], dry.shape[0], wet.shape[1], wet.shape[0]))
            continue
        found += 1
        deltas = [float((wet[:, :, index] - dry[:, :, index]).mean()) for index in range(4)]
        still = [abs(delta) < 0.002 for delta in deltas]
        print("%-44s R %+.3f  G %+.3f  B %+.3f  A %+.3f   %s"
              % (name, deltas[0], deltas[1], deltas[2], deltas[3],
                 "unchanged: " + " ".join(CHANNELS[i] for i in range(4) if still[i]) if any(still) else ""))
    if not found:
        print("none - this export carries no wet twins")


def unused_report(model, files):
    """Texture table entries and files that no pmx slot names, split by whether a comment token names them."""
    used_by_slot = set()
    for material in model.materials:
        for index in (material.texture, material.sphere_texture, material.toon_texture):
            if index is not None and 0 <= index < len(model.textures):
                used_by_slot.add(os.path.basename(str(model.textures[index]).replace("\\", "/")))
    token_named = set()
    for material in model.materials:
        for token in str(material.comment or "").split():
            key = token.split("=")[0]
            if key in ("triple", "option", "toon", "env", "emissive", "zekken"):
                token_named.add(os.path.basename(token.split("=", 1)[1].replace("\\", "/")) + ".png")
            elif key in ("wet", "dirt"):
                for value in token.split("=", 1)[1].split(","):
                    if value.strip():
                        token_named.add(os.path.basename(value.strip()) + ".png")
    print()
    print("== files no pmx texture slot names (%d) ==" % len([n for n in files if n not in used_by_slot]))
    for name in files:
        if name in used_by_slot:
            continue
        print("  %-44s %s" % (name, "named by a comment token" if name in token_named
                              else "named by NOTHING - only a texture *property* that no slot holds"))
    table = [os.path.basename(str(name).replace("\\", "/")) for name in model.textures]
    print("texture table entries no slot uses (%d): %s"
          % (len([n for n in table if n not in used_by_slot and n]),
             " ".join(n for n in table if n not in used_by_slot and n) or "none"))


def write_channel_sheet(files, folder, out, columns=4, cell=256):
    """A contact sheet: one row per map, one column per channel, each channel drawn as greyscale.

    The point is the one `GAME_SHADER_GROUND_TRUTH.md` records - a *soft* mask and a *flat fill* have the same
    histogram, and only a picture tells them apart. A channel that is flat reads as a blank cell here.
    """
    from PIL import ImageDraw

    rows = []
    for name in files:
        array, _ = load(os.path.join(folder, name))
        rows.append((name, array))
    if not rows:
        print("no files selected for %s" % out)
        return
    height = cell * len(rows) + 18 * len(rows)
    sheet = Image.new("RGB", (cell * columns + 8, height), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for index, (name, array) in enumerate(rows):
        top = index * (cell + 18)
        draw.text((4, top + 2), "%s  %dx%d" % (name, array.shape[1], array.shape[0]), fill=(230, 230, 230))
        for channel in range(columns):
            grey = array[:, :, channel]
            panel = Image.fromarray((np.clip(grey, 0.0, 1.0) * 255.0).astype(np.uint8), mode="L").convert("RGB")
            panel = panel.resize((cell, cell), Image.NEAREST)
            sheet.paste(panel, (4 + channel * cell, top + 16))
            draw.text((8 + channel * cell, top + 18), CHANNELS[channel], fill=(255, 80, 80))
    sheet.save(out)
    print("wrote %s (%d row(s))" % (out, len(rows)))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", help="a .pmx, or a Texture2D folder")
    parser.add_argument("--under", default=None,
                        help="also report the statistics of the maps that a material matching this substring names, "
                             "sampled inside that material's own UV footprint")
    parser.add_argument("--channels-out", default=None,
                        help="also write a contact sheet of one row per map and one column per channel")
    parser.add_argument("--families", default=None,
                        help="restrict any contact sheet to these families, comma separated (base,ctrl,diff,shad_c,…)")
    parser.add_argument("--match", action="append", default=None,
                        help="restrict any contact sheet to file names containing this substring; may be repeated")
    parser.add_argument("--cell", type=int, default=256, help="contact-sheet cell size in pixels")
    args = parser.parse_args(argv)

    target = os.path.abspath(args.target)
    if os.path.isdir(target) and os.path.basename(target).lower() != "texture2d":
        folder = os.path.join(target, "Texture2D")
    elif os.path.isdir(target):
        folder = target
    else:
        folder = os.path.join(os.path.dirname(target), "Texture2D")
    if not os.path.isdir(folder):
        print("STOP no Texture2D folder at %s" % folder)
        return 2

    model = None
    pmx = find_pmx(target)
    if pmx:
        model = p.read_model(pmx)
        print("MODEL %s: %d materials, %d texture table entries"
              % (os.path.basename(pmx), len(model.materials), len(model.textures)))
    print("FOLDER %s" % folder)

    files = sorted(name for name in os.listdir(folder) if name.lower().endswith((".png", ".bmp", ".tga")))
    print("FILES %d" % len(files))

    print()
    print("== families ==")
    groups = {}
    for name in files:
        groups.setdefault(family_of(name), []).append(name)
    for suffix in sorted(groups):
        print("%-10s %2d  %s" % (suffix, len(groups[suffix]), " ".join(groups[suffix])))

    print()
    print("== byte-identical groups ==")
    by_digest = {}
    for name in files:
        by_digest.setdefault(digest(os.path.join(folder, name)), []).append(name)
    twins = 0
    for key, names in sorted(by_digest.items(), key=lambda item: item[1][0]):
        if len(names) < 2:
            continue
        twins += 1
        print("%s  %s" % (key, " == ".join(names)))
    if not twins:
        print("none - every file differs")

    print()
    print("== whole-map statistics ==")
    print_table(files, folder)

    pairs_report(files, folder)

    if model:
        material_report(model)
        unused_report(model, files)

    if args.channels_out:
        wanted = [item.strip() for item in (args.families or "").split(",") if item.strip()]
        wanted = {item if item.startswith("_") else "_" + item for item in wanted}
        needles = args.match or []
        selected = [name for name in files
                    if (not wanted or family_of(name) in wanted)
                    and (not needles or any(needle in name for needle in needles))]
        write_channel_sheet(selected, folder, args.channels_out, cell=args.cell)

    if model and args.under:
        targets, points = footprint(model, args.under)
        if not len(points):
            print()
            print("STOP no material matches %r" % args.under)
            return 2
        print()
        print("== under %r (%d material(s), %d sample(s) over the mesh's own UV0) =="
              % (args.under, len(targets), len(points)))
        named = set()
        for material in targets:
            if 0 <= material.texture < len(model.textures):
                named.add(os.path.basename(str(model.textures[material.texture]).replace("\\", "/")))
            for token in str(material.comment or "").split():
                key = token.split("=")[0]
                if key in ("triple", "option", "toon", "env", "emissive"):
                    named.add(os.path.basename(token.split("=", 1)[1].replace("\\", "/")))
        for name in sorted(named):
            if not name.lower().endswith((".png", ".bmp", ".tga")):
                name += ".png"
            path = os.path.join(folder, name)
            if not os.path.exists(path):
                print("%-40s MISSING" % name)
                continue
            array, _ = load(path)
            here = sample(array, points)
            rows = [channel_row(here[:, index]) for index in range(4)]
            print("%s" % name)
            for index, label in enumerate(CHANNELS):
                row = rows[index]
                print("   %-4s mean %.3f  sd %.3f  <0.2 %5.1f%%  <0.5 %5.1f%%  >0.95 %5.1f%%  levels %d"
                      % (label, row["mean"], row["sd"], row["lt02"], row["lt05"], row["hi"], row["levels"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
