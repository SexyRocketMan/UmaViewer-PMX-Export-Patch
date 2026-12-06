"""The shell's node group and its material come out of **one** append.

    blender --background --factory-startup --python Tools/verify_outline_library.py -- [<out.txt>] [--selftest]

`wire_outline_shell` needs two things out of the `outline.blend` a manifest names: the group `Uma Outlines` and the
material it paints with. It asked for them in two calls, and an append brings dependencies with it - asking for the
group drags its own `Uma Outline Material` along - so the second call appended a *duplicate* of a material the first
had already provided, leaving one copy on the shell and one orphan on nothing. Measured on Curren Chan 1038 costume
26: 47 materials for 33 pmx slots, and `Tools/probe_outline_material_producer.py` shows the orphan reading
`slots=NONE - on no object` (its neighbour was measured on the file itself in `Tools/probe_append_side_effects.py`:
one block adds `+1 material, +2 node group(s)`, two blocks add `+2` and `+3`).

The checks, all of them able to fail:

1. **the group brings the material**: the lookup returns both, named as the manifest names them;
2. **one append, one material**: asking for the pair adds exactly **one** material. This is the check the pre-fix
   two-call path fails - when the add-on has no `ensure_outline_library` this gate runs the old path on purpose and
   reports the two copies it produces, so the red is a measurement rather than an import error;
3. **the pair is tagged** for this manifest, which is what makes the next run find it instead of appending again;
4. **a second run appends nothing**, so rebuilding a shell on a saved file does not grow it.

The material has to come from `outline.blend` and not from the shader's own library: the two libraries ship a
material of that name with **different looks** (upstream's line pass against ours), which is why the fix reuses the
copy that arrives *with the group* from that file rather than adopting whatever the file already holds.
"""
import os
import sys

import bpy

RESULT = []


def say(line):
    print(line)
    RESULT.append(line)


def arguments():
    """`(out, selftest)` - a positional report path and the flag, no model: this gate needs the shipped library only."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = next((value for value in argv if not value.startswith("--")), None)
    return out, "--selftest" in argv


def load_addons():
    """The two add-ons this gate reads, and the modules it needs out of ours."""
    import addon_utils
    import importlib
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon")
    root = "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators"
    return importlib.import_module(root + ".Umashader"), importlib.import_module(root + ".ShaderManifest")


def ask_for_the_shell(module, blend, manifest):
    """The pair, through the shipped code - or through the two calls it replaced, when that is what is installed.

    The fallback is deliberate: a gate that only knows the fixed API cannot tell you whether the *file* still gains a
    duplicate, and the duplicate is the defect. Order matches what `wire_outline_shell` used to do - material first,
    group second - because that is the order that produced the orphan.
    """
    outline = manifest["outline"]
    material_name = (manifest.get("role_materials") or {}).get(outline.get("material")) or ""
    helper = getattr(module, "ensure_outline_library", None)
    if helper is not None:
        group, material = helper(blend, outline["group"], material_name, manifest["id"])
        return group, material, "one append (ensure_outline_library)"
    module.ensure_material(blend, material_name, manifest["id"])
    group = module.ensure_node_group(blend, outline["group"], manifest["id"], adopt=False)
    material = next((entry for entry in bpy.data.materials
                     if entry.name == material_name or entry.name.startswith(material_name + ".")), None)
    return group, material, "two appends (ensure_material, then ensure_node_group) - the pre-fix path"


def main():
    out, _selftest = arguments()
    try:
        module, manifests = load_addons()
    except Exception as error:                                  # noqa: BLE001 - reported, not raised
        say("CHECK %-62s FAIL   the add-on did not load: %s: %s"
            % ("the add-on's shading module imports", type(error).__name__, error))
        return 1

    manifest, problems = manifests.load("umashader-0.2.6")
    if manifest is None:
        say("CHECK %-62s FAIL   no manifest: %s" % ("the 0.2.6 manifest is readable", "; ".join(problems or [])))
        return 1
    outline = manifest.get("outline") or {}
    blend = manifests.blend_path(outline.get("blend") or "")
    material_name = (manifest.get("role_materials") or {}).get(outline.get("material")) or ""
    say("LIBRARY %r" % blend)
    if not os.path.exists(blend):
        say("CHECK %-62s FAIL   the manifest names a file that is not there" % "the outline library is installed")
        return 1

    checks = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    materials_before, groups_before = set(bpy.data.materials), set(bpy.data.node_groups)
    group, material, how = ask_for_the_shell(module, blend, manifest)
    arrived_materials = [entry for entry in bpy.data.materials if entry not in materials_before]
    arrived_groups = [entry for entry in bpy.data.node_groups if entry not in groups_before]
    say("APPEND %s: +%d material(s) %s, +%d node group(s)"
        % (how, len(arrived_materials), sorted(entry.name for entry in arrived_materials),
           len(arrived_groups)))

    named = (group is not None and material is not None
             and group.name.startswith(outline["group"]) and material.name.startswith(material_name))
    checks.append(("the group brings the material it paints with", named,
                   "group %r, material %r"
                   % (group.name if group else None, material.name if material else None)))
    # The defect itself: one ask, one material. Two is what the file grows an orphan from.
    checks.append(("one append adds one material", len(arrived_materials) == 1,
                   "%d material(s) arrived: %s" % (len(arrived_materials),
                                                   sorted(entry.name for entry in arrived_materials))))
    checks.append(("the pair is tagged for this manifest",
                   group is not None and material is not None
                   and group.get(manifests.SOURCE_PROPERTY) == manifest["id"]
                   and material.get(manifests.SOURCE_PROPERTY) == manifest["id"],
                   "group tag %r, material tag %r"
                   % (group.get(manifests.SOURCE_PROPERTY) if group else None,
                      material.get(manifests.SOURCE_PROPERTY) if material else None)))

    # A shell rebuilt on a saved file must not append again - the tag is what decides that, so this is the check that
    # catches a lookup keyed on the wrong thing (a name, or the source `.blend`: measured, keying on the file left the
    # count unchanged).
    materials_kept, groups_kept = set(bpy.data.materials), set(bpy.data.node_groups)
    again_group, again_material, _how = ask_for_the_shell(module, blend, manifest)
    grew = ([entry for entry in bpy.data.materials if entry not in materials_kept],
            [entry for entry in bpy.data.node_groups if entry not in groups_kept])
    checks.append(("a second run appends nothing",
                   not grew[0] and not grew[1] and again_group is not None and again_material is not None,
                   "it added %d material(s) and %d node group(s), and returned %r"
                   % (len(grew[0]), len(grew[1]), again_material.name if again_material else None)))

    for name, passed, detail in checks:
        say("CHECK %-62s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
    failures = [name for name, passed, _detail in checks if not passed]
    say("RESULT: %s - %d check(s), %d failure(s)%s"
        % ("PASS" if not failures else "FAIL", len(checks), len(failures),
           "" if not failures else ": " + "; ".join(failures)))
    if out:
        if os.path.splitext(out)[1].lower() not in (".txt", ".md", ".log"):
            say("REFUSED to write the report to %r - that is not a .txt/.md/.log, and this tool overwrote a model "
                "with one report already" % out)
            return 1
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(RESULT) + "\n")
    return 0 if all(passed for _name, passed, _detail in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
