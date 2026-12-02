"""Does `Outlines` build the right shell for the class of model it is pressed on?

    blender --background --factory-startup --python Tools/verify_outline_routing.py -- <mini.pmx> [more minis ...] \\
        [--big <full-size.pmx>] [--out report.txt]
    python Tools/verify_outline_routing.py --selftest

**Two mechanisms, one per class.** A full-size model wears the shader library's `Uma Outline v2`; a chibi wears its
own `Solidify` shell with a `Weld` in front of it. The chibi used to wear the library group as well, on the argument
that the group already falls back when a model carries no `UV4` normal set and no exported width - and that is true,
but a mini is the one class that takes the group's *"nothing to cut"* route on every part (no `cutoff_type=3` token,
no base map, no blended material), and that route evaluates the shell with no material at all, so the outline drew
white. Two things stay a chibi's own either way: the flat cards over the face are skipped, and the face is *sealed*
into a welded copy whose `Mask` draws its line at the silhouette instead of inside the face.

Six questions, each able to say no:

1. a **mini whose parts are separate** gets the chibi's own shell on every part that should carry one, none on the
   flat cards laid over the face, its face sealed with `Mini Outline`, and **no shader library's group anywhere** - the
   chibi's own direction group is a geometry-nodes modifier too, and it is told from the library's by the group's name;
1c. **each shell has what its route needs** - a `Solidify` shell its weld, with no weld merging a thin sheet's two
   sides, and a direction shell both of its attributes;
1b. **every face of a shell wears a material**, and an outline material is among them - asked of the evaluated faces
   rather than of the slot list, which is the difference between a drawn outline and a white one;
2. a **mini that has not been fixed** is refused - its parts are one object, so a shell would be drawn inside its own
   face - and the model is left with no modifier at all;
3. `Fix mini` and `Outlines` build **the same shell**: after `Fix mini`, a press of `Outlines` leaves exactly one shell
   per part and one sealed face copy, not a second of either;
4. a **full-size model** still gets the library's geometry group, no `Mini Outline`, its shell faces on a real
   material, and its instances left alone - realizing them costs more than the Edit Mode crash it prevents;
5. the sealed face copy's stack stays `Armature -> Mini Outline -> Mini Outline Shell Only` after `Outlines` rebuilt it.

Exit 1 on any failure. `--selftest` proves each judgement can go red, on synthetic numbers, without Blender.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"

try:
    import bpy
    from mathutils import kdtree as mathutils_kdtree
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

import probe_mini_uma as P  # noqa: E402

STATE = {"failures": [], "lines": []}


def say(text=""):
    STATE["lines"].append(text)
    print(text)


def check(label, ok, detail=""):
    STATE["checks"] = STATE.get("checks", 0) + 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


# ------------------------------------------------------------------ judgements
#
# The questions above, as functions of what the run found, so `--selftest` can feed each one a case it must reject.

#: What a chibi's shell is called, and what the library's is. Written out rather than imported: a modifier or a group
#: renamed in the add-on or a manifest has to fail this gate, not quietly redefine which mechanism is being checked.
MINI_SHELL = "Mini Outline"
MINI_WELD = "Mini Outline Weld"
SEALED_STACK = ("Armature", MINI_SHELL, "Mini Outline Shell Only")
BIG_MODIFIER = "Uma Outlines"

#: Parts that must carry a shell of their own, and the flat cards that must not: the eyes, brows and blush are laid
#: over the face, so a shell behind them draws a line inside it.
MINI_SKIPPED = ("_eye", "_mayu", "_cheek")

#: The weld groups the chibi shell uses and the threshold each merges at. A vertex and its opposite sharing a group is
#: only a defect when they are close enough for *that* group to merge them: `A`/`B` carry the two sides of a thin sheet
#: at the full distance, and `C` is the small threshold the unsplittable pieces get, so a pair 3e-4 apart in `C` is
#: never welded at all. A thick island's opposed pair sharing a group is the original purpose of the weld, not a fault.
MINI_WELD_GROUPS = (("Mini Outline Weld", 5e-4), ("Mini Outline Weld B", 5e-4), ("Mini Outline Weld C", 2e-5))
#: The threshold below which two vertices are the same point rather than two sides of a sheet.
MINI_WELD_TINY = 2e-5
MINI_WELD_DISTANCE = 5e-4


#: The two attributes the direction shell reads, which a `NODES` shell needs and a `Solidify` one does not.
MINI_DIRECTION_ATTRIBUTE = "mini_outline_dir"
MINI_WIDTH_ATTRIBUTE = "mini_outline_width"


def judge_weld_partition(rows):
    """Question 1c: each shell has what its own route needs, and no weld merges a sheet's two sides.

    `rows` is `[(object name, route, opposed pairs, merged pairs, groups present, attributes present)]`.

    A `Solidify` shell offsets every vertex along its own normal, so it needs the weld - and the weld must not merge two
    opposed vertices that still have a gap between them, because that collapses a thin sheet into one surface and the
    shell bridges across the ribbon. A `NODES` shell pushes along a **solved direction** instead, where a cancelled sum
    falls back to "outward from my cluster": it needs no weld, and what it needs is both attributes written.
    """
    problems = []
    for name, route, paired, merged, groups, attributes in rows:
        if merged:
            problems.append("%s: %d of %d opposed pair(s) merged into one weld" % (name, merged, paired))
        if route == "solidify" and not groups:
            problems.append("%s: a Solidify shell with no chibi weld, so it forks at every split vertex" % name)
        if route == "nodes":
            missing = [attribute for attribute in (MINI_DIRECTION_ATTRIBUTE, MINI_WIDTH_ATTRIBUTE)
                       if attribute not in attributes]
            if missing:
                problems.append("%s: a direction shell without %s, so it offsets by nothing"
                                % (name, " and ".join(missing)))
    if not rows:
        problems.append("no shelled part to ask")
    detail = "; ".join(problems) or "%d part(s) (%s), %d opposed pair(s), none merged into its own opposite" % (
        len(rows), ", ".join(sorted({route for _name, route, _p, _m, _g, _a in rows})),
        sum(paired for _name, _route, paired, _m, _g, _a in rows))
    return (not problems), detail


def judge_route_mini(chibi_shelled, skipped_shelled, library_modifiers, sealed_stack):
    """Question 1: a fixed mini's parts carry the chibi's own shell, no library group, and no card is shelled.

    A mini is the one class that takes the library group's "nothing to cut" route on *every* part, and that route
    evaluates the shell with no material at all - which is why the chibi route is the `Solidify` shell again and a
    geometry-node modifier on a mini is the failure here (`AddonOperators.MINI_OUTLINE_USE_LIBRARY_GROUP`).
    """
    problems = []
    if not chibi_shelled:
        problems.append("no part carries the chibi's %r" % MINI_SHELL)
    if library_modifiers:
        problems.append("a geometry-node modifier on a mini: %s" % sorted(library_modifiers))
    if skipped_shelled:
        problems.append("a shell on a flat card: %s" % sorted(skipped_shelled))
    if not sealed_stack:
        problems.append("no sealed face copy")
    elif tuple(sealed_stack) != SEALED_STACK:
        problems.append("the sealed copy's stack is %s" % (list(sealed_stack),))
    detail = "; ".join(problems) or "%d part(s) shelled by the chibi outline, %d card(s) skipped, face sealed" % (
        len(chibi_shelled), len(skipped_shelled))
    return (not problems), detail


def judge_shell_material(rows):
    """Question 1b: every face of a shell wears a material, and an outline material is among the ones worn.

    `rows` is `[(object name, {material name or None: face count})]` from the *evaluated* geometry. A part can carry
    the outline material in its slot list while every shell face points at a slot holding nothing, which is a white
    outline - and a check that reads the slot list calls that fine. That is exactly how a chibi's white body outline
    passed this gate.
    """
    problems = []
    for name, used in rows:
        bare = sum(count for material, count in used.items() if material is None)
        if bare:
            problems.append("%s: %d face(s) on a slot with no material" % (name, bare))
        elif not any(material and "Outline" in material for material in used):
            problems.append("%s: no face wears an outline material (%s)" % (name, sorted(used)))
    if not rows:
        problems.append("no shelled part to ask")
    detail = "; ".join(problems) or "%d part(s), every face on a material that is an outline" % len(rows)
    return (not problems), detail


def judge_refused(status, message, modifiers_after):
    """Question 2: an unfixed mini is refused with a reason, and nothing was built on it."""
    problems = []
    if "CANCELLED" not in (status or []):
        problems.append("the operator returned %s" % (sorted(status) if status else "nothing",))
    if "Fix mini" not in (message or ""):
        problems.append("the message does not say to run Fix mini: %r" % (message or "")[:160])
    if modifiers_after:
        problems.append("%d modifier(s) were added anyway: %s" % (len(modifiers_after), sorted(modifiers_after)))
    detail = "; ".join(problems) or "refused, and the model is untouched"
    return (not problems), detail


def judge_same_shell(fixed, rebuilt):
    """Question 3: `Outlines` over a fixed mini refreshes the shell rather than stacking a second one."""
    problems = []
    if not fixed or not rebuilt:
        problems.append("a run shelled no part at all (%d then %d)" % (len(fixed), len(rebuilt)))
    if sorted(fixed) != sorted(rebuilt):
        problems.append("the parts differ: %s then %s" % (sorted(fixed), sorted(rebuilt)))
    stacked = sorted(name for name, count in rebuilt.items() if count != 1)
    if stacked:
        problems.append("a part carries more than one shell: %s" % stacked)
    detail = "; ".join(problems) or "%d part(s), one shell each, before and after" % len(rebuilt)
    return (not problems), detail


def judge_route_big(library_modifiers, mini_shelled):
    """Question 4: a full-size model kept the library's geometry group."""
    problems = []
    if not library_modifiers:
        problems.append("no modifier drawn from a shader library")
    if mini_shelled:
        problems.append("the chibi shell on a full-size model: %s" % sorted(mini_shelled))
    detail = "; ".join(problems) or "the library's group on %s" % sorted(library_modifiers)
    return (not problems), detail


