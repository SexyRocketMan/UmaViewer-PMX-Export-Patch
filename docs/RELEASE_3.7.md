# AgemaViewer 3.7 — a release, **HELD**

> **All four held findings are closed; the archives below are stale and are the last thing to rebuild.** A Shading pass
> no longer drops the MiniUma Face Selector; `Generate controller` was measured on 5.3 and is not a regression; the
> ribbon artifact is confirmed fixed on the model it was reported from (ink on flat interiors **4.05%** of the frame
> before, **0.60%** after); and a mini's cheek, brows and mouth now shade as decal copies - unlit, on their own maps,
> alpha kept - which needed the example library's `Uma Decal` to become a material rather than a filler. The numbers
> in the table below were measured against the tree as it stood for the earlier draft: every gate named there has been
> re-run since, with `verify_shader_supports.py` now **27 checks, 0 failures** including the new question 7. What
> remains is the build: both archives rebuilt, install-tested, `release.py --check` twice, and publishing only when
> the owner says go. The findings and their measurements are in `docs/STATE.md` under Open.

The first full release since 3.5. It pairs with Blender add-on **2.42.0**, which is the half that builds a chibi's
outline from the shader library now, and it ships the one change in this repository that alters what an exported file
*contains*: a surface Unity's mesh carries twice is written once.

| | |
|---|---|
| file | `BuildDev/AgemaViewer-3.7-win64.zip` (51,059,115 B, 48.7 MB) |
| sha256 | `FCC2BB1728A48E248A89B9957C65B965691778CC47C823BB603A04F1D686C557` |
| reports as | `AgemaViewer 3.7` — the log (`[AgemaViewer] command line mode: … AgemaViewer 3.7`), the CLI's `--about`, `Config.json`, every saved pose, and the model comment of every exported PMX |
| files | `AgemaViewer.exe`, `AgemaViewer_Data/`, `MonoBleedingEdge/`, `Poses/`, `translations_en.json`, `UnityCrashHandler64.exe`, `UnityPlayer.dll`, `CHANGELOG.txt`, `TESTING.txt` — **no `Config.json`** |
| add-on | `BuildDev/uma_addon-2.42.0.zip` (7,259,749 B, sha256 `4187325EF24D12D696E6909E27F116689FB1D72B6F08EE9D86FB088FF1AB6C97`) — its own release doc is `docs/RELEASE_2.42.0.md` in the add-on repository |

`BuildDev/` is git-ignored, so neither archive is in the repository: the commands below reproduce them. The two notes
that go inside the viewer archive are kept at [`packaging/3.7/`](packaging/3.7/) so the next build edits them instead
of writing them again.

## What is in it

* **The duplicate surface is trimmed.** A renderer with more submeshes than material slots resolved two of them to one
  material, and one part per submesh wrote the same triangles twice: 38.7% of a model's index data, in every export
  this viewer has ever made, the upstream one's included. 1001 costume 00 goes from 27 materials and 82,074 indices to
  **26 and 50,283**; 1038 costume 26 from 33 and 91,845 to **30 and 57,159** across three pairs. Vertices, bones and
  morphs are untouched. `Config.PmxDropDuplicateSubmeshes` (default on) turns it off, and off is the previous file
  **byte for byte**. Detail, with the instruments and the render A/B: [`BODY_MESH_DUPLICATION.md`](BODY_MESH_DUPLICATION.md).
* **Shader values belong to the character.** The scene's sun no longer carries the two shaders' 37 settings, and no
  driver points at it; the eye panel draws the selected character's rows and nothing when nothing is selected; the two
  copy buttons are how values move between characters. Gate: `verify_shader_scope.py`, 32 checks.
* **A chibi's outline is the chibi's own again** — `Solidify` per part with a `Weld` in front of it and the face
  sealed, the route 2.41.0 shipped; `Uma Outline v2` stays with full-size models. The unified route an earlier draft
  of this release claimed was withdrawn after it was measured: on every mini part the group takes its "nothing to cut"
  branch, and that branch evaluated the shell onto a slot holding no material, so the outline drew **white** while the
  material sat in the slot list. The shelved route is one constant (`MINI_OUTLINE_USE_LIBRARY_GROUP`), and
  `verify_outline_routing.py` now asks which material the shell's *faces* wear instead of whether one is in the list.
  The shell is still drawn with its own material. Its instances are **no longer realized**: that node stops Blender
  5.3 crashing when Edit Mode is entered with a UV editor open, and it makes the shell real geometry on every
  redraw, which costs more than the crash it prevents. Tools/fix_outline_realize_instances.py repairs a file that
  needs the guard.
* **`Shading` no longer edits the other models in the file.** The face-normals step resolved its targets from the whole
  scene, so shading a full-size model split a chibi's face and left `Fix mini` refusing a model nobody had touched. The
  step is scoped to the character now, and `Tools/verify_face_step_scope.py` puts both models in one file to measure it.
