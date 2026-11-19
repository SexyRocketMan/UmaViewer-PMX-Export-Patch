# Engine versus Blender: how the outline comparison is made

The question this answers is the only one that matters for the outline work: **does the shell we build in Blender
draw the line the game draws?** Everything else - the normal set, the width, the switch - is machinery in service of
that, and machinery can be measured without ever being right. So both renderers are asked the same question, from
the same camera, and the answer is compared as pictures and as numbers.

## The protocol

One camera spec, `Tools/outline_views.json`, read by both sides: an azimuth around the character, an elevation above
the target, a distance as a multiple of the model's height, and a 50 mm lens on a 36 mm sensor - 39.6 degrees, which
is exactly what the viewer's `--screenshot` uses (`camera.fieldOfView = 39.6f`, "what a 50 mm lens on a 36 mm sensor
sees"). Four views: front, three-quarter, side, and an upper-body portrait.

**The engine side** (`Tools/capture_outline_views.ps1`):

```
./Tools/capture_outline_views.ps1 -Char 1030 -Costume 00 -Out <dir>
```

renders each view twice - as the game draws it, and with `_GlobalOutlineWidth` set to 0 through the existing
`--shot-global Name=value` flag, which reaches `Shader.SetGlobalFloat`. That is the game's own global width, the
number the `Outline` pass multiplies everything else by, so zeroing it switches the whole pass off. (The first
attempt used `--shot-float _OutlineWidth=0`, which is *per material* and reached only 6 slots - it would have
isolated part of the outline and called it the outline.)

