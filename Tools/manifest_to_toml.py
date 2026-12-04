"""Convert a shader manifest from the flat JSON layout to a directory shader in TOML.

    python Tools/manifest_to_toml.py --addon <add-on repo> --id example-1.0 [--write] [--out <folder>]

Reads `<addon>/uma_addon/addons/uma_addon/operators/shaders/<id>.json` and emits

    <out>/<id>/manifest.toml          the shader's own half, in TOML, without `id` or `blend`
    <out>/<id>/<library>.blend        the library it names, copied beside it

`id` goes because the directory is the id; `blend` goes because the library beside the manifest is the one it draws from.
`"settings": null` becomes `settings = false`: TOML has no null, and the two have the same meaning here - decline the
inherited rows - while *absence* keeps the other meaning, inherit.

The conversion is proved, not assumed: `Tools/verify_manifest_directory.py` converts a shipped shader in a scratch folder
and requires the expansion to match the one the JSON produced, field for field. This tool is what makes phase 2 and 3 of
the migration mechanical instead of retyped, and it refuses shapes it does not know rather than guessing at them.
"""
import argparse
import json
import os
import shutil
import sys

#: Shape hints the emitter understands, per top-level key. Anything else is refused: a converter that guesses produces a
#: file that loads and means something else, which is worse than one that stops.
#: `scalar` - a string, number or boolean; `strings` - a list of them; `table` - string to string; `records` - a list of
#: tables; `recipes` - a table of lists of tables; `none` - allowed to be null, written as `false`.
SHAPES = {
    "extends": "scalar", "name": "scalar", "key_prefix": "scalar",
    # `id` and `blend` are what a shader directory supplies, so they are dropped by default - but a manifest that is not
    # in a directory it owns (a probe borrowing another shader's library) may still state them, so they have a shape.
    "id": "scalar", "blend": "scalar", "notes": "scalar", "groups": "table",
    "supports": "strings", "group_hints": "strings", "source_image_nodes": "strings",
    "settings": "none", "materials": "table",
    "parts": "records", "part_inputs": "records", "textures": "recipes",
}


def fail(message):
    print("manifest_to_toml: %s" % message)
    raise SystemExit(2)


def quote(value):
    """A TOML basic string, which is JSON's with one more escape to think about."""
    return json.dumps(str(value), ensure_ascii=False)


def scalar(value, key):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return quote(value)
    fail("%r holds %s, which this converter does not write" % (key, type(value).__name__))


def inline_value(value, key):
    """Any value as one TOML expression: a scalar, an array, or an inline table - nesting allowed.

    TOML needs no newlines inside an inline table, so a settings row's `target` or `set_inputs` can stay on its own line
    where a reader can see it, instead of becoming a sub-table three screens below the row it belongs to.
    """
    if isinstance(value, dict):
        return "{ %s }" % ", ".join("%s = %s" % (name, inline_value(item, name))
                                    for name, item in value.items())
    if isinstance(value, list):
        return "[%s]" % ", ".join(inline_value(item, key) for item in value)
    return scalar(value, key)


def check_records(value, key):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        fail("%r is not a list of tables: %r" % (key, value))
    return value


def convert(manifest, title, drop=("id", "blend", "notes")):
    """`(text, dropped)` - the TOML for one manifest, and the keys left out because the layout supplies them.

    `drop` is what this leaves out by default: `id` and `blend` are what a shader directory supplies, and `notes` was
    prose that moved into `docs/`. A caller that needs them written - a probe planting a manifest that borrows another
    shader's library - passes a shorter list.
    """
    lines, tables = [], []
    dropped = []
    for key, value in manifest.items():
        if key in drop:
            dropped.append(key)
            continue
        shape = SHAPES.get(key)
        if shape is None:
            fail("%r is not a key this converter knows - teach it the shape before converting a manifest that states "
                 "it" % key)
        if shape == "scalar":
            lines.append("%s = %s" % (key, scalar(value, key)))
        elif shape == "strings":
            lines.append("%s = %s" % (key, inline_value(value, key)))
        elif shape == "table":
            lines.append("%s = %s" % (key, inline_value(value, key)))
        elif shape == "none":
            # `settings` is the one key that is a *sentinel* or a body of rows, in either of two shapes: a flat list of
            # rows, or the block form (`{section: [row, ...]}`) the two shipped shaders use.
            if value is None:
                lines.append("# `\"%s\": null` in the JSON: none of the shared rows apply to this shader.\n"
                             "%s = false" % (key, key))
            elif isinstance(value, list):
                tables.append((key, check_records(value, key)))
            elif isinstance(value, dict):
                for section, rows in value.items():
                    for row in check_records(rows, "%s.%s" % (key, section)):
                        tables.append(('%s."%s"' % (key, section), [row]))
            else:
                fail("%r is none of the shapes a settings block has: %r" % (key, type(value).__name__))
        elif shape == "records":
            tables.append((key, check_records(value, key)))
        elif shape == "recipes":
            if not isinstance(value, dict):
                fail("%r is not a table of recipes: %r" % (key, value))
            for role, rows in value.items():
                for row in check_records(rows, "%s.%s" % (key, role)):
                    tables.append(("%s.%s" % (key, role), [row], role))

    body = ["# %s" % title, "#", "# Converted from the flat JSON manifest by `Tools/manifest_to_toml.py`. The id is this",
            "# directory and the library is the .blend beside it, so neither is written here.", ""]
    body.extend(lines)
    for name, rows, *_rest in tables:
        for row in rows:
            body.append("")
            body.append("[[%s]]" % name)
            for row_key, row_value in row.items():
                if isinstance(row_value, list):
                    body.append("%s = %s" % (row_key, inline_value(row_value, row_key)))
                elif isinstance(row_value, dict):
                    body.append("%s = %s" % (row_key, inline_value(row_value, row_key)))
                else:
                    body.append("%s = %s" % (row_key, scalar(row_value, row_key)))
    return "\n".join(body) + "\n", dropped


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--addon", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                       "..", "uma_addon_agemasen"))
    parser.add_argument("--id", required=True)
    parser.add_argument("--out", default=None, help="where to write the directory (default: a scratch folder)")
    parser.add_argument("--write", action="store_true", help="write the files; without it, print and stop")
    parser.add_argument("--copy-library", action="store_true",
                        help="also copy the .blend the manifest names beside the new manifest")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

    shaders = os.path.join(options.addon, "uma_addon", "addons", "uma_addon", "operators", "shaders")
    source = os.path.join(shaders, "%s.json" % options.id)
    if not os.path.exists(source):
        fail("no flat manifest at %s" % source)
    with open(source, encoding="utf-8") as handle:
        manifest = json.load(handle)

    text, dropped = convert(manifest, "Shader manifest for %s" % manifest.get("name", options.id))
    print("== %s" % options.id)
    print("   left out because the layout supplies them: %s" % (", ".join(dropped) or "none"))
    print("   %d line(s) of TOML, %d character(s)" % (text.count("\n"), len(text)))
    if not options.write:
        print("")
        print(text)
        print("nothing written: pass --write")
        return 0

    out = options.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                                     "BuildDev", "manifest_recon", "converted")
    target = os.path.join(out, options.id)
    os.makedirs(target, exist_ok=True)
    with open(os.path.join(target, "manifest.toml"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("   wrote %s" % os.path.join(target, "manifest.toml"))
    if options.copy_library:
        library = manifest.get("blend")
        if not library:
            fail("%s names no library to copy" % source)
        shutil.copy2(os.path.join(shaders, library), os.path.join(target, library))
        print("   copied %s beside it" % library)
    return 0


if __name__ == "__main__":
    sys.exit(main())
