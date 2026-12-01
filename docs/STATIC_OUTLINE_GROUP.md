# The outline mechanisms, moved into the library

**Landed.** `Uma Outlines` in `Umashaders.blend` now builds both mechanisms itself, and a Shading run no longer injects
nodes: measured end to end against the injected wiring on two models from different ends of the export range, the
evaluated shell is identical - vertex positions *and* the material every face wears.

The add-on wires the same arithmetic by **injecting 25 nodes into a per-character copy** of `Uma Outlines`: the
library's group was 67 nodes, a shaded character's copy 92. That is what made the group impossible to hand to anyone
who does not run the add-on - and why the copy, whose only job was to hold the injected nodes, existed at all.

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

### Where the group lives, and the flag that makes it openable

Both manifests name it: `outline.group` = `Uma Outline v2`, `outline.blend` = **`Umashaders.blend`** in
`operators/shaders/` - *not* `Umashaders-0.2.6.blend`, which carries only the old `Uma Outlines`, even for the shader
whose shading comes from that file.

A geometry-nodes group carries `is_modifier` - *"the node group is used as a geometry modifier"* - and **the Geometry
Nodes editor's group picker offers only the groups that carry it**. `bpy.data.node_groups.new()` leaves it `False`, so
the v2 family shipped unmarked: the add-on could assign the group to a modifier (it sets `node_group` directly, which
does not care) and the shell drew, while the one place a user would open it to change the line had no entry for it -
reported as "I can only see the original Uma Outlines". `Uma Outlines` was built in the UI and is marked, so v1 was
openable and v2 was not.

`Tools/fix_outline_modifier_flag.py` marks the group a manifest names (idempotent, `--write`), and both builders now
set it - `new_group(..., modifier=True)` for the group that *is* the shell, unmarked for the sub-groups, which is how
`Uma Outlines`' own sub-groups are. `Tools/verify_shader_library.py` checks it every run, and its `--selftest` flips
the flag off to prove the check can fail.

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

## Rendered equal: the two shells draw the same picture

The A/B above compares geometry and the material each face wears, which is everything a mesh diff can see
and nothing about the shading path. So the same question was asked of pictures: shade `1038_26.pmx` twice,
render the shells from the same three stated cameras, subtract. The only difference between the two runs is
one string - the add-on manifest's `outline.group` naming `Uma Outline v2`, then the 65-node `Uma Outlines`
- and one Blender process per configuration, because a geometry-nodes result is not re-evaluated when the
graph changes later in the same background session.

Which group each run actually wore is read back off the modifier rather than assumed: `Uma Outline v2
[cutout]` in the first, `Uma Outlines.001` in the second (the library's own group already occupied the
plain name, so the appended copy took the suffix).

| framing | pixels above 1/255 | of | worst channel delta |
|---|---|---|---|
| full body, 1.9 heights | **0** | 1,048,576 | 0.00000 |
| head, 0.55 heights | **0** | 1,048,576 | 0.00000 |
| the lace veil, framed from its own bones | **0** | 1,048,576 | 0.00000 |

Alpha included, over the whole frame. An equality on its own proves nothing - two pictures with no shell in
either are also identical - so each was also subtracted from a control rendered with the shell muted
(`--no-outline`): **24,365** pixels differ at a worst delta of **0.88627**, and both groups differ from that
control by exactly the same 24,365 pixels. The shell is in both pictures, and it occupies the same pixels
in each.

`Tools/render_outline_group_ab.py` renders a configuration, `Tools/diff_outline_renders.py` subtracts two of
them and takes the control; the raw log of all three runs is
[`evidence/outline_v2_render_ab.txt`](evidence/outline_v2_render_ab.txt).

