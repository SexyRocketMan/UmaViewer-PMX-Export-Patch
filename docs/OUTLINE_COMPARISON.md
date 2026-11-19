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

Two honest limits on those numbers: **coverage is a proxy for thickness, not thickness itself** (it also counts how
much silhouette the line has to cover, which differs between a world-space offset and the game's screen-space one),
and the mismatch is *directional* - the side view over-covers where the surface is nearly parallel to the view, which
is exactly what a world-space offset does and a clip-space injection does not. Matching thickness per view is the
next step: sweep `Thickness`, fit `engine / ours`, and report the ratio at which each view agrees.
