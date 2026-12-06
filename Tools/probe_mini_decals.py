"""Ask a mini's own materials what they are, so "keep it on mmd's shader" can be a decision rather than a shrug.

    blender --background --factory-startup --python Tools/probe_mini_decals.py -- <mini.pmx> [--shader example-1.0]

A chibi's cheek, brows and mouth arrive as **overlay sheets** - a small copy of the face carrying only that feature,
drawn over the skin with the transparency baked into its map. Two facts decide what a `Shading` pass can do with one,
and neither is visible from the part names:

- whether the material carries a token that already calls it a decal (`blend=multiply`, `scroll=`), because that is
  what puts it in `MorphDrivers.decal_materials()` and sends it to `apply_decal_material` instead of a body shader;
- whether the map it samples has an alpha channel to keep, because a shader that drops alpha paints the sheet's
  transparent area.

Per material it prints the part rule the chosen manifest's `parts` list resolves, the tokens, the alpha, and which of
the three routes the shading loop would take: `part(<id>)`, `decal`, or `stock` (untouched, which is the reported
symptom). The counts at the end are what a change to the manifest or the decal set has to move.
"""
import sys

import addon_utils
import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
IMPORT_SCALE = 0.08


def modules():
    import importlib
    return (importlib.import_module(ADDON + "." + OPERATORS + ".Umashader"),
            importlib.import_module(ADDON + "." + OPERATORS + ".MorphDrivers"),
            importlib.import_module(ADDON + "." + OPERATORS + ".ShaderManifest"))


def enable():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)


def character_materials(obj):
    materials = []
    for mesh_object in character_parts(obj):
        for slot in mesh_object.material_slots:
            if slot.material is not None and slot.material not in materials:
                materials.append(slot.material)
    return materials


def character_parts(obj):
    """Every mesh under the same root, in name order - re-read after a step that separates one."""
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


def map_alpha(material):
    """The alpha channel of the first image the material samples: what a sheet's transparency lives in."""
    if material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image is not None:
            return bool(node.image.depth == 32 or node.image.channels == 4)
    return None


