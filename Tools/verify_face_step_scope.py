"""Does `Shading` one model leave the other models in the file alone?

    blender --background --factory-startup --python Tools/verify_face_step_scope.py -- <big.pmx> <mini.pmx> [--out r.txt]
    python Tools/verify_face_step_scope.py --selftest

`Shading` runs the face-normal step, and that step resolved its targets from `context.scene.objects` - every mesh in
the file. So shading a full-size model also split a chibi's face into `<mesh>_face` and `<mesh>_face_normals_static`
and took the eye ring polygons out of its body, which left the chibi with no object named `_eye` or `_face0`:

    the chibi after that shading run: 3 mesh(es) under '1062_Matikanetannhauser'
      1062_Matikanetannhauser_mesh                     27668 poly   (the face and eyes gone)
      1062_Matikanetannhauser_mesh_face                 1262 poly
      1062_Matikanetannhauser_mesh_face_normals_static  1262 poly

`Fix mini` then separated those three objects by material and refused, because the face and eye polygons came back
named after the *object* - `000_1062_Matikanetannhauser_mesh_face` - rather than after a material. The run is scoped
to the character's own meshes now, and this asks for that with a model nobody touched as the witness.

Four checks, each able to say no:

1. the full-size model really was shaded, so the run under test happened at all;
2. the chibi is **one mesh, the polygon count it arrived with**, and no `_face`/`_normals_static` object appeared;
3. a `Fix mini` afterwards **finishes** and leaves `_eye`/`_face0` parts;
4. the measurement can fail: the same judgement, fed a model the step did split, has to reject it.

Exit 1 on any failure. `--selftest` runs check 4's judgements on synthetic states, without Blender.
"""
import os
import sys

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"

try:
    import bpy
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

STATE = {"failures": [], "lines": []}

#: What the face step names the pieces it makes: `FaceNormals.FACE_SUFFIX` and its static donor.
FACE_PIECES = ("_face", "_normals_static")


def say(text=""):
    STATE["lines"].append(text)
    print(text)


def check(label, ok, detail=""):
    STATE["checks"] = STATE.get("checks", 0) + 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


def judge_untouched(before, after):
    """Check 2: the model nobody shaded is the mesh it arrived as.

    `before` and `after` are `[(mesh name, polygon count)]`. A split shows up as more meshes and a smaller body, and
    either alone is the failure - a second mesh with the same total polygons is still the face step acting on it.
    """
    problems = []
    if not before:
        problems.append("the witness model was not there to begin with")
    if len(after) != len(before):
        problems.append("%d mesh(es) before, %d after: %s" % (len(before), len(after), [name for name, _ in after]))
    before_counts = dict(before)
    for name, count in after:
        if name in before_counts and count != before_counts[name]:
            problems.append("%s: %d polygon(s), was %d" % (name, count, before_counts[name]))
    added = [name for name, _ in after if name not in dict(before)]
    if added:
        problems.append("mesh(es) appeared: %s" % added)
    detail = "; ".join(problems) or "%d mesh(es), %s polygon(s), unchanged" % (
        len(after), sum(count for _, count in after))
    return (not problems), detail


def judge_fixed(parts):
    """Check 3: after `Fix mini` the parts carry the names the rest of the chibi route keys off."""
    problems = []
    if not parts:
        problems.append("no part at all after the run")
    for part in ("_eye", "_face0"):
        if not any(part in name for name in parts):
            problems.append("nothing is named %s: %s" % (part, sorted(parts)))
    detail = "; ".join(problems) or "%d part(s), %s among them" % (
        len(parts), ", ".join(sorted(name for name in parts if "_eye" in name or "_face0" in name)))
    return (not problems), detail


# ---------------------------------------------------------------- Blender side


def import_model(path):
    """Import a model and return its meshes, with the largest active - what an operator sees when it is pressed."""
    before = set(bpy.data.objects)
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    return [obj for obj in bpy.data.objects if obj not in before and obj.type == 'MESH']


def root_of(obj):
    while obj.parent is not None:
        obj = obj.parent
    return obj


def meshes_under(root):
    found, stack = [], [root]
    while stack:
        obj = stack.pop()
        if obj.type == 'MESH':
            found.append(obj)
        stack.extend(obj.children)
    return found


