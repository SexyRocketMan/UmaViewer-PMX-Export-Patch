# Testing the add-on against a matrix of exports

The add-on's behaviour depends on what the exporter wrote, not only on the model: the morph naming scheme, whether
the extra facial morphs are in the file, whether the wet/dirt maps are beside it, and whether the outline normal set is
in the fourth spare UV. A build that only ever sees one combination cannot tell a defect from a file that simply lacks
a feature.

Two tools, run headless:

* **`Tools/export_fleet.ps1`** writes one character with each combination (`-Char`, one folder per model).
* **`Tools/verify_export_matrix.py`** shades a folder or a list of exports, each in a fresh scene, and reports what
  came out.

```powershell
# 1. make the matrix (about 20 s per model, one Unity at a time)
./Tools/export_fleet.ps1 -Char 1001 -Out C:\Users\you\Desktop\uma_fleet

# 2. shade it, per shader
blender -b --factory-startup --python Tools\verify_export_matrix.py -- C:\tmp\matrix.txt umashader-0.2.6 C:\Users\you\Desktop\uma_fleet
blender -b --factory-startup --python Tools\verify_export_matrix.py -- C:\tmp\matrix_spork.txt spork-1.0   C:\Users\you\Desktop\uma_fleet

# single files work too
blender -b --factory-startup --python Tools\verify_export_matrix.py -- C:\tmp\m.txt spork-1.0 C:\tmp\a.pmx C:\tmp\b.pmx
```

Second argument is the shader (`umashader-0.2.6` or `spork-1.0`); run a folder twice to cover both. `-DryRun` on the
fleet prints the commands without running them.

## What it reports, per file

| line | what to look for |
| --- | --- |
| `imported: N mesh(es), N material(s), N morph(s), metadata tokens: yes/no` | `no (legacy)` means a pre-metadata export (the old viewer) - expected there, and the rest should still work |
| `export: 3.6-dev.2, metadata 2, morph names unified` | the three facts the add-on's Model info panel reads. `no version line` and `-` for the last two are what an export older than the metadata work looks like |
| `outline normal set: present/absent` | `absent` means the pmx has `extraUV=3`: the shell falls back to the mesh's own normals and the line is thinner and breaks at hard edges |
| `shading: {'FINISHED'}` | anything else, or `SHADING FAILED`, is the thing to chase |
| `decals: N (multiply using the shipped blush: yes)` | the blush should stand in for the cheek only; `0` is correct only for `-NoExtraMorphs` |
| the per-decal list | one line per decal copy: its map and its `CLIP`/`REPEAT` |
| `spinning decals on CLIP:` | should list the `@_@` material of **both** eyes (`…000` and `…000.001`) |
| `weather: N wet image(s) bound, N wet slot(s) mirrored, N dirt map(s)` | zeros are correct unless the export carried the variants; with them, the body should have four twins and the face two |
| `eye drivers: 11` | the eye knobs resolved; 0 means the eye step did not land |
| `outline shell present: yes` | the outline modifier was built - on the body *and* on the face piece |

## The matrix

One character, seven exports, each isolating one axis:

| # | export | what it exercises |
| --- | --- | --- |
| 1 | defaults | the normal path: metadata, decals, outline normal set |
| 2 | `-MorphNameMode 0` (tagged) | the add-on must cope with the tagged spelling it does not ask for |
| 3 | `-MorphNameMode 1` (short english) | the vmd-sized spelling |
| 4 | `-NoExtraMorphs` | no decal parts at all: the decals list empty, material count halved |
| 5 | `-TextureVariants` | the wet/dirt maps beside the dry ones |
| 6 | `-NoOutlineNormals` | three spare UVs: the shell falls back to the mesh's own normals |
| 7 | everything off | tagged names, no extra morphs, no outline normal set - the worst case |

`-TextureVariants` and `-NoTextureVariants` are a pair: the option's default comes from the saved `Config.json`, which
on a working checkout is often `true`, so an export that wants the maps *off* must pass `-NoTextureVariants` rather
than rely on the absence of the other flag. `Tools/export_fleet.ps1` passes one or the other explicitly for that
reason.

## Measured: the current fleet (1001, costume 00, shader `umashader-0.2.6`)

The seven rows of the table above, shaded in one run:

| export | materials | morphs | morph names | outline normals | decals | shading |
| --- | --- | --- | --- | --- | --- | --- |
| 01 baseline | 27 | 205 | unified | present | 45 | FINISHED |
| 02 tagged | 27 | **253** | blender_compatible | present | 45 | FINISHED |
| 03 short english | 27 | 205 | short_english | present | 45 | FINISHED |
| 04 no extra morphs | **8** | 192 | unified | present | **0** | FINISHED |
| 05 texture variants | 27 | 205 | unified | present | 45 | FINISHED |
| 06 no outline normals | 27 | 205 | unified | **absent** | 45 | FINISHED |
| 07 everything off | 8 | 240 | blender_compatible | absent | 0 | FINISHED |

Every row finishes, every row's morph names read back as asked, and the two options that change the file show up in
the numbers: `-NoExtraMorphs` takes 27 materials to 8 and the decals to none, `-NoOutlineNormals` takes `extraUV` from
4 to 3. `weather` reads `0 / 0 / 0` throughout because the fleet pins the variants off everywhere but row 5.

