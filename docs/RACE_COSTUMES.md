# The shared race outfits: what they are, and what an export gets wrong

Reported as *"costumes like Race Shorts and Race Bloomers are exported with broken textures for the body. Those
costumes have a random colour variation and bracket number on the chest"* — and both halves of that guess were
right. It has been in since the original UmaViewer.

**Status.** Two thirds of it is fixed and gated: the export is reproducible, and the bib it carries is named in
the file. The remaining third — **the outfit exports in the bib's flat colour** — is *parked*, deliberately, not
open: making it right means baking the game's mask-colour composition into the exported texture, which touches
every generic outfit at once and wants its own measurement. "What is parked, and what would unblock it" below
says where that stands; nothing else in this document is waiting on it.

## They are not character bodies

`UmaViewerUI.GetCostumeName` names them: **`0001_00_01` = Race Shorts**, **`0001_00_02` = Race Bloomers**
(`0003_00_01` = Tracksuit Shorts, and so on). A costume id that long is a *generic* outfit — `bdy0001_00` rather
than `bdy1001_00` — and `UmaViewerBuilder.LoadUma` builds the body prefab from the outfit's own id plus the
character's height/shape/bust. Every character can wear one.

Their textures do not come from the prefab at all: `UmaContainerCharacter.LoadBody` assigns them by **material
index** out of the shared `tex_bdy0*` pool, through a `switch (costumeIdShort.Split('_')[0])` whose `case
"0001"` is where the race bib lives:

```csharp
case 2:
    int color = UnityEngine.Random.Range(0, 4);                     // bib colour variant
    mainTex = $"tex_bdy0001_00_zekken{color}_{bust}_diff";
...
zekkenNumberTex = $"tex_bdy0001_00_num{UnityEngine.Random.Range(1, 18):d2}";   // bib number
```

That randomisation is *correct in a viewer*: the game gives each race a different bib. It is wrong in an export,
and it is the source of both symptoms.

## What the export actually contains

Measured on character 1001 in `0001_00_01` (one load, exported and screenshotted together so the random pick is
the same in both):

| material | texture | indices | geometry |
|---|---|---|---|
| `mtl_bdy0001_00_0` | `tex_..._00_waku0_diff` | 5 448 | trim, full height, narrow |
| `mtl_bdy0001_00_1` | `tex_..._00_1_2_03_diff` | 13 224 | skin, full body |
| `mtl_bdy0001_00_2` | `tex_..._zekken{c}_2_diff` | 3 666 | **the bib plate, chest only** — correct |
| `mtl_bdy0001_00_2` (again) | the same bib map | 18 672 | **the outfit shell, whole body** |

The last row is the defect: the body mesh has **4 submeshes and 3 materials**, so the submesh past the end of
the material list draws with the *last* material — the bib — and the exporter writes exactly what Unity draws.
In the viewer the game's shader hides that pass behind the option mask (`use_option_mask=1`); a PMX has no such
mask, so the outfit exports as a flat plate of the bib's colour.

Because that colour is `Random.Range(0, 4)` per load, **the same command writes a different file every run** —
grey in one export, red in the next — and the bib *number* is a map of its own (`_ZekkenNumberTex`, `num01`…
`num17`, also random) that nothing named in the exported file at all.

The A/B is unambiguous when both are produced from one load: the CLI can export and screenshot in the same run
(`-Out` with `-Screenshot`), so the random bib is the same in both pictures. The viewer shows a white shirt, blue
shorts and a bib reading "3"; `Tools/build_review_scene.py` renders the exported file next to it and shows the
whole outfit in the bib's flat colour. Both halves are local builds of the same run, so the pair is reproducible
without committing either image.

## What is fixed, and what is not

**Fixed** — the export is reproducible and the bib is named:

* `--bib-colour 0..3` and `--bib-number 1..17` pin both (`Config.RaceBibColor` / `Config.RaceBibNumber`, `-1`
  keeps the game's random pick, which is the default and what the viewer still does when browsing);
* the bib number map is written into the material comment as `zekken=<file>` (see
  [`PMX_EXTENSIONS.md`](PMX_EXTENSIONS.md)), so a consumer can composite it the way the game does;
* `Tools/verify_race_bib.py` exports the same outfit twice and requires byte-identical files, then reads the
  comment back to check the bib it claims. Two runs of the same command now hash the same
  (`13a9a996…`), and an unpinned run does not.

**Parked** — the outfit's *appearance* does not survive, and fixing it is a project of its own:

* the bib plate still covers the outfit shell in the exported file, because that is the material Unity draws
  there and PMX cannot mask it;
* the colour the game gives that plate comes from the mask composition (`_MaskColorTex` plus the `_MaskColor*`
  values and the option mask), which the exporter does not bake and a PMX cannot express;
* so a shared race outfit exports with the right shape, the right bib number and the wrong outfit colour.

### What is parked, and what would unblock it

*Baking the composition into the exported diffuse* is the real fix. It means evaluating the game's shader maths
per texel — six colours across three mask channels plus the option mask — for every shared outfit, and proving
the baked plate matches the viewer's own render.

Why it is parked rather than done:

* it is one change that would alter the textures of **every** generic outfit at once, several of which nobody
  has reported, so a mistake there is wide and quiet;
* the shader path is not yet pinned down in this repository: the body materials report no `_MaskColorTex` at all
  on the probe (`maskColour=<none>`) while the viewer clearly renders the outfit coloured, so the first thing the
  work needs is a measurement of *where* the colour actually comes from — not an assumption;
* the two cheap alternatives are both worse. Writing the mask data into the comment (`mask=`/`area=` tokens) only
  helps a consumer that chooses to implement the same maths, and the add-on does not; warning during export tells
  the user a thing they can do nothing about.

What unblocks it: the per-material mask state (which property holds the area map, and the six colours actually in
force) measured on a generic outfit, and one rendered A/B — the export beside the viewer for the same load — to
check a baked plate against. The numbers in the tables above are the baseline that A/B is measured against: the
bib submesh must cover the chest (0.20 × 0.26 × 0.19) and the outfit shell the body (1.29 × 1.38 × 0.26).

Related: the submesh/material mismatch is worth watching in the other families. A submesh past the material
list is parsed as *borrowed*, and this one is the outfit itself rather than a duplicate — dropping it would
delete the clothing, which is why the exporter still writes it.

## Checking it

```powershell
python Tools/verify_race_bib.py --selftest    # five synthetic cases, no editor needed
python Tools/verify_race_bib.py --scan        # three editor boots: two pinned exports, compared
python Tools/verify_race_bib.py --log Logs/headless_export_*.log --pmx a.pmx b.pmx --bib 0:7
```

`UMA_BODY_PROBE=1` prints what a loaded body's materials are actually drawn with — every renderer's material and
submesh counts, each submesh's bounds, and a verdict when a submesh borrows a material. That is the instrument
behind the table above; run it against any generic costume to see the same thing for that family.

## Where the code is

| file | what changed |
|---|---|
| `Assets/Scripts/Config.cs` | `RaceBibColor` / `RaceBibNumber` and their tip |
| `Assets/Scripts/UmaContainerCharacter.cs` | `BibPick` - fixed when configured, random otherwise |
| `Assets/Scripts/Exporters/ModelExporter.cs` | the `zekken=` token |
| `Assets/Scripts/Cli/UmaHeadlessExport.cs` | `--bib-colour` / `--bib-number`, `UMA_BODY_PROBE=1`, and the CLI can resolve a generic costume id at all |
| `Tools/headless_export.ps1` | `-BibColour` / `-BibNumber` |
| `Tools/verify_race_bib.py` | the gate |
