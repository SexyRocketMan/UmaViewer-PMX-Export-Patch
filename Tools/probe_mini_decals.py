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
    root = obj
    while root.parent is not None:
        root = root.parent
    found, stack = [], [root]
    while stack:
        current = stack.pop()
        if current.type == 'MESH':
            found.append(current)
        stack.extend(current.children)
    materials = []
    for mesh_object in sorted(found, key=lambda item: item.name):
        for slot in mesh_object.material_slots:
            if slot.material is not None and slot.material not in materials:
                materials.append(slot.material)
    return materials


def map_alpha(material):
    """The alpha channel of the first image the material samples: what a sheet's transparency lives in."""
    if material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image is not None:
            return bool(node.image.depth == 32 or node.image.channels == 4)
    return None


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    path = argv[0]
    shader = argv[argv.index("--shader") + 1] if "--shader" in argv else "example-1.0"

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
          % (manifest["id"], ", ".join(manifest.get("supports") or []), len(decals), sorted(decals)))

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
    return 0


if __name__ == "__main__":
    sys.exit(main())
