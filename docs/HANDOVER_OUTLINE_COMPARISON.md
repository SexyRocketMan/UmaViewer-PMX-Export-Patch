# Handover: the engine-vs-Blender outline comparison

Written at the end of the session that built it, for whoever picks it up. The outline *mechanism* is done and
documented elsewhere (`docs/OUTLINES.md` and `docs/OUTLINE_GROUP.md` in `../uma_addon_agemasen`, add-on 2.38.0);
this file is only about **comparing our line to the game's**, which is half-built.

## Where it stands

Working and committed:

* **one camera spec for both renderers** - `Tools/outline_views.json` (azimuth, elevation, distance as a multiple of
  the model's height, 50 mm on 36 mm = 39.6 degrees, which is the viewer's own `--screenshot` lens);
* **engine side** - `Tools/capture_outline_views.ps1` renders each view twice: as drawn, and with the game's own
  `_GlobalOutlineWidth` zeroed via `--shot-global Name=value` (which reaches `Shader.SetGlobalFloat`), which is the
  whole Outline pass off;
* **Blender side** - `Tools/render_outline_views.py` renders the user's `rice_inspection.blend` three ways: `none`
  (modifier off), `geometry` (`Use Exported Outline Normals` off = the shipped arithmetic), `exported` (on);
* **outline isolated by subtraction on both sides** - `mode - none` and `game - game_nooutline` - so neither renderer
  defines what counts as the outline;
