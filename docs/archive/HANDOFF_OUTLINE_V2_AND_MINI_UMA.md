# Handoff: the outline group v2, and the mini-uma fix in the tree

State at the end of the session that rebuilt the outline group. `docs/STATE.md` is the current-state page; this is
what is *in flight* and what the next session should do first.

## Landed and verified

| change | commits | proof |
|---|---|---|
| the outline mechanisms moved **into the library** as sub-groups behind four switches; a Shading run injects nothing | viewer `8f3c4714`, add-on `84c3f70` | end-to-end A/B on a fresh `extraUV=4` export and an UmaViewer 2.1.33 one: worst position delta **0.0000000**, **0** faces on another material |
| four inert nodes removed (a `Viewer` tap, a `×1.0`, a `NOT` of a literal and the all-false delete it fed) | `efa9ae26`, `51e8c0f` | same A/B, unchanged |
| **`Uma Outline v2`** built from scratch: 9 nodes / 15 links / **8 sockets** (was 65 / 86 / 17), built beside the old group | viewer `ecb6762d`, add-on `26dfa40` | A/B exact on both models, materials compared **by name** |
| the manifest's `outline.group` now names `Uma Outline v2` | `26dfa40` | log line on any Outlines run: `Uma Outline v2 [cutout]: the library builds both mechanisms…` |
| the Shading panel stopped writing ID properties from its draw (Blender 5.3 refuses); the operators seed them | `7295f97` | 5.3.0 and 5.2.0: after Outlines alone `missing settings after Outlines: none`, panel draws |
| a step whose socket this shell does not offer is silent | `5dc4c22` | no more `could not set 'Camera'` |
| an older viewer build cannot be probed by exporting | `f0ce4562` | log tell: `Initialize engine version` with no `[UmaHeadlessExport]` line |

Reverting v2 is one string in `operators/shaders/umashader-0.2.6.json` (`outline.group`), which is why the old 65-node
`Uma Outlines` is still in the library, untouched.

## Next session, first task: the v2 side-by-side render

The mesh A/B proves geometry and per-face material are identical. What it cannot see is the shading path, so render
both and diff:

1. `--shade` 1038/26 with `outline.group` = `Uma Outlines` → render a fixed camera to `v1.png`;
2. the same with `Uma Outline v2` → `v2.png`;
3. diff the PNGs (PIL is installed; `Tools/compare_outline_renders.py` has the pixel side).

**One Blender per configuration** — a geometry-nodes result is not re-evaluated when a socket or link changes later in
the same background session (measured). Three framings: full body, head close-up, and 1038/26's lace veil, where a
difference would show first. If it is 0 differ-pixels (or AA noise only), v2 is the shell and the old group becomes
the fallback or is deleted in a later number.

Harness: `Tools/verify_static_outline_group.py` (`--emit` / `--compare`, materials by name), instruments
`Tools/probe_mini_face_layout.py`, `Tools/dump_node_tree.py` + `draw_node_tree.py`, layout `Tools/arrange_node_trees.py`.

## In the tree, uncommitted

| path | whose | what |
|---|---|---|
| `uma_addon/…/operators/AddonOperators.py` (+117/−5) | the mini-uma subagent | `face0_verts_to_delete()`: eye rings by UV, mouth residue by island majority |
| `uma_addon/docs/MINI_UMA.md` | same | mechanism, layouts, fleet numbers, fragility list |
| `Tools/probe_mini_uma.py`, `Tools/verify_mini_uma.py` | same | the instrument and the gate (62 checks; **62 of 62 red** on the pre-fix code) |
| rows in `Tools/README.md`, `docs/REGRESSIONS.md` | same | |
| `Assets/Scenes/Version2.unity` | **not known** | modified before this session's work; nobody has claimed it |
| `docs/CLI.md`, `docs/DUMP.md`, `docs/KEYBINDS.md`, `docs/POSE_*`, `Tools/verify_{hide_ui,pose_mode,pose_props,race_bib}.py` | an earlier session | its own topic, still uncommitted |

## Open questions, in the order I would answer them

1. **Did the chibi export change, or only the vertex order?** Counts and UVs are **identical** between the old chibis
   (`C:\Users\user\Desktop\old_chibis`) and the dev4 ones (`old_chibis\dev4-chibis`): `face0` 532 verts, islands
   384-145-3; `mouth` 150, islands 100+50; **296 of 2,898** ring-UV corners on both. A nearest-neighbour test over the
   two `face0` point sets came back `inf` with a 0.04 search radius — too coarse to characterise, and the files carry
   different costume names, so it proves nothing. Pair the five by character and compare sorted point sets properly;
   if the delta is 0 the exports differ only in **vertex order**, which is exactly what the old hardcoded index list
   depended on, and the answer is "not an export regression".
2. **The face selector is the user's** (`github.com/SexyRocketMan/BlenderUmaUtils`, a 37-node UV-atlas classifier:
   UV / Face Index / Type = Eyes, Mouth, Eyebrows). It is the *generalising* fix for the mini operator — feed it Eyes
   and Mouth instead of a 50-pair UV table and a 50 % island-share heuristic. It needs a home in **our** library
   (`Umashaders.blend`); the subagent's verdict that it "does not port" was right about this fork not carrying
   `Uma_Utils.blend`, not about the idea.
3. **`FixMini`'s latent issues**, each the same shape as the bug just fixed: the kept mouth piece is
   `selected_objects[-1]` (created-last, unstated); `fixuv`'s `v += 0.885`, `u = (u - 0.804) * 1.8` are unvalidated
   atlas constants; `fixblush` reads `mmd_base*`/`mmd_sh*` off `materials[0]` (an `AttributeError` in a user's file);
   the new guard is a *name* test; `FixMini.poll` only checks for one selected mesh.
4. **The add-on archive** (`uma_addon-2.40.0.zip`) predates the library change, the draw-write fix and v2. Bump
   (2.40.1) and rebuild before anything is handed out; the viewer archive is current (`3.6-dev.3`, `843AC85B…`).
5. **Docs to refresh with whatever ships**: `OUTLINE_GROUP.md` still says "82 nodes and 98 links" (it measured 65/86
   before the v2 build), and `OUTLINES.md` / `STATIC_OUTLINE_GROUP.md` carry the older counts.
