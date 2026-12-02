# The body is drawn twice, in every export

One Unity submesh of one renderer reaches a PMX as **two material records with the same name and the same triangles**.
Measured, not inferred; this page is what a future session needs so it is not rediscovered, and so nobody "fixes" it
without knowing what it costs.

## What it is

On `1001_Special Week.pmx` (`pmx_inspect summary`: 8 materials, 26,648 triangles, 13,968 vertices):

| | material 0 | material 1 |
|---|---|---|
| name (in the file) | `mtl_bdy1001_00` | `mtl_bdy1001_00` — the same string, not a `.001` |
| indices / triangles | 31,791 / **10,597** | 31,791 / **10,597** |
| index range | `[0, 31791)` | `[31791, 63582)` |
| position hash (sorted, rounded) | `364b758ac8b6da2e` | `364b758ac8b6da2e` |
| index array | — | **element-wise equal** to material 0's |

Every material field is equal too: diffuse, specular and its coefficient, ambient, the flags byte (`0x0e` on both -
ground shadow, self-shadow map, self-shadow; the both-faces bit is clear), edge colour and size, texture, sphere and
toon, and the shader comment (`uma1 toon_step=0.4 …`, identical even in a 27-material export).

**It is 38% of the triangles, and it is not doubled geometry.** The vertices are stored once - 9,554 of the model's
13,968 - and read twice; what doubles is the index buffer (62.1 KiB here), the triangle count and the draw work.

Across 19 full-size fixtures **193,054 of 508,326 triangles are duplicated (38.0%)**; across 10 chibi fixtures
**89,072 of 232,224 (38.4%)**, under `mtl_mbdy*`. It is present in the original upstream viewer's exports as well
(`1001_nostream.pmx`, 38.7%), so it is not a regression of this repository's work.

## Where it comes from

The exporter is faithful, which is why this is not an export bug: `ModelExporter.cs` writes **one PMX material per
Unity submesh** (`:1625`), names it from `renderer.sharedMaterials[i]` (`:1635`), takes the part's range from
`GetSubMesh(i)` (`:1734-1735`) and writes `mesh.triangles` verbatim (`:1880`). Nothing in either path duplicates a
triangle. The asset holds more submeshes than materials, and the project's own probe has recorded that shape for a
generic outfit: `[body-probe] renderer 'M_Body' … materials=3 subMeshes=4` (`Logs/headless_export_20261115_151959.log`).

`docs/RACE_COSTUMES.md` states the rule this must not break: **the exporter writes exactly what Unity draws.**

## Why nobody noticed, and why it is invisible in the add-on

1. The viewer's material list keys on the material *reference* (`UmaContainerCharacter.cs:238`), so one instance sitting
   in two slots is listed **once**.
2. After a Shading run, the add-on's material sharing points both slots at one material, so `separate by materials`
   collapses them into a single object. The duplicate only shows on a **raw import**.

## What dropping a copy costs - measured

Four EEVEE renders, 512x512 = 262,144 pixels, one camera and sun:

| comparison | pixels differing | max abs delta |
|---|---|---|
| as imported vs copy 1 deleted | **24,800 (9.46%)** | 0.5176 |
| as imported vs render method equalised | 5,442 (2.08%) | 0.0941 |
| same render method, one copy vs the other | 23,263 (8.87%) | 0.5176 |
| **keep copy 0 vs keep copy 1** | **0** | 0.000000 |

Silhouette: 260,146 px to 260,118 px - **28 pixels lost, 0 gained**, all anti-aliasing on the two coincident edges.
So the two copies are interchangeable to the last bit and the duplicate contributes no coverage; but *drawing the same
surface twice* changes the body's shading across 9.46% of the frame, and 8.87% of that survives after equalising the
render method. **"Identical, therefore dropping is free" is false as stated** - it is free in geometry and costs a
look change.

## The rule that identifies a droppable copy

All four, and the fourth is the safe direction:

1. the material name strings are **equal verbatim** (there is no `.NNN` in the file - that is Blender's rename);
2. every material field is equal, including the flags byte and the comment;
3. the index slice is **element-wise identical** to the earlier material's - the same vertex indices in the same order;
4. drop only the **later** (higher index) occurrence.

Name alone is not enough, measured: `mtl_chr1001_00_face` also appears twice with identical records but draws **120 vs
5,562 indices with disjoint vertex sets** - dropping one deletes part of the face. Positions alone are not enough
either: `mtl_chr_tear000` appears four times with identical rounded positions and different index arrays, and those
copies feed the deploy morphs.

## Open, and the reason this is documented rather than fixed

Whether the renderer's two slots hold **one** `Material` instance or **two** that differ only in state a PMX cannot
carry (render queue, `_CutoffType`, keyword variant, mask bindings). If they differ there, the game draws the two
slots differently and dropping the copy changes the game-side look. `UMA_BODY_PROBE=1`
(`Assets/Scripts/Cli/UmaHeadlessExport.cs:1220-1328`) prints per-submesh bounds and material state; the logs on disk
show the submesh count for a generic outfit and were truncated after material `[0]`, so the measurement has not been
made on 1001's own costume.

Until it is: **do not change the exporter.** If the triangle count matters for a Blender workflow, dedupe there with
the four-condition rule - reversible, and it leaves what MMD users receive untouched.

## If this needs re-measuring

The probes that produced every number above were throwaway scripts in `%TEMP%` (`probe_dupe_body.py`,
`probe_waste_table.py`, `probe_dupe_blender.py`, `probe_dupe_render3.py`, `probe_analyse2.py`). They are not in the
tree, so the numbers stand as measured rather than as reproducible. Landing them under `Tools/` - as
`probe_body_submeshes.py` reading the PMX and `verify_body_duplication.py` comparing the pair per file - is what would
make this a gate instead of a record.