**The Blender side** (`Tools/render_outline_views.py`, run against the user's own `rice_inspection.blend`):

```
blender --background rice_inspection.blend --python Tools/render_outline_views.py -- \
        Tools/outline_views.json <dir> --fit <the engine directory>
```

renders each view three times: `none` (the outline modifier switched off), `geometry` (`Use Exported Outline
Normals` off - the shipped group's own arithmetic, what the add-on did before 2.38.0), and `exported` (on - the
offset wired from the game's outline normal set).

**The outline is then isolated by subtraction, the same way on both sides**: engine `game - game_nooutline`, Blender
`mode - none`. Neither renderer gets to define what counts as the outline, so a difference in the two numbers is a
difference in the line rather than in the estimator. `Tools/compare_outline_renders.py` does that, writes
`compare_<view>.png` (engine beauty, engine outline, Blender beauty, Blender geometry outline, Blender exported
outline) and prints per view: outline pixels, share of the frame, and the median run of consecutive outline pixels
along rows and columns - a proxy for thickness where the line is near vertical or near horizontal.

## One camera, stated once, placed by two renderers (`--shot-camera`)

The fitted framing below works, and it is the wrong tool for asking whether the *line* is right: the fit chases
whatever the engine drew, so a difference in framing can be absorbed into the answer. The user's inspection file has
four cameras they composed themselves (`Camera`, `Camera.001`, `Camera.002`, `Camera.003`; all 50 mm, 1080²), and the
protocol now states those instead of fitting anything.

The two worlds have nothing in common to state a camera in - the viewer's up is **+Y** and the character faces
wherever its head bone points; the imported pmx's up is **+Z** and it faces **-Y** - so nothing is converted. A camera
is stated as **nine numbers**: position, viewing direction and up, each as components along the character's own
**right / up / forward**, position in units of its height from the centre of its frame, the two directions unit length.

```
position/forward/up = (a, b, c)  ->  centre + height * (a*right + b*up + c*forward)
```

`right = up x forward` is the same construction in both worlds (+Z x -Y is +X, and Unity's +Y x +Z is +X), which is
what makes component *a* mean the character's right on either side. Where each side gets it:

| side | reads | places |
|---|---|---|
| engine | `--shot-camera px,py,pz,fx,fy,fz[,ux,uy,uz]` | `CaptureGameScreenshot`, from its own skeleton |
| Blender | `camera: {position, forward, up}` in the spec | `render_outline_views.py`, `stated_placement()` |
| both | `Tools/outline_frame.py` | - |

The nine numbers come out of the blend, not out of anybody's notes:

```
blender --background rice_inspection.blend --python Tools/probe_outline_cameras.py -- \
        --json Tools/outline_cameras.json --views Tools/outline_views_cameras.json
./Tools/capture_outline_views.ps1 -Char 1030 -Costume 00 -Out <dir>\game -PinPose 0 \
        -Specs Tools\outline_views_cameras.json
blender --background rice_inspection.blend --python Tools/render_outline_views.py -- \
        Tools\outline_views_cameras.json <dir>\blender
python Tools/compare_outline_renders.py --game <dir>\game --blender <dir>\blender --out <dir>\compared \
        --views camera,camera001,camera002,camera003
```

**`-PinPose 0` is not optional here.** The unit is made of bone positions, so an unpinned run measures a different
frame each time - the idle animation is at a different time, the skeleton box moves, and the camera moves with it.
Measured: the same build, same stated camera, unpinned, framed the character at **0.637 and then 0.380** of the frame.

### The order is pose, then frame, then camera

The first implementation settled the pose *after* measuring the frame, and that is silent: the camera was derived from
a pose the render did not show. It is what put those two runs 0.637 and 0.380 apart. `CaptureGameScreenshot` now turns
physics off - and, for a stated camera, re-applies the pose the way `ModelExporter` does - **before** it measures the
skeleton and places the camera. With that order and `-PinPose 0`, two runs agree: framing shares identical to three
decimals and the numbers below reproduced exactly.

### The unit had to be measured, and the obvious choice was wrong

The statement needs a *unit*, and the first version used the bounds the viewer already had: the box around every
renderer on the character. That is wrong, and the picture said so before any number did - the engine framed the tips
of two ears while Blender framed the face. Measured with `UMA_SHOT_PROBE=1`, which prints every renderer's own box:

* the engine's `M_Body` reports **1.75 x 2.66 x 4.33** for a 1.59-unit character, and that one renderer is the whole
  of the total; it is an *asset-level* box that spans every morph's reach, not the posed model, so a camera scaled by
  it stands **1.721x** too far away;
* the character's **skeleton** is the same in both - and getting there took two steps: `InitBoneTransform` is the
  *body* mesh's bones plus the controls above them, **115 bones topping out at 1.2329** (the ears and hair are other
  meshes), where unioning every skinned bone gives **328 bones and 1.5444**;
* Blender's armature gives **427 bones and 1.5444** - the same height to four decimals, which is the agreement that
  makes the number portable.

So the unit is the skeleton, and `Tools/verify_shot_camera.py` asserts it rather than trusting it: it fails if the
renderer box ever stops being visibly different from the skeleton (measured 1.72x).

### Roll is not optional

Three of the four cameras are rolled - **11.25, 11.25 and 21.30 degrees** - so a six-number statement would quietly
straighten them. The up triple is optional in the flag and always written by the probe; the gate measures what
dropping it costs (8.92 degrees on its own rolled fixture).

```
blender --background --factory-startup --python Tools/verify_shot_camera.py -- \
        BuildDev\shot_camera_gate.txt --blend rice_inspection.blend --views Tools\outline_views_cameras.json
```

Ten checks, all passing: a stated camera lands back on the matrix it was stated from (gap 0.00e+00 units and degrees),
the two worlds agree about it as invariants (2e-6 over distance / elevation / azimuth / look), a permuted statement
lands 1.13 units away (so the round trip is not vacuous), the roll has to travel, the unit is the skeleton, the
parser reads what the probe writes, **every camera in the file round-trips to its own matrix** (worst 1.0e-6), the
file's frame is the skeleton's and not a mesh box, the rolled cameras are carried with their roll, and the spec on
disk carries the same numbers as the file.

### First data on the user's own cameras (Thickness 0.1, the file's own value)

Framing agreement comes first, because it is what makes the rest about the line: `compare_outline_renders.py` now
prints, per view, how much of the frame each side fills and how far the two silhouettes overlap (IoU).

| view | engine / Blender of frame | overlap (IoU) | engine outline | Blender, geometry norms | Blender, exported set |
|---|---|---|---|---|---|
| camera | 0.637 / 0.615 | **0.955** | 60,392 px (9.48 px thick) | 65,974 (+9%) | 47,316 (-22%) |
| camera001 | 0.327 / 0.328 | 0.406 | 22,512 px (4.70) | 20,020 (-11%) | 17,740 (-21%) |
| camera002 | 0.617 / 0.666 | 0.590 | 24,582 px (3.82) | 82,240 (+234%) | 21,364 (-13%) |
| camera003 | 0.448 / 0.483 | 0.730 | 46,118 px (9.23) | 38,520 (-16%) | 31,044 (-33%) |

Three things read off it:

* **The cameras are the same camera.** `camera` overlaps at 0.955 with the same coverage and its centre off by 0.000 -
  a front portrait on both sides. The angled views overlap 0.41-0.73 *at matching coverage* (0.3-8% apart), which is
  a difference in **what is in the pose**, not in the framing: the engine is playing an idle frame and draws a race
  bib the blend's body does not have. That is the next measurement, and it is now possible to ask it, because the
  framing is no longer free to move.
* **`exported` is consistently thin at 0.1** - 13-33% under the engine on all four cameras (7.08 px against 9.48 on
  the portrait). Since coverage is linear in `Thickness`, that points at ~0.12-0.14, consistent with the 0.125 the
  fitted sweep found.
* **`geometry` is the erratic one, and the user's own cameras show it worst**: +234% on `camera002` where the same
  mode is -11% on `camera001` - two cameras with the *same* orientation a little apart. That is the shipped group's
  view-ray term (78% of its displacement) responding to where the camera stands, which `exported` does not do. On the
  earlier fitted cameras the same comparison put `geometry` 20-50% over and `exported` 0-17%; at these cameras
  `exported` is the stable one and `geometry` ranges from -16% to +234%.

### What this replaces, and two traps

The `--fit` path is still there for the formula framing (`outline_views.json`), and a spec carrying a `camera` block
skips it on purpose: fitting a stated camera would move exactly the thing both sides were told to share. A fit is
still useful *after* a stated run - as the measurement of how far the two framings disagree.

* **The compositor has to stay off** for these renders, and that includes the AOV mix. `Render Layers.outline` drives
  a mix that can replace the whole image; with it on the alpha comes back opaque, and a silhouette read from alpha
  then measures nothing. The renders here set `use_compositing = False` and `film_transparent = True`.
* **In Blender 5.2+ `scene.node_tree` no longer exists** - the compositor is `scene.compositing_node_group` (in this
  file, a 5-node tree named `Scene Compositor`). `use_compositing = False` still works because it is a render flag,
  but a tool that pokes the compositor through the old attribute will do nothing and raise nothing. That is the
  silent-failure shape `docs/REGRESSIONS.md` exists for.
* **An engine run is not reproducible pixel for pixel, and that is measured rather than assumed.** Two runs of the
  *same* build differ in **1.34% of their pixels** (mean |delta| 0.0013, max 0.89) even with `-PinPose 0`; what pinning
  fixes is the *geometry* - the two pinned silhouettes agree at **IoU 0.9985** and 0.3922 against 0.3923 of the frame.
  So the framing is reproducible and a PNG hash is **not** evidence that anything changed: the first attempt to A/B the
  shot pose by hashing reported a difference that turned out to be this noise.

Still open: `--shot-distance`, `--shot-elevation` and now `--shot-camera` are not in `docs/CLI.md`; that file carries
another session's uncommitted work, so it stays untouched here.

## Framing had to be measured, not computed

The two sides cannot be framed by the same formula, and the reason is worth keeping: the viewer frames from the
bounds of **every renderer on the character**, which on 1030 are 2.66 tall by **4.33 deep** - the tail and the hair
reach far past the body - so `distance = 1.9 x bounds height` leaves the model filling about a third of the frame,
while the Blender side (1.59 tall) filled nearly all of it. So `--fit` measures the *reference silhouette* in the
engine's own PNG (its alpha) and moves the Blender camera until the model fills the frame the same way: distance
scales the silhouette as roughly 1/distance, and the vertical centre is corrected by sliding the target along up.
Measured: front 0.473 against 0.482 of the frame, three-quarter 0.477 against 0.488, side 0.484 against 0.491 - all
within about 1% after one attempt. A silhouette that touches the frame edge has no size to match and is skipped
(the `upper` view runs off the bottom on purpose).

Two things had to be switched off for any of this to work, both recorded because they cost an hour:
**the file's compositor** (`Render Layers.outline` drives a mix that can replace the whole image, and with it on the
alpha comes back opaque, so the fit read "1.000 of the frame" for every attempt and walked the camera into the
model), and **three sign errors of mine** in the fit loop's first version (the fraction scales as 1/distance, not
distance; aiming higher slides the model *down* the frame, not up).

