> **Superseded.** This is the handoff written at the end of the 3.6-dev.2 session. For the current state of both
> repositories, the shipped builds and what is open, read [`STATE.md`](STATE.md); `docs/archive/` holds the older
> handoffs.
# Handoff: outline materials, the AOV, and the material count

Written at the end of the session that made the shell cut per material, excluded blended materials from it, narrowed
the AOV operator and shortened the cutout names. Everything below is measured; the numbers are in the commits and in
`REGRESSIONS.md`.

## Where the two repositories stand

Viewer (`UmaViewer-PMX-Export-Patch`, branch `shading/remove-wet-dirt`):

| commit | what |
|---|---|
| `bab2832` | the export carries `cutoff_type=` / `cutoff=` per material beside `triple=`; `pmx_inspect` keeps the UVs; five probes |
| `7fff04e` | gates: the blended-material exclusion, and the one-click AOV pass |
| `f9ea66b` | the AOV gate measures the pass itself, since the operator no longer builds a compositor |

Add-on (`uma_addon_agemasen`, branch `shading/outline-cutout-wip`, manifest still 2.38.0 - **nothing has been released**):

| commit | what |
|---|---|
| `b69e9ce` | the shell is cut per material, and needs no shader of ours |
| `daa7fe6` | no shell over a blended material; first cut of the AOV operator |
| `77f6748` | the AOV operator writes the pass and leaves the compositor alone |
| `ef7c268` | the cutout copies get names a list can be scanned |

Both trees are clean. No version bump, no build, no release doc - deliberate.

## What now works, with the numbers

* **The cut is per material.** `apply_cutout` reads `cutoff_type=` / `cutoff=` / `triple=` off
  `material.mmd_material.comment`. Curren Chan 1038 costume 26 holds four rules: body `0.5`, its `Alpha0`/`Alpha1`
  sheets `0.2`, hair `0.5`, face `cutoff_type=1` (skipped - the diffuse alpha, which a shell cannot sample).
* **It needs no shader of ours.** Four routes to the mask: the token naming an image in the file, the shaded
  material's base-map node, an image named after the material, and **the file the token names, loaded out of the
  model's texture folder as `Non-Color`**. That last one matters: `mmd_tools` imports **15 images and not one
  `*_base`**. Measured end to end, `apply_outlines` alone on an unshaded import marks the same **24,203** faces as a
  full `Shading + Outlines` run.
* **One group copy per character.** The shell's material slot is a **field** on `Set Material Index`, fed from an INT
  face attribute (`uma_shell_slot`); measured first in `Tools/probe_shell_slot_field.py`.
* **Blended materials get no shell.** `uma_shell_slot = -1` plus a `Delete Geometry` before `Flip Faces`, behind the
  switch `No Shell On Transparent Materials`. "Transparent" is the word `Alpha` in the material name (the viewer's
  own marker); Blender's `BLENDED` method catches **27 of 33 slots** and is wrong.
* **`uma.setup_outline_aov`** writes the `outline` AOV and nothing else: Dithered on every shell material,
  `Backfacing -> Invert -> AOV Output`, the AOV registered on the view layer. Measured: 0 where nothing is drawn,
  0.77 on the shell, the pass covering 10.87% of the frame.

## The next step, precisely

