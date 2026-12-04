"""Does a shader manifest still mean the same thing when it moves into a directory and becomes TOML?

    blender --background --factory-startup --python Tools/verify_manifest_directory.py -- [--addon <repo>] [--id <id>...]
    python Tools/verify_manifest_directory.py --selftest

The migration is one file format and one layout change, and neither is allowed to change what a shader *is*. So for each
flat `<id>.json` manifest the add-on ships, this converts it with `Tools/manifest_to_toml.py`, lays it out the way a user
would copy it - `shaders/<id>/manifest.toml` with the library beside it - points the add-on's own loader at that scratch
folder, and requires the **expansion** to equal the one the flat file produced, key for key.

`blend` is compared by its file name alone: the migration moves the library into the shader's own directory, so the value
goes from `ExampleShader.blend` to `example-1.0/ExampleShader.blend` while the library it means does not change. That is
the only difference allowed, and it is allowed by name rather than by ignoring the key, so a manifest that ends up naming
the wrong library still fails.

Four things are asked, and each can say no:

1. the converted manifest **loads** - no problems, so nothing in it is unknown or unusable;
2. it **expands to the same thing** the flat file did, `blend` compared by file name;
3. the **id and library are derived** from the folder, so the file need not restate them;
4. `settings` keeps its meaning: `null` in JSON and `false` in TOML both decline the inherited rows, and neither is
   confused with the key being absent, which inherits them.

`--selftest` runs the judgements on synthetic manifests, including the case that matters most: a `blend` that differs by
more than its directory.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

try:
    import bpy  # noqa: F401  - the add-on's modules import bpy at module level
    IN_BLENDER = True
except ImportError:                      # `--selftest` is pure judgement and runs under the host interpreter
    IN_BLENDER = False

HERE = os.path.dirname(os.path.abspath(__file__))
#: The add-on checkout is a sibling of *this repository*, so it is two levels up from `Tools/` - the same address the
#: other gates use, and the one thing about this script that is not in the current directory.
DEFAULT_ADDON = os.path.join(HERE, os.pardir, os.pardir, "uma_addon_agemasen")
STATE = {"checks": 0, "failures": []}


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def check(label, ok, detail=""):
    STATE["checks"] += 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


# ------------------------------------------------------------------ judgements


def normalised(manifest):
    """The expansion with `blend` reduced to the file it names - the one thing the layout change moves."""
    copy = json.loads(json.dumps(manifest))
    if isinstance(copy.get("blend"), str):
        copy["blend"] = copy["blend"].replace("\\", "/").split("/")[-1]
    return copy


def judge_same_expansion(converted, flat):
    """Questions 1 and 2: the converted manifest loads, and means what the flat one meant."""
    if not isinstance(converted, dict) or not isinstance(flat, dict):
        return False, "one of the two did not load (%r / %r)" % (type(converted).__name__, type(flat).__name__)
    left, right = normalised(converted), normalised(flat)
    differences = sorted(key for key in set(left) | set(right) if left.get(key) != right.get(key))
    if differences:
        return False, "%d top-level key(s) differ: %s" % (len(differences), differences)
    return True, "%d key(s) identical (blend by file name)" % len(left)


def judge_derived(manifest, manifest_id):
    """Question 3: the id and the library come from the folder."""
    problems = []
    if (manifest or {}).get("id") != manifest_id:
        problems.append("id is %r, not the directory name" % ((manifest or {}).get("id"),))
    blend = (manifest or {}).get("blend") or ""
    if blend.replace("\\", "/").split("/")[:-1] != [manifest_id]:
        problems.append("blend is %r, so it is not the library inside %r" % (blend, manifest_id))
    return (not problems), "; ".join(problems) or "id %r, blend %r" % (manifest_id, blend)


def judge_settings(converted, flat):
    """Question 4: a declined settings block stays declined, and an inherited one stays inherited."""
    flat_rows = (flat or {}).get("settings")
    converted_rows = (converted or {}).get("settings")
    if flat_rows is None:
        # The flat file said `null`, which the loader turns into `[]`; `false` in TOML has to mean the same.
        return (converted_rows == []), "%d converted row(s) against a declined flat block" % len(converted_rows or [])
    return (converted_rows == flat_rows), "%d converted row(s) against %d" % (
        len(converted_rows or []), len(flat_rows or []))


# ------------------------------------------------------------------ Blender side


def loader(addon):
    """The add-on's own `ShaderManifest`, imported from its repository rather than from an installed copy."""
    import importlib
    operators = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators")
    if operators not in sys.path:
        sys.path.insert(0, operators)
    return importlib.import_module("ShaderManifest")


