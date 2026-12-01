# Moving a prop in pose mode

Pose mode moves things through exactly one mechanism, and a prop was never part of it. It is now: a loaded
prop carries a handle for the object and a handle for each bone of its own rig, so a pose can put the prop
where the picture wants it and open its covers, pages or fragments.

## Why it did not work before

Nothing in the gizmo knows what a "poseable thing" is. The chain is short:

1. `TransformGizmo` sits on the main camera and its `Update` calls `GetTarget()` on every frame, posing or
   not (`Assets/Scripts/Pose/RuntimeGizmo/TransformGizmo.cs`).
2. `GetTarget()` raycasts against `selectionMask`, which in `Version2.unity` is `m_Bits: 16777216` - **layer
   24, `UIHandle`, and nothing else**.
3. Whatever it hits must carry a `UIHandle`; the gizmo then moves `handle.Target`.
4. Pose mode's only part is visibility: `HandleManager.Update` calls `ForceDisplayOff(!poseModeOn)` on every
   handle, and a hidden handle has its collider disabled. So handles are pickable in pose mode and only there.

A character has had handles since pose mode shipped (`UmaContainerCharacter.SetupBoneHandles`). A prop never
got any, so there was nothing to click. That is the whole gap - the gizmo needed no change.

## What a prop is, and where its bones come from

A prop is not a character with a different mesh. It is a single skinned renderer on a little rig of its own,
whose bones are named for what they move: a book's `Cover_L`/`Cover_R` and its pages `Page0_0`/`page0_1`, a
prop's `Frag1_C_00`/`Frag2_C_00`, a tea set's `Tea0_C_00`/`Saucer_C_00`
([`ASSET_FAMILIES.md`](ASSET_FAMILIES.md)).

So the skins *are* the bone list. `UmaContainerProp.PropBones` takes every transform a `SkinnedMeshRenderer`
names, once each, and nothing else - walking the transform tree instead would offer mesh nodes, locators and
colliders as if they were joints, and would miss nothing the skins name.

## Measured

The `-umaScanProps` log now carries the handle inventory, so these are the numbers the gate checks:

| sample | bones per prop | handles built | animator / spring / dynamicbone |
|---|---|---|---|
| 45 `prop`-family props (`prop1001`..`prop1012`) | 1 for most - a single `Root`, which is the whole object | 2 | 0 / 0 / 0 on every one |
| `pfb_chr_prop1003_00`..`_16`, the books | 9 (`Root`, `Page0_0`, `page0_1`, `Page1_0`, `page1_1`, `Page2_0`, `page2_1`, `Cover_R`, and `Cover_L` on `_10`) | 10 | 0 / 0 / 0 |
| `pfb_chr_prop1010_00` | 14 (`Root`, `Frag_Root`, `Frag1_C_00`..`_03`, `Frag2_C_00`..) | 15 | 0 / 0 / 0 |
| `pfb_toon_prop1001_00` | 18, of them 16 hand bones | 19 | 0 / 0 / 0 |

Two things follow. Most props are a single `Root`, so their bone handle sits exactly where the object handle
does and the feature is, for them, "move the prop". The parts that make it worth building are the minority
with real rigs, and they are small: 9 to 18 handles, not the 400 a character carries.

The last column is the reason bone dragging is expected to hold: nothing on a prop writes its bones. A prop
whose own `Animator` played a clip, or one carrying a `CySpring`/`DynamicBone` chain, would take a drag and
then put the bone back on the next frame - the scan reports those counts, and a prop that ever shows one is
worth looking at before believing its handles work.

## What you get

* **One object handle** on the prop container (teal at scale 0.8 - not the character root handle's red,
  because both can be on screen at once), with Reset All / Position / Rotation / Scale and **Reset All
  Parts**, which puts every bone back as one undo step.
* **One handle per bone** of the prop's rig, orange and smaller than a character's bone (0.3 against 0.65,
  and 0.15 for a dynamic bone), with the same reset popup a character bone has.
* **Undo/redo, multi-select and snapping** - the gizmo's own, unchanged: a prop handle is an ordinary gizmo
  target, so `Ctrl`+click selects it beside a bone and the drag is one `TransformCommand`.
* **The camera stays out of the way**: `CameraOrbit` returns while `HandleManager.InteractionInProgress`,
  which the gizmo sets for any drag, prop or bone.
* **Prop handles are on by default** (`BoneTags.Prop`, added to `HandleManager.enabledHandles`) and have no
  toggle in the panel. Adding one is a scene edit and nothing else: `ToggleBonesVisible("Prop")` already
  works.

## The handles are exported as bones

A handle is a child of the thing it moves, and the exporter takes **every transform** under the root -
`ModelExporter` strips only `Col_` collider nodes (`bones.RemoveAll(o => o.name.Contains("Col_"))`). So a
handle node becomes a bone in the PMX, exactly as a character's do:

