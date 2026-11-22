"""How an imported model's metadata compares with what this pipeline writes, and what a Shading run does to it.

    blender --background --factory-startup --python Tools/probe_old_exports.py -- <file-or-folder> [more ...] [--shade]

Exports made before the metadata work carry no version line in their model info, no outline normal set (the pmx has
`extraUV=3`) and none of the per-material tokens the cutout reads. This reports, per model: the version line it carries,
its UV layers, how many materials carry a comment and how many carry our tokens, and - with `--shade` - what
`Shading + Outlines` leaves behind (materials, slots, shell and mask count).

Read-only. `--shade` edits the imported copy in memory; no file is written.
"""
import os
import re
import sys
import traceback

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SHADE = "--shade" in argv
TARGETS = [value for value in argv if not value.startswith("--")]

#: The tokens the exporter writes per material; an older export has none of them.
TOKENS = ("cutoff_type=", "cutoff=", "triple=", "scroll=", "blend=")
_VERSION_LINE = re.compile(r"UmaViewer\s+([^\s,]+)", re.IGNORECASE)
_METADATA_LINE = re.compile(r"metadata format:\s*(\d+)", re.IGNORECASE)
_MORPH_NAMES_LINE = re.compile(r"morph_names\s*=\s*([a-z_]+)", re.IGNORECASE)
LAYER = "UV4"


def models():
    """Every `.pmx` named, or found under a named folder."""
    found = []
    for target in TARGETS:
        if os.path.isdir(target):
            for root, _dirs, files in os.walk(target):
                found += [os.path.join(root, name) for name in files if name.lower().endswith(".pmx")]
        elif os.path.exists(target):
            found.append(target)
    return found


def load(path):
    """Import one model into an empty file and return `(body, root)`."""
    import addon_utils
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    root = None
    for obj in bpy.data.objects:
        if getattr(obj, "mmd_type", "") == 'ROOT':
            root = obj
            break
    return body, root


def describe(body, root):
    """The metadata facts, as `(key, value)` pairs."""
    mmd_root = getattr(root, "mmd_root", None)
    text = ""
    for attribute in ("comment_text", "comment_e_text"):
        block = bpy.data.texts.get(str(getattr(mmd_root, attribute, "") or ""))
        if block is not None:
            text += " " + block.as_string()
    version = _VERSION_LINE.search(text)
    metadata = _METADATA_LINE.search(text)
    comments = 0
    tokens = 0
    for material in body.data.materials:
        comment = str(getattr(getattr(material, "mmd_material", None), "comment", "") or "")
        if comment.strip():
            comments += 1
        if any(token in comment for token in TOKENS):
            tokens += 1
    layers = [layer.name for layer in body.data.uv_layers]
    morph = _MORPH_NAMES_LINE.search(text)
    return [("version", version.group(1) if version else "-"),
            ("metadata", metadata.group(1) if metadata else "-"),
            ("morphs", morph.group(1) if morph else "-"),
            ("uv4", "yes" if LAYER in layers else "NO"),
            ("uvs", str(len(layers))),
            ("materials", str(len(body.data.materials))),
            ("commented", str(comments)),
            ("tokens", str(tokens))]


def shade(body):
    """`Shading + Outlines` on this model; returns the facts about what was left behind."""
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    result = bpy.ops.uma.apply_shading_with_outlines()
    data = body.data
    attribute = data.attributes.get("uma_shell_slot")
    values = [entry.value for entry in attribute.data] if attribute is not None else []
    plain = next((index for index, material in enumerate(data.materials)
                  if material is not None and material.name.startswith("Uma Outline Material")), None)
    shells = [modifier.node_group.name for modifier in body.modifiers
              if modifier.type == 'NODES' and modifier.node_group is not None
              and 'Outline' in modifier.node_group.name]
    return [("result", str(result)),
            ("slots", str(len(data.materials))),
            ("shell", "yes" if shells else "NO"),
            ("shelled", str(sum(1 for value in values if value >= 0))),
            ("uncovered", str(sum(1 for value in values if value < 0))),
            ("masks", str(len({value for value in values if value >= 0 and value != plain})))]


def main():
    paths = models()
    if not paths:
        print("no .pmx found: pass a file or a folder after `--`")
        return 2
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    print("MODELS %d" % len(paths))
    tallies = {"version": 0, "uv4": 0, "shell": 0, "tokens": 0, "failed": 0}
    for path in paths:
        print("#### %s" % os.path.join(os.path.basename(os.path.dirname(path)), os.path.basename(path)))
        try:
            body, root = load(path)
            rows = describe(body, root)
            print("   " + "  ".join("%s=%s" % pair for pair in rows))
            facts = dict(rows)
            tallies["version"] += 1 if facts["version"] != "-" else 0
            tallies["uv4"] += 1 if facts["uv4"] == "yes" else 0
            tallies["tokens"] += 1 if facts["tokens"] != "0" else 0
            if SHADE:
                shaded = shade(body)
                print("   " + "  ".join("%s=%s" % pair for pair in shaded))
                tallies["shell"] += 1 if dict(shaded)["shell"] == "yes" else 0
        except Exception as error:                                # noqa: BLE001 - one model must not stop the run
            tallies["failed"] += 1
            print("   FAILED %s: %s" % (type(error).__name__, error))
            traceback.print_exc()
    print("SUMMARY %s" % "  ".join("%s=%d" % (key, value) for key, value in tallies.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