## The pose has to be settled before anything is measured

Dynamic bones need frames to settle and a screenshot is a single frame, so an engine capture catches the hair and the
tail wherever the load left them. `CaptureGameScreenshot` turns dynamic bones off before it grabs and leaves them off
for the rest of the run, so several angles in one run share one pose.

**What this section originally claimed is now measured and wrong on one point.** It said the unsettled pose reframed
every view, because `full` framing takes its distance from the renderers' bounds. The stated-camera work probed those
bounds (`UMA_SHOT_PROBE=1`) and found them to be *asset-level* boxes that span every morph's reach: `M_Body` reports
1.75 x 2.66 x 4.33 and does not change when the pose does, so the hair was never what reframed anything. What the pose
changes is the **picture** - where the hair actually is in the frame - which is a real reason to settle it, just not
the one written here. Whether a shot's pose *is* settled is still unmeasured, and `ModelExporter`'s
`UmaAnimator.Rebind()` was deliberately **not** copied into the shot path for that reason: it would overwrite a pose
set by hand (pose mode, `LoadBones`) and no measurement asks for it. Open row in `docs/REGRESSIONS.md`.

**Every number measured before the physics change is still void**, for the picture reason rather than the framing one.
The two sets of figures below are kept only to show the procedure. What survives is the *ordering*, because it
compares the two modes on
the same frames rather than against the engine: the exported set lands within 0-17% of the engine's coverage where
the geometry-normal mode is 20-50% over, on three of four views.

