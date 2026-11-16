"""A Shading run may change what a material *looks like*, never how it is *drawn*.

    blender --background --factory-startup --python Tools/verify_shading_settings.py -- <out.txt> [<model.pmx>] [--selftest]

Three things this asks, all of them silent when they are wrong:

1. **Presentation survives the copy.** A shaded copy is `library master.copy()`, so it inherits the *master's*
   `blend_method` / `surface_render_method` / `use_backface_culling` / `show_transparent_back`, not the values the
   material it replaced carried. Measured on `1001_00.pmx` before the fix: 3 slots came out `BLENDED -> DITHERED`
   (`BLEND -> HASHED`), 8 lost backface culling and 19 lost `show_transparent_back`. A blended material - a pair of
   glasses is the case that found this - shaded by this add-on renders alpha-hashed instead of blended.
   **The decal role is exempt and checked separately**, because those copies are deliberately not a re-skin of the
   slot's material: they are the library's unlit `Uma Decal`, and the run gives them the library's presentation on
   purpose. What a decal must never be is opaque, and that is the second check.
2. **A decal copy is still transparent.** The whole point of the decal material is an alpha-blended overlay; a copy
   that lands on `OPAQUE` is a decal drawn as a black rectangle, and nothing raises.
3. **The solid-view texture is a texture, not the material output.** "Texture" colour in Solid view draws the image
   node that is *active* in the tree. Measured before the fix: **0 of 88 copies had an image node active** - the
   active node was the material output (31), a decal tint (46) or a frame (8) - so solid view showed whatever Blender
   picked. The rule now is that the recipe's `source` row (the model's own map) ends up active. Materials the run did
   not shade (the `[stock]` parts it only renames) are out of scope: they are not the add-on's copies.

The run is also one-shot: shading a second time has to change none of the above, or "it is fine when I shade it once"
is the whole story.

`--selftest` checks the checker: a snapshot pair carrying each defect is fed in and every check has to go red, so
"it crashed" and "it passed" cannot look alike.
"""
import json
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
#: The fields that decide how a material is drawn. They belong to the material being replaced.
PRESENTATION_FIELDS = ("blend_method", "surface_render_method", "use_backface_culling", "show_transparent_back")
#: Blend methods that mean "this material can be seen through".
TRANSPARENT_BLEND = ("BLEND", "HASHED")
DEFAULT_MODEL = os.path.join(HERE, "..", "HeadlessExports", "1001_00.pmx")


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    selftest = "--selftest" in argv
    rest = [a for a in argv if not a.startswith("--")]
    out = rest[0] if rest else None
    model = rest[1] if len(rest) > 1 else DEFAULT_MODEL
    return out, model, selftest


def snapshot():
    """Every material slot on every mesh: what decides its look, and what solid view would draw."""
    rows = []
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH':
            continue
        for index, slot in enumerate(obj.material_slots):
            material = slot.material
            if material is None or not material.node_tree:
                continue
            tree = material.node_tree
            images = [node for node in tree.nodes if node.type == 'TEX_IMAGE' and node.image]
            active = tree.nodes.active
            rows.append({
                "object": obj.name,
                "slot": index,
                "material": material.name,
                "ours": bool(material.get("uma_shader_source")),
                "role": material.get("uma_shader_role") or "",
                "images": sorted(node.name for node in images),
                "active_node": active.name if active else None,
                "active_is_image": bool(active is not None and active.type == 'TEX_IMAGE'),
                "presentation": {field: getattr(material, field, None) for field in PRESENTATION_FIELDS},
            })
    return rows


def bare(name):
    """The material name without this add-on's ` [role]` suffix."""
    return name.split(" [")[0]


def check_presentation(before, after):
    """A copy keeps the presentation of the material it replaced - except a decal, which is a different material.

    Compared per **material**, not per slot: the run splits the face into its own object, so three objects carry the
    same materials afterwards, and presentation belongs to the datablock. Compared by name because the copy is named
    after the material it replaced (`mtl_x` -> `mtl_x [bdy]`).
    """
    was = {}
    for row in before:
        was.setdefault(bare(row["material"]), row["presentation"])
    problems = []
    checked = set()
    for row in after:
        if row["role"] == "decal":
            continue
        name = bare(row["material"])
        if name not in was or name in checked:
            continue
        checked.add(name)
        for field in PRESENTATION_FIELDS:
            if was[name][field] != row["presentation"][field]:
                problems.append("%s: %s %r -> %r"
                                % (row["material"], field, was[name][field], row["presentation"][field]))
    return problems


def check_decals_transparent(after):
    """The decal copy keeps the library's presentation, but it still has to be a see-through material."""
    problems = []
    for row in after:
        if row["role"] != "decal":
            continue
        method = row["presentation"]["blend_method"]
        surface = row["presentation"]["surface_render_method"]
        if method not in TRANSPARENT_BLEND:
            problems.append("%s[%d] %s is a decal drawn as %r (surface %r): a decal that is not see-through "
                            "is a black rectangle" % (row["object"], row["slot"], row["material"], method, surface))
    return problems


