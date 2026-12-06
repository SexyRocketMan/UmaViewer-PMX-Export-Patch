"""Does a manifest's `extends` expansion reproduce the file it stands for?

    blender --background --factory-startup --python Tools/verify_shader_manifest_expansion.py -- \\
        [--addon <path to the add-on repo>] [--against <manifest id>=<reference.json> ...] [--selftest]
    python Tools/verify_shader_manifest_expansion.py [--addon <path>] [--against ...] [--selftest]

A shader manifest may name an interface it inherits from (`extends`), and the loader folds the two together so every
reader downstream sees one flat object. The schema is additive - a manifest with no `extends` is itself - so this gate
answers two questions that have to stay true for the split to be safe:

1. **today**: each shipped manifest expands to exactly itself, key for key and value for value;
2. **during the migration**: a rewritten manifest expands to the file it replaced, once `notes` and each settings
   row's unused `min` are set aside - `--against <id>=<reference.json>`, with the reference taken from git
   (`git show <rev>:<path> > ref.json`).

`--selftest` is the merge rules on synthetic manifests in a temporary folder, one case each, every one written to
fail if the rule is wrong: a laid-over table keeps the parent's entries, a `null` removes a role, a list is replaced
whole rather than appended to (a part list is ordered and the first substring wins), a recipe is replaced per recipe,
the child's sections come first with the parent's after, a restated row keeps its position, a loop and a missing
parent are reported rather than raised, and a shader's own keys are never inherited.

Exit 1 on any failure. Needs no Blender: `ShaderManifest` reads JSON and nothing else.
"""
import argparse
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

#: The interface file the split writes and both shaders name in `extends`.
INTERFACE_ID = "uma-shader.interface"

DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..",
                             "uma_addon_agemasen")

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


def shader_manifest_module(addon_repo):
    """`ShaderManifest` imported straight from the add-on: a JSON reader, so no Blender is needed."""
    import importlib
    directory = os.path.join(addon_repo, "uma_addon", "addons", "uma_addon", "operators")
    if directory not in sys.path:
        sys.path.insert(0, directory)
    return importlib.import_module("ShaderManifest")


# ------------------------------------------------------------------ judgements


def compare_manifests(expanded, reference, ignore=("notes",), blend_by_name=False):
    """`(ok, detail)` - `expanded` equals `reference` outside the keys and row fields that are expected to go.

    `notes` (prose, moving to `docs/`) and each settings row's `min` (read by nothing: `ensure_properties` writes its
    own) are the two things the split is allowed to drop, and they are dropped here rather than in the checker's head,
    so a *third* difference cannot hide behind them.

    `blend_by_name` compares the library by its file name alone, for a manifest that has moved into its own directory:
    the value goes from `ExampleShader.blend` to `example-1.0/ExampleShader.blend` while the library it means does not
    change. It is opt-in per run, so an ordinary comparison still catches a manifest naming the wrong library.

    A manifest that did not load is a failure with a reason, not an exception: `strip(None)` used to raise
    `AttributeError`, and Blender reports an uncaught exception as exit **0**, so a `--against` naming a shader that
    does not load read as a pass in any exit-code harness.
    """
    if not isinstance(expanded, dict):
        return False, "the manifest did not load, so there is nothing to compare (%r)" % (expanded,)
    differences = []

    def strip(manifest):
        copy = json.loads(json.dumps(manifest))
        for key in ignore:
            copy.pop(key, None)
        for row in copy.get("settings") or []:
            if isinstance(row, dict):
                row.pop("min", None)
        if blend_by_name and isinstance(copy.get("blend"), str):
            copy["blend"] = copy["blend"].replace("\\", "/").split("/")[-1]
        return copy

    left, right = strip(expanded), strip(reference)
    for key in sorted(set(left) | set(right)):
        if left.get(key) != right.get(key):
            differences.append(key)
    if differences:
        return False, "%d top-level key(s) differ: %s" % (len(differences), differences)
    aside = ", ".join(ignore) + " and settings[].min" if ignore else "nothing"
    return True, "%d key(s) identical (%s set aside)" % (len(left), aside)