# ---------------------------------------------------------------- Blender side


def addon_module():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".AddonOperators")


def model_info():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".ModelInfo")


def import_model(path):
    """Import one model and make its body the active mesh - what an operator sees when it is pressed."""
    P.blender_setup()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    return body


def split_by_materials():
    """`Fix mini`'s first step, so the parts the chibi shell keys off exist as objects."""
    bpy.ops.mmd_tools.separate_by_materials()
    parts = [obj for obj in bpy.context.selected_objects if obj.type == 'MESH']
    if parts:
        bpy.context.view_layer.objects.active = parts[0]
    return parts


def chibi_shells(parts):
    """`{object name: how many Mini Outline modifiers}` - the chibi mechanism, which a full-size model must not have."""
    found = {}
    for obj in parts:
        count = sum(1 for modifier in obj.modifiers if modifier.name == MINI_SHELL)
        if count:
            found[obj.name] = count
    return found


def realize_state(parts):
    """`{object name: "realized" or "not realized"}` for every part carrying the library's modifier."""
    found = {}
    for obj in parts:
        for modifier in obj.modifiers:
            group = getattr(modifier, "node_group", None)
            if group is None or modifier.name != BIG_MODIFIER:
                continue
            output = next((node for node in group.nodes if node.bl_idname == 'NodeGroupOutput'), None)
            source = output.inputs[0].links[0].from_node if output is not None and output.inputs[0].is_linked else None
            found[obj.name] = ("realized" if source is not None
                               and source.bl_idname == 'GeometryNodeRealizeInstances' else "not realized")
    return found


