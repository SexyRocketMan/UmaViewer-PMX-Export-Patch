"""Measure what each chibi shell route does to a real model's thin sheets, so a render is backed by numbers.

    blender --background --factory-startup --python Tools/probe_ribbon_report.py -- <chibi.pmx> [--json out.json]

A chibi's ribbon, hair strand or skirt hem is often modelled as a sheet whose two sides sit a fraction of a millimetre
apart. Two things can then go wrong, and both look like a line across the ribbon:

- a **weld** wide enough to close a hair tip can also merge those two sides into one surface;
- a **shell** offset along a normal can push one side's copy through the other.

This walks a real file and measures both, per part: how many doubled pairs a single `5e-4` weld merges, how many the
three classes merge, and - for the route that ships - how far each shell vertex moves relative to its part's doubled
partner. The last measurement is run twice on the same geometry: once with the directions the add-on computes, once
with the raw vertex normals, which is the control that says whether computing them was worth anything.

A pair is a vertex and its nearest neighbour closer than `WELD_DISTANCE`; `opposed` when their normals disagree, which
is what a modelled sheet's two sides look like, and `parallel` when they agree, which is what duplicate geometry
looks like.
"""
import json
import sys

import addon_utils
import bpy
from mathutils import kdtree

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"

#: The weld distance the pre-fix chibi shell used. It is the distance at which two sides count as one surface.
WELD_DISTANCE = 5e-4
IMPORT_SCALE = 0.08


def modules():
    import importlib
    return (importlib.import_module(ADDON + "." + OPERATORS + ".AddonOperators"),
            importlib.import_module(ADDON + "." + OPERATORS + ".MiniOutline"))


def enable():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)


def parts_of(obj):
    root = obj
    while root.parent is not None:
        root = root.parent
    found, stack = [], [root]
    while stack:
        current = stack.pop()
        if current.type == 'MESH':
            found.append(current)
        stack.extend(current.children)
    return sorted(found, key=lambda item: item.name)


def partners(mesh):
    """`{index: (partner_index, distance)}` - each vertex's nearest neighbour **it is not joined to by an edge**.

    Connected vertices closer than the weld distance are the weld's intended work: a hair tip is welded to itself on
    purpose. The pair this measures is the other kind - two vertices occupying the same place on different sides of a
    sheet - because that is what a weld wide enough to close a tip merges by accident, and what a shell offsets twice.
    """
    adjacent = set()
    for edge in mesh.edges:
        first, second = edge.vertices
        adjacent.add((min(first, second), max(first, second)))
    tree = kdtree.KDTree(len(mesh.vertices))
    for vertex in mesh.vertices:
        tree.insert(vertex.co, vertex.index)
    tree.balance()
    found = {}
    for vertex in mesh.vertices:
        best = None
        for _co, other, distance in tree.find_range(vertex.co, WELD_DISTANCE):
            if other == vertex.index:
                continue
            if (min(vertex.index, other), max(vertex.index, other)) in adjacent:
                continue
            if best is None or distance < best[1]:
                best = (other, distance)
        if best is not None:
            found[vertex.index] = best
    return found


def classify(mesh, pairs):
    opposed, parallel = 0, 0
    for index, (other, _distance) in pairs.items():
        if mesh.vertices[index].normal.dot(mesh.vertices[other].normal) < 0.0:
            opposed += 1
        else:
            parallel += 1
    return opposed, parallel


def welded(mesh_object, threshold):
    """How many vertices one `WELD` at `threshold` removes, measured on a throwaway copy of the object.

    A copy rather than the object itself: the welds are removed to isolate what the weld alone does, and a modifier
    cannot be put back on an object once it has been taken off.
    """
    copy = mesh_object.copy()
    copy.data = mesh_object.data.copy()
    bpy.context.collection.objects.link(copy)
    try:
        for modifier in [item for item in copy.modifiers]:
            copy.modifiers.remove(modifier)
        weld = copy.modifiers.new(name="probe weld", type='WELD')
        weld.mode = 'ALL'
        weld.merge_threshold = threshold
        try:
            weld.loop_merge_type = 'ALL'
        except (AttributeError, TypeError):
            pass
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated_object = copy.evaluated_get(depsgraph)
        mesh = evaluated_object.to_mesh()
        try:
            return len(mesh.vertices)
        finally:
            evaluated_object.to_mesh_clear()
    finally:
        data = copy.data
        bpy.data.objects.remove(copy, do_unlink=True)
        if data.users == 0:
            bpy.data.meshes.remove(data)


def three_class_removed(mesh_object, operators, scale):
    """How many vertices the three weld classes merge, with the `Solidify` taken back off.

    The complement of `welded`: the same object, the same `5e-4` question, but the classes `add_mini_weld` builds - one
    of which is `2e-5` for a thin island that cannot be two-coloured - decide which vertices are allowed to merge.
    """
    copy = mesh_object.copy()
    copy.data = mesh_object.data.copy()
    bpy.context.collection.objects.link(copy)
    try:
        for modifier in [item for item in copy.modifiers]:
            copy.modifiers.remove(modifier)
        solidify = copy.modifiers.new(name=operators.FIXMINI_OUTLINE_MODIFIER, type='SOLIDIFY')
        solidify.thickness = operators.FIXMINI_OUTLINE_THICKNESS / (scale or 1.0)
        operators.add_mini_weld(copy, solidify)
        copy.modifiers.remove(solidify)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated_object = copy.evaluated_get(depsgraph)
        mesh = evaluated_object.to_mesh()
        try:
            return len(mesh.vertices)
        finally:
            evaluated_object.to_mesh_clear()
    finally:
        data = copy.data
        bpy.data.objects.remove(copy, do_unlink=True)
        if data.users == 0:
            bpy.data.meshes.remove(data)


