"""What could a shader's settings panel be derived from, before any of it is built?

    blender --background --factory-startup --python Tools/probe_setting_derivation.py -- [--addon <repo>]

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

#: Socket types a control can be built on, and what the row's `kind` would be.
DRIVEABLE = {"NodeSocketFloat": "number", "NodeSocketInt": "number", "NodeSocketBool": "toggle",
             "NodeSocketColor": "colour"}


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


def snake(label):
    """A property-name-friendly form of a socket name: what a deriver would have to produce."""
    out, previous_lower = [], False
    for character in label:
        if character.isalnum():
            out.append(character.lower())
            previous_lower = character.islower() or character.isdigit()
        elif not previous_lower and out and out[-1] != "_":
            out.append("_")
        else:
            out.append("_")
    return "".join(out).strip("_")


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


def group_node(material, control, hints, role_hint=None):
    """The shader group a role's material wears, by the manifest's own declaration.

    Resolved here rather than through `UmaShaderControl.shader_nodes`, because that function asks the *copy* which
    shader it came from and these are library **masters**, which carry no such tag - it would fall back to whatever
    shader the session has active and answer for the wrong library. The rule is the same one, read from the manifest
    under examination: a per-role `groups` entry if the role has one, else `group_hints`.
    """
    if material is None or material.node_tree is None:
        return None
    wanted = (role_hint,) if role_hint else tuple(hints or ())
    for node in material.node_tree.nodes:
        if node.type == 'GROUP' and node.node_tree is not None and control._hint_matches(node.node_tree.name,
                                                                                        wanted):
            return node
    return None


def interface_of(node):
    """`{socket name: {type, default, min, max, description, panel}}` from a group node's own inputs."""
    found = {}
    for item in node.node_tree.interface.items_tree:
        if getattr(item, "item_type", "SOCKET") != 'SOCKET' or getattr(item, "in_out", None) != 'INPUT':
            continue
        found[item.name] = {"type": getattr(item, "socket_type", "?"),
                            "default": getattr(item, "default_value", None),
                            "min": getattr(item, "min_value", None),
                            "max": getattr(item, "max_value", None),
                            "description": getattr(item, "description", "") or "",
                            "panel": getattr(getattr(item, "parent", None), "name", "") or ""}
    return found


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
    hints = tuple(manifest.get("group_hints") or ("Uma Shader",))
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
    for role, material_name in sorted((manifest.get("materials") or {}).items()):
        material = find_material(library, material_name)
        node = group_node(material, control, hints, (manifest.get("groups") or {}).get(role))
        if node is None:
            per_role[role] = ({}, set(), material_name)
            say("   role %-8s %-22s no group node matching %s" % (role, material_name, hints))
            continue
        interface = interface_of(node)
        fed = {socket.name for socket in node.inputs if socket.is_linked}
        per_role[role] = (interface, fed, material_name)
        say("   role %-8s %-22s group %-26s %d socket(s), %d fed by the material"
            % (role, material_name, node.node_tree.name, len(interface), len(fed)))
        for name in sorted(interface):
            mark = "fed" if name in fed else DRIVEABLE.get(interface[name]["type"], "vector/other")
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
            derived_key = snake(label)
            hand_chosen = bool(stated) and not stated.endswith(derived_key)
            if hand_chosen:
                key_mismatch.append((label, stated, derived_key))
            say("      row %-28s (%s) derivable: kind %s, default %r, range %r..%r, key %r (file states %r)%s"
                % (label, role, DRIVEABLE.get(interface[label]["type"], "?"), interface[label]["default"],
                   interface[label]["min"], interface[label]["max"], derived_key, stated,
                   "  <- hand-chosen key" if hand_chosen else ""))
        else:
            counts["none"] += 1
            say("      row %-28s (%s) names no socket of this group - can never reach a control" % (label, role))

    for role, (interface, fed, _material_name) in sorted(per_role.items()):
        for name in sorted(interface):
            if name in fed or interface[name]["type"] not in DRIVEABLE:
                continue
            if not any(row.get("input") == name and row.get("material", "default") == role for row in rows):
                invented.append((role, name))
                say("      socket %-28s (%s) UNUSED by any row - a deriver would expose it" % (name, role))
    say("   rows: %d derivable, %d fed, %d inner-target, %d naming no socket"
        % (counts["derived"], counts["fed"], counts["inner"], counts["none"]))
    say("   sockets a deriver would expose with no row behind them: %d %s"
        % (len(invented), sorted(set(name for _role, name in invented))))
    say("   derivable rows whose stated key is hand-chosen rather than the socket's own: %d %s"
        % (len(key_mismatch), [(stated, derived) for _label, stated, derived in key_mismatch][:6]))
    dump = {"roles": [[role, {name: {field: jsonable(value) for field, value in socket.items()}
                             for name, socket in interface.items()}, sorted(fed)]
                      for role, (interface, fed, _material_name) in sorted(per_role.items())],
            "stated": [dict(row, default=jsonable(row.get("default"))) for row in rows],
            "prefix": (stated_raw or {}).get("key_prefix") or "",
            "name": manifest.get("name") or shader_id}
    return counts, invented, dump


def main():
    addon = DEFAULT_ADDON
    if "--addon" in sys.argv:
        addon = sys.argv[sys.argv.index("--addon") + 1]
    dump_path = sys.argv[sys.argv.index("--dump") + 1] if "--dump" in sys.argv else None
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
            json.dump(collected, handle, indent=2, sort_keys=True)
        say("")
        say("wrote %s for %d shader(s)" % (dump_path, len(collected)))
        say("   verify_setting_derivation.py --interfaces <that file> asks whether the derivation reproduces them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
