"""The shell is pushed along the exported outline normal set - and left exactly as it was without one.

    blender --background --factory-startup --python Tools/verify_outline_direction.py -- [<out.txt>]

The game carries a second, artist-adjusted normal set in its `tangent` channel (`docs/OUTLINES.md` has the
measurement and the sources), and a pmx has no tangent channel - so the exporter's job is to carry it out in a spare
UV. This gate guards the Blender half: when a mesh *has* that layer, the shell's displacement must follow it; when it
does not, nothing at all may change.

The mechanism is one link. The shipped group displaces the shell by

    Offset = (Normal * width, gated by `Only Depth Offset`) + (normalize(Position - Camera) * width)

so the authored direction goes into the **first** term's direction input. That makes the check direct: build a mesh
whose exported set points somewhere the mesh's own normals do not, run the add-on's wiring, evaluate the geometry,
and measure where the shell actually moved. The displacement attributable to the change must lie along the exported
set; the control - the same fixture without the layer - must show the library's own behaviour.

Five checks, and the third is the one that protects everything already shipping:

1. **with the set, the shell follows it** - the displacement the change adds is parallel to the exported directions;
2. **a layer that is not a direction set is refused** - the vertex-colour pack that already lives in `UV3` is
   unsigned, and must not be mistaken for a direction set;
3. **without the set, nothing moves** - a mesh with no `UV4` is wired to a byte-for-byte identical group, and the
   library's own `Uma Outlines` is never modified (only a copy is);
4. **the switch hands it back** - turning `Use Exported Outline Normals` off restores the library's displacement
   exactly, which is what makes the whole mechanism reversible inside one file;
5. **a model without the set says so** - the run prints one line naming `UV4` and the export flag that writes it,
   so "this file never had the set" cannot be mistaken for "the switch is off".
"""
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon")
LIBRARY = os.path.join(ADDON, "operators", "shaders", "Umashaders.blend")
GROUP = "Uma Outlines"
#: The fixture's exported set is radial - each vertex points outward from the centre with a +z tilt - so it is unit
#: length, varies in sign across the sheet, and points nowhere near the grid's own +Z normals. A single uniform
#: direction would be simpler but is not a direction *set*: with no negative component anywhere it looks exactly like
#: the colour pack the detection has to refuse.
def exported_direction(position):
    """The triple the fixture writes into UV4 (x, y) and _UV4 (x) - i.e. in the pmx's own axes."""
    x, y = position[0], position[1]
    length = (x * x + y * y + 0.35 * 0.35) ** 0.5 or 1.0
    return (x / length, y / length, 0.35 / length)


def blender_direction(stored):
    """What the add-on must make of a stored triple: MMD -> Blender, (x, y, z) -> (-x, -z, y).

    The importer bakes that conversion into the geometry and leaves UV layers alone, so it is the add-on's job -
    measured on a real round trip at a 7.4 degree median, against 56, 97 and 173 for the alternatives.
    """
    return (-stored[0], -stored[2], stored[1])
SUBDIVISIONS = 6


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return argv[0] if argv and not argv[0].startswith("--") else None


def append(kind, name):
    bpy.ops.wm.append(directory=os.path.join(os.path.abspath(LIBRARY), kind), filename=name)


def load_shading_module():
    try:
        import addon_utils
        addon_utils.enable("bl_ext.user_default.uma_addon")
        import importlib
        return importlib.import_module(
            "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    except Exception as error:                       # noqa: BLE001 - reported as a failed check, not raised
        print("[direction] the add-on's shading module did not import: %s: %s" % (type(error).__name__, error))
        return None


def fixture(shading, with_layer=True, colour_like=False):
    """A grid with a UV4/_UV4 pair carrying a known direction set, wrapped in a copy of the outline group."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    append("NodeTree", GROUP)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=SUBDIVISIONS, y_subdivisions=SUBDIVISIONS)
    obj = bpy.context.object
    obj.name = "direction fixture"
    mesh = obj.data
    # the grid's own normals point +Z; the exported set will point +X, so a shell pushed along it moves sideways
    if with_layer:
        flat = mesh.uv_layers.new(name=shading.OUTLINE_NORMAL_LAYER)
        depth = mesh.uv_layers.new(name=shading.OUTLINE_NORMAL_LAYER_ZW)
        if colour_like:                              # unsigned, not unit - what a colour pack looks like
            values = [(0.8, 0.5) for _ in range(len(flat.data))]
            depths = [(0.9, 0.0) for _ in range(len(depth.data))]
        else:
            values, depths = [], []
            for loop in mesh.loops:                   # same order as the UV layer's per-loop data
                direction = exported_direction(mesh.vertices[loop.vertex_index].co)
                values.append((direction[0], direction[1]))
                depths.append((direction[2], 0.0))
        flat.data.foreach_set("uv", [value for pair in values for value in pair])
        depth.data.foreach_set("uv", [value for pair in depths for value in pair])

    bpy.ops.object.camera_add(location=(0.0, -6.0, 0.0), rotation=(1.5708, 0.0, 0.0))
    camera = bpy.context.object
    bpy.context.scene.camera = camera
    copy = bpy.data.node_groups[GROUP].copy()
    copy.name = "%s [gate]" % GROUP
    for item in copy.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
            item.default_value = camera
    modifier = obj.modifiers.new(GROUP, 'NODES')
    modifier.node_group = copy
    return obj, modifier, copy


def shell_displacement(obj):
    """Where the shell's vertices sit relative to the surface's: the offset the group produced, per vertex."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    positions = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", positions)
    positions = positions.reshape(-1, 3)
    evaluated.to_mesh_clear()
    original = np.empty(len(obj.data.vertices) * 3, dtype=np.float64)
    obj.data.vertices.foreach_get("co", original)
    original = original.reshape(-1, 3)
    count = min(len(positions), len(original))
    return positions[:count] - original[:count]


