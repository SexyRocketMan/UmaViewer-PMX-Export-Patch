"""Split the two shipped shader manifests into one interface plus two shaders, and prove the round trip.

    python Tools/split_shader_manifests.py --addon <add-on repo> [--write]

The mechanical half of `docs/SHADER_MANIFEST_SIMPLIFICATION_PROPOSAL.md` §5: what the two manifests state *identically*
becomes `operators/shaders/uma-shader.interface.json`, each shader keeps what it states differently, and both are
rewritten one rule per line with their prose moved out to `docs/SHADER_<ID>.md`.

**The split is computed by difference, never by hand**, and the run is only allowed to write when it has proved the
result: each generated shader is expanded through the real `ShaderManifest.load` and compared field by field against
the file it replaces, with `notes` and `settings[].min` set aside - the two things nothing reads, and the only two the
split is allowed to drop. Anything else differing is printed key by key and nothing is written.

Rules it follows, all from the proposal:
* `collection`, `sun`, the identical material roles, the identical texture recipes, the identical part table (with
  `material: "default"` dropped) and the identical `outline` block go to the interface;
* `default` recipes, the `face` recipe, `part_inputs`, `group_hints` and the group setting rows stay per shader,
  because they genuinely differ (§4);
* the seven settings rows both shaders drive are written **once**, with a `stem` instead of a `key`, and the shader's
  `key_prefix` completes the property name - except the two decal rows, which both shaders call by the same name and
  which keep their `key` verbatim;
* a row a shader restates (its wording differs) goes into that shader's file as the fields it changes, under the same
  section, so the expansion puts it back in the interface row's position.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

#: The interface file's id: the `extends` value both shaders will name.
INTERFACE_ID = "uma-shader.interface"
#: Where the shared half goes, and the shaders that inherit it.
SHADERS = ("umashader-0.2.6", "spork-1.0")
#: Keys the interface may carry, in the order it writes them.
INTERFACE_ORDER = ("comment", "materials", "collection", "sun", "shipped_textures", "source_image_nodes", "parts",
                   "textures", "outline", "settings")
#: Keys a shader always states for itself.
SHADER_ORDER = ("extends", "id", "name", "supports", "blend", "key_prefix", "group_hints", "materials", "parts",
                "part_inputs", "textures", "settings")
#: The two fields the split is allowed to drop: prose that moves to `docs/`, and a row's `min`, which nothing reads.
DROPPED_ROW_FIELDS = ("min",)


def load_module(addon_repo):
    import importlib
    directory = os.path.join(addon_repo, "uma_addon", "addons", "uma_addon", "operators")
    if directory not in sys.path:
        sys.path.insert(0, directory)
    return importlib.import_module("ShaderManifest")


def read_manifests(shaders_dir):
    """`{id: manifest}` for the two shipped files, straight off disk."""
    found = {}
    for name in SHADERS:
        with open(os.path.join(shaders_dir, name + ".json"), encoding="utf-8") as handle:
            found[name] = json.load(handle)
    return found


def same(left, right):
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def shared_entries(left, right):
    """The entries two tables agree on, key by key."""
    return {key: value for key, value in (left or {}).items()
            if key in (right or {}) and same(value, right[key])}


def row_stem(key, prefix):
    return key[len(prefix):] if prefix and key.startswith(prefix) else None


def derive_prefix(rows_by_shader):
    """The property-name prefix each shader's shared rows agree on, from the rows themselves.

    The seven shared rows are named `<prefix><stem>`, so the prefix falls out of matching them: every shared row whose
    key ends with the interface's stem votes for what is left. The decal rows are called the same thing by both
    shaders and vote for nothing, which is why they keep an explicit `key`.
    """
    shared_stems = rows_by_shader["stems"]
    prefixes = {}
    for shader, rows in rows_by_shader["rows"].items():
        votes = {}
        for row in rows:
            key = row.get("key") or ""
            for stem in shared_stems:
                if key.endswith(stem) and len(key) > len(stem):
                    candidate = key[:-len(stem)]
                    votes[candidate] = votes.get(candidate, 0) + 1
        if votes:
            prefixes[shader] = max(votes.items(), key=lambda item: (item[1], item[0]))[0]
    return prefixes


def shared_setting_rows(manifests, prefixes):
    """The settings rows both shaders drive, as the interface writes them.

    A row is shared when each shader has one whose property name is that shader's prefix plus the same stem - or, for
    a name both files share outright (`uma_shader_decal_*`), the same key. The interface writes the row with a `stem`
    and no `key`, keeps the fields the shaders agree on, and takes its wording from the first shader that has it.
    """
    rows_by_shader = {name: {row.get("key"): row for row in manifest.get("settings") or []}
                      for name, manifest in manifests.items()}
    first = SHADERS[0]
    shared = []
    for row in manifests[first].get("settings") or []:
        key = row.get("key") or ""
        stem = row_stem(key, prefixes.get(first, ""))
        matched = {}
        for name in SHADERS:
            table = rows_by_shader[name]
            candidate = None
            if stem:
                candidate = table.get("%s%s" % (prefixes.get(name, ""), stem))
            if candidate is None:
                candidate = table.get(key)
            if candidate is None:
                break
            matched[name] = candidate
        if len(matched) != len(SHADERS):
            continue
        # The same stem in two different sections is two panel rows, not one: Looper's `Highlight` and Spork's `Light`
        # both hold a `highlight_color`, with different defaults, and merging them would move one of them.
        if len({matched[name].get("section") for name in SHADERS}) != 1:
            continue
        fields = {}
        for field, value in row.items():
            if field in ("key", "section") or field in DROPPED_ROW_FIELDS:
                continue
            if all(same(value, other.get(field)) for other in matched.values()):
                fields[field] = value
        # A `stem` only when the shaders spell the property name differently: the two decal rows are the same
        # property in both files, so the interface writes their `key` verbatim and neither shader restates them.
        keys = {matched[name].get("key") for name in SHADERS}
        if stem and len(keys) > 1:
            interface_row = {"stem": stem}
        else:
            interface_row = {"key": sorted(keys)[0]}
        interface_row.update(fields)
        shared.append((interface_row, matched, stem or key))
    return shared


def build(manifests, module):
    """`(interface, {shader id: its file})` - computed by difference, not written."""
    first, second = SHADERS
    left, right = manifests[first], manifests[second]

    prefixes = derive_prefix({"rows": {name: manifest.get("settings") or [] for name, manifest in manifests.items()},
                              "stems": sorted({row.get("key", "").split("_", 2)[-1]
                                               for row in left.get("settings") or []})})
    shared_rows = shared_setting_rows(manifests, prefixes)
    prefix_of = {}
    for name in SHADERS:
        rows = manifests[name].get("settings") or []
        votes = {}
        for interface_row, matched, stem in shared_rows:
            key = matched[name].get("key") or ""
            if interface_row.get("stem") and key.endswith(stem) and len(key) > len(stem):
                candidate = key[:-len(stem)]
                votes[candidate] = votes.get(candidate, 0) + 1
        prefix_of[name] = max(votes.items(), key=lambda item: (item[1], item[0]))[0] if votes else ""

    interface = {}
    for key in ("collection", "sun", "shipped_textures", "source_image_nodes", "outline"):
        if key in left and key in right and same(left[key], right[key]):
            interface[key] = left[key]
    materials = shared_entries(left.get("materials"), right.get("materials"))
    if materials:
        interface["materials"] = materials
    if same(left.get("parts"), right.get("parts")):
        interface["parts"] = [dict(rule, **({"material": None} if rule.get("role") == "default" else {}))
                              for rule in left["parts"]]
        for rule in interface["parts"]:
            if rule.get("material", "keep") is None:
                rule.pop("material")
    recipes = shared_entries(left.get("textures"), right.get("textures"))
    if recipes:
        interface["textures"] = recipes
    if shared_rows:
        settings = {}
        for interface_row, _matched, _stem in shared_rows:
            section = _matched[first].get("section")
            settings.setdefault(section, []).append(interface_row)
        interface["settings"] = settings

    children = {}
    for name in SHADERS:
        manifest = manifests[name]
        child = {"extends": INTERFACE_ID, "id": manifest.get("id") or name, "name": manifest.get("name"),
                 "supports": manifest.get("uma_types")}
        if manifest.get("blend"):
            child["blend"] = manifest["blend"]
        if prefix_of[name]:
            child["key_prefix"] = prefix_of[name]
        for key in ("group_hints", "part_inputs"):
            if key in manifest:
                child[key] = manifest[key]
        own_materials = {role: value for role, value in (manifest.get("role_materials") or {}).items()
                         if not same(value, (interface.get("materials") or {}).get(role))}
        if own_materials:
            child["materials"] = own_materials
        if not same(manifest.get("bodyparts"), interface.get("parts")):
            parts = []
            for rule in manifest.get("bodyparts") or []:
                entry = dict(rule)
                if entry.get("material") == "default":
                    entry.pop("material")
                parts.append(entry)
            child["parts"] = parts
        for key in ("source_image_nodes", "shipped_textures"):
            if key in manifest and not same(manifest[key], interface.get(key)):
                child[key] = manifest[key]
        own_recipes = {recipe: rows for recipe, rows in (manifest.get("maps") or {}).items()
                       if not same(rows, (interface.get("textures") or {}).get(recipe))}
        if own_recipes:
            child["textures"] = own_recipes

        interface_by_stem = {}
        for interface_row, matched, stem in shared_rows:
            interface_by_stem[stem] = (interface_row, matched[name])
        settings = {}
        for row in manifest.get("settings") or []:
            key = row.get("key") or ""
            stem = row_stem(key, prefix_of[name])
            if stem and stem in interface_by_stem:
                interface_row, shipped = interface_by_stem[stem]
                restated = {field: value for field, value in row.items()
                            if field not in ("key", "section", "stem") + DROPPED_ROW_FIELDS
                            and not same(value, interface_row.get(field))}
                if not restated:
                    continue
                restated["stem"] = stem
            else:
                sibling = next((candidate for candidate in interface.get("settings", {}).values()
                                for candidate in candidate if candidate.get("key") == key), None)
                if sibling is not None and same({k: v for k, v in row.items() if k not in ("section",)},
                                                {k: v for k, v in sibling.items() if k not in ("section",)}):
                    continue
                restated = {field: value for field, value in row.items() if field not in DROPPED_ROW_FIELDS}
            settings.setdefault(row.get("section"), []).append(restated)
        if settings:
            child["settings"] = settings
        children[name] = child
    return interface, children


def ordered(mapping, order):
    """`mapping` written in `order` first, then anything else alphabetically."""
    out = {}
    for key in order:
        if key in mapping:
            out[key] = mapping[key]
    for key in sorted(mapping):
        if key not in out:
            out[key] = mapping[key]
    return out


def format_value(value, indent):
    """A value on one line where it belongs on one, and one entry per line where it does not."""
    pad = "  " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        if all(not isinstance(item, (dict, list)) or (isinstance(item, list) and not item) for item in value.values()):
            return "{" + ", ".join("%s: %s" % (json.dumps(key), json.dumps(item, ensure_ascii=False))
                                   for key, item in value.items()) + "}"
        depth = indent
        if depth >= 3:
            return json.dumps(value, ensure_ascii=False)
        lines = ["{"]
        for index, (key, item) in enumerate(value.items()):
            comma = "," if index < len(value) - 1 else ""
            lines.append("%s  %s: %s%s" % (pad, json.dumps(key, ensure_ascii=False),
                                           format_value(item, indent + 1), comma))
        lines.append(pad + "}")
        return "\n".join(lines)
    if isinstance(value, list):
        if not value:
            return "[]"
        if all(isinstance(item, dict) for item in value) and indent < 4:
            lines = ["["]
            for index, item in enumerate(value):
                comma = "," if index < len(value) - 1 else ""
                lines.append("%s  %s%s" % (pad, json.dumps(item, ensure_ascii=False), comma))
            lines.append(pad + "]")
            return "\n".join(lines)
        if any(isinstance(item, (dict, list)) for item in value):
            return json.dumps(value, ensure_ascii=False)
        return "[" + ", ".join(json.dumps(item, ensure_ascii=False) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def render(manifest, order):
    """The file's text: one rule per line, sections as blocks."""
    lines = ["{"]
    items = list(ordered(manifest, order).items())
    for index, (key, value) in enumerate(items):
        comma = "," if index < len(items) - 1 else ""
        lines.append("  %s: %s%s" % (json.dumps(key, ensure_ascii=False), format_value(value, 1), comma))
    lines.append("}")
    return "\n".join(lines) + "\n"


