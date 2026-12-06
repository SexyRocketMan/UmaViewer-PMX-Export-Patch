"""Give a shader group's interface the panels and tooltips a settings row used to carry.

    blender --background --factory-startup --python Tools/author_interface_panels.py -- \
        --library <file.blend> [--shader <id>] [--write] [--addon <repo>]

The settings derivation reads a row's section, its tooltip and its control from the group's interface, so the manifest
no longer has to state any of them. Two of the three have to be *put* there first: an interface has **panels**, and a
socket has a `description`, and with neither the derivation produces one long section of unlabelled sliders.

Every socket a settings row names goes into a panel named after the row's section, and gains the row's `description`
where it has none. Panels are created in the order the sections first appear, and sockets are placed inside their panel
in row order, so the panel a user sees has the shape the manifest used to describe.

What it does not do: it never renames a socket, never changes a socket's type, default or range, and never touches a
socket no row names. The map inputs and the sockets a manifest sets per part - `Toggle If Face [0=Off,1=On]` and its
kind - are not controls, so they stay in front of the panels where they are.

A row's `description` replaces whatever the socket carried, not only an empty one: a group assembled by hand has
Blender's own placeholder text on inputs nobody described, and the panel would show that instead of the tooltip.

Idempotent: a socket already in its section's panel, with its description, is left alone.

Everything is reported as it happens, and `--write` is required to save: the libraries are shipped artwork, so the
default is to say what would change and stop.
"""
import importlib
import os
import sys

import addon_utils
import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
DEFAULT_ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             os.pardir, "uma_addon_agemasen")

failures = []


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + str(detail)) if detail else ""), flush=True)
    if not ok:
        failures.append(label)
    return ok


def addon_modules(addon):
    """The rows from `--addon`, and the group rule from the enabled extension.

    Two sources on purpose. `UmaShaderControl` uses relative imports, so it can only be imported from the extension that
    is enabled - and its `shader_group_of` is the rule that decides which group a role wears, so this must not restate
    it. The manifest can come from anywhere, which is what lets a staged tree be tried before the shipped one is edited.
    """
    operators = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators")
    if operators not in sys.path:
        sys.path.insert(0, operators)
    shaders = importlib.import_module("ShaderManifest")
    control = importlib.import_module(ADDON + "." + OPERATORS + ".UmaShaderControl")
    return shaders, control


def inputs_of(group):
    """`{name: interface item}` for a group's input sockets - the ones a settings row can address."""
    found = {}
    for item in group.interface.items_tree:
        if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT":
            found[item.name] = item
    return found


def socket_label(row):
    """The socket a row addresses: its `input` for a group row, its `name` for a row that was promoted onto a group."""
    return row.get("input") or row.get("name") or ""


def planned(tree, rows, group_label):
    """`[(panel name, [row])]` - the sockets this shader's rows address, grouped by section, in the rows' own order.

    A row whose socket is not on this interface is reported and skipped rather than created: this tool describes the
    library that exists, and inventing a socket here would hide the mismatch from the gate that looks for it.
    """
    sockets = inputs_of(tree)
    sections, missing = [], []
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = socket_label(row)
        if not label:
            continue
        if label not in sockets:
            missing.append("%s (%r)" % (row.get("key") or label, label))
            continue
        section = row.get("section") or row.get("name") or group_label
        if section not in [name for name, _rows in sections]:
            sections.append((section, []))
        next(entry for entry in sections if entry[0] == section)[1].append(row)
    return sections, missing


