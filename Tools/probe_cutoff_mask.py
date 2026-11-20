"""What a `*_base` mask says under one material's texels - the number a `_CutoffType 3` discard actually uses.

    python Tools/probe_cutoff_mask.py <model.pmx> <material substring> [--image <png>] [--texels 200000]

`probe_shell_coverage.py` counted mask values at the mesh's *corners* and found 3.1% of the Curren Chan veil below
0.5 on `tex_chr1038_26_hair_base`, which reads like "the mask cannot cut this". That is the wrong instrument: the
game's discard is a per-fragment test, and a corner count says how many corners happen to land on a hole in a lace
pattern, not how much of the material's area is a hole. This samples the mask per texel inside the material's UV
triangles instead.

Prints, per UV channel, the mask's histogram inside the material's footprint and the share of the footprint each
channel-swap candidate cuts at a few thresholds. That answers three questions at once: does the mask have holes here,
which channel they live in, and which UV channel is the one the texture is laid out for.
"""
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmx_inspect as p

argv = sys.argv[1:]
model_path, needle = argv[0], argv[1]
override = argv[argv.index("--image") + 1] if "--image" in argv else None
budget = int(argv[argv.index("--texels") + 1]) if "--texels" in argv else 200000
model = p.read_model(model_path)
folder = os.path.dirname(os.path.abspath(model_path))
CHANNELS = ("red", "green", "blue", "alpha")


def material_span(material):
    """The surface indices a material covers: pmx materials are consecutive runs starting at `index`."""
    start = material.index if hasattr(material, "index") else 0
    # `face_count` is the number of *vertex indices*, three per triangle
    return model.surfaces[start:start + material.face_count]


def sample_triangles(triangles, size, limit):
    """UVs of `limit` points spread over `triangles`, as (u, v) in [0, 1)."""
    width, height = size
    points = []
    per_face = max(1, limit // max(1, len(triangles)))
    rng = np.random.default_rng(12345)
    for triangle in triangles:
        # a barycentric grid, so the sampling is even rather than vertex-heavy
        steps = max(2, int(round((per_face * 2) ** 0.5)))
        for row in range(steps):
            for column in range(steps - row):
                a = (row + 0.5) / steps
                b = (column + 0.5) / steps
                points.append((a, b))
        if len(points) > limit * 2:
            break
    uvs = []
    for triangle in triangles:
        pass
    return points


def footprint_uvs(vertices, channel, limit):
    """`limit` barycentric samples of the material's triangles in `channel`'s UV space."""
    triangles = [(vertices[index].texcoords(channel) for index in face) for face in faces_of]
    return triangles


def main():
    print("MODEL %s: %d vertices, %d uv channel(s), %d surface index/indices"
          % (os.path.basename(model_path), len(model.vertices), 1 + (model.extra_uv or 0), len(model.surfaces)))
    targets = [m for m in model.materials if needle.lower() in (m.name or "").lower()]
    if not targets:
        print("STOP no material matches %r" % needle)
        return 2
    image_name = None
    for material in targets:
        comment = getattr(material, "comment", "") or ""
        token = [t for t in comment.split() if t.startswith("triple=")]
        if token:
            image_name = token[0][len("triple="):]
        print("MATERIAL %s: %d index/indices" % (material.name, material.face_count))
        for key in ("cutoff_type", "cutoff", "triple"):
            value = [t for t in comment.split() if t.startswith(key + "=")]
            print("  %-12s %s" % (key, value[0][len(key) + 1:] if value else "(no token)"))
    path = override or os.path.join(folder, "Texture2D", (image_name or "") + ".png")
    if not os.path.exists(path):
        print("STOP missing mask %s" % path)
        return 2
    mask = np.asarray(Image.open(path).convert("RGBA"), dtype=np.float32) / 255.0
    height, width = mask.shape[:2]
    print("MASK %s %dx%d" % (path, width, height))
    for index, label in enumerate(CHANNELS):
        values = mask[:, :, index]
        print("  whole map %-5s: mean %.3f  <0.2 %.1f%%  <0.5 %.1f%%  <0.8 %.1f%%"
              % (label, float(values.mean()), 100.0 * float((values < 0.2).mean()),
                 100.0 * float((values < 0.5).mean()), 100.0 * float((values < 0.8).mean())))

    indices = np.concatenate([material_span(material) for material in targets]) if targets else []
    faces = [indices[i:i + 3] for i in range(0, len(indices) - 2, 3)]
    per_face = max(4, int((budget / max(1, len(faces))) ** 0.5))
    rng = np.random.default_rng(0)
    for channel in range(1 + (model.extra_uv or 0)):
        texels = []
        for face in faces:
            corners = [model.vertices[index].texcoords(channel) for index in face]
            for row in range(per_face):
                for column in range(per_face - row):
                    a = (row + rng.random()) / per_face
                    b = (column + rng.random()) / per_face
                    if a + b > 1.0:
                        continue
                    u = corners[0][0] + a * (corners[1][0] - corners[0][0]) + b * (corners[2][0] - corners[0][0])
                    v = corners[0][1] + a * (corners[1][1] - corners[0][1]) + b * (corners[2][1] - corners[0][1])
                    texels.append((u % 1.0, v % 1.0))
        if not texels:
            continue
        texels = np.array(texels)
        x = np.clip((texels[:, 0] * (width - 1)).astype(int), 0, width - 1)
        y = np.clip(((1.0 - texels[:, 1]) * (height - 1)).astype(int), 0, height - 1)
        here = mask[y, x]
        print("UV%d: %d sample(s) over %d face(s)  (uv %.3f..%.3f, %.3f..%.3f)"
              % (channel, len(texels), len(faces), texels[:, 0].min(), texels[:, 0].max(),
                 texels[:, 1].min(), texels[:, 1].max()))
        for index, label in enumerate(CHANNELS):
            values = here[:, index]
            print("   under the material %-5s: mean %.3f  <0.2 %.1f%%  <0.5 %.1f%%  <0.8 %.1f%%"
                  % (label, float(values.mean()), 100.0 * float((values < 0.2).mean()),
                     100.0 * float((values < 0.5).mean()), 100.0 * float((values < 0.8).mean())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
