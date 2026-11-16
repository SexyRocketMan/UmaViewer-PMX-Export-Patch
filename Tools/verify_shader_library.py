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
   `MorphDrivers` lists `wet=`/`dirt=` as pending rather than driven.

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
    """Every material and node group in one library: node names, and each group's interface inputs."""
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    data = {"materials": {}, "groups": {}}
    for material in bpy.data.materials:
        data["materials"][material.name] = [node.name for node in material.node_tree.nodes] if material.node_tree else []
    for group in bpy.data.node_groups:
        data["groups"][group.name] = {
            "nodes": [node.name for node in group.nodes],
            "sockets": [item.name for item in group.interface.items_tree
                        if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT"],
        }
    return data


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
        sections = {row.get("section") for row in manifest["settings"]}
        if WEATHER_SECTION in sections:
            problems.append("%s: a %r section is still there" % (name, WEATHER_SECTION))
        for row in manifest["settings"]:
            if row.get("key") in WEATHER_KEYS or row.get("section") == WEATHER_SECTION:
                problems.append("%s: row %r is still there" % (name, row.get("key")))
    return problems


def check_manifest_names(pair):
    """Every node a manifest addresses has to exist in the library that manifest ships with.

    The role -> material map is the manifest's own `materials` (0.2.6 and Spork name different materials for
    `default`/`eye`), so nothing here is hardcoded. `source_image_nodes` is an *accept-list of spellings* rather
    than a list of nodes - it carries upstream's `Image Texture` and Spork's `mmd_base_tex` for files that predate
    the descriptive names - so it only has to match at least once, which still catches a library renamed out from
    under it.
    """
    problems = []
    for name, (manifest, library) in pair.items():
        materials, groups = library["materials"], library["groups"]
        roles = manifest.get("materials") or {}
        for part, recipes in (manifest.get("textures") or {}).items():
            material = roles.get(part, part)
            if material not in materials:
                problems.append("%s: textures.%s resolves to material %r, which the library has not got"
                                % (name, part, material))
                continue
            for row in recipes:
                if row["node"] not in materials[material]:
                    problems.append("%s: textures.%s.%s is not a node of %r"
                                    % (name, part, row["node"], material))
        spellings = manifest.get("source_image_nodes") or []
        if spellings and not any(key in nodes for key in spellings for nodes in materials.values()):
            problems.append("%s: none of the source_image_nodes spellings %r matches a node in this library"
                            % (name, spellings))
        for row in manifest["settings"]:
            target = (row.get("target") or {}).get("node")
            if target and target not in groups and not any(target in nodes for nodes in materials.values()):
                problems.append("%s: settings.%s targets %r, which the library has not got"
                                % (name, row.get("key"), target))
    return problems


def check_sources(addon):
    """The passes and their token claims are gone from the code, not only from the UI."""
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
    ("the code no longer drives wet=/dirt=", check_sources),
]


def tamper(kind, libraries, manifests, pair, addon):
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


def run_checks(libraries, manifests, pair, addon):
    results = []
    for title, check in CHECKS:
        if check in (check_no_weather_nodes, check_no_weather_sockets):
            problems = check(libraries)
        elif check is check_manifests:
            problems = check(manifests)
        elif check is check_manifest_names:
            problems = check(pair)
        else:
            problems = check(addon)
        results.append((title, problems))
    return results


out_path, addon, selftest = arguments()
shaders = library_dir(addon)
manifests = {}
for name in ("umashader-0.2.6.json", "spork-1.0.json"):
    with open(os.path.join(shaders, name), encoding="utf-8") as handle:
        manifests[name] = json.load(handle)

libraries = {"Umashaders-0.2.6.blend": load_library(os.path.join(shaders, "Umashaders-0.2.6.blend")),
             "SporkShaders.blend": load_library(os.path.join(shaders, "SporkShaders.blend"))}
pair = {name: (manifests[name], libraries[{"umashader-0.2.6.json": "Umashaders-0.2.6.blend",
                                           "spork-1.0.json": "SporkShaders.blend"}[name]])
        for name in manifests}

report = []
report.append("libraries: %s" % shaders)
for name, data in libraries.items():
    report.append("  %-24s %d material(s), %d group(s)" % (name, len(data["materials"]), len(data["groups"])))
for name, manifest in manifests.items():
    report.append("  %-24s %d settings row(s) in %d section(s)"
                  % (name, len(manifest["settings"]), len({r.get("section") for r in manifest["settings"]})))

results = run_checks(libraries, manifests, pair, addon)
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
        with_defect = tamper(check, libraries, manifests, pair, addon)
        if check in (check_no_weather_nodes, check_no_weather_sockets):
            problems = check(with_defect)
        elif check is check_manifests:
            problems = check(with_defect)
        elif check is check_manifest_names:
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
