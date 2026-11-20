"""Print the material comments of a pmx, filtered by a substring - what a reader of the exporter's own tokens sees.

    python Tools/dump_material_comments.py <model.pmx> [<substring>]

Blender-free: it reads the file with `pmx_inspect.read_model`, so it works before anything is imported. It exists
because the tokens this repository's outline work depends on (`triple=`, `cutoff_type=`, `cutoff=`, `outline_width=`,
`wet=`, …) are the exporter's *output*, and the quickest way to ask whether a change wrote them is to look at a real
export rather than at the code that should have.

Measured on Curren Chan 1038 costume 26 (`curren_chan_1038_26_cutoff.pmx`): the body `cutoff_type=3 cutoff=0.5`, its
`Alpha0`/`Alpha1` sheets `cutoff_type=3 cutoff=0.2`, the hair `cutoff_type=3 cutoff=0.5`, the face `cutoff_type=1`
and the tail `cutoff=0.5` with no type - the four different rules the add-on's shell now cuts by.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmx_inspect


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    model = pmx_inspect.read_model(sys.argv[1])
    needle = sys.argv[2] if len(sys.argv) > 2 else ""
    print("extra_uv %r materials %d" % (model.extra_uv, len(model.materials)))
    for material in model.materials:
        name = material.name or ""
        if needle and needle.lower() not in name.lower():
            continue
        print("--- %s\n%s" % (name, getattr(material, "comment", "") or ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
