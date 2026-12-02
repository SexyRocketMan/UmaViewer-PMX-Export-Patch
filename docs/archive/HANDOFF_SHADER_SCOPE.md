# Handoff: the shader scope rework is half done - local values in, the panel still speaks the old language

State at the end of the session that split the shader manifests, added the worked example, and made the shader values
per-character. `docs/STATE.md` is the current-state page; this is what is *in flight* and what the next session should
do first.

| | |
|---|---|
| viewer | `bc4f68c1`, `bundleVersion` **3.6-dev.4** (no build made this session) |
| add-on | `5d59138`, manifest **2.41.0** (bumped to nothing; the shader format changed, so a release wants a number) |
| both trees | clean apart from the four known loose viewer files **and the add-on's two `.blend`s, which are the repository owner's own uncommitted work** - see *Do not touch* below |

## The next task, in order

**The gate first, then the panel.** The panel is the last thing still describing the model that no longer exists, and
the gate is what catches it - and it is also the check that would have caught the property bug below.

1. **`Tools/verify_shader_scope.py`** (viewer repository), from the throwaway scripts of this session:
   * every driver on a material copy has **exactly one variable**, and is **not** `SCRIPTED` - it is `AVERAGE`. This is
     the check that stops the frame drops quietly returning the next time a setting is added;
   * three characters on three shaders, each root carrying **only its own shader's keys** (the property bug below);
   * `uma.shader_copy_to_all` touches every other character on the same shader and no one else;
   * `uma.shader_copy_to_selected` touches only the selected ones;
   * a value set by hand survives a re-shade.
2. **The panel rework** (`UmaShaderControl.draw_shading_control`, `:1986`, and `_draw_global_row`, `:1836`): show **the
   selected uma's** rows only, read and write `root["key"]` directly, and delete the global block, the local/global
   wording and the override tickbox. Keep two buttons: `uma.shader_copy_to_all`, `uma.shader_copy_to_selected` (built
   and passing their scope test, but **drawn nowhere** - F3 only). Repurpose the inherit row as **"Reset to the
   shader's defaults"**.
3. Then the release: bump `bundleVersion` and the add-on manifest, build, install-test, `docs/RELEASE_*.md`.

## What landed, and the numbers to not re-derive

| change | commits | proof |
|---|---|---|
| a mini is told from a full-size model by three signals that must all fire | add-on `accd75e`, viewer `3f7fd4b4` | `verify_mini_detection.py`: **56 checks**, 3 of 3 on 10 minis, 0 of 3 on 3 full-size |
| `Outlines` routes on that class; `Shading` refuses a class it cannot draw (`supports`) | add-on `f117290`, viewer `8cf08c62`, `dacbbb9d` | `verify_outline_routing.py` **72 checks**; `verify_shader_supports.py` **19** |
| `Fix mini` no longer builds the outline, and is scoped to its own model | add-on `816d55f`, viewer `be72d9f5`, `a13947c4` | `verify_mini_uma.py` **89 checks** over 10 minis + one full-size; its two-model section is the multi-mini case |
| Model info: `Model` and `Type` rows; Morphs panel: prefix strip, search, **Only keyframed** | add-on `ace1a8e`, `9b47b0e`, viewer `c758e953` | `verify_physics_panel.py` 32 checks; `probe_morph_panel_cost.py`: 81-103 us per redraw for the filter, 0.6 us idle / 242 us fully keyed for the switch |
| the controller operator is gated | viewer `6a3acb29`, `76e6c354`, add-on `1876830` | `verify_controller.py` **36 checks**: 10 minis at 723 bones and 31 copy-transforms each, full-size 777 / 54 of 437, **all three rig fallbacks silent** there |
| the v2 shell group is openable in the Geometry Nodes editor | add-on `bbf7865`, viewer `ec7025c8` | `verify_shader_library.py` 7 checks; the flag was `is_modifier` |
| the manifests split: one interface, two shaders, prose in `docs/` | add-on `92648a9`, `d5aba9b`, viewer `324545db`, `5566bf44` | 982 lines -> **47 + 83 + 58**; `verify_shader_manifest_expansion.py` proves each shader expands to the file it replaced: **15 and 14 keys identical** |
| a worked example a user can copy | add-on `564ba72`, `4b75ea0`, viewer `bc4f68c1` | Shading with it replaces **8 of 8 slots** and binds **8 maps** on 1001 |
| the shader values are the character's own, with two copy buttons | add-on `2f96d91`, `5d59138` | 1799 drivers, all `AVERAGE`, one variable each; one edit + depsgraph update **0.0 ms** with three characters; the two copy scopes verified |

