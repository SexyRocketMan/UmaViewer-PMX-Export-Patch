# Handoff: 3.7 / 2.42.0 is one change away, and the chain that is left

State at the end of the session that finished the shader scope rework, unified the chibi outline onto `Uma Outline v2`,
fixed two things the unification exposed, and answered the duplicate-body question. `docs/STATE.md` is the current-state
page; this is what is *in flight*.

| | |
|---|---|
| viewer | `965b6dbc`, `bundleVersion` **3.7** (a full release, not a dev build) |
| add-on | `a5159a5`, manifest **2.42.0** in both files (the inner one had drifted to 2.6.1, now agrees) |
| both trees | clean apart from the four known loose viewer files, the add-on's two `.blend`s (**the owner's own work - do not reset, do not commit**), and the owner's in-progress `Assets/Resources/UI/bg.jpg` + `ProjectSettings.asset` edits |
| `gh` | installed (`scoop install gh`), authenticated as `SexyRocketMan`, token in the Windows keyring |
| `release.py --check` | green on both, except "the archive carries the version" - nothing is built yet |

## The one change left before the build

**Trim the duplicated body submesh in `ModelExporter.cs`.** Everything else is done or is verification.

Skipping the *part* alone is not enough - the triangles would stay in the file with no material claiming them, which is
worse than the duplication. Three sites must agree, through **one shared predicate**:

| site | now | must become |
|---|---|---|
| `ModelExporter.cs:1882` and `:2023` (the two vertex/triangle paths) | `triangleList.Add(triangle + vertexOffset)` over all `mesh.triangles` | only the kept submeshes' ranges, **compacted** |
| `:1625-1737` (the part loop) | one part per submesh, `BaseShift = baseShift + GetSubMesh(i).indexStart` | skip the same submeshes and use the **compacted** offset |
| `:1738` | `baseShift += mesh.triangles.Length` | the count of indices actually written |

