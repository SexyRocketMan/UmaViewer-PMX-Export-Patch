"""Group a shaded character's slots by what their materials actually *are*, and count what could share one.

    blender --background --factory-startup --python Tools/probe_shared_materials.py -- <model.pmx> [--no-shading] [--no-share]

`probe_material_count.py` answers "how many materials"; this answers the next question, which is the only one that
decides whether sharing them is worth wiring: **which of them are identical, and how many faces each one covers.**

`--no-share` is not optional in practice any more: the shading run shares identical materials by default now, so a
shaded file has already lost the duplicates this probe is meant to find, and the clusters come back empty (measured:
31 materials over 30 slots, "0 could go"). With the switch off it reports the duplicates the sharing pass would merge -
46 materials over 45 slots as 30 signatures, 15 that could go on Curren Chan 1038/26.

The shading step copies a material per pmx slot - upstream's design - so a character whose slots repeat
(`mtl_chr_tear000`, `.001`, `.002`, `.003` are the same stock tear sheet four times) ends up with four copies of one
material. Sharing one across those slots is the real reduction, but it changes that per-slot copy rule, so it is
measured before it is built: every slot gets a signature (its material's whole node graph, the image set behind it and
the render settings, with node names normalised out so a copy and its source compare equal), slots are grouped by it,
and a group of more than one is a candidate with a face count attached.

**Nothing is wired.** This reads the file and prints. `--no-shading` measures the imported pmx instead of a shaded
character, which is how the report can say whether the duplicates are the import's or the shading's.

Three axes beyond the node graph decide whether two slots may really share a material, and the first run of this
probe ignored all three - which is why it reported a body cluster holding `_Alpha0.001` beside the plain body:

* **`Alpha` in the name** is the viewer's own marker for an alpha-shaded part (`UmaContainerCharacter` swaps on it),
  and it is also what excludes a face from the outline shell. Merging an `Alpha*` slot into a plain one would move
  both, so it is part of the signature.
* **the shell's own copies** are per-mask (`Uma Outline Material.001 [tex_bdy1038_26_base.png ch2]`), so they are
  identical node graphs that must *not* be merged; the prefix separates them.
* **the exporter's cutout tokens** (`cutoff_type=` / `cutoff=` / `triple=`) ride on `mmd_material.comment`, which no
  node graph shows, and they decide where each specular cuts.
"""
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
flags = [value for value in argv if value.startswith("--")]
MODEL = next((value for value in argv if not value.startswith("--")), None)
SHADE = "--no-shading" not in flags
#: The shell's material prefix, so its per-mask copies are never a sharing candidate.
SHELL_PREFIX = "Uma Outline Material"


def signature(material):
    """What this material *is*, with everything that makes two copies of one source compare equal.

    Node **names** are normalised to `.NNN`-stripped forms because Blender numbers them per file (`Image Texture`,
    `Image Texture.001`), which says nothing about the look and everything about which file it was made in. Links are
    resolved through the same normalisation, so a graph and its copy produce one tuple.

    The three axes that are **not** the node graph are appended here rather than left to the reader: see the module
    docstring for what each one breaks when it is ignored.
    """
    tree = getattr(material, "node_tree", None)
    name = material.name
    axes = ("Alpha" in name, name.startswith(SHELL_PREFIX), role_of(name), _cutout_tokens(material))
    if tree is None:
        return ("no node tree",) + axes

    def bare(value):
        head, dot, tail = value.rpartition(".")
        return head if dot and tail.isdigit() else value

    nodes = []
    for node in tree.nodes:
        # Everything is rendered to a **string**: a socket's `default_value` is a float on one node and a 4-vector on
        # the next, and sorting signatures that mix the two raises `TypeError: '<' not supported between 'float' and
        # 'tuple'` - which is how the first run of this probe died on a shaded character.
        values = []
        for socket in node.inputs:
            if not hasattr(socket, "default_value"):
                continue
            value = socket.default_value
            try:
                values.append(",".join("%.6f" % float(item) for item in value))
            except TypeError:
                values.append("%.6f" % float(value))
        image = getattr(node, "image", None)
        colours = getattr(image, "colorspace_settings", None) if image is not None else None
        nodes.append((node.bl_idname, bare(node.name),
                      image.name if image is not None else "",
                      colours.name if colours is not None else "",
                      tuple(values)))
    links = sorted((bare(link.from_node.name), link.from_socket.name,
                    bare(link.to_node.name), link.to_socket.name) for link in tree.links)
    return (tuple(sorted(nodes)), tuple(links),
            str(getattr(material, "surface_render_method", getattr(material, "blend_method", ""))),
            bool(material.use_backface_culling)) + axes


def _cutout_tokens(material):
    """The exporter's cutout tokens off `mmd_material.comment`, or "" when the material carries none."""
    mmd = getattr(material, "mmd_material", None)
    comment = getattr(mmd, "comment", "") if mmd is not None else ""
    tokens = [token for token in str(comment).replace("\n", " ").split()
              if token.split("=")[0] in ("cutoff_type", "cutoff", "triple")]
    return " ".join(sorted(tokens))


def images_of(material):
    """The image names behind a material, for the one-line cluster summary."""
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return []
    names = {node.image.name for node in tree.nodes if getattr(node, "image", None) is not None}
    return sorted(names)


def role_of(name):
    """The `[role]` the shading step writes into a copy's name, or a dash when there is none."""
    if " [" in name and name.rstrip().endswith("]"):
        return name.rstrip()[:-1].rsplit(" [", 1)[1]
    return "-"


