# The body was drawn twice, in every export

One Unity submesh of one renderer reached a PMX as **two material records with the same name and the same triangles**.
Measured, not inferred; this page is what a future session needs so it is not rediscovered, and so nobody "fixes" it
without knowing what it costs. **Trimmed in 3.7** behind `Config.PmxDropDuplicateSubmeshes`: the measurement is below,
what the trim does is [at the end](#what-37-does-about-it).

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

## Why it is not a render pass - measured in the viewer itself

`UMA_BODY_PROBE=1`, `AgemaViewer.exe export model --char 1001 --costume 00` (a built player, no Unity needed), on
`Chara_1001_00`:

```
[body-probe] renderer 'M_Body' on 'Chara_1001_00' materials=1 subMeshes=2
[body-probe]   [0] 'mtl_bdy1001_00' mainTex=tex_bdy1001_00_diff zekkenNumber=<none> maskColour=<none>
[body-probe]   submesh 0: 31791 index/indices -> 'mtl_bdy1001_00' centre=(0.00,0.69,-0.04) size=(1.29,1.38,0.45)
[body-probe]   submesh 1: 31791 index/indices -> BORROWED          centre=(0.00,0.69,-0.04) size=(1.29,1.38,0.45)
[body-probe]   borrowed submesh 1 is covered by submesh 0 (31791 indices) - dropping it loses no geometry
```

**One renderer, one material, two submeshes with equal index counts and equal bounds.** The two PMX materials exist
only because the exporter writes one part per submesh and both parts resolve to that one material, so both take its
name and its record. This is the question a PMX cannot answer on its own - whether the two slots hold one `Material`
instance or two differing in state the file does not carry - and the answer is the first: there is one instance and
there is no state to lose. `generic=False`, so it is not the borrowed-material race-bib path either.

Set against the render measurements above, the picture is: the second submesh adds no coverage (0 of 262,144 pixels
between keeping either copy), no material state, and no information - it is 38% of the triangles drawn twice. The one
thing that changes when it goes is the *Blender* picture, and the cause is the importer's own `BLENDED` promotion of the
second copy - confirmed by reading the imported materials, and measured at 0.17% of the frame in
[the section below](#the-picture-measured-rather-than-assumed).

## What a trim looks like

Skip a submesh whose index range is **element-wise equal to an earlier submesh of the same renderer**, keeping the
first occurrence. The rule must compare *index ranges*, not names or positions (the face pair and the four tear copies
defeat both), and minis carry the same duplicate under `mtl_mbdy*`, so whatever is done has to cover the chibi route.

## What 3.7 does about it

`ModelExporter.PlanSubmeshes` is the one predicate: for a mesh and its renderer's material slots it returns the
submeshes to write, each one's index slice, and where each starts in the written index list. A submesh is left out when
its **resolved material slot** and its **index slice** both repeat an earlier kept submesh of the same renderer - the
four conditions above, with conditions 1-2 answered at the source instead of in the file, because the exporter writes
the material record from that slot. `ModelExporter.SameIndices` is the comparison, and `UMA_BODY_PROBE=1` asks it too.

Three places have to agree, and they call the same function:

| site | what it does now |
|---|---|
| the two vertex/triangle paths (`WriteSubmeshIndices`) | appends only the kept submeshes' slices, in mesh order, rebased onto the renderer's vertex block |
| the part loop | one part per **kept** submesh, `TriangleIndexNum` its own slice length, `BaseShift` the compacted offset |
| `baseShift` | advances by the indices actually written, not by `mesh.triangles.Length` |

`PMXWriter` writes a part's index **count** and nothing else - parts tile the index buffer in order, and `BaseShift` is
read only by `FbxExporter` - so leaving a submesh out of the part list without leaving its triangles out would shift
every later part onto the wrong triangles. `ReadPartMaterials` therefore cross-checks its total against
`model.TriangleIndexes.Length` and logs an error if the two passes ever disagree. A mesh whose submeshes do not tile its
index buffer is called out by warning rather than trimmed, because the trim rests on that.

Measured on fresh exports of the same two characters, before and after (Unity 2022.3.62f1, the viewer's own exporter):

| | materials | index/indices | vertices | bones | morphs | bytes |
|---|---|---|---|---|---|---|
| 1001/00 before | 27 | 82,074 | 14,492 | 437 | 205 | 6,034,267 |
| 1001/00 after | **26** | **50,283** (-38.7%) | 14,492 | 437 | 205 | 5,968,699 |
| 1038/26 before | 33 | 91,845 | 15,623 | 436 | 205 | 6,896,666 |
| 1038/26 after | **30** | **57,159** (-37.8%) | 15,623 | 436 | 205 | 6,821,682 |

Vertices, bones and morphs are untouched: the vertices were already stored once, and only the index buffer, the
triangle count and the draw work doubled. 1038 loses three pairs - the body and both `_Alpha*` sheets, which is the
blended case the earlier sections worried about; 1001 loses one. The log names each one:

```
[Export] 'M_Body' submesh 1 repeats submesh 0 index for index over 29892 index/indices - the surface is written once
[Export] 'M_Body_Alpha0' submesh 1 repeats submesh 0 index for index over 2301 index/indices - the surface is written once
[Export] 'M_Body_Alpha1' submesh 1 repeats submesh 0 index for index over 2493 index/indices - the surface is written once
[Export] 3 duplicate submesh(es) left out: 34686 of 91845 index/indices (37.8%) were a surface the mesh carries twice
```

**Off is the old file, byte for byte.** `Tools/headless_export.ps1 -NoDropDuplicates` on 1001 costume 00 wrote
`41C5FAFB0138767703620A4761ECE0143615B9CBFDDA243A2C84D395DC71A099`, the same SHA256 as the pre-trim baseline. The
switch has three homes, all writing the same `Config.json` field: the exporter menu `Tools ▸ Uma PMX Export ▸ Drop
duplicate submeshes`, `--drop-duplicate-submeshes` / `--no-drop-duplicate-submeshes` (and `-DropDuplicates` /
`-NoDropDuplicates` through the ps1 wrapper), and the field itself.

### The picture, measured rather than assumed

The earlier note on this page speculated that the change a user sees comes from `mmd_tools` giving the second copy a
different render method. It does, and the import says so: on 1001/00 slot 0 arrives `DITHERED`/`HASHED` and slot 1 -
the duplicate - **`BLENDED`/`BLEND`**, both 10,597 polygons. Same on 1038/26, on the body and on `_Alpha0`.

So the question became: after taking that out, does anything change? `Tools/probe_duplicate_body_render.py` renders
each file twice - as imported, and with every repeated material's render method set to its earlier copy's - and
`Tools/compare_duplicate_body_render.py` subtracts them. 512x512, one ortho camera and one sun, Blender 5.2 LTS, EEVEE
Next, 16 samples, model imported raw (no shading applied):

| file | before vs after, as imported | before vs before-equalised | before-equalised vs after |
|---|---|---|---|
| 1001 costume 00 | **446 px (0.17%)**, max delta 0.1725 | 446 px (0.17%) | **0 px**, max delta 0.0118 |
| 1038 costume 26 | **200 px (0.08%)**, max delta 0.1176 | 200 px (0.08%) | **0 px**, max delta 0.0078 |

The third column is the one that decides: once the importer's own promotion is equalised, dropping the duplicate is
**pixel-identical** above the 5% bar, and agrees to within 1.2% of the range everywhere. The change a user sees is
confined to pixels where the surface is actually translucent - an opaque surface drawn twice writes the same values
twice, so it is invisible, which is why the whole difference is 0.17% rather than a share of the body.

**This supersedes the 9.46% / 8.87% figures** in the section above, which came from throwaway probes with no recorded
camera, sample count or Blender version and cannot be reproduced. The two readings are not contradictory in kind - both
say the geometry is free and the blend method is the suspect - but the size of the effect does not survive a recorded
setup, and the reproducible number is the one to quote. A deeper A/B would use a framing where the body fills the frame;
this one is full-body at orthographic 1.55 to match `Tools/render_shell_compare.py`.

### Re-running it

```
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Out <dir>/before/1001_00.pmx     # on the pre-trim build
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Out <dir>/after/1001_00.pmx      # after it
python Tools/verify_body_duplication.py <dir>/after/1001_00.pmx                     # the gate: must be green
blender --background --factory-startup --python Tools/probe_duplicate_body_render.py -- \
    <dir>/before/1001_00.pmx <dir>/render_before --equalise
blender --background --factory-startup --python Tools/probe_duplicate_body_render.py -- \
    <dir>/after/1001_00.pmx <dir>/render_after --equalise
python Tools/compare_duplicate_body_render.py --before <dir>/render_before --after <dir>/render_after
```

`UMA_BODY_PROBE=1` reports the mesh side - a per-submesh slice hash and the pairs that match - so the question can be
asked of the asset before any file is written:

```
[body-probe]   submesh 0: 31791 indices, slice hash f11d3da812704f64
[body-probe]   submesh 1: 31791 indices, slice hash f11d3da812704f64
[body-probe]   submesh 1 repeats submesh 0 index for index (31791 indices) - one surface, so the export writes it once
```

That is also how the face pair and the tear copies are visibly *not* the same surface: `M_Face`'s two submeshes hash
`5f619c16e7eb0ba9` and `c1fcfa2a4be6002d`, and `M_Tear_L` / `M_Tear_R` hash `df94b48cbeeb6719` and `a1c2f44d49c3d079`.

## Which numbers are reproducible

The sections describing the *defect* - what it is, where it comes from, why nobody noticed, and the four conditions -
were measured with throwaway scripts in `%TEMP%` (`probe_dupe_body.py`, `probe_waste_table.py`, `probe_dupe_blender.py`,
`probe_dupe_render3.py`, `probe_analyse2.py`) and those are not in the tree. What a future session can re-run today:

| question | instrument |
|---|---|
| does a file write a surface twice? | `python Tools/verify_body_duplication.py <file.pmx>` (four conditions, exit 1 on a duplicate) |
| does the mesh carry it twice, before any file exists? | `UMA_BODY_PROBE=1` in any export run - slice hashes and the matching pairs |
| what does dropping it do to the picture? | `Tools/probe_duplicate_body_render.py` + `Tools/compare_duplicate_body_render.py` |
| is the trim on? | the export log's `duplicate submesh(es) left out` line, or `Tools ▸ Uma PMX Export ▸ Drop duplicate submeshes` |

The 38.0% / 38.4% fixture sweep across 19 full-size and 10 chibi models is the one figure with no instrument: it needs a
fleet export (`Tools/export_fleet.ps1`) piped through `verify_body_duplication.py`, which has not been run since the
trim.
