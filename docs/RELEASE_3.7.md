# AgemaViewer 3.7 — a release

The first full release since 3.5. It pairs with Blender add-on **2.42.0**, which is the half that builds a chibi's
outline from the shader library now, and it ships the one change in this repository that alters what an exported file
*contains*: a surface Unity's mesh carries twice is written once.

| | |
|---|---|
| file | `BuildDev/AgemaViewer-3.7-win64.zip` (51,030,181 B, 48.7 MB) |
| sha256 | `FCFF468DD6B469B0103F3E68C5530B76C6A3A897B765BC18531B3DC15AC437E2` |
| reports as | `AgemaViewer 3.7` — the log (`[AgemaViewer] command line mode: … AgemaViewer 3.7`), the CLI's `--about`, `Config.json`, every saved pose, and the model comment of every exported PMX |
| files | `AgemaViewer.exe`, `AgemaViewer_Data/`, `MonoBleedingEdge/`, `Poses/`, `translations_en.json`, `UnityCrashHandler64.exe`, `UnityPlayer.dll`, `CHANGELOG.txt`, `TESTING.txt` — **no `Config.json`** |
| add-on | `BuildDev/uma_addon-2.42.0.zip` (7,245,337 B, sha256 `198C34621B19C63A1EB1ABDCDB4E64E81E46F090BD20490CF7A5FBC3CA88510C`) — its own release doc is `docs/RELEASE_2.42.0.md` in the add-on repository |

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
* **The face's normal transfer sits below the armature**, which is the order the 2.35.38 fix established; its
  end-to-end turn measurement is **currently outside its own tolerance** — see the red in [Gates](#gates) and Open in
  [`STATE.md`](STATE.md). The order is right and the old defect (97 deg of lag at a half turn) is gone, but a posed
  head's shading still trails its geometry by 26.55 deg at 180 where it used to trail by 0.56. Worth a look on a real
  character before trusting either number.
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

Measured, final build: `[UmaBuildPlayer] result Succeeded, 117 MB, 0 error(s), 58 warning(s), took 22s` and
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
`a5159a5` and nothing in it is uncommitted. **Two `.blend` libraries in that tree carry the owner's work in progress
and are therefore not in this archive** — if that work was meant to ship, it needs its own commit and a rebuild before
this release goes out.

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
| viewer: `Config.json` in the archive | **no** — created beside the exe on first start |
| viewer: `--about` | `[AgemaViewer] command line mode: 4 argument(s), AgemaViewer 3.7` |
| viewer: export 1001 costume 00 | 5,965,867 B; **26 materials, 50,283 indices**, 14,492 vertices, 437 bones, 205 morphs — the same counts as the editor's own export |
| viewer: the trim's log line | `[Export] 'M_Body' submesh 1 repeats submesh 0 index for index over 31791 index/indices - the surface is written once` |
| viewer: the model comment | `Generated by UmaViewer 3.7, Copyright Cygames` |
| viewer: the export through the gate | `verify_body_duplication.py` → `RESULT: PASS` (26 materials, no repeated index slice) |
| viewer: `--screenshot` | a 51,541 B PNG |
| add-on: install into an empty `BLENDER_USER_RESOURCES` profile with only mmd_tools | `STATUS Installed "uma_addon"`, then `63 uma.* operators` from `…\extensions\user_default\uma_addon` — the installed copy, not the working tree |
| add-on: `Fix mini` on `1062_Matikanetannhauser` (a model the port was not developed against) | deleted 50 eye-ring vertices of 50 named and 0 mouth residue, split 1 eye into L/R, added the face selector to 5 materials |
| add-on: `Outlines` on **this build's trimmed** 1001 export | full-size (437 bones), 14,057 faces cut, `Uma Outline v2 [cutout]` built, `realized the shell's instances before the output` |

The add-on half of that last row matters for this release: it is the first time `Outlines` has been run on a PMX with
the duplicate submeshes gone, and the material slots it counts are three fewer than before.

## Gates

Every `Tools/verify_*` was run: `python … --selftest` for the plain ones, `blender --background --factory-startup
--python … -- --selftest` for the ones that import `bpy`. **47 gates ran, 43 passed, 4 did not, 1 skipped** — the full
transcript is `BuildDev/gates_3.7.txt`, which is git-ignored, so the four are named here with their numbers.

| gate | result |
|---|---|
| 43 of 47 `Tools/verify_*` self-tests | `PASS` — the sweep was re-run after the two chibi fixes landed, so the shading-path gates (`verify_face_donor`, `verify_eye_panel`, `verify_shader_scope`, `verify_spork_library`, `verify_two_copies`, `verify_brows`, `verify_export_matrix`) are green with the face step scoped to one model |
| `verify_body_duplication.py` on the two fresh exports **and** a prop export | `PASS - no material in 1 file(s) repeats another's index slice`; **red** on the pre-trim baselines (`material 1 repeats material 0 … 38.7%`) |
| `verify_body_duplication.py --selftest` | 9 judgements, each rejecting the case it was given |
| `compare_duplicate_body_render.py --selftest` | 5 checks: identical pictures differ nowhere, a moved block differs, a sub-threshold tint is not a difference, a saved picture round-trips, and the three rows agree |
| `verify_outline_routing.py` over 5 minis + **this build's trimmed 1001 export** | `RESULT: PASS - 47 check(s), 0 failure(s)` |
| `verify_outline_normals_menu.ps1` (text + a real editor round trip) | `8 of 8 checks pass`, `RESULT PASS` — including the two new trim checks and the four self-test cases |
| `check_comment_style.py --selftest` | every sample judged as it should be. The tree-wide run is **12 errors**: the debt `STATE.md` records in tools written before the rule, none of them in a file this release touched |

**Red, with the numbers.**

| gate | what it says | is it this release? |
|---|---|---|
| `verify_face_normal_frame.py` | `[FAIL] at 90 degrees the shading turns with the geometry - geometry 83.87 deg, shading 89.41 deg, gap 5.55 (tolerance 5.0)` and `at 180 degrees … gap 26.55`. The order it guards is right (transfer at index 1, below the armature, above the shell, on every run), and forcing the transfer back on top still measures 55.19 / 142.05, so the fault it was written for is gone — but the end-to-end turn no longer lands inside its own 5-degree bar, where the fix's record claims 0.17 / 0.56 | **No.** Same gaps on the old `1001_nostream.pmx` fixture and on this build's export (5.55/26.55 against 6.38/34.15), and the gate and the add-on are untouched by this release. Recorded under Open in `STATE.md`; the likely cause is drift in `mmd_tools`' bone handling rather than a change here |
| `verify_outline_passes.py` | `CHECK the compositor's switch is found FAIL no mix feeding the group output was found` — it needs an inspection `.blend` and cannot tell a missing input from a broken compositor. Already under Open in `STATE.md` | No |
| `verify_review_scene.py` | `blender.exe: error: the following arguments are required: blend` — it is a fixture gate with no `--selftest`, so the sweep's invocation was wrong, not the gate | No — **not a verdict**; it needs a `.blend` and was not run |
| `verify_static_outline_group.py` | prints its usage and exits 1: same shape, it takes its own arguments | No — **not a verdict**; not run |

Skipped: `verify_keybinds.ps1` has no `-SelfTest` switch (it boots the player against a probe `Config.json` instead).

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