def census(label, meshes):
    """Every slot on every mesh piece, grouped by signature.

    **Every mesh, not the body alone**: the shading run splits the face into its own object, so a face slot on the body
    covers no face there while the face piece draws thousands with the same materials. Measuring the body only called
    seventeen slots "idle" on this character - including the face, the eyes and every emoji decal - and not one of them
    is unused.
    """
    print("--- %s" % label)
    # **One slot list per mesh *data* block.** The face step splits the face into its own object and makes a static
    # copy, and those objects share the body's data - so walking objects counted the same 9,964 body faces three times
    # (measured: 29,892) and every cluster came out three times its real size.
    owners = {}
    for obj in meshes:
        owners.setdefault(obj.data, []).append(obj.name)
    blocks = sorted(owners, key=lambda data: -len(data.polygons))
    # The face step's static copy carries the same slot list as the piece it was made from and draws none of the
    # character the user sees, so it is left out of both the slot list and the face counts.
    drawn = [data for data in blocks if not data.name.endswith("_normals_static")]
    # **The slot list is per character, not per mesh block.** Three blocks carry the same 38 slots in the same order,
    # so listing slots per block counted the body three times (29,892 faces for a mesh of 28,391) and inflated every
    # cluster. Distinct slots are `(index, material)` pairs, and each one is named once.
    seen, slots = set(), []
    for data in drawn:
        for index in range(len(data.materials)):
            material = data.materials[index]
            if (index, material) in seen:
                continue
            seen.add((index, material))
            slots.append((index, material))
    print("MATERIALS %d in the file, %d slot(s) over %d mesh data block(s) and %d object(s): %s"
          % (len(bpy.data.materials), len(slots), len(blocks), len(meshes),
             ", ".join("%s %d face(s)" % (data.name, len(data.polygons)) for data in blocks)))

    faces = {}
    for data in drawn:
        for polygon in data.polygons:
            index = polygon.material_index
            material = data.materials[index] if index < len(data.materials) else None
            faces[material] = faces.get(material, 0) + 1

    groups = {}
    for index, material in slots:
        key = signature(material) if material is not None else ("empty slot",)
        groups.setdefault(key, []).append(("mesh", index, material, faces.get(material, 0)))

    # The shell's copies are identical graphs **by design** - each one carries a different mask - so they are counted
    # apart from the candidates. Sharing them would collapse the per-material cut the whole outline depends on.
    def is_shell(members):
        return any(material is not None and material.name.startswith(SHELL_PREFIX)
                   for _o, _i, material, _f in members)

    shared = {key: members for key, members in groups.items() if len(members) > 1}
    candidates = {key: members for key, members in shared.items() if not is_shell(members)}
    shell_slots = [entry for entry in slots if entry[1] is not None and entry[1].name.startswith(SHELL_PREFIX)]
    saving = sum(len(members) - 1 for members in candidates.values())
    print("DISTINCT %d signature(s) over %d slot(s): %d could share, so %d material(s) could go; %d shell slot(s) "
          "kept apart by construction (each carries its own mask)"
          % (len(groups), len(slots), sum(len(m) for m in candidates.values()), saving, len(shell_slots)))
    for key in sorted(candidates, key=lambda item: -sum(member[3] for member in candidates[item])):
        members = candidates[key]
        roles = sorted({role_of(material.name) if material is not None else "-" for _o, _i, material, _f in members})
        print("CLUSTER %d slot(s), %d face(s), role(s) %s"
              % (len(members), sum(face for _o, _i, _m, face in members), ", ".join(roles)))
        for name, index, material, face in members:
            print("    %-28s slot %-3d %-46s %6d face(s)"
                  % (name[:28], index, material.name if material else "-", face))
        first = members[0][2]
        print("    same: images %s; %d node(s); render %s; backface_cull %s; tokens %r"
              % (images_of(first) if first is not None else "-",
                 len(key[0]) if len(key) > 1 else 0,
                 getattr(first, "surface_render_method", "?") if first is not None else "-",
                 getattr(first, "use_backface_culling", "?") if first is not None else "-",
                 _cutout_tokens(first) if first is not None else ""))

    # A material no face anywhere points at is a saving that needs no sharing rule at all.
    unused = [material.name for material in bpy.data.materials if faces.get(material, 0) == 0]
    if unused:
        print("UNUSED %d material(s) no mesh face points at: %s"
              % (len(unused), ", ".join(sorted(unused))))
    return saving


def main():
    if not MODEL:
        print("no model given: pass a .pmx after `--`")
        return 2
    import addon_utils
    addon_utils.enable("bl_ext.blender_org.mmd_tools", default_set=True, persistent=False)
    addon_utils.enable("bl_ext.user_default.uma_addon", default_set=True, persistent=False)
    bpy.ops.mmd_tools.import_model(filepath=os.path.abspath(MODEL), scale=0.08, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
    body = max(meshes, key=lambda obj: len(obj.data.polygons))
    if not SHADE:
        census("as imported (no shading run)", meshes)
        return 0
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    # `--no-share` turns the shading run's own sharing pass off, so the duplicates this probe exists to count are still
    # there when the census is taken - see the module docstring for why that is the only useful default now.
    props = getattr(bpy.context.scene, "uma_scene", None)
    if "--no-share" in flags and props is not None and hasattr(props, "share_identical_materials"):
        props.share_identical_materials = False
        print("SHARING off for this run (--no-share)")
    print("SHADING %r" % (bpy.ops.uma.apply_shading_with_outlines(),))
    census("after Shading + Outlines", [obj for obj in bpy.data.objects if obj.type == 'MESH'])
    return 0


if __name__ == "__main__":
    sys.exit(main())
