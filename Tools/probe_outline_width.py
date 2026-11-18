"""Build the per-corner outline width the way the game does: per-material width x the vertex colour's red.

    python Tools/probe_outline_width.py <pmx>      # (run inside Blender) report what would be written

The game's `Outline` pass computes its width as `_GlobalOutlineWidth * _OutlineWidth * COLOR0.x * 0.0028`, scaled by a
camera term - read out of the shipped bytecode, see the add-on's `docs/OUTLINES.md`. `_OutlineWidth` is the per-material
number the pmx carries as its edge weight (0.325 body, 1.0 eyebrows, **0.0** cheeks/decals/tears) and `COLOR0.x` is the
per-vertex colour's red. This probes the two inputs on a real export before they are wired.
"""
import sys

import bpy
import addon_utils

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not argv:
    raise SystemExit("give a .pmx")

bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
bpy.ops.mmd_tools.import_model(filepath=argv[0], scale=0.08, log_level='ERROR')

mesh_obj = max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda item: len(item.data.polygons))
mesh = mesh_obj.data
print("MESH %r: %d loops, layers %s" % (mesh.name, len(mesh.loops), [layer.name for layer in mesh.uv_layers]))

# 1. the per-material width, as mmd_tools reads it out of the pmx edge
print("-- per-material edge weights --")
weights = {}
for index, material in enumerate(mesh.materials):
    weight = None
    mmd = getattr(material, "mmd_material", None) if material is not None else None
    if mmd is not None:
        try:
            weight = float(mmd.edge_weight)
        except (AttributeError, TypeError, ValueError):
            weight = None
    weights[index] = weight
    print("   slot %-2d %-34r edge_weight=%r" % (index, material.name if material else None, weight))

# 2. the vertex colour's red, from the spare UV the exporter packs it into
red = None
for layer_name in ("UV3", "_UV2"):
    layer = mesh.uv_layers.get(layer_name)
    if layer is not None and layer_name == "UV3":
        red = [uv.uv[0] for uv in layer.data]
        print("-- colour red from %r: %.3f..%.3f, mean %.3f, zero on %.1f%% of corners --"
              % (layer_name, min(red), max(red), sum(red) / len(red),
                 100.0 * sum(1 for value in red if value <= 1e-4) / len(red)))
        break
if red is None:
    print("-- no UV3 layer: no vertex colour to read --")

# 3. what the width would be per corner, and per material
if red is not None:
    print("-- width = edge_weight x colour red, per material --")
    corner_material = [0] * len(mesh.loops)
    for polygon in mesh.polygons:
        for loop in polygon.loop_indices:
            corner_material[loop] = polygon.material_index
    totals = {}
    for loop, weight_index in enumerate(corner_material):
        weight = weights.get(weight_index)
        if weight is None:
            continue
        value = weight * red[loop]
        bucket = totals.setdefault(weight_index, [0, 0.0, 0.0])
        bucket[0] += 1
        bucket[1] += value
        bucket[2] = max(bucket[2], value)
    for index in sorted(totals):
        count, total, peak = totals[index]
        print("   slot %-2d %-30r corners=%5d mean width %.4f max %.4f"
              % (index, (mesh.materials[index].name if mesh.materials[index] else None), count,
                 total / count, peak))
    zero = sum(1 for loop, weight_index in enumerate(corner_material)
               if (weights.get(weight_index) or 0.0) * red[loop] <= 1e-6)
    print("WIDTHS zero on %d of %d corners (%.1f%%) - those corners draw no shell at all"
          % (zero, len(mesh.loops), 100.0 * zero / len(mesh.loops)))