def check_active_texture(after):
    """A copy the add-on made has to leave one of its images active, or solid view shows something nobody chose."""
    problems = []
    for row in after:
        if not row["ours"] or not row["images"]:
            continue
        if not row["active_is_image"]:
            problems.append("%s[%d] %s binds %s but its active node is %r"
                            % (row["object"], row["slot"], row["material"], row["images"][:3], row["active_node"]))
    return problems


def check_idempotent(first, second):
    """A second run must not move the presentation or the solid-view node it already set."""
    key = lambda row: (row["object"], row["slot"])
    was = {key(row): row for row in first}
    problems = []
    for row in second:
        original = was.get(key(row))
        if original is None:
            continue
        if original["presentation"] != row["presentation"]:
            changed = {f: (original["presentation"][f], row["presentation"][f])
                       for f in PRESENTATION_FIELDS
                       if original["presentation"][f] != row["presentation"][f]}
            problems.append("%s[%d] %s: a re-run moved %s" % (row["object"], row["slot"], row["material"], changed))
        if row["ours"] and row["images"] and original["active_node"] != row["active_node"]:
            problems.append("%s[%d] %s: a re-run moved the active node %r -> %r"
                            % (row["object"], row["slot"], row["material"],
                               original["active_node"], row["active_node"]))
    return problems


def run(model):
    for module in ("bl_ext.blender_org.mmd_tools", "bl_ext.user_default.uma_addon"):
        bpy.ops.preferences.addon_enable(module=module)
    bpy.ops.mmd_tools.import_model(filepath=model, scale=0.08, types={'MESH', 'ARMATURE'},
                                   clean_model=False, remove_doubles=False)
    before = snapshot()
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
    target = next((obj for obj in meshes if obj.parent is not None), meshes[0])

    def shade():
        bpy.ops.object.select_all(action='DESELECT')
        target.select_set(True)
        bpy.context.view_layer.objects.active = target
        return bpy.ops.uma.apply_shader()

    first = shade()
    after_once = snapshot()
    second = shade()
    after_twice = snapshot()
    return before, after_once, after_twice, first, second


CHECKS = [
    ("presentation survives the copy", lambda b, a, a2: check_presentation(b, a)),
    ("a decal copy is still see-through", lambda b, a, a2: check_decals_transparent(a)),
    ("every copy leaves an image active", lambda b, a, a2: check_active_texture(a)),
    ("a second run changes nothing", lambda b, a, a2: check_idempotent(a, a2)),
]


def selftest_rows():
    """A one-material snapshot pair that is correct, plus the three defects."""
    good = [{"object": "m", "slot": 0, "material": "x [bdy]", "ours": True, "role": "default",
             "images": ["Diffuse Map"], "active_node": "Diffuse Map", "active_is_image": True,
             "presentation": {"blend_method": "BLEND", "surface_render_method": "BLENDED",
                              "use_backface_culling": True, "show_transparent_back": True}},
            {"object": "m", "slot": 1, "material": "d [decal]", "ours": True, "role": "decal",
             "images": ["Decal Map"], "active_node": "Decal Map", "active_is_image": True,
             "presentation": {"blend_method": "BLEND", "surface_render_method": "BLENDED",
                              "use_backface_culling": False, "show_transparent_back": True}}]
    broken = json.loads(json.dumps(good))
    broken[0]["presentation"]["surface_render_method"] = "DITHERED"       # the copy took the master's
    broken[0]["presentation"]["blend_method"] = "HASHED"
    broken[0]["active_is_image"] = False                                   # solid view shows the output
    broken[0]["active_node"] = "Material Output"
    broken[1]["presentation"]["blend_method"] = "OPAQUE"                   # a decal that cannot be seen through
    return good, broken


out_path, model, selftest = arguments()
report = []
failures = 0

if selftest:
    good, broken = selftest_rows()
    report.append("selftest - each check against a copy carrying its own defect")
    cases = [
        ("presentation survives the copy", check_presentation(good, broken)),
        ("a decal copy is still see-through", check_decals_transparent(broken)),
        ("every copy leaves an image active", check_active_texture(broken)),
        ("a second run changes nothing", check_idempotent(good, broken)),
    ]
    for title, problems in cases:
        if problems:
            report.append("  ok    %-38s catches it: %s" % (title, problems[0][:110]))
        else:
            failures += 1
            report.append("  FAIL  %-38s passed the broken copy - the check cannot fail" % title)
    report.append("")
    report.append("RESULT: %s - selftest, %d failure(s)" % ("FAIL" if failures else "PASS", failures))
else:
    report.append("model: %s" % model)
    before, after_once, after_twice, first, second = run(model)
    report.append("apply_shader -> %s then %s | slots %d -> %d" % (set(first), set(second),
                                                                  len(before), len(after_once)))
    for title, check in CHECKS:
        problems = check(before, after_once, after_twice)
        if problems:
            failures += 1
            report.append("  FAIL  %s (%d)" % (title, len(problems)))
            report.extend("          %s" % p for p in problems[:10])
        else:
            report.append("  ok    %s" % title)
    report.append("")
    report.append("RESULT: %s - %d check(s), %d failure(s)" % ("FAIL" if failures else "PASS", len(CHECKS), failures))

text = "\n".join(report)
print(text)
if out_path:
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
sys.exit(1 if failures else 0)