## The property bug, as far as it was traced

Reported: three characters, three different shaders, and a root carries properties belonging to a shader it does not
wear. **Not reproduced**, but two sites are left and both are one read away:

* **`UmaShaderControl.py:2001`** - `use_table(context)`, the *scene's* chosen shader, sets the table before the
  character loop. `ensure_properties_from_draw(obj, keys=None)` falls back to the module-global `KEYS` when handed no
  keys, so anything repaired under that table writes the scene's shader keys onto whatever object it is given. This is
  the first suspect, and it is the same defect the panel rework removes.
* **`reorder_properties(root, keys=tuple(union))`** - the union across every shader in the file, applied per root. If
  that helper *creates* rather than moves, every root gets every shader's keys. Not read.

**Ruled out by reading**: `hook`'s per-character `ensure_properties` (`:1102`) loops the character's own shaders with
`use_table` per shader, and the draw path at `:2054`->`:2068`/`:2069` does the same. So the obvious place was correct.

## Do not touch: the two `.blend`s that are the owner's

`operators/shaders/Umashaders.blend` and `ExampleShader.blend` are **modified in the working tree on purpose** - they
are the repository owner's own node-arrangement and cosmetic work, and `Umashaders.blend` is where the outline v2
arrangement lives. Do not commit them, do not `git checkout --` them, and do not "restore a stray save": this session
did exactly that twice, wiping a save each time, because the only evidence used was a changed file size.

Recovery copies of every state from that night are in `C:\Users\user\Desktop\Umashaders-recovery\` (the file on disk,
two autosaves, `quit.blend`, a backup taken before the first edit, and git's committed version). Compare with the
fingerprint method in that session's notes if a state is needed again.

## Traps worth carrying forward

* **A user's `.blend` in a working tree is theirs.** Ask before resetting it; never infer "a tool re-saved it" from a
  size change alone.
* **`bind_texture` names a node of the *material*, not of the group.** A shader whose group carries its own Image
  Texture shades and binds nothing, silently. The map nodes belong in the master material, feeding the group's inputs.
* **A manifest needs `source_image_nodes`** - the node names to look for in the *model's* material to derive a texture
  path. Empty, the run skips every slot with "no source image node to derive the texture path from", finishes, and
  leaves the character untouched.
* **From Blender 4.4 an action is slotted**: `action.fcurves` comes back **empty** and the curves live in
  `layers[].strips[].channelbags[]`. A keyframe check that reads only `action.fcurves` reports a fully keyed model as
  having no keys. `MorphFamilies.animation_fcurves` reads both.
* **`is_modifier` is what the Geometry Nodes group picker lists.** `bpy.data.node_groups.new()` leaves it False, so a
  script-built shell works and cannot be opened by a user.
* **Blender registers every `bpy.types.Operator` subclass.** A shared base class without `bl_label` raises at import and
  takes the whole add-on's properties with it (`'Scene' object has no attribute 'uma_scene'` is the symptom).
* **A script that parses `sys.argv` must be given `--`**: `blender --background --python x.py -- args`, or argparse
  eats Blender's own flags.
* **A gate that writes its report before saying RESULT** leaves the verdict out of the file; and if the write sits in
  the pass branch, a failing run writes nothing at all. One exit, verdict first.
* **`git grep`'s `-o`/context flags and PowerShell quoting**: backticks inside double quotes are escapes (`` `b `` is
  backspace), which silently corrupted a `docs/STATE.md` row. Use single quotes or a Python script for text edits.

## Loose in the trees

The four known viewer files (`Assets/TextMesh Pro/…/dynamic01 SDF 1.asset` regenerated by Unity, `Tools/arrange_nodes.py`,
`probe_aov_api{,2,3}.py`) plus the two add-on `.blend`s above. Two throwaway scripts from this session still live in
`%TEMP%` and are worth turning into the gate rather than keeping: `test_global_local.py` (the four value scenarios) and
`test_copy_ops.py` (the two copy scopes).