def apply(tree, sections, write):
    """Put each socket into its section's panel, in row order, and stamp the tooltip the row carries."""
    moved, described, already = 0, 0, 0
    for section, rows in sections:
        panel = next((item for item in tree.interface.items_tree
                      if getattr(item, "item_type", "") == "PANEL" and item.name == section), None)
        if panel is None:
            if write:
                panel = tree.interface.new_panel(section)
            say("   panel %r %s (%d socket(s))" % (section, "created" if write else "would be created", len(rows)))
        for position, row in enumerate(rows):
            label = socket_label(row)
            item = inputs_of(tree).get(label)
            if item is None:
                continue
            current = getattr(getattr(item, "parent", None), "name", "") or ""
            if row.get("description") and item.description != row["description"]:
                # The row's text wins where it differs, not only where the socket has none: a group built by hand
                # carries Blender's own placeholder ("Value of the second color input") on an input it was never
                # described for, and that placeholder is what the panel would show in place of the tooltip.
                if write:
                    item.description = row["description"]
                described += 1
            if current == section:
                already += 1
                continue
            if write:
                # `parent` is read-only: membership is set by moving the item, and `to_position` is what keeps the
                # rows' order inside the panel - appending would reverse the panel the manifest describes.
                tree.interface.move_to_parent(item=item, parent=panel, to_position=position)
            moved += 1
    return {"moved": moved, "described": described, "already": already}


def verify(tree, sections):
    """Read the interface back: every row's socket is in its section's panel and carries its tooltip."""
    sockets = inputs_of(tree)
    wrong = []
    for section, rows in sections:
        for row in rows:
            item = sockets.get(socket_label(row))
            if item is None:
                wrong.append("%r vanished" % socket_label(row))
                continue
            parent = getattr(getattr(item, "parent", None), "name", "") or ""
            if parent != section:
                wrong.append("%r is in %r, not %r" % (item.name, parent, section))
            if row.get("description") and item.description != row["description"]:
                wrong.append("%r's tooltip does not match the row's" % item.name)
    return wrong


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    library = argv[argv.index("--library") + 1] if "--library" in argv else None
    addon = argv[argv.index("--addon") + 1] if "--addon" in argv else DEFAULT_ADDON
    shader_id = argv[argv.index("--shader") + 1] if "--shader" in argv else "umashader-0.2.6"
    write = "--write" in argv
    if not library or not os.path.exists(library):
        say("name a library with --library <file.blend>")
        return 2
    if addon not in sys.path:
        sys.path.insert(0, os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators"))
    # The extension has to be enabled before its modules can be imported, and the factory settings are read first or
    # enabling it takes them with it.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    addon_utils.enable(ADDON, default_set=True, handle_error=None)

    shaders, control = addon_modules(addon)
    manifest, problems = shaders.load(shader_id)
    if manifest is None:
        say("%s does not load: %s" % (shader_id, "; ".join(problems)))
        return 2
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(library))
    say("== %s, %s" % (os.path.basename(library), "writing" if write else "dry run"))
    for role in sorted((manifest.get("role_materials") or {}), key=control._role_order):
        rows = [row for row in manifest.get("settings") or []
                if isinstance(row, dict) and row.get("material", "default") == role]
        if not rows:
            continue
        material = bpy.data.materials.get((manifest.get("role_materials") or {}).get(role) or "")
        node = control.shader_group_of(material, manifest, role=role)
        if node is None or node.node_tree is None:
            say("")
            say("-- role %s: wears no group this shader names, nothing to panel" % role)
            continue
        tree = node.node_tree
        say("")
        say("-- role %s: group %r, %d row(s)" % (role, tree.name, len(rows)))
        sections, missing = planned(tree, rows, manifest.get("name") or shader_id)
        for label in missing:
            check("every row names a socket this group offers", False, label)
        counts = apply(tree, sections, write)
        say("   %d socket(s) %s, %d tooltip(s) %s, %d already in place"
            % (counts["moved"], "moved" if write else "would move", counts["described"],
               "stamped" if write else "would be stamped", counts["already"]))
        if write:
            wrong = verify(tree, sections)
            check("%s: every socket sits in its section's panel, with its tooltip" % role, not wrong,
                  "%s" % wrong[:4])

    say("")
    if failures:
        say("RESULT: FAIL - %d problem(s)" % len(failures))
        for label in failures:
            say("  - %s" % label)
        return 1
    if not write:
        say("nothing written: pass --write")
        return 0
    bpy.ops.wm.save_mainfile()
    say("written: %s" % os.path.abspath(library))
    return 0


if __name__ == "__main__":
    sys.exit(main())