* **measurement** - `Tools/compare_outline_renders.py` (coverage, median run length, and a real width in pixels:
  outline pixels over the silhouette's own boundary length) and `Tools/sweep_outline_thickness.py`;
* **physics off for engine shots** - `CaptureGameScreenshot` calls `SetDynamicBoneEnable(false)`, which the exporter
  already did before writing a model.

**Every number below the protocol is void.** It was measured against engine frames whose physics had not settled, so
the hair floated above the head, the character's bounds came back 2.66 units tall for a 1.59-unit body, and the
framing (and therefore every width) inherited that error.

## What the numbers said, for the procedure rather than the values

At the same camera, with `Thickness` swept 0.05 - 0.2, coverage is linear in thickness and each view wants its own
value: front 0.132, three-quarter 0.146, side 0.106, upper 0.118 (**+-17% around 0.125** - the world-space offset's
apparent width tracks the surface angle, where the game's clip-space injection is screen-constant). Measuring the
*line* rather than the *ink* gives a second match point near **0.09**, and the gap between the two has a measured
cause: the game's line traced 3,446 px of silhouette boundary on the front view where ours traced 2,705 - the game's
also follows the dress hem's transparent sections, and the inspection file has `Cut Shell At Material Cutouts` **off
on the body mesh**, on only for the face. Same ink over less boundary is a thicker line per pixel.

`geometry` mode was consistently 20-50% over the engine on three of four views; `exported` 0-17%. That ordering is
what the user also saw by eye, and it is the one result that should survive the re-run.

## What is left, in order

1. **Use the user's own cameras, not fitted ones.** They made four that target specific areas (`Camera`,
   `Camera.001`, `Camera.002`, `Camera.003`; all 50 mm, 1080x1080, transforms dumped by
   `Tools/probe_inspection_blend.py`-style inspection and recorded in the session). The design that avoids converting
   between two world spaces: express each camera in **normalised character space** - position and forward vector
   relative to the model's bounds centre, in units of its height, in the character's own right/forward/up frame - and
   have both sides compute world from their own bounds. Needs `--shot-camera px,py,pz,fx,fy,fz` in the viewer
   (`CaptureGameScreenshot` already knows the bounds, the facing and the 39.6 degree lens) and a branch in
   `place_camera()` that uses it verbatim instead of the formula. Blender should then use the cameras as they are.
2. **Crop the montage panels to content.** Each panel is a full 1080^2 frame with the model in part of it, so five of
   them read as islands - trim to the union of the drawn area plus a small margin in `compare_outline_renders.py`.
3. **Re-run everything** and re-read the two match points with the hair down:
   ```
   ./Tools/capture_outline_views.ps1 -Char 1030 -Costume 00 -Out <dir>\game
   blender --background rice_inspection.blend --python Tools/render_outline_views.py -- \
           Tools/outline_views.json <dir>\blender --fit <dir>\game --thickness 0.125
   python Tools/compare_outline_renders.py --game <dir>\game --blender <dir>\blender --out <dir>\matched
   python Tools/sweep_outline_thickness.py --game <dir>\game --sweep <dir>
   ```
4. **Then test the perimeter hypothesis**: turn `Cut Shell At Material Cutouts` on for the body mesh and re-measure.
   If the perimeter grows toward the engine's, one `Thickness` may serve every view; if it does not, the residual is
   the world-space-versus-clip-space difference and should be documented as a limit rather than chased.
5. **Document `--shot-distance` and `--shot-elevation` in `docs/CLI.md`** - they exist, the wrapper passes them, and
   nothing outside this handover and the commit message names them. Deliberately not touched here: `docs/CLI.md` is
   uncommitted work from another session in this checkout, and editing it would mix two people's changes in one file.

## What would catch a regression here

Five gates stand between the outline work and a silent return, and the point of listing them together is that nobody
has to rediscover which command answers which fear:

| the fear | the command | what a red run looks like |
|---|---|---|
| the shell goes back to sliding along the view ray | `blender --background --factory-startup --python Tools/verify_outline_direction.py -- <out.txt>` | `FAIL` on *with the set, the shell expands along it, not as one translation* - the direction coherence climbs back toward 1.0, or the offset length stops being `width x Thickness x 0.03` |
| the shell follows a camera again, so the viewport and a render disagree | same gate | `FAIL` on *the camera is not part of the offset* - moving the camera 30x changes the displacement |
| the width step rewrites our direction nodes, so the shell moves `+Z` | same gate | `FAIL` on *the containment step leaves the direction nodes alone* - the nodes' `Name` sockets stop saying `UV4` / `_UV4` |
| a part gets the wrong line width, or a part the game leaves bare gets one | `blender --background --factory-startup --python Tools/verify_outline_width.py -- <out.txt>` | `FAIL` on any of its six, e.g. weight 0 giving width 0, the eyebrows at 3.08x the body, the colour modulating corner by corner |
| the shell draws across a transparent section again | `blender --background --factory-startup --python Tools/verify_outline_cutout.py -- <out.txt>` | `FAIL` on the frame alpha, or on the copy's slot node replacing the `Flip Faces` link |
| the export flag stops being reachable from the editor | `./Tools/verify_outline_normals_menu.ps1 -SelfTest` (no Unity needed), or without `-SelfTest` for the live round trip | `FAIL` on the menu check - no `[MenuItem]`, or the setter not writing `Config.json` |

What none of them catches is the wiring never being **called**: the gate calls `point_outline_at_normals()` itself, so
a `bind_cutout()` that forgets it passes every check. That one is an Open row in `docs/REGRESSIONS.md` with what a
test would take.

## Traps, each of which cost real time

* **A Unity editor holding the project kills a batch run** (`HandleProjectAlreadyOpenInAnotherInstance`), and
  `headless_export.ps1` then waits for a log marker that never comes. The capture script now refuses up front.
* **The inspection file's compositor has to be off.** `Render Layers.outline` drives a mix that can replace the whole
  image, and with it on the alpha comes back opaque - the camera fit read "1.000 of the frame" every attempt and
  walked the camera into the model. `render_outline_views.py` sets `use_compositing = False`.
* **An add-on in this setup redirects render output** (the user's Synth Data Generation). `render_outline_views.py`
  verifies every file exists after writing and saves from the `Render Result` datablock if it does not.
* **The imported model's vertical is Z**, not Y (`height = high.z - low.z`). Measuring Y gave a camera nearly twice
  too close.
* **Two sign errors in the camera fit**, both now fixed and commented: the silhouette fraction scales as
  `1/distance` (so shrink the model by dividing), and aiming *higher* slides the model *down* the frame.
* **`--shot-float _OutlineWidth=0` is per material** and reached only 6 slots; `--shot-global _GlobalOutlineWidth=0`
  is the whole pass.
* A silhouette that touches the frame edge has no size to match - the `upper` view runs off the bottom on purpose and
  the fit skips it.

## State of the two checkouts

* viewer `C:\Users\user\Documents\dev\UmaViewer-PMX-Export-Patch`, branch `shading/remove-wet-dirt`. Session commits:
  `67b3256` (the protocol, the `--shot-distance`/`--shot-elevation` flags), `38920ab` (the sweep and the pixel width),
  `829474c` (physics off for shots). Two deliverables are **not committed**: nothing for the user's cameras and
  nothing for the panel crop.
* add-on `C:\Users\user\Documents\dev\uma_addon_agemasen`, branch `shading/outline-cutout-wip`, at 2.38.0 with the
  offset replacement (`b40fe36`, `8bf846a`) - not touched by the comparison work.
* Artefacts on the desktop: `uma_outline_inspect\compare\` (`game\`, `blender\`, `blender_t*`, `matched\`,
  `width_matched\`, `sweep.json`) and `uma_outline_inspect\rice_inspection.blend` (the user's file: four cameras, the
  `outline` AOV, and the `Toggle Outline Pass` mix node).
* **Do not commit other-session work** in the viewer checkout: pose mode, keybinds, race bib, `docs/CLI.md`,
  `docs/DUMP.md`, `docs/KEYBINDS.md` and the untracked `Tools/verify_hide_ui.py` and friends are somebody else's.