def evaluated(mesh_object):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated_object = mesh_object.evaluated_get(depsgraph)
    mesh = evaluated_object.to_mesh()
    try:
        return [vertex.co.copy() for vertex in mesh.vertices]
    finally:
        evaluated_object.to_mesh_clear()


def shell_report(mesh_object, pairs):
    """Where the shell's vertices ended up relative to each source vertex's doubled partner.

    `closes` counts shell vertices that moved **toward** their partner - the shell diving into the gap between a
    sheet's two sides. `crosses` counts the ones that went past it, which is the artifact this is about. Seconds are
    reported for context, not judged: a curved sheet moves a little, a bridged one moves all the way across.
    """
    mesh = mesh_object.data
    original = len(mesh.vertices)
    positions = evaluated(mesh_object)
    if len(positions) != 2 * original:
        return {"shell_vertices": len(positions) - original, "mapped": False}

    shell_vertices, closes, crosses, backward = 0, 0, 0, 0
    for index, (partner, _distance) in pairs.items():
        assert partner < original
        point = positions[original + index]
        source = positions[index]
        offset = point - source
        direction = positions[partner] - source
        length = direction.length
        if length <= 0.0:
            continue
        shell_vertices += 1
        along = offset.dot(direction) / length
        if along > 1e-9:
            closes += 1
        if along > length:
            crosses += 1
        if offset.dot(mesh.vertices[index].normal) < 0.0:
            backward += 1
    return {"shell_vertices": shell_vertices, "pairs": len(pairs), "mapped": True,
            "closes": closes, "crosses": crosses, "backward": backward}


def raw_directions(obj, mini_outline):
    """Overwrite the computed directions with the raw vertex normals - the control."""
    attribute = obj.data.attributes.get(mini_outline.FIXMINI_DIRECTION_ATTRIBUTE)
    if attribute is None:
        return False
    for index, vertex in enumerate(obj.data.vertices):
        attribute.data[index].vector = vertex.normal
    width = obj.data.attributes.get(mini_outline.FIXMINI_WIDTH_ATTRIBUTE)
    if width is not None:
        for index in range(len(obj.data.vertices)):
            width.data[index].value = 1.0
    return True


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    path = argv[0]
    out = argv[argv.index("--json") + 1] if "--json" in argv else None

    enable()
    operators, mini_outline = modules()
    material = operators.mini_outline_material()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=IMPORT_SCALE, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    print("FIX MINI %s" % (bpy.ops.uma.fixmini(),))
    parts = parts_of(body)
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj in parts)
    bpy.context.view_layer.objects.active = sorted(parts, key=lambda item: item.name)[0]
    print("OUTLINES %s" % (bpy.ops.uma.apply_outlines(),))

    rows = []
    for obj in parts:
        mesh = obj.data
        pairs = partners(mesh)
        opposed, parallel = classify(mesh, pairs)
        row = {"part": obj.name, "vertices": len(mesh.vertices), "polygons": len(mesh.polygons),
               "materials": len(mesh.materials), "pairs": len(pairs), "opposed": opposed,
               "parallel": parallel,
               "shell": "none"}
        modifier = obj.modifiers.get(mini_outline.FIXMINI_OUTLINE_MODIFIER)
        if modifier is not None and modifier.type == 'NODES':
            row["shell"] = "nodes"
            row["computed"] = shell_report(obj, pairs)
            if raw_directions(obj, mini_outline):
                row["raw_normals"] = shell_report(obj, pairs)
        elif modifier is not None and modifier.type == 'SOLIDIFY':
            row["shell"] = "solidify"
        # The weld question, on a copy of the object without any shell: what the single wide weld would merge, and what
        # the three classes let through.
        before = len(mesh.vertices)
        row["weld_kept"] = welded(obj, WELD_DISTANCE)
        row["weld_removed"] = before - row["weld_kept"]
        scale = sum(abs(value) for value in obj.matrix_world.to_scale()) / 3.0 or 1.0
        row["abc_kept"] = three_class_removed(obj, operators, scale)
        row["abc_removed"] = before - row["abc_kept"]
        rows.append(row)
        print("%-34s %5d v %5d poly  pairs %4d (opposed %3d parallel %3d)  shell %-8s one-weld removes %4d, classes %4d%s"
              % (obj.name, row["vertices"], row["polygons"], row["pairs"], row["opposed"], row["parallel"],
                 row["shell"], row["weld_removed"], row["abc_removed"],
                 "".join("  %s: closes %d crosses %d backward %d of %d"
                         % (key, value["closes"], value["crosses"], value["backward"], value["shell_vertices"])
                         for key, value in (("computed", row.get("computed")), ("raw", row.get("raw_normals")))
                         if value and value.get("mapped"))))

    print("")
    totals = {"parts": len(rows), "pairs": sum(row["pairs"] for row in rows),
              "opposed": sum(row["opposed"] for row in rows),
              "weld_removed": sum(row["weld_removed"] for row in rows),
              "abc_removed": sum(row["abc_removed"] for row in rows)}
    for key in ("computed", "raw_normals"):
        values = [row[key] for row in rows if row.get(key) and row[key].get("mapped")]
        totals[key] = {"parts": len(values),
                       "shell_vertices": sum(value["shell_vertices"] for value in values),
                       "closes": sum(value["closes"] for value in values),
                       "crosses": sum(value["crosses"] for value in values),
                       "backward": sum(value["backward"] for value in values)}
    print("TOTAL %s" % json.dumps(totals, sort_keys=True))
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            json.dump({"model": path, "rows": rows, "totals": totals}, handle, indent=2, ensure_ascii=False)
        print("the run is in %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