def judge_not_realized(states):
    """Question 4b: a freshly built shell is left as an instance - the trade this build ships.

    `Realize Instances` in front of the group output is what stops Blender 5.3 crashing when Edit Mode is entered with
    a UV editor open, and it makes the shell real geometry on every redraw: it costs more than the crash it prevents
    for anyone not on 5.3. `Umashader.REALIZE_OUTLINE_INSTANCES` is off, so a shell this build made must not carry the
    node - a file repaired with `Tools/fix_outline_realize_instances.py` does, and that is the user's choice, not this
    gate's model.
    """
    problems = []
    realized = sorted(name for name, state in states.items() if state == "realized")
    if realized:
        problems.append("realized on %s, and the switch is off" % realized)
    if not states:
        problems.append("no shelled part to ask")
    detail = "; ".join(problems) or "%d part(s) left as an instance" % len(states)
    return (not problems), detail


def mesh_attribute(obj, name):
    """The mesh attribute `name`, or None - `obj.data.attributes.get` is enough, wrapped so the call site reads."""
    return obj.data.attributes.get(name)


def weld_rows(parts):
    """Per shelled part: for its **thin** islands, how many opposed vertex pairs the welds still merge.

    An island is thin when half or more of its vertices have an opposed twin within the weld distance - a sheet with two
    sides rather than a solid. A *thick* island's opposed pairs (a hair tip, the two prongs of one point) are what the
    weld is for and are not counted. So the number here is precisely "the sheet's two sides were welded into one
    surface", which is the ribbon defect; and the groups and thresholds are read off the object, so a weld wired to the
    wrong group fails even if the classes were computed perfectly.
    """
    rows = []
    for obj in parts:
        shell = next((modifier for modifier in obj.modifiers if modifier.name == MINI_SHELL), None)
        if shell is None:
            continue
        route = { 'NODES': "nodes", 'SOLIDIFY': "solidify" }.get(shell.type, shell.type.lower())
        attributes = set()
        for attribute in (MINI_DIRECTION_ATTRIBUTE, MINI_WIDTH_ATTRIBUTE):
            if mesh_attribute(obj, attribute) is not None:
                attributes.add(attribute)
        groups, thresholds = {}, {}
        for name, distance in MINI_WELD_GROUPS:
            group = obj.vertex_groups.get(name)
            if group is not None:
                groups[group.index] = name
                thresholds[name] = distance
        mesh = obj.data
        vertices = mesh.vertices
        tree = mathutils_kdtree.KDTree(len(vertices))
        for vertex in vertices:
            tree.insert(vertex.co, vertex.index)
        tree.balance()

        parent = list(range(len(vertices)))

        def find(index):
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        for edge in mesh.edges:
            a, b = find(edge.vertices[0]), find(edge.vertices[1])
            if a != b:
                parent[a] = b

        def group_of(index):
            for element in vertices[index].groups:
                if element.group in groups:
                    return groups[element.group]
            return None

        total, hits, pairs = {}, {}, []
        for vertex in vertices:
            root = find(vertex.index)
            total[root] = total.get(root, 0) + 1
            opposed = False
            for _, other, _ in tree.find_range(vertex.co, MINI_WELD_DISTANCE):
                if other == vertex.index:
                    continue
                if vertices[other].normal.dot(vertex.normal) >= 0.0:
                    continue
                opposed = True
                if other > vertex.index:
                    pairs.append((vertex.index, other))
            if opposed:
                hits[root] = hits.get(root, 0) + 1
        thin = {root for root in total if hits.get(root, 0) / total[root] >= 0.5}

        paired = merged = 0
        for first, second in pairs:
            paired += 1
            gap = (vertices[first].co - vertices[second].co).length
            mine = group_of(first)
            if mine is None or mine != group_of(second):
                continue
            # Two vertices at the *same* point with opposed normals are exact duplicates, and merging those is what the
            # `C` weld is for. What must not merge is a pair with a real gap left between it - that is the sheet's
            # thickness, and closing it collapses the two sides into one surface.
            if gap <= MINI_WELD_TINY:
                continue
            if gap <= thresholds.get(mine, 0.0) and find(first) in thin:
                merged += 1
        rows.append((obj.name, route, paired, merged, sorted(groups.values()), sorted(attributes)))
    return rows


