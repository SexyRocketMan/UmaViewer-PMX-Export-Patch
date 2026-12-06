"""What could a shader's settings panel be derived from, before any of it is built?

    blender --background --factory-startup --python Tools/probe_setting_derivation.py -- [--addon <repo>]
        [--dump <file>] [--baseline <file>]

A settings row is one control: a property on the character root, a driver onto a socket, a range, a label. Today the
manifest states every one of them, and the plan is to derive them from the shader's own node group so that an author
never writes them. This measures how far that can go on the shaders that exist, before a line of the deriver is written.

Per shader, per material role, it reads the group's interface (socket names, types, defaults, ranges, descriptions) and
which of those sockets the material actually feeds, then sorts the shipped rows into what a deriver could have produced
and what it could not:

* **derived** - the row has an `input` naming a socket of the group, no `target`, and the socket is not fed by the
  material. Everything about it is on the interface, so the panel needs nothing from the file.
* **fed** - the row names a socket the material feeds. That socket is data flowing in, not a knob, so exposing it would
  put a slider on a map input.
* **inner** - the row has a `target`, so it drives a node *inside* the material rather than the group. The interface
  knows nothing about that node, so the row has to stay authored (or the library has to grow a socket for it).
* **no such socket** - the row names an `input` the group has not got: a row that can never reach a control.

And the other direction: sockets the material feeds nothing into but no row mentions - controls a deriver would invent
that nobody asked for. That list is what an ignore list would be for, so its size decides whether one is needed.

Sockets are only counted when the material does not feed them **and** their type is one a panel can drive: float, int,
bool, colour. Vector sockets are reported separately, since a vector is usually data.

The group a role wears, and the interface and fed sockets it offers, are read with `UmaShaderControl.shader_group_of`,
`interface_of` and `fed_sockets` - the functions the panel itself derives from - so this cannot report a rule the panel
does not use. `--dump` also records the table the panel's own `ShaderManifest.derive_table` builds from those roles,
which is what `Tools/verify_setting_derivation.py --interfaces` checks the shipped rows against.
"""
import json
import os
import sys

import addon_utils
import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             os.pardir, "uma_addon_agemasen")


def modules(addon):
    """The add-on's own modules, imported from the extension that is enabled.

    `UmaShaderControl` uses relative imports, so it cannot be loaded from a file path the way `ShaderManifest` can - and
    the extension is junctioned to the repository, so importing there reads the tree being worked on.
    """
    import importlib
    root = ADDON + "." + OPERATORS + "."
    return (importlib.import_module(root + "ShaderManifest"),
            importlib.import_module(root + "UmaShaderControl"),
            importlib.import_module(root + "Umashader"))


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def append_library(path):
    with bpy.data.libraries.load(path, link=False) as (data_from, data_to):
        before = set(bpy.data.collections.keys())
        wanted = next((name for name in data_from.collections if "Icosphere" in name), None)
        if wanted is not None:
            data_to.collections.append(wanted)
    added = [name for name in bpy.data.collections.keys() if name not in before]
    return bpy.data.collections.get(added[-1]) if added else None


def find_material(collection, name):
    for obj in collection.all_objects:
        for slot in obj.material_slots:
            material = slot.material
            if material is not None and (material.name == name or material.name.startswith(name + ".")):
                return material
    return None