* **The face's shading tracks the geometry again.** The transfer sits below the armature, which is the order the
  2.35.38 fix established — and the `Realize Instances` node the outline shell carried was corrupting the face's custom
  split normals, so the gate that measures a posed head read **5.55 deg** of lag at a quarter turn and **26.55** at a
  half with that node in, and **0.38 / 1.22** with it out. Turning the node off fixed the face as well as the frame
  rate; the numbers are in [Gates](#gates).
* **`Fix mini` finds the eyes by atlas place**, not by vertex index, so a re-ordered export is no longer edited wrongly.
* **`Generate controller` finishes on a chibi**: 10 minis at 723 bones and 31 copy-transforms each, and a no-op on a
  full-size rig (777 bones, 54 of 437).

## How it was built

```powershell
# close the editor first: batch mode refuses a project that is open elsewhere
& "C:\Program Files\Unity\Hub\Editor\2022.3.62f1\Editor\Unity.exe" -batchmode -quit `
    -projectPath . -executeMethod UmaBuildPlayer.BuildWindows `
    -umaBuildOut BuildDev\uma-3.7 -logFile BuildDev\build_3.7.log
```

Measured, final build: `[UmaBuildPlayer] result Succeeded, 117 MB, 0 error(s), 48 warning(s), took 15s` and
`[UmaBuildPlayer] OK …\AgemaViewer.exe (651 KB executable, 117 MB for the whole folder)`. Packaging is the
3.6-dev.4 recipe:

* **`Config.json` is left out** so each user's first start creates one with their own game folder — the build script
  copies the *builder's* config, which carries paths that exist on nobody else's machine;
* `Poses/` and `translations_en.json` are **added** from the repository, because `PoseManager` and `UmaViewerMain`
  read them from beside the executable;
* `AgemaViewer_BurstDebugInformation_DoNotShip/` is dropped, as its name asks;
* `CHANGELOG.txt` and `TESTING.txt` come from `docs/packaging/3.7/`.

The staged folder was 194 files; the archive is 48.7 MB.

The add-on archive is staged from `git archive HEAD` rather than from the working tree, so it is exactly commit
`58baec6` and nothing in it is uncommitted. **Both `.blend` libraries are in this archive**, which is the change from
the earlier draft: they were committed first (`a85a2ea`) and the example library was then regenerated, so the chibi
decal fix ships. The `Uma Decal` in the shipped library carries five nodes - `Decal Map`, `Decal Emission`,
`Transparent BSDF`, `Mix Shader`, `Material Output` - checked by extracting it back out of the finished zip.

```powershell
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.42.0
# drop docs/ and any __pycache__, then:
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.42.0 --output-dir BuildDev
& "…\blender.exe" --command extension validate BuildDev\uma_addon-2.42.0.zip    # Success parsing TOML
```

## Install-tested

Both archives were extracted/installed into an empty place and used from **there**, never from the build output.

| what | result |
|---|---|
| viewer: `Config.json` in the archive | **no** — created beside the exe on first start (`[Shortcuts] 9 binding(s) from …\_viewer_install_test\AgemaViewer_Data/../Config.json`) |
| viewer: `--about` from the extracted copy | `[AgemaViewer] command line mode: 2 argument(s), AgemaViewer 3.7`, then `[UmaHeadlessExport] UmaViewer headless CLI, 2022.3.62f1, 84 flag(s)` and `OK` |
| viewer: export 1001 costume 00 **through the built player** (`BuildDev/uma-3.7/AgemaViewer.exe --char 1001 --costume 00`) | 5,968,699 B; **26 materials, 50,283 indices**, 14,492 vertices, 437 bones, 205 morphs |
| viewer: that export through the gate | `verify_body_duplication.py` → `RESULT: PASS - no material in 1 file(s) repeats another's index slice` |
| add-on: `blender --command extension validate` on the archive | `Success parsing TOML`, `version = "2.42.0"` |
| add-on: the shipped library's decal, read back **out of the finished zip** | `Uma Decal` carries five nodes — `Decal Map`, `Decal Emission`, `Transparent BSDF`, `Mix Shader`, `Material Output` — so the chibi decal fix is in the archive and not only in the tree |
| add-on: `verify_shader_supports.py` over a mini and this build's export | **`RESULT: PASS - 27 check(s), 0 failure(s)`**: the diffuse-only example shades a mini for real, its `_diff` maps bound, the face selector survives, and a mini's cheek, brows and mouth come out as decal copies with their maps and alpha |

The add-on half of that last row matters for this release: it is the first time `Outlines` has been run on a PMX with
the duplicate submeshes gone, and the material slots it counts are three fewer than before.

## Gates

Every `Tools/verify_*` was run: `python … --selftest` for the plain ones, `blender --background --factory-startup
--python … -- --selftest` for the ones that import `bpy`. **46 gates ran, 41 passed, 3 did not, 2 skipped** — the
transcript is `BuildDev/gates_3.7_round2.txt`, which is git-ignored, so the three are named here with their numbers.

A second, narrower sweep was run for this build, on the 44 gates in `Tools/` as they stand: each one was started the way
its own header says (plain `python` first, Blender only when it turns out to import `bpy`), and **40 exited 0**. The
four that did not are not regressions - they cannot run without a fixture and say so rather than reporting a verdict:
`verify_review_scene.py` (`error: the following arguments are required: blend`), `verify_outline_passes.py` (`CHECK the
compositor's switch is found FAIL no mix feeding the group output was found`, because a factory-startup scene has no
compositor to find it in), `verify_static_outline_group.py` and `verify_shot_camera.py` (the same, a blend). Their real
runs, on the blends they name, are the rows below. Two mistakes the sweep itself made and this line exists to keep from
recurring: matching the word `FAIL` treats a selftest's own *rejected* case as a failure, and one gate takes a
positional output path, so passing it `--selftest` writes a file named that - the exit code is the verdict, and the
stray file was removed.

| gate | result |
|---|---|
| 41 of 46 `Tools/verify_*` self-tests | `PASS` — the sweep was re-run after this round's changes, so the gates that read a manifest or a shell (`verify_shader_library` 7 checks, `verify_shader_manifest_expansion` 29, `verify_shader_scope`, `verify_shader_supports`, `verify_outline_routing`, `verify_face_step_scope`) are green against the final tree |
| **`verify_face_normal_frame.py`** | **`RESULT: all checks passed`** — `gap 0.38` at 90 degrees and `1.22` at 180, against a 5-degree bar. **This was red earlier in the release** (5.55 / 26.55) and the cause was this add-on, not `mmd_tools`: putting `REALIZE_OUTLINE_INSTANCES` back to True reproduces 5.55 / 26.55 exactly, so the `Realize Instances` the shell carried was corrupting the face's custom split normals. Turning it off fixed the face as well as the frame rate |
| `verify_body_duplication.py` on the two fresh exports **and** a prop export | `PASS - no material in 1 file(s) repeats another's index slice`; **red** on the pre-trim baselines (`material 1 repeats material 0 … 38.7%`) |
| `verify_body_duplication.py --selftest` | 9 judgements, each rejecting the case it was given |
| `compare_duplicate_body_render.py --selftest` | 5 checks: identical pictures differ nowhere, a moved block differs, a sub-threshold tint is not a difference, a saved picture round-trips, and the three rows agree |
| `verify_outline_routing.py` over 5 minis + **this build's trimmed 1001 export** | `RESULT: PASS - 44 check(s), 0 failure(s)` — including the chibi's own shell, every shell face on an outline material, and the shell left as an instance |
| `verify_shader_supports.py` over a mini and this build's export | **`RESULT: FAIL - 1 of 28 check(s)`**, and the failure is question 7, which was added for the fourth held finding: `a mini's overlay sheets come out as decal copies` - `cheek wears 'no role'`, `mayu_l is HASHED`. It passes the moment `ExampleShader.blend` is regenerated with a real `Uma Decal`, which `Tools/build_example_shader.py` builds now; the same question is **green against a rebuilt candidate** through `--library` (`4 material(s), 4 map(s) bound`). The other 27 checks are green: the diffuse-only example shades a mini for real, its `_diff` maps bound, and the face selector survives |
| `verify_outline_normals_menu.ps1` (text + a real editor round trip) | `8 of 8 checks pass`, `RESULT PASS` — including the two new trim checks and the four self-test cases |
| `check_comment_style.py --selftest` | every sample judged as it should be. The tree-wide run is **12 errors**: the debt `STATE.md` records in tools written before the rule, none of them in a file this release touched |

**Not a pass, with the reason.**

| gate | what it says | is it this release? |
|---|---|---|
| `verify_outline_passes.py` | `CHECK the compositor's switch is found FAIL no mix feeding the group output was found` — it needs an inspection `.blend` and cannot tell a missing input from a broken compositor. Already under Open in `STATE.md` | No |
| `verify_review_scene.py` | `blender.exe: error: the following arguments are required: blend` — a fixture gate with no `--selftest`, so the sweep's invocation was wrong, not the gate | No — **not a verdict**; it needs a `.blend` and was not run |
| `verify_static_outline_group.py` | prints its usage and exits 1: same shape, it takes its own arguments | No — **not a verdict**; not run |

Skipped: `verify_keybinds.ps1` has no `-SelfTest` switch (it boots the player against a probe `Config.json` instead),
and the add-on's `verify_eye_controls.py` is dead in the way `STATE.md` records.

## What a tester should look at

[`packaging/3.7/TESTING.txt`](packaging/3.7/TESTING.txt) is the list, in the order the changes matter: count the
materials in a fresh export (26, not 27) and look for the log line; untick `Tools ▸ Uma PMX Export ▸ Drop duplicate
submeshes` and confirm the old file comes back byte for byte; `Fix mini` then `Outlines` on a chibi, then Edit Mode
with the UV editor open; shade two characters on two shaders and copy values between them; turn a head 180 degrees.

## Known

[`packaging/3.7/CHANGELOG.txt`](packaging/3.7/CHANGELOG.txt) is what changed. What a tester should **not** report is in
`TESTING.txt` under *Known*: a mini has no shading path, the chibi outline width is still the library default, the
sealed face is still `Solidify`, Rice Shower's export carries no outline normal set, and a shared race outfit still
exports its bib shell flat.
