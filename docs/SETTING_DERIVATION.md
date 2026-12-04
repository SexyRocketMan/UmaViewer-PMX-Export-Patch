# The settings panel, built from the shader's own groups

The panel **is** the shader's interface. A settings row is one control - an ID property on the character's root empty, a
driver onto a socket, a range, a label - and every one of them now comes from the node group its copies wear: a socket's
name is the row's label, an interface **panel** is its section, its `description` is the tooltip, its default and range
are the control's. A shader's manifest states only what an interface cannot: the property name a value has already been
saved under.

What that did to the two files:

| file | before | after |
|---|---|---|
| `umashader-0.2.6/manifest.toml` | 263 lines | **93** - six one-line rows |
| `spork-1.0/manifest.toml` | 146 lines | **99** - seven one-line rows |
| `uma-shader.interface.json` | 45 lines, seven inner-target rows | 33, no settings at all |

The gate is [`Tools/verify_setting_derivation.py`](../Tools/verify_setting_derivation.py); the measurement it reads comes
from [`Tools/probe_setting_derivation.py`](../Tools/probe_setting_derivation.py); the panel it holds the shaders to is
[`Tools/shader_panel_baselines.json`](../Tools/shader_panel_baselines.json).

## What moved into the libraries

Three things a row used to carry had nowhere else to live, and each now lives in the `.blend` where it belongs:

* **the seven controls that were targeted at a node *inside* a material** - the five eye knobs (`Crying`, `Tremble
  rate`, `Tremble amount`, the two highlight colours) and the two decal ones - are now sockets on two new groups,
  `Eye Controls` and `Decal Controls`, built by [`Tools/promote_role_controls.py`](../Tools/promote_role_controls.py).
  A role declares the group it wears with the manifest's `groups` table, so one lookup answers for every material of a
  character. The source nodes the controls used to be (`Cry Switch`, `Highlight Colour 0/1`, `UMA Decal Opacity`,
  `UMA Decal Tint`) are gone: one value, one place.
* **the sections** are interface **panels**. Looper's `Uma Shader` gained ten, Spork's `Simple Diff + Shaded` three,
  and the two new groups one each. Socket order inside a panel is the row order the manifest used to describe.
* **the tooltips** are the sockets' `description`s - 20 on Looper's body group, 5 on Spork's, and the seven promoted
  ones came with theirs. Written by [`Tools/author_interface_panels.py`](../Tools/author_interface_panels.py), from the
  manifest rows, **before** the rows were deleted; that order is the point, because what a row said is gone with it.

## What the manifest still states, and why

Only the property name, and only where the socket's own name would rename a value somebody has already saved. The key
is the socket name snaked, so `Crying` would become `uma_shader_crying` where users' files hold `uma_shader_eye_cry` -
and Spork's two decal rows deliberately keep Looper's names, because a scene wearing both shaders has one decal opacity.
Those rows carry `input` and `key` and nothing else; `validate` now allows that for a row that names a socket, while a
row that targets a node inside a material (no interface describes that node) still has to be a whole row.

## The rules

* **A socket the material feeds is data flowing in, not a knob.** One test keeps every map input out of the panel.
* **A socket the manifest sets itself is not a per-character knob.** `part_inputs` and a texture rule's `set_inputs`
  name sockets whose value is a *part's*: `Toggle If Face [0=Off,1=On]` is 1 on the face and 0 on the body, and the
  drivers read one property on the root empty. The list is computed from the manifest, so it cannot go stale.
* **One key is one control.** The same socket offered by two roles' groups draws one row; the first role wins
  (`default` first, then by name) and the collision is reported.
* **A stated row wins field by field.** The file is a decision, the filters above are defaults. A row naming a node
  inside a material is passed through untouched.
* **A derived row never drives a link.** On a copy that wires its socket the link decides the value, so a driver there
  would be one the panel moves and nothing reads.
* **A socket that set no range of its own is not given the float type's.** Blender reports `±3.4e38` for an interface
  item nobody ranged, and that number goes straight into the custom property's slider - a control a user cannot hit a
  value on. A promoted socket is exactly what produces one.
* **A derivation nobody can believe reports instead of inventing.** Rows that cannot be a control - a restatement that
  names no socket - are dropped and named; the rows that did derive are kept, because they are what works.

## The numbers

`python Tools/verify_setting_derivation.py --selftest` - the rules on synthetic interfaces, 24 checks, no Blender.
`python Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json` - the shipped libraries
against the recorded panel, **63 checks**.