def converter():
    """`Tools/manifest_to_toml.py`, whose `convert()` is what phase 2 and 3 will actually run."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import importlib
    return importlib.import_module("manifest_to_toml")


def scratch_shaders(module, manifest_to_toml, shader_ids):
    """A copy of nothing but the base, plus one directory per converted shader. Returns `(folder, kept_libraries)`."""
    folder = tempfile.mkdtemp(prefix="manifest_directory_")
    shutil.copy2(module.path_for(module.BASE_ID), os.path.join(folder, module.BASE_ID + module.LEGACY_SUFFIX))
    for manifest_id in shader_ids:
        with open(module.path_for(manifest_id), encoding="utf-8") as handle:
            manifest = json.load(handle)
        text, _dropped = manifest_to_toml.convert(manifest, "probe")
        target = os.path.join(folder, manifest_id)
        os.makedirs(target)
        with open(os.path.join(target, module.MANIFEST_NAME), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        library = manifest.get("blend")
        if library:
            shutil.copy2(os.path.join(module.DIRECTORY, library), os.path.join(target, library))
    return folder


def is_directory_shader(module, manifest_id):
    """Whether this id already lives in its own directory rather than as a flat legacy file."""
    return os.path.basename(module.path_for(manifest_id)) == module.MANIFEST_NAME


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--addon", default=DEFAULT_ADDON)
    parser.add_argument("--id", action="append", default=None)
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    if options.selftest:
        return selftest()

    module = loader(options.addon)
    manifest_to_toml = converter()
    ids = options.id or module.shader_ids()
    say("== %d shader(s) in %s" % (len(ids), module.DIRECTORY))
    flat_ids = [item for item in ids if not is_directory_shader(module, item)]
    converted_ids = [item for item in ids if is_directory_shader(module, item)]
    say("   %d still flat, %d already in a directory" % (len(flat_ids), len(converted_ids)))
    if not flat_ids:
        say("   nothing flat to convert: the conversion question is answered by the directory checks below")

    flat_expansions = {}
    for manifest_id in flat_ids:
        module._LOADED.clear()
        manifest, problems = module.load(manifest_id)
        check("%s loads from its flat file" % manifest_id, manifest is not None and not problems,
              "; ".join(problems))
        flat_expansions[manifest_id] = manifest

    original_directory = module.DIRECTORY
    if flat_ids:
        folder = scratch_shaders(module, manifest_to_toml, flat_ids)
        say("   converted into %s" % folder)
        module.DIRECTORY = folder
        module._LOADED.clear()
        module._AVAILABLE = (None, None)
        enumerated = module.shader_ids()
        check("the scratch folder enumerates the converted shaders", sorted(enumerated) == sorted(flat_ids),
              "%s against %s" % (enumerated, flat_ids))
        check("and not the base", module.BASE_ID not in enumerated)
        for manifest_id in flat_ids:
            module._LOADED.clear()
            manifest, problems = module.load(manifest_id)
            ok, detail = judge_same_expansion(manifest, flat_expansions[manifest_id])
            check("%s converts to the same manifest" % manifest_id, ok, detail)
            if problems:
                say("      load problems: %s" % "; ".join(problems))
            ok, detail = judge_derived(manifest, manifest_id)
            check("%s takes its id and library from the folder" % manifest_id, ok, detail)
            if manifest is not None and manifest.get("blend"):
                check("%s's library resolves through blend_path" % manifest_id,
                      os.path.exists(module.blend_path(manifest["blend"])), module.blend_path(manifest["blend"]))
            ok, detail = judge_settings(manifest, flat_expansions[manifest_id])
            check("%s keeps its settings meaning" % manifest_id, ok, detail)

    if converted_ids:
        module.DIRECTORY = original_directory
        module._LOADED.clear()
        module._AVAILABLE = (None, None)
        for manifest_id in converted_ids:
            manifest, problems = module.load(manifest_id)
            check("%s loads from its own directory" % manifest_id, manifest is not None and not problems,
                  "; ".join(problems))
            ok, detail = judge_derived(manifest, manifest_id)
            check("%s takes its id and library from the folder" % manifest_id, ok, detail)
            if manifest is not None and manifest.get("blend"):
                path = module.blend_path(manifest["blend"])
                check("%s's library is the one inside its directory and it exists" % manifest_id,
                      os.path.exists(path) and os.path.dirname(os.path.abspath(path)) ==
                      os.path.abspath(os.path.join(module.DIRECTORY, manifest_id)), path)
            check("%s is offered by the chooser" % manifest_id, manifest_id in module.available(refresh=True))

    module.DIRECTORY = original_directory
    module._LOADED.clear()
    all_offered = module.available(refresh=True)
    check("every shader the folder holds is offered by the chooser", sorted(all_offered) == sorted(ids),
          "%s against %s" % (sorted(all_offered), sorted(ids)))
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


# ------------------------------------------------------------------- selftest


def selftest():
    say("=" * 100)
    say("selftest: the judgements on synthetic manifests")
    # Both sides are *expanded* manifests, which is what the gate compares: `null` has already become `[]` there, so
    # the null/false equivalence is `judge_settings`'s question rather than this one's.
    flat = {"id": "x-1.0", "blend": "X.blend", "name": "X", "settings": [],
            "materials": {"default": "X"}, "parts": [{"id": "bdy", "match": ["bdy"]}]}
    same = json.loads(json.dumps(flat))
    same["blend"] = "x-1.0/X.blend"
    ok, detail = judge_same_expansion(same, flat)
    check("deriving id and blend, and declining settings, is the same manifest", ok, detail)

    other_library = json.loads(json.dumps(same))
    other_library["blend"] = "x-1.0/Y.blend"
    ok, detail = judge_same_expansion(other_library, flat)
    check("a different library fails, though only the directory changed", not ok, detail)

    other_meaning = json.loads(json.dumps(same))
    other_meaning["parts"] = []
    ok, detail = judge_same_expansion(other_meaning, flat)
    check("a dropped part rule fails", not ok, detail)

    ok, detail = judge_derived(same, "x-1.0")
    check("a folder-derived id and library pass", ok, detail)
    ok, detail = judge_derived(flat, "x-1.0")
    check("a bare library name fails - it is not the one inside the folder", not ok, detail)
    ok, detail = judge_derived(dict(same, id="y-1.0"), "x-1.0")
    check("an id that disagrees with the directory fails", not ok, detail)

    ok, detail = judge_settings({"settings": []}, {"settings": None})
    check("a declined block staying declined passes", ok, detail)
    ok, detail = judge_settings({"settings": [{"key": "a"}]}, {"settings": None})
    check("inherited rows reappearing fails", not ok, detail)
    ok, detail = judge_settings({"settings": [{"key": "a"}]}, {"settings": [{"key": "a"}]})
    check("an authored block surviving passes", ok, detail)
    ok, detail = judge_settings({"settings": []}, {"settings": [{"key": "a"}]})
    check("an authored block vanishing fails", not ok, detail)

    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("%d check(s) FAILED" % len(STATE["failures"]))
        return 1
    say("all judgements rejected the case they were given, and passed the one they should")
    return 0


if __name__ == "__main__":
    sys.exit(main())