The fleet was exported at `3.6-dev.2`, which is what the `export:` line reports - see `RELEASE_3.6_DEV_3.md` for why
that is the version in the files rather than the build that reads them.

## An older build cannot be probed by exporting

Only builds that ship the CLI can produce a file: `UmaCliBootstrap` is what reads `--prop … --out …`. A build older
than it ignores the flags, opens its normal window and sits there, so a batch that launches one hangs rather than
failing. The tell is in the log — a run that reaches `Initialize engine version` and never prints an
`[UmaHeadlessExport]` line is a build with **no CLI**, not a command line with a wrong flag. Measured on four builds:
UmaViewer 3.5 hotfix and AgemaViewer 3.6-dev.4 export (96,569 B and 112,081 B for the same prefab); `UmaViewer-3.2`,
`uma_build\…1027` and the July `Downloads\UmaViewer` produce no file and no line at all.

So "export one more model with the old viewer to widen the version axis" is only possible down to the first build that
carried the CLI. Anything older has to be read from files that already exist — which is why a question about an *older
export's* content needs such a file handed over, not a build run.

## Measured: the old viewer's exports against ours

Four characters (1001, 1004, 1065, 1097, first costume) from both viewers, read with `Tools/pmx_inspect.py` and
shaded with `umashader-0.2.6`. The pattern is identical on all four, so one row of numbers stands for the set.

| | old viewer (2.1.8) | this fork |
| --- | --- | --- |
| textures | 22-23 | 31-32 |
| materials | **8** | **27** |
| vertices | 13,968 | 14,492 |
| morphs | 240 (96 vertex / 56 bone / 56 UV / 32 material) | 205 (48 / 56 / 56 / 45) |
| morph names | tagged (`EyeBrow_1_R(WaraiA)[M_Face]`) | unified (`Brow_WaraiA_R`) |
| rest pose | T-pose | A-pose (76 bones move) |
| metadata | `2.1.8`, no metadata line, no material comments | `3.6-dev.x`, `metadata format: 2`, `export settings:`, `object morphs:`, `morph=`, `wet=`/`dirt=` |
| outline normal set | absent (`extraUV=3`) | present (`extraUV=4`) |

The morph count differs by two effects that cancel: this fork prunes the vertex morphs that move no vertex (48 here)
and adds the thirteen deploy morphs. Both spellings resolve, and `pmx_inspect check` confirms the eye contract in both
files - the old one carries the tagged spelling, which the *stock* add-on needs and this one also accepts.

Through the pipeline, the difference is what the material split buys:

| | old viewer | this fork |
| --- | --- | --- |
| shading finishes | yes | yes |
| eye drivers | 11 | 11 |
| outline shell | yes (shell on the body only, before the face-piece fix) | yes, body and face |
| decals recognised | **0** | 45 (blush stands in for the multiply sheet) |
| spinning eye on CLIP | none | both (`…000`, `…000.001`) |
| weather bound | 0 | 48 wet image(s), 24 mirrored, 15 dirt |

Renders identically: **no** for the old viewer - 22.6% of a face view differs, and the old one is darker
(0.266/0.233/0.279 against 0.468/0.393/0.500 in the differing pixels). The outline also differs: without the set the
line is thinner and breaks at hard edges - 459 vertices on 1038/26 where the mesh's normals jump 90 degrees and the
exported set does not.

An old-viewer model is supported for the body, the eyes and the outline, and cannot be for the decals: with eight
materials the eye manga and the tear sheets share the body's materials, so nothing can be styled separately. That is
a property of the file - export with this fork.

## Measured: the settings rows (1001, first costume, variants on)

Kept from the run that established them; the current default is variants **off**, so a fresh fleet measures `0 / 0 / 0`
in the weather column unless row 5 asks for them.

| setting | materials | morphs | decals | spin | weather | eye drivers |
| --- | --- | --- | --- | --- | --- | --- |
| defaults (variants on) | 27 | 205 | 45 | both eyes | 48 / 24 / 15 | 11 |
| `-TextureVariants` | 27 | 205 | 45 | both eyes | 48 / 24 / 15 | 11 |
| `-PlainMaterials` | 27 | 205 | 45 | both eyes | 48 / 24 / 15 | 11 |
| `-MorphNameMode 0` (tagged) | 27 | 253 | 45 | both eyes | 48 / 24 / 15 | 11 |
| `-NoExtraMorphs` | **8** | 192 | **0** | none | 48 / 24 / 15 | 11 |

`-PlainMaterials` costs nothing: the add-on shades from the manifest, not the material's own shader data.
`-NoExtraMorphs` loses what an old-viewer file loses (no decal materials, no spin), since the extra-morphs pass is
what splits the decals into materials of their own. Tagged names make 253 morphs and still resolve.

## Reading the result

`SHADING FAILED`, `no mesh imported`, `eye drivers: 0` and `spinning decals on CLIP: none found` are real defects for
that combination. `decals: 0` is correct only for `-NoExtraMorphs` and for a model whose morphs never had decals;
every other difference is compared against row 1.
