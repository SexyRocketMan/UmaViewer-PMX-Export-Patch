# Where things stand

The current state of the two repositories, the shipped builds, and what is open. One page; each entry points at the
document that carries the detail.

Last updated with the 3.8 / add-on 2.43.0 release, which carries everything below. It is the release where the shader
manifest rework landed in full: manifests are TOML in one directory per shader, the loader derives the id and the library
from the folder, and **the settings panel is derived per character from the groups her copies wear**, so a shader states
its controls in its node group and nothing at all in the file.

**What a shader's file says now.** A `role_groups` table lets a role wear a group of its own - or several: Looper's eye
is `eye = ["Cry system", "NodeGroup"]`, cry and tremble on the first graph and the highlight colours on the second. Socket
names are the labels *and* the properties, interface panels are the sections, socket descriptions are the tooltips, and a
promoted socket carries the tooltip and the shipped default it used to state as a row - otherwise it starts at the group's
own `0`. **Looper states no row at all and Spork states two**, the decal names it shares with Looper. Measured on 1001/00:
Looper **28 rows / 302 drivers / `verify()` 136 checked, 0 wrong**, Spork **14 rows / 129 / 59**. The vocabulary is
`uma_types`, `property_prefix`, `shader_group`, `role_materials`, `role_groups`, `bodyparts` with `name_contains`/`role`,
`[[maps]] part = "..."`, `bodypart_sockets` and `model_map_nodes`; no legacy spellings are carried, because nothing
shipped while the format was being reworked. The values are loose Custom Properties, and **that is settled**: three other
storages were measured against a file opened with the add-on disabled and each loses something a user needs.
[`MANIFEST_FORMAT.md`](MANIFEST_FORMAT.md) is the format, [`SETTING_DERIVATION.md`](SETTING_DERIVATION.md) the mechanism
and the numbers, and [`archive/HANDOFF_SHADER_MANIFEST_REWORK.md`](archive/HANDOFF_SHADER_MANIFEST_REWORK.md) the order it
was done in with the traps that cost time.

## The two repositories

| repository | branch | state |
|---|---|---|
| `UmaViewer-PMX-Export-Patch` (this checkout) | `shading/remove-wet-dirt`, merged into **`master`** | viewer + exporter, `bundleVersion` **3.8**, released as tag `v3.8` (`docs/RELEASE_3.8.md`) |
| `../uma_addon_agemasen` | `shading/outline-cutout-wip`, merged into **`main`** | Blender add-on, `blender_manifest.toml` **2.43.0** in both manifests, released as tag `v2.43.0` (`docs/RELEASE_2.43.0.md`) |

**Both default branches carry the released history from 3.8 / 2.43.0 on.** The viewer's `master` fast-forwarded to
`shading/remove-wet-dirt`. The add-on's `main` was moved onto `shading/outline-cutout-wip`, because its only other
commit (`7b62dc0`, "Initial after the forward port…", 19 September) shares no history with this work - it stays reachable
by that SHA. Tags `v3.8` and `v2.43.0` point at commits on those branches.

The add-on is symlinked into Blender (`extensions/user_default/uma_addon` -> the repository), so Blender runs the
working tree. Several `Tools/verify_*` in this repository test that repository rather than this one.

## Shipped

