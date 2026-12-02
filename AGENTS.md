# AGENTS.md

How work is done in this repository. Short on purpose: each line points at the document that carries the
detail, and that document is the one to trust.

## The shape of things

- This checkout is the Unity viewer and PMX/FBX exporter. The Blender add-on lives beside it in
  `../uma_addon_agemasen`, and several `Tools/verify_*` test *that* repository rather than this one.
- `docs/` is maintained reference. `docs/archive/` is session history and goes stale — never cite it as
  current state.

## Before anything ships

- **Bump the version.** `ProjectSettings/ProjectSettings.asset` → `bundleVersion` is the only place it is
  stored; everything reads `Application.version`, so it lands in `Config.json`, the CLI's `--about`, exported
  PMX comments and every saved pose. `X.Y` for a release, `X.Y-dev.N` for a pre-release. Anything handed to
  anyone gets its own number — never ship a build that reports the last release's.
- **Record the build** in `docs/RELEASE_*.md`: the exact command, the archive's SHA256, and what to test.
- **Run the gates.** The Python gates all take `--selftest`; `docs/REGRESSIONS.md` is the spine — a defect a
  command can find again gets a row there *with that command*, one that cannot goes under Open with what it
  would take.
- **Install-test the archive**: extract into an empty folder and run `--about` from it. That is what caught
  the packaged `Config.json` carrying the builder's own file paths.

## How a change is argued

- **Measure, don't assume.** Numbers in `docs/` come from a run, not from reading Unity's API. When
  behaviour has to be seen at runtime, add a probe behind an environment variable (`UMA_*_PROBE=1`) and keep
  it — the gates run on those lines.
- **A gate must be able to fail.** Every check is run against the pre-fix source as well as the fixed one,
  and the commit says which case it catches. A gate that has never gone red is a comment.
- **Silent is the enemy.** Defects that raise are cheap; the expensive ones look like nothing happening (a
  handle the gizmo cannot see, a button that returns on its first line, a pose that is quietly the bind
  pose). Prefer a log line with the numbers in it.

## Node graphs

- **Arrange a tree before calling an edit done.** A graph wired by script arrives as a pile, and the next reader
  cannot see its shape. Run `blender --background --factory-startup --python Tools/arrange_node_trees.py --
  <file.blend> --write` after adding, moving or rewiring nodes (the outline library's tree is the one this has
  mattered for). It is Node Arrange's own Sugiyama layout, not a grid.
- **Tidy is measured, not judged**: 0 overlaps and 0 links running backwards, which the tool reports per tree and
  exits non-zero on. Both were 0 on every tree of `Umashaders.blend` after its mechanisms moved into sub-groups.
- **Those two numbers are the floor, not the verdict.** `Uma Outline v2` scored 0 and 0 while being a pile: a
  tree a script built has no collisions and every link points right precisely *because* nothing has arranged it.
  Look at the picture - `Tools/dump_node_tree.py` then `Tools/draw_node_tree.py` - before calling a tree
  arranged, and check the tool's default group list reaches the family you just built.
- **A new attribute reader in the outline group takes the mark.** `contain_outline` repoints every
  `Input Named Attribute` node in the group it is handed - recursing into nested groups - and skips only the ones whose
  names start `UMA_Cutout` or `UMA_OutlineNormals`; the skip is there because an unmarked reader was measured being
  redirected to the width attribute, which read 0 into a slot test and turned the direction into a width.
- **One idea per sub-group.** When a tree carries more than one mechanism, each goes in its own group, so the top
  level reads as the flow (`Uma Outline | Cutout`, `Uma Outline | Exported Offset`, and the two it nests). Node
  Arrange does not descend into frames for you either way - it arranges the nodes inside them.

## Unity here

- Batch mode goes through `./Tools/headless_export.ps1`, and **only one Unity instance at a time** — a
  second one dies on the project lock.
- Unity-regenerated assets (`Assets/TextMesh Pro/…` and friends) show up modified after the editor opens.
  They are not part of a change; keep them out of commits.
- The built player *is* the CLI. Check anything touching export, pose or screenshots through the player, not
  only through the editor.

## Commits and docs

- Subjects read `<area>: <what changed, and why>` — `pose mode: the switch hands back the settings it
  borrowed`. The body explains the mechanism and carries the measurement.
- One topic per document in `docs/`, and a fix lands with its `REGRESSIONS.md` row in the same commit.
- **Stage explicit paths.** `git checkout <ref> -- <path>` and `git rm` stage by themselves, so a following
  `git commit` carries them into whatever topic comes next — that has put a feature removal into an unrelated
  commit twice. `git add` the files this topic changed and nothing else.
- **`docs/STATE.md` is the current-state page**: the two repositories, the shipped artifacts, what works and
  what is open. Update it with each build; handoffs belong in `docs/archive/`.

## What a comment is for

A comment explains the code to whoever reads it next. It is not a log of how the code got here, and it is
not a place to talk to anyone.

- **Code comment**: the constraint that stops the next person breaking it, and the measurement that makes
  it a constraint. One or two lines. If it needs more, the detail belongs in `docs/`.
- **Docstring**: what the function does, then why the obvious way is wrong — for a caller deciding whether
  to use it. Three lines typical; longer only where the trap is genuinely subtle.
- **Tooltip**: what the user gets, or loses, in two sentences. No measurements, no history.
- **`docs/`**: holds the long form — mechanism, numbers, and what was tried and rejected.

Never write, in code:

- session narrative — "the first version", "this was measured before the fix", "an audit found", "the user
  said", "as agreed", "we", "I";
- quotes from a conversation, or anything addressed to a reviewer;
- a number without the thing it constrains (a bare "47" in a comment is noise; "47 slots became 23" is a
  constraint only if the count is a contract — otherwise it belongs in `docs/`).

Prefer the dry voice: *"Polygons get the merged-onlies; the pop shifts the rest."* Not: *"I found that if we
write the shifted value here as well it shifts twice, which was a bug I hit earlier."*

`Tools/check_comment_style.py` enforces the mechanical part — banned phrasings and over-long blocks. It is
a lint, not a reviewer: passing it is the floor.

## Preparing a release

The order that has worked, and each step is a thing that has caught a real defect:

1. Bump `bundleVersion` (above) and the add-on's `blender_manifest.toml` `version` if the add-on ships too.
2. Run every gate: `Tools/verify_*.py --selftest`, `Tools/verify_*.ps1 -SelfTest`, and the add-on's own.
   Record the counts in the release doc, including any that are red.
3. Build the archive, then **install-test** it in an empty folder (`--about`, one export, one screenshot).
4. Write `docs/RELEASE_<version>.md`: the command, the SHA256, the gate counts, and what a tester should
   look at — by name, not "check the visuals".
5. Run `Tools/release.py --check` — and `--repo addon --check` — which reads that document back and compares the hash
   it records against the archive on disk. Publishing is `--publish --confirm <tag>`, done only when a person says go.
   The procedure, and the defects each check has caught, are in [`docs/RELEASING.md`](docs/RELEASING.md).