def verify(addon_repo, module, interface, children, manifests, scratch):
    """Expand the generated files through the real loader and compare each to the file it replaces."""
    import shutil
    if os.path.isdir(scratch):
        shutil.rmtree(scratch)
    os.makedirs(scratch)
    with open(os.path.join(scratch, INTERFACE_ID + ".json"), "w", encoding="utf-8") as handle:
        handle.write(render(interface, INTERFACE_ORDER))
    for name, child in children.items():
        with open(os.path.join(scratch, name + ".json"), "w", encoding="utf-8") as handle:
            handle.write(render(child, SHADER_ORDER))
    original = module.DIRECTORY
    failures = []
    try:
        module.DIRECTORY = scratch
        module._LOADED.clear()
        for name in SHADERS:
            expanded, problems = module.load(name)
            if expanded is None:
                failures.append("%s: %s" % (name, "; ".join(problems)))
                continue
            if problems:
                failures.append("%s: %s" % (name, "; ".join(problems)))
                continue
            failures += compare(expanded, manifests[name], name)
    finally:
        module.DIRECTORY = original
        module._LOADED.clear()
    return failures


def compare(expanded, reference, name):
    """Every field that differs, `notes` and a row's `min` set aside."""
    problems = []

    def strip(manifest):
        copy = json.loads(json.dumps(manifest))
        copy.pop("notes", None)
        for row in copy.get("settings") or []:
            row.pop("min", None)
        return copy

    left, right = strip(expanded), strip(reference)
    for key in sorted(set(left) | set(right)):
        if same(left.get(key), right.get(key)):
            continue
        if key == "settings":
            left_rows = [(row.get("key"), row) for row in left["settings"]]
            right_rows = [(row.get("key"), row) for row in right["settings"]]
            if [row for _key, row in left_rows] == [row for _key, row in right_rows]:
                continue
            if [key for key, _row in left_rows] != [key for key, _row in right_rows]:
                problems.append("%s: settings row order differs: %s" % (name, [key for key, _row in left_rows]))
            for (left_key, left_row), (_right_key, right_row) in zip(left_rows, right_rows):
                if not same(left_row, right_row):
                    fields = [field for field in set(left_row) | set(right_row)
                              if not same(left_row.get(field), right_row.get(field))]
                    problems.append("%s: settings %r differs on %s" % (name, left_key, sorted(fields)))
            continue
        problems.append("%s: %r differs" % (name, key))
    return problems