def census(root):
    """`[(name, polygon count)]` for the meshes under a root, which is what a split changes."""
    return [(obj.name, len(obj.data.polygons)) for obj in sorted(meshes_under(root), key=lambda item: item.name)]


def select_only(objects):
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    if objects:
        bpy.context.view_layer.objects.active = objects[0]


def shaded(meshes):
    """Whether the run left a shader copy on this model - "" we shaded something" is not a self-evident fact."""
    for obj in meshes:
        for slot in obj.material_slots:
            if slot.material is not None and slot.material.get("uma_shader_source"):
                return True
    return False


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    out = None
    if "--out" in argv:
        index = argv.index("--out")
        out = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    paths = [value for value in argv if not value.startswith("--")]
    if len(paths) < 2:
        say("name a full-size model and a mini, in that order")
        return 2
    big_path, mini_path = paths[0], paths[1]

    say("=" * 100)
    import addon_utils
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)

    big = import_model(big_path)
    mini = import_model(mini_path)
    if not big or not mini:
        say("STOP an import produced no mesh")
        return 2
    mini_root = root_of(mini[0])
    before = census(mini_root)
    say("")
    say("== %s; the witness is %s (%d mesh(es), %d polygon(s))"
        % (os.path.basename(big_path), mini_root.name, len(before), sum(count for _, count in before)))

    select_only(big)
    try:
        status = bpy.ops.uma.apply_shading_with_outlines()
    except RuntimeError as error:
        say("   Shading raised: %s" % str(error)[:200])
        status = {"CANCELLED"}
    check("the full-size model was shaded, so the run happened", "FINISHED" in status and shaded(big),
          "returned %s, shader copies %s" % (sorted(status), "present" if shaded(big) else "absent"))

    after = census(mini_root)
    ok, detail = judge_untouched(before, after)
    check("the chibi is the one mesh it arrived as", ok, detail)

    parts = sorted(obj.name for obj in meshes_under(mini_root))
    if len(parts) == len(before):
        select_only([meshes_under(mini_root)[0]])
        try:
            fixed = bpy.ops.uma.fixmini()
        except RuntimeError as error:
            say("   Fix mini raised: %s" % str(error)[:200])
            fixed = {"CANCELLED"}
        ok, detail = judge_fixed(sorted(obj.name for obj in meshes_under(mini_root)))
        check("Fix mini still runs on it afterwards", "FINISHED" in fixed and ok,
              "%s; %s" % (sorted(fixed), detail))
    else:
        check("Fix mini still runs on it afterwards", False,
              "refused to try: the chibi is already %d mesh(es)" % len(parts))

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
    """The judgements, each given a case it has to reject. No Blender, no model."""
    say("=" * 100)
    say("selftest: the judgements on synthetic states")

    ok, _ = judge_untouched([("mini_mesh", 28930)], [("mini_mesh", 28930)])
    check("the same one mesh passes", ok)
    ok, detail = judge_untouched([("mini_mesh", 28930)],
                                 [("mini_mesh", 27668), ("mini_mesh_face", 1262),
                                  ("mini_mesh_face_normals_static", 1262)])
    check("a chibi split into a face and a donor fails", not ok, detail)
    ok, _ = judge_untouched([("mini_mesh", 28930)], [("mini_mesh", 27668)])
    check("a body that lost polygons fails", not ok)
    ok, _ = judge_untouched([("mini_mesh", 28930)], [])
    check("a model that vanished fails", not ok)
    ok, _ = judge_untouched([], [("mini_mesh", 10)])
    check("a witness that was never there to begin with fails", not ok)

    ok, _ = judge_fixed(["000_mtl_mbdy1062_00", "005_mtl_mchr0001_00_face0", "006_mtl_mchr0001_00_eye_L"])
    check("parts named after the face and the eyes pass", ok)
    ok, detail = judge_fixed(["000_mtl_mbdy1062_00", "000_mini_mesh_face", "000_mini_mesh_face_normals_static"])
    check("parts named after the objects the face step made fail", not ok, detail)
    ok, _ = judge_fixed([])
    check("no part at all fails", not ok)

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
