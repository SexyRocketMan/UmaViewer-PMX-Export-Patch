"""Does "Fix mini" delete the eye rings of *any* mini export, or only of the one its index list was written against?

    blender --background --factory-startup --python Tools/verify_mini_uma.py -- <mini.pmx> [more ...] \\
        [--big <full-size.pmx>] [--out report.txt]
    python Tools/verify_mini_uma.py --selftest

`uma.fixmini` deletes two rings of eye geometry - 50 vertices - out of the mini face's `face0` material. Which vertices
those are is a property of the atlas, not of the file: the same character exported twice lists its face0 vertices in
another order, so the fifty indices the pre-fix code carried point at other vertices, and the run deletes 45 vertices
that are not the rings while leaving 45 ring vertices behind (measured on `special_week_スペシャルドリーマー.pmx`
with its vertex order shuffled - `Tools/probe_mini_uma.py --permute`).

So this gate asks four questions of every model it is given, and each of them can say no:

1. the add-on's ring table is the probe's (both fifty u/v pairs, in the same order);
2. the deletion the add-on plans on the shipped mesh is the fifty ring vertices and nothing else;
3. the same holds after the mesh's vertex order is shuffled, and it is the same fifty *vertices* by atlas place;
4. on `bpy.ops.uma.fixmini` run over the shuffled model, the rings are gone from the result and every other face0
   vertex is still there - the eyes open without the face losing anything else.

The residue twin (`Tools/probe_mini_uma.py --residue`) is measured too: a copy of the mouth's own geometry under the
`face0` material is mouth residue and has to go, and in a 532-vertex face0 nothing qualifies.

`--big` checks the guard: a model with no `_face0` part is refused with a report instead of losing fifty vertices to a
list written for a face it does not have.

The four steps that follow the deletion are read back the same way - the eye split, the face selector's own
`Type` per material, the welded shell on every part and its absence on the cards that must not have one, the
sealed face copy's modifier stack, and the refusal of a second run.

Exit 1 on any failure. `--selftest` proves the four judgements can each go red, on synthetic numbers, without Blender.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"

try:
    import bpy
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
# The four questions above, as functions of numbers, so `--selftest` can feed each one a case it has to reject.


def judge_table(addon_uvs, probe_uvs):
    """Question 1: the add-on and the probe carry the same fifty pairs."""
    if addon_uvs is None:
        return False, "the add-on has no FIXMINI_EYE_RING_UVS"
    if len(addon_uvs) != len(probe_uvs):
        return False, "%d pairs in the add-on, %d in the probe" % (len(addon_uvs), len(probe_uvs))
    off = [index for index, (left, right) in enumerate(zip(addon_uvs, probe_uvs))
           if abs(left[0] - right[0]) > 1e-9 or abs(left[1] - right[1]) > 1e-9]
    return not off, "%d pair(s) differ, first at %s" % (len(off), off[:3]) if off else "fifty pairs, the same"


def judge_plan(named, found, residue, residue_allowed=0):
    """Question 2: the plan is exactly the named rings, plus no residue on a face that carries none."""
    if found is None:
        return False, "the add-on plans no deletion at all (no face0_verts_to_delete)"
    if found != named:
        return False, "%d ring vertices found of %d named" % (found, named)
    if residue > residue_allowed:
        return False, "%d residue vertices on a face that should carry %d" % (residue, residue_allowed)
    return True, "%d of %d ring vertices, %d residue" % (found, named, residue)


def judge_permuted(positions_before, positions_after, named):
    """Question 3: the same vertices by atlas place after the order changed - not merely fifty of them."""
    if len(positions_after) != len(positions_before):
        return False, "%d vertices after the shuffle against %d before" % (len(positions_after), len(positions_before))
    missed = positions_before - positions_after
    if missed:
        return False, "%d of the named rings moved out of the selection" % len(missed)
    return len(positions_after) == named, "%d of %d vertices, the same places" % (len(positions_after), named)


def judge_outcome(ring_survived, other_lost, named):
    """Question 4: the rings are gone and nothing else went with them."""
    if ring_survived:
        return False, "%d of the %d ring vertices survived the operator" % (ring_survived, named)
    if other_lost:
        return False, "%d face0 vertices that are not ring vertices were deleted" % other_lost
    return True, "the %d rings gone, every other face0 vertex kept" % named


#: What the gate holds the add-on to, written out here rather than imported from it: a modifier or a socket renamed
#: in the add-on has to fail this gate, not quietly redefine it.
SELECTOR_GROUP = "MiniUma Face Selector"
SELECTOR_TYPES = (("_eye", 1), ("_mouth", 2), ("_mayu", 3))
SHELL = "Mini Outline"
WELD = "Mini Outline Weld"
SHELL_WANTED = ("_bdy", "_hair", "_tail")
SHELL_SKIPPED = ("_eye", "_mayu", "_cheek")
SEALED_STACK = ("Armature", "Mini Outline", "Mini Outline Shell Only")


def judge_eye_split(left, right, left_materials, right_materials):
    """One eye object per side, and a material per side that the other does not share.

    Two objects wearing the same material is the state that makes one eye's texture the other's: the split exists so
    the sides can be painted apart, and it has not happened if the materials are still shared.
    """
    problems = []
    if not left or not right or left == right:
        problems.append("expected an _L and an _R eye object, saw %r / %r" % (left, right))
    if not left_materials or not right_materials:
        problems.append("a side carries no material at all")
    shared = sorted(set(left_materials) & set(right_materials))
    if shared:
        problems.append("both sides wear %s" % shared)
    detail = "; ".join(problems) or "%r %s / %r %s" % (left, left_materials, right, right_materials)
    return (not problems), detail


def judge_selector(rows, expectation):
    """Every material that was given a selector says what it is, and each expected kind is claimed by something.

    `rows` is `[(material name, [Type values the group carries])]`. The value is the whole point of the classifier, so
    a selector wired in with the wrong `Type` - or two of them on one material - is a failure, not a detail.
    """
    problems = []
    if not rows:
        problems.append("no material carries a %s" % SELECTOR_GROUP)
    claimed = set()
    for material, values in rows:
        kind = next((value for key, value in expectation if key in material), None)
        if kind is None:
            continue
        claimed.add(kind)
        if len(values) != 1 or values[0] != kind:
            problems.append("%s carries %s, expected one selector saying %r" % (material, values, kind))
    missing = sorted({value for _key, value in expectation} - claimed)
    if missing:
        problems.append("nothing claims %s, so that part is not classified" % missing)
    detail = "; ".join(problems) or "%d material(s), kinds %s" % (len(rows), sorted(claimed))
    return (not problems), detail


def judge_shell(unshelled, unwelded, skipped, sealed):
    """The outline is on every part that should have one, welded, absent where it must be, and sealed on the face.

    The weld is the half that decides whether the line closes at a tip: `Solidify` pushes each vertex along its own
    normal, so a tip the export split into several vertices forks into one prong per vertex unless it is welded first.
    A shell with nothing in front of it is therefore a failure even though the shell is there.
    """
    problems = []
    if unshelled:
        problems.append("no shell on %s" % sorted(unshelled))
    if unwelded:
        problems.append("no weld in front of the shell on %s" % sorted(unwelded))
    if skipped:
        problems.append("a shell on a part that must have none: %s" % sorted(skipped))
    if not sealed:
        problems.append("no sealed face outline object")
    elif tuple(sealed) != SEALED_STACK:
        problems.append("the sealed face copy's stack is %s" % (list(sealed),))
    detail = "; ".join(problems) or "shelled %d part(s) welded, sealed face %s" % (
        len(SHELL_WANTED) - len(unshelled), list(sealed))
    return (not problems), detail


def judge_refusal(status):
    """A second run over a model that has already been fixed is refused, not attempted."""
    ok = "CANCELLED" in status
    return ok, "the operator returned %s" % (sorted(status) or "nothing",)

# ---------------------------------------------------------------- Blender side


def parts_of(path):
    """Import one model and split it by material, the way `FixMini.execute` starts."""
    return P.imported_parts(path)


def addon_module():
    import importlib
    return importlib.import_module(ADDON + "." + OPERATORS + ".AddonOperators")


def plan_positions(operators, face_obj, mouth_obj, apply_permutation=None):
    """Ask the add-on's own planner what it would delete, as `(ring places, residue places, count)`.

    An add-on without a planner answers `(set(), set(), None)`, so the gate reports the absence as a failure rather
    than dying on it - the pre-fix code has no function to ask.
    """
    import bmesh
    planner = getattr(operators, "face0_verts_to_delete", None)
    if planner is None:
        return set(), set(), None
    if apply_permutation is not None:
        P.permute_vertex_order(face_obj, seed=apply_permutation)
    mesh = face_obj.data
    face_materials = {index for index, material in enumerate(mesh.materials)
                      if material and "face0" in material.name}
    matrix = face_obj.matrix_world.inverted() @ mouth_obj.matrix_world
    mouth_points = [matrix @ vertex.co for vertex in mouth_obj.data.vertices]
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    eye_ring, residue = planner(bm, face_materials, mouth_points)
    rings = {tuple(round(value, 5) for value in (face_obj.matrix_world @ vert.co)) for vert in eye_ring}
    others = {tuple(round(value, 5) for value in (face_obj.matrix_world @ vert.co)) for vert in residue}
    bm.free()
    return rings, others, len(eye_ring)


def count_lost(expected, survivors, tolerance=1e-4):
    """How many of `expected` have no surviving vertex within `tolerance`.

    A merge at 1e-4 keeps one of two coincident vertices, so the place the other one had disappears from a set of
    exact positions - which is why this is a distance test rather than set subtraction.
    """
    import mathutils
    tree = mathutils.kdtree.KDTree(len(survivors))
    for index, place in enumerate(survivors):
        tree.insert(mathutils.Vector(place), index)
    tree.balance()
    lost = 0
    for place in expected:
        found = tree.find(mathutils.Vector(place))
        if found[2] is None or found[2] > tolerance:
            lost += 1
    return lost


def count_present(expected, survivors, tolerance=1e-4):
    """How many of `expected` still have a vertex within `tolerance`."""
    return len(expected) - count_lost(expected, survivors, tolerance)


def joined_face(path, permute=False, residue=False):
    """Import, split by material, drop the loose mouth piece and join the eyes into face0 - `fixnormal`'s first half."""
    import bmesh
    parts = parts_of(path)
    mouth = next((obj for obj in parts if "_mouth" in obj.name), None)
    eyes = [obj for obj in parts if "_eye" in obj.name]
    face0 = next((obj for obj in parts if "_face0" in obj.name), None)
    if face0 is None or mouth is None:
        return None
    for obj in bpy.data.objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = mouth
    mouth.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE')
    bpy.ops.object.mode_set(mode='OBJECT')
    dropped = bpy.context.selected_objects[-1]
    kept = [obj for obj in bpy.context.selected_objects if obj is not dropped]
    bpy.data.objects.remove(dropped, do_unlink=True)
    for obj in bpy.data.objects:
        obj.select_set(False)
    for obj in eyes + [face0]:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = face0
    bpy.ops.object.join()
    face_obj = bpy.context.active_object
    if permute:
        P.permute_vertex_order(face_obj, seed=11)
    if residue:
        P.add_mouth_residue(face_obj, kept[0])
    return face_obj, kept[0]


