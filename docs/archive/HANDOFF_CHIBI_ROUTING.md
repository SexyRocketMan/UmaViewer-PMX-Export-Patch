# Handoff: chibis are detected but not yet routed

State at the end of the session that ported the fork's chibi work and fixed the chibi rig. `docs/STATE.md` is the
current-state page; this is what is *in flight* and what the next session should do first.

| | |
|---|---|
| viewer | `12e4083e`, `bundleVersion` **3.6-dev.4**, shipped as `BuildDev/AgemaViewer-3.6-dev.4-win64.zip` (50,221,442 B, `D352B9CAAE70…C974`) |
| add-on | `29f2c3d`, manifest **2.41.0**, shipped as `BuildDev/uma_addon-2.41.0.zip` (7,139,541 B, `9D719EB2E78F…FA75`) |
| both trees | clean apart from the four known loose files below |

## The next task, in order

**Chibi detection, then the Outlines routing, then the shading lock.** The order is not cosmetic - step 3 removes
the only way a mini gets an outline today, so it must not land before step 2.

1. **Detection.** `is_mini_model(...)`, one function, three signals, all measured at 16/16 on the fleet:
   the armature has **no `Spine` bone**; some material name contains **`mchr`**; some material name contains
   **`face0`**. Minis: 150-178 bones, 1.12-1.24 tall at mmd_tools' 0.08 scale. Full-size: 389-430 bones, 1.57-1.63,
   all three signals absent. Log which signal fired - a model that trips two and not the third is a bug report.
2. **`ApplyOutlines` routes on it.** Chibi -> the `Solidify` shell (the builder already exists as module-level
   `mini_outline_material`, `add_solidify_shell`, `add_mini_weld` in `AddonOperators.py`, called today from
   `FixMini.addoutline`); full-size -> the current geometry group, unchanged. Then `Fix mini` stops owning the
   outline, or the button detects existing shells and refreshes them (the builder is idempotent).
3. **`supports` in each manifest** - `["big"]` / `["mini"]` / `["big","mini"]`, top level, **absent meaning
   `["big"]`** so a missing field cannot enable minis - and a `Shading` `poll` that refuses a mini **with
   `poll_message_set`**, not a silent grey-out. That is ten lines but it needs step 1 and step 2 under it.

Then, in whatever order suits: the gate for `supports` (run each shader against a big and a mini fixture, assert the
declared class binds and the undeclared one does not - `bind_texture` returns False silently, so a declaration
without this check rots), the gate the chibi rig is owed, and the new viewer build.

## Why a mini needs its own shader: measured, not assumed

A mini's texture set is **`_diff` and nothing else**. Listed next to the export: 34 PNGs, every one `*_diff` (two
`_cheek0` as well). The shading run asks for `tex_mbdy1002_00_ctrl.png`, `_base.png`, `_shad_c.png` and `_emi.png`:
**none of the four exists, for any part.** The uma shader is built around `ctrl` (the region mask the ramp keys off),
`base` + `shad_c` (colour and shadow) and `emi`. So no recipe rename, part-rule tweak or fallback makes it valid on a
mini - the data is not in the export. That is why shading a mini *runs* and produces nonsense rather than raising.

## What landed, and the numbers to not re-derive

| change | commits | proof |
|---|---|---|
| `Fix mini` gained the fork's four steps: eye split, face selector, sealed face outline, welded `Solidify` shell | add-on `03a5a2e`, `b52cc07` | log matches the fork line for line on `1002_Silence Suzuka`; the four checks below run over 12 minis |
| `Tools/verify_mini_uma.py` reads those four steps back | viewer `cc475d5a` | **98 checks, 0 failures** over 12 minis + a full-size guard model; 15 new synthetic cases in `--selftest` |
| `uma.mmr_rig` generates on a chibi | add-on `29f2c3d` | chibi: `FINISHED`, 723 bones, 31 of 150 mmd bones carry copy-transforms; full-size: 777 bones, unchanged - **no snap, no retry, no fallback fired** |
| `Uma Outline v2` is what both manifests name; Spork too | add-on `109c11d` | 0 differing pixels at three framings under Looper (control 24,365) **and** under Spork (control 21,282) |
| the arranged v2 trees, the v2 render A/B, the tip measurement | viewer `9c36633b`, `c52c2db8` | 43 of 43 nodes moved, links identical, re-render pixel-identical; the shell closes to a point at a tip, and the width at the tip is 0.325 against a 0.325 median - so the fork's blur has no symptom here |
| the fork compared, its easter egg stripped, 2.41.0 built | add-on `9a8368d`, `e9941aa`, `b6b3f61` | `docs/UPSTREAM_FORK_2.40.md`; stripped baseline `BuildDev/uma_addon-2.40.2-stripped-upstream.zip`, 0 egg frames against 10 |

## Traps worth carrying forward

* **`bpy.ops.object.select_all()` defaults to `TOGGLE`, not `SELECT`.** It cost a silent no-op in `spliteyes`: the
  outline step walked the model's hierarchy and worked, the eye split read the selection and found nothing. Parts
  belong to the model, not to what happens to be selected.
* **The chibi rig fix is three helpers, no flag.** `snap_chain_bones`, `generate_rigify` (drops the connection rigify
  refuses, four attempts, re-raises anything else) and `deform_parent_bone` (nearest `DEF-` instead of a `KeyError`
  that aborted the whole binding loop). They are a **no-op on a well-formed rig**, which is the property to preserve.
* **A chain refusal names the bone whose position is wrong, not the bone holding the flag.** The retry checks the
  named bone and then the bones hanging off it.
* **A socket name is a schema.** The face selector's value is a node socket and the panels draw it generically - that
  pattern is deliberately *not* used for the outline switches, because the rebuild from `Uma Outlines` to
  `Uma Outline v2` renamed sockets and would have reset every user's setting.
* **`bind_texture` fails silently** for a node that is not there. Every declaration about a shader needs a check that
  binds it against a real model.
* **One Unity at a time**, and the player is the CLI - check export/pose/screenshot changes through it.
* **Numbering**: this line is 2.41.0. The author's fork shipped its own `2.40.1`/`2.40.2` with different code, so a
  report quoting those does not identify one add-on.

## Not done from the fork, on purpose

* **The easter egg** (two node frames and two text datablocks into every face material). Stripped from the baseline;
  the user intends to add one of their own, and `addfaceselector` is where theirs hooked in.
* **Five cosmetic chibi rig refinements** behind their `chibi` flag: metarig fitting to chibi proportions, finger-roll
  alignment, dropping the middle and pinky controls, hiding the eye controls, lifting the head control above the neck.
  They change what the rig looks like and what a user can grab, not whether it builds.
* **Their `MMRRigChibi` button.** It is a twenty-line wrapper (`chibi = True; execute = MMRRig.execute`), so it is
  worth adding only once the five refinements above exist.

## Loose in the tree, deliberately

`Assets/TextMesh Pro/…/dynamic01 SDF 1.asset` (Unity-regenerated, excluded from commits), `Tools/arrange_nodes.py`
(the windowed twin of the tracked `arrange_node_trees.py`, still undecided), `probe_aov_api{,2,3}.py` (scratch).
