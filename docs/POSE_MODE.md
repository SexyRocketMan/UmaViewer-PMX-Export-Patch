# Pose mode's round trip, its gizmo, and its keys

Pose mode is a switch over three things — the character's `Animator`, the animator's IK rig, and the handle
canvas — and both directions of that switch have failed silently in ways that a still frame cannot show. This
is what each piece is meant to do, what broke, and the one command that finds each break again.

## Entering and leaving, as the numbers have it

| | what happens | what it has to leave behind |
|---|---|---|
| **entering** | eye tracking off, dynamic bones off, handle canvas on, the pose IK built, the `Animator` **stopped** | the pose that is on screen, frozen - the user is about to edit it |
| **leaving** | the backup pose saved, eye tracking and dynamic bones **put back as they were found**, handle canvas off, the `Animator` **started** again, the pose IK destroyed | the animation the user was looking at, playing again |

### "Look at camera" after leaving pose mode

Reported as *"after going out of pose mode, the character goes into 'look at camera' mode - even though it's
disabled."*

Pose mode borrows two model settings - the look-at solve and the dynamic bones - because both fight a hand
posed rig. It used to hand them back **switched on** rather than as it found them:
`SetEyeTrackingEnable(true)` and `SetDynamicBoneEnable(true)` at the end of `DisablePoseMode`. On a viewer
whose default for the look-at row is *off* (it is: the solve bends the spine on top of the clip, which a
recorded motion then carries - see `docs/CLI.md`), that means every user, first session, after any pose.

`PoseManager` now records both settings on the way in and writes them back on the way out, through the
property setters so the panel's toggles stay in step with what the character is doing. The probe reports both
on every checkpoint and `Tools/verify_pose_mode.py` fails if either one differs across the round trip.

### The T-pose on the second visit

Reported as *"if a character is in some pose via an animation clip she retains the pose, which I would
expect — but after leaving pose mode and going back to it, she goes into a broken T-pose."*

Two separate faults, both measured on character 1001 with `anm_rac_type01_run02_stride` playing:

1. **Re-enabling an `Animator` does not resume where it stopped.** It re-initialises and applies the
   avatar's *default* pose — the rig's T-pose — and only reaches the state machine's motion afterwards. So
   leaving pose mode always flashed a bind pose, and leaving and re-entering quickly froze it there, because
   the animator was stopped again before it ever got back to the clip.
2. **Building the pose IK writes the arms.** Adding a `FullBodyBipedIK` to a rig an `Animator` is driving
   lands `Arm_L` and `Arm_R` on the same mirrored angles — measured: both to `(355.9, 179.5, 270.0)` /
   `(355.9, 180.5, 270.0)` where the clip had them at `(333.8, 183.1, 199.4)` / `(3.9, 181.0, 337.7)`.
   Entering pose mode builds this component **every time**, which is why the first visit looked fine and the
   second froze a bind pose.

The fault was isolated by environment variable: with the IK build skipped, the second visit kept its pose —
which named the culprit. But *fixing* it took longer than finding it, and the shape of the fix is the
interesting part:

| attempt | what happened |
|---|---|
| snapshot the bones, build the IK, restore them | loses the race: neither write happens during the call. Measured — the arms are right at the step that enables the animator, right one frame later, and at the bind pose on the frame **after** that |
| restore the pose in `LateUpdate` for three frames | right idea, wrong capture point: on a leave-and-re-enter the second capture read the bones mid-flight, so the hold held the pose the animator happened to be showing between the two calls |
| **hold the pose and let a running hold win** | what is here now: `PoseManager.BeginPoseHold` records the pose *before* the animator is started again (or the IK built), and `KeepPose` re-applies it in `LateUpdate` for `RestorePoseFrames` (3) frames. `LateUpdate` is the last write before the frame is drawn, so the bind pose is never displayed; and a hold that is already running is extended rather than re-captured, which is what makes leaving and coming back in the same frame safe |

The capture point is the whole trick: **what to hold is the pose that was on screen**, so it has to be read
before the call that changes it, not after.

### The gizmo that outlived the mode

Nothing told the transform gizmo that pose mode had ended. `HandleManager` hides the handle images and
disables their colliders, so nothing new can be picked, but the gizmo keeps its own `targetRoots` — so
leaving pose mode left the axes, and the selected object's highlight outline, drawn over a character that
could no longer be selected. `TransformGizmo.DropSelectionOutsidePoseMode` now clears the selection when the
mode is off.

That check lives in `TransformGizmo` and not in `PoseManager` for a structural reason: the gizmo is its own
assembly (`Assets/Scripts/Pose/RuntimeGizmo/RuntimeGizmo.asmdef`) and references `umamusume`, not the other
way round, so `PoseManager` cannot name a `TransformGizmo`. Keeping the reaction on the gizmo's side keeps
the dependency pointing one way.

## The keys that did nothing

