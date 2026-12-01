"""What "Fix mini" deletes from a mini's face, and whether a list of vertex indices can find it.

    python Tools/probe_mini_uma.py <file-or-folder> [more ...]                    # reads the pmx, no Blender
    blender --background --factory-startup --python Tools/probe_mini_uma.py -- <file-or-folder> [more ...] \\
        [--permute] [--residue] [--out report.txt]

`uma.fixmini` (add-on `operators/AddonOperators.py`, `FixMini.fixnormal`) opens the eyes of a mini umamusume by deleting
the two rings of eye geometry that the face mesh carries under its `face0` material, so the separate eye/mouth/brow
objects - which the game animates - show through. The rings are 25 vertices per eye, 50 in all.

The deletion used to be a list of fifty vertex indices (`67, 68, 77, ... 382`). A vertex index belongs to the file that
was written: the same character exported twice lists the same geometry in another order, and then those indices point
at other vertices. This probe measures the two ways of finding the same fifty - by index, and by the u/v pairs the
add-on now carries - on real mini exports and on two twins built from one:

* `--permute` reorders the imported mesh's vertices (a seeded shuffle) before measuring, which is what a different
  export of one model is: the geometry and its atlas places unchanged, the indices not.
* `--residue` adds a piece of the mouth mesh to the `face0` material as its own island, the way an export that repeats
  the mouth's rim under the face material does: 38 vertices in a 570-vertex face0, 26 of them on the mouth mesh, mapped
  into the `u 0.46-0.545, v 0.17-0.25` patch of the atlas.

Both twins are built by this script; neither is a shipped file. The measurement is of the *identification* - which
vertices a rule picks out - not of the rendered face.

Read-only: the imported copy is edited in memory and no file is written.
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pmx_inspect  # noqa: E402

try:
    import bpy  # noqa: F401
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

#: The fifty ring vertices, as u/v pairs in the face0 atlas and in the space mmd_tools imports (v flipped against the
#: pmx's own). The same table the add-on carries; kept in step by `verify_mini_uma.py`, which compares the two.
EYE_RING_UVS = [(0.6689, 0.3644), (0.6321, 0.3793), (0.7105, 0.3564), (0.7365, 0.3576), (0.727, 0.5392),
                (0.673, 0.5431), (0.629, 0.5216), (0.6101, 0.3998), (0.5987, 0.4347), (0.5989, 0.4918),
                (0.6079, 0.5321), (0.6158, 0.5723), (0.6693, 0.5789), (0.7208, 0.5762), (0.4026, 0.4918),
                (0.4028, 0.4347), (0.3725, 0.5216), (0.3914, 0.3998), (0.3698, 0.3788), (0.3935, 0.5321),
                (0.3857, 0.5723), (0.3322, 0.5789), (0.3285, 0.5431), (0.2806, 0.5762), (0.7593, 0.5609),
                (0.7726, 0.5129), (0.8012, 0.5331), (0.7575, 0.3657), (0.2422, 0.5609), (0.2003, 0.5331),
                (0.2745, 0.5392), (0.2289, 0.5129), (0.3328, 0.3631), (0.2907, 0.3551), (0.2647, 0.357),
                (0.2439, 0.3656), (0.2368, 0.34), (0.1962, 0.3813), (0.2049, 0.4332), (0.186, 0.4878),
                (0.173, 0.5146), (0.1813, 0.4435), (0.1853, 0.4125), (0.7647, 0.34), (0.8053, 0.3813),
                (0.7966, 0.4332), (0.8162, 0.4125), (0.8155, 0.4878), (0.8201, 0.4435), (0.8285, 0.5146)]

#: The fifty indices the pre-fix `FixMini.fixnormal` selected, transcribed from a 532-vertex face0.
OLD_INDEX_LIST = [67, 68, 77, 78, 79, 80, 81, 82, 84, 94, 102, 103, 105, 107, 121, 122, 123, 124, 125, 127,
                  128, 131, 133, 134, 159, 164, 166, 167, 209, 212, 213, 216, 217, 222, 224, 231, 256, 257,
                  261, 262, 263, 267, 269, 374, 375, 377, 378, 379, 380, 382]

UV_TOLERANCE = 2e-4
POSITION_TOLERANCE = 1e-4
RESIDUE_SHARE = 0.5
#: The patch of the face0 atlas the patched add-on deletes as mouth residue, in the same space as `EYE_RING_UVS`.
RESIDUE_WINDOW = (0.46, 0.545, 0.17, 0.25)

_VERSION_LINE = re.compile(r"UmaViewer\s+([^\s,]+)", re.IGNORECASE)


def near(uv, pair, tolerance=UV_TOLERANCE):
    return abs(uv[0] - pair[0]) <= tolerance and abs(uv[1] - pair[1]) <= tolerance


class FakeMesh:
    """The bpy-free path's stand-in for one material's geometry: positions, uvs and triangles."""

    def __init__(self, model, surfaces):
        self.model = model
        self.surfaces = surfaces
        self.vertices = sorted(set(surfaces))

    def uv(self, index):
        """The imported uv of vertex `index`: mmd_tools flips v against the pmx's own."""
        uv = self.model.vertices[index].uv
        return (uv[0], 1.0 - uv[1])

    def pos(self, index):
        return tuple(self.model.vertices[index].pos)

    def islands(self):
        parent = {}

        def find(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        tri = self.surfaces
        for i in range(0, len(tri) - 2, 3):
            a, b, c = tri[i], tri[i + 1], tri[i + 2]
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
            if find(a) != find(c):
                parent[find(c)] = find(a)
        groups = {}
        for vert in list(parent):
            groups.setdefault(find(vert), []).append(vert)
        return sorted(groups.values(), key=lambda verts: -len(verts))


def material_counts(model):
    """`{material name: (surfaces, vertices)}` for every material in the file."""
    table, start = {}, 0
    for material in model.materials:
        surfaces = model.surfaces[start:start + material.face_count]
        start += material.face_count
        table[material.name] = (surfaces, sorted(set(surfaces)))
    return table


def pick(table, needle):
    for name, value in table.items():
        if needle in name.lower():
            return name, value
    return None, None


def model_info(path):
    """The exporter line out of the model comment, and the uv layer count the file declares."""
    with open(path, "rb") as handle:
        data = handle.read(8192)
    position = 4
    position += 4
    count = data[position]
    position += 1
    globals_ = list(data[position:position + count])
    position += count
    encoding = "utf-16-le" if globals_[0] == 0 else "utf-8"
    texts = []
    for _ in range(4):
        length = int.from_bytes(data[position:position + 4], "little", signed=True)
        position += 4
        texts.append(data[position:position + length].decode(encoding, errors="replace"))
        position += length
    version = _VERSION_LINE.search(texts[2])
    return (version.group(1) if version else "-"), globals_[1]


def analyse(path):
    """One row of the fleet table, and the model behind it."""
    model = pmx_inspect.read_model(path)
    table = material_counts(model)
    face0_name, face0_value = pick(table, "face0")
    if face0_name is None:
        return None
    face0_surfaces, face0_verts = face0_value
    mouth_name, mouth_value = pick(table, "mouth")
    face0 = FakeMesh(model, face0_surfaces)
    mouth = FakeMesh(model, mouth_value[0]) if mouth_name else None

    ring = [index for index in face0_verts if any(near(face0.uv(index), pair) for pair in EYE_RING_UVS)]
    by_index = [face0_verts[i] for i in OLD_INDEX_LIST if i < len(face0_verts)]
    window = [index for index in face0_verts
              if RESIDUE_WINDOW[0] <= face0.uv(index)[0] <= RESIDUE_WINDOW[1]
              and RESIDUE_WINDOW[2] <= face0.uv(index)[1] <= RESIDUE_WINDOW[3]]
    mouth_positions = [tuple(mouth.pos(index)) for index in (mouth_value[1] if mouth_name else [])]
    islands = face0.islands()
    shares = []
    for island in islands:
        on_mouth = 0
        for index in island:
            point = face0.pos(index)
            if any(abs(point[0] - other[0]) <= POSITION_TOLERANCE
                   and abs(point[1] - other[1]) <= POSITION_TOLERANCE
                   and abs(point[2] - other[2]) <= POSITION_TOLERANCE for other in mouth_positions):
                on_mouth += 1
        shares.append((len(island), round(on_mouth / len(island), 3) if island else 0.0))

    exporter, uv_layers = model_info(path)
    return {
        "path": path,
        "exporter": exporter,
        "uv_layers": uv_layers,
        "face0": len(face0_verts),
        "islands": [len(island) for island in islands],
        "island_mouth_share": shares,
        "ring": len(ring),
        "by_index": len(by_index),
        "index_hits": len(set(by_index) & set(ring)),
        "window": len(window),
        "mouth": len(mouth_value[1]) if mouth_name else 0,
        "model": model,
        "table": table,
        "face0_name": face0_name,
        "mouth_name": mouth_name,
    }


def models(targets):
    """Every `.pmx` named, or found under a named folder."""
    found = []
    for target in targets:
        if os.path.isdir(target):
            for root, _dirs, files in os.walk(target):
                found += [os.path.join(root, name) for name in files if name.lower().endswith(".pmx")]
        elif os.path.exists(target):
            found.append(target)
    return sorted(found)


HEADER = ("file", "exporter", "face0", "islands", "ring", "index", "hits", "window", "footnote")


def python_table(paths):
    """The fleet table, from the files alone."""
    rows = []
    print("%-46s %-12s %5s %-16s %4s %5s %4s %6s" %
          ("file", "exporter", "face0", "islands", "ring", "index", "hits", "window"))
    for path in paths:
        try:
            info = analyse(path)
        except Exception as error:  # noqa: BLE001 - a scan reports what it could not read
            print("%-46s  could not read: %s" % (os.path.basename(path), error))
            continue
        if info is None:
            continue
        rows.append(info)
        print("%-46s %-12s %5d %-16s %4d %5d %4d %6d" %
              (os.path.basename(path)[:46], info["exporter"], info["face0"],
               "/".join(str(size) for size in info["islands"]), info["ring"], info["by_index"],
               info["index_hits"], info["window"]))
    if rows:
        exact = sum(1 for row in rows if row["index_hits"] == row["ring"] == len(EYE_RING_UVS))
        print("")
        print("%d model(s) with a face0 material; %d of them list the ring geometry at exactly the fifty hardcoded "
              "indices" % (len(rows), exact))
        print("  ring vertices found by uv: %s" %
              ", ".join(str(row["ring"]) for row in rows))
        print("  face0 island sizes:        %s" %
              ", ".join("/".join(str(size) for size in row["islands"]) for row in rows))
        print("  islands sitting on the mouth, as vertices:share - %s" %
              " | ".join(", ".join("%d:%.2f" % share for share in row["island_mouth_share"]) for row in rows))
        print("  vertices inside the u %.3f-%.3f / v %.3f-%.3f residue window: %d of %d faces" %
              (RESIDUE_WINDOW[0], RESIDUE_WINDOW[1], RESIDUE_WINDOW[2], RESIDUE_WINDOW[3],
               sum(1 for row in rows if row["window"]), len(rows)))
    return rows


# ---------------------------------------------------------------- Blender side


def blender_setup():
    import addon_utils
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)