def judge_expansion_identity(expanded, original):
    """Question 1: a manifest with no `extends` is itself."""
    if expanded is None:
        return False, "the expansion returned nothing"
    ok, detail = compare_manifests(expanded, original, ignore=())
    return ok, detail


# ------------------------------------------------------------------- selftest


PARENT = {
    "id": "interface",
    "name": "The interface",
    "blend": "Probe.blend",
    "collection": "Icosphere of Materials Collection",
    "sun": "Uma Sun [DO NOT DELETE]",
    "role_materials": {"default": "Uma Shader", "brows": "Uma Brows", "outline": "Uma Outline Material",
                       "eye": "Uma Eye"},
    # A row that names a socket is driven through a group node, so the manifest has to say which group that is - the
    # loader refuses the combination otherwise, and these rows name sockets.
    "shader_group": ["Uma Shader"],
    "shipped_textures": {"blush": "shipped_textures/blush.png"},
    "bodyparts": [{"id": "bdy", "name_contains": ["bdy"], "role": "default"},
                {"id": "eye", "name_contains": ["eye"], "role": "eye"}],
    "maps": [{"node": "Base Map", "replace": ["diff", "base"]},
             {"part": "eye", "node": "Iris Map", "source": "eye"}],
    "settings": [
        {"key": "uma_shader_decal_opacity", "input": "Decal Opacity", "section": "Decals", "kind": "number",
         "default": 1.0},
        {"key": "uma_shader_shadow", "input": "Shadow", "section": "Shader", "kind": "number", "default": 0.5},
        {"key": "uma_shader_rim", "input": "Rim", "section": "Shader", "kind": "number", "default": 0.0},
    ],
    "uma_types": ["mini"],
}

CHILD = {
    "extends": "interface",
    "id": "probe-1.0",
    "name": "Probe",
    "blend": "Probe.blend",
    "uma_types": ["full-size"],
    "role_materials": {"eye": "Probe Eye", "outline": None},
    "bodyparts": [{"id": "hair", "name_contains": ["hair"], "role": "default"}],
    "maps": [{"part": "eye", "node": "Probe Iris", "source": "eye"}],
    "settings": [
        {"key": "uma_shader_decal_tint", "input": "Decal Tint", "section": "Decals", "kind": "colour",
         "default": [1, 1, 1, 1]},
        {"stem": "shadow", "key": "uma_shader_shadow", "input": "Shadow", "section": "Shader", "kind": "number",
         "default": 0.75, "description": "restated"},
    ],
}


