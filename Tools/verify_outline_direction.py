"""The shell is pushed along the exported outline normal set - and left exactly as it was without one.

    blender --background --factory-startup --python Tools/verify_outline_direction.py -- [<out.txt>]

The game carries a second, artist-adjusted normal set in its `tangent` channel (`docs/OUTLINES.md` has the
measurement and the sources), and a pmx has no tangent channel - so the exporter's job is to carry it out in a spare
UV. This gate guards the Blender half: when a mesh *has* that layer, the shell's displacement must follow it; when it
does not, nothing at all may change.

The mechanism is one link. The shipped group displaces the shell by

    Offset = (Normal * width, gated by `Only Depth Offset`) + (normalize(Position - Camera) * width)

so the authored direction goes into the **first** term's direction input. That makes the check direct: build a mesh
whose exported set points somewhere the mesh's own normals do not, run the add-on's wiring, evaluate the geometry,
and measure where the shell actually moved. The displacement attributable to the change must lie along the exported
set; the control - the same fixture without the layer - must show the library's own behaviour.

Five checks, and the third is the one that protects everything already shipping:

1. **with the set, the shell follows it** - the displacement the change adds is parallel to the exported directions;
2. **a layer that is not a direction set is refused** - the vertex-colour pack that already lives in `UV3` is
   unsigned, and must not be mistaken for a direction set;
3. **without the set, nothing moves** - a mesh with no `UV4` is wired to a byte-for-byte identical group, and the
   library's own `Uma Outlines` is never modified (only a copy is);
4. **the switch hands it back** - turning `Use Exported Outline Normals` off restores the library's displacement
   exactly, which is what makes the whole mechanism reversible inside one file;
5. **a model without the set says so** - the run prints one line naming `UV4` and the export flag that writes it,
   so "this file never had the set" cannot be mistaken for "the switch is off".
"""
import os
import sys

import bpy
import numpy as np
from mathutils import kdtree

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon")
LIBRARY = os.path.join(ADDON, "operators", "shaders", "Umashaders.blend")
GROUP = "Uma Outlines"
#: The fixture's exported set is radial - each vertex points outward from the centre with a +z tilt - so it is unit
#: length, varies in sign across the sheet, and points nowhere near the grid's own +Z normals. A single uniform
#: direction would be simpler but is not a direction *set*: with no negative component anywhere it looks exactly like
#: the colour pack the detection has to refuse.
def exported_direction(position):
    """The triple the fixture writes into UV4 (x, y) and _UV4 (x) - i.e. in the pmx's own axes."""
    x, y = position[0], position[1]
    length = (x * x + y * y + 0.35 * 0.35) ** 0.5 or 1.0
    return (x / length, y / length, 0.35 / length)


def blender_direction(stored):
    """What the add-on must make of a stored triple: MMD -> Blender, (x, y, z) -> (-x, -z, y).

    The importer bakes that conversion into the geometry and leaves UV layers alone, so it is the add-on's job -
    measured on a real round trip at a 7.4 degree median, against 56, 97 and 173 for the alternatives.
    """
    return (-stored[0], -stored[2], stored[1])
SUBDIVISIONS = 6


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return argv[0] if argv and not argv[0].startswith("--") else None


def append(kind, name):
    bpy.ops.wm.append(directory=os.path.join(os.path.abspath(LIBRARY), kind), filename=name)


def load_shading_module():
    try:
        import addon_utils
        addon_utils.enable("bl_ext.user_default.uma_addon")
        import importlib
        return importlib.import_module(
            "bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators.Umashader")
    except Exception as error:                       # noqa: BLE001 - reported as a failed check, not raised
        print("[direction] the add-on's shading module did not import: %s: %s" % (type(error).__name__, error))
        return None