## First numbers (Thickness = 0.1, the value the inspection file carried)

| view | engine outline | Blender, geometry norms | Blender, exported set |
|---|---|---|---|
| front | 6,164 px (0.53% of frame) | 6,947 px (0.60%) | **5,667 px (0.49%)** |
| three-quarter | 6,642 px (0.57%) | 7,548 px (0.65%) | **5,629 px (0.48%)** |
| side | 4,410 px (0.38%) | 5,892 (0.51%) | 5,167 px (0.44%) |
| upper | 21,818 px (1.87%) | 32,630 px (2.80%) | **22,177 px (1.90%)** |

Read plainly: at the same camera, the exported set lands within about 8% of the game's own outline coverage on the
front view and 15% on the three-quarter, and is 17% over on the side; the geometry-normal mode is 20-50% over on
three of four. That matches the user's own read of it - *"there's a discrepancy between the two modes, the thickness
value affects them to very different degrees"* - and it says the exported set is the closer reproduction.

## Matching the width (`Tools/sweep_outline_thickness.py`)

The sweep renders the exported mode at `Thickness` 0.05, 0.075, 0.1, 0.15 and 0.2 from the fitted cameras and
measures the same isolated coverage each time. Coverage is linear in thickness over that range, so the ratio to the
engine is also the factor to move the dial by:

| Thickness | front (ratio) | three-quarter | side | upper |
|---|---|---|---|---|
| 0.050 | 0.63 | 0.61 | 0.85 | 0.73 |
| 0.075 | 0.79 | 0.74 | 1.02 | 0.89 |
| 0.100 | 0.92 | 0.85 | 1.17 | 1.02 |
| 0.150 | 1.12 | 1.00 | 1.39 | 1.24 |
| 0.200 | 1.30 | 1.16 | 1.58 | 1.47 |

Each view on its own would match at **front 0.132, three-quarter 0.146, side 0.106, upper 0.118** - a spread of
±17% around 0.125, which is the world-space-versus-clip-space difference showing up as a view-dependence (a
world-space offset's apparent width tracks the surface's angle to the viewer; the game's is screen-constant). One
value cannot satisfy every view, and the spread is the size of the disagreement.

### Two match points, and why they are not the same one

Measuring the ink and measuring the line are different questions, and at the same camera they answer differently.
`width_px` is outline pixels over the length of the silhouette's own boundary, which is an average line thickness
that does not care about frame size or pose:

| view | engine | ours, exported set (0.095) | ours, geometry norms (0.095) |
|---|---|---|---|
| front | 1.79 px | 2.04 px | 2.56 px |
| three-quarter | 1.93 px | 2.11 px | 2.90 px |
| side | 1.68 px | 2.18 px | 2.54 px |
| upper | 4.76 px | 3.74 px | 5.63 px |

So **coverage matches at `Thickness` ≈ 0.125 and per-pixel width at ≈ 0.09**, with the exported set within 10-30% at
either. The gap between the two match points has a measured cause: the boundaries are not the same length - the
engine's outline traces **3,446 px of boundary** on the front view where ours traces **2,705 px**. The game's line
also runs along the dress hem's transparent sections and around features our shell merges over, and the inspection
file has `Cut Shell At Material Cutouts` **off** on the body mesh (on only for the face object). Same total ink,
spread over less boundary, is a thicker line per pixel.

That is the next measurement rather than an open question: turn that switch on for the body and re-run, and the
perimeter - and with it the width - should move toward the engine's on its own.

At either match point the exported set is the closer of the two modes: at `Thickness` 0.1 the geometry-normal mode
covers 20-50% more of the frame than the engine on three of four views, and the exported set 0-17%.