def verify_model(path, operators):
    """The four questions on one model, plus the two twins."""
    say("")
    say("== %s" % os.path.basename(path))
    named = len(P.EYE_RING_UVS)
    built = joined_face(path)
    if built is None:
        say("   no _face0/_mouth material - not a mini, nothing to check")
        return
    face_obj, mouth_obj = built
    rings, residue, count = plan_positions(operators, face_obj, mouth_obj)
    ok, detail = judge_plan(named, count, len(residue))
    check("the shipped mesh plans the %d ring vertices and no residue" % named, ok, detail)

    built = joined_face(path, permute=True, residue=True)
    if built is not None:
        shuffled_face, shuffled_mouth = built
        rings_after, residue_after, count_after = plan_positions(operators, shuffled_face, shuffled_mouth)
        ok, detail = judge_permuted(rings, rings_after, named)
        check("a shuffled vertex order plans the same %d vertices" % named, ok, detail)
        check("the mouth residue is planned as well as the rings",
              len(residue_after) >= 1 and not (residue_after & rings_after),
              "%d residue vertices in a face0 that carries a copy of the mouth" % len(residue_after))


def verify_operator(path):
    """Question 4, end to end: run `uma.fixmini` over a model whose vertex order is not the one the list was written for."""
    named = len(P.EYE_RING_UVS)
    say("")
    say("== the operator on %s, vertex order shuffled" % os.path.basename(path))
    body = P.import_body(path)
    mesh = body.data
    face_indices = {index for index, material in enumerate(mesh.materials)
                    if material and "face0" in material.name}
    if not face_indices:
        say("   no face0 material - not a mini, nothing to check")
        return
    # the ring places and the rest of the face's own places, read off the atlas before anything moves
    uvs = mesh.uv_layers.active.data
    ring_positions = set()
    face_positions = set()
    for polygon in mesh.polygons:
        if polygon.material_index not in face_indices:
            continue
        for corner, loop in enumerate(range(polygon.loop_start, polygon.loop_start + polygon.loop_total)):
            uv = uvs[loop].uv
            place = tuple(round(value, 5)
                          for value in (body.matrix_world @ mesh.vertices[polygon.vertices[corner]].co))
            face_positions.add(place)
            if any(abs(uv[0] - pair[0]) <= P.UV_TOLERANCE and abs(uv[1] - pair[1]) <= P.UV_TOLERANCE
                   for pair in P.EYE_RING_UVS):
                ring_positions.add(place)
    other_positions = face_positions - ring_positions

    P.permute_vertex_order(body, seed=11)
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.uma.fixmini()
    survivors = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    after = set()
    for obj in survivors:
        after |= {tuple(round(value, 5) for value in (obj.matrix_world @ vertex.co))
                 for vertex in obj.data.vertices}
    ring_survived = count_present(ring_positions, after)
    other_lost = count_lost(other_positions, after)
    ok, detail = judge_outcome(ring_survived, other_lost, len(ring_positions))
    check("the eye rings are gone after the operator ran, and nothing else went with them", ok, detail)

    # --- the four steps that follow the deletion --------------------------------------------------
    eyes = sorted(obj.name for obj in bpy.data.objects if obj.type == 'MESH' and "_eye" in obj.name.lower())

    def slot_materials(name):
        obj = bpy.data.objects.get(name)
        if obj is None:
            return []
        return sorted({slot.material.name for slot in obj.material_slots if slot.material is not None})

    left = next((name for name in eyes if name.endswith("_L")), "")
    right = next((name for name in eyes if name.endswith("_R")), "")
    ok, detail = judge_eye_split(left, right, slot_materials(left), slot_materials(right))
    check("each eye is an object of its own, with a material the other does not wear", ok, detail)

    rows = []
    for material in bpy.data.materials:
        if material.node_tree is None:
            continue
        values = []
        for node in material.node_tree.nodes:
            if node.type == 'GROUP' and node.node_tree is not None \
                    and node.node_tree.name.startswith(SELECTOR_GROUP):
                values += [socket.default_value for socket in node.inputs
                           if "Type" in socket.name and not socket.is_linked]
        if values:
            rows.append((material.name, values))
    ok, detail = judge_selector(rows, SELECTOR_TYPES)
    check("every face material says which part it is", ok, detail)

    unshelled, unwelded, skipped_with_shell, sealed = [], [], [], None
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or not obj.data.materials:
            continue
        names = [modifier.name for modifier in obj.modifiers]
        lower = obj.name.lower()
        if SHELL not in names:
            if not lower.endswith("_outline") and any(key in lower for key in SHELL_WANTED):
                unshelled.append(obj.name)
            continue
        if lower.endswith("_outline"):
            sealed = names
            continue
        index = names.index(SHELL)
        if index == 0 or names[index - 1] != WELD:
            unwelded.append(obj.name)
        if any(key in lower for key in SHELL_SKIPPED):
            skipped_with_shell.append(obj.name)
    ok, detail = judge_shell(unshelled, unwelded, skipped_with_shell, sealed)
    check("every part has a welded outline, and the cards that must not have one do not", ok, detail)

    body = max([obj for obj in bpy.data.objects if obj.type == 'MESH'], key=lambda item: len(item.data.vertices))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    ok, detail = judge_refusal(set(bpy.ops.uma.fixmini()))
    check("a second run over the fixed model is refused", ok, detail)