The gizmo's mode keys are `changeModeHotkey` + `W`/`E`/`R`/`Y` (`Alt`+… for move, rotate, scale, all), plus
`Z`/`C`/`X`/`S` for pivot, centre, space and scale type. **The modifier is whatever the scene serialises**, and
the scene had `304` — `KeyCode.LeftShift` — while the C# default, the on-screen help panel and
[`KEYBINDS.md`](KEYBINDS.md) all said `LeftAlt`. `SetSpaceAndType` returns early on
`if (Input.GetKey(ActionKey))`, and `ActionKey` is also `LeftShift` in the editor, so **in the editor the
gizmo's hotkeys could never fire at all**; in a built player `ActionKey` is forced to `LeftControl`, which is
why the same build could behave differently from the editor.

The scene now serialises `308` (`LeftAlt`), so the keys are `Alt+W`/`Alt+E`/`Alt+R`/`Alt+Y`, `Alt+Z`,
`Alt+C`, `Alt+X`, `Alt+S` in both hosts:

| KeyCode | value | why it matters here |
|---|---|---|
| `LeftShift` | 304 | `ActionKey` in the editor, and `AddSelection` — so it cannot also be the mode modifier |
| `LeftControl` | 306 | `ActionKey` in a built player (`TransformGizmo.Awake`), plus snapping and remove-selection |
| `LeftAlt` | 308 | free in every mode, and what the tooltip and `KEYBINDS.md` already claimed |

## Checking it

`Tools/verify_pose_mode.py` drives the round trip in a batch run and asserts five things:

* **entering pose mode moves nothing** — the frozen pose is the pose that was on screen (this is where the IK
  build's bind pose shows up);
* **the clip resumes** — well after leaving, the animator's state has moved on from the frame it was left
  on. Without this the hold could be silently pinning the animation and every other check would still pass;
* **re-entry freezes what was on screen** — including the harshest case, leaving and re-entering in the same
  frame;
* **the animator ends up on the right side** — off while posing, on outside it, and carrying a clip;
* **the borrowed settings are handed back** — look at camera and the dynamic bones are the values they had
  before pose mode, not switched on;
* **the gizmo drops its target** when pose mode ends, with at least one selection made first so the check is
  not vacuous;
* **the mode keys are reachable** — the scene's `changeModeHotkey` is `LeftAlt`, i.e. neither of the two
  values `ActionKey` takes.

The `[pose-step]` lines the switch prints are a **diagnostic, not an assertion**: they are printed inside the
call, and the writes under test land a frame or two later, so a step line can legitimately show a pose that
is corrected by the end of that frame. Keeping them out of the assertions is what stopped this gate from
flapping between green and red on identical code.

```powershell
python Tools/verify_pose_mode.py --selftest    # nine synthetic logs, no editor needed
python Tools/verify_pose_mode.py --scan        # one editor boot, then every check
python Tools/verify_pose_mode.py --log Logs/headless_export_20261114_133721.log
```

`--selftest` is not decoration. The first version of this gate matched **no** `[pose-step]` line at all (the
step labels carry a second colon) and reported a clean pass on a log that contained both faults; it now counts
each probe tag against what parsed, so a format change fails loudly instead of emptying the check.

Measured against the runs from before the fix, the gate reports exactly what was reported by hand:

```
- re-entering pose mode moved the character: (350.7,186.4,196.5)/(346.4,187.1,333.0) became (355.9,179.5,270.0)/(355.9,180.5,270.0)
- the gizmo still targets 'Sp_Hi_Tail0_B_00' with pose mode off
```

## What is not covered

* **No key can be pressed in batch mode.** The mode keys are checked as a configuration fact (which key the
  scene names, against the keys `ActionKey` takes), not by sending input. A binding that is right in the
  scene and broken in `SetSpaceAndType` would still pass.
* **A user's own pose is still lost on leaving.** This is documented behaviour, not a fault: leaving pose
  mode starts the animator, which overwrites the edits. `DisablePoseMode` saves a backup pose
  (`UIPoseContainer.CreateBackupFromScene`) for exactly that reason.
* **The IK mode itself is not exercised.** The probe builds the rig and checks that building it moves
  nothing; whether `Space`-toggled IK then solves correctly is a separate question, and a harder one to
  check without a picture.

## Where the code is

| file | what changed |
|---|---|
| `Assets/Scripts/Pose/PoseManager.cs` | the pose hold (`BeginPoseHold`/`KeepPose` in `LateUpdate`), the animator state capture/`Play` restore, and the `[pose-step]` probe |
| `Assets/Scripts/Pose/RuntimeGizmo/TransformGizmo.cs` | `DropSelectionOutsidePoseMode`, the `[gizmo-probe]` probe, and `InPoseMode` |
| `Assets/Scenes/Version2.unity` | `changeModeHotkey` 304 → 308 |
| `Assets/Scripts/Cli/UmaHeadlessExport.cs` | `UMA_POSE_PROBE=1` drives the round trip in a batch run |
| `Tools/verify_pose_mode.py` | the gate |

## Related

[`POSE_PROPS.md`](POSE_PROPS.md) - moving a prop in pose mode; [`KEYBINDS.md`](KEYBINDS.md) - every key the
project reads, and the modes that suspend them.
