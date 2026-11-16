# Failure points, and what guards each one

Every defect this project has found the hard way, what would have caught it, and whether anything does today.
The rule the list follows: **a failure that can be found again by a command belongs in the list with that
command**; one that cannot belongs in "open" with what it would take.

Run these before shipping anything that touches the exporter, the add-on's operators or the shader libraries.

## Guarded (a command finds it again)

| failure point | what happened | guard |
|---|---|---|
| **index width vs. count** — a pmx that outgrew its 2-byte indices | written without an error, corrupt downstream | `pmx_inspect.py integrity` |
| **morph names longer than a vmd's 15 bytes** | morph tracks silently dropped by mmd_tools / MMD | `pmx_inspect.py names`, and `check` for the eye contract |
| **bone tails not pointing at the MMD joint** | the whole motion rotated about the wrong axis | `check_tails.py` (99.9% of joint selections) |
| **an eye control key that moves the other eye** (add-on ≤ 2.35.19) | `shape_key_mirror` skips vertices it cannot pair, leaving the *source* eye's motion in the mirrored key; rotating one eye bone dragged part of the other (6 of 23 vertices per key) | `Tools/verify_eye_structure.py` — every key moves one eye, each mirror is exact |
| **`symmetry_snap` deforming the eye** (removed in 2.35.20) | moved all 46 eye vertices (median 1.6 mm) to prepare a mirror that then still failed | same gate (`verify_eye_structure.py`) |
| **the normal donor losing the eyelid keys** (2.35.21) | the keys were asked for by the *unified* spelling only, so a mode 0/1 export kept none and the blink artefact returned silently | the gate's donor check, and the review scene's label for every fixture |
| **a label that hides a step** | a review row that said nothing about a step read as "it never ran" | `build_review_scene.py` prints `not run` per step; `verify_review_scene.py` cross-checks each claim against the data |
| **a review render that proves nothing** | the first row ran refine + normals only, so nothing looked shaded | the verifier's per-model opaque coverage in its own projected box |
| **eye control keys "missing" after shading** | the face split moves the frame morphs onto the face piece; a check on the body finds none | the verifier checks every piece of the model |
| **a damped-track toggle that reads off when it is on** | the getter returned from inside its `for bone_name` loop, so only the first bone in the list was ever looked at, and a second press stacked a second constraint | `Tools/verify_physics_panel.py` (both directions, no stacking, missing-first-bone case) |
| **a skirt master that needs rigify** | the master lived inside `rigify_chains` and attached to rigify FK bones, so a rig keeping its skirt family plain (the damped-track case) had no master at all | `Tools/verify_skirt_master_plain.py` (panels found on plain bones, one bone added, no rigify bones, the master turns and flares a panel, idempotent) |
| **face shading that lags a posed character** (add-on ≤ 2.35.38) | the normal transfer sat at the top of the face's stack, above `mmd_armature`, while the donor is bone-parented to `Head`. The transfer writes custom normals in the frame its destination is in when it runs, so the head's rotation landed on them twice - once from the donor's follow, once from the armature. Invisible at rest, and on any posed bone the shading stopped tracking the geometry: at a 180 degree turn the face read as *inverted*, and switching the transfer off "fixed" it because the mesh's own normals ride the skin once. Reported as "shading on the face is inverted when I rotate the character 180", and it survived because every check of this feature was a presence check | `Tools/verify_face_normal_frame.py` - after a real Shading run, the transfer sits below the armature and above the outline shell, and the character turned 90 and 180 degrees on its root bone moves its shading normals by the same angle as its geometry (0.17 deg / 0.56 deg measured, against 16.9 / 97.0 for the old order). It also asserts a re-run migrates an old stack and that the measurement *can* fail |
| **a gate that dies before its first check** (`verify_face_donor.py` since 2.35.21, `verify_donor_count.py` since the hierarchy changed) | both raised `AttributeError` / `ValueError` on the first thing they touched - a constant deleted by the meaning-based key lookup, and a "character tree" that was really just the root empty and the armature - so neither had ever run since. Nothing noticed, because nothing runs `Tools/` | both repaired, and the missing piece is listed under Open |
| **a face rig whose map is wrong** (2.35.41) | the face rig is a data map (`operators/face_rig.json`) from control channels to the game's facial morphs. A wrong row is silent: the control moves *something*, the key moves a little, and the eye looks approximately right until someone looks closely. A hand-wired map of this size already produced exactly that - `Eye_4_R` driven by the **left** lid control in the reference rig this was modelled on. The quietest version is a row aimed at a morph that moves no vertex at all (`Eye_PupilA/B/C` and `Eye_LidHideB_L/R` are empty on 1001: the game scales the pupil with the eye bone instead), and every readback still looks right | `Tools/verify_face_rig.py` - every mapped morph resolves, **moves at least one vertex**, and is the *only* thing these controls drive; each control moves its own morph at +1 and -1 and leaves it at 0 at rest; each control drives its own side and every L/R pair drives both; the gaze morphs (`Eye_XRange`/`Eye_YRange`, owned by Refine Structure) and MMR's mouth vowels are untouched; a second build is a no-op and `remove()` takes everything back out |
| **a panel row that raises on every redraw** | the face-rig row's first version called `face_rig_status(context)` inside `_draw_shading_switches`, which had no `context` - a `NameError` per redraw, invisible to every background run until the draw path was actually called | the same gate's section 7: the switches block is drawn with a recording stub layout, and the build/remove rows and the "Face rig" label have to appear |
| **a pinned family that cannot be set to plain bones** | the ears are pinned to `spines.basic_tail` and their row was a locked label, so `none` (the answer a damped track needs) was unreachable for the one family that needs it | `Tools/verify_rig_plain_bones.py` (default unchanged; `none` really leaves the bones plain; the pin still types them) |
| **a config edit the viewer ignores** (3.5, 5 Nov 2026) | `ViewerShortcuts` in `Config.json` had no effect: the shortcuts were built in `UmaViewerUI.Awake` and read `Config.Instance`, which `UmaViewerMain.Awake` had not created yet, so they silently bound `Config.DefaultViewerShortcuts()` - under a binding log that looked right, because the shipped file equals those defaults. Nothing failed, nothing warned | `Tools/verify_keybinds.ps1` — runs the player against a probe `Config.json` (rebound keys, an unknown action, an unknown key) and asserts the log: the file's keys are bound, both bad entries are reported, and the context rules hold |
| **a pose mode that still answers the viewer's hotkeys** (3.5) | the pose mask suspended only navigation and recording, so `E` (export) and `R` (rain look) still fired mid-pose - the two a posed user hit | the same gate's `UMA_SHORTCUT_PROBE=1` lines: every binding must be `SUSPENDED` in the `posing` context, `FIRE` in `idle`, and suspended in `flying` only when it is on a key the camera flies with |
| **an operator no panel draws** | `uma.build_morph_drivers` was reachable only from F3 while the Morphs panel told the user to run it | the same script records the panel's layout calls and requires the row |
| **a shader that ships the maths for a feature nobody enabled** (add-on 2.35.0 → 2.35.42, removed in 2.36.0) | the dual-texture feature (the exporter's `wet=`/`dirt=` maps) put its maths **in the shipped library** rather than at run time. Because the master material is copied per material slot, the 4 wet image/mix pairs plus the `Dry/Wet` value node arrived in **every copy of every shaded model** - `Uma Shader` went from 20 nodes to 42 - and the shared group grew three interface sockets and a 6-node dirt block, for two texture sets that are off by default and that most exports do not have. Nothing raises and nothing looks wrong: the nodes simply sit there, undriven, in models whose author never asked for them. It was paid for on every model for five releases before anyone noticed the model had not changed | `Tools/verify_shader_library.py` - asks the four questions whose answers were all "no" before the removal: no weather-named node in either `.blend`, no `Dirt Map`/`Dirt`/`Dirt Tint` socket on any group, no `Wet & Dirt` section in either manifest, and every node a manifest names exists in the library it ships with (plus that the code no longer drives the two tokens). Red on the 2.35.42 tree on 5 of its 6 checks - the fifth being the last one added: the libraries are stamped `(5, 2, 44)` while that tree's manifest declares a floor of `4.2.0`, which is a claim 4.2 cannot honour (it refuses a 5.x stamp outright) - green on all six after; `--selftest` tampers with the data and requires each check to go red, so "it crashed" and "it passed" cannot look alike. `Tools/strip_shader_weather.py` is what removed it, and records why `git revert` could not: all 28 feature commits conflict against today's tree. See [`PMX_EXTENSIONS.md`](PMX_EXTENSIONS.md#the-texture-variants) |


## Open (no automated guard yet)

| failure point | how it shows | what a test would do |
|---|---|---|
| **orphaned drivers after a library rename** (fixed in 2.35.22, unguarded) | a build that renames a node orphans the drivers written by the previous one: `status()` undercounts, `unhook()` leaves them, each re-hook adds another | hook a model, rename a node a row addresses, `unhook()`, assert zero owned drivers left and no duplicates after re-hook |
| **a renamed setting key** | the user's value is silently ignored and the row shows its default | shade a model, rename a key in the manifest, assert the report says "N settings this add-on does not know" |
| **a renamed role / source tag** | the copies stop being found and `Shading` builds a second set beside the first | assert one copy per material after two Shading runs, with the tag renamed between them |
| **a shader id that disappears** | copies keep `uma_shader_source` naming a manifest that no longer exists | assert the report names it |
| **`uma.build_morph_drivers` returning CANCELLED on notes** | the label says `cancelled` for a step that worked (dead morph names after the face split) | decide the contract: `FINISHED` + a warning report, or document CANCELLED as "ran with notes" |
| **mouth morphs unresolvable in modes 0/1** | latent: nothing looks a mouth morph up today | `naming.parse` must classify `Mouth_2_0`-style names, or the lookup must accept a tag-embedded side |
| **`naming.parse` misclassifying short names as unified** | `convention()` returns `unified` on a pure mode-1 file, so `target_name()` would write `Ear_Kanasi_L` there | a resolver test over all three spellings (the audit measured the current behaviour) |
| **texture variants / wet-dirt wiring** | `PmxTextureVariants` is on by default, so every export carries the rain and dirt maps - but nothing automated shades one and asks whether the add-on bound them, so a binding that silently stops working is only caught by eye | shade one variant-carrying fixture, assert the add-on binds the `wet=`/`dirt=` maps and its report has no failed check |
| **nothing runs the gates** | a verifier can raise on its first line and stay "green" for a dozen releases; two here did exactly that (see the guarded row above). A gate nobody invokes is a comment | a runner that executes every `Tools/verify_*` against one fixture and fails on a traceback or a missing `RESULT:` line, so "it crashed" and "it passed" cannot look the same |
| **both shaders** | only one shader is exercised per run | a two-fixture review scene (done: `--fixtures` with a `shader` per fixture), extended into the automated runner |

## What a review row is for, and what it is not

A review scene records a *state* a person can judge: models side by side, one line per step per model, and the
add-on's run report embedded in the file. It is not the regression net — the lists above are — but it is how a
green run gets checked against what the picture actually shows, which is the one thing assertions cannot do.

## The test dataset (the axis list this implies)

Ordered by what has actually broken, not by what is easy:

1. **morph naming 0/1/2** — only matters for the *non-shading* steps (eye controls, donor keys, resolver), which
   is exactly why the mode row looks identical when shaded. Keep it for those assertions, not for looks.
2. **shader** — `umashader-0.2.6` against `spork-1.0`; the look is the thing under test.
3. **texture variants on/off** — wet/dirt wiring is only exercised when they are on.
4. **face normals on/off** — the donor and the split change the object graph.
5. **A-pose on/off, extra morphs on/off** — motion compatibility and the deploy keys.
6. **a second rig** (1087 next to 1001) — bone counts and layouts differ (430 vs 437).

Not yet in a runner: only the fixture list exists (`--fixtures manifest.json`), because the automated assertions
want the same fixtures the review scene uses.