| artifact | where | notes |
|---|---|---|
| `AgemaViewer-3.8-win64.zip` | `BuildDev/` (git-ignored), published as tag **v3.8** | `docs/RELEASE_3.7.md` — command, sha256 (`FCC2BB17…86C557`), gates, install test. 51,059,115 B. **This is the build that writes an exported surface once**, and the one the four held findings were closed for: its own export of 1001 costume 00 reads 26 materials and 50,283 indices, and `verify_body_duplication.py` passes on it |
| `uma_addon-2.42.0.zip` | `BuildDev/` (git-ignored) | `docs/RELEASE_2.42.0.md` in the add-on repository — `4187325E…6C97`, 7,259,749 B. A chibi wears its own `Solidify` shell again and `Fix mini` survives a shaded neighbour; `Uma Outline v2` is the full-size shell, with its instances realized (the 5.3 Edit Mode crash). Staged from commit `58baec6`, so **both `.blend` libraries are in it**: the example library's `Uma Decal` is a material now, which is what makes a mini's cheek, brows and mouth shade as decal copies |
| `AgemaViewer-3.6-dev.4-win64.zip` | `BuildDev/` (git-ignored) | `docs/RELEASE_3.6_DEV_4.md` — the previous build, `D352B9CA…C974`. Superseded by 3.7 |
| `uma_addon-2.41.0.zip` | `BuildDev/` (git-ignored) | `docs/RELEASE_2.41.0.md` — `9D719EB2…FA75`, the chibi set and the rebuilt outline group |


## What works, and where it is written down

