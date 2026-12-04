# Handoff — the shader manifest rework, mid-flight

**Where this stopped.** The format migration is finished and gated; the settings *derivation* is designed, measured and
gated as a function, and `groups` (a role's own node group) is declared and validated — but **nothing calls the deriver
yet**. The next step is the one that wires it, and the decision about *how* was made at the end of the session: derive per
character, not per session.

Both working trees are clean apart from the owner's own files. Nothing is published. The archives are stale and the owner
has said to leave them until the shading system is finished.

## What landed

### Viewer (`UmaViewer-PMX-Export-Patch`)

```
3aa10720  tools: the derivation probe resolves a role's group from the manifest, and the converter knows groups
14c203a9  diagnose: drivers by role, because a total of 86 hid eight body materials with none
bd24651d  tools: say which link between the panel and a material is broken, from a saved file
de66df9a  tools: promote a role material's hidden controls onto a group, verified on a copy
d83d0fd0  probe: what a settings row's target actually is, before anything is promoted
69f7ea0b  gates: the derivation of a shader's panel, its fifteen rules, and the question the migration has to answer
3ac08a21  probe: how much of a settings panel the shader's own group could supply
ca35ade9  gates: a nested ID property group drives exactly as a flat property does, and needs the same tag
448f0bc0  gates: the class-decision probe plants a directory shader, and the converter can write id and blend
7d1caaad  tools: the example builder writes a directory shader, and the gates follow it
551eea8b  tools: convert a manifest to a directory shader, and prove the conversion is lossless
82612391  gates: the shader gates enumerate the folder instead of naming two shaders
```

### Add-on (`uma_addon_agemasen`)

```
231b097  manifest: a role may wear a group of its own
4f3499c  shading: a manifest with no group_hints drives nothing, and the two halves now agree on the fallback
0467cdf  settings: the panel a shader's own group describes, derived and gated
1d8b9ce  shaders: two dead outline inputs and a group hint that named a material
0d7750a  shaders: Looper and Spork move into their own directories, unchanged in meaning
b607667  shaders: example-1.0 is a directory with a TOML manifest, and the loader can read the file as written
4dfa3f9  manifest: a shader can live in its own directory, in TOML, with its id and library derived
58baec6  shaders: the example library's Uma Decal is a material, and its group is repaired
```

## The shape of the folder now

```
operators/shaders/
  example-1.0/      manifest.toml + ExampleShader.blend      (flat, unlit example — deliberate)
  spork-1.0/        manifest.toml + SporkShaders.blend
  umashader-0.2.6/  manifest.toml + Umashaders-0.2.6.blend
  uma-shader.interface.json    the base, still JSON (and still a base: `validate` gives it 6 problems)
  Umashaders.blend             shared: actions + the outline groups
  Uma_Utils.blend              shared: the mini face selector
  shipped_textures/blush.png
```

A shader's `id` is its directory and its `blend` is the one `.blend` inside it; a legacy flat `<id>.json` still loads for
one release. Shared libraries stay at the root, and `blend_path` resolves both because an injected `blend` is
`<id>/<file>`.

## What is proved, with the numbers

* **The migration changed no meaning.** Each shader's expansion equals its pre-migration baseline key for key —
  `example-1.0` 14 keys, `spork-1.0` 14 keys and 12 settings rows, `umashader-0.2.6` 15 keys and 27 rows — `blend`
  compared by file name, since the library moved into the shader's directory.
* **Baselines** are in `BuildDev/manifest_recon/baseline/` (git-ignored). Regenerate with the loader if they are gone;
  they are only a record of what the flat files said.
* **The derivation** covers 20 of Looper's 27 rows and 5 of Spork's 12; the rest are 7 inner-target rows each, and the
  example is 0 of 0 because `settings = false` is what it means. `python Tools/verify_setting_derivation.py
  --interfaces BuildDev/manifest_recon/interfaces.json` reprints this; the dump comes from
  `blender … --python Tools/probe_setting_derivation.py -- --dump <file>`.
* **The promotion tool** is verified on a *copy* of Looper's library: `Uma Eyes` → `Eye Controls` (5 sockets),
  `Uma Decal` → `Decal Controls` (2), consumers re-pointed, source nodes deleted, defaults preserved, idempotent on a
  second run. The shipped libraries have **not** been modified.
* **The container question is answered**: a nested `IDPropertyGroup` drives exactly as a flat property does, and a write
  from Python must tag the owning datablock either way — so adopting a container adds no new rule. A *string*
  sub-property reads zero in a driver, so a shader's id and its values want separate keys.

## The next step, in order

1. **Wire the deriver into the panel (Option 1, chosen).** `derive_settings()` is called by nobody. `UmaShaderControl`
   builds its rows from `manifest["settings"]` and keeps `KEYS`/`SETTING_BY_KEY` as a module-level snapshot taken at
   import, when no library and no character copies are in the file. The chosen shape: build the table **per character** in
   `use_table(context, manifest)`, deriving from the group interfaces of the copies that character wears, with the
   snapshot becoming a cache keyed by shader id. Requirement that comes out of the regression below: **a derived table
   that comes up empty must report, not render an inert panel.**
2. **Promote the shipped libraries** — `blender … --python Tools/promote_role_controls.py -- --library
   <lib> --write` for `umashader-0.2.6/Umashaders-0.2.6.blend` and `spork-1.0/SporkShaders.blend`, eye and decal each.
   Then add to both manifests:
   ```toml
   groups = { eye = "Eye Controls", decal = "Decal Controls" }
   ```
   and delete the seven inner-target rows. Where a property name must survive (measured: Looper's
   `uma_shader_world_light` against a derived `toggle_world_light_influence`), keep a one-line override row
   `{ input = "…", key = "…" }` rather than renaming a property users have saved.
3. **Prove it**: probe dump + `verify_setting_derivation --interfaces` should read **27 of 27 and 12 of 12 derivable, 0
   inner**.
4. **The group container** (`root["uma_shader"] = { id = …, values = { … } }`) and dropping `key_prefix` with it — the
   container makes the namespace structural, so one of the ten remaining manifest keys goes. `Tools/verify_id_driver_paths.py`
   is the gate for the driving half.
5. **`docs/MANIFEST_FORMAT.md`**, written for someone authoring a shader, plus the template. This is the piece the whole
   rework exists for and it is still unwritten.
6. **Fix `verify_shader_scope.py`** (red, pre-existing, deliberately not rushed — see below).
7. When the shading system is finished: rebuild both archives, install-test, `release.py --check` twice.

## Traps found the hard way — do not rediscover these

* **`group_hints` is not optional.** `UmaShaderControl` resolved it as `manifest.get("group_hints") or ()` while
  `Umashader` fell back to `"Uma Shader"`, so deleting the key from a manifest silently removed **every group-input
  driver**: 86 drivers became 332 when it was restored, and the 246 that reappeared were all on body parts. The two now
  share one resolver (`UmaShaderControl.shader_group_names`) and `validate` reports the combination.
* **Aggregate counts hide distribution.** "86 drivers, all valid, all on worn materials" was true and the answer was
  wrong — they were all on the eye and the decal. Count per role. `Tools/diagnose_shading_panel.py` now does, on a saved
  file, and names the eye-and-decal-but-no-body shape.
* **TOML table scoping.** A bare `key = value` written after `[materials]` belongs to that table; the loader reports it
  (`materials.settings holds bool where a material name belongs`). The converter writes plain keys above the first table
  and uses an inline `materials = { … }` so generated files cannot express the mistake.
* **Math nodes have several inputs called `Value`.** Never resolve a settings row's `target.socket` by name alone — the
  decal material's `UMA Decal Alpha` has two, and a name lookup drove the map's alpha instead of the opacity.
* **Library masters carry no `ShaderManifest.SOURCE_PROPERTY`.** A probe that asks `shader_nodes()` about a master falls
  back to the session's active shader and answers for the wrong library (it turned Spork's 5 derivable rows into 5
  naming no socket). Resolve from the manifest under examination.