def fixture(shading, with_layer=True, colour_like=False, width=None):
    """A grid with a UV4/_UV4 pair carrying a known direction set, wrapped in a copy of the outline group.

    ``width``, when given, writes the per-corner width the add-on's own `contain_outline` writes - the game's
    `edge weight x COLOR0.x` in the attribute's **green** channel - so a face can be given no width at all and the
    shell's handling of it measured.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    append("NodeTree", GROUP)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=SUBDIVISIONS, y_subdivisions=SUBDIVISIONS)
    obj = bpy.context.object
    obj.name = "direction fixture"
    mesh = obj.data
    # the grid's own normals point +Z; the exported set will point +X, so a shell pushed along it moves sideways
    if with_layer:
        flat = mesh.uv_layers.new(name=shading.OUTLINE_NORMAL_LAYER)
        depth = mesh.uv_layers.new(name=shading.OUTLINE_NORMAL_LAYER_ZW)
        if colour_like:                              # unsigned, not unit - what a colour pack looks like
            values = [(0.8, 0.5) for _ in range(len(flat.data))]
            depths = [(0.9, 0.0) for _ in range(len(depth.data))]
        else:
            values, depths = [], []
            for loop in mesh.loops:                   # same order as the UV layer's per-loop data
                direction = exported_direction(mesh.vertices[loop.vertex_index].co)
                values.append((direction[0], direction[1]))
                depths.append((direction[2], 0.0))
        flat.data.foreach_set("uv", [value for pair in values for value in pair])
        depth.data.foreach_set("uv", [value for pair in depths for value in pair])

    if width is not None:
        attribute = mesh.attributes.new("UMA_OutlineWidth", 'FLOAT_VECTOR', 'CORNER')
        per_corner = []
        for loop in mesh.loops:
            value = width(mesh.vertices[loop.vertex_index].co) if callable(width) else width
            per_corner.extend((0.0, float(value), 0.0))
        attribute.data.foreach_set("vector", per_corner)
        mesh.update()

    bpy.ops.object.camera_add(location=(0.0, -6.0, 0.0), rotation=(1.5708, 0.0, 0.0))
    camera = bpy.context.object
    bpy.context.scene.camera = camera
    copy = bpy.data.node_groups[GROUP].copy()
    copy.name = "%s [gate]" % GROUP
    for item in copy.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Camera":
            item.default_value = camera
    modifier = obj.modifiers.new(GROUP, 'NODES')
    modifier.node_group = copy
    return obj, modifier, copy


def shell_displacement(obj):
    """Where the shell's vertices sit relative to the surface's: the offset the group produced, per vertex."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    positions = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", positions)
    positions = positions.reshape(-1, 3)
    evaluated.to_mesh_clear()
    original = np.empty(len(obj.data.vertices) * 3, dtype=np.float64)
    obj.data.vertices.foreach_get("co", original)
    original = original.reshape(-1, 3)
    count = min(len(positions), len(original))
    return positions[:count] - original[:count]


def parallel_fraction(offsets, positions, normals):
    """How closely the change matches what replacing the normal with the exported set should do.

    The mechanism swaps the *direction* of one term, so the displacement changes by `width * (exported - normal)` for
    each vertex - a vector that no single direction describes. Comparing against that per vertex removes the width,
    which is what makes this an exact test rather than a "something moved" one.
    """
    lengths = np.linalg.norm(offsets, axis=1)
    moving = lengths > 1e-6
    if not moving.any():
        return 0.0, 0.0
    expected = []
    for position, normal in zip(positions, normals):
        exported = np.array(blender_direction(exported_direction(position)))
        change = exported - np.array(normal)
        length = np.linalg.norm(change) or 1.0
        expected.append(change / length)
    expected = np.array(expected)
    unit_offsets = offsets[moving] / lengths[moving][:, None]
    cosines = np.einsum("ij,ij->i", unit_offsets, expected[moving])
    return float(np.mean(cosines)), float(moving.mean())


