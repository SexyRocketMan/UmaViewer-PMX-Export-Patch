# Tools

The viewer's command line interface: export models, motions and screenshots without clicking, and check what came
out.

**A human's guide is [`../docs/CLI.md`](../docs/CLI.md)** - prerequisites, task-by-task recipes, every argument,
and what the errors mean. This file is only the map.

| File | What it does |
|---|---|
| `headless_export.ps1` | The CLI. Runs Unity in batch mode, boots the viewer scene, loads a character, costume or prop, and then writes a `.pmx` or an `.fbx`, records one loop of a motion into a `.vmd`, and/or renders the game's own view to a PNG - the same code paths the in-app buttons use. The model's extension picks the writer. It also prints a sound sheet's transcript (`-Transcript`) and writes a voiced clip to a tagged mp3 (`-ExportAudio`). |
| `pmx_inspect.py` | Blender-free PMX inspector and differ: `summary`, `bones`, `tails`, `weights`, `morphs`, `names`, `integrity`, `check`, `eyes`, `diff`. |
| `vmd_inspect.py` | Blender-free VMD inspector and loop validator: `summary`, `loop`, `motion`. |
| `prop_rig_names.py` | Reads `-ScanProps` output and tallies what a family's prefabs are: held in a hand, worn on a body part, or self-rigged, plus every bone name that carries a word - the only description the game ships for a prop. `python Tools/prop_rig_names.py Logs/headless_export_*.log --vocab`. |
| `check_cli_parity.py` | Compares the CLI's flag table (`Assets/Scripts/Cli/UmaHeadlessExport.cs`) with the switches `headless_export.ps1` maps onto them, and exits 1 when one can pass a flag the other cannot. Run it after adding a flag: `python Tools/check_cli_parity.py`. |
| `check_dump.py` | Validates a `dump models` folder against its `index.json`: every model present, every map a PMX names on disk, sizes matching, packs containing what they should. `python Tools/check_dump.py D:/web --packs`, exit 1 on any problem. |
| `dump_status.py` | How far a dump has got, and how long is left: `python Tools/dump_status.py D:/web --follow` redraws one line while a dump runs. |
| `merge_dump.py` | Joins slices of one dump into a single folder and rewrites the index: `python Tools/merge_dump.py --into D:/web --from D:/slices/a D:/slices/b`. |
| `prop_derived.py` | Writes `derived.json`: what the manifest can state about a prop without looking at it - family, variant stem and count, and **which characters' cut-ins reference it** (`pfb_chr_prop1079_00` ← `crd101001` ← character 1010, Taiki Shuttle). 532 of 1 377 props have such a hint, 506 of them unambiguous. `python Tools/prop_derived.py --out D:/props/derived.json`. |
| `label_review.py` | Labels for the prop panel: `prepare` crops a dump's previews to 128 px and writes `cards.json`, `serve` opens a review page (queues for unedited/unclear/no-group/low-confidence, keyboard walk, an editor, atomic saves with backups and an edit log), and `query` runs the same weighted matcher without a browser - `python Tools/label_review.py query --dump D:/props "taiki gun"`. |
| `merge_labels.py` | Joins label batches into one `labels.json`, later files winning so an overrides file repairs a slice without editing it: reports coverage against `cards.json`, unknown ids, missing fields, and group spellings that drifted off the vocabulary. `python Tools/merge_labels.py --cards D:/props/review/cards.json --out D:/props/labels.json part1.json part2.json`. |
| `headless_export.ps1 -DumpProps` | Dumps every prop as its own folder with its own textures, plus an `index.json` (name, family, paths, bytes, bones, hand bones, bounds). The pack a web viewer or a picker reads - see [`../docs/PROP_DUMP.md`](../docs/PROP_DUMP.md). |
| `UmaPlayerBuild.BuildWindows` (`Assets/Editor/`) | Builds the viewer as a Windows player, and the player is itself the CLI: `AgemaViewer.exe --char 1001 --out x.pmx` runs the same jobs with no Unity installed. See [`../docs/CLI.md`](../docs/CLI.md#running-from-the-built-viewer). |
| `mp3_transcript.py` | Reads the transcript an exported mp3 carries in its ID3 tag - title, speaker, story, full text - and exits non-zero when a file has none. Standard library only, so it doubles as the check that an export was tagged. |

The two inspectors are PEP-723 scripts with no dependencies, so `uv run` needs nothing installed:

```powershell
uv run Tools/pmx_inspect.py summary D:/out/1001_00.pmx
uv run Tools/vmd_inspect.py loop     D:/out/1001_00.vmd
```

`mp3_transcript.py` needs nothing either:

```powershell
python Tools/mp3_transcript.py D:/out/line.mp3            # what the exported clip says
python Tools/mp3_transcript.py "D:/rips/*.mp3" --quiet     # "12/12 file(s) carry a transcript"
```

### Game data probes

These read the installed game's files directly; [`../docs/TRANSCRIPTS.md`](../docs/TRANSCRIPTS.md) records what
they measured. Research tools rather than part of any export, and all of them are read-only.

| File | What it does |
|---|---|
| `uma_master_probe.py` | Runs one SQL query against `master/master.mdb` (a plain SQLite file) or lists its tables. `python Tools/uma_master_probe.py "select * from character_system_text limit 5"`. |
| `uma_meta_probe.py` | The same for `meta_plain.sqlite`, the decrypted asset index: where an asset's file is, what it is called, whether it is encrypted. |
| `uma_transcript_survey.py` | Walks every sound asset, resolves each clip's cue name through the sibling `.acb`, and reports how many clips the master data can put a line of text on. Also holds the acb cue walk (`Acb`) the survey and the story probe share. |
| `uma_story_dump.py` | Opens one story timeline bundle and prints the lines it carries. Needs `UnityPy` (`pip install UnityPy`); the viewer itself needs nothing extra, it reads these with the game's own classes. |
| `cri_utf.py` | Minimal CRI `@UTF` table reader, used by the two CRI probes above. |
| `uma_game_assets.py` | The library those probes use, in one place: decrypt a game bundle (the viewer's own XOR scheme, key out of `Config.json`) and hand it to `UnityPy`, and resolve an asset name to its file through `meta_plain.sqlite`. Its docstring says how to refresh that database after a game update (`Sqlite3MC.DecryptDbToPlainFile`, cipher 3). |
| `verify_outline_width.py` | The shell's width is the game's own: the material's **edge weight** times the **vertex colour's red**, which is what the shipped `Outline` pass computes (`_GlobalOutlineWidth × _OutlineWidth × COLOR0.x`). Six checks, including the two that matter: a part with edge weight 0 draws no shell at all, and the eyebrows come out 3.08× the body. |
| `probe_outline_width.py` | Prints the two inputs for a real export - every material's edge weight, the colour's red out of `UV3`, and the width they multiply to - before any of it is wired. || `verify_outline_width.py` | The shell's width is the game's own: the material's **edge weight** times the **vertex colour's red**, which is what the shipped `Outline` pass computes (`_GlobalOutlineWidth × _OutlineWidth × COLOR0.x`). Six checks, including the two that matter: a part with edge weight 0 draws no shell at all, and the eyebrows come out 3.08× the body. |
| `probe_outline_width.py` | Prints the two inputs for a real export - every material's edge weight, the colour's red out of `UV3`, and the width they multiply to - before any of it is wired. || `inspect_outline_normals.py` | The outline normal set, out of the game's mesh and in front of you: per mesh it reports how far the game's `tangent` channel sits from the shading normals (median angle, share beyond 45°, share near-perpendicular), because that channel is a *second normal set* rather than a tangent. `--check` asserts the three per-mesh properties plus one per character and exits non-zero if any fails; `--selftest` proves all four can fail, on synthetic data; `--export <dir>` writes `.npz` per mesh and `--render <dir>` then draws the comparison panels through Blender. |
| `render_outline_normals.py` | The Blender half of the above: shades the same mesh with each normal set, colours the angle between them, and draws an inverted-hull outline pushed along each - the panels in the add-on's `docs/OUTLINES.md`. || `census_outline_data.py` | What the game's own data says about the outline. `passes` lists a shader's passes with their culling; `shaders` reads every compiled vertex program's **input signature** out of the DXBC bytecode; `meshes` reads each mesh's declared vertex layout at full channel width. `tangents` is the one that matters most: it decodes the vertex buffer and asks whether the `tangent` channel is a tangent (`dot(normal, tangent)` ~ 0) or a direction set (~ 1). It is ~ 1 - the outline normals live there, the `Outline` pass reads them as `TANGENT0`, and PMX has no tangent channel to carry them out. |

```powershell
python Tools/uma_transcript_survey.py           # coverage per sound family
python Tools/uma_master_probe.py                # list the master data's tables
python Tools/uma_story_dump.py "story/data/04/1047/storytimeline_041047007"
```

### Spring (CySpring) probes

**Shelved.** The port is exact and the bakes are faithful, but without a numeric reference for the game's tail
there is no way to tell whether a chain looks right - see [`../docs/CYSPRING.md`](../docs/CYSPRING.md) for what was
found, what was ruled out and what would unblock it.

How the game's wiggle-bone solver works, and how to watch it move. The solver is ported to Python and held
bit-exact against the game's own C# by `spring_probe/` (a small .NET project that compiles the repo's
`CySpringNative.cs`); the chain spec and the Blender bake make it visible.

| File | What it does |
|---|---|
| `uma_spring_dump.py` | Reads a costume prefab, finds the CySpring chains in it, and writes one chain as a JSON spec: the game's parameters, bone positions in game units, and a scripted parent wag (`--swing`, `--axis`). A link's distance and axis always run from a bone down to its child, which is what `CySpringBoneBase.Initialize` measures. |
| `cyspring_port.py` | The solver itself: a float32 transcription of `CySpringNative.UpdateNativeCloth`, with `--compare` against the C# trace, `--trace`, and `--no-colliders`. Also the module the Blender bake imports. |
| `cyspring_metrics.py` | The same run as numbers: per link the rest length against the prefab's, droop under gravity, how far a link hangs behind its parent, its lag in frames, overshoot, settle time, ringing, and frame-to-frame step - plus the tip's path against a rigid chain's. `--motion impulse` steps the parent once and holds it, which is the cleanest spring read. |
| `spring_probe/` | The .NET harness that runs the game's own structs and solver and dumps a trace, so the Python port can be compared frame by frame (`dotnet run -- --trace out.txt`). |
| `blender_cyspring_demo.py` | Imports a PMX with mmd_tools, bakes a spec's motion onto the model's own spring bones as world rotations, and can render an mp4. Needs `--model`; MMD's rigid-body physics is left out because the bake *is* the motion. |
| `spring_plot.py` | Draws the chain in 2D - an HTML page with playback and a deviation strip, plus an optional animated GIF. The grey ghost is where a rigid chain would be, so the gap is the lag. This is the way to look at a chain without Blender in the way. |
| `chain_drive_from_vmd.py` | Drives a chain with a real animation's hip instead of a scripted wag: rotation *and* travel, taken from a VMD the viewer recorded. A drive that only rotates the parent makes every chain a stick - the travel is what a tail trails behind. |

```powershell
python Tools/uma_spring_dump.py 1001 00 --chain Sp_Hi_Tail0 --segments child > tail.json
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P Tools/blender_cyspring_demo.py -- `
    tail.json tail.blend --model model.pmx --mp4 tail.mp4
```

Two traps. `scene.render.filepath` is not respected while rendering if a startup add-on rewrites it
(a dataset add-on that hooks `render_init` sends the frames into its own folder); the demo renders without
`write_still` and calls `Image.save_render()`, which writes where it is told. And the solver's rotations live in the
prefab's frame, not the armature's - applied directly they turn the tail about axes about 87 degrees from the
solver's, so the demo carries them over per bone (`M @ R @ M^-1`) and verifies every frame against the solver.

## Review scenes

A pipeline that raises nothing has not necessarily done its job — the eye controls can build themselves from the
wrong morph, the donor can lose the keys it follows, a decal can stay lit, and every one of those is silent in the
console and obvious in a picture. These two turn a run into something that can be looked at and compared.

| File | What it does |
|---|---|
| `build_review_scene.py` | Imports each fixture, runs the pipeline on it (`--all` = refine + shade + normals + morphs; `--rig` adds `uma.mmr_rig` and is slow), lays them out in one row, puts a **label over each head** saying what was run and with which numbers (donor keys, eye-key count, eye symmetry), frames a camera, and saves a `.blend` — which also carries the add-on's run report as the text block `uma_run_report`. `--render out.png` writes a preview on a **transparent** backdrop (`--opaque` for a dark one). |
| `verify_review_scene.py` | Checks the result by numbers, because "it rendered" is not a claim: one labelled root per fixture, a label object above each model's own top and inside its slot, a camera aimed at the row, light, the embedded report non-empty, and — with `--render` — **coverage per model and per label in their own projected screen boxes** (a blank render cannot pass), plus the shading range over opaque pixels. It also **cross-checks each label's claims against the data**: "refine ok" means the eight eye control keys are really on the mesh, "shade ok" that the mesh wears `uma_shader_role` copies, "normals ok" that a donor exists for it, "morphs ok" that the deploy keys are there — and that no label casts a shadow. Exit 1 on a failure. |

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup `
    -P Tools/build_review_scene.py -- --out review\modes.blend --render review\modes.png `
    --refine --normals --title "1001 costume 00 - morph naming modes" `
    "mode 0 (tagged)=D:/out/1001_mode0.pmx" "mode 1 (short)=D:/out/1001_mode1.pmx" "mode 2 (unified)=D:/out/1001_mode2.pmx"

& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup `
    -P Tools/verify_review_scene.py -- review\modes.blend --render review\modes.png --report review\verify.txt
```

Fixtures can also come from a JSON manifest (`--fixtures manifest.json`), which is the shape a test dataset should
take: `{"title": ..., "fixtures": [{"label": ..., "pmx": ...}]}`.

## Viewer-side checks

These run against the viewer itself rather than against an exported file, and both are driven by a probe the
viewer prints - a log line, not a picture.

| File | What it does |
|---|---|
| `verify_keybinds.ps1` | The keybind gate: writes a probe `Config.json` beside the player (rebound keys, an unknown action, an unknown key), runs it with `UMA_SHORTCUT_PROBE=1`, and asserts the binding log and the context decisions - the file's keys are bound, both bad entries are reported, and every binding is suspended in pose mode. See [`../docs/KEYBINDS.md`](../docs/KEYBINDS.md). |
| `verify_hide_ui.py` | The recorder gate: `UMA_HIDEUI_PROBE=1` starts two identical counters either side of the UI boundary, hides `Canvas/UI` (what the **Hide UI** button does) and reports them - measured **0** ticks on the UI-tree host against 3 on `ViewerMain`, which is why the recorders were moved off the UI tree. Also checks statically that both recorders start through `Host` and restore their state in a `finally`, and that the PNG sequence asks for its folder. See [`../docs/SCREENSHOTS.md`](../docs/SCREENSHOTS.md). |
| `verify_pose_props.py` | The pose-mode gate: reads a `-umaScanProps` log (the same `UmaViewerBuilder.LoadProp` call the prop panel makes) and asserts that every prop carries exactly one object handle plus **one bone handle per bone its skins name**, that every handle is on the `UIHandle` layer - the only layer the gizmo's `selectionMask` contains, so a handle one layer off is invisible *and* unpickable - and that no scene carries any. `--selftest` proves the gate fails on each breakage without an editor boot. See [`../docs/POSE_PROPS.md`](../docs/POSE_PROPS.md). |
| `verify_pose_mode.py` | The pose-mode round trip: runs the viewer with `UMA_POSE_PROBE=1` (which makes it drive pose mode itself - a batch run has no mouse) and asserts that entering pose mode moves nothing, that the clip resumes after leaving (so a held pose is not silently pinning the animation), that re-entering keeps the pose it left (including in the same frame), that the animator ends up off while posing and on outside it, that the gizmo drops its target when the mode ends, and - statically - that the scene's `changeModeHotkey` is not a key `ActionKey` takes. `--selftest` runs nine synthetic logs. See [`../docs/POSE_MODE.md`](../docs/POSE_MODE.md). |
| `verify_race_bib.py` | The shared-outfit gate: exports Race Shorts (`0001_00_01`) twice with `--bib-colour`/`--bib-number` and requires **byte-identical** files - the game picks the bib colour and number at random per load, so before this the same command wrote a different file every run - then reads the material comment back for the `zekken=` token and the variant it claims. `--selftest` runs five synthetic cases. See [`../docs/RACE_COSTUMES.md`](../docs/RACE_COSTUMES.md). |

```powershell
python Tools/verify_pose_props.py --selftest                      # no editor needed
python Tools/verify_pose_props.py --scan                          # one editor boot
python Tools/verify_pose_props.py --log Logs/headless_export_*.log
```

## Blender-side add-on checks

| File | What it does |
|---|---|
| `verify_outline_cutout.py` | The outline shell must be cut exactly where each *material* says its surface is cut, including on a character wearing no shader of ours. Reads the exporter's own `cutoff_type=` / `cutoff=` / `triple=` tokens out of `material.mmd_material.comment`, checks the five token cases (type 3 at a threshold, no threshold, a bare `cutoff=`, `cutoff_type=1` which resolves to **no** cut, and an export with no tokens), loads a mask that exists only as a file beside the model (as `Non-Color`, which the manifest's `base` recipe requires), then runs the operator's own `apply_cutout` on a three-slot sphere and asserts two cutout materials at two thresholds, every cut face pointed at its own and no uncut face pointed at any. `--selftest` runs the token and label checks without a mesh. Three checks are red against the pre-fix add-on. |
| `probe_outline_selfcontained.py` | Does the shell work on a character **nobody shaded with our shader**? Runs `apply_outlines` alone on an imported pmx - every surface material mmd_tools' own - prints what was cut, and renders `<view>_shell.png` / `<view>_noshell.png`. Measured on Curren Chan 1038: the same 27,721 marked faces and the same four rules as a full shading run. |
| `probe_cutoff_mask.py` | What a `*_base` mask says **per texel** under one material's own UV footprint - the number a `_CutoffType 3` discard actually uses. Blender-free. Counting mask values at a mesh's *corners* badly undersamples a fine lace pattern, which is what made a veil look uncuttable; measured this way, its blue channel is 0.0% below 0.5 and the material genuinely has no mask holes. |
| `probe_cutoff_strip.py` | Three crops of the same detail side by side at one height with labels - the format `docs/OUTLINES.md`'s comparisons use. `python Tools/probe_cutoff_strip.py out.png "shell ON:<path>:l,t,r,b" "VIEWER:<path>:l,t,r,b"`. |
| `probe_shell_slot_field.py` | Whether `Set Material Index` can take its index from a **face attribute**, and whether that attribute survives `Flip Faces` + a multi-input `Join Geometry` - the two facts the per-material shell depends on. Measured on 5.3: the socket does not report `is_field`, the link evaluates per face, and the attribute rides through unchanged. |
| `dump_material_comments.py` | Every material comment in a pmx, filtered by a substring. The tokens above are the exporter's *output*; this is how you read them off a real export (`python Tools/dump_material_comments.py model.pmx hair`). |
| `verify_outline_aov.py` | The one-click outline pass (`uma.setup_outline_aov`) checked end to end: the `outline` AOV on the view layer, every shell material `DITHERED` and writing `Backfacing -> Invert -> AOV Output`, the compositor switch labelled `Toggle Outline Pass`, and two renders that are different pictures (the line pass 98.9% light with 1.05% ink against the beauty render's 24.96%). `--selftest` runs the graph without a model. It refuses to write its report anywhere but a `.txt`/`.md`/`.log`: an earlier version overwrote a 6.9 MB model with twelve lines of `CHECK`. |
| `probe_outline_aov.py` | The same measurements as a reading: runs the operator, renders both sides of the switch, prints ink / mean tone / tone levels for each, plus what the raw AOV holds (`0` where nothing is drawn, `0.77` on the shell). |
| `probe_material_count.py` | Why a shaded character has so many materials: imports a pmx and prints the count by kind before and after `Shading + Outlines`, the mesh's slot list, node groups and images - measured 35 materials on import and 47 after, 33 slots becoming 38 (46 after the outline-material dedupe). |
| `verify_outline_library.py` | The shell's node group and its material must come out of **one** append: one append adds exactly one material, the group brings the material it paints with, both carry the manifest's tag, and a second run appends nothing. When the add-on has no `ensure_outline_library` it runs the pre-fix two-call path on purpose and reports the two copies, so the red is a measurement (`2 material(s) arrived: ['Uma Outline Material', 'Uma Outline Material.001']`) rather than an import error. Exit 1 on a failure. |
| `probe_outline_material_producer.py` | **Which step** appends each `Uma Outline Material`, censused per operator: after the pmx import, after `uma.apply_shader` alone, after `uma.apply_outlines` alone - each copy with its tag and the objects whose slots point at it, so a copy on nothing reads `slots=NONE - on no object`. Measured on Curren Chan 1038/26: `0 -> 1 -> 7`, the seventh being the orphan. |
| `probe_append_side_effects.py` | What one `bpy.data.libraries.load` append brings **along**, ID by ID - asking for the group `Uma Outlines` alone brings `+1 material, +2 node group(s)` (its own `Uma Outline Material` rides along). `--together` asks for every name in one block, which is the difference the outline-material dedupe rests on (`+1` material in one block against `+2` in two). |
| `verify_shared_materials.py` | The sharing pass: the gate's **own** signature clusters the switch-off run and the operator must merge exactly that many slots - no more and no less; **every face keeps a material with the same identity**; the shell cuts the same faces *and the same mask face for face*; a **`Shading`-only** run over an existing shell resolves every `uma_shell_slot` value to a real slot and keeps every face on its own shell material; a second Shading run changes nothing with the switch on *and* off; a re-run keeps decals labelled and the shell's material unbracketed; and the two runs render **0 differing pixels** (the render is bit-deterministic, so the limit is 0 - an earlier mean-based limit passed 786 differing pixels). `--selftest` checks the axes. Against an add-on without the feature it reports FAILs and exits 1, not a crash. |
| `probe_shared_materials.py` | Which of a shaded character's slots could **share one material**: every slot gets a signature (whole node graph with node names normalised, the image set behind it, render settings, the `Alpha` name marker, the shell prefix, the role and the exporter's `cutoff_type=` tokens) and clusters are printed with face counts. Run it with **`--no-share`**: the shading run shares identical materials by default now, so without that flag the duplicates are already gone and it reports "0 could go" (measured 46 materials / 45 slots / 30 signatures / 15 that could go on Curren Chan 1038/26). |
| `probe_share_idempotency.py` | Which identity axis makes a **second** Shading run merge materials the first left alone: censuses the slot list before and after a re-shade and names the component of `material_identity` that differs, per material the re-run merged away. It is what found the per-mask shell copies collapsing into one (`23 slots -> 20`). |
| `verify_skirt_master_plain.py` | The skirt master on **plain bones**, with no rigify in the rig: finds the panels among the model's own bones, checks that one bone was added (`UMA_skirt_master`) and no `DEF-`/`MCH-`/`ORG-` bones exist, that every panel root carries the link + lift and the master its travel limit, that **the master really moves a panel** (30 deg of master turns a root 30.0 deg; +5 cm of lift flares it 20.0 deg), and that a second run is idempotent. Exit 1 on a failure. |
| `verify_rig_plain_bones.py` | Does choosing `none` for a pinned family really leave its bones plain? Checks that the dialog starts such a row at the pin's own mode (so nothing changes by default), that with `none` the first rule deciding an ear bone has no rig type (the resolved answer sits ahead of the rules table, first match wins), and that choosing the pin still types them `spines.basic_tail` and reports it as `fixed`. Exit 1 on a failure. |
| `verify_physics_panel.py` | The damped-track toggles and the Morphs panel, which had two silent defects: the toggle getter returned from inside its `for bone_name` loop (so it only ever looked at the first bone), and `uma.build_morph_drivers` was drawn by no panel while the Morphs panel told the user to run it. Checks every toggle on both directions, that a second press stacks nothing, that a bone list whose first entry is missing still finds a constraint further down, and records the Morphs panel's layout calls to prove the operator row is drawn. Exit 1 on a failure. |
| `verify_shader_library.py` | The shading-library gate, added when the rain (wet) and dirt feature came back out in add-on 2.36.0. Asks the four questions whose answers were all "no" before: no weather-named node in either shipped `.blend` (`Wet … Map`, `Dry/Wet…`, `Dirt Map`, `Dirt …`), no `Dirt Map`/`Dirt`/`Dirt Tint` socket on any group, no `Wet & Dirt` section in either manifest, and **every node a manifest names exists in the library it ships with** (the check that catches one edited without the other - which is how the recorded sha256 in `umashader-0.2.6.json` went stale) - plus that `Umashader` no longer drives the two tokens and `MorphDrivers` lists them as pending. The sixth asks whether either library is stamped newer than the floor `blender_manifest.toml` declares - a `.blend` carries the Blender that saved it, 4.2 refuses a 5.x stamp outright and 4.5 opens one but rewrites it on save, so a library saved above the floor quietly raises what the add-on needs. Red on the 2.35.42 tree on 5 of its 6 checks (that tree claims `4.2.0` while its libraries are stamped 5.2); `--selftest` tampers with the data and requires each check to go red. See [`../docs/REGRESSIONS.md`](../docs/REGRESSIONS.md) and [`../docs/PMX_EXTENSIONS.md`](../docs/PMX_EXTENSIONS.md#the-texture-variants). |
| `strip_shader_weather.py` | What removed it, kept because the reason it exists is still the reason: the feature was *iterated* rather than added, so all 28 of its commits conflict against today's tree and `git revert` cannot express the removal. This strips by name and splices each MIX to its pass-through input (at rest the driving property is 0, so the mix is the identity), collapsing only the reroute chains whose whole boundary is a single source - a blanket collapse was measured removing 92 nodes file-wide, including ones the pre-feature library had. Refuses, rather than guesses, when a mix has no single surviving colour input. Measured: 18 nodes out of `Umashaders-0.2.6.blend` and 35 out of `SporkShaders.blend`, 20 splices, and afterwards the 0.2.6 group is link-for-link identical to its pre-feature state (`7b0befe^`: 234 links, 27 interface inputs). `--write` saves in place; without it, it only measures. |

## Blender-side eye controls

`Refine Structure` (in the add-on) turns the game's four eye range morphs into eight bone-driven shape keys, and
these two check and repair the result. `docs/EYE_CONTROLS.md` in the add-on repository is the write-up: what the
mirror step has to do, the model that exposed it, and the measurement either side of the fix.

| File | What it does |
|---|---|
| `verify_eye_structure.py` | Imports a PMX, runs the refine operator, and checks the eight keys: each moves one eye and only one eye, each mirrored key carries exactly the mirrored deformations of its source, the `Eye_L`/`Eye_R` weights are in `Head`, and the eight drivers read their own bone's ROT_X/ROT_Z in local space. It also mirrors a deliberately non-symmetric eye, where `bpy.ops.object.shape_key_mirror` leaves 18 of 21 vertices on the wrong side - the defect it guards. Exit 1 on a failure. |
| `fix_eye_mirror.py` | Repairs a `.blend` that a pre-2.35.20 add-on already refined: rebuilds the four mirrored keys from the four intact source keys, in place (`--dry-run` only reports). Idempotent - a second run finds nothing to do. |

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup `
    -P Tools/verify_eye_structure.py -- eye-report.txt D:/out/1001_00.pmx
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup `
    -P Tools/fix_eye_mirror.py -- "broke.blend" "fixed.blend"
```

## Quick start

```powershell
# list characters and their costume ids
./Tools/headless_export.ps1 -ListChars

# one model; use an .fbx path for FBX instead of PMX
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Out D:/out/1001_00.pmx
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Out D:/out/1001_00.fbx

# FBX without the uma refinement step (eye bones left as the viewer holds them)
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Refine off -Out D:/out/1001_00.fbx

# FBX referencing its textures instead of carrying them (smaller file)
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -EmbedTextures off -Out D:/out/1001_00.fbx

# one model and one loop of a motion
./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Motion anm_rac_type01_run02_stride `
    -Out D:/out/1001_00.pmx -RecordVmd D:/out/1001_00.vmd
```

## What this needs

A **Unity editor** (2022.3.62f1 or another 2022.3.x) and **the project source**: the runner is
`Assets/Scripts/Cli/UmaHeadlessExport.cs`, which the wrapper reaches through the editor entry point
(`-batchmode -executeMethod UmaHeadlessExport.Run`). It is runtime code, not editor code, so a **built player is
itself the CLI** - `AgemaViewer.exe --char 1001 --out x.pmx` runs the same job with no Unity installed, which is what
`BuildDev/uma-cli/` and the released zips contain. Close the editor first when going through Unity: batch mode
refuses to start while the project is open elsewhere. [`../docs/CLI.md`](../docs/CLI.md) has both paths.

## Not in here any more

The verification, rendering and game-data-research scripts this fork was built with - the Blender checks, the
shading A/B renders, the end-to-end workflow script, the game's-own-shader workbench - live outside the project, in
the companion `UmaViewer-DevTools` directory, so a shipped checkout does not carry them. Its `README.md` holds the
measurements behind the claims in [`../README.md`](../README.md) and [`../docs`](../docs).