| area | state | document |
|---|---|---|
| **a surface the mesh carries twice** | **trimmed since 3.7**; 1001/00 27 -> 26 materials and 82,074 -> 50,283 indices, 1038/26 33 -> 30 and 91,845 -> 57,159, vertices/bones/morphs unchanged, and `-NoDropDuplicates` reproduces the old file byte for byte. The Blender picture changes by 0.17% / 0.08% of a frame, all of it the importer's `BLENDED` promotion of the second copy, and 0 pixels once that is equalised | `docs/BODY_MESH_DUPLICATION.md`, gate `Tools/verify_body_duplication.py` |
| outline shell cut per material, no shell over a blended part | works; 24,203 faces cut on 1038/26 | add-on `docs/OUTLINES.md` |
| the shell and its material out of one append | works; 47 -> 46 materials | add-on `docs/OUTLINES.md` |
| the shell on the face piece as well as the body | works; 2,224 faces, the jaw line | add-on `docs/OUTLINES.md` |
| depth offset 0 / thickness 0.1 defaults | works, on the per-character group copy | add-on `docs/OUTLINES.md` |
| the outline AOV (`uma.setup_outline_aov`) | works; writes the pass, leaves the compositor | `docs/OUTLINES.md` is the add-on's; gate `verify_outline_aov.py` |
| the outline normal set in `UV4` | works; median 0 deg to the mesh normals on the body, 33 deg on the face, continuous across 459 hard-edge splits | add-on `docs/OUTLINES.md`, probes `probe_outline_normals_vs_geometry.py`, `probe_outline_mechanism_ab.py` |
| Morphs panel: one family at a time behind a dropdown | works; 207 keys over 7 families on 1001 | add-on `operators/MorphFamilies.py`, `docs/RELEASE_2.40.0.md` |
| Model info panel | works; 0.024 ms per redraw on a mini and 0.041 on a full-size model, five rows - the model's name and its class (`chibi` / `big uma`) among them | add-on `operators/ModelInfo.py` |
| two shaders, one interface | works; `operators/shaders/uma-shader.interface.json` holds what both manifests state identically and each shader names it with `extends`, so a shader file is **47 + 83 + 58 lines** against 982 before, and the prose lives in two `docs/SHADER_*.md` pages. Proved by expansion: each shader unfolds through the real loader to the file it replaced | add-on `docs/SHADER_MANIFEST_SIMPLIFICATION_PROPOSAL.md`, gates `Tools/verify_shader_manifest_expansion.py`, `Tools/split_shader_manifests.py` |
| the settings panel built from the shader's own groups | works, derived **per character** from the groups her copies wear, and **no shipped manifest states a setting**: the panel is the interface - socket names are the labels *and* the properties, interface panels the sections, socket descriptions the tooltips - so Looper is 68 comment-free lines with no row and Spork 83 with two. The values are loose ID properties on her root (`uma_shader_eye_cry`), which is the only shape a Blender **without** the add-on can see, edit and drive - two containers were built and measured and neither survives that test. Looper **26 rows** (two eye colour knobs gone with the eye graph, `Highlight threshold` new), Spork 13; 301 → **294** and 128 drivers, `verify()` 135 → **134** and 63 checked, 0 wrong on 1001/00. Every row that survived the reshape is unchanged in key, order, label, section, tooltip and default, which the baseline gate proved by failing on exactly the two keys that went and the one that arrived. A file holding the old loose `uma_shader_*` properties keeps its values - migrated on the way past | [`SETTING_DERIVATION.md`](SETTING_DERIVATION.md), gates `Tools/verify_setting_derivation.py` (`--selftest`, `--interfaces`), `Tools/verify_shader_roles.py`, `Tools/verify_eye_panel.py`, baseline `Tools/shader_panel_baselines.json`, tools `Tools/promote_role_controls.py`, `Tools/author_interface_panels.py`, `Tools/rename_interface_sockets.py`, add-on `operators/ShaderValues.py` |
| material sharing | **parked**, off by default; measured and gated | add-on `docs/OUTLINES.md`, gate `verify_shared_materials.py` |
| export metadata (version, settings, morph naming) | written and read back | `docs/PMX_EXTENSIONS.md`, `docs/TEST_MATRIX.md` |
| the Model tab's **Outline normal set** row | works; 11 controls assigned, 4 calls event-defined | gate `Tools/verify_settings_rows.py`, `Assets/Editor/WireOutlineNormalsRow.cs` |
| the shell itself: `Uma Outline v2` (in `operators/shaders/Umashaders.blend`, marked as a geometry modifier so the Geometry Nodes editor offers it) | works; 9 nodes, 8 sockets, measured identical to the 65-node group it replaced in geometry, in per-face material and in rendered pixels | `docs/STATIC_OUTLINE_GROUP.md`, gates `Tools/verify_static_outline_group.py`, `Tools/diff_outline_renders.py` |
| a panel that repairs its settings mid-draw | fixed; Blender 5.3 refuses the write, so the operators seed and the draw defers | `operators/UmaShaderControl.py` (`seed_for_operators`) |
| tooltips and code comments | two sentences, no measurements, no history; 14 narrative errors -> 0 on the five add-on modules | `AGENTS.md` "What a comment is for", gate `Tools/check_comment_style.py` |
| testing a spread of exports headlessly | `Tools/export_fleet.ps1` + `verify_export_matrix.py` | `docs/TEST_MATRIX.md` |
| pose mode's round trip | works; the held pose survives the animator restart and the IK build, and the settings pose mode borrows are handed back as found | `docs/POSE_MODE.md`, gate `Tools/verify_pose_mode.py` |
| prop posing | works; one object handle plus one per bone of the prop's own rig, props only - a scene gets none | `docs/POSE_PROPS.md`, gate `Tools/verify_pose_props.py` |
| PNG sequences and the recorders | works; a recording outlives Hide UI, asks for its folder and remembers it | `docs/SCREENSHOTS.md`, gate `Tools/verify_hide_ui.py` |
| a reproducible race bib | works; `--bib-colour`/`--bib-number` pin what the game randomises every load, and the number is named in the material comment. The outfit's colour is still the parked half | `docs/RACE_COSTUMES.md`, gate `Tools/verify_race_bib.py` |
| "Fix mini" deleting the eye rings | works; the rings are found by atlas place and the mouth residue by island, so a re-ordered export is no longer edited wrongly | add-on `docs/MINI_UMA.md`, gate `Tools/verify_mini_uma.py` (89 checks over 10 minis and one full-size model) |
| telling a mini from a full-size model | works; three signals that must all fire (no `Spine` bone, a `mchr` material, a `face0` material), **3 of 3 on 10 minis and 0 of 3 on 3 full-size models**, surviving `separate_by_materials`. The Model info panel carries it as a `Type` row (`chibi` / `big uma`) beside the model's name | add-on `docs/MINI_UMA.md`, gate `Tools/verify_mini_detection.py` (69 checks) |
| `Outlines` routing on that class | works; a mini gets its own `Solidify` shell per part (4 parts + the sealed face, width 0.00447-0.00474) with a `Weld` in front of each, **no geometry-node modifier anywhere**, and a full-size model keeps `Uma Outline v2`. An unfixed mini is refused with a message naming `Fix mini`, and a second press refreshes rather than stacks. **The unified route is shelved**: on every mini part the library group's "nothing to cut" branch evaluated the shell onto a slot holding no material and the outline drew white (the measurement is in `REGRESSIONS.md`) - so `MINI_OUTLINE_USE_LIBRARY_GROUP = False` in `operators/AddonOperators.py`. **`Fix mini` builds none of it** | add-on `docs/MINI_UMA.md`, gate `Tools/verify_outline_routing.py` (44 checks over 5 minis + 1 full-size, green; red on the unified route) |
| several minis in one file | works; each run is scoped to the model it was pressed on - the selection before the first operator, and the model's own material slots for the face selector - so a second mini keeps exactly one selector per face material and is not edited by the first one's run | add-on `docs/MINI_UMA.md`, gate `Tools/verify_mini_uma.py`'s two-model section |
| a mini's outline and shading buttons | `Outlines` builds the chibi shell; `Shading` refuses a mini with a reason for the two shipped shaders, and the diffuse-only example shades one (it is the pattern for a mini shader) | add-on `docs/MINI_UMA.md`, gate `Tools/verify_shader_supports.py` (19 checks) |
| the Morphs panel's rows | works; a family tab drops the family prefix (`Eye_2_L` reads `2_L`) while the `All` tab keeps it, a search box filters by either spelling, and **Only keyframed** lists the morphs a keyframe or a driver animates. Measured: 81-103 us per redraw for the filter against the 142 us the grouping already cost, and 0.6 us idle / 242 us fully keyed for the switched-on read | add-on `docs/MORPH_NAMES.md`, `Tools/probe_morph_panel_cost.py`, gate `Tools/verify_physics_panel.py` |
| "Generate controller" on a chibi | works; three fixes in the existing operator (chain snapping, a rigify retry that drops a refused connection, a nearest-`DEF-` fallback) - and a no-op on a full-size rig. **10 minis: 723 bones and 31 copy-transforms each; one full-size model: 777 bones, 54 of 437, all three fixes silent** | add-on `UPSTREAM_FORK_2.40.md`, gate `Tools/verify_controller.py` |
| the chibi set around it | works; the eyes are split per side and the face selector is appended into each face material and drawn by panels off its own sockets. **The outline is not part of it**: `Outlines` builds that, on every class | add-on `docs/MINI_UMA.md`, `docs/RELEASE_2.41.0.md`, gates `Tools/verify_mini_uma.py` |
| Blender 5.3 crashing on Edit Mode | reproduced and repairable with a tool, **not fixed** - one `Realize Instances` in the group, or one line in Blender. The add-on shipped that node for one build and it is **off again** (`REALIZE_OUTLINE_INSTANCES = False`): realizing the shell every redraw costs more than the crash it prevents, and the crash needs 5.3 with a UV editor open | add-on `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md`, `Tools/probe_outline_editmode_crash.py`, `Tools/fix_outline_realize_instances.py` |

