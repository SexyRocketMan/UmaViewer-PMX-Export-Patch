# Where things stand

The current state of the two repositories, the shipped builds, and what is open. One page; each entry points at the
document that carries the detail.

Last updated with the 3.6-dev.3 build.

## The two repositories

| repository | branch | state |
|---|---|---|
| `UmaViewer-PMX-Export-Patch` (this checkout) | `shading/remove-wet-dirt` | viewer + exporter, `bundleVersion` **3.6-dev.3**, built and install-tested |
| `../uma_addon_agemasen` | `shading/outline-cutout-wip` | Blender add-on, `blender_manifest.toml` **2.40.0**, built and install-tested |

The add-on is symlinked into Blender (`extensions/user_default/uma_addon` -> the repository), so Blender runs the
working tree. Several `Tools/verify_*` in this repository test that repository rather than this one.

## Shipped

| artifact | where | notes |
|---|---|---|
| `AgemaViewer-3.6-dev.3-win64.zip` | `BuildDev/` (git-ignored) | `docs/RELEASE_3.6_DEV_3.md` — command, sha256, gates, what to test |
| `uma_addon-2.40.0.zip` | `BuildDev/` (git-ignored) | `docs/RELEASE_2.40.0.md` in the add-on repository |

## What works, and where it is written down

| area | state | document |
|---|---|---|
| outline shell cut per material, no shell over a blended part | works; 24,203 faces cut on 1038/26 | add-on `docs/OUTLINES.md` |
| the shell and its material out of one append | works; 47 -> 46 materials | add-on `docs/OUTLINES.md` |
| the shell on the face piece as well as the body | works; 2,224 faces, the jaw line | add-on `docs/OUTLINES.md` |
| depth offset 0 / thickness 0.1 defaults | works, on the per-character group copy | add-on `docs/OUTLINES.md` |
| the outline AOV (`uma.setup_outline_aov`) | works; writes the pass, leaves the compositor | `docs/OUTLINES.md` is the add-on's; gate `verify_outline_aov.py` |
| the outline normal set in `UV4` | works; median 0 deg to the mesh normals on the body, 33 deg on the face, continuous across 459 hard-edge splits | add-on `docs/OUTLINES.md`, probes `probe_outline_normals_vs_geometry.py`, `probe_outline_mechanism_ab.py` |
| Morphs panel: one family at a time behind a dropdown | works; 207 keys over 7 families on 1001 | add-on `operators/MorphFamilies.py`, `docs/RELEASE_2.40.0.md` |
| Model info panel | works; 0.017 ms per redraw, three rows | add-on `operators/ModelInfo.py` |
| material sharing | **parked**, off by default; measured and gated | add-on `docs/OUTLINES.md`, gate `verify_shared_materials.py` |
| export metadata (version, settings, morph naming) | written and read back | `docs/PMX_EXTENSIONS.md`, `docs/TEST_MATRIX.md` |
| the Model tab's **Outline normal set (UV4)** row | works; 11 controls assigned, 4 handlers wired | gate `Tools/verify_settings_rows.py`, `Assets/Editor/WireOutlineNormalsRow.cs` |
| tooltips and code comments | two sentences, no measurements, no history; 14 narrative errors -> 0 on the five add-on modules | `AGENTS.md` "What a comment is for", gate `Tools/check_comment_style.py` |
| testing a spread of exports headlessly | `Tools/export_fleet.ps1` + `verify_export_matrix.py` | `docs/TEST_MATRIX.md` |

## Open

* **The face reads lighter in Blender than in the viewer** on the `Alpha*` parts (the lace veil). The game's `Alpha*`
  shader family against `Uma Shader`; the outline no longer fills it.
* **Rice Shower (1030) exports a thin outline**: her file carries no `UV4`, so the shell falls back to the mesh's own
  normals. The cutout also marks 21,214 of her faces and nobody has yet said whether that is right for her costume.
  Re-export answers the first half.
* **`verify_outline_passes.py` needs an inspection `.blend`** and reports "no mix feeding the group output was found"
  without one. It cannot tell a missing input from a broken compositor.
* **Comment style debt**: `Tools/check_comment_style.py` reports 13 errors in viewer tools written before the rule in
  `AGENTS.md`, and two over-long module-level blocks in the add-on's `Umashader.py`. The add-on's tooltips and the five
  operator modules it was measured on are at 0. New code must pass it.
* **The add-on's tooltips are only dry in the modules that were rewritten.** `operators/RigifyChains.py` (200
  descriptions), `FaceNormals.py` (60), `RigOptions.py` (34), `FaceRig.py` (34), `SkirtMasterPlain.py` (29),
  `AddonUninstall.py` (18) and `CollapseRig.py` (13) still carry engineering notes in tooltips, and `Physics.py` has no
  descriptions at all - the ear, bust and tail toggles have never had one.
* **The bundled merge order**: a merge of blended materials changes the picture by 786 pixels (draw order). That is
  why the sharing switch is parked with the blended half off.
* **The add-on's deprecation of the Pumpkin Rig toolchain and the face rig** is scoped but not done - the toolchain
  carries fixes the MMR controller depends on, so it wants its own pass.
* **No same-camera comparison against the game's own render** for the two outline mechanisms yet. The pieces exist
  (`Tools/capture_outline_views.ps1`, `compare_outline_renders.py`); the measurement has not been run since the
  direction-only work.
* **`ApplyOutlines` shells every selected mesh**, where upstream built on the active object alone. With the body and
  the face piece selected that puts a shell on both - intended now, but the behaviour differs from upstream and is
  undocumented outside this line.

## Earlier handoffs

`docs/HANDOFF_OUTLINE_MATERIALS.md` describes the state at 3.6-dev.2 / add-on 2.38.0 and is superseded by this page
for anything it states about the repositories being clean or the material counts. `docs/archive/` is session history
and goes stale - never cite it as current.
