# Handoff — after 3.8 / add-on 2.43.0

State at the time of writing: **both releases are published**, both default branches carry the released history, and the
gates that matter are green. This page is what a fresh session needs that `docs/STATE.md` does not spell out.

## Where things stand

| | |
|---|---|
| viewer | 3.8, tag `v3.8` on `64539518`, `master` at `0cec7095` |
| add-on | 2.43.0, tag `v2.43.0` on `e046149`, `main` at `259ce03` |
| working trees | clean except `Assets/TextMesh Pro/…/dynamic01 SDF 1.asset` (Unity regenerates it) and the scratch probes `Tools/arrange_nodes.py`, `probe_aov_api*.py` |
| detail | [`../STATE.md`](../STATE.md) is the current-state page; [`../MANIFEST_FORMAT.md`](../MANIFEST_FORMAT.md) the shader format; [`../SETTING_DERIVATION.md`](../SETTING_DERIVATION.md) the panel mechanism |

The add-on's `main` was moved onto the release branch (its old tip `7b62dc0` shares no history and is still reachable by
SHA and as the local branch `pre-remote-snapshot`). The viewer's `master` fast-forwarded.

## Open work, in order

1. **The add-on install pass has never been run on a clean Blender.** Steps 1–13 of
   [`../packaging/3.8/TESTING.txt`](../packaging/3.8/TESTING.txt): install the zip, shade a full-size model, move a
   slider, press Outlines, disable the add-on and render again. Both release documents say it is owed. This is the one
   thing that could still turn up a defect in what shipped.
2. **`verify_shader_scope.py` is red on 10 of 33** and has been since before the manifest rework. Two causes, both named
   in [`../REGRESSIONS.md`](../REGRESSIONS.md): the decal's own `UMA Spin`/`UMA Tear Scroll` animation drivers are counted
   as setting drivers, and `spork_base` is derived but cannot be driven on any copy.
3. **`--list-chars` and `--list-props` boot the viewer to answer** (measured 10.9 s against 4.4 s for `--help`). The ids
   come from the loaded manifest, so making listings answer without play mode is a contained change and would make
   scripting much cheaper, and settles whether a CLI wrapper is needed at all — the CLI already has
   `--all-chars`, `--all-costumes`, `--scan-props --scan-export`, `--dump-models` and `CLI-EXAMPLES.txt`.
4. **Two gate tools are broken for environmental reasons**, recorded rather than repaired: `verify_spork_library.py`
   opens `shaders/SporkShaders.blend`, which moved into `spork-1.0/`, and `verify_brows.py` loses its model argument to
   Blender's own flags.
5. **`fallback/*` and `pre-remote-snapshot` local branches in the add-on** are archaeology. Keep or delete; nothing
   depends on them.

## Traps that cost time here

* **Gate argument order.** `verify_two_copies.py`, `verify_face_rig.py` and `verify_decals.py` take an **output file
  first**, then the model. Passing a model alone makes them write over it — that destroyed `HeadlessExports/1001_00.pmx`
  twice. A pristine copy is at `BuildDev/fixtures/1001_00.pmx`; re-export with
  `./Tools/headless_export.ps1 -Char 1001 -Costume 00 -Out HeadlessExports/1001_00.pmx`.
* **`| Select-Object -First N` kills a Blender run** before a script with side effects writes its output. Redirect to a
  file and read the tail instead.
* **`[System.IO.File]::…` resolves against the process working directory**, not PowerShell's location. Use absolute
  paths in any scripted edit, and remember it writes a file when it cannot read one.
* **`release.py --check` is a pre-publish gate.** Once a tag exists it fails with "the tag does not exist yet"; verify a
  doc's hash against the archive directly after publishing.
* **Publishing needs the branch pushed.** `gh release create --target <sha>` rejects a commit GitHub has never seen.
* **One Unity instance at a time**, and Unity batch builds hold the project lock.
* **A CLI run borrows the console** it was started from; anything that changes exit paths must keep
  `CliConsole.Shutdown()` and the watchdog in `CliHost.Exit` in place, or the shell never gets its prompt back.

## Measuring, in this repository

* The panel is pinned row by row in `Tools/shader_panel_baselines.json`; re-record only when the panel is *meant* to
  change, and read the diff: `blender --background --factory-startup --python Tools/probe_setting_derivation.py --
  --baseline Tools/shader_panel_baselines.json`.
* Derivation against the shipped libraries:
  `Tools/probe_setting_derivation.py --dump <file>` then `verify_setting_derivation.py --interfaces <file>`.
* `HeadlessExports/1001_00.pmx` is a **re-export**, not the original export, which is why the driver counts in
  `SETTING_DERIVATION.md` differ from the 3.7 figures.
* Outline behaviour is compared against upstream's graph with `Tools/compare_upstream_outline.py`; the difference it
  shows is the cutout, and that is intended.
