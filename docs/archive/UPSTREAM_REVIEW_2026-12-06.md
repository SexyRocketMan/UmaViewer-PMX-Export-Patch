# Upstream `katboi01/UmaViewer` vs this fork — what changed, what is worth taking

Read-only. Everything below comes from a bare clone of upstream (`https://github.com/katboi01/UmaViewer`) and a bare
clone of the local fork in `%TEMP%\uma-upstream-f41613b2\`; no ref in either working repository was touched.

## 1. The relationship

| | |
|---|---|
| upstream HEAD | `79d0c9d6` "Updated version, contributors link", 2026-12-02 23:33 +0100 (`bundleVersion` 2.1.35, Unity 2022.3.**62f3**) |
| fork HEAD | `17300d9c` "docs: a handoff for whoever picks this up next…", 2026-12-06 23:32 +0300 (`bundleVersion` 3.8, Unity 2022.3.**62f1**) |
| merge base | `37f53522` "Merge pull request #161 from Maidd/master", 2025-11-11 21:36 +0100 |
| commits upstream-only | **65** (50 non-merge + 15 merges), spanning **2026-07-01 → 2026-12-02** |
| commits fork-only | **553** |

**No upstream commit is newer than the fork's HEAD.** The upstream tip is four days *older* than `17300d9c`; the two
histories simply never re-converged. Upstream was also quiet between the merge base and 2026-07-01, so the whole delta
is the 65 commits above.

Worth knowing before any future comparison: the fork's own `refs/remotes/upstream/master` is stale at `07f82e9f`
(2026-07-18). **48 of the 50 upstream non-merge commits were never visible in this repository** — including every
PMX-export commit below. A `git log upstream/master..master` against the local ref will therefore *understate* the gap
to zero. Fetch into a scratch clone, not into the working repo.

## 2. What changed upstream

Grouped; version bumps / credits / README / `implementation_plan.md` / deletion churn are skipped — **23 pure-noise
commits skipped** (`79d0c9d6`, `d11637e4`, `7112064f`, `ce088ca6`, `61b28658`, `a98922e1`, `6c6f0003`, `6f134c75`,
`ef29f1af`, `0b0612e1`, `027f36ec`, `44b1c789`, `05c4c4bd`, `20b5fc24`, `2a082d70`, `206ab36f`, `5dacda84`,
`3a8a89e4`, `45a75bfb`, `d9fe7570`, `74cdd5ec`, `0a2a6f11`, `3c98bb88`), plus the 15 merge commits that carry them.

**PMX export — physics, a whole new subsystem** (this is the largest change upstream made in the fork's own area)
- `880fa30c` (2026-08-02) first `Assets/Scripts/Exporters/PMXPhysicsExporter.cs` (+537), plus `LegacyCompatibility/`
  copies of the decompiled game code (`CySpringDataContainer`, `CySpring*`), `StandaloneFileBrowser` with
  `Ookii.Dialogs.dll` / `System.Windows.Forms.dll`, `ModelExporter.cs` +22, `PMXBoneExporter` seed, PMX reader/writer.
- `3239460e` (2026-08-02) physics exporter +557, `SkirtController.cs` +31.
- `07dd6ead` (2026-08-20), `e310527b` (2026-09-01) skirt physics exporter grows to 132→ per-bone chains.
- `275131e3` (2026-08-15) rewrite: `PMXPhysicsExporter.cs` 875/−658 (hair rigid bodies aligned in **bone-local space**;
  PMX **YXZ** Euler decomposition fixed), new `PMXSkirtPhysicsExporter.cs` (483), `MMDReaderWriteUtil` raw-value
  helpers, `PMXReader`/`PMXWriter`, `UmaContainerCharacter`, `UmaViewerBuilder`.
- `7d9b6d58` (2026-08-11), `961db37d` (2026-10-11): `PMXPhysicsChainCollector` (254),
  `PMXSkirtTopologyExporter` (957), `PMXSkirtLayoutExporter` (501), `PMXSkirtExportDiagnostics` (70),
  `PMXMeshMaterialExporter` (79), more `PMXWriter`/`PMXReader`.

**PMX export — skeleton, pose, morphs**
- `026163f8` (2026-07-31) new `PMXBoneExporter.cs` (320) and `PMXExportStateSnapshot.cs` (228); `ModelExporter.cs`
  −324 (bone building moved out); an MMD control hierarchy is synthesised (`全ての親 / センター / グルーブ / 腰 /
  上半身 / 下半身 / 足`, plus `足IK親 → 足ＩＫ → つま先ＩＫ` chains with knee limits `X ∈ [-π, -0.0087]`); weights of
  filtered-away bones are handed to the nearest valid ancestor instead of index 0; export becomes one transaction
  (capture → freeze → restore init pose → A-pose → write → `finally` restore).
- `c394489c` (2026-08-04) morph export: names made **unique** after Shift-JIS truncation (`MakeUniqueShiftJisName`,
  `_2`, `_3` suffixes, per-character truncation so a double-byte char is never split); near-zero vertex offsets are
  dropped again, threshold loosened `1e-6` → `1e-12` (`MorphVertexNoiseSqrThreshold`) to keep subtle face motion;
  `PMXBoneExporter` collects only bones with `weight > 1e-6` and adds the `Hand_Attach` compatibility bones, eye
  control chain and elbow/wrist roll alignment.
- `6fbeddf7` + `3c98bb88` (2026-07-31) `docs/pmx-export-standard-and-postmortem.md` (264 lines): PMX-vs-MMD-bone
  conventions, the IK-limit bug (spatial `WriteVector3` reused for angle vectors → `min > max` → loader crash),
  index integrity rules, flag/data consistency, "position, direction and angle must not share one converter".

**Runtime physics**
- `3353b4bf` (2026-12-02) `Assets/Plugins/CySpringPlugin.dll` (3.8 MB native) **deleted** and replaced by managed
  `umamusume/Gallop/Cyspring/CySpringSolver.cs` (806) — no antivirus false positive; `UmaContainerCharacter.cs` +87,
  `CySpringController`, `Cyspring`, `CyspringRootbone`, `SkirtController`, `CySpringCollisionRuntimeData`, one line in
  `UmaAssetManager.cs`, and **script execution order** adjusted so physics and collision actually tick.

**Live performance pipeline** (the merged `zuoy865-stack` / `zhixuan45` fork)
- `07f82e9f` (2026-07-18, PR #224) 525 files / +85,827: CySpring physics, lighting fix, UI animation, jukebox;
  `ProjectSettings/ProjectVersion.txt`, `GraphicsSettings`, `Obfuz.asset`, Burst AOT, TMP CJK fonts.
- `ae77082d`, `a7a36d3b`, `5067731b`, `f52a66b1`, `81e874e4`, `83f91a60` (Sep 8–9), `e6122a45`, `e35849e6`,
  `c56209a2` (Sep 12–17), `961db37d` (Oct 11): stage/multi-camera, bloom & post-processing, monitor screens,
  jukebox tracks, `StageController`, perf work. Touches `UmaViewerUI.cs`, `Pose/PoseManager.cs`, `Config.cs`,
  `UmaAssetManager.cs`.

**Prop preview**
- `a9e7674f` (2026-08-11) `UmaContainerProp.LoadProp` returns `bool`, guards a null bundle, picks the prefab whose
  name matches the metadata entry out of `LoadAllAssets<GameObject>()`, and `UmaViewerBuilder` destroys the container
  on failure; `UmaViewerUI.IsPreviewableProp` widens the prop list to `/prop/ /props/ /item/ /accessory/`.

**Small runtime fixes / build**
- `c559c012` (2026-07-01) `Config.GlobalDBKey` rotated (33 bytes).
- `b6ef66ba` (2026-12-02) camera target helper: swap its material's shader to `Standard` on Global (built-in RP) and
  `Universal Render Pipeline/Lit` otherwise.
- `6b54196c` (2026-12-02) CI builds only when the package version changes.
- `0c1d371d` (2026-12-02) deleted legacy `Live`/`CySpring` decompiled code (−8,911 lines).

## 3. Already in the fork

| upstream change | where the fork has the equivalent |
|---|---|
| `c559c012` Global DB key | **backported verbatim** in fork commit `b8590834` (2026-07-26, "Updated the global db key (stolen from the og repo)"); `Assets/Scripts/Config.cs` carries the same six lines |
| `c394489c` Shift-JIS-safe morph naming | `Assets/Scripts/Exporters/MorphNaming.cs` is a superset (byte-limit abbreviations, tagged/short/unified modes, name-parity with the VMD recorder); `docs/MORPH_NAMES.md`, `docs/EXTRA_MORPHS.md` |
| `026163f8` "preview motion pollutes the base pose" | handled differently: `ModelExporter` rebinds and applies `UmaAPose`, restores in a `finally` (`ModelExporter.cs:37-44,86`); `docs/POSE_MODE.md` |
| `026163f8` IK-limit float3 bug | **N/A** — the fork exports no IK at all (`ModelExporter.cs:692-701` writes name/position/parent/tail only) |
| `a9e7674f` prop *listing* | already wider: `UmaViewerUI.cs:570` `PropPrefixes = { pfb_chr_prop, pfb_toon_prop, pfb_rich_prop }`, measured in `docs/ASSET_FAMILIES.md` |
| `6fbeddf7` index/name integrity | `Tools/pmx_inspect.py integrity|names|tails` and `docs/REGRESSIONS.md` rows 13-15 guard the same classes |
| `3353b4bf` "no native physics DLL" | the fork has no `CySpringPlugin.dll` (absent at the merge base too) — but it also has no solver: `umamusume/Gallop/CySpringDataContainer.cs:117-134` maps spring data onto Unity `DynamicBone` |

## 4. Worth adopting — ranked by value ÷ risk of colliding with the exporter/CLI work

**1. Drop zero vertex offsets from morphs** — `c394489c`, `MorphVertexNoiseSqrThreshold`. *An afternoon.*
The fork's `ReadMorph` (`Assets/Scripts/Exporters/ModelExporter.cs:586-669`) writes **every** vertex of every mesh for
every morph (`offsets[vertexOffset + j] = deltaVertices[j]`, line 645). Measured on the 3.8 build's own export
(`BuildDev/uma-3.8/HeadlessExports/special_week_…pmx`, 5,968,699 B): 205 vertex morphs, **302,268 entries of which
260,208 (86.1%) are exact zeros**, i.e. **3.64 MB of 5.97 MB** is morph data that says "move this vertex by nothing".
Dropping the zeros leaves every non-zero offset and every name untouched — which is what the add-on's lookups
(`verify_eye_structure.py`, `verify_face_rig.py`, `pmx_inspect.py names`) actually read. Upstream reached the same
place from the other side (they loosened `1e-6` to `1e-12` to stop losing subtle face motion), so adopt at **1e-12**,
not `1e-6`. Touches `ModelExporter.cs` only; verify with `pmx_inspect.py summary|morphs` on a before/after export and
one Blender import. Zero interaction with the CLI.

**2. Camera helper shader on the Global region** — `b6ef66ba`. *An afternoon.*
The fork still has the pre-fix expression: `UmaViewerUI.cs:196`
`GraphicsSettings.renderPipelineAsset = Config.Instance.Region == Region.Global ? null : …DefaultRenderPipeline;`.
On Global the pipeline is built-in while the helper's material is a URP Lit material, so it draws as a missing-shader
error. `CameraOrbit.instance.CameraTargetHelper` exists in the fork (`CameraOrbit.cs:15`), so the fix ports
line-for-line. Files: `Assets/Scripts/UmaViewerUI.cs` only.

**3. Prop load robustness** — `a9e7674f` (the `LoadProp` half only). *An afternoon to a day.*
`Assets/Scripts/UmaContainerProp.cs:16` still does `entry.Get<GameObject>()` with no bundle check and no prefab
choice; a bundle whose prefab is not the first asset, or a bundle that fails to open, gives an empty prop with nothing
said. The fork has **three CLI call sites** that would benefit from a success/failure signal:
`Assets/Scripts/Cli/UmaHeadlessExport.cs:2101, 2140, 2189, 5145-5146` (prop dump, prop export, prop shot). Files:
`UmaContainerProp.cs`, `UmaViewerBuilder.cs:735`, the `Cli/UmaHeadlessExport.cs` call sites (to report a skip instead
of an empty dump). Conflict risk is moderate — `UmaContainerProp.cs` already differs by 70 lines on the fork side
(`UmaEnvTextureSet.Attach`, prop handles for `docs/POSE_PROPS.md`), so port by hand, not cherry-pick.

**4. Managed CySpring solver instead of `DynamicBone`** — `3353b4bf`. *A week.*
Today the viewer's hair and skirt run on Unity `DynamicBone` parameters derived from the game's spring data
(`CySpringDataContainer.cs:117-134`): a different solver, so physics-driven parts in a screenshot, a recording or a
pose-mode still do not match the game. Upstream's `CySpringSolver.cs` + `CySpringController` is the game's own Verlet
step, collision and skirt handling in managed code. The fork is unusually well placed to *validate* it: the offline
port in `Tools/cyspring_port.py` and `docs/CYSPRING.md` already matches the game's C# to `0.000e+00`, so the viewer
solver can be checked against the same trace rather than by eye. Risk is the reason it is not ranked higher:
`UmaContainerCharacter.cs` is 1,050 fork lines against 1,020 upstream and is the hub of pose mode, physics toggling
(`SetDynamicBoneEnable`, gated by `Tools/verify_pose_mode.py`) and the export snapshot. Files:
`umamusume/Gallop/Cyspring/*` (mostly new to the fork), `UmaContainerCharacter.cs`, `UmaAssetManager.cs`,
`ProjectSettings/ProjectSettings.asset` (script execution order), and `docs/CYSPRING.md` would have to stop saying
"shelved, Tools-only".

**5. Read `docs/pmx-export-standard-and-postmortem.md`** — `6fbeddf7`. *An hour, no code.*
Three ideas in it the fork does not state anywhere: (a) *an export is a transaction* with rollback over the whole
hierarchy's `localPosition/localRotation/localScale`, captured before the preview animation loads — the fork restores
through a `finally` but not a whole-hierarchy snapshot; (b) *position, direction and angle must not share one
converter* (the `min > max` IK crash); (c) an explicit post-build **validation pass** over parent indices, tail indices,
IK targets and per-axis `lower <= upper`. (c) is the one that generalises to the fork's own file even without IK, and
`Tools/pmx_inspect.py integrity` is where it would live.

**6. PMX physics export behind an off-by-default flag** — `880fa30c` … `961db37d`. *A week or more; borderline.*
It is the biggest single feature upstream has that the fork lacks (rigid bodies and joints generated from the game's
CySpring chains and from skirt topology), but the fork deliberately writes `Rigidbodies = new MMDRigidBody[0]` /
`Joints = new MMDJoint[0]` (`ModelExporter.cs:488-489`) and its Blender side builds its own physics from bone names
(`docs/REGRESSIONS.md` rows on damped tracks, `verify_skirt_master_plain.py`). MMD-style rigid bodies arriving in the
same file would be a second, competing physics description. Only worth it if someone wants VMD/MMD-side physics from
an export; the exporter would need `ModelExporter.cs` + a new `PMXPhysicsExporter` hook + `PMXWriter` differences, and
the risk of touching `ModelExporter.cs` is the highest in this whole list.

## 5. Do not adopt

- **The MMD control hierarchy and leg IK** (`026163f8`). The fork exports the runtime skeleton verbatim — game bone
  names, tails aimed at the MMD joint (`ModelExporter.cs:692-711`, `Tools/check_tails.py` at 99.9%), controls filtered
  by name. Adding `センター / グルーブ / 下半身 / 足IK親 / 足ＩＫ` virtual bones renames the joint graph the add-on's
  `Refine Structure`, the morph-name matching and `verify_eye_structure.py` / `verify_face_rig.py` all look up by name.
  It would also put IK constraints into a file the fork's pose mode and damped-track work assume is constraint-free.
- **The Live performance pipeline** (`07f82e9f`, `e35849e6`, `c56209a2`, `961db37d`, …). A second application's worth
  of stage/jukebox/multi-camera code, colliding with the fork's `UmaViewerUI.cs` (+1,240) and `Pose/PoseManager.cs`
  (+219). Nothing in `docs/STATE.md` asks for it.
- **`0c1d371d`'s legacy-code deletion.** It removes decompiled `Live`/`CySpring` classes — and the fork's
  `docs/CYSPRING.md` **depends on that decompiled C# as its only specification**, and `Tools/spring_probe/` compiles
  it. Deleting it breaks the fork's reference implementation.
- **`e362e391`'s duplicate-script cleanup.** Upstream deletes its `StandaloneFileBrowser` and `LegacyCompatibility`
  copies wholesale; the fork never carried that duplication, so applying it would delete files that are the fork's only
  copies.
- **Unity/patch and package bumps** (`ProjectVersion.txt` 62f3, `Packages/manifest.json`, `Obfuz.asset`, Burst AOT,
  TMP CJK font assets). The fork pins 2022.3.62f1 and its own release chain; nothing here is a bug fix.
- **`6b54196c`'s build.yml.** The fork's CI is its own (`Tools/release.py`, `docs/RELEASING.md`); the upstream script
  keys on `bundleVersion` in a different workflow.

## 6. Conflicts to expect

Lines changed on each side since `37f53522` (upstream / fork):

| file | up | fork |
|---|---|---|
| `Assets/Scripts/Exporters/ModelExporter.cs` | 1,538 | 5,766 |
| `Assets/Scenes/Version2.unity` | 4,824 | 7,574 |
| `Assets/Scripts/UmaContainerCharacter.cs` | 1,020 | 1,050 |
| `Assets/Scripts/UmaViewerUI.cs` | 537 | 1,240 |
| `Assets/Scripts/Exporters/VMDRecorder/UnityHumanoidVMDRecorder.cs` | 394 | 1,655 |
| `Assets/Scripts/UmaViewerBuilder.cs` | 1,250 | 104 |
| `Assets/Scripts/UmaDatabase/UmaDatabaseController.cs` | 106 | 392 |
| `Assets/Scripts/Config.cs` | 70 | 274 |
| `Assets/Scripts/Pose/PoseManager.cs` | 46 | 219 |
| `Assets/Scripts/Screenshot.cs` | 33 | 242 |
| `Assets/Scripts/Exporters/TextureExporter.cs` | 12 | 1,439 |
| `Assets/Scripts/Exporters/UnityPMXRuntimeLoader/LibMMD/Writer/PMXWriter.cs` | 96 | 26 |
| `Assets/TextMesh Pro/…/dynamic01 SDF 1.asset` | 8,964 | 1,786 |
| `Assets/Scripts/Settings/UISettingsModel.cs` | 4 | 418 |
| `Assets/Scripts/UI/PageManager.cs` | 11 | 557 |

`ModelExporter.cs` is the wall: upstream *moved bone building out of it* into `PMXBoneExporter.cs`, so a three-way
merge on that file is not a merge, it is a rewrite. `PMXWriter.cs` (LibMMD) conflicts in the one file both sides need
for the same purpose. Upstream's genuinely new exporter files (`PMXPhysicsExporter.cs`, `PMXSkirt*`, `PMXBoneExporter.cs`,
`PMXExportStateSnapshot.cs`, `PMXPhysicsChainCollector.cs`) are add-only and would apply cleanly — but nothing in
`ModelExporter.cs` calls them on the fork's tree.

## What is still uncertain

- Whether the fork's Blender add-on tolerates a shape key whose key blocks cover only the non-zero vertices. Nothing in
  the add-on that I read requires full coverage, and `mmd_tools` does not either, but this is the one thing to prove
  before shipping item 1 — measure it with one Blender import of a trimmed export and `verify_eye_structure.py`.
- Whether any fork gate asserts a *count* of morph vertex entries. I found none (`Tools/verify_*.py` read morphs by
  name), but `verify_export_matrix.py` was not run here, and it is the fleet-wide one.
- Whether the fork's `UmaDatabaseEntry.Get<GameObject>()` already resolves the "first prefab" case upstream fixed in
  `a9e7674f`; reading `UmaDatabaseEntry` would settle it, and would tell whether item 3 is a fix or a no-op.
- Whether upstream's `CySpringSolver` is the same algorithm the fork's `Tools/cyspring_port.py` transcribes, or a
  reimplementation with its own tuning. A diff of the two would settle it and would make item 4 much cheaper or much
  riskier.