Both manifests name v2 - `umashader-0.2.6.json` and `spork-1.0.json` - and that pair is worth asking about
twice, because one manifest can be switched while the other is forgotten and nothing in a shaded file says
which shader library was chosen. Measured with **Spork**: 0 differing pixels between the old group and v2 at
the same three framings, against a control that differs by **21,282**. The Spork manifest named
`Uma Outlines` for a while after Looper had switched, so a scene set to Spork wore the 65-node group and the
modifier's own name was the only thing that said so.

**What it does not cover.** One model, at the socket values the library ships - a difference that only
appears with `Use Exported Width` or `No Shell On Transparent Materials` moved is outside this, and so is a
model whose `UV4` set differs from this export's. It also says nothing about the two groups' node counts or
editability, which is the other half of why v2 exists.

## What it took to switch the add-on over

Three things, each found by the end-to-end comparison rather than by reading the code:

1. **The retarget walked into the sub-groups.** `contain_outline` calls `point_outline_group_at`, which repoints every
   input-attribute node it finds - recursing into nested groups up to four deep - except the ones named `UMA_Cutout*` /
   `UMA_OutlineNormals*`. The new sub-groups' readers were named `Shell Slots`, `Exported XY`, `Exported Z` and
   `Exported Width`, so all four were retargeted to the width attribute: the slot attribute read 0 on every face (the
   shell came out wearing slot 0's material, 17,381 of 17,381 faces), and the direction became the width again - the
   same defect `point_outline_group_at`'s own docstring is about. The readers now carry the marks. **A new attribute
   reader in this group has to be named `UMA_Cutout…` or `UMA_OutlineNormals…`** or the containment step will silently
   repoint it.
2. **The copy stays.** Because that retarget edits whatever group it is handed, pointing the modifier at the library's
   own group would change what every other character in the scene draws - a defect this repository already had once.
   The static path therefore still copies per character (`Uma Outlines [cutout]`, now identical to the library's group
   rather than 25 nodes bigger).
3. **The shell material comes from the modifier.** With the mechanisms in the group, `Set Material` is fed by the
   modifier's `Outline Material` value - the per-character copy of the shell material. The injected path could read the
   *node's* default because its copy baked the material in; the static path read the library's own
   `Uma Outline Material` and pointed every face at a slot wearing a material the shell is not drawn with.
   `apply_cutout` now reads the modifier value (`modifier_input_value`).

And the switches are decided from what the model carries: `Cut` and `No Shell` from the slots this run found, `Use
Exported Outline Normals` from `outline_direction_absence`, `Use Exported Width` from `exported_outline_width` - asked
of the *model*, because `contain_outline` writes the attribute after `apply_cutout` runs, so reading the mesh's
attribute list answered "no width" and the shell came out 1,067 vertices too big.

### What the end-to-end comparison says now

`--shade` on both models, against the same models shaded with the injected library (`git show HEAD:` of the library,
swapped in for the run):

```
PASS  on_mesh              6827 vertices, worst position delta 0.0000000, 0 of 15720 faces on another material
PASS  on_mesh_face          434 vertices, worst position delta 0.0000000, 0 of   709 faces
PASS  agnes…_mesh          7052 vertices, worst position delta 0.0000000, 0 of 17187 faces
PASS  agnes…_mesh_face     1176 vertices, worst position delta 0.0000000, 0 of  1956 faces
```

Materials are compared **by name**, not by slot index: the two runs append the same materials in a different order, and
an index comparison reported every face as changed while the picture was identical.

## What is left

1. **The gates that speak the injected wiring.** `verify_outline_direction.py` (11 checks) and
   `verify_outline_cutout.py` (10) drive `point_outline_at_normals` / `point_shell_at_attribute` directly and assert
   their report strings. The injectors still exist and still work, so those gates still pass - but they no longer
   describe what a Shading run does. Each needs the static route added, and a red run against the injected-only
   library to prove it can fail.
2. **The shipped archive.** `uma_addon-2.40.0.zip` was built from the previous library, so it no longer matches the
   tree: rebuild before handing it out.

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
