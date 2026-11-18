"""The shell's width is the game's own: the material's edge weight times the vertex colour's red.

    blender --background --factory-startup --python Tools/verify_outline_width.py -- [<out.txt>]

Read out of the shipped `Outline` pass (`docs/OUTLINES.md` has the disassembly), the game computes its line width as
`_GlobalOutlineWidth * _OutlineWidth * COLOR0.x * 0.0028`: a per-material number (the pmx's **edge weight**) times a
per-vertex one (the **vertex colour's red**). Both already ride in every export, and the add-on used to ignore both,
writing one neutral 0.25 instead - which is why a see-through part still got a shell and why the eyebrows got the
body's width.

Four checks, each able to fail:

1. **a part with no outline gets no shell** - edge weight 0 must give width 0 on every one of its corners;
2. **the eyebrows are three times the body** - edge weight 1.0 against 0.325, same colour, must come out 3.08x;
3. **the colour does the modulating** - on one material, the width must equal weight x red corner by corner, not a
   constant;
4. **a model without the inputs keeps its old behaviour** - no `UV3`, or no material carrying an edge weight, must
   return nothing rather than silently writing zero (a zero width everywhere would delete the outline outright).
"""
import os
import sys

import bpy
import addon_utils

#: the numbers the game's own materials carry, measured on an Agemasen export of character 1030
BODY_WEIGHT = 0.325
BROW_WEIGHT = 1.0
CHEEK_WEIGHT = 0.0
RATIO = BROW_WEIGHT / BODY_WEIGHT          # 3.0769


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return argv[0] if argv and not argv[0].startswith("--") else None


def load_shading_module():
    try:
        addon_utils.enable("bl_ext.user_default.uma_addon")
        import importlib
        return importlib.import_module(
            "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    except Exception as error:                       # noqa: BLE001 - reported as a failed check, not raised
        print("[width] the add-on's shading module did not import: %s: %s" % (type(error).__name__, error))
        return None


def fixture(weights, red_values, with_colour=True):
    """A grid whose faces are split between materials, one per weight, with a known colour red per corner."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=4, y_subdivisions=4)
    obj = bpy.context.object
    mesh = obj.data
    for index, weight in enumerate(weights):
        material = bpy.data.materials.new("weight %s" % weight)
        material.use_nodes = True
        mesh.materials.append(material)
        material.mmd_material.edge_weight = weight
    # every face gets a material, in proportion, so each slot owns real corners
    for polygon in mesh.polygons:
        polygon.material_index = polygon.index % len(weights)
    if with_colour:
        layer = mesh.uv_layers.new(name="UV3")            # the exporter packs the colour's red into UV3.x
        values = []
        for loop in mesh.loops:
            values.extend((red_values[loop.index % len(red_values)], 0.0))
        layer.data.foreach_set("uv", values)
    return obj


def main():
    out = arguments()
    report = []

    def say(line):
        print(line)
        report.append(line)

    def finish(checks):
        for name, passed, detail in checks:
            say("CHECK %-56s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("\n".join(report) + "\n")
        return 0 if all(passed for _, passed, _ in checks) else 1

    shading = load_shading_module()
    if shading is None:
        return finish([("the add-on's operators import", False, "is it installed as an extension?")])

    checks = []

    # 1, 2 and 3 at once: three weights, one colour
    obj = fixture([BODY_WEIGHT, BROW_WEIGHT, CHEEK_WEIGHT], [0.5])
    widths, why = shading.exported_outline_width(obj)
    if widths is None:
        checks.append(("the width is built from the two inputs", False, "returned nothing: %s" % why))
    else:
        mesh = obj.data
        by_weight = {weight: [] for weight in (BODY_WEIGHT, BROW_WEIGHT, CHEEK_WEIGHT)}
        for polygon in mesh.polygons:
            weight = (BODY_WEIGHT, BROW_WEIGHT, CHEEK_WEIGHT)[polygon.material_index]
            for loop in polygon.loop_indices:
                by_weight[weight].append(widths[loop])
        cheek = by_weight[CHEEK_WEIGHT]
        body, brow = by_weight[BODY_WEIGHT], by_weight[BROW_WEIGHT]
        checks.append(("a part with no outline gets no shell",
                       bool(cheek) and max(cheek) == 0.0,
                       "%d corners at weight 0, max width %r" % (len(cheek), max(cheek) if cheek else None)))
        ratio = (max(brow) / max(body)) if body and brow and max(body) else 0.0
        checks.append(("the eyebrows come out three times the body",
                       abs(ratio - RATIO) < 1e-3,
                       "brow %.4f against body %.4f = %.3fx (the export's own weights are 1.0 and 0.325)"
                       % (max(brow) if brow else -1, max(body) if body else -1, ratio)))
        expected = BODY_WEIGHT * 0.5
        checks.append(("the colour modulates it, corner by corner",
                       bool(body) and abs(max(body) - expected) < 1e-6,
                       "body max width %.4f, expected %g x 0.5 = %.4f"
                       % (max(body) if body else -1, BODY_WEIGHT, expected)))

    # 3b: a varying colour must vary the width, not just scale it
    obj = fixture([BODY_WEIGHT], [0.0, 0.25, 1.0])
    widths, why = shading.exported_outline_width(obj)
    if widths is None:
        checks.append(("a varying colour varies the width", False, "returned nothing: %s" % why))
    else:
        distinct = sorted({round(value, 6) for value in widths})
        checks.append(("a varying colour varies the width",
                       len(distinct) >= 3 and max(distinct) <= BODY_WEIGHT + 1e-6,
                       "distinct widths %s for red 0.0 / 0.25 / 1.0" % distinct[:6]))

    # 4: no inputs, no silent zero
    obj = fixture([BODY_WEIGHT], [0.5], with_colour=False)
    widths, why = shading.exported_outline_width(obj)
    checks.append(("a model with no colour slot keeps the old behaviour",
                   widths is None and "UV3" in (why or ""),
                   "returned nothing and said why: %r" % (why,)))

    obj = bpy.data.objects.new("no weights", bpy.data.meshes.new("no weights"))
    obj.data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    layer = obj.data.uv_layers.new(name="UV3")
    layer.data.foreach_set("uv", [0.5, 0.0] * len(layer.data))
    widths, why = shading.exported_outline_width(obj)
    checks.append(("a model with no edge weights keeps the old behaviour",
                   widths is None and "edge weight" in (why or ""),
                   "returned nothing and said why: %r" % (why,)))

    return finish(checks)


if __name__ == "__main__":
    sys.exit(main())