def shell_material_rows(parts, modifier_name):
    """Per part carrying `modifier_name`: which material each of its *faces* wears in the evaluated result.

    The faces, not the slot list: a part can hold the outline material in slot 0 and put every shell face on a slot
    that holds nothing, and only the faces say which one the renderer draws.
    """
    rows = []
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in parts:
        if not any(modifier.name == modifier_name for modifier in obj.modifiers):
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            names = [slot.material.name if slot.material else None for slot in evaluated.material_slots]
            used = {}
            for polygon in mesh.polygons:
                index = polygon.material_index
                name = names[index] if 0 <= index < len(names) else None
                used[name] = used.get(name, 0) + 1
        finally:
            evaluated.to_mesh_clear()
        rows.append((obj.name, used))
    return rows


def library_modifiers(parts):
    """Every modifier drawn from a **shader library** - the full-size mechanism, told from the chibi's own by the group.

    A geometry-nodes modifier is no longer library-only: a chibi's shell is a `NODES` modifier too, named `Mini Outline`
    and pointing at `Mini Outline Shell Dir`. The library's groups are the ones named after its own shells, so the test
    is the group's name and not the modifier's type.
    """
    found = []
    for obj in parts:
        for modifier in obj.modifiers:
            group = getattr(modifier, "node_group", None)
            if modifier.type == 'NODES' and group is not None and group.name.startswith("Uma Outline"):
                found.append("%s:%s" % (obj.name, modifier.name))
    return found