def verify_big(path):
    """The guard: a model with no `_face0` part is refused rather than edited."""
    say("")
    say("== %s is not a mini" % os.path.basename(path))
    parts = parts_of(path)
    if not parts:
        say("   this model has no mesh to operate on")
        return
    if any("_face0" in obj.name for obj in parts):
        say("   this model does have a _face0 part, so it is not the non-mini case")
        return
    for obj in bpy.data.objects:
        obj.select_set(False)
    parts[0].select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    before = sum(len(obj.data.vertices) for obj in parts)
    # an ERROR report makes `bpy.ops` raise in Python, so the refusal arrives as an exception carrying its own message
    try:
        message = "returned %s" % sorted(bpy.ops.uma.fixmini())
    except RuntimeError as error:
        message = str(error)
    after = sum(len(obj.data.vertices) for obj in bpy.data.objects if obj.type == 'MESH')
    ok = after == before and "Not a mini umamusume model" in message
    check("a model with no _face0 part is refused, and says why, instead of losing vertices", ok,
          "%d vertices before and %d after; the operator said %r" % (before, after, message[:120]))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    big = None
    if "--big" in argv:
        index = argv.index("--big")
        big = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    targets = [value for value in argv if not value.startswith("--")]
    paths = P.models(targets)
    minis = []
    for path in paths:
        info = P.analyse(path)
        if info is not None:
            minis.append(path)
    if not minis:
        say("no mini among %d file(s): give a .pmx with a face0 material" % len(paths))
        return 1

    operators = addon_module()
    say("=" * 100)
    say("%d mini model(s); the add-on's ring table and the probe's" % len(minis))
    ok, detail = judge_table(getattr(operators, "FIXMINI_EYE_RING_UVS", None), P.EYE_RING_UVS)
    check("the add-on and the probe carry the same fifty ring pairs", ok, detail)

    for path in minis:
        verify_model(path, operators)
    for path in minis:
        verify_operator(path)
    if big:
        verify_big(big)

    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("RESULT: PASS - %d check(s), 0 failure(s)" % total)
    return 0