Plus a `Config` switch (default **on**, the owner's call) and a log line naming what was dropped. The rule itself is the
four-condition rule in `docs/BODY_MESH_DUPLICATION.md`; the acceptance test already exists:

    python Tools/verify_body_duplication.py BuildDev/<new export>.pmx      # must go green

Red today on purpose: 39.8% of 1001's index data is a second copy, 38.9% of the chibi's.

**Verification for the trim, in order:** one `Tools/headless_export.ps1` export of 1001 costume 00 (only one Unity
instance at a time) → the gate above green → part and triangle counts against `BuildDev/uma-3.6-dev.4`'s output →
a render A/B, because dropping a copy shifts the *Blender* picture by 9.46% of the frame and the likely cause is
mmd_tools promoting the second copy to `BLENDED`, which has to be confirmed rather than assumed.

## What landed, with the numbers

| change | commits | proof |
|---|---|---|
| the value scope holds: drivers, keys per root, copy buttons | viewer `7828a992`, add-on `9d6a934` | `verify_shader_scope.py` **32 checks**, red on the pre-fix source 8 of 32 |
| the panel shows the selected uma's rows only | viewer `4755fec5`, add-on `6fb84f0` | `verify_eye_panel.py` **21 checks**, red on the old panel on 12 |
| the sun stops carrying the settings | viewer `38b55377`, add-on `e9ef599` | question 8: **37 settings on the sun before, 0 now**, 33 checks green |
| a chibi wears `Uma Outline v2` | viewer `1d7f65d0`, add-on `17f051d` | `verify_outline_routing.py` **107 checks** over 10 minis + 1001; `verify_mini_uma.py` **128** |
| the shell is drawn with its material | viewer `c52a5d99`, add-on `c1a4906` | evaluated shell `[body, None]` → `[body, 'Uma Outline Material', None]` |
| the shell's instances are realized (5.3 Edit Mode) | viewer `1097064c`, add-on `a5159a5` | every shelled part's group copy carries the node before the output |
| the duplicate body, measured and instrumented | viewer `ea46f2e3`, `965b6dbc` | probe: one material, two identical submeshes; gate: 39.8% / 38.9% |
| releases become possible | viewer `49e1d0fa` | `Tools/release.py` + `docs/RELEASING.md` |

## What the owner decided this session, and is not obvious from the code

- **One shell for both classes**: chibis wear `Uma Outline v2`. The **derived** direction algorithm from upstream's
  2.40.3 (clustered normals, then a `UV4` pair) is **shelved** - with no `UV4` the group falls back to the mesh's own
  normals, which is the accepted behaviour for now.
- **The chibi width is still the library default** (`Thickness 0.1`, so ~0.003 m of push against the old `Solidify`'s
  0.0025). The owner wants a deliberate number; ~`0.083` reproduces the old line. Pick it against a render.
- **The sealed face stays on `Solidify`** - it is a welded copy held open by a `Mask` and a `shell_vertex_group`, and
  the group has no equivalent. Porting it means a new library socket or dropping the seal: a decision, not code.
- **A full release**: viewer `3.7`, add-on `2.42.0`. `3.6-dev.4` was a temporary measure.
- **The duplicate body is a defect, and gets trimmed before shipping.**
- **extensions.blender.org is shelved** - the self-contained rule does not fit an add-on built around mmd_tools and an
  external exporter. GitHub releases are the channel.

## What is unverified, and who can verify it

- **The 5.3 Edit-Mode / UV-overlay crash fix itself.** The gate asserts the node, not the symptom: the fault needs a
  drawn area and the probe that reproduces it kills its own process. **Confirm by hand**: on a character that has had a
  fresh `Outlines` press, open the UV editor and enter Edit Mode. A file shelled by an older build needs the press again
  - the fix lands on re-press.
- **The cost of realizing** (the shell is real geometry now, not an instance). Unmeasured; a timing run on a shelled
  character with and without the node is the measurement.
- **The chibi width**, above.
- **The visual check on the parts** - the one claim never reproduced by the person who implemented it: has an outline
  actually stopped breaking on a ribbon? `capture_outline_views.ps1` + `compare_outline_renders.py` settle it, and the
  same pass can pick the width and take the realize timing.

## Then the release, in `docs/RELEASING.md`'s order

1. Build both archives (commands in the previous release docs: Unity `-executeMethod UmaBuildPlayer.BuildWindows` for
   the viewer, `blender --command extension build` for the add-on; the add-on's zip lands in **this** repo's
   `BuildDev/`).
2. Install-test each in an empty folder / clean Blender.
3. Run the gates, record counts including reds.
4. Write `docs/RELEASE_3.7.md` and the add-on's `docs/RELEASE_2.42.0.md`, with the SHA256.
5. `Tools/release.py --check` and `--repo addon --check` until green.
6. **Publish only on the owner's word**: `--publish --confirm v3.7` / `--confirm v2.42.0`.

## Tooling stood up this session (read this before the first release)

- **`gh` 2.106.0**, `scoop install gh` - user scope, no elevation, no UAC prompt. On the *user* PATH, so a process
  started before the install does not see it; prepend `$env:USERPROFILE\scoop\shims` in that shell.
- **Authenticated as `SexyRocketMan`** with scopes `repo`, `workflow`, `read:org`, `gist`; the token is in the Windows
  **keyring**, not in `hosts.yml`. Nothing about it is in either repository - checked: no token pattern in tracked
  content, and no commit in either history ever added one.
- **`Tools/release.py`** is the one instrument for both repositories (`--repo addon` for the other tree). The version is
  *read* - `bundleVersion` for the viewer, the extension manifest for the add-on - never passed on the command line, so
  a release cannot be built from a tree that reports the wrong number. `--check` never touches the network;
  `--publish` refuses without `--confirm <tag>` matching that version. `docs/RELEASING.md` is the procedure.
- **Credentials in the tree are refused now**: both `.gitignore`s carry `*token*.txt` and `.gh-token`, added with the
  release tool because `--token-file` reads a token from disk and the mistake it closes is one written beside it. A
  token file is handed to `gh auth login --with-token` on **stdin**, so it never appears in a process list.
- **Tag convention**: `v<version>` (`v3.7`, `v2.42.0`), created by `gh release create --target <commit>`, then
  `git fetch --tags` brings it into the clone. A `-dev` version is published as a prerelease automatically.

## Still open from before

- `Tools/verify_eye_controls.py` is **dead** and was before this work: it reads `eye.node_tree.nodes["Value"]` where the
  library's node is `Cry Switch`, so it raises on any model. Recorded under Open in `docs/REGRESSIONS.md`.
- `verify_shader_library.py --selftest` imports `bpy` at module level, so it cannot join a no-Blender sweep.
- **Nothing runs the gates** in CI; `docs/REGRESSIONS.md`'s Open row still describes the runner that would.
- The duplicate-body **probes** that produced the measurement were `%TEMP%` throwaways. `verify_body_duplication.py`
  covers the artifact side; nothing yet reports submesh equality from the viewer side (the body probe prints bounds,
  not index-range hashes).
- `docs/STATE.md` has not been updated this session - it is written per build, so it belongs with step 4 above.