* **Blender exits 0 on an uncaught exception**, so a crashing gate reads green in any exit-code harness. Found while
  sweeping the gates; the sweep now treats an exit code as the verdict and the word `FAIL` as a red herring, since a
  selftest prints `FAIL` for the case it means to reject.
* **Loading two libraries into one Blender session** suffixes the second's datablocks (`NoiseGenerator.001`,
  `Uma Eyes.001`), so a name lookup can miss what is there.
* **`settings` in TOML**: `false` declines the inherited rows, absence inherits them. `tomllib` has no null, and
  `tomllib` is why the format is TOML at all — Blender's Python has no YAML parser.

## Open, deliberately

* **`verify_shader_scope.py` is red** (6 of 33) and was red before this work: it demands every driver on a character be
  an `AVERAGE` over one variable, while a shaded character also carries the advanced morphs' `SCRIPTED` drivers
  (`UMA Spin`, `UMA Tear Scroll` — 10 of 342 on 1001). Three attempts to filter them out each traded one failure for
  another and were reverted; it needs the control's table pointed per character and then filtered by
  `_own_driver_paths`, with the morph drivers explicitly out of scope.
* **`Tools/drop_decal_key.py`** edits `umashader-0.2.6.json` line-wise at a hardcoded path. That file no longer exists,
  so the tool is dead; delete it rather than leave it looking usable.
* **The archives are stale** by every commit above. The add-on zip's hash in the release docs is `D546A5A9…9373460B`,
  from before the manifest directory move.

## How to check the state is what this says

```powershell
# the folder still loads and means what it did
blender --background --factory-startup --python Tools/verify_manifest_directory.py --
blender --background --factory-startup --python Tools/verify_shader_manifest_expansion.py --
blender --background --factory-startup --python Tools/verify_shader_library.py --
blender --background --factory-startup --python Tools/verify_shader_supports.py -- <a mini> --big <a big model>
python  Tools/verify_setting_derivation.py --selftest          # 15 rules, no Blender needed
python  Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json
blender --background --factory-startup --python Tools/probe_setting_derivation.py -- --dump BuildDev/manifest_recon/interfaces.json
```
