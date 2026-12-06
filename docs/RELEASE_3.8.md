# AgemaViewer 3.8

Released 6 December 2026, paired with the Blender add-on **2.43.0**. Published as
<https://github.com/SexyRocketMan/UmaViewer-PMX-Export-Patch/releases/tag/v3.8>, with the add-on at
<https://github.com/SexyRocketMan/uma_addon_agemasen/releases/tag/v2.43.0>. The player half of this release is its art; the
substance is the add-on's shading system, whose notes are `docs/RELEASE_2.43.0.md` in `../uma_addon_agemasen`.

| | |
|---|---|
| file | `BuildDev/AgemaViewer-3.8-win64.zip` (50,467,823 B, 48.1 MB) |
| sha256 | `161159C4D883210D0B3FA5F23AC486B7146D1DE3471CB621E70FE6DFBFFD465B` |
| version | `bundleVersion` **3.8** - in Settings, in the log, in every exported PMX's model comment and every saved pose |
| files | `AgemaViewer.exe`, `AgemaViewer_Data/`, `MonoBleedingEdge/`, `Poses/`, `translations_en.json`, `UnityCrashHandler64.exe`, `UnityPlayer.dll`, `CHANGELOG.txt`, `TESTING.txt`, `CLI-EXAMPLES.txt` — **no `Config.json`** |
| add-on | `BuildDev/uma_addon-2.43.0.zip` (7,310,488 B, sha256 `87E8350C3D0800F0…2BCA3F26B`) |
| change list | [`packaging/3.8/CHANGELOG.txt`](packaging/3.8/CHANGELOG.txt) |
| what to test | [`packaging/3.8/TESTING.txt`](packaging/3.8/TESTING.txt) |

`BuildDev/` is git-ignored, so neither archive is in the repository: the commands below reproduce them.

## Build

```powershell
# viewer
& "C:\Program Files\Unity\Hub\Editor\2022.3.62f1\Editor\Unity.exe" -batchmode -quit `
    -projectPath . -executeMethod UmaBuildPlayer.BuildWindows `
    -umaBuildOut BuildDev\uma-3.8 -logFile BuildDev\build_3.8.log

# package: Config.json left out, Poses/ + translations_en.json added, the two documents from docs/packaging/3.8/
robocopy BuildDev\uma-3.8 BuildDev\package-3.8 /E
Remove-Item BuildDev\package-3.8\Config.json
Copy-Item -Recurse Poses BuildDev\package-3.8 ; Copy-Item translations_en.json BuildDev\package-3.8
Copy-Item docs\packaging\3.8\CHANGELOG.txt, docs\packaging\3.8\TESTING.txt BuildDev\package-3.8
Compress-Archive -Path BuildDev\package-3.8\* -DestinationPath BuildDev\AgemaViewer-3.8-win64.zip

# add-on, staged from the committed tree so nothing in it is uncommitted
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.43.0
# drop docs/, __pycache__, *.blend1, *.bak, then:
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.43.0 --output-dir BuildDev
& "…\blender.exe" --factory-startup --command extension validate BuildDev\uma_addon-2.43.0.zip
```

The package is 192 files. `Config.json` is left out so each user's first start creates one with their own game folder —
the build script copies the *builder's*, which carries paths that exist on nobody else's machine.

## Install-tested

Both archives were extracted/installed into an empty place and used from **there**, never from the build output.

| what | result |
|---|---|
| viewer: `Config.json` in the archive | **no** — created beside the exe on first start (21,491 B in the extracted copy) |
| viewer: `--about` from the extracted copy | `[AgemaViewer] command line mode: 2 argument(s), AgemaViewer 3.8`, then `[UmaHeadlessExport] UmaViewer headless CLI, 2022.3.62f1, 84 flag(s)` |
| viewer: export 1001 costume 00 through the extracted player | 5,965,867 B; **26 materials, 50,283 indices**, 14,492 vertices, 437 bones, 205 morphs — the same counts as 3.7 |
| viewer: that export through the gate | `verify_body_duplication.py` → `RESULT: PASS - no material in 1 file(s) repeats another's index slice` |
| viewer: what the default export is called | `special_week_スペシャルドリーマー.pmx` beside the executable — the uma and the costume, not `1001_00.pmx` |
| viewer: `--char 1001 --all-costumes --out <folder>` | four files, one per costume: `special_week_スペシャルドリーマー`, `…ほっぴん_ビタミンハート`, `…日之本一の総大将`, `…私服_スペシャルウィーク`; the log counts `[3/4] …` per model and ends `batch: 4 model(s) written, 0 failed, 23 MB` |
| add-on: `blender --command extension validate` on the archive | `Success parsing TOML`, `version = "2.43.0"` |
| add-on: what the archive carries | 73 entries; the four libraries (`Umashaders-0.2.6`, `SporkShaders`, `ExampleShader`, `Umashaders.blend` with the reference outline), all three TOML manifests, and the shared interface |

## Gates

Run against this tree. The red ones are listed with what they are, because a release whose notes claim all-green is a
release nobody checked.