def sealed_stack():
    """The modifier stack of the sealed face copy, if one was made.

    Read over every mesh in the scene rather than over the model's parts: the copy is named `<face>_outline`, and a
    part list that filters those out would report the copy missing however well the build went.
    """
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or not obj.name.endswith("_outline"):
            continue
        names = [modifier.name for modifier in obj.modifiers]
        if names:
            return names
    return None


def run_outlines():
    """`bpy.ops.uma.apply_outlines`, with its refusal caught: an ERROR report raises in Python."""
    try:
        return bpy.ops.uma.apply_outlines(), ""
    except RuntimeError as error:
        return {"CANCELLED"}, str(error)


def parts_now():
    return [obj for obj in bpy.data.objects if obj.type == 'MESH' and not obj.name.endswith("_outline")]


def modifier_names():
    """Every modifier name on every mesh in the scene - what a press added is the difference of two of these."""
    return {modifier.name for obj in bpy.data.objects if obj.type == 'MESH' for modifier in obj.modifiers}


def verify_mini(path):
    """Questions 1, 2, 3 and 5 on one mini."""
    say("")
    say("== %s" % os.path.basename(path))

    # 2 first, on a model straight out of the importer: one object, every material, no _face0 among the names.
    import_model(path)
    before = modifier_names()
    status, message = run_outlines()
    added = [name for name in modifier_names() - before]
    ok, detail = judge_refused(status, message, added)
    check("an unfixed mini is refused, and says to run Fix mini", ok, detail)

    # 1: the parts Fix mini would have made, then the same press.
    import_model(path)
    split_by_materials()
    status, message = run_outlines()
    after = parts_now()
    shelled = chibi_shells(after)
    skipped = [name for name in shelled if any(key in name.lower() for key in MINI_SKIPPED)]
    ok, detail = judge_route_mini(shelled, skipped, library_modifiers(after), sealed_stack())
    check("the chibi's own shell went on the parts and not on the cards", ok, detail)
    check("the operator reported rather than refusing", "FINISHED" in status,
          "returned %s%s" % (sorted(status), (": " + message[:120]) if message else ""))

    # 1b: what the shell's *faces* wear. The library group's "nothing to cut" route put every one of a chibi's shell
    # faces on a slot holding no material, and a check of the slot list called that green while the outline drew white.
    ok, detail = judge_shell_material(shell_material_rows(after, MINI_SHELL))
    check("every face of the chibi's shell wears an outline material", ok, detail)

    # 1c: the weld must not join a sheet's two sides. One weld over everything did, and the shell bridged across
    # ribbons - the reported artifacts.
    ok, detail = judge_weld_partition(weld_rows(parts_now()))
    check("no weld group holds both sides of one sheet", ok, detail)
    # 5: the sealed copy's stack, which the routing must have left in the order the mask depends on.
    stack = sealed_stack()
    check("the sealed face copy's stack is Armature -> Mini Outline -> Shell Only",
          tuple(stack or ()) == SEALED_STACK, "%s" % (list(stack) if stack else "no sealed copy",))

    # 3: the flow the two buttons make - `Fix mini`, then `Outlines` - and a second `Outlines` refreshes that shell
    # instead of stacking a second one. `Fix mini` itself builds no shell, which is the split this gate keeps.
    import_model(path)
    try:
        bpy.ops.uma.fixmini()
    except RuntimeError as error:
        check("Fix mini runs on %s" % os.path.basename(path), False, str(error)[:160])
        return
    check("Fix mini leaves the outline to Outlines", not chibi_shells(parts_now()),
          "%s" % (sorted(chibi_shells(parts_now())),))
    try:
        bpy.ops.uma.apply_outlines()
    except RuntimeError as error:
        say("   apply_outlines after Fix mini: %s" % str(error)[:160])
    first = chibi_shells(parts_now())
    try:
        bpy.ops.uma.apply_outlines()
    except RuntimeError as error:
        say("   the second apply_outlines: %s" % str(error)[:160])
    rebuilt = chibi_shells(parts_now())
    ok, detail = judge_same_shell(first, rebuilt)
    check("a second Outlines refreshes the shell instead of stacking one", ok, detail)
    sealed_copies = [obj.name for obj in bpy.data.objects if obj.name.endswith("_outline") and obj.type == 'MESH']
    check("there is one sealed face copy after both presses", len(sealed_copies) == 1,
          "%d: %s" % (len(sealed_copies), sorted(sealed_copies)))