def jsonable(value):
    """A value a JSON dump can hold: Blender's array properties are RNA arrays, not lists."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    try:
        return [jsonable(item) for item in value]
    except TypeError:
        return str(value)


def report_shader(shader_id, manifest, stated_raw, shaders, control, umashader):
    say("")
    say("== %s (%s)" % (shader_id, manifest.get("name")))
    hints = control.shader_group_names(manifest)
    library = append_library(shaders.blend_path(manifest["blend"]))
    if library is None:
        say("   no library collection in %s" % manifest["blend"])
        return
    rows = [row for row in manifest.get("settings") or [] if isinstance(row, dict)]
    # Every role resolved first, because a row can target a node *inside* a material that wears no group at all - the
    # inherited eye rows do exactly that on Looper and Spork, and walking rows inside a per-role loop leaves them
    # uncounted, which reports 0 inner-target rows where there are 7.
    per_role, invented, key_mismatch = {}, [], []
    counts = {"derived": 0, "fed": 0, "inner": 0, "none": 0}
    driveable = shaders.SOCKET_KINDS
    for role, material_name in sorted((manifest.get("role_materials") or {}).items()):
        material = find_material(library, material_name)
        nodes = control.shader_groups_of(material, manifest, role=role)
        if not nodes:
            per_role[role] = ({}, set(), material_name)
            say("   role %-8s %-22s no group node matching %s" % (role, material_name, hints))
            continue
        # A role may wear several groups, and the report has to be the same interface the panel derives from: the
        # first group wins a shared name and a socket is fed only when every group offering it links it.
        interface, fed = shaders.merge_interfaces(
            [(control.interface_of(node), control.fed_sockets(node)) for node in nodes])
        per_role[role] = (interface, fed, material_name)
        say("   role %-8s %-22s group %-26s %d socket(s), %d fed by the material"
            % (role, material_name, " + ".join(node.node_tree.name for node in nodes), len(interface), len(fed)))
        for name in sorted(interface):
            mark = "fed" if name in fed else driveable.get(interface[name]["type"], "vector/other")
            say("      socket %-28s %-22s %-12s default=%r" % (name, interface[name]["type"], mark,
                                                               interface[name]["default"]))

    for row in rows:
        role = row.get("material", "default")
        interface, fed, _material_name = per_role.get(role, ({}, set(), role))
        label = row.get("input") or (row.get("target") or {}).get("socket") or row.get("key") or "?"
        stated = row.get("key") or ""
        if row.get("target"):
            counts["inner"] += 1
            say("      row %-28s (%s) inner target %s.%s - stays authored"
                % (label, role, (row["target"] or {}).get("node") or (row["target"] or {}).get("group"),
                   (row["target"] or {}).get("socket")))
        elif label in fed:
            counts["fed"] += 1
            say("      row %-28s (%s) names a socket the material FEEDS - not a knob" % (label, role))
        elif label in interface:
            counts["derived"] += 1
            derived_key = shaders.snake(label)
            hand_chosen = bool(stated) and not stated.endswith(derived_key)
            if hand_chosen:
                key_mismatch.append((label, stated, derived_key))
            say("      row %-28s (%s) derivable: kind %s, default %r, range %r..%r, key %r (file states %r)%s"
                % (label, role, driveable.get(interface[label]["type"], "?"), interface[label]["default"],
                   interface[label]["min"], interface[label]["max"], derived_key, stated,
                   "  <- hand-chosen key" if hand_chosen else ""))
        else:
            counts["none"] += 1
            say("      row %-28s (%s) names no socket of this group - can never reach a control" % (label, role))

    held = shaders.per_part_sockets(manifest)
    for role, (interface, fed, _material_name) in sorted(per_role.items()):
        for name in sorted(interface):
            if name in fed or interface[name]["type"] not in driveable:
                continue
            if not any(row.get("input") == name and row.get("material", "default") == role for row in rows):
                invented.append((role, name))
                say("      socket %-28s (%s) no row names it - %s" % (name, role,
                                                                     "held back: the manifest sets it per part"
                                                                     if name in held else "a deriver would expose it"))
    say("   rows: %d derivable, %d fed, %d inner-target, %d naming no socket"
        % (counts["derived"], counts["fed"], counts["inner"], counts["none"]))
    say("   sockets no row names, that the manifest does not set itself: %d %s"
        % (len({name for _role, name in invented if name not in held}),
           sorted({name for _role, name in invented if name not in held})))
    say("   derivable rows whose stated key is hand-chosen rather than the socket's own: %d %s"
        % (len(key_mismatch), [(stated, derived) for _label, stated, derived in key_mismatch][:6]))

    # The table the panel would actually build from these roles, by the panel's own function: what the gate compares
    # the shipped rows against, and the only version of the answer that cannot drift from it.
    # The panel's own order: `default` first, then by role name - the order rows are taken in, so the order the two
    # reports below describe is the order the panel draws.
    roles = [(role, interface, fed) for role, (interface, fed, _name)
             in sorted(per_role.items(), key=lambda entry: control._role_order(entry[0]))]
    derived_rows, derived_report = shaders.derive_table(manifest, roles)
    say("   the panel's own derivation: %d row(s) from %d role(s), %s"
        % (len(derived_rows), len(roles),
           {key: value for key, value in derived_report.items() if value and key != "controls"}))
    dump = {"roles": [[role, {name: {field: jsonable(value) for field, value in socket.items()}
                             for name, socket in interface.items()}, sorted(fed)]
                      for role, (interface, fed, _material_name)
                      in sorted(per_role.items(), key=lambda entry: control._role_order(entry[0]))],
            "stated": [dict(row, default=jsonable(row.get("default"))) for row in rows],
            "derived": [{"key": row.get("key"), "input": row.get("input"), "kind": row.get("kind"),
                         "section": row.get("section"), "derived": bool(row.get("derived")),
                         "target": row.get("target")} for row in derived_rows],
            "prefix": (stated_raw or {}).get("property_prefix") or "",
            "name": manifest.get("name") or shader_id}
    return counts, invented, dump


def main():
    addon = DEFAULT_ADDON
    if "--addon" in sys.argv:
        addon = sys.argv[sys.argv.index("--addon") + 1]
    dump_path = sys.argv[sys.argv.index("--dump") + 1] if "--dump" in sys.argv else None
    baseline_path = sys.argv[sys.argv.index("--baseline") + 1] if "--baseline" in sys.argv else None
    # The extension has to be enabled before its modules can be imported, and `read_factory_settings` first or it takes
    # the enabled add-on with it.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)
    shaders, control, umashader = modules(addon)
    collected = {}
    for shader_id in shaders.shader_ids():
        shaders._LOADED.clear()
        manifest, problems = shaders.load(shader_id)
        if manifest is None:
            say("%s does not load: %s" % (shader_id, "; ".join(problems)))
            continue
        stated_raw, _problems = shaders.stated(shader_id)
        result = report_shader(shader_id, manifest, stated_raw, shaders, control, umashader)
        if result:
            collected[shader_id] = result[2]
    if dump_path:
        with open(dump_path, "w", encoding="utf-8") as handle:
            # In order, not sorted: a role's interface is a *sequence* - it is the panel's row order and the order a
            # collision between two roles is decided in - and sorting the keys turned it into an alphabetical fiction
            # the gate then measured instead of the library.
            json.dump(collected, handle, indent=2)
        say("")
        say("wrote %s for %d shader(s)" % (dump_path, len(collected)))
        say("   verify_setting_derivation.py --interfaces <that file> asks whether the derivation reproduces them")
    if baseline_path:
        # The panel each shader draws, recorded. Written by hand only when the panel is *meant* to change: the gate
        # compares against this file, so regenerating it after an accidental edit would make the edit the baseline.
        recorded = {}
        for shader_id, data in sorted(collected.items()):
            shaders._LOADED.clear()
            manifest, _problems = shaders.load(shader_id)
            roles = [(role, interface, set(fed)) for role, interface, fed in data.get("roles") or []]
            rows, _report = shaders.derive_table(manifest, roles)
            recorded[shader_id] = [{"key": row.get("key"),
                                    "label": row.get("name") or row.get("input") or row.get("key"),
                                    "kind": row.get("kind"),
                                    "section": row.get("section"),
                                    "description": row.get("description") or "",
                                    "default": baseline_value(row.get("default"))} for row in rows]
        with open(baseline_path, "w", encoding="utf-8") as handle:
            json.dump(recorded, handle, indent=2)
            handle.write("\n")
        say("wrote %s: %d recorded row(s)" % (baseline_path, sum(len(rows) for rows in recorded.values())))
        say("   the gate fails on any difference, so review the diff before keeping it")
    return 0


def baseline_value(value):
    """A default as the baseline file holds it: rounded, so a float32 round trip is not a difference."""
    try:
        return [round(float(component), 6) for component in value]
    except TypeError:
        pass
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return value


if __name__ == "__main__":
    sys.exit(main())