## Open

* **The shader manifest rework shipped in 3.8** — TOML, one directory per shader, a per-role `role_groups` declaration, a
  settings deriver that is **wired into the panel and derives per character**, and **no settings rows in Looper's
  manifest at all**: Spork states two, the decal names it shares with Looper. The controls that used to target nodes
  inside the eye and decal materials are sockets on the eye and decal roles' own groups, their sections and tooltips are
  interface panels and socket descriptions, and the panel is pinned row by row by
  `Tools/shader_panel_baselines.json`. `docs/MANIFEST_FORMAT.md` is the last piece, and the values stay loose custom
  properties - four storages were measured against a file opened without the add-on and each of the others costs
  either the tooltips and colour pickers or the values themselves. The traps are in
  [`archive/HANDOFF_SHADER_MANIFEST_REWORK.md`](archive/HANDOFF_SHADER_MANIFEST_REWORK.md). Three things worth knowing
  from the state page alone: **`shader_group` is not optional** (a manifest without it silently drives nothing — 86
  drivers became 332 when it was restored), **count drivers per role, never in total**, and **a socket the manifest sets
  per part is never a per-character knob** (one value on the root empty would drive the face and the body to the same
  number). Two things the reshape left behind: **`Highlight threshold` on `Cry system` is the one control with no
  tooltip** and it starts at `0.0` where the eye material's other group has `0.3`, and no render A/B has been taken since
  the reshape, so what the eyes look like at defaults is measured by `verify()`, not by pixels.