def verify_big(path):
    """Question 4: the full-size route is untouched - the library's group, its material and its instances."""
    say("")
    say("== %s (full-size)" % os.path.basename(path))
    import_model(path)
    status, message = run_outlines()
    after = parts_now()
    ok, detail = judge_route_big(library_modifiers(after), chibi_shells(after))
    check("%s keeps the library's geometry group" % os.path.basename(path), ok, detail)
    check("the full-size run finished", "FINISHED" in status,
          "returned %s%s" % (sorted(status), (": " + message[:120]) if message else ""))

    ok, detail = judge_shell_material(shell_material_rows(after, BIG_MODIFIER))
    check("every face of the full-size shell wears an outline material", ok, detail)

    ok, detail = judge_not_realized(realize_state(after))
    check("the shell is left as an instance, since realizing costs more than the crash it prevents", ok, detail)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    out = None
    if "--out" in argv:
        index = argv.index("--out")
        out = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    bigs = []
    while "--big" in argv:
        index = argv.index("--big")
        bigs += [argv[index + 1]]
        argv = argv[:index] + argv[index + 2:]
    minis = P.models([value for value in argv if not value.startswith("--")])
    bigs = P.models(bigs)
    if not minis:
        say("no mini given: name a mini .pmx, or the folder holding them")
        return 1

    say("=" * 100)
    say("%d mini(s), %d full-size model(s)" % (len(minis), len(bigs)))
    for path in minis:
        verify_mini(path)
    for path in bigs:
        verify_big(path)

    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
    else:
        say("RESULT: PASS - %d check(s), 0 failure(s)" % total)
    # Written after the verdict is said, so a saved run carries the answer it reached - a failing one too.
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(STATE["lines"]) + "\n")
        say("the run is in %s" % out)
    return 1 if STATE["failures"] else 0


# ------------------------------------------------------------------- selftest


