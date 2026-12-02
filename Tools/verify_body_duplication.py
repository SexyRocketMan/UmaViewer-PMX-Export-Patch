"""Does a pmx write the same surface twice? One part per submesh means a duplicated submesh becomes two parts.

    python Tools/verify_body_duplication.py <file.pmx> [more.pmx ...] [--allow]
    python Tools/verify_body_duplication.py --selftest

The body is drawn twice in every export measured so far: `M_Body` carries **one material and two submeshes** whose
index ranges are equal, and one part per submesh writes that surface twice - 38% of a model's triangles, `docs/
BODY_MESH_DUPLICATION.md` has the measurement. The two PMX materials that result carry the same name verbatim (the
`.001` Blender shows is its own rename) and identical records, which is a *symptom*; the thing to compare is the
index slice.

Four conditions, all of which have to hold before a pair is called redundant - the last two are what stop a real
second surface being deleted:

1. the name strings are equal verbatim (both `name` and `name_en`);
2. every material field that is written to the file is equal - texture, sphere and its mode, toon, the comment;
3. the index counts are equal;
4. the index slices are **element-wise identical**, over the same vertex indices in the same order.

Conditions 1-3 alone are not enough, measured: `mtl_chr1001_00_face` appears twice with identical records and draws
120 vs 5,562 indices with disjoint vertex sets, and `mtl_chr_tear000` appears four times with identical rounded
positions and *different* index arrays - both are real geometry that the deploy morphs need.

Exit 1 when a duplicate is found, because a file that has one carries the waste; `--allow` reports without failing,
for a file that predates the trim. `--selftest` builds synthetic models and checks each condition can go red.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pmx_inspect  # noqa: E402

STATE = {"failures": [], "lines": []}

#: The material fields the writer puts in the file, i.e. everything a reader can see. `index` is positional and
#: `face_count` is compared on its own, so neither is here.
COMPARED = ("name", "name_en", "texture", "sphere_texture", "sphere_mode", "toon_texture", "shared_toon", "comment")


def say(text=""):
    STATE["lines"].append(text)
    print(text)


def check(label, ok, detail=""):
    STATE["checks"] = STATE.get("checks", 0) + 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


def judge_material_pair(earlier, later, earlier_slice, later_slice):
    """The four conditions. Returns `(is_duplicate, reason)` - the reason names the first condition that failed."""
    for field in COMPARED:
        if getattr(earlier, field, None) != getattr(later, field, None):
            return False, "%s differs" % field
    if earlier.face_count != later.face_count:
        return False, "%d vs %d indices" % (earlier.face_count, later.face_count)
    if list(earlier_slice) != list(later_slice):
        return False, "same count, different indices"
    return True, "identical: same name, same record, same index slice"


def slices(model):
    """`[(material, its index slice)]` in file order, taking `face_count` as a count of vertex indices."""
    out = []
    offset = 0
    surfaces = model.surfaces
    for material in model.materials:
        count = int(material.face_count)
        out.append((material, surfaces[offset:offset + count]))
        offset += count
    return out


def duplicates(model):
    """Every later material that repeats an earlier one, as `[(earlier index, later index, material, indices)]`."""
    found = []
    seen = slices(model)
    for later_index, (later, later_slice) in enumerate(seen):
        for earlier_index in range(later_index):
            earlier, earlier_slice = seen[earlier_index]
            ok, _reason = judge_material_pair(earlier, later, earlier_slice, later_slice)
            if ok:
                found.append((earlier_index, later_index, later, len(later_slice)))
                break
    return found


def report(path, allow):
    say("=" * 100)
    try:
        model = pmx_inspect.read_model(path)
    except Exception as error:                                   # noqa: BLE001 - an unreadable fixture is a failure
        say("%s: unreadable (%s)" % (os.path.basename(path), error))
        return False
    indices = sum(int(material.face_count) for material in model.materials)
    found = duplicates(model)
    wasted = sum(count for _a, _b, _material, count in found)
    say("%-44s %d material(s), %d index/indices" % (os.path.basename(path)[:44], len(model.materials), indices))
    if not found:
        say("   no material repeats another's index slice")
        return True
    for earlier, later, material, count in found:
        say("   material %d repeats material %d: '%s', %d index/indices (%.1f%% of the file)"
            % (later, earlier, material.name, count, 100.0 * count / indices if indices else 0.0))
    say("   %.1f%% of the index data is a second copy of a surface that is already there"
        % (100.0 * wasted / indices if indices else 0.0))
    return bool(allow)


def selftest():
    """Each condition, given a case it has to reject. Synthetic materials, no files."""
    from types import SimpleNamespace

    def material(**kwargs):
        base = dict(name="mtl_bdy1001_00", name_en="mtl_bdy1001_00", face_count=6, texture=3,
                    sphere_texture=-1, sphere_mode=0, toon_texture=-1, shared_toon=0, comment="uma1 toon_step=0.4")
        base.update(kwargs)
        return SimpleNamespace(**base)

    say("=" * 100)
    say("selftest: the four conditions on synthetic materials")
    ok, _ = judge_material_pair(material(), material(), [0, 1, 2, 3, 4, 5], [0, 1, 2, 3, 4, 5])
    check("an identical pair is a duplicate", ok)
    ok, _ = judge_material_pair(material(), material(name="other"), [0, 1, 2], [0, 1, 2])
    check("a different name is not", not ok)
    ok, _ = judge_material_pair(material(), material(texture=9), [0, 1, 2], [0, 1, 2])
    check("a different texture is not", not ok)
    ok, _ = judge_material_pair(material(), material(comment=""), [0, 1, 2], [0, 1, 2])
    check("a different comment is not", not ok)
    ok, _ = judge_material_pair(material(), material(face_count=9), [0, 1, 2], [0, 1, 2])
    check("a different index count is not - the face pair", not ok)
    ok, _ = judge_material_pair(material(), material(), [0, 1, 2], [3, 4, 5])
    check("the same count over other indices is not - the tear copies", not ok)
    ok, _ = judge_material_pair(material(), material(), [0, 1, 2], [0, 1, 3])
    check("an index slice that differs in one place is not", not ok)

    model = SimpleNamespace(materials=[material(), material()], surfaces=[0, 1, 2, 3, 4, 5] * 2)
    found = duplicates(model)
    check("a model whose two materials repeat is caught", len(found) == 1 and found[0][:2] == (0, 1),
          "%s" % (found,))
    model = SimpleNamespace(materials=[material(index=0), material(index=1, name="b")],
                            surfaces=[0, 1, 2, 3, 4, 5] * 2)
    check("and a model whose materials differ is not", not duplicates(model))

    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("%d check(s) FAILED:" % len(STATE["failures"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("all judgements rejected the case they were given, and passed the one they should")
    return 0


def main():
    argv = [value for value in sys.argv[1:] if value != "--"]
    if "--selftest" in argv:
        return selftest()
    allow = "--allow" in argv
    paths = [value for value in argv if not value.startswith("--")]
    if not paths:
        say("name at least one .pmx (or pass --selftest)")
        return 1
    clean = True
    for path in paths:
        clean = report(path, allow) and clean
    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if not clean:
        say("RESULT: FAIL - a material repeats an earlier one's index slice, so that surface is written twice")
        return 1
    say("RESULT: PASS - no material in %d file(s) repeats another's index slice" % len(paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