def selftest(module, scratch):
    """The merge rules, on synthetic manifests written into `scratch`."""
    import shutil
    say("=" * 100)
    say("selftest: the merge rules on synthetic manifests")

    original_directory = module.DIRECTORY
    try:
        for name, data in (("interface", PARENT), ("probe-1.0", CHILD)):
            with open(os.path.join(scratch, name + ".json"), "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
        module.DIRECTORY = scratch
        module._LOADED.clear()
        expanded, problems = module.load("probe-1.0")
        check("a child expands without a problem", expanded is not None and not problems, "; ".join(problems))

        check("the parent's table keeps the entries the child does not name",
              expanded["role_materials"].get("brows") == "Uma Brows", str(expanded["role_materials"]))
        check("the child's entry wins over the parent's", expanded["role_materials"].get("eye") == "Probe Eye",
              str(expanded["role_materials"]))
        check("a null removes a role instead of inheriting it", "outline" not in expanded["role_materials"],
              str(sorted(expanded["role_materials"])))
        check("a part list is replaced whole, not appended to",
              [rule["id"] for rule in expanded["bodyparts"]] == ["hair"], str(expanded["bodyparts"]))
        check("a recipe is replaced per recipe, the parent's others staying",
              [row["node"] for row in expanded["textures"]["eye"]] == ["Probe Iris"]
              and [row["node"] for row in expanded["textures"]["default"]] == ["Base Map"],
              str({key: [row["node"] for row in rows] for key, rows in expanded["textures"].items()}))
        check("a shader's own keys are never inherited: supports",
              expanded["uma_types"] == ["full-size"], str(expanded.get("uma_types")))
        check("...nor its blend, which the parent has not got",
              expanded["blend"] == "Probe.blend", str(expanded.get("blend")))

        keys = [row.get("key") for row in expanded["settings"]]
        check("the child's sections come first, then the parent's",
              keys == ["uma_shader_decal_tint", "uma_shader_decal_opacity", "uma_shader_shadow", "uma_shader_rim"],
              str(keys))
        restated = next(row for row in expanded["settings"] if row.get("key") == "uma_shader_shadow")
        check("a restated row keeps its parent position and takes the child's field",
              restated.get("default") == 0.75 and restated.get("description") == "restated", str(restated))
        check("...and keeps the fields it did not restate", restated.get("kind") == "number", str(restated))
        check("a row the child adds sits in its own section, in the child's order",
              keys.index("uma_shader_decal_tint") < keys.index("uma_shader_decal_opacity"), str(keys))
        check("the expansion validates", not module.validate(expanded), "; ".join(module.validate(expanded)))
        # The interface file the proposal describes leaves `material` off a part rule and means `default`, which
        # `validate` refuses and `Umashader.part_rule` would read as no role at all: the split therefore needs that
        # fallback in both places. Pinned here so the day it changes, someone decides it on purpose.
        bare = {"id": "bare", "name": "Bare", "blend": "Probe.blend", "collection": "x", "sun": "y",
                "role_materials": {"default": "Uma Shader"}, "maps": [],
                "bodyparts": [{"id": "bdy", "name_contains": ["bdy"]}]}
        check("a bodypart with no 'role' is refused today, so the split must add the fallback",
              any("role_materials" in problem for problem in module.validate(bare)),
              "; ".join(module.validate(bare))[:160])

        # the machinery the split itself needs: key_prefix + stem, the block form, and the range defaults
        block_parent = {
            "id": "block-interface",
            "name": "Block interface",
            "blend": "Probe.blend",
            "collection": "Icosphere of Materials Collection",
            "sun": "Uma Sun [DO NOT DELETE]",
            "role_materials": {"default": "Uma Shader", "eye": "Uma Eyes"},
            "bodyparts": [{"id": "bdy", "name_contains": ["bdy"]}],
            "maps": [],
            # `block-1.0` states a row that names a socket, and a socket is driven through a named group.
            "shader_group": ["Uma Shader"],
            "settings": {
                "Eye highlights": [
                    {"stem": "eye_cry", "material": "eye", "target": {"node": "Cry Switch", "socket": "Value"},
                     "kind": "number", "default": 0.0, "max": 1.0, "soft_min": 0.0, "soft_max": 1.0,
                     "description": "the interface's own wording"},
                ],
                "Decals": [
                    {"key": "uma_shader_decal_tint", "target": {"node": "UMA Decal Tint", "socket": "Color"},
                     "kind": "colour", "default": [1.0, 1.0, 1.0, 1.0]},
                ],
            },
        }
        block_child = {
            "extends": "block-interface",
            "id": "block-1.0",
            "name": "Block",
            "blend": "Probe.blend",
            "property_prefix": "probe_",
            "settings": {"Mine": [{"stem": "rim", "input": "Rim", "kind": "number", "default": 1.0}]},
        }
        for name, data in (("block-interface", block_parent), ("block-1.0", block_child)):
            with open(os.path.join(scratch, name + ".json"), "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
        module._LOADED.clear()
        blocked, block_problems = module.load("block-1.0")
        check("a manifest with a key_prefix and block settings expands", not block_problems,
              "; ".join(block_problems))
        if blocked is not None:
            rows = {row.get("key"): row for row in blocked.get("settings") or []}
            check("a stem under a key_prefix becomes the property name",
                  "probe_eye_cry" in rows and "probe_rim" in rows, str(sorted(rows)))
            check("a row inside a block takes its section from the block",
                  rows.get("probe_eye_cry", {}).get("section") == "Eye highlights",
                  str(rows.get("probe_eye_cry", {}).get("section")))
            check("the block's own range survives, not the fallback",
                  rows.get("probe_eye_cry", {}).get("max") == 1.0 and rows.get("probe_eye_cry", {}).get("soft_max") == 1.0,
                  "%r / %r" % (rows.get("probe_eye_cry", {}).get("max"),
                               rows.get("probe_eye_cry", {}).get("soft_max")))
            check("a number row without a range gets the control's own defaults",
                  rows.get("probe_rim", {}).get("max") == 8.0 and rows.get("probe_rim", {}).get("soft_min") == 0.0
                  and rows.get("probe_rim", {}).get("soft_max") == 2.0, str(rows.get("probe_rim")))
            check("a colour row gets no range added to it",
                  "max" not in rows.get("uma_shader_decal_tint", {})
                  and "soft_max" not in rows.get("uma_shader_decal_tint", {}),
                  str(rows.get("uma_shader_decal_tint")))
            check("a key stated verbatim is not rewritten by the prefix",
                  "uma_shader_decal_tint" in rows, str(sorted(rows)))
            check("the child's section comes before the interface's",
                  [row.get("section") for row in blocked["settings"]] ==
                  ["Mine", "Eye highlights", "Decals"],
                  str([row.get("section") for row in blocked["settings"]]))
            check("a part rule with no material means the default role",
                  (blocked.get("parts") or [{}])[0].get("material") == "default", str(blocked.get("parts")))
            check("...and the expansion validates with it", not module.validate(blocked),
                  "; ".join(module.validate(blocked))[:160])

        # the two refusals: a loop and a parent that is not there
        with open(os.path.join(scratch, "loops.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "loops", "extends": "loops"}, handle)
        with open(os.path.join(scratch, "orphan.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "orphan", "extends": "no-such-interface"}, handle)
        module._LOADED.clear()
        looped, loop_problems = module.load("loops")
        check("a loop in 'extends' is reported rather than raised",
              looped is None and any("loops" in problem for problem in loop_problems), "; ".join(loop_problems))
        orphan, orphan_problems = module.load("orphan")
        check("a parent that is not there is reported rather than raised",
              orphan is None and any("no manifest" in problem for problem in orphan_problems),
              "; ".join(orphan_problems))

        # a manifest with no extends is itself, and the comparison catches a real difference
        module._LOADED.clear()
        plain, plain_problems = module.load("interface")
        ok, detail = judge_expansion_identity(plain, PARENT)
        check("a manifest with no 'extends' expands to itself", ok and not plain_problems, detail)
        moved = copy.deepcopy(PARENT)
        moved["bodyparts"] = moved["bodyparts"][:1]
        ok, detail = compare_manifests(plain, moved)
        check("a dropped part rule is caught as a difference", not ok, detail)
        notes = copy.deepcopy(PARENT)
        notes["notes"] = "prose that moved to docs"
        for row in notes["settings"]:
            row["min"] = 0.0
        ok, detail = compare_manifests(plain, notes)
        check("prose and settings[].min are the only differences set aside", ok, detail)
    finally:
        module.DIRECTORY = original_directory
        module._LOADED.clear()
        shutil.rmtree(scratch, ignore_errors=True)


# ----------------------------------------------------------------------- main


def parse(argv):
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--addon", default=None)
    parser.add_argument("--against", nargs="*", default=[])
    parser.add_argument("--blend-by-name", action="store_true",
                        help="compare `blend` by its file name: for a manifest that has moved into its own directory")
    parser.add_argument("--selftest", action="store_true")
    return parser.parse_known_args(argv)[0]


def shipped_shader_ids(module):
    """Every shader the folder holds, asked of the loader rather than guessed here.

    The gate used to name two ids, so a third shader was invisible to it: `example-1.0` could be dropped from
    `available()` or stop expanding and every check still passed. The loader owns the layout (it is the only thing that
    knows what a shader looks like on disk), so the enumeration is asked of it.
    """
    return module.shader_ids()


def read_raw(module, shader_id):
    """A shader's own half as a dict, whatever format and layout the folder holds it in.

    Read through the loader's `stated()` rather than here, because the suffix decides the decoder and the loader is the
    one thing that knows a manifest may be `<id>/manifest.toml` or a flat `<id>.json`. This gate's subject is the
    difference between the file an author wrote and what the loader makes of it, so it needs the former, undecorated.
    """
    manifest, _problems = module.stated(shader_id)
    return manifest


def main():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    options = parse(raw)
    addon = options.addon or DEFAULT_ADDON
    module = shader_manifest_module(addon)
    say("add-on: %s" % os.path.abspath(os.path.join(addon, "uma_addon")))

    if options.selftest:
        import tempfile
        scratch = tempfile.mkdtemp(prefix="manifest_expansion_")
        selftest(module, scratch)
        return report()

    say("")
    say("== the shipped manifests")
    module._LOADED.clear()
    shader_ids = shipped_shader_ids(module)
    say("   %d shader(s) in %s: %s" % (len(shader_ids), module.DIRECTORY, ", ".join(shader_ids) or "none"))
    for name in shader_ids:
        shipped = read_raw(module, name)
        expanded, problems = module.load(name)
        check("%s expands without a problem" % name, expanded is not None and not problems,
              "; ".join(problems))
        if shipped.get("extends"):
            # The shared half arrives: the parent's roles, textures and outline. A shader's *settings* are now its
            # library's interface, so a manifest may state none at all - which is a different thing from declining the
            # inherited rows (`settings: null`), and a third from stating its own.
            rows = (expanded or {}).get("settings") or []
            if rows:
                case = ""
            elif shipped.get("settings") is False or (shipped.get("settings") is None
                                                      and "settings" in shipped):
                case = " (declined on purpose)"
            else:
                case = " (none stated: the library supplies the controls)"
            check("%s inherits its shared half" % name,
                  (expanded or {}).get("extends") is None
                  and bool((expanded or {}).get("role_materials")),
                  "extends %r, %d role(s), %d row(s)%s" % (
                      shipped.get("extends"), len((expanded or {}).get("role_materials") or {}), len(rows), case))
            check("%s carries no prose of its own" % name, "notes" not in shipped,
                  "the file still holds %d character(s) of notes" % len(shipped.get("notes") or ""))
        else:
            ok, detail = judge_expansion_identity(expanded, shipped)
            check("%s expands to itself" % name, ok, detail)
        if expanded is not None:
            check("%s still declares what it shades" % name,
                  module.supports(expanded) == tuple(shipped.get("uma_types") or module.DEFAULT_SUPPORTS),
                  "%r" % (module.supports(expanded),))

    interface_path = module.path_for(INTERFACE_ID)
    # Read through the loader, not with `json.load`: the shared half is a flat `.toml` now, and the loader is the one
    # thing that knows which suffix a manifest carries.
    interface, interface_problems = module.load(INTERFACE_ID)
    if os.path.exists(interface_path):
        check("the interface file is not offered as a shader",
              interface is not None and not module.looks_like_a_manifest(interface),
              "available() would list %r" % ((interface or {}).get("id"),))
        check("...because it names no blend", not (interface or {}).get("blend"))

    for spec in options.against:
        if "=" not in spec:
            say("--against wants <manifest id>=<reference.json>: %r" % spec)
            STATE["failures"].append("a malformed --against")
            continue
        manifest_id, reference_path = spec.split("=", 1)
        with open(reference_path, encoding="utf-8") as handle:
            reference = json.load(handle)
        module._LOADED.clear()
        expanded, problems = module.load(manifest_id)
        ok, detail = compare_manifests(expanded, reference, blend_by_name=options.blend_by_name)
        check("%s expands to the file it replaced" % manifest_id, ok and not problems,
              detail if not problems else "; ".join(problems))

    return report()


def report():
    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), STATE["checks"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("RESULT: PASS - %d check(s), 0 failure(s)" % STATE["checks"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