def selftest():
    """Each judgement, given a case it has to reject. No Blender, no model."""
    say("=" * 100)
    say("selftest: the judgements on synthetic shells")
    stack = list(SEALED_STACK)

    ok, _ = judge_route_mini(["a_bdy"], [], [], stack)
    check("a body shelled by the chibi outline, no card, face sealed passes", ok)
    ok, _ = judge_route_mini([], [], [], stack)
    check("nothing shelled fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], ["a_eye"], [], stack)
    check("a shell on a flat card fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], [], ["a_bdy:Uma Outlines"], stack)
    check("a library group on a mini fails - the route whose shell draws white", not ok)
    ok, _ = judge_route_mini(["a_bdy"], [], [], None)
    check("no sealed face copy fails", not ok)
    ok, _ = judge_route_mini(["a_bdy"], [], [], ["Mini Outline", "Armature", "Mini Outline Shell Only"])
    check("a sealed copy whose stack is in another order fails", not ok)

    ok, _ = judge_weld_partition([("a_bdy", "solidify", 40, 0, ["Mini Outline Weld", "Mini Outline Weld B"], [])])
    check("a solidify shell whose weld keeps the two sides apart passes", ok)
    ok, detail = judge_weld_partition([("a_bdy", "solidify", 40, 3, ["Mini Outline Weld"], [])])
    check("a sheet merged into one surface fails - the ribbon defect", not ok, detail)
    ok, _ = judge_weld_partition([("a_bdy", "solidify", 0, 0, [], [])])
    check("a solidify shell with no weld at all fails", not ok)
    ok, _ = judge_weld_partition([("a_bdy", "nodes", 40, 0, [], ["mini_outline_dir", "mini_outline_width"])])
    check("a direction shell with both attributes and no weld passes", ok)
    ok, detail = judge_weld_partition([("a_bdy", "nodes", 0, 0, [], ["mini_outline_dir"])])
    check("a direction shell missing its width attribute fails", not ok, detail)
    ok, _ = judge_weld_partition([])
    check("no shelled part to ask fails rather than passing vacuously", not ok)

    # The check a slot list cannot make: the material is in the list and the faces are somewhere else.
    ok, _ = judge_shell_material([("a_bdy", {"mtl_bdy": 500, "Mini Outline Material": 500})])
    check("a shell whose faces wear an outline material passes", ok)
    ok, detail = judge_shell_material([("a_bdy", {"mtl_bdy": 500, None: 500})])
    check("faces on a slot holding no material fail - the white outline a slot list calls green", not ok,
          detail)
    ok, _ = judge_shell_material([("a_bdy", {"mtl_bdy": 1000})])
    check("faces wearing only the body material fail", not ok)
    ok, _ = judge_shell_material([])
    check("no shelled part to ask fails rather than passing vacuously", not ok)

    ok, _ = judge_refused({"CANCELLED"}, "Run \"Fix mini umamusume model\" first", [])
    check("a refusal naming Fix mini passes", ok)
    ok, _ = judge_refused({"FINISHED"}, "Run \"Fix mini\" first", [])
    check("an unfixed mini that was shelled anyway fails", not ok)
    ok, _ = judge_refused({"CANCELLED"}, "no shader manifest", [])
    check("a refusal for the wrong reason fails", not ok)
    ok, _ = judge_refused({"CANCELLED"}, "Run \"Fix mini\" first", [MINI_SHELL])
    check("a refusal that added a modifier anyway fails", not ok)

    ok, _ = judge_same_shell({"a_bdy": 1, "a_hair": 1}, {"a_bdy": 1, "a_hair": 1})
    check("the same parts once each before and after passes", ok)
    ok, _ = judge_same_shell({"a_bdy": 1}, {"a_bdy": 2})
    check("a second shell stacked on one part fails", not ok)
    ok, _ = judge_same_shell({"a_bdy": 1}, {})
    check("a re-run that shelled nothing fails", not ok)
    ok, _ = judge_same_shell({"a_bdy": 1}, {"a_bdy": 1, "a_leg": 1})
    check("a re-run that shelled a new part fails", not ok)

    ok, _ = judge_route_big(["a_bdy:Uma Outlines"], {})
    check("a full-size model with the library's group passes", ok)
    ok, _ = judge_route_big([], {})
    check("a full-size model with no shell fails", not ok)
    ok, _ = judge_route_big(["a_bdy:Uma Outlines"], {"a_bdy": 1})
    check("the chibi shell on a full-size model fails", not ok)

    ok, _ = judge_not_realized({"a_bdy": "not realized"})
    check("a shell left as an instance passes", ok)
    ok, detail = judge_not_realized({"a_bdy": "realized"})
    check("a realized shell fails, because the switch that makes it is off", not ok, detail)
    ok, _ = judge_not_realized({})
    check("no shelled part to ask fails rather than passing vacuously", not ok)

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
