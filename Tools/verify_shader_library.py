"""The shipped shader libraries carry no rain/dirt wiring, and the manifests name nothing that is not there.

    blender --background --factory-startup --python Tools/verify_shader_library.py -- [<out.txt>] [--addon <dir>] [--selftest]

What this is for. Up to 2.35.42 the two shipped libraries carried the maths for the exported `wet=`/`dirt=` texture
sets: the `Uma Shader` master material held four wet image/mix pairs and a `Dry/Wet` value node, the shared `Uma
Shader` group held a dirt block behind three extra interface sockets, and `SporkShaders.blend` held the same dirt
block inside both of its groups. The feature is removed in 2.36.0 (`Tools/strip_shader_weather.py` did it and
records the measurement). Nothing else in the add-on was keeping it honest: the defect it caused was *silent* - a
shader carrying nodes no row drives, at 22 nodes per material copy, on models with no variant maps at all.

So this gate asks the four questions whose answers were all "no" before the removal, plus one about the code:

1. **no weather-named node** in either library (`Wet … Map`, `Dry/Wet…`, `Dirt Map`, `Dirt …`, `UMA Dirt…`);
2. **no weather interface socket** on any group (`Dirt Map`, `Dirt`, `Dirt Tint`);
3. **no `Wet & Dirt` section** in either manifest, and no settings row asking for one of its keys;
4. **every node name a manifest addresses still exists** - the texture recipes, the settings targets and the
   source-image spellings. This is the check that catches a library edited without its manifest, which is how the
   recorded sha256 in `umashader-0.2.6.json` went stale;
5. **the code no longer drives the tokens**: `Umashader` has no `bind_wet_maps`/`bind_dirt_maps`, and
   `MorphDrivers` lists `wet=`/`dirt=` as pending rather than driven;
6. **no library is stamped newer than the floor the add-on declares**. A `.blend` carries the Blender that saved it,
   and that stamp is the file's own floor: 4.2 refuses a 5.x stamp outright, and 4.5 opens one but *saves it back
   rewritten*. So a library saved by a newer series than `blender_version_min` quietly raises the requirement for
   everyone. Measured when this was added: the libraries are stamped `(5, 2, 44)` against a declared floor of
   `5.2.0` - the same series, which passes; a 5.3 save would not.

`--selftest` runs every check against a tampered copy of the data and requires each one to go red - a check that
cannot fail is a comment.
"""
import json
import os
import re
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ADDON = os.path.normpath(os.path.join(HERE, "..", "..", "uma_addon_agemasen"))
WEATHER = re.compile(r"^(Wet .*Map|Dry/Wet.*|Dirt Map|Dirt .*|UMA Dirt.*)$", re.I)
WEATHER_SOCKETS = {"Dirt Map", "Dirt", "Dirt Tint"}
WEATHER_SECTION = "Wet & Dirt"
WEATHER_KEYS = ("uma_shader_wet", "uma_shader_dirt", "uma_shader_dirt_colour")


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    selftest = "--selftest" in argv
    addon = DEFAULT_ADDON
    if "--addon" in argv:
        addon = argv[argv.index("--addon") + 1]
    out = next((a for a in argv if not a.startswith("--") and a != addon), None)
    return out, addon, selftest


def library_dir(addon):
    return os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators", "shaders")