def imported_parts(path):
    """Import one model and split it by material, the way `FixMini.execute` starts."""
    blender_setup()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.mmd_tools.separate_by_materials()
    return [obj for obj in bpy.context.selected_objects if obj.type == 'MESH']


def import_body(path):
    """Import one model and leave it as the importer wrote it: one mesh with every material on it."""
    blender_setup()
    bpy.ops.mmd_tools.import_model(filepath=path, scale=0.08, types={'MESH', 'ARMATURE'}, log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    for obj in bpy.data.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    return body


def permute_vertex_order(obj, seed=7):
    """Rebuild `obj`'s mesh with its vertices in another order - what a second export of one model is."""
    import random
    mesh = obj.data
    count = len(mesh.vertices)
    order = list(range(count))
    random.Random(seed).shuffle(order)                    # new position -> old vertex
    new_of = {old: new for new, old in enumerate(order)}
    positions = [tuple(mesh.vertices[old].co) for old in order]
    uvs = [[tuple(mesh.uv_layers.active.data[loop].uv) for loop in range(len(mesh.loops))]]
    faces = [tuple(new_of[index] for index in polygon.vertices) for polygon in mesh.polygons]
    materials = [polygon.material_index for polygon in mesh.polygons]
    # loop order follows the polygons, so rebuild the uv list polygon by polygon
    corner = 0
    flat_uvs = []
    for polygon in mesh.polygons:
        for loop in range(polygon.loop_start, polygon.loop_start + polygon.loop_total):
            flat_uvs.append(tuple(mesh.uv_layers.active.data[loop].uv))
        corner += polygon.loop_total
    rebuilt = bpy.data.meshes.new(mesh.name + "_permuted")
    rebuilt.from_pydata(positions, [], faces)
    rebuilt.update()
    layer = rebuilt.uv_layers.new(name="UVMap")
    for index, uv in enumerate(flat_uvs):
        layer.data[index].uv = uv
    for polygon, material in zip(rebuilt.polygons, materials):
        polygon.material_index = material
    for material in mesh.materials:
        rebuilt.materials.append(material)
    obj.data = rebuilt
    return len(order)


def add_mouth_residue(face0_obj, mouth_obj):
    """Add a copy of the mouth mesh under the face material, in the atlas patch the residue rule is named for.

    One vertex in four is moved off the mouth so the copy is a *majority* on it rather than an exact duplicate: the
    export this stands in for has 26 of its 38 residue vertices on the mouth, not all of them.
    """
    import bmesh
    import mathutils
    mesh = face0_obj.data
    face_index = next((index for index, material in enumerate(mesh.materials)
                       if material and "face0" in material.name), 0)
    matrix = face0_obj.matrix_world.inverted() @ mouth_obj.matrix_world
    source = mouth_obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    uv_layer = bm.loops.layers.uv.active
    mouth_verts = []
    for position, vertex in enumerate(source.vertices):
        point = matrix @ vertex.co
        if position % 4 == 3:
            point = point + mathutils.Vector((0.0, 0.01, 0.0))
        mouth_verts.append(bm.verts.new(point))
    bm.verts.ensure_lookup_table()
    added = 0
    for polygon in source.polygons:
        try:
            face = bm.faces.new([mouth_verts[index] for index in polygon.vertices])
        except ValueError:
            continue
        face.material_index = face_index
        for corner in range(polygon.loop_total):
            # kept inside the window the patched add-on names, spread over it so the copy is not one degenerate uv
            u = RESIDUE_WINDOW[0] + (RESIDUE_WINDOW[1] - RESIDUE_WINDOW[0]) * (0.1 + 0.8 * (added % 13) / 12.0)
            v = RESIDUE_WINDOW[2] + (RESIDUE_WINDOW[3] - RESIDUE_WINDOW[2]) * (0.1 + 0.8 * (added % 7) / 6.0)
            face.loops[corner][uv_layer].uv = (u, v)
        added += 1
    bm.to_mesh(mesh)
    bm.free()
    return len(mouth_verts), added


def blender_analyse(path, permute=False, residue=False):
    """One model, measured the way `FixMini.fixnormal` measures it: the joined eye+face0 mesh."""
    import bmesh
    parts = imported_parts(path)
    mouth = next((obj for obj in parts if "_mouth" in obj.name), None)
    eyes = [obj for obj in parts if "_eye" in obj.name]
    face0 = next((obj for obj in parts if "_face0" in obj.name), None)
    if face0 is None or mouth is None:
        print("%s: no _face0/_mouth material, not a mini" % os.path.basename(path))
        return None

    # the resident mouth piece, chosen the way the operator chooses it: separate loose, drop the last one
    for obj in bpy.data.objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = mouth
    mouth.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE')
    bpy.ops.object.mode_set(mode='OBJECT')
    dropped = bpy.context.selected_objects[-1]
    dropped_verts = len(dropped.data.vertices)
    kept = [obj for obj in bpy.context.selected_objects if obj is not dropped]
    bpy.data.objects.remove(dropped, do_unlink=True)
    kept_verts = sum(len(obj.data.vertices) for obj in kept)

    # join the eyes into face0, exactly as the operator does
    stats = {"eye_verts": sum(len(obj.data.vertices) for obj in eyes),
             "face0_verts": len(face0.data.vertices),
             "mouth_kept": kept_verts,
             "mouth_dropped": dropped_verts}
    for obj in bpy.data.objects:
        obj.select_set(False)
    for obj in eyes + [face0]:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = face0
    bpy.ops.object.join()
    face_obj = bpy.context.active_object
    if permute:
        permute_vertex_order(face_obj)
    if residue:
        add_mouth_residue(face_obj, kept[0])

    mesh = face_obj.data
    face_materials = {index for index, material in enumerate(mesh.materials)
                      if material and "face0" in material.name}
    uvs = mesh.uv_layers.active.data
    order = sorted({vertex for polygon in mesh.polygons if polygon.material_index in face_materials
                    for vertex in polygon.vertices})
    local = {vertex: position for position, vertex in enumerate(order)}

    def ring_vertices():
        found = set()
        for polygon in mesh.polygons:
            if polygon.material_index not in face_materials:
                continue
            for loop in range(polygon.loop_start, polygon.loop_start + polygon.loop_total):
                uv = uvs[loop].uv
                if any(near(uv, pair) for pair in EYE_RING_UVS):
                    found.add(mesh.loops[loop].vertex_index)
        return found

    ring = ring_vertices()
    by_index = {order[index] for index in OLD_INDEX_LIST if index < len(order)}
    window = set()
    for polygon in mesh.polygons:
        if polygon.material_index not in face_materials:
            continue
        for loop in range(polygon.loop_start, polygon.loop_start + polygon.loop_total):
            uv = uvs[loop].uv
            if (RESIDUE_WINDOW[0] <= uv[0] <= RESIDUE_WINDOW[1]
                    and RESIDUE_WINDOW[2] <= uv[1] <= RESIDUE_WINDOW[3]):
                window.add(mesh.loops[loop].vertex_index)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    islands = []
    seen = set()
    for face in bm.faces:
        if face.material_index not in face_materials or face.index in seen:
            continue
        seen.add(face.index)
        stack, verts = [face], set()
        while stack:
            current = stack.pop()
            verts.update(current.verts)
            for vert in current.verts:
                for linked in vert.link_faces:
                    if linked.material_index in face_materials and linked.index not in seen:
                        seen.add(linked.index)
                        stack.append(linked)
        islands.append(verts)
    mouth_positions = {tuple(round(value, 5) for value in (face_obj.matrix_world.inverted()
                                                           @ (kept[0].matrix_world @ vertex.co)))
                       for obj in kept for vertex in obj.data.vertices}
    shares = []
    on_mouth = set()
    for island in sorted(islands, key=len, reverse=True):
        sitting = {vert for vert in island
                   if tuple(round(value, 5) for value in vert.co) in mouth_positions}
        shares.append((len(island), round(len(sitting) / len(island), 3)))
        if len(island) >= 4 and len(sitting) >= RESIDUE_SHARE * len(island):
            on_mouth |= {vert.index for vert in island}
    bm.free()

    result = {
        "path": path,
        "permuted": permute,
        "residue": residue,
        "eye_verts": stats["eye_verts"],
        "face0_verts": len(order),
        "ring": len(ring),
        "by_index": len(by_index),
        "index_hits": len(by_index & ring),
        "index_wrong": len(by_index - ring),
        "ring_missed": len(ring - by_index),
        "window": len(window),
        "islands": sorted((len(island) for island in islands), reverse=True),
        "island_mouth_share": shares,
        "residue_verts": len(on_mouth),
        "mouth_kept": stats["mouth_kept"],
        "mouth_dropped": stats["mouth_dropped"],
    }
    print("%-40s permute=%-5s residue=%-5s face0=%4d islands=%-22s ring=%2d by_index=%2d hits=%2d wrong=%2d "
          "window=%3d residue=%3d mouth(kept/dropped)=%d/%d" %
          (os.path.basename(path)[:40], permute, residue, len(order),
           "/".join(str(size) for size in result["islands"]), len(ring), len(by_index),
           result["index_hits"], result["index_wrong"], len(window), len(on_mouth),
           stats["mouth_kept"], stats["mouth_dropped"]))
    return result


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    permute = "--permute" in argv
    residue = "--residue" in argv
    targets = [value for value in argv if not value.startswith("--")]
    paths = models(targets)
    if not paths:
        print("nothing to measure: give a .pmx or a folder")
        return 1
    if not IN_BLENDER:
        python_table(paths)
        return 0

    print("Blender %s, %d model(s)" % (bpy.app.version_string, len(paths)))
    rows = []
    for path in paths:
        row = blender_analyse(path, permute=permute, residue=residue)
        if row is not None:
            rows.append(row)
    if rows:
        print("")
        print("%d model(s): the ring-by-uv rule finds %s of %d ring vertices; the hardcoded index list lands on "
              "%s of them" % (len(rows), "/".join(str(row["ring"]) for row in rows), len(EYE_RING_UVS),
                              "/".join(str(row["index_hits"]) for row in rows)))
        print("  wrong vertices the index list would delete: %s" %
              "/".join(str(row["index_wrong"]) for row in rows))
        print("  ring vertices the index list would leave behind: %s" %
              "/".join(str(row["ring_missed"]) for row in rows))
        print("  residue window vertices: %s" % "/".join(str(row["window"]) for row in rows))
        print("  island share on the mouth: %s" %
              " | ".join(", ".join("%.2f" % share for share in row["island_mouth_share"]) for row in rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