| export | bones in the PMX | of them handles |
|---|---|---|
| `pfb_chr_prop1003_00`, before this change | 12 | 0 |
| `pfb_chr_prop1003_00`, after | 22 | **10** - `Root_Handle`, `Cover_L_Handle`, `Cover_R_Handle`, the six page handles, and `pfb_chr_prop1003_00_Handle` for the object |
| character 1001 costume 00 - unchanged by this work | 437 | **160** (`Sp_Hi_MSkirt0_B_02_Handle` and every other bone handle) |

This is not new and not prop-specific: character exports have carried their handle nodes since pose mode
shipped, which is where [`CLI.md`](CLI.md#known-harmless-warning)'s known-harmless `not found bone
Ankle_L_IK` warning comes from - the handle node is `Ankle_L_IK_Handle`, and the recorder names the bone
without the suffix. A prop pays `1 + its bone count` of them, so 2 for the common single-`Root` prop, 10 for
the book, 19 for the largest measured - against the 160 a character already carries. They are empty nodes with
no vertices weighted to them.

It is listed under Open in [`REGRESSIONS.md`](REGRESSIONS.md) rather than fixed here: filtering
`UIHandle` objects out of the export would renumber every bone in every file and has to be measured against
that warning before it is safe.

## What it does not do

* **Scenes are not movable**, deliberately. A map loads through the same `UmaViewerBuilder.LoadProp` call,
  and `UmaViewerUI.IsPropAsset` is what separates them. Selecting a scene would make the gizmo walk every
  descendant and append its outline material to **every renderer** in it
  (`TransformGizmo.AddTargetHighlightedRenderers`), which is a character's handful of renderers against a
  map's hundreds - and a scene is not what a pose arranges. The gate asserts a scene gets zero handles.
* **One prop at a time.** `CurrentOtherContainer` is a single field and `LoadProp` destroys the previous
  container, so this is "move the prop", not "compose a set". Two props in one scene is a separate feature.
* **The placement is not saved.** Pose files (`PoseData`) carry the character's bones and morphs; a moved
  prop is a runtime arrangement. Leaving pose mode does not reset it, but reloading the model or the prop
  does.
* **Held props are a different thing.** An `attach` prefab is retargeted onto the character's own bones
  (`UmaViewerBuilder.LoadAttach`), so it moves with the body it is worn on and never becomes a prop
  container.

## Checking it

`Tools/verify_pose_props.py` reads a `-umaScanProps` log - the same load path the prop panel uses - and
asserts the parts of this that can silently rot:

* every prop has exactly **one** object handle and **one bone handle per bone its skin names**;
* every handle is on the **`UIHandle` layer**, because a handle one layer off is invisible and unpickable and
  looks exactly like a feature that was never built;
* a **scene** carries none;
* at least one scanned prop has **parts**, or the bone half of the claim is about nothing.

```powershell
python Tools/verify_pose_props.py --selftest        # proves the gate can fail, no editor needed
python Tools/verify_pose_props.py --scan            # one editor boot, then the checks
python Tools/verify_pose_props.py --log Logs/headless_export_20261113_233453.log
```

`--selftest` runs six synthetic logs - a good one, a build with no handles, an off-layer handle, a handled
scene, a short bone count, and a sample with nothing rigged - and requires each to come out the way it
should. Run it after touching the scan line: the gate parses that line, so a reworded summary silently
disarms it.

## Where the code is

| file | what changed |
|---|---|
| `Assets/Scripts/Pose/Handles/UIHandlePropRoot.cs` | new: the object handle and its reset popup |
| `Assets/Scripts/UmaContainerProp.cs` | `SetupPropHandles` and `PropBones`, the handle build |
| `Assets/Scripts/UmaViewerBuilder.cs` | `LoadProp` calls it, for prop families only |
| `Assets/Scripts/Pose/Handles/HandleManager.cs` | `Prop` is in the default enabled tags |
| `Assets/Scripts/Pose/SerializableBone.cs` | `BoneTags.Prop`, appended so saved poses keep their numbers |
| `Assets/Scripts/UmaViewerUI.cs` | `IsPropAsset` is public - pose mode asks the prop panel's question |
| `Assets/Scripts/Cli/UmaHeadlessExport.cs` | the scan line reports the handle inventory |
| `Tools/verify_pose_props.py` | the gate |

## Related

[`POSE_MODE.md`](POSE_MODE.md) - the mode this feature lives in: what entering and leaving it does to the
animator and the gizmo, and the keys that drive the gizmo.
[`KEYBINDS.md`](KEYBINDS.md) for why pose mode owns the keyboard; `TransformGizmo` reads no new key here.
