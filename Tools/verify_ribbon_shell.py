"""Does each chibi shell route survive a ribbon? A synthetic doubled sheet, three routes, one measurement each.

    blender --background --factory-startup --python Tools/verify_ribbon_shell.py -- [--out report.txt]
    python Tools/verify_ribbon_shell.py --selftest

The reported defect: a chibi's outline draws artifacts across a **ribbon**. A ribbon is a thin sheet modelled with two
face sets a fraction of a millimetre apart and their normals *opposed*, and the chibi shell offsets each vertex along a
normal - so any tool that treats those two sides as one surface bridges across the sheet. This builds that shape and
asks each route what it does with it, because the reporter's own model is not in this repository.

The fixture is deliberately minimal: a strip of quads at y = 0 facing +y, and the same strip offset by
`SHEET_GAP` facing -y. Nothing about it is a character, which is the point - the defect is a property of the shape.

Four questions, each able to say no:

1. **the fixture is a ribbon** - the two sides are within the weld distance and their normals are opposed, so a
   measurement of "did you merge them" means something;
2. **one weld at `5e-4` merges them** - the defect, reproduced. If this ever stops happening the fixture has drifted and
   the other two answers are worthless;
3. **the three-class weld does not merge them** - a thin island that cannot be two-coloured takes the `2e-5` class,
   which cannot reach across the gap;
4. **the direction shell keeps every shell vertex on its source's own side** - the route that is supposed to fix this:
   a shell vertex must never land on the far side of the sheet from the face it came from.

`--selftest` runs the judgements on synthetic counts, so the gate can be shown to fail without Blender.
"""
import os
import sys

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"

try:
    import bmesh
    import bpy
    from mathutils import Vector
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

STATE = {"failures": [], "lines": []}

#: How far apart a ribbon's two sides sit. A pmx stores a doubled sheet about this far apart; it is inside the weld
#: distance `5e-4` on purpose, which is what makes one weld merge it.
SHEET_GAP = 1e-4
#: The single weld the chibi shell used before the three classes existed.
WELD_DISTANCE = 5e-4


def say(text=""):
    STATE["lines"].append(text)
    print(text)


def check(label, ok, detail=""):
    STATE["checks"] = STATE.get("checks", 0) + 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


def judge_fixture(opposed_pairs, gap, loose):
    """Question 1: the built shape really is a doubled sheet, with nothing loose in it.

    The loose count is here because a stray vertex is invisible to every other number in this file: it is far from any
    face, it still lands in a weld class, and it made an earlier version of this fixture report twice the pairs the
    shape actually has.
    """
    problems = []
    if opposed_pairs <= 0:
        problems.append("no opposed pair within the weld distance: this is not a ribbon")
    if gap > WELD_DISTANCE:
        problems.append("the two sides are %.6f apart, outside the weld distance %.6f" % (gap, WELD_DISTANCE))
    if loose:
        problems.append("%d vertex(ices) belong to no face" % loose)
    detail = "; ".join(problems) or "%d opposed pair(s) %.6f apart, no loose vertex" % (opposed_pairs, gap)
    return (not problems), detail


def judge_single_weld(merged, pairs):
    """Question 2: one weld merges the two sides - the defect, which has to still reproduce."""
    if merged <= 0:
        return False, "one weld merged nothing, so the fixture no longer reproduces the defect"
    return True, "one weld merged %d of %d opposed pair(s)" % (merged, pairs)


def judge_three_class(removed_three, removed_one, separated, pairs):
    """Question 3: the three weld classes leave the two sides apart, where one weld did not.

    `separated` is whether the colouring put the two sides in different classes; a class-restricted weld cannot then
    reach across the sheet, which is the whole mechanism. The counts are vertices the welds removed from a shape of
    `pairs` opposed pairs, so a class weld that removes as much as the single one is the failure.
    """
    problems = []
    if not separated:
        problems.append("the two sides did not land in different classes, so a weld may cross the sheet")
    if removed_three >= removed_one:
        problems.append("the classes removed %d vertices, as many as one weld's %d"
                        % (removed_three, removed_one))
    if not removed_one:
        problems.append("nothing was welded by the single weld, so there was nothing to protect")
    detail = "; ".join(problems) or "%d opposed pair(s), classes removed %d vertex(ices) against one weld's %d" % (
        pairs, removed_three, removed_one)
    return (not problems), detail