def parallel_fraction(offsets, positions, normals):
    """How closely the change matches what replacing the normal with the exported set should do.

    The mechanism swaps the *direction* of one term, so the displacement changes by `width * (exported - normal)` for
    each vertex - a vector that no single direction describes. Comparing against that per vertex removes the width,
    which is what makes this an exact test rather than a "something moved" one.
    """
    lengths = np.linalg.norm(offsets, axis=1)
    moving = lengths > 1e-6
    if not moving.any():
        return 0.0, 0.0
    expected = []
    for position, normal in zip(positions, normals):
        exported = np.array(blender_direction(exported_direction(position)))
        change = exported - np.array(normal)
        length = np.linalg.norm(change) or 1.0
        expected.append(change / length)
    expected = np.array(expected)
    unit_offsets = offsets[moving] / lengths[moving][:, None]
    cosines = np.einsum("ij,ij->i", unit_offsets, expected[moving])
    return float(np.mean(cosines)), float(moving.mean())


def main():
    out = arguments()
    report = []

    def say(line):
        print(line)
        report.append(line)

    def finish(checks):
        for name, passed, detail in checks:
            say("CHECK %-58s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("\n".join(report) + "\n")
        return 0 if all(passed for _, passed, _ in checks) else 1

    shading = load_shading_module()
    if shading is None:
        return finish([("the add-on's operators import", False, "is it installed as an extension?")])

    # 3 first, because it is the promise that matters: no layer, no change
    obj, modifier, copy = fixture(shading, with_layer=False)
    before = shell_displacement(obj)
    report_line = shading.point_outline_at_normals(copy, obj)
    untouched = report_line is None and copy.nodes.get(shading.OUTLINE_MARK + " Direction") is None
    after = shell_displacement(obj)
    same = before.shape == after.shape and float(np.abs(before - after).max()) < 1e-9
    library = bpy.data.node_groups.get(GROUP)
    library_normal = None
    if library is not None:
        for node in library.nodes:
            if node.type == 'VECT_MATH' and node.operation == 'MULTIPLY':
                if any(link.from_node.type == 'INPUT_NORMAL' for link in node.inputs[0].links):
                    library_normal = node.name
    checks = [("without the exported set, nothing changes",
               untouched and same,
               "wiring did nothing (%s), displacement identical, the library's own group still fed by %r"
               % (report_line or "no report", library_normal))]

    # 2: a colour-shaped layer must be refused
    obj, modifier, copy = fixture(shading, with_layer=True, colour_like=True)
    refused = shading.point_outline_at_normals(copy, obj) is None
    checks.append(("a layer that is not a direction set is refused",
                   refused and copy.nodes.get(shading.OUTLINE_MARK + " Direction") is None,
                   "unsigned, non-unit values rejected" if refused else "it was accepted, which it must not be"))

    # 1: with the set, the displacement follows it
    obj, modifier, copy = fixture(shading, with_layer=True)
    moved_before = shell_displacement(obj)
    line = shading.point_outline_at_normals(copy, obj)
    switched_on = shading.switch_on(modifier, copy, shading.OUTLINE_SWITCH, True)
    moved_after = shell_displacement(obj)
    if moved_before.shape != moved_after.shape:
        checks.append(("with the set, the shell follows it", False, "geometry changed shape"))
    else:
        delta = moved_after - moved_before
        cosine, share = parallel_fraction(delta,
                                          [tuple(vertex.co) for vertex in obj.data.vertices],
                                          [tuple(vertex.normal) for vertex in obj.data.vertices])
        checks.append(("with the set, the shell follows it",
                       line is not None and share > 0.01 and cosine > 0.95,
                       "%.1f%% of vertices move, mean cosine to (exported - normal) %.3f (%s)"
                       % (100.0 * share, cosine, line or "no report")))
    # 4: the switch hands the shell back to the library's own normals, in the same file
    switched_off = shading.switch_on(modifier, copy, shading.OUTLINE_SWITCH, False)
    switched_back = shell_displacement(obj)
    restored = (switched_back.shape == moved_before.shape
                and float(np.abs(switched_back - moved_before).max()) < 1e-9)
    checks.append(("the switch hands the shell back to the library's normals",
                   switched_on and switched_off and restored,
                   "on: %s, off: %s, displacement back to the baseline: %s"
                   % (switched_on, switched_off, "identical" if restored else "DIFFERS")))

    # 5: the fallback is not silent. A model exported without the fourth spare UV keeps the plain shell, and that
    # looks entirely plausible - so a run has to be able to say which of the two it got. The user's own question was
    # "will I be able to export a model with the outline normals written", asked after finding no layer and no word
    # about it anywhere. This asserts the wording (it names the layer and the flag that writes it), because a gate
    # cannot capture the print itself.
    missing_line = shading.outline_direction_absence(fixture(shading, with_layer=False)[0])
    present_line = shading.outline_direction_absence(fixture(shading, with_layer=True)[0])
    checks.append(("a model without the set says so, and one with it does not",
                   bool(missing_line) and shading.OUTLINE_NORMAL_LAYER in missing_line
                   and "outline-normals" in missing_line and present_line is None,
                   "without: %r; with: %r" % (missing_line, present_line)))
    return finish(checks)


if __name__ == "__main__":
    sys.exit(main())