**Material count: the dedupe did not work, and this is where to start.** A shaded character holds 47 materials for 33
pmx slots: 33 slot copies (upstream's one-per-slot design), our 4 cutout copies, our shell material, 2 library
placeholders, and **three identical `Uma Outline Material` copies** (`Uma Outline Material`, `.001`, `.002`).

I tried keying `ensure_material`'s idempotency on the source `.blend` instead of the manifest id. Measured: the count
stayed at **47**, with the same three copies - so `ensure_material` is not the producer, and the patch was reverted
rather than left in the tree. The producer is the **library collection append**: `library_masters()` reads the master
materials off the carrier sphere's *slots*, so the library's own outline material arrives with the collection, and
`wire_outline_shell` then calls `ensure_material(outline_blend, ...)` which legitimately appends another because it is
a different file with the same material name.

So: extend `library_masters` to cover the outline role and skip the separate `ensure_material` call when the collection
already brought one - or make the lookup in `ensure_material` accept a material already in the file from *any* source
when the name and the library's interface match. Measure with `Tools/probe_material_count.py` on
`curren_chan_1038_26_cutoff2.pmx`: the target is 47 → 45 with the cut still marking 24,203 faces. Then, separately,
**sharing one material across slots whose materials are identical** (the `mtl_chr_tear000/.001/.002/.003` family and the
`.001` twins) - that is the real reduction, but it changes the shading operator's per-slot copy rule, so it wants its
own probe first: group the slots by (role, image set, socket values) and count how many are genuinely identical before
anything is wired, and put it behind a switch.

## Open items, not defects in this work

* **An `Alpha*` material still reads lighter in Blender than in the viewer** (the lace veil). The outline no longer
  fills it; the *surface* tone is the difference, so it is the game's `Alpha*` shader family against our `Uma Shader`.
* `docs/PMX_EXTENSIONS.md` in the viewer repo carries the new `cutoff_type=`/`cutoff=` section **uncommitted** - the
  file also holds another session's `zekken=` row, so it was left alone.
* `Tools/README.md` still does not index `probe_shell_coverage.py`, `verify_outline_passes.py` or
  `verify_shot_camera.py` from the earlier outline-comparison work.
* From the pre-release review: R3 (the width input is validated for presence, not content), R5 (the shipped `Normal`
  link is removed and re-attached ~30 statements later), R6/R11 (two doc claims are wrong for a wired copy), and the
  viewer rows about `--shot-distance`, physics scope, and `capture_outline_views.ps1` ignoring exit codes.

## The tools this work left behind (all in the viewer repo's `Tools/`)

| tool | what it answers |
|---|---|
| `verify_outline_cutout.py` | 18 checks: the tokens decide the cut per material, a mask that is only a file gets loaded, one copy serves every mask, and a blended material's faces are deleted |
| `verify_outline_aov.py` | 9 checks on the AOV pass; builds its own compositor readout, and asserts the operator does **not** |
| `probe_outline_selfcontained.py` | the shell on a character nobody shaded with our shader |
| `probe_cutoff_mask.py` | what a `*_base` mask says per texel under one material - the instrument that showed the veil has no mask holes |
| `probe_shell_slot_field.py` | that a face attribute can drive `Set Material Index` (measured before it was built) |
| `probe_material_count.py` | the material census before and after shading, by kind |
| `dump_material_comments.py` | the exporter's own tokens, off a real `.pmx` |

## Traps this session paid for, in case they come back

* `read_factory_settings` drops every add-on, so `mmd_material` disappears - `ensure_mmd()` re-enables mmd_tools
  inside each fixture. Resetting *between* two enables left the importer reading a stale file
  (`File signature is invalid: b'REND'`).
* `Flip Faces`' geometry input is called `Mesh`, not `Geometry`.
* `ShaderNodeInvert` is refused in a compositor tree; `ShaderNodeMix` has an `A` and a `B` per data type, and
  `inputs["A"]` gives the float one.
* A `Mix` starts at 0.5 grey, so a half-wired sheet looks like a broken pass rather than a missing wire.
* Saved PNGs go through the scene's view transform, so pure white paper reads 0.769 once linearised back - never test
  an absolute value on a rendered image.
* A gate that accepts a report path took a `.pmx` for its second positional and wrote twelve lines of `CHECK` over a
  6.9 MB model. The parse is by suffix now and the guard refuses anything but `.txt`/`.md`/`.log`; the intact export
  of that character is `curren_chan_1038_26_cutoff2.pmx` on the Desktop test folder.
