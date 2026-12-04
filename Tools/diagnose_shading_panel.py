"""Why does the settings panel do nothing on this file? Read a saved .blend and say which link is broken.

    blender --background <file.blend> --python Tools/diagnose_shading_panel.py

"Run Shading and the sliders do nothing" has five causes that look identical in the UI, and this walks them in the order
they fail:

1. **the scene names no shader the add-on can read** - then there are no rows, so there is nothing to create or drive;
2. **the manifest reads but states no settings rows** - the example shader declines every row on purpose, so an empty
   panel there is correct and this says so;
3. **the properties were never created on the character's root** - the sliders in the panel would write to nothing;
4. **the properties exist but no driver reads them** - the panel moves and the material does not follow, which is the
   symptom this exists for;
5. **the drivers exist but do not resolve** - a variable pointing at a datablock, node or socket that is gone, which
   Blender shows as a driver with a warning and a value of zero.

Every finding is printed with the numbers behind it, and the verdict names the first broken link rather than the last.
Nothing is modified: the file is opened and read.
"""
import sys

import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def addon_modules():
    import importlib
    root = ADDON + "." + OPERATORS + "."
    return (importlib.import_module(root + "ShaderManifest"),
            importlib.import_module(root + "UmaShaderControl"))


def root_candidates():
    """Every object that could be a character root: top of a parent chain that has meshes under it."""
    found = []
    for obj in bpy.data.objects:
        if obj.parent is not None:
            continue
        stack, meshes = [obj], 0
        while stack:
            item = stack.pop()
            if item.type == 'MESH':
                meshes += 1
            stack.extend(item.children)
        if meshes:
            found.append((obj, meshes))
    return found


def our_drivers(control):
    """`(total, ours, invalid)` over every driver in the file."""
    total = ours = invalid = 0
    for material in bpy.data.materials:
        tree = getattr(material, "node_tree", None)
        animated = getattr(tree, "animation_data", None)
        for curve in (animated.drivers if animated else []):
            total += 1
            if not curve.driver.is_valid:
                invalid += 1
            is_ours = getattr(control, "_is_our_driver", None)
            if is_ours is not None and is_ours(curve):
                ours += 1
    for obj in bpy.data.objects:
        animated = getattr(obj, "animation_data", None)
        for curve in (animated.drivers if animated else []):
            total += 1
            if not curve.driver.is_valid:
                invalid += 1
    return total, ours, invalid


def main():
    shaders, control = addon_modules()
    say("=" * 100)
    say("file: %s" % bpy.data.filepath)
    chosen = getattr(getattr(bpy.context.scene, "uma_scene", None), "shader", "") or ""
    say("")
    say("1. the shader this scene names")
    say("   scene.uma_scene.shader = %r" % chosen)
    shader_id = shaders.chosen_id(bpy.context)
    manifest, problems = shaders.load(shader_id)
    say("   resolves to %r, which %s" % (shader_id, "reads" if manifest is not None else "does NOT read"))
    for problem in problems:
        say("   problem: %s" % problem)
    rows = [row for row in (manifest or {}).get("settings") or [] if isinstance(row, dict)]
    say("   %d settings row(s) in the manifest" % len(rows))
    say("   add-on packages rows into %d key(s) for the panel" % len(getattr(control, "KEYS", []) or []))
    if not rows:
        say("")
        say("VERDICT: this manifest states no settings rows, so there is nothing to create and nothing to drive.")
        say("         If that is not what you expect, the manifest is the file to look at - not the drivers.")
        return 0
    if manifest is None:
        say("")
        say("VERDICT: the scene's shader id does not load, so the panel has no rows. Fix that first: everything")
        say("         below is about a manifest that was never read.")
        return 1

    say("")
    say("2. where the values live")
    roots = root_candidates()
    for obj, meshes in roots:
        keys = [key for key in obj.keys() if key in (getattr(control, "SETTING_BY_KEY", {}) or {})]
        say("   root candidate %-28s %d mesh(es), %d of the %d setting(s) present"
            % (obj.name, meshes, len(keys), len(rows)))
    sun = next((obj for obj in bpy.data.objects if "Uma Sun" in obj.name), None)
    say("   'Uma Sun [DO NOT DELETE]' empty: %s" % ("present" if sun is not None else "MISSING"))
    if sun is not None:
        stray = [key for key in sun.keys() if key in (getattr(control, "SETTING_BY_KEY", {}) or {})]
        say("   ...and it carries %d setting(s) of its own%s" % (len(stray), "" if not stray else ": %s" % stray[:6]))

    say("")
    say("3. the drivers")
    total, ours, invalid = our_drivers(control)
    say("   %d driver(s) in the file: %d written by this add-on, %d not valid" % (total, ours, invalid))
    # Per material, not only in total. A character can carry 86 drivers that are all on the eye and decal materials
    # while every body part has none, and a total of 86 reads as "wired": the distribution is the question.
    by_role = {}
    for material in bpy.data.materials:
        tree = getattr(material, "node_tree", None)
        animated = getattr(tree, "animation_data", None)
        count = len(animated.drivers) if animated else 0
        if not count:
            continue
        name = material.name
        role = name[name.rindex("[") + 1:-1] if name.endswith("]") and "[" in name else "?"
        by_role[role] = by_role.get(role, 0) + count
    say("   by role: %s" % by_role)
    if by_role and "bdy" not in by_role and any(role in by_role for role in ("eye", "decal")):
        say("   NOTHING ON A BODY PART, and something on the eye/decal: those rows carry a `target`, so they resolve")
        say("   without a group name - while the group-input rows need one and are finding none.")
    animated_materials = [material.name for material in bpy.data.materials
                          if getattr(getattr(material, "node_tree", None), "animation_data", None)
                          and getattr(material.node_tree.animation_data, "drivers", None)]
    say("   %d material(s) carry drivers: %s" % (len(animated_materials), animated_materials[:6]))

    say("")
    say("4. does each row's target exist on a copied material")
    copies = [material for material in bpy.data.materials
              if material.get(shaders.SOURCE_PROPERTY) == shader_id]
    say("   %d material cop(y/ies) of this shader are in the file" % len(copies))
    by_name = {}
    for material in copies:
        for node in getattr(material.node_tree, "nodes", []):
            by_name.setdefault(node.name, []).append(material.name)
    unresolved = []
    for row in rows:
        target = row.get("target") or {}
        wanted = target.get("node") or target.get("group")
        if wanted:
            hit = by_name.get(wanted) or [name for key, names in by_name.items()
                                          if key.split(".")[0] == wanted for name in names]
            if not hit:
                unresolved.append((row.get("key"), wanted))
    if unresolved:
        say("   %d row(s) address a node no copy carries: %s" % (len(unresolved), unresolved[:8]))
    else:
        say("   every row's target node is present on a copy")

    say("")
    say("VERDICT")
    if invalid:
        say("   %d driver(s) do not resolve - they read as zero, which is what makes a slider look inert." % invalid)
    elif not ours:
        say("   no driver of this add-on's was found: the property values are plain numbers, so the panel writes")
        say("   a value nothing reads. The step that adds drivers is the one to look at, not the panel.")
    elif unresolved:
        say("   drivers exist but %d row(s) address nodes that are not in the file." % len(unresolved))
    else:
        say("   drivers exist, resolve, and address nodes that are present - the panel should work on this file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