def shell_vertices(obj):
    """How many evaluated vertices are the shell (they sit away from every surface vertex), and their displacement."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        positions = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
        mesh.vertices.foreach_get("co", positions)
        positions = positions.reshape(-1, 3)
    finally:
        evaluated.to_mesh_clear()
    original = np.empty(len(obj.data.vertices) * 3, dtype=np.float64)
    obj.data.vertices.foreach_get("co", original)
    original = original.reshape(-1, 3)
    tree = kdtree.KDTree(len(original))
    for index, coordinate in enumerate(original):
        tree.insert(coordinate, index)
    tree.balance()
    away = [position for position in positions if tree.find(tuple(position))[2] > 1e-6]
    return len(away), np.array(away) if away else np.zeros((0, 3))


def cosine_to_exported(positions, offsets):
    """How closely the shell's offset follows the exported set itself (not the shipped direction).

    ``positions`` are the base vertices the offsets belong to: the exported set is a *field* of the grid's
    position (`exported_direction`), so the expected direction has to be looked up per vertex, not per offset.
    """
    lengths = np.linalg.norm(offsets, axis=1)
    moving = lengths > 1e-6
    if not moving.any():
        return 0.0, 0.0
    unit = offsets[moving] / lengths[moving][:, None]
    expected = np.array([blender_direction(exported_direction(position)) for position in positions[moving]])
    expected /= np.linalg.norm(expected, axis=1)[:, None]
    return float(np.mean(np.einsum("ij,ij->i", unit, expected))), float(moving.mean())


def coherence(offsets):
    """|mean unit vector|: 1.0 is one translation (a shadow), 0.0 is a set of directions (an outline)."""
    lengths = np.linalg.norm(offsets, axis=1)
    moving = lengths > 1e-6
    if not moving.any():
        return 1.0
    return float(np.linalg.norm((offsets[moving] / lengths[moving][:, None]).mean(axis=0)))


def main():
    out = arguments()
    report = []

    def say(line):
        print(line)
        report.append(line)

    def finish(checks):
        for name, passed, detail in checks:
            say("CHECK %-58s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("\n".join(report) + "\n")
        return 0 if all(passed for _, passed, _ in checks) else 1

    shading = load_shading_module()
    if shading is None:
        return finish([("the add-on's operators import", False, "is it installed as an extension?")])

    # 3 first, because it is the promise that matters: no layer, no change
    obj, modifier, copy = fixture(shading, with_layer=False)
    before = shell_displacement(obj)
    report_line = shading.point_outline_at_normals(copy, obj)
    # The marker to test for is the `Switch` node, because that is what the wiring actually creates. This assertion used
    # to look for `OUTLINE_MARK + " Direction"` - a name no node ever gets - so it could not fail, and a whole class of
    # defect (a copy that already carries the chain) went unwatched. See check 9.
    untouched = report_line is None and copy.nodes.get(shading.OUTLINE_MARK + " Switch") is None
    after = shell_displacement(obj)
    same = before.shape == after.shape and float(np.abs(before - after).max()) < 1e-9
    library = bpy.data.node_groups.get(GROUP)
    library_normal = None
    if library is not None:
        for node in library.nodes:
            if node.type == 'VECT_MATH' and node.operation == 'MULTIPLY':
                if any(link.from_node.type == 'INPUT_NORMAL' for link in node.inputs[0].links):
                    library_normal = node.name
    checks = [("without the exported set, nothing changes",
               untouched and same,
               "wiring did nothing (%s), displacement identical, the library's own group still fed by %r"
               % (report_line or "no report", library_normal))]

    # 2: a colour-shaped layer must be refused
    obj, modifier, copy = fixture(shading, with_layer=True, colour_like=True)
    refused = shading.point_outline_at_normals(copy, obj) is None
    checks.append(("a layer that is not a direction set is refused",
                   refused and copy.nodes.get(shading.OUTLINE_MARK + " Switch") is None,
                   "unsigned, non-unit values rejected" if refused else "it was accepted, which it must not be"))

    # 1: with the set, the shell's offset *is* the exported set. The expectation changed with the mechanism: the
    # offset used to be the library's sum with one term's direction swapped, so the check compared against
    # `width * (exported - normal)`; now the offset is entirely ours - `exported x width x Thickness` - and the
    # straight question is whether the displacement points along the set. Coherence is asserted with it: one
    # translation scores 1.0 whatever direction it points, which is exactly the defect this replaces (measured on
    # the real character: coherence 0.917 along the view ray, cosine to the vertex normal -0.003).
    obj, modifier, copy = fixture(shading, with_layer=True)
    moved_before = shell_displacement(obj)
    line = shading.point_outline_at_normals(copy, obj)
    switched_on = shading.switch_on(modifier, copy, shading.OUTLINE_SWITCH, True)
    moved_after = shell_displacement(obj)
    if moved_before.shape != moved_after.shape:
        checks.append(("with the set, the shell follows it", False, "geometry changed shape"))
    else:
        # the *offset itself*, not the difference from the shipped one: with the switch on the shell sits at
        # `exported x width x Thickness`, so the whole displacement has to point along the set and its length has to be
        # that product. The thickness is read off the group the run produced, so changing the shipped default cannot
        # leave this check red for the wrong reason; the product is still asserted, so dropping a factor is still caught.
        positions = np.array([tuple(vertex.co) for vertex in obj.data.vertices])
        cosine, share = cosine_to_exported(positions, moved_after)
        together = coherence(moved_after)
        thickness = 0.35
        for item in getattr(getattr(copy, "interface", None), "items_tree", []):
            if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.name == "Thickness":
                thickness = float(item.default_value)
                break
        expected = 1.0 * thickness * shading.OUTLINE_OFFSET_SCALE
        longest = float(np.linalg.norm(moved_after, axis=1).max()) if len(moved_after) else 0.0
        checks.append(("with the set, the shell expands along it, not as one translation",
                       line is not None and share > 0.01 and cosine > 0.95 and together < 0.5
                       and abs(longest - expected) < 1e-4,
                       "%.1f%% of vertices move, mean cosine to the exported set %.3f, coherence %.3f "
                       "(1.0 would be a shadow), longest offset %.5f against %.5f (thickness %.2f; %s)"
                       % (100.0 * share, cosine, together, longest, expected, thickness, line or "no report")))
    # 4: the switch hands the shell back to the library's own normals, in the same file
    switched_off = shading.switch_on(modifier, copy, shading.OUTLINE_SWITCH, False)
    switched_back = shell_displacement(obj)
    restored = (switched_back.shape == moved_before.shape
                and float(np.abs(switched_back - moved_before).max()) < 1e-9)
    checks.append(("the switch hands the shell back to the library's normals",
                   switched_on and switched_off and restored,
                   "on: %s, off: %s, displacement back to the baseline: %s"
                   % (switched_on, switched_off, "identical" if restored else "DIFFERS")))

    # 6: the camera must not be in the offset. The shipped group offsets along `Position - Camera.Location`, which
    # is why the viewport and a render disagreed and why the outline was "locked to one camera": measured on 1030,
    # moving the camera 30x further away changed 88.4% of the shell's displacements by more than 10% of their own
    # length. With the exported set in charge, the camera is not read at all.
    before_camera = shell_displacement(obj)
    camera = bpy.context.scene.camera
    position = tuple(camera.location)
    camera.location = (position[0] * 30.0, position[1] * 30.0, position[2] * 30.0)
    bpy.context.view_layer.update()
    after_camera = shell_displacement(obj)
    camera.location = position
    bpy.context.view_layer.update()
    shift = (float(np.abs(before_camera - after_camera).max())
             if before_camera.shape == after_camera.shape else float("inf"))
    checks.append(("the camera is not part of the offset",
                   shift < 1e-9,
                   "camera moved 30x away: the shell's displacement changes by at most %.9f" % shift))

    # 7: faces with no width are not part of the shell. In the game they are hidden by `zTest Equal` on the same
    # mesh; on a real hull they sit on the surface, draw dark and stretch towards their moved neighbours - the
    # "not all the geometry is scaled" report. Measured on 1030: 17.9% of corners carry width 0 and 14.8% of shell
    # vertices did not move. So: half the grid gets width 0, and the shell must lose half its vertices.
    obj, modifier, copy = fixture(shading, with_layer=True,
                                 width=lambda position: 0.0 if position[0] > 0.0 else 1.0)
    full, _ = shell_vertices(obj)
    shading.point_outline_at_normals(copy, obj, "UMA_OutlineWidth")
    shading.switch_on(modifier, copy, shading.OUTLINE_SWITCH, True)
    cut, offset_positions = shell_vertices(obj)
    # the faces kept are exactly those whose every corner has x <= 0, so a survivor is either on that half or on
    # the shared boundary column - nothing may sit past it
    furthest = float(offset_positions[:, 0].max()) if len(offset_positions) else 0.0
    checks.append(("a face with no width is cut out of the shell",
                   full > 0 and 0 < cut < full and furthest < 0.05,
                   "shell vertices %d with no width anywhere, %d with half the grid at width 0, furthest "
                   "survivor at x %.3f" % (full, cut, furthest)))

    # 5: the fallback is not silent. A model exported without the fourth spare UV keeps the plain shell, and that
    # looks entirely plausible - so a run has to be able to say which of the two it got. The user's own question was
    # "will I be able to export a model with the outline normals written", asked after finding no layer and no word
    # about it anywhere. This asserts the wording (it names the layer and the flag that writes it), because a gate
    # cannot capture the print itself.
    missing_line = shading.outline_direction_absence(fixture(shading, with_layer=False)[0])
    present_line = shading.outline_direction_absence(fixture(shading, with_layer=True)[0])
    checks.append(("a model without the set says so, and one with it does not",
                   bool(missing_line) and shading.OUTLINE_NORMAL_LAYER in missing_line
                   and "outline-normals" in missing_line and present_line is None,
                   "without: %r; with: %r" % (missing_line, present_line)))
    # 8: the containment step must leave our direction nodes alone. `contain_outline` runs *after* this wiring and
    # points every attribute-reading node in the group at the width attribute; measured on the real character, that
    # retargeted the direction chain at `UMA_OutlineWidth`, so the shell moved `(+0, +0, +1)` for 5016 of 5433
    # displaced vertices - a direction silently replaced by a width, with the magnitude still right, which is
    # exactly the kind of defect that reads as "the outline looks a bit odd" rather than as a failure.
    obj, modifier, copy = fixture(shading, with_layer=True)
    shading.point_outline_at_normals(copy, obj, "UMA_OutlineWidth")
    before = {node.name: node.inputs["Name"].default_value for node in copy.nodes
              if node.type == 'INPUT_ATTRIBUTE' and node.name.startswith(shading.OUTLINE_MARK)}
    changed = shading.point_outline_group_at(copy, "UMA_OutlineWidth")
    after = {node.name: node.inputs["Name"].default_value for node in copy.nodes
             if node.type == 'INPUT_ATTRIBUTE' and node.name.startswith(shading.OUTLINE_MARK)}
    kept = {shading.OUTLINE_NORMAL_LAYER, shading.OUTLINE_NORMAL_LAYER_ZW} <= set(after.values())
    checks.append(("the containment step leaves the direction nodes alone",
                   bool(before) and before == after and kept,
                   "%d direction attribute node(s) kept %s; %d retarget(s) this time"
                   % (len(before), sorted(set(after.values())), changed)))

    # 9: the upgrade path. A file shaded by 2.37.0 carries the direction chain but *not* the offset replacement (that
    # is 2.38.0's), and that is the file this release was written for. The guard that was supposed to notice it looked
    # for a node name the wiring never creates, so it never fired; the repoint search below it then found the shipped
    # normal already fed by our switch, printed "no normal term to repoint" and returned *before*
    # `replace_outline_offset` - so the upgrade silently kept the view-ray hull and blamed the model. Simulate that
    # file by building a wired copy and deleting the offset half, then wire again: the offset must be installed.
    obj, modifier, copy = fixture(shading, with_layer=True)
    # the library's own link into `Set Position.Offset`, which is what a 2.37 file still has
    shipped_target = None
    shipped_source = None
    for link in copy.links:
        if link.to_node.type == 'SET_POSITION' and link.to_socket.name == "Offset":
            shipped_target, shipped_source = link.to_socket, link.from_socket
            break
    shading.point_outline_at_normals(copy, obj, "UMA_OutlineWidth")
    offset_named = [node for node in list(copy.nodes)
                    if node.name.startswith(shading.OUTLINE_MARK)
                    and any(word in node.name for word in ("Offset", "Thickness", "Width", "Drop", "No Width"))]
    for node in offset_named:
        copy.nodes.remove(node)
    # put the shipped link back: deleting our chain otherwise leaves `Offset` fed by nothing at all, which is not the
    # state a 2.37 file is in and would make this check test the wrong thing
    if shipped_target is not None and shipped_source is not None:
        copy.links.new(shipped_source, shipped_target)
    strip_check = copy.nodes.get(shading.OUTLINE_MARK + " Offset Switch") is None
    upgrade_report = shading.point_outline_at_normals(copy, obj, "UMA_OutlineWidth")
    reinstalled = copy.nodes.get(shading.OUTLINE_MARK + " Offset Switch") is not None
    checks.append(("a copy with the direction but not the offset gets the offset on a re-run",
                   strip_check and upgrade_report is not None and reinstalled,
                   "stripped %d offset node(s) and restored the shipped link; the second run reported %r and %s the "
                   "offset switch"
                   % (len(offset_named), upgrade_report,
                      "installed" if reinstalled else "did NOT install")))

    # 10: containment off must not wire the width to an attribute nobody writes. `contain_outline` is what writes
    # `UMA_OutlineWidth`, and it only runs when the scene's containment switch is on; with it off the offset used to
    # read (0,0,0) - zero displacement *and* every face deleted by the drop gate, i.e. no shell at all, silently. The
    # fix asks for the neutral width instead, which is what an empty width attribute now means.
    obj, modifier, copy = fixture(shading, with_layer=True)
    shading.point_outline_at_normals(copy, obj, "")
    width_nodes = [node for node in copy.nodes
                   if node.name.startswith(shading.OUTLINE_MARK) and "Width" in node.name and "Separate" not in node.name]
    neutral = any(node.type == 'VALUE' for node in width_nodes) and not any(node.type == 'INPUT_ATTRIBUTE'
                                                                          for node in width_nodes)
    checks.append(("with the width attribute unavailable, the offset gets a neutral width",
                   bool(width_nodes) and neutral,
                   "width node type(s) %s" % sorted({node.type for node in width_nodes})))

    # 11: containment must never edit the library's own group. `bind_cutout` makes a private copy when it succeeds, but
    # it returns early when there is nothing to cut (no base map, no Flip Faces), and then `contain_outline` runs with
    # the modifier still pointing at the shared `Uma Outlines` - whose `point_outline_group_at` rewrites attribute nodes
    # *in place*. Measured on a two-character fixture: one character's containment step changed the width source for
    # both, while docs/OUTLINES.md promises the step "only ever acts on a copy".
    manifest_module = getattr(shading, "ShaderManifest", None)
    manifest = None
    if manifest_module is not None:
        try:
            manifest, _ = manifest_module.load("umashader-0.2.6")
        except Exception:                                     # noqa: BLE001 - reported as a failed check
            manifest = None
    if manifest is None or not hasattr(shading, "contain_outline"):
        checks.append(("the containment step never edits the library's own group", False,
                       "no manifest / contain_outline to test with"))
    else:
        class _Stub:
            def report(self, *_args, **_kwargs):
                pass

        obj, modifier, _copy = fixture(shading, with_layer=True)
        # fetched *after* the fixture: `fixture` resets the file, which removes any group reference taken before it
        library = bpy.data.node_groups.get(GROUP)
        if library is None:
            checks.append(("the containment step never edits the library's own group", False,
                           "the library group %r is not in the file the fixture built" % GROUP))
            return finish(checks)
        modifier.node_group = library
        before = {node.name: node.inputs["Name"].default_value
                  for node in library.nodes if node.type == 'INPUT_ATTRIBUTE'}
        try:
            shading.contain_outline(_Stub(), modifier, obj,
                                    manifest_module.blend_path(manifest["blend"]), manifest, {})
        except Exception as error:                            # noqa: BLE001 - reported, not raised
            say("CONTAINMENT raised: %s: %s" % (type(error).__name__, error))
        after = {node.name: node.inputs["Name"].default_value
                 for node in library.nodes if node.type == 'INPUT_ATTRIBUTE'}
        now_points_at = modifier.node_group.name if modifier.node_group else None
        private = now_points_at is not None and now_points_at != library.name
        checks.append(("the containment step never edits the library's own group",
                       before == after and private,
                       "library attribute nodes %s -> %s; the modifier now points at %r"
                       % (sorted(set(before.values())), sorted(set(after.values())), now_points_at)))

    return finish(checks)


if __name__ == "__main__":
    sys.exit(main())