* **The 3.7 / 2.42.0 release was HELD on four findings from testing, and all four are now closed.** What is left is the
  release chain itself, which the archives are stale against: rebuild both, install-test, `release.py --check`, and
  publish only on the owner's word. What each finding was and where it stands:

  | finding | state |
  |---|---|
  | a chibi's outline draws artifacts across ribbons | **mechanism found, ported, and confirmed on the reported model.** The shell's weld was one merge at `5e-4` over a whole part, which cannot tell a hair tip (the reason the weld exists) from a **thin sheet** whose two sides are a fraction of a millimetre apart with opposed normals - so it joined a ribbon's two sides and the shell bridged. **The whole route is now in our tree** (`operators/MiniOutline.py`): the direction group first (per-vertex `mini_outline_dir` and a width read from `UV3`), then a baked shell, then `Solidify` + the three weld classes with their stricter `thickness_clamp` of `0.35`. **All five chibi fixtures take the direction group** and the routing gate is 49 checks green. Confirmed on the tester's own chibi (`still_in_love_…_chibi.pmx`, 10 parts, 3 shelled by the direction group, face sealed): the pre-fix mechanism smears a brown shell across the bow's knot and the hair, the shipped one does not - **ink on flat interiors 4.05% of the frame before, 0.60% after** (bow close-up 3.73% against 1.50%), and **shell vertices crossing their doubled partner 846 with raw normals against 4 with the computed directions**. `Tools/verify_ribbon_shell.py` rebuilds the shape synthetically (one weld merges 11 pairs, the classes 0, the direction shell 44/44 on its own side) and `Tools/probe_ribbon_report.py` measures a real file |
  | a mini's cheek and mouth keep mmd's own shader through a `Shading` pass | **fixed.** `Tools/probe_mini_decals.py` asks a mini's own materials what they are: the **cheek carries `blend=multiply`** so it was already in the decal set, while the **brows and mouth carry no token** and kept mmd's material. They are now named into the decal set on a mini (`MINI_OVERLAY_TOKENS`, add-on `Umashader`), which is the route that keeps a material unlit and keeps its alpha - a *part rule* was measured as the wrong instrument (it routes to a body shader, which paints the sheet's transparent area: 2,717 near-black pixels over the right brow of 1062/00). Measuring that exposed a **second, silent defect**: `apply_decal_material` copied whatever master it was handed, and the example library's `Uma Decal` was an empty filler - so the cheek came out an untextured lit sheet, a grey patch over the art, with nothing raising. The step now refuses a master whose recipe node is missing and says so, and `Tools/build_example_shader.py` **builds** `Uma Decal` (map into an Emission, mixed over Transparent by the map's alpha) instead of stubbing it; the library has been regenerated. Measured: `apply_decal_material: 4 material(s), 4 map(s) bound` - the cheek on the shipped blush, the brows and mouth on their own maps, all four on the `decal` role with alpha. `Tools/verify_shader_supports.py` question 7 gates it (**27 checks, 0 failures**), and takes `--library <candidate>` so a rebuilt library is checked before it replaces the shipped one. The regeneration also repaired the `Example Shader` group, which had been left as `Diffuse -> Reroute -> Reroute.001 -> Output.Shader` - a colour into a shader socket; both files were committed first (`a85a2ea`) and compared through `Tools/dump_shader_library.py` |
  | a `Shading` pass drops the `MiniUma Face Selector` | **fixed.** `Fix mini` appends the classifier *inside* each face material and a Shading pass replaces those materials with copies of the library master, so the group left with the original. `AddonOperators.restore_face_selector` re-adds it onto the copies as a named step in the run (`the mini face selector`), wiring a `UV Map` node into it because a shaded material has no `mmd_tex_uv` and its map nodes take the default UV. Measured: `restored on 5 shaded material(s)`, and `verify_shader_supports.py` question 6b runs `Fix mini` then shades and requires the selector on the shaded face materials - **26 checks green** |
  | `Generate controller` is slow | **answered**: not a regression, and the batcher is alive (below) |

* **`Generate controller` is slow, and it is not the batcher — nor Blender 5.3, nor a regression.**
  `RigifyCopyBatch.Batcher().install()` returns `True` with reason `'installed'` against rigify 0.6.10, and the run
  reports `204 bone copy(ies) batched, 402 mode switch(es) avoided`, worth **1.67x on a first character (14.04 -> 8.26 s)
  and 2.12x on a second (45.09 -> 21.31 s)**. Measured on **5.3** the same chibi takes **8.54 s** against 8.26-8.40 on
  5.2, so the version is not it; and the same full-size model on 5.3 took **13.38 s on this tree, 13.81 s on 2.41.0 and
  14.90 s on the tester's 2.40.3** - the current build is the fastest of the three, all three doing the same 732 switches
  with the batcher installed. (2.41.0 and 2.40.3 cannot rig a *chibi* at all: `RIGIFY ERROR: Bone 'spine.004': Cannot
  connect chain`, which is the chibi fix this line landed.) What the time is: the same per-bone mode switching in two
  places the batcher does not patch - rigify's `super_face.make_constraints` (172 calls, 2.20 s) and MMR's
  `Controller.py` (155 calls, 3.50 s) - 83% of an 8.3 s run inside `bpy.ops.object.mode_set`, and the cost per switch
  rises with the file (12.2 ms alone, 34.5 ms once a rig exists), which is why a *second character* is the case that
  feels endless. The numbers, the scenarios and the instrument are in the add-on's `docs/PERFORMANCE.md` and
  `Tools/bench_controller.py`. Extending the batcher to those two sites is the next change, and it wants the fingerprint
  gate the first one had.

* ~~**`verify_face_normal_frame.py` is red**~~ — **answered, and it was ours.** The gate measured 5.55 deg of lag at a
  quarter turn and 26.55 at a half against its 5-degree bar, where the fix's record claims 0.17 / 0.56, and the first
  reading of that was "`mmd_tools` drift, not this build". It was this build: setting `REALIZE_OUTLINE_INSTANCES` back
  to True reproduces 5.55 / 26.55 exactly, and with it off the gate reads **0.38 / 1.22 — `RESULT: all checks
  passed`**. The `Realize Instances` node in the outline shell was corrupting the face's custom split normals, so
  turning it off bought the frame rate *and* the face. That is the third cost the node had, after the redraw itself
  and the edit cage it was meant to fix.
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
* **`Uma Outline v2` is the shell both manifests name** and the old 65-node `Uma Outlines` is still in the library
  as the fallback. Both A/Bs are exact: the mesh one on a fresh `extraUV=4` export and an UmaViewer 2.1.33 one, and
  the **render** one at three framings on 1038/26 - **0** differing pixels against a control that differs by 24,365.
  See [`STATIC_OUTLINE_GROUP.md`](STATIC_OUTLINE_GROUP.md#rendered-equal-the-two-shells-draw-the-same-picture).
  Reverting to the old shell is now **two** strings, one in each manifest (`umashader-0.2.6.json` and
  `spork-1.0.json`): Spork was left on the old group when Looper switched, so a scene set to Spork wore the 65-node
  group and only the modifier's name said so. What is left of v2 is retiring the old group, a decision rather than a
  measurement.
* **Edit Mode crashes Blender 5.3 on a character with the outline group**: the group ends in `Geometry to Instance ->
  Join Geometry`, and 5.3 derives the edit cage from the evaluated geometry set, so a result that carries instances
  with no mesh component leaves the cage null and the UV editor's mesh batch cache path dereferences it
  (`mesh_render_data_create`, `EXCEPTION_ACCESS_VIOLATION` reading `0x7A0`; the UV editor is the only caller with
  `do_final == false`). 5.2 LTS and 4.5 are fine on the same file, so it is a 5.3 regression and not the model - and
  **not** the outline normal set in `UV4`: deleting the layer changes nothing. `Tools/probe_outline_editmode_crash.py`
  reproduces it with no assets (5.3 crashes, 5.2 prints `NO CRASH`); `Tools/fix_outline_realize_instances.py` inserts
  one `Realize Instances` per `Uma Outlines*` group and was verified on the reported file. Those two instruments and
  the write-up are landed; **no fix is** - the add-on's `docs/BLENDER_53_OUTLINE_EDITMODE_CRASH.md` has the bisection,
  the guard patch and the three open decisions, and there is no gate, because a probe that reproduces the crash cannot
  also survive it.
* **The add-on has two lines at the same version numbers.** The original author shipped a `2.40.1` and a
  `2.40.2` built from a fork that starts at 2.20.0; this repository built its own `2.40.1` and `2.40.2` today.
  Neither tree contains the other - their fork has no `Uma Outline v2`, no panel-write fix and no island-based
  `Fix mini` deletion, and this one has none of their chibi work. So a report that says "2.40.2" does not yet
  mean one add-on. **2.41.0 is that build**, and the comparison with the ports worth taking is in the
  add-on repository's `docs/UPSTREAM_FORK_2.40.md`. What is still missing from that line is its chibi rig
  path.
* **The end-to-end halves of the pose, recorder and bib gates have not been run against the shipped player.** Their
  `--selftest` halves are green and the code has not changed since the runs that produced the numbers in their
  documents, but a `--scan` run boots Unity and was not repeated for 3.6-dev.4. That, and the fleet-wide
  `verify_export_matrix.py`, is what a release pass should do first.
* **One artifact in `BuildDev/` is deliberately misnamed-looking**: `AgemaViewer-3.6-dev.3-scratch-2026-11-29.zip`
  was built as `3.6-dev.4` and reports `3.6-dev.3` (its `bundleVersion` was never bumped), so it was renamed rather
  than deleted - it is the build whose exports the mini-uma work compared.

* **A mini now has exactly one shading path, and it is the worked example.** A mini's texture set is `_diff` only (34
  files) while `Uma Shader` and Spork are built around `_ctrl`, `_base`, `_shad_c` and `_emi`, none of which exist in a
  mini export - so shading one used to produce nonsense rather than failing, and `uma_types` (absent meaning `["full-size"]`)
  plus a `poll_message_set` refusal stopped it. **The example shader claims `["full-size", "mini"]`**: it reads the diffuse
  map alone, which is the one map both classes carry, so it shades a chibi correctly and doubles as the pattern for a
  mini shader of anyone's own. The two shipped shaders still refuse a mini, which the gate pins
  (`Tools/verify_shader_supports.py` asks the declaration, then *runs* the example on a mini and requires its `_diff`
  maps to be bound - 18 slots, `tex_mbdy1062_00_diff.png` among them). Two gaps remain: a mini has no *toon* shader,
  since the maps that look is built from are absent from its export; and under the example its **cheek decal renders
  as a white patch** - observed, mechanism unmeasured, recorded in the add-on's `docs/MINI_UMA.md`.

## Earlier handoffs


`docs/HANDOFF_OUTLINE_MATERIALS.md` describes the state at 3.6-dev.2 / add-on 2.38.0 and is superseded by this page
for anything it states about the repositories being clean or the material counts. `docs/archive/` is session history
and goes stale - never cite it as current.