def apply_decal_from(library, umashader, morph_drivers, manifest, parts):
    """Append one library and put its decal master on the overlay sheets, the way a Shading pass does.

    The overlay names come from the parts `Fix mini` names, which is the set a mini's Shading pass has to add to the
    token-derived decal set: `_cheek` is already there by its `blend=multiply`, `_mayu` and `_mouth` carry no token at
    all. Running the add-on's own `apply_decal_material` against a chosen library is what makes "the master is right"
    a measurement rather than a reading of the node tree.
    """
    import os
    library = os.path.abspath(library)
    print("library %s" % library)
    # `libraries.load` rather than the append operator: the operator needs a full datablock path and refuses in
    # background mode without one, and this probe is run headless.
    with bpy.data.libraries.load(library, link=False) as (data_from, data_to):
        wanted = next((name for name in data_from.collections if "Icosphere" in name), None)
        if wanted is not None:
            data_to.collections.append(wanted)
    collection = bpy.data.collections.get(wanted) if wanted else None
    if collection is not None and collection.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(collection)
    masters = umashader.library_masters(collection, manifest) if collection is not None else {}
    print("masters from %s: %s" % (os.path.basename(library),
                                   ", ".join("%s=%s" % (role, item.name) for role, item in sorted(masters.items()))))

    overlay = set()
    for material in character_materials(parts[0]):
        bare = umashader.base_material_name(material.name).lower()
        if "_cheek" in bare or "_mayu" in bare or "_mouth" in bare:
            overlay.add(umashader.base_material_name(material.name))
    names = morph_drivers.decal_materials() | overlay
    print("decal set: %d name(s) - %s" % (len(names), ", ".join(sorted(names))))

    report = umashader.apply_decal_material(manifest, masters, names, parts)
    print("apply_decal_material: %d material(s), %d map(s) bound" % (report["materials"], report["bound"]))
    for note in report["notes"]:
        print("  note: %s" % note)

    print("")
    print("%-40s %-8s %-7s %-6s %-9s %s" % ("overlay material after", "role", "map", "alpha", "blended", "what it samples"))
    for material in character_materials(parts[0]):
        tree = material.node_tree
        if tree is None:
            continue
        image = next((node for node in tree.nodes if node.type == 'TEX_IMAGE' and node.image), None)
        # The alpha the sheet is drawn with: a mix shader whose factor is the map's own alpha keeps the overlay clear
        # where the art is, and a material with no such link paints its transparent area.
        keeps_alpha = any(link.from_node.type == 'TEX_IMAGE' and link.from_socket.name == 'Alpha'
                          for link in tree.links)
        print("%-40s %-8s %-7s %-6s %-9s %s"
              % (material.name[:40], material.get("uma_shader_role") or "-", bool(image), keeps_alpha,
                 getattr(material, "blend_method", "-"),
                 (image.image.name if image is not None and image.image else "-")[:28]))
    return 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    path = argv[0]
    shader = argv[argv.index("--shader") + 1] if "--shader" in argv else "example-1.0"
    shade = "--shade" in argv

    enable()
    umashader, morph_drivers, shader_manifest = modules()
    manifest, problems = shader_manifest.load(shader)
    if manifest is None:
        print("no manifest %r: %s" % (shader, "; ".join(problems)))
        return 2
    for problem in problems:
        print("manifest problem: %s" % problem)
    bpy.ops.mmd_tools.import_model(filepath=path, scale=IMPORT_SCALE, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    body = max((obj for obj in bpy.data.objects if obj.type == 'MESH'), key=lambda obj: len(obj.data.polygons))
    materials = character_materials(body)

    # Read *after* the import: the set is built from the materials the file holds, so asking before one is loaded
    # answers for the empty file and reports every decal missing.
    decals = morph_drivers.decal_materials()
    print("manifest %s (supports %s), %d decal material(s) from the tokens: %s"
          % (manifest["id"], ", ".join(manifest.get("uma_types") or []), len(decals), sorted(decals)))

    folds = {"part": 0, "decal": 0, "stock": 0}
    print("")
    print("%-38s %-14s %-8s %-6s %-7s %s" % ("material", "route", "alpha", "map", "blend", "tokens"))
    for material in materials:
        comment = getattr(getattr(material, "mmd_material", None), "comment", "") or ""
        rule = umashader.part_rule(manifest, material.name)
        bare = umashader.base_material_name(material.name)
        is_decal = any(bare == entry or bare.startswith(entry + ".") for entry in decals)
        if is_decal:
            route = "decal"
        elif rule is not None:
            route = "part(%s)" % rule.get("id")
        else:
            route = "stock"
        folds["decal" if is_decal else ("part" if rule is not None else "stock")] += 1
        tokens = [token.strip() for token in comment.replace(";", ",").split(",")
                  if token.strip() and ("=" in token)]
        print("%-38s %-14s %-8.3f %-6s %-7s %s"
              % (material.name[:38], route, material.diffuse_color[3], map_alpha(material),
                 getattr(getattr(material, "mmd_material", None), "alpha", "?"), " ".join(tokens) or "-"))

    print("")
    print("%d material(s): %d by a part rule, %d as a decal, %d left stock"
          % (len(materials), folds["part"], folds["decal"], folds["stock"]))

    if "--library" in argv:
        library = argv[argv.index("--library") + 1]
        for obj in bpy.data.objects:
            obj.select_set(obj.type == 'MESH' and obj is body)
        bpy.context.view_layer.objects.active = body
        if "mini" in (manifest.get("uma_types") or []):
            print("FIX MINI %s" % (bpy.ops.uma.fixmini(),))
        return apply_decal_from(library, umashader, morph_drivers, manifest, character_parts(body))

    if shade:
        # What a real Shading pass does with them. The library's own carrier is the only place a master material can be
        # found, so the roles it provides are read out of it: a role the library does not carry is a role every copy
        # silently skips. The *scene* has to name the shader: the operator reads its own choice from `uma_scene`, not
        # the id this probe was handed, and a scene that names nothing shades with the default.
        bpy.context.scene.uma_scene.shader = shader
        for obj in bpy.data.objects:
            obj.select_set(obj.type == 'MESH' and obj is body)
        bpy.context.view_layer.objects.active = body
        if "mini" in (manifest.get("uma_types") or []) and body.data.polygons:
            print("FIX MINI %s" % (bpy.ops.uma.fixmini(),))
        # `Fix mini` separates the parts, so the object the pass is started from has to be resolved again - and the
        # operator insists on exactly one selected.
        parts = character_parts(body)
        for obj in bpy.data.objects:
            obj.select_set(False)
        target = sorted(parts, key=lambda item: item.name)[0] if parts else body
        target.select_set(True)
        bpy.context.view_layer.objects.active = target
        try:
            print("SHADING %s" % (bpy.ops.uma.apply_shader(),))
        except Exception as problem:                       # noqa: BLE001 - a poll failure is an answer too
            print("SHADING refused: %s" % problem)
        print("")
        for candidate in bpy.data.collections:
            found = umashader.library_masters(candidate, manifest)
            if found:
                print("masters in %r: %s" % (candidate.name,
                                             ", ".join("%s=%s" % (role, item.name)
                                                       for role, item in sorted(found.items()))))
        print("")
        print("%-42s %-10s %s" % ("material after shading", "role", "source"))
        for material in character_materials(body):
            print("%-42s %-10s %s" % (material.name[:42],
                                      material.get(shader_manifest.ROLE_PROPERTY) or "-",
                                      material.get(shader_manifest.SOURCE_PROPERTY) or "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
