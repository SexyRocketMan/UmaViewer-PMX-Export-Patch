# Handoff: the shader scope rework is done - the release is what is left

The previous note (`HANDOFF_SHADER_SCOPE.md`) asked for a gate, then the panel, then the release. The gate and the
panel are in; what is left is the release, and it needs a **new version number for the add-on** because `2.41.0` is
already built and install-tested.

| | |
|---|---|
| viewer | `4755fec5`, `bundleVersion` **3.6-dev.4** (still no build this session) |
| add-on | `6fb84f0`, manifest **2.41.0** - and 2.41.0 is the shipped zip, so the release wants **2.42.0** |
| both trees | clean apart from the four known loose viewer files **and the add-on's two `.blend`s, which are the repository owner's own uncommitted work** - see *Do not touch* in the previous handoff, still true |

## The next task

**The release**, in the order `AGENTS.md` gives: bump `bundleVersion` and the add-on manifest, run every gate
(`Tools/verify_*.py --selftest` and the Blender halves), build both archives, install-test each in an empty folder,
write `docs/RELEASE_3.6_DEV_5.md` and the add-on's `docs/RELEASE_2.42.0.md`, and update `docs/STATE.md` - it does not
carry the per-character shader values or the reworked panel yet, because no build has shipped them.

## What landed, and the numbers not to re-derive

| change | commits | proof |
|---|---|---|
| the gate the rework needed, from three characters to four | viewer `7828a992` | `Tools/verify_shader_scope.py`: **32 checks**, `--selftest` 32 more; red on the pre-fix add-on 8 of 32 |
| the driver a build writes is visible to the build that wrote it | add-on `9d6a934` | signature check 0 of 257 -> **257 of 257**, and `status()` `baked` -> `driven` (49 of 49 on the Spork character) |
| a copy stays on its shader, and copies its own key list | add-on `9d6a934` | `copy to selected` no longer targets another shader; a stale table copied **2 of 27** values before, 27 after |
| the panel shows the selected uma's rows and nothing else | add-on `6fb84f0`, viewer `4755fec5` | `Tools/verify_eye_panel.py`: **21 checks**, red on the panel it replaces on 12 of them |
| the sun stops carrying the settings | add-on `e9ef599`, viewer `38b55377` | `verify_shader_scope.py` question 8: **37 settings on the sun before, 0 now**, and `hook` removes a planted set (27) and says so. A character is seeded from her own copies' sockets instead, and the 33-check run is green |

The last one changes what a character starts from: **the copies `Shading` makes for her**, read off their own
sockets, not a value accumulated anywhere else. Nothing is shared between characters, so a second Shading run cannot
redefine the first character's look.

Both earlier gates stay green: `verify_shader_scope.py` 32, and `verify_shader_supports.py` / 
`verify_shader_manifest_expansion.py` selftests.

## Two defects found on the way, both worth knowing before the next shader change

* **`_is_our_driver` recognised only `SCRIPTED` curves.** It is the signature the panel counts drivers with, and the
  per-character values are written as `AVERAGE` over one property, so a driven character read as `baked`. Any future
  change to how a driver is written has to move that function with it - `verify_shader_scope.py` fails when it does
  not, which is why the check requires a non-zero count rather than only "every driver is one variable".
* **The settings table is module-global** (`use_table`), rebound at each entry point, and a button that reads a value
  without pointing it first reads whatever the last draw left. `_run_copy` does point it now. Anything new that reads
  `SETTING_BY_KEY`/`KEYS` has to be one of the entry points or call `operator_table`.
* **A control on a datablock nothing reads is the house failure**, and it happened twice here: the panel's global
  block, and then the sun's copy of every setting. Both looked live - a number you could move - and neither had a
  reader. A new value store is worth a gate question that names its reader, not just its contents.

## Open, unchanged or newly found

* **`Tools/verify_eye_controls.py` is dead and was before this work**: it reads `eye.node_tree.nodes["Value"]` (`:156`)
  where the library's node is `Cry Switch` (socket `Value`), so it raises `KeyError` on any model including the
  `1001_nostream.pmx` its header names, and writes no report. Recorded in `docs/REGRESSIONS.md` under Open with the
  one-line repair it needs - and the four checks behind it have not run since.
* **`verify_shader_library.py --selftest` needs Blender** (`import bpy` at module level), so it cannot be part of a
  no-Blender gate sweep.
* Everything in the previous handoff's *Traps worth carrying forward* still applies, in particular: **a user's
  `.blend` in a working tree is theirs** - `Umashaders.blend` and `ExampleShader.blend` are modified on purpose.
