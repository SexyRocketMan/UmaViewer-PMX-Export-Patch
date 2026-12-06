# AgemaViewer 3.8

I haven't done releases here in a while, so I'll note down all the major changes I remember since last one:
* Added quick scrolling in menus using the arrow keys, hotkeys for export (E), autorecord (A). Keybinds exposed in the config file
* Added an option to export the morphs from the extra section that were missing before (manga eyes, tears, blush)
* Added an option to export extra texture sets (wet textures and the dirt overlay)
* Fixed an export bug for scenes containing geometry with corrupted normals
* Fixed a head jerking motion recorded into the vmd
* Previously missing prop paths (toon_prop and rich_prop) made reachable in the props menu
* Voicelines use the transcription as the name, display the transcription as subtitles and export it as metadata inside the mp3 files
* Added an option to export the outline normals into the uv4 channel of the pmx model
* Fixed a bug with the exported body mesh duplicate - present since umaviewer
* Cli mode updated, added a small guide on running asset dumps next to the shipped binary (CLI-EXAMPLES.txt)
<img width="3064" height="3448" alt="__silence_suzuka_and_special_week_umamusume_drawn_by_hong_kirin__f764550047fdd2deb87a69e0f8b70393" src="https://github.com/user-attachments/assets/6e8a3a6e-6d13-4172-a88e-cae265fb7896" />

---

The release record.

| | |
|---|---|
| release | <https://github.com/SexyRocketMan/UmaViewer-PMX-Export-Patch/releases/tag/v3.8> |
| archive | `BuildDev/AgemaViewer-3.8-win64.zip` (50,464,874 B) |
| sha256 | `6ACD92D8D817534B24CB3EF76334CA5EFCBAB37F0D5C20D103267A15CD3BBDF0` |
| version | `bundleVersion` 3.8 — Settings, the log, every exported PMX's model comment, every saved pose |
| contents | `AgemaViewer.exe`, `AgemaViewer_Data/`, `MonoBleedingEdge/`, `Poses/`, `translations_en.json`, `UnityCrashHandler64.exe`, `UnityPlayer.dll`, `CHANGELOG.txt`, `TESTING.txt`, `CLI-EXAMPLES.txt`. No `Config.json` |
| add-on | `uma_addon-2.43.0.zip` (7,310,488 B, sha256 `87E8350C3D0800F0…2BCA3F26B`) |
| change list | [`packaging/3.8/CHANGELOG.txt`](packaging/3.8/CHANGELOG.txt) |
| what to test | [`packaging/3.8/TESTING.txt`](packaging/3.8/TESTING.txt) |

`BuildDev/` is git-ignored, so neither archive is in the repository: the commands below reproduce them.

## Changes since 3.7

**Player**

* New splash screen and background art.
* Exports are named after the uma and the costume (`special_week_スペシャルドリーマー.pmx`) instead of `1001_00.pmx`.
  Ids remain the fallback, and a name already taken gets the costume id appended. `--out` is unchanged.

**Command line**

* A run reports what it is doing: a status line and progress bar in the window, the same lines in
  `logs/AgemaViewer-cli.log`, and the previous run kept as `AgemaViewer-cli.prev.log`. The log carries stack traces.
* The boot reports every second (`starting the viewer: 5s, 360456 asset(s), 497 shader(s)`), and a boot that never
  produces an asset index fails naming the folder it was given instead of writing nothing.
* Exceptions per run: 971 → 0. `CameraOrbit` is switched off with the cameras; `UmaViewerGlobalShader` returns when
  there is no camera.
* A run releases the console it borrowed and closes its log before quitting, with a three-second watchdog behind it.
* `CLI-EXAMPLES.txt` ships beside the executable: the common commands, one line each, plus where the log is and what a
  first-run failure means.

**Docs and gates**

