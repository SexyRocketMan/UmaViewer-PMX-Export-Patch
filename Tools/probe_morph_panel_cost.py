"""What the Morphs panel's new search and family-prefix stripping cost per redraw.

    blender --background --factory-startup --python Tools/probe_morph_panel_cost.py -- <model.pmx> [--runs 50]

The panel rebuilds its rows on every redraw, so the question for a per-redraw feature is how much work it adds to work
already being done. This measures three things over the same character, in microseconds per redraw:

1. `MorphFamilies.groups(meshes)` - the grouping the panel already did, which walks every key block of every mesh;
2. the label and filter pass the search box adds, with an empty query and with a query that keeps every row;
3. the same pass with a query that keeps almost nothing, so the cost is not measured only on the easy case.

The rows themselves are drawn by Blender's own C layout code and are not timed here; what this can answer is whether
the *Python* half grew by something visible next to the grouping it sits on.
"""
import os
import sys
import time

import bpy
import addon_utils

ADDON = "bl_ext.user_default.uma_addon"


def blender_setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable(ADDON, default_set=True, persistent=False)


def import_model(path):
    blender_setup()
    # `MORPHS` is what puts the shape keys on the face mesh; without it a model imports with no morph data at all.
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE', 'MORPHS'},
                                  log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects
              if obj.type == 'MESH' and getattr(obj.data, "shape_keys", None) is not None]
    return meshes


def timed(function, runs):
    """`(mean microseconds, last return value)` over `runs` calls, after one warm-up."""
    value = function()
    start = time.perf_counter()
    for _ in range(runs):
        value = function()
    return (time.perf_counter() - start) / runs * 1e6, value


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    runs = 50
    if "--runs" in argv:
        index = argv.index("--runs")
        runs = int(argv[index + 1])
        argv = argv[:index] + argv[index + 2:]
    paths = [value for value in argv if not value.startswith("--")]
    if not paths or not os.path.exists(paths[0]):
        print("name a .pmx with morphs on it")
        return 1

    import importlib
    families = importlib.import_module(ADDON + ".uma_addon.addons.uma_addon.operators.MorphFamilies")
    panels = importlib.import_module(ADDON + ".uma_addon.addons.uma_addon.panels.AddonPanels")

    meshes = import_model(paths[0])
    if not meshes:
        print("%s carries no shape keys" % os.path.basename(paths[0]))
        return 1
    keys = sum(len([block for block in mesh.data.shape_keys.key_blocks if block.name != "Basis"])
               for mesh in meshes)
    grouped = families.groups(meshes)
    print("%s: %d mesh(es), %d morph key(s) over %d families, %d run(s) each"
          % (os.path.basename(paths[0]), len(meshes), keys, len(grouped), runs))

    def rows(query):
        """The panel's own pass: label every visible row, keeping the ones the query matches."""
        kept = 0
        for family, entries in grouped.items():
            for _mesh, block in entries:
                label = panels._morph_label(block.name, family)
                if query and query not in label.lower() and query not in block.name.lower():
                    continue
                kept += 1
        return kept

    base, _ = timed(lambda: families.groups(meshes), runs)
    empty, kept_empty = timed(lambda: rows(""), runs)
    every, kept_every = timed(lambda: rows("a"), runs)
    almost, kept_almost = timed(lambda: rows("zzzz"), runs)
    print("  groups()                        %7.1f us/redraw" % base)
    print("  labels + search, empty query    %7.1f us/redraw  (%d row(s))" % (empty, kept_empty))
    print("  labels + search, query 'a'      %7.1f us/redraw  (%d row(s))" % (every, kept_every))
    print("  labels + search, query 'zzzz'   %7.1f us/redraw  (%d row(s))" % (almost, kept_almost))

    # The keyframed-only switch, which the panel reads only while it is switched on. Measured twice: as an export
    # arrives (usually no animation on the shape keys) and with every key keyed, which is what loading a vmd makes.
    idle, _ = timed(lambda: families.keyframed(meshes), runs)
    keyed = 0
    for mesh in meshes:
        keys = getattr(mesh.data, "shape_keys", None)
        for block in (keys.key_blocks[1:] if keys is not None else []):
            block.keyframe_insert("value", frame=1)
            keyed += 1
    loaded, found = timed(lambda: families.keyframed(meshes), runs)
    print("  keyframed(), nothing animated  %7.1f us/redraw" % idle)
    print("  keyframed(), %4d keyed keys   %7.1f us/redraw  (%d mesh(es) animated)"
          % (keyed, loaded, len(found)))
    print("  added per redraw                %7.1f us (empty) / %7.1f us (matches all) / %7.1f us (all keyed)"
          % (empty, every, loaded))
    print("  as a share of the grouping      %6.1f %% / %6.1f %%"
          % (100.0 * empty / base if base else 0.0, 100.0 * every / base if base else 0.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