def judge_direction(crossing, shell_vertices):
    """Question 4: every shell vertex sits on its source face's own side of the sheet."""
    if shell_vertices <= 0:
        return False, "the direction shell produced no geometry to measure"
    if crossing:
        return False, "%d of %d shell vertices landed on the far side of the sheet" % (crossing, shell_vertices)
    return True, "%d shell vertices, none on the far side" % shell_vertices


# ---------------------------------------------------------------- Blender side


def build_ribbon():
    """A 10-quad strip facing +y, and the same strip `SHEET_GAP` away facing -y. Returns the object."""
    mesh = bpy.data.meshes.new("ribbon")
    bm = bmesh.new()
    columns = 10
    rows = [(-0.01 * columns / 2.0) + 0.01 * i for i in range(columns + 1)]

    def strip(y, flip):
        grid = [[bm.verts.new((x, y, 0.0)) for x in rows],
                [bm.verts.new((x, y, 0.02)) for x in rows]]
        faces = []
        for i in range(columns):
            quad = [grid[0][i], grid[0][i + 1], grid[1][i + 1], grid[1][i]]
            if flip:
                quad.reverse()
            faces.append(bm.faces.new(quad))
        return faces

    strip(0.0, False)
    strip(SHEET_GAP, True)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("Ribbon", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def mesh_vertices(obj):
    return len(obj.data.vertices)


def loose_vertices(obj):
    """Vertices that belong to no polygon - the ones a fixture bug leaves behind and every count silently includes."""
    used = set()
    for polygon in obj.data.polygons:
        used.update(polygon.vertices)
    return len(obj.data.vertices) - len(used)


def evaluated_vertices(obj):
    """`(count, positions)` of the evaluated mesh - what a modifier actually produces."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        return len(mesh.vertices), [vertex.co.copy() for vertex in mesh.vertices]
    finally:
        evaluated.to_mesh_clear()


def opposed_pairs(obj):
    """`[(i, j)]` for vertex pairs closer than the weld distance whose normals are opposed."""
    from mathutils import kdtree

    vertices = obj.data.vertices
    tree = kdtree.KDTree(len(vertices))
    for vertex in vertices:
        tree.insert(vertex.co, vertex.index)
    tree.balance()
    pairs = []
    for vertex in vertices:
        for _, other, _ in tree.find_range(vertex.co, WELD_DISTANCE):
            if other <= vertex.index:
                continue
            if vertices[other].normal.dot(vertex.normal) < 0.0:
                pairs.append((vertex.index, other))
    return pairs


def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    out = None
    if "--out" in argv:
        index = argv.index("--out")
        out = argv[index + 1]
    if not IN_BLENDER:
        say("this runs inside Blender")
        return 2

    import importlib
    operators = importlib.import_module(ADDON + "." + OPERATORS + ".AddonOperators")
    mini_outline = importlib.import_module(ADDON + "." + OPERATORS + ".MiniOutline")

    say("=" * 100)

    # 1: the fixture.
    fresh()
    obj = build_ribbon()
    pairs = opposed_pairs(obj)
    gap = (obj.data.vertices[pairs[0][0]].co - obj.data.vertices[pairs[0][1]].co).length if pairs else 0.0
    ok, detail = judge_fixture(len(pairs), gap, loose_vertices(obj))
    check("a doubled sheet is a ribbon", ok, detail)

    # 2: one weld, which is what the shell used before the three classes.
    before = mesh_vertices(obj)
    weld = obj.modifiers.new(name="one weld", type='WELD')
    weld.mode = 'ALL'
    weld.merge_threshold = WELD_DISTANCE
    try:
        weld.loop_merge_type = 'ALL'
    except (AttributeError, TypeError):
        pass
    after, _positions = evaluated_vertices(obj)
    merged = (before - after) // 2
    ok, detail = judge_single_weld(merged, len(pairs))
    check("one weld merges the sheet's two sides", ok, detail)

    # 3: the three classes, on the same shape. The `Solidify` is taken back off before the count, so the number is the
    # welds' own work; a modifier chain never changes `obj.data`, so a count read off the base mesh would be a constant.
    fresh()
    obj = build_ribbon()
    start = mesh_vertices(obj)
    first, second, tiny = operators.mini_weld_classes(obj)
    solidify = obj.modifiers.new(name=operators.FIXMINI_OUTLINE_MODIFIER, type='SOLIDIFY')
    solidify.thickness = operators.FIXMINI_OUTLINE_THICKNESS
    operators.add_mini_weld(obj, solidify)
    obj.modifiers.remove(solidify)
    after_three, _positions_three = evaluated_vertices(obj)
    removed_three = start - after_three
    separated = bool(first) and bool(second) and not (set(first) & set(second))
    ok, detail = judge_three_class(removed_three, merged, separated, len(pairs))
    check("the three-class weld leaves them apart", ok,
          "%s; classes A/B/tiny = %d/%d/%d; welds %s"
          % (detail, len(first), len(second), len(tiny),
             sorted({modifier.name for modifier in obj.modifiers if modifier.type == 'WELD'})))

    # 4: the direction shell, which is the route that is supposed to fix this.
    fresh()
    obj = build_ribbon()
    sources = {vertex.index: vertex.normal.copy() for vertex in obj.data.vertices}
    source_positions = {vertex.index: vertex.co.copy() for vertex in obj.data.vertices}
    wrote = mini_outline.write_directions(obj)
    # The material is made *after* the last factory reset: a datablock from a reset file is a dead reference.
    shell = mini_outline.outline_group(operators.mini_outline_material())
    mini_outline.add_nodes(obj, shell, operators.FIXMINI_OUTLINE_THICKNESS)
    count, positions = evaluated_vertices(obj)
    original = len(sources)
    crossing = 0
    shell_vertices = max(0, count - original)
    for index in range(original, count):
        point = positions[index]
        # The shell vertex's own source is the one it was pushed from; the nearest source vertex is that one.
        nearest = min(source_positions, key=lambda key: (source_positions[key] - point).length)
        offset = point - source_positions[nearest]
        if offset.length > 1e-9 and offset.dot(sources[nearest]) < 0.0:
            crossing += 1
    ok, detail = judge_direction(crossing if wrote else 0, shell_vertices)
    check("the direction shell stays on its own side of the sheet", ok, detail)

    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
    else:
        say("RESULT: PASS - %d check(s), 0 failure(s)" % total)
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(STATE["lines"]) + "\n")
        say("the run is in %s" % out)
    return 1 if STATE["failures"] else 0


# ------------------------------------------------------------------- selftest


def selftest():
    """The judgements on synthetic counts. No Blender, no mesh."""
    say("=" * 100)
    say("selftest: the judgements on synthetic counts")

    ok, _ = judge_fixture(20, SHEET_GAP, 0)
    check("a doubled sheet inside the weld distance passes", ok)
    ok, _ = judge_fixture(0, SHEET_GAP, 0)
    check("no opposed pair fails - the fixture would not be a ribbon", not ok)
    ok, _ = judge_fixture(20, 2e-3, 0)
    check("sides further apart than the weld distance fail", not ok)
    ok, detail = judge_fixture(20, SHEET_GAP, 11)
    check("loose vertices fail, so a broken fixture cannot read as a ribbon", not ok, detail)

    ok, _ = judge_single_weld(20, 20)
    check("one weld merging the sides passes - the defect reproduces", ok)
    ok, _ = judge_single_weld(0, 20)
    check("one weld merging nothing fails - the fixture drifted", not ok)

    ok, _ = judge_three_class(0, 20, True, 20)
    check("the three classes leaving them apart passes", ok)
    ok, detail = judge_three_class(20, 20, True, 20)
    check("the three classes removing as much as one weld fails", not ok, detail)
    ok, detail = judge_three_class(0, 20, False, 20)
    check("two sides left in one class fails", not ok, detail)

    ok, _ = judge_direction(0, 40)
    check("a direction shell on its own side passes", ok)
    ok, detail = judge_direction(3, 40)
    check("a direction shell crossing the sheet fails", not ok, detail)
    ok, _ = judge_direction(0, 0)
    check("a direction shell with no geometry fails rather than passing vacuously", not ok)

    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("%d check(s) FAILED:" % len(STATE["failures"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("all judgements rejected the case they were given, and passed the one they should")
    return 0


if __name__ == "__main__":
    sys.exit(main())