* `docs/MANIFEST_FORMAT.md` — the shader manifest format.
* `docs/SETTING_DERIVATION.md` — how the settings panel is derived, and the four value storages measured.
* Four rows added to `docs/REGRESSIONS.md`; derivation, roles, guide and manifest-directory gates added to `Tools/`.
## Build

```powershell
& "C:\Program Files\Unity\Hub\Editor\2022.3.62f1\Editor\Unity.exe" -batchmode -quit `
    -projectPath . -executeMethod UmaBuildPlayer.BuildWindows `
    -umaBuildOut BuildDev\uma-3.8 -logFile BuildDev\build_3.8.log

# package: Config.json left out, Poses/ + translations_en.json added, three documents from docs/packaging/3.8/
robocopy BuildDev\uma-3.8 BuildDev\package-3.8 /E
Remove-Item BuildDev\package-3.8\Config.json
Copy-Item -Recurse Poses BuildDev\package-3.8 ; Copy-Item translations_en.json BuildDev\package-3.8
Copy-Item docs\packaging\3.8\*.txt BuildDev\package-3.8
Compress-Archive -Path BuildDev\package-3.8\* -DestinationPath BuildDev\AgemaViewer-3.8-win64.zip

# add-on, staged from the committed tree
git -C ../uma_addon_agemasen archive HEAD | tar -x -C BuildDev\stage-addon-2.43.0
# drop docs/, __pycache__, *.blend1, *.bak, then:
& "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" --factory-startup `
    --command extension build --source-dir BuildDev\stage-addon-2.43.0 --output-dir BuildDev
& "…\blender.exe" --factory-startup --command extension validate BuildDev\uma_addon-2.43.0.zip
```

## Install test

Extracted into an empty folder and used from there.

| what | result |
|---|---|
| `--about` from the extracted copy | `AgemaViewer 3.8`, 84 flags; `Config.json` created beside the exe |
| `--char 1001 --costume 00` | 5,965,867 B; 26 materials, 50,283 indices, 14,492 vertices, 437 bones, 205 morphs |
| that export through `verify_body_duplication.py` | PASS — no material repeats another's index slice |
| `--char 1032 --all-costumes` | four files, 0 exceptions, `batch: 4 model(s) written, 0 failed, 23 MB`, no process left behind |
| `blender --command extension validate` on the add-on zip | `Success parsing TOML`, `version = "2.43.0"` |

## Gates

| gate | result |
|---|---|
| `verify_setting_derivation.py --interfaces` | PASS, 65 checks (28 Looper rows, 14 Spork) |
| `verify_setting_derivation.py --selftest` | PASS |
| `verify_manifest_guide.py` (+ `--selftest`) | PASS, 5 checks |
| `verify_manifest_directory.py` | PASS, 13 checks |
| `verify_shader_library.py` | PASS, 7 checks |
| `verify_shader_manifest_expansion.py` | PASS, 14 checks |
| `verify_shader_roles.py` | PASS |
| `verify_shading_settings.py` | PASS, 4 checks |
| `verify_shader_supports.py --selftest` | PASS |
| `verify_shader_scope.py` | FAIL, 10 of 33 — unchanged from the pre-rework tree |
| `verify_decals.py` | red on 3 render checks |
| `verify_spork_library.py`, `verify_brows.py` | broken tools: a moved path, and an argument Blender's own flags consume |
| `verify_static_outline_group.py`, `verify_outline_cutout.py`, `verify_outline_routing.py` | need mini models or `--selftest` |

## Known

* `verify_shader_scope.py`'s ten failures predate this release: the decal's own `UMA Spin`/`UMA Tear Scroll` animation
  drivers are counted as setting drivers, and `spork_base` reaches no copy.
* `HeadlessExports/1001_00.pmx` is a re-export, so the driver counts in `SETTING_DERIVATION.md` are that file's.
* The add-on's install pass — steps 1–13 of `packaging/3.8/TESTING.txt`, in a clean Blender — had not been run when
  this release was tagged.
