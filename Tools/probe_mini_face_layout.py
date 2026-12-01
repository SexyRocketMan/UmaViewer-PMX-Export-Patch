"""Compare the mini (chibi) face between an old export and a current one: vertex counts, islands, and ring UVs.

    blender --background --factory-startup --python Tools/probe_mini_face_layout.py -- <file-or-folder> [more ...]

For every `.pmx` given (or every `.pmx` in a folder) this imports it, and reports per **material** the vertex count
and the sizes of its connected islands - which is what tells a layout-A mini face from anything else. It then reports,
for the `face0` material, how many of its corners land on the eye-ring UVs the add-on deletes, so a change in the
export shows up as a number rather than as a broken render.

Read-only: nothing is written and no operator is run.
"""
import os
import sys

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
PATHS = [argument for argument in ARGS if not argument.startswith("--")]

#: The eye-ring UVs the add-on deletes, with its own tolerance - imported from the add-on so the probe cannot drift.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators import AddonOperators as fixmini
    RING_UVS = fixmini.FIXMINI_EYE_RING_UVS
    TOLERANCE = fixmini.FIXMINI_UV_TOLERANCE
except Exception as problem:                                  # noqa: BLE001 - the probe still reports counts
    RING_UVS, TOLERANCE = [], 0.0
    print("[layout] eye-ring table unavailable:", problem)


def say(*parts):
    print("[layout]", *parts, flush=True)


def files():
    found = []
    for path in PATHS:
        if os.path.isdir(path):
            found.extend(os.path.join(path, name) for name in sorted(os.listdir(path))
                         if name.lower().endswith(".pmx"))
        else:
            found.append(path)
    return found


def islands(mesh, material_index):
    """Sizes of the connected face islands among the faces wearing one material."""
    seen, sizes = set(), []
    for polygon in mesh.polygons:
        if polygon.material_index != material_index or polygon.index in seen:
            continue
        stack, verts = [polygon], set()
        seen.add(polygon.index)
        while stack:
            current = stack.pop()
            verts.update(current.vertices)
            for vertex in current.vertices:
                for linked in mesh.polygons:
                    pass
            for loop in current.loop_indices:
                pass
        sizes.append(len(verts))
    return sizes


def vertex_order(mesh, material_index):
    """`(order hash, sorted hash)` of one material's vertex positions - reordering moves the first only."""
    import hashlib
    vertices = sorted({vertex for polygon in mesh.polygons if polygon.material_index == material_index
                       for vertex in polygon.vertices})
    positions = [tuple(round(value, 6) for value in mesh.vertices[index].co) for index in vertices]
    ordered = hashlib.sha1(repr(positions).encode()).hexdigest()[:10]
    shuffled = hashlib.sha1(repr(sorted(positions)).encode()).hexdigest()[:10]
    return ordered, shuffled


def island_sizes(mesh, material_index):
    """Connected islands of one material, by shared vertices - the definition `fixmini` uses on the bmesh."""
    by_face = [polygon for polygon in mesh.polygons if polygon.material_index == material_index]
    parent = {polygon.index: polygon.index for polygon in by_face}

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    owner = {}
    for polygon in by_face:
        for vertex in polygon.vertices:
            if vertex in owner:
                left, right = find(owner[vertex]), find(polygon.index)
                if left != right:
                    parent[right] = left
            else:
                owner[vertex] = polygon.index
    counts = {}
    for polygon in by_face:
        root = find(polygon.index)
        counts.setdefault(root, set()).update(polygon.vertices)
    return sorted((len(verts) for verts in counts.values()), reverse=True)


def report(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, handle_error=None)
    try:
        bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08)
    except Exception as problem:                              # noqa: BLE001
        say("%-40s IMPORT FAILED: %s" % (os.path.basename(path), problem))
        return
    mesh_obj = max((obj for obj in bpy.data.objects if obj.type == 'MESH' and obj.data.vertices),
                   key=lambda obj: len(obj.data.vertices), default=None)
    if mesh_obj is None:
        say("%-40s no mesh" % os.path.basename(path))
        return
    mesh = mesh_obj.data
    say("%-40s %6d verts, %3d material(s)" % (os.path.basename(path), len(mesh.vertices), len(mesh.materials)))
    say("    objects: %s" % ", ".join(sorted(obj.name for obj in bpy.data.objects if obj.type == 'MESH'))[:200])
    uvs = mesh.uv_layers.active
    for index, material in enumerate(mesh.materials):
        name = material.name if material is not None else "?"
        if not any(key in name.lower() for key in ("face0", "mouth", "eye", "mayu", "cheek")):
            continue
        sizes = island_sizes(mesh, index)
        # The order the vertices arrive in is what a hardcoded index list depends on, and it is invisible in counts:
        # the sequence hash changes when the export reorders, the sorted hash only when the geometry does.
        order_hash, sorted_hash = vertex_order(mesh, index)
        say("    [%2d] %-30s %5d verts, islands %s, order %s, sorted %s"
            % (index, name, sum(sizes), sizes[:6], order_hash, sorted_hash))
        if RING_UVS and "face0" in name.lower() and uvs is not None:
            hits = 0
            for polygon in mesh.polygons:
                if polygon.material_index != index:
                    continue
                for loop_index in polygon.loop_indices:
                    uv = uvs.data[loop_index].uv
                    if any(abs(uv.x - u) <= TOLERANCE and abs(uv.y - v) <= TOLERANCE for u, v in RING_UVS):
                        hits += 1
            say("         ring-uv corners: %d of %d" % (hits, sum(len(p.loop_indices) for p in mesh.polygons
                                                                 if p.material_index == index)))


for path in files():
    report(path)