| | Looper | Spork |
|---|---|---|
| rows the panel draws | 27, unchanged | 13 (12 + `spork_base`) |
| labels, sections, tooltips, defaults | identical | identical but for three labels |
| drivers on 1001/00, before → after | 332 → **332** (246 body, 11 eye, 75 decal, 0 brows) | 126 → **126** (32, 8 face, 11, 75, 0) |
| properties on the root | 27 → **27** | 12 → **12** |
| `verify()` | 155 checked, 0 wrong → **same** | 63 checked, 0 wrong → **same** |

**The picture does not change either.** 1001/00 shaded and rendered from a fixed camera through the pre-promotion
library and through the shipped one: **0 of 409,600 pixels differ, largest channel delta 0.000000**. The promotion
re-points links rather than re-valuing them, and that was checked first: all seven nodes it deletes held exactly the
value the socket it replaced carries, in both libraries, and no driver named one of them.

## The four things that did change

Each is one line in a diff and none of them is a defect; they are recorded here so the next reader does not have to
rediscover them.

1. **The Decals section now comes before Eye highlights.** Role order is `default` first, then by role name, and the
   file used to list the eye rows first. The properties move in a saved file on the next `Hook up`.
2. **Three reset-to-default values now come from the library**: `Ambient Rimlight Size` 0.1 → 0.4, `Ambient Rimlight
   Intensity` 1.0 → 0.4, `Rimlight Intensity` 1.0 → 0.2. The look is unaffected - a character's value is seeded from
   the copy, which always held the socket's number - so what changes is where the row's reset button returns to, and it
   now returns to the value the master material actually shows.
3. **Sliders span what their socket accepts**, which is not what the rows advertised: `Diffuse Intensity` and
   `Shaded Intensity` were 0..8 against a socket that clamps at 2, `Light Threshold` was 0..4 against 1, while four
   others (`Metallic`, `Highlight`, `Rimlight`, `Emission Intensity`) were 8 against a socket that allows 10. Values
   past a socket's clamp were never reachable in the shader, so the shorter sliders lose nothing that worked.
4. **Three of Spork's labels are the socket's spelling**: "Highlight colour", "Light intensity" and "Coloured light" now
   read "Highlight Color", "Light Intensity" and "Colored Light" - which is how Looper already spelled them.

## The baseline, and how to change the panel on purpose

`Tools/shader_panel_baselines.json` records every row the panel draws: key, label, kind, section, tooltip, default. The
gate compares against it row by row, in order. It is a *baseline* and not a derivation of the manifest precisely because
what a row carried is deleted with the row - a tooltip that failed to reach the library cannot be recovered by reading
the manifest afterwards.

So the panel is pinned. Commands:

```powershell
# the interfaces the gate reads (regenerate after touching a library or a manifest)
blender --background --factory-startup --python Tools/probe_setting_derivation.py -- --dump BuildDev/manifest_recon/interfaces.json
python  Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json

# re-record the panel, only when it is MEANT to change - the gate fails on every difference from this file
blender --background --factory-startup --python Tools/probe_setting_derivation.py -- --baseline Tools/shader_panel_baselines.json
```

## What was measured and rejected

* **"A socket the group's own tree does not read is not a control."** Every driveable socket is read: 27 of 27 on
  Looper's `Uma Shader`, 8 of 8 and 6 of 6 on Spork's, so the rule excludes nothing. Reading that was its own trap:
  the tree carries **twelve `Group Input` nodes** (it was built by merging graphs), and an instrument that asks "the"
  group input reports 26 sockets unread.
* **Scoping a derived row to the role it came from.** `spork_shadow_softness` is derived from the body's group and the
  FACE variant offers it too; scoping it to `default` would stop the face following the slider.
* **Reading `key_prefix` off the expanded manifest.** `expand` drops it once the rows' keys are complete, so
  `spork_base` came out as `base`. The prefix is read from the file as its author wrote it.
* **A dump with `sort_keys=True`.** The probe wrote its interfaces sorted, so the gate measured an alphabetical fiction
  of the interface's row order. It also wrote the roles sorted, which is not the order the panel takes them in.
* **Keeping three rows whose reset values disagree with the library.** Stating them pulled `max` and `soft_max` back
  with them - `normalise_row` treats any row with a `default` as a whole row - so preserving a 0.1 would have cost five
  lines and restored a range the socket does not have. The library's number won instead; see change 2 above.

## Still open

* **The property container.** The values are 27 loose custom properties per character root. `root["uma_shader"] =
  {id = …, values = {…}}` is measured and gated (`Tools/verify_id_driver_paths.py`: a nested group drives exactly as a
  flat property does, and a *string* sub-property reads zero, so `id` and `values` are separate keys), and it is what
  makes `key_prefix` unnecessary. Not done.
* **Per-role `groups` for a role that has none.** Spork's `face` and `eye_inner` roles still wear the body's group or
  their own unnamed ones; the promotion covers the eye and the decal only.