def doc_page(name, manifest):
    """The `docs/` page a shader's prose moves to: what the file is, then the notes it carried."""
    notes = manifest.get("notes") or ""
    return ("# %s (`%s`)\n\n"
            "The prose `operators/shaders/%s.json` used to carry in `notes`, moved out of the manifest when the shared\n"
            "half of the two files became `uma-shader.interface.json`. The page names the manifest rather than the\n"
            "manifest naming the page: a `doc` key costs nothing to read but would be one more field the round-trip\n"
            "check has to set aside, and that check is the point.\n\n"
            "---\n\n%s\n" % (manifest.get("name") or name, manifest.get("id") or name, name, notes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--addon", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                        "..", "uma_addon_agemasen"))
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(sys.argv[1:] if "--" not in sys.argv else sys.argv[sys.argv.index("--") + 1:])

    module = load_module(options.addon)
    shaders_dir = os.path.join(options.addon, "uma_addon", "addons", "uma_addon", "operators", "shaders")
    manifests = read_manifests(shaders_dir)
    already = [name for name, manifest in manifests.items() if manifest.get("extends")]
    if already:
        # This tool turns a flat pair of manifests into the split form. Once a file inherits, running it again would
        # read the child's own half as if it were the whole and silently drop everything the interface holds.
        print("%s already extends an interface: this migrates a flat pair, it does not rebuild a split one"
              % ", ".join(already))
        return 2
    interface, children = build(manifests, module)

    import tempfile
    failures = verify(options.addon, module, interface, children, manifests, tempfile.mkdtemp(prefix="split_"))
    print("interface: %d key(s): %s" % (len(interface), sorted(interface)))
    for name in SHADERS:
        print("%-16s %d key(s): %s" % (name, len(children[name]), sorted(children[name])))
    if failures:
        print("\nthe split does NOT reproduce the shipped manifests yet:")
        for problem in failures[:40]:
            print("  %s" % problem)
        return 1
    print("\nevery generated shader expands to the file it replaces (notes and settings[].min set aside)")
    if not options.write:
        print("nothing written: pass --write")
        return 0
    docs_dir = os.path.join(options.addon, "docs")
    if not os.path.isdir(docs_dir):
        os.makedirs(docs_dir)
    with open(os.path.join(shaders_dir, INTERFACE_ID + ".json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render(interface, INTERFACE_ORDER))
    for name in SHADERS:
        with open(os.path.join(shaders_dir, name + ".json"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(render(children[name], SHADER_ORDER))
        # The prose goes to a page, and the page names the manifest rather than the manifest naming it: a `doc` key no
        # code reads would be one more field the round-trip check has to set aside, and the check is the point.
        page = os.path.join(options.addon, "docs", "SHADER_%s.md" % name.upper().replace("-", "_").replace(".", "_"))
        with open(page, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(doc_page(name, manifests[name]))
    print("written: %s.json, %s, and the two docs pages" % (INTERFACE_ID, ", ".join(name + ".json" for name in SHADERS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