# ------------------------------------------------------------------- selftest


def selftest():
    """Each judgement, given a case it has to reject. No Blender, no model."""
    say("=" * 100)
    say("selftest: the judgements on synthetic numbers")
    named = len(P.EYE_RING_UVS)

    ok, _ = judge_table(list(P.EYE_RING_UVS), P.EYE_RING_UVS)
    check("a table equal to the probe's passes", ok)
    ok, _ = judge_table(None, P.EYE_RING_UVS)
    check("an add-on with no ring table fails", not ok)
    ok, _ = judge_table(list(P.EYE_RING_UVS)[:-1], P.EYE_RING_UVS)
    check("a table of 49 pairs fails", not ok)
    moved = list(P.EYE_RING_UVS)
    moved[0] = (moved[0][0] + 0.01, moved[0][1])
    ok, _ = judge_table(moved, P.EYE_RING_UVS)
    check("a table with one pair moved fails", not ok)

    ok, _ = judge_plan(named, named, 0)
    check("fifty of fifty and no residue passes", ok)
    ok, _ = judge_plan(named, None, 0)
    check("an add-on that plans nothing fails", not ok)
    ok, _ = judge_plan(named, 49, 0)
    check("49 of 50 named rings fails", not ok)
    ok, _ = judge_plan(named, named, 24)
    check("24 residue vertices on a face that carries none fails", not ok)

    places = {"p%d" % index for index in range(named)}
    ok, _ = judge_permuted(places, set(places), named)
    check("the same places after a shuffle passes", ok)
    ok, _ = judge_permuted(places, {"q%d" % index for index in range(named)}, named)
    check("fifty places that are not the same ones fails", not ok)
    ok, _ = judge_permuted(places, set(list(places)[:5]) | {"q%d" % index for index in range(45)}, named)
    check("45 of the rings replaced by other vertices fails", not ok)

    ok, _ = judge_outcome(0, 0, named)
    check("no ring survived and nothing else lost passes", ok)
    ok, _ = judge_outcome(45, 0, named)
    check("45 ring vertices surviving fails", not ok)
    ok, _ = judge_outcome(0, 45, named)
    check("45 other vertices lost fails", not ok)

    ok, _ = judge_eye_split("a_eye_L", "a_eye_R", ["eye_L"], ["eye_R"])
    check("a split eye with a material per side passes", ok)
    ok, _ = judge_eye_split("a_eye", "", ["eye"], [])
    check("one eye object and no second side fails", not ok)
    ok, _ = judge_eye_split("a_eye_L", "a_eye_R", ["eye"], ["eye"])
    check("two sides sharing one material fails", not ok)

    ok, _ = judge_selector([("m_eye", [1]), ("m_mouth", [2]), ("m_mayu_l", [3])], SELECTOR_TYPES)
    check("one selector per material, each with its own type, passes", ok)
    ok, _ = judge_selector([], SELECTOR_TYPES)
    check("no selector anywhere fails", not ok)
    ok, _ = judge_selector([("m_eye", [2]), ("m_mouth", [2]), ("m_mayu_l", [3])], SELECTOR_TYPES)
    check("a mouth type on an eye material fails", not ok)
    ok, _ = judge_selector([("m_eye", [1, 1]), ("m_mouth", [2]), ("m_mayu_l", [3])], SELECTOR_TYPES)
    check("two selectors stacked on one material fails", not ok)
    ok, _ = judge_selector([("m_eye", [1]), ("m_mouth", [2])], SELECTOR_TYPES)
    check("no material classified as brows fails", not ok)

    ok, _ = judge_shell([], [], [], ["Armature", "Mini Outline", "Mini Outline Shell Only"])
    check("every part welded and the face sealed passes", ok)
    ok, _ = judge_shell(["003_mtl_bdy"], [], [], list(SEALED_STACK))
    check("a body with no shell fails", not ok)
    ok, _ = judge_shell([], ["003_mtl_bdy"], [], list(SEALED_STACK))
    check("a shell with no weld in front of it fails", not ok)
    ok, _ = judge_shell([], [], ["006_mtl_eye_L"], list(SEALED_STACK))
    check("a shell on an eye fails", not ok)
    ok, _ = judge_shell([], [], [], None)
    check("no sealed face outline fails", not ok)
    ok, _ = judge_shell([], [], [], ["Mini Outline", "Armature"])
    check("a sealed copy whose stack is in another order fails", not ok)

    ok, _ = judge_refusal({"CANCELLED"})
    check("a refused second run passes", ok)
    ok, _ = judge_refusal({"FINISHED"})
    check("a second run that ran anyway fails", not ok)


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
