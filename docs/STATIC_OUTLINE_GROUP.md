# The outline mechanisms, moved into the library (investigation)

The add-on wires the shell's cutout and the exported outline normal set by **injecting 25 nodes into a per-character
copy** of `Uma Outlines`: the library's group is 67 nodes, a shaded character's copy is 92. That is what makes the
group impossible to hand to anyone who does not run the add-on, and it is why the copy exists at all.

`Tools/build_static_outline_group.py` rebuilds the same mechanism **inside the library**, behind four interface
switches, and splits it into sub-groups. The graph is measured equal to the injected one; what is **not** done is
switching the add-on over - see *What is left*.

## What the library group carries now

| tree | nodes | what it is |
|---|---|---|
| `Uma Outlines` | 69 | the shipped shell plus two sub-group instances (was 67) |
| `Uma Outline \| Cutout` | 7 | `uma_shell_slot` → delete the faces on a blended material, then set the shell's material index per face |
| `Uma Outline \| Exported Offset` | 8 | drop the zero-width faces, then hand `Set Position` its offset |
| `Uma Outline \| Direction` (nested) | 11 | `UV4`/`_UV4` → a unit direction in Blender's axes, or the mesh's own normal |
| `Uma Outline \| Width` (nested) | 8 | `UMA_OutlineWidth`.y × `Thickness` × 0.03, and the zero-width test |

Four new interface sockets, all **off by default** so a file shaded with nothing configured draws the shipped look:
`Cut Shell At Material Cutouts`, `No Shell On Transparent Materials`, `Use Exported Outline Normals`,
`Use Exported Width`.

Everything that varies per model is now data rather than nodes: the three mesh attributes (`uma_cutout`,
`uma_shell_slot`, `UMA_OutlineWidth`), the shell material and its per-mask copies in the object's slot list, and the
modifier's own values. That is also why the per-character copy can go: two characters in one scene can share the group,
because every difference between them is a value on their own modifier.

## Measured equal

`Tools/verify_static_outline_group.py` compares every evaluated vertex position and every polygon's material index
against a file the add-on shaded the old way. Each configuration gets its own Blender, because a geometry-nodes
result is *not* re-evaluated when a socket value changes later in the same background session (measured: moving a base
vertex by 0.5 leaves the evaluated mesh identical until a structural change).

```
PASS  on_mesh        static.json  6827 vertices, worst position delta 0.0000000, 0 of 15720 faces on another material
PASS  on_mesh_face   static.json   434 vertices, worst position delta 0.0000000, 0 of  709 faces on another material
PASS  on_mesh        control.json 7531 vertices against 6827
PASS  on_mesh_face   control.json 1303 vertices against 434
```

The `control.json` rows are the failsafe: with `Use Exported Outline Normals` off the shell must *differ* (7,531
against 6,827 vertices), so a comparison that cannot come out unequal cannot pass by accident.

**Both ends of the export range, measured the same way** (`--shade`, the add-on shading the model against the static
library, compared with the same model shaded the injected way):

| model | export | shell (injected) | injected vs static |
|---|---|---|---|
| Curren Chan 1038/26, fresh | `extraUV=4`, metadata `2`, 33 materials with tokens | 6,827 + 434 vertices | worst delta **0.0000000**, 0 of 15,720 + 709 faces on another material |
| Tachyon `agnes_tachyon_tach_nology`, **UmaViewer 2.1.33** | `extraUV=3`, no metadata line, 6 UV layers, no `UV4` | 7,052 + 1,176 vertices | worst delta **0.0000000**, 0 of 17,187 + 1,956 faces on another material |

So an old export keeps exactly the shell it had: the cut still finds its masks from the older `cutoff_type=` /
`triple=` tokens it does carry, the exported-set half stays off because there is no `UV4` to read, and the width comes
from the edge weights the old exporter also wrote. Nothing about the static group depends on the metadata work.

The build is idempotent - a second run produces the same graph signature (`583d9d7036f03dd5`) - and the layout is
tidy: 0 overlaps and 0 links running backwards on all five trees.

## What is left before the add-on switches over

1. **The shell material's slot index on the face piece.** In the end-to-end run (the add-on shading a model against
   the static library) the face piece's shell came out 0.0024 off and every one of its 709 faces on another material,
   while the body differed only in how many faces survived the drop gate. `Set Material Index` reads
   `uma_shell_slot`, whose values are slot **indices per object**, and the injected path additionally called
   `shell_slot()` per mesh; the static path assumes the two objects' slot lists agree. That needs the per-object slot
   bookkeeping finished before this can ship.
2. **When the switches are decided.** `set_static_switches` runs inside `apply_cutout`, before `contain_outline` writes
   the width attribute, so asking the mesh's attribute list answered False and the shell lost its widths (measured:
   8,536 vertices instead of 6,827). Asking the *model* instead (`exported_outline_width`) fixed that case but not
   the face piece's material.
3. **The gates that speak the injected wiring.** `verify_outline_direction.py` (11 checks) and
   `verify_outline_cutout.py` (10) drive `point_outline_at_normals` / `point_shell_at_attribute` directly and assert
   their report strings. They still pass - the injectors are untouched - but they no longer describe what a Shading
   run does, so each needs the static route added, and a red run against the injected-only library to prove it can
   fail.

Until those are done the library on disk is **unchanged** (`Uma Outlines`, 67 nodes, 13 sockets): the tools build the
static variant when asked, and nothing shipped depends on it.

## Reproducing

```powershell
# build (and optionally lay out) the static variant in the library
blender --background --factory-startup --python Tools/build_static_outline_group.py -- --write --arrange
blender --background --factory-startup --python Tools/build_static_outline_group.py -- --selftest

# A/B it against a file the add-on shaded the injected way
blender -b --factory-startup --python Tools/verify_static_outline_group.py -- `
    --emit baseline.json --blueprint <shaded.blend>
blender -b --factory-startup --python Tools/verify_static_outline_group.py -- `
    --emit static.json  --blueprint <shaded.blend> --static
blender -b --factory-startup --python Tools/verify_static_outline_group.py -- `
    --emit control.json --blueprint <shaded.blend> --static --normals-off
python Tools/verify_static_outline_group.py --compare baseline.json static.json control.json
```
