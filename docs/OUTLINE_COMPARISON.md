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
tail wherever the load left them - measured on 1030, the character's renderers then span **2.66 units tall for a
1.59-unit body**, i.e. hair hanging in the air above the head. That is not cosmetic here: `full` framing takes its
distance from those bounds, so an unsettled pose silently reframes every view, and the camera fit then chases the
error. `CaptureGameScreenshot` now turns dynamic bones off before it grabs - which is what the exporter has always
done before writing a model - and leaves them off for the rest of the run, so several angles in one run share one pose.

**Every number measured before that fix is void.** The two sets of figures below are kept only to show the procedure;
both came from frames with the hair in the air. What survives is the *ordering*, because it compares the two modes on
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