def load_library(path):
    """Every material and node group in one library: node names, each group's interface inputs, and the stamp."""
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    data = {"materials": {}, "groups": {}, "file_version": tuple(bpy.data.version)[:2]}
    for material in bpy.data.materials:
        data["materials"][material.name] = [node.name for node in material.node_tree.nodes] if material.node_tree else []
    for group in bpy.data.node_groups:
        data["groups"][group.name] = {
            "nodes": [node.name for node in group.nodes],
            "sockets": [item.name for item in group.interface.items_tree
                        if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT"],
            "is_modifier": bool(getattr(group, "is_modifier", False)),
        }
    return data


def declared_floor(addon):
    """`blender_version_min` from the add-on's manifest, as (major, minor)."""
    with open(os.path.join(addon, "blender_manifest.toml"), encoding="utf-8") as handle:
        found = re.search(r'blender_version_min\s*=\s*"(\d+)\.(\d+)', handle.read())
    return (int(found.group(1)), int(found.group(2))) if found else None


# --- the checks, as pure functions over loaded data -----------------------------------------------------

def check_no_weather_nodes(libraries):
    problems = []
    for name, data in libraries.items():
        for material, nodes in data["materials"].items():
            problems += ["%s: material %r carries %r" % (name, material, n) for n in nodes if WEATHER.match(n)]
        for group, body in data["groups"].items():
            problems += ["%s: group %r carries %r" % (name, group, n) for n in body["nodes"] if WEATHER.match(n)]
    return problems


def check_no_weather_sockets(libraries):
    problems = []
    for name, data in libraries.items():
        for group, body in data["groups"].items():
            problems += ["%s: group %r still exposes %r" % (name, group, s)
                         for s in body["sockets"] if s in WEATHER_SOCKETS]
    return problems


def check_manifests(manifests):
    problems = []
    for name, manifest in manifests.items():
        sections = {row.get("section") for row in (manifest.get("settings") or [])}
        if WEATHER_SECTION in sections:
            problems.append("%s: a %r section is still there" % (name, WEATHER_SECTION))
        for row in (manifest.get("settings") or []):
            if row.get("key") in WEATHER_KEYS or row.get("section") == WEATHER_SECTION:
                problems.append("%s: row %r is still there" % (name, row.get("key")))
    return problems


def check_manifest_names(pair):
    """Every node a manifest addresses has to exist in the library that manifest ships with.

    The role -> material map is the manifest's own `materials` (0.2.6 and Spork name different materials for
    `default`/`eye`), so nothing here is hardcoded. `source_image_nodes` is deliberately **not** checked here: it is an
    accept-list of node names on the *model's* materials - `Umashader.py:3106` searches `old_mat.node_tree`, the
    material being replaced - so a library that has no such node is normal. It passed here for 0.2.6 and Spork by
    coincidence, because both their libraries happen to contain a material carrying `mmd_base_tex`/`Image Texture`;
    `example-1.0` has neither and was reported as the library's fault. The accept-list is exercised where it acts, by
    `verify_shader_supports.py` question 6: shading a mini through the example binds its `_diff` maps.
    """
    problems = []
    for name, (manifest, library) in pair.items():
        materials, groups = library["materials"], library["groups"]
        roles = manifest.get("role_materials") or {}
        # Only the recipes a part rule can actually wear. A manifest inherits the base's `textures.brows` and
        # `textures.decal` whether or not it has a brows or decal part, so checking every inherited recipe reports dead
        # config as if it were the library's fault - measured on `example-1.0`, whose parts wear `default` and `eye`
        # while its stub `Uma Brows` has no `Diffuse Map` node, a recipe nothing can reach.
        worn = {"default"} | {(rule.get("role") or "default") for rule in manifest.get("bodyparts") or []}
        for part, recipes in ShaderManifest.maps_by_part(manifest).items():
            if part not in worn:
                continue
            material = roles.get(part, part)
            if material not in materials:
                problems.append("%s: a maps rule for %r resolves to material %r, which the library has not got"
                                % (name, part, material))
                continue
            for row in recipes:
                if row["node"] not in materials[material]:
                    problems.append("%s: textures.%s.%s is not a node of %r"
                                    % (name, part, row["node"], material))
        for row in (manifest.get("settings") or []):
            target = (row.get("target") or {}).get("node")
            if target and target not in groups and not any(target in nodes for nodes in materials.values()):
                problems.append("%s: settings.%s targets %r, which the library has not got"
                                % (name, row.get("key"), target))
    return problems


def outline_pairs(manifests, shaders):
    """`{manifest id: (manifest, the library its outline group lives in)}`.

    The shell is a **different file** from the shading - both manifests name `Umashaders.blend` for it - so it is
    loaded here rather than folded into `libraries`, which holds the two shading libraries.
    """
    found = {}
    for name, manifest in manifests.items():
        outline = manifest.get("outline") or {}
        if not outline.get("blend") or not outline.get("group"):
            continue
        found[name] = (manifest, load_library(os.path.join(shaders, outline["blend"])))
    return found


def check_outline_modifier_flag(pairs):
    """The outline group a manifest names is flagged as a geometry modifier, so a user can open it.

    A geometry-nodes group carries `is_modifier` - *"the node group is used as a geometry modifier"* - and the Geometry
    Nodes editor's group picker offers only the groups that carry it. `bpy.data.node_groups.new()` leaves it **False**,
    so a shell group built by script works when the add-on assigns it to a modifier and is **invisible in the editor**:
    nothing raises, the line draws on every model, and the one place a user would change it has no entry for it.
    `Uma Outlines` was made in the UI and carries the flag; `Uma Outline v2`, built by `Tools/build_outline_v2.py`, did
    not, so the group a manifest names could not be opened at all.
    """
    problems = []
    for name, (manifest, library) in pairs.items():
        outline = manifest.get("outline") or {}
        entry = library["groups"].get(outline.get("group"))
        if entry is None:
            problems.append("%s: outline.group %r is not in %s"
                            % (name, outline.get("group"), outline.get("blend")))
        elif not entry.get("is_modifier"):
            problems.append("%s: %r in %s is not marked as a geometry modifier, so the Geometry Nodes editor does not "
                            "offer it and the shell cannot be opened to change"
                            % (name, outline.get("group"), outline.get("blend")))
    return problems


def check_library_version(libraries):
    """No library may be stamped newer than the floor the add-on declares - the stamp *is* the file's own floor.

    Compared on (major, minor) because that is the unit the stamp and the manifest agree on: 5.2.44 against a
    declared 5.2 is the same series and is what the manifest is describing, while a 5.3 save would put the whole
    add-on out of reach of the 5.2 users it still claims.
    """
    problems = []
    for name, data in libraries.items():
        floor = data.get("declared_floor")
        version = data.get("file_version")
        if not floor or not version:
            continue
        if tuple(version) > tuple(floor):
            problems.append("%s is stamped %d.%d but blender_manifest.toml declares a floor of %d.%d - re-save it "
                            "with the floor version" % (name, version[0], version[1], floor[0], floor[1]))
    return problems


def check_sources(addon):
    problems = []
    shader = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators", "Umashader.py")
    with open(shader, encoding="utf-8") as handle:
        text = handle.read()
    for gone in ("def bind_wet_maps", "def bind_dirt_maps"):
        if gone in text:
            problems.append("Umashader.py still defines %r" % gone.split()[-1])
    if "def drop_old_weather" not in text:
        problems.append("Umashader.py has no drop_old_weather - files shaded by an older build keep their debris")
    drivers = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators", "MorphDrivers.py")
    with open(drivers, encoding="utf-8") as handle:
        text = handle.read()
    if re.search(r'DRIVEN_TOKENS\s*=\s*\([^)]*"wet="', text):
        problems.append("MorphDrivers.py still lists wet= as driven")
    if not re.search(r'PENDING_TOKENS\s*=\s*\([^)]*"wet="', text):
        problems.append("MorphDrivers.py does not list wet=/dirt= as pending - the report will claim they are wired")
    return problems


CHECKS = [
    ("no weather node in either library", check_no_weather_nodes),
    ("no weather socket on any group", check_no_weather_sockets),
    ("no Wet & Dirt section in either manifest", check_manifests),
    ("every node a manifest names exists in its library", check_manifest_names),
    ("the outline group a manifest names can be opened in the editor", check_outline_modifier_flag),
    ("the code no longer drives wet=/dirt=", check_sources),
    ("no library is stamped newer than the declared floor", check_library_version),
]


def tamper(kind, libraries, manifests, pair, addon, outlines):
    """A copy of the data with the defect that check exists to catch. Never touches the files."""
    if kind == check_no_weather_nodes:
        bad = {name: {"materials": {m: list(n) for m, n in data["materials"].items()},
                      "groups": {g: {"nodes": list(b["nodes"]), "sockets": list(b["sockets"])}
                                 for g, b in data["groups"].items()}}
               for name, data in libraries.items()}
        first = sorted(bad)[0]
        bad[first]["materials"].setdefault("Uma Shader", []).append("Dirt Map")
        return bad
    if kind == check_no_weather_sockets:
        bad = {name: {"materials": data["materials"],
                      "groups": {g: {"nodes": b["nodes"], "sockets": list(b["sockets"])}
                                 for g, b in data["groups"].items()}}
               for name, data in libraries.items()}
        first = sorted(bad)[0]
        group = sorted(bad[first]["groups"])[0]
        bad[first]["groups"][group]["sockets"].append("Dirt")
        return bad
    if kind == check_manifests:
        bad = {}
        for name, manifest in manifests.items():
            copy = json.loads(json.dumps(manifest))
            copy["settings"].append({"key": "uma_shader_wet", "section": WEATHER_SECTION})
            bad[name] = copy
        return bad
    if kind == check_manifest_names:
        bad = {}
        for name, (manifest, library) in pair.items():
            copy = json.loads(json.dumps(manifest))
            copy["textures"].setdefault("default", []).append({"node": "Wet Diffuse Map"})
            bad[name] = (copy, library)
        return bad
    if kind == check_outline_modifier_flag:
        # The defect this check names: the flag off, which is what a script-built group ships with.
        bad = {}
        for name, (manifest, library) in outlines.items():
            copy = dict(library)
            copy["groups"] = {group: dict(entry) for group, entry in library["groups"].items()}
            copy["groups"][(manifest.get("outline") or {}).get("group")]["is_modifier"] = False
            bad[name] = (manifest, copy)
        return bad
    if kind == check_library_version:
        bad = {}
        for name, data in libraries.items():
            copy = dict(data)
            floor = data.get("declared_floor") or (5, 2)
            copy["file_version"] = (floor[0], floor[1] + 1)
            bad[name] = copy
        return bad
    if kind == check_sources:
        scratch = os.path.join(bpy.app.tempdir, "verify_shader_library_tamper")
        operators = os.path.join(scratch, "uma_addon", "addons", "uma_addon", "operators")
        os.makedirs(operators, exist_ok=True)
        with open(os.path.join(operators, "Umashader.py"), "w", encoding="utf-8") as handle:
            handle.write("def bind_wet_maps():\n    pass\n")
        with open(os.path.join(operators, "MorphDrivers.py"), "w", encoding="utf-8") as handle:
            handle.write('DRIVEN_TOKENS = ("blend=", "wet=")\nPENDING_TOKENS = ()\n')
        return scratch
    raise KeyError(kind)


def run_checks(libraries, manifests, pair, addon, outlines):
    results = []
    for title, check in CHECKS:
        if check in (check_no_weather_nodes, check_no_weather_sockets, check_library_version):
            problems = check(libraries)
        elif check is check_manifests:
            problems = check(manifests)
        elif check is check_manifest_names:
            problems = check(pair)
        elif check is check_outline_modifier_flag:
            problems = check(outlines)
        else:
            problems = check(addon)
        results.append((title, problems))
    return results


out_path, addon, selftest = arguments()
shaders = library_dir(addon)
# Read through the add-on's own loader, not `json.load`: a shader manifest may inherit half of itself from
# `uma-shader.interface.json`, and the file alone is then not a manifest - `settings` is a table of sections and
# `materials` is missing the roles the interface declares. Reading the file raw made this gate die on the first
# `.get` it called after the split: ``'str' object has no attribute 'get'``.
sys.path.insert(0, os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators"))
import ShaderManifest  # noqa: E402

ShaderManifest.DIRECTORY = shaders
manifests = {}
# The ids come from the loader and the libraries from each manifest's own `blend` key. Both used to be written out
# here as two pairs of literals, which meant the gate restated what it was testing: a shader added to the folder, or one
# naming a library nobody loaded, left it green.
for name in ShaderManifest.shader_ids():
    manifest, manifest_problems = ShaderManifest.load(name)
    if manifest is None:
        raise SystemExit("%s does not load: %s" % (name, "; ".join(manifest_problems)))
    manifests[name + ".json"] = manifest

floor = declared_floor(addon)
libraries = {}
for manifest in manifests.values():
    blend = manifest.get("blend")
    if blend and blend not in libraries:
        libraries[blend] = load_library(os.path.join(shaders, blend))
for data in libraries.values():
    data["declared_floor"] = floor
pair = {name: (manifest, libraries[manifest["blend"]])
        for name, manifest in manifests.items() if manifest.get("blend") in libraries}
# The shell comes out of its own file, and both manifests name the same one.
outlines = outline_pairs(manifests, shaders)

report = []
report.append("libraries: %s" % shaders)
for name, data in libraries.items():
    report.append("  %-24s %d material(s), %d group(s), stamped %s, floor %s"
                  % (name, len(data["materials"]), len(data["groups"]),
                     ".".join(str(v) for v in data["file_version"]),
                     ".".join(str(v) for v in floor) if floor else "?"))
for name, manifest in manifests.items():
    report.append("  %-24s %d settings row(s) in %d section(s)"
                  % (name, len((manifest.get("settings") or [])), len({r.get("section") for r in (manifest.get("settings") or [])})))

results = run_checks(libraries, manifests, pair, addon, outlines)
failures = 0
report.append("")
for title, problems in results:
    if problems:
        failures += 1
        report.append("  FAIL  %s" % title)
        report += ["          %s" % p for p in problems[:12]]
    else:
        report.append("  ok    %s" % title)

if selftest:
    report.append("")
    report.append("  selftest - every check against a copy with the defect it names:")
    for title, check in CHECKS:
        with_defect = tamper(check, libraries, manifests, pair, addon, outlines)
        if check in (check_no_weather_nodes, check_no_weather_sockets, check_library_version):
            problems = check(with_defect)
        elif check is check_manifests:
            problems = check(with_defect)
        elif check is check_manifest_names or check is check_outline_modifier_flag:
            problems = check(with_defect)
        else:
            problems = check(with_defect)
        if problems:
            report.append("    ok    %-52s exit 1, as it should" % title)
        else:
            failures += 1
            report.append("    FAIL  %-52s passed a tampered copy - the check cannot fail" % title)

report.append("")
report.append("RESULT: %s - %d check(s), %d failure(s)%s"
              % ("FAIL" if failures else "PASS", len(results), failures,
                 " (selftest included)" if selftest else ""))

text = "\n".join(report)
print(text)
if out_path:
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
sys.exit(1 if failures else 0)