| gate | result |
|---|---|
| `verify_setting_derivation.py --interfaces` | **PASS - 65 checks**: the panel is 28 rows for Looper and 14 for Spork, every key, label, section, tooltip and default as recorded |
| `verify_setting_derivation.py --selftest` | all rules held, including the two the merged multi-group interface needs |
| `verify_manifest_guide.py` (+ `--selftest`) | **PASS - 5 checks**; the guide's own examples load through the loader and each check goes red on a broken copy |
| `verify_manifest_directory.py` | **PASS - 13 checks** |
| `verify_shader_library.py` | **PASS - 7 checks** |
| `verify_shader_manifest_expansion.py` | **PASS - 14 checks** |
| `verify_shader_roles.py` | **PASS** - a copy answers only for the shader it was made from |
| `verify_shading_settings.py` | **PASS - 4 checks** |
| `verify_shader_supports.py --selftest` | all judgements rejected the case they were given |
| `verify_shader_scope.py` | **FAIL - 10 of 33**, unchanged from the pre-rework tree (verified against HEAD): the decal's own `UMA Spin`/`UMA Tear Scroll` animation drivers are counted as setting drivers, and `spork_base` reaches no copy. Not from this cycle |
| `verify_decals.py` | 3 render checks were already red; the run needs its own arguments |
| `verify_two_copies.py` | prints its per-check lines, no `RESULT` line |
| `verify_spork_library.py`, `verify_brows.py` | broken tools, not gates: the first opens `shaders/SporkShaders.blend`, which moved into `spork-1.0/`; the second loses its model argument to Blender's own flags |
| `verify_static_outline_group.py`, `verify_outline_cutout.py`, `verify_outline_routing.py` | need mini models or `--selftest`; run before publishing the outline behaviour |

## First runs, and the noise that buried them

A reported first-run failure - no models written, a log full of exceptions - turned out to be two separate things, and
both are fixed.

**The exceptions were real and ran on every run, not only the first.** The log kept no stack traces, so they said
nothing; with traces on, the top of each was a viewer component dereferencing what a headless run had switched off:
CameraOrbit.Update once a frame (its camera-settings reference is the user interface's, and every canvas is off) and
UmaViewerGlobalShader.FixedUpdate once a fixed step (it reads Camera.main, and every camera is off). The orbit
controller is now shut down with the cameras, and the global shader update returns when there is no camera. Measured on a
fresh extraction with no Config.json: **971 exceptions in one 40-second run before, 0 after**, with the same four
models written.

**A first run needed to say what it was waiting for.** It now prints a heartbeat while the viewer starts -
"starting the viewer: 5s, 360456 asset(s), 497 shader(s)" - and, if the boot never produces an asset index, it fails with
the reason and the folder it was given rather than writing nothing. Each run keeps the previous log as
`logs/AgemaViewer-cli.prev.log`: the log used to be rewritten in place, which is exactly why the first failure left no
evidence to read.
## The command line hands the shell back

A run borrows the console of the shell that started it in order to print there, and it now gives that console back
(FreeConsole) and closes its log before quitting - a process that stays attached to a borrowed console can leave the
shell waiting on something that already looks closed, which is what a reported "the app closes but the prompt never
returns" is. Behind the quit there is a watchdog: three seconds, then Environment.Exit(code), so a shutdown that stalls
cannot leave a process the shell will wait on for ever. Verified: a run finishes in 16 s, the log's last line is OK, and
no AgemaViewer process is left behind.

CLI-EXAMPLES.txt ships beside the executable for the same reason the log does - a user should not have to read
`--help` to find out how to dump a character: one line per command, plain language, from a single export through every
character to a browser-shaped dump, plus where the log is and what to do when the first run says it cannot find the game.
## The command line, polished

Two things a user met on the command line were answered here.

**Exports are named after the model.** `--char 1001 --costume 00` writes `special_week_スペシャルドリーマー.pmx`
instead of `1001_00.pmx`, and a batch writes one named file per costume. It is the name the in-app save dialog always
suggested, with the ids kept as the fallback where a name is missing and the costume id appended when two costumes share
a name. `--out` is untouched: an explicit path is written exactly as given. A batch skips what is already on disk *by
name*, so a folder written by the previous build under id names is written again rather than skipped.

**A run says what it is doing.** The loading panel - the one the boot sequence already drives - now follows the work:
`[3/4] special_week_ほっぴん_ビタミンハート (スペシャルウィーク)`, and it is taken down on every exit path. The same
line goes to the log, so a headless run reads the same way. `--help`, `--about` and the `--list-*` flags never
touch it: `--help` prints and exits after Unity's own 4.4 s engine start without booting the viewer, while the
listings do boot it (measured, 10.9 s) because the ids come from the loaded manifest.
## Measurements this release rests on

* **The panel is the shader's interface.** 1001/00 shaded through Looper: 28 rows, 302 drivers (205 body, 12 eye, 85
  decal), 28 of 28 keys on the root, `verify()` 136 checked 0 wrong. Spork: 14 rows, 129 drivers, 59 checked 0 wrong.
* **The values survive a Blender without the add-on.** Loose Custom Properties on the character's root; a container was
  built, measured reading 0 in that Blender, and reverted (`SETTING_DERIVATION.md`).
* **The cutout is the intended difference from upstream's outline.** Same thickness where both draw (median run 4 px,
  21,228 of our 22,501 ink pixels inside upstream's); upstream inks 12,405 pixels we do not on Curran Chan 1038/26
  because it has no cutout. `Tools/compare_upstream_outline.py` reproduces it.
* **The driver counts are the re-exported fixture's.** `HeadlessExports/1001_00.pmx` was overwritten by a tool that
  takes an output path and re-exported with the current exporter (5,968,699 B), which changed the slot list: 205 body
  drivers where the older export had 246. Documented in `SETTING_DERIVATION.md`.
