# The settings panel, built from the shader's own groups

The panel **is** the shader's interface. A settings row is one control - an ID property on the character's root empty, a
driver onto a socket, a range, a label - and every one of them now comes from the node group its copies wear: a socket's
name is the row's label *and* the property it drives, an interface **panel** is its section, its `description` is the
tooltip, its default and range are the control's.

**Neither manifest states a setting.** A control's property is its socket's name and the namespace it lives in is the
generated group on the character, so not even the decal controls - which used to share Looper's names - need a row.

| file | before the rework | after |
|---|---|---|
| `umashader-0.2.6/manifest.toml` | 302 lines, 27 rows | **62 lines, no rows** |
| `spork-1.0/manifest.toml` | 172 lines, 12 rows | **75 lines, no rows** |
| `uma-shader.interface.json` | 45 lines, 7 inner-target rows | 33, no settings |

The gate is [`Tools/verify_setting_derivation.py`](../Tools/verify_setting_derivation.py); the measurement it reads comes
from [`Tools/probe_setting_derivation.py`](../Tools/probe_setting_derivation.py); the panel it holds the shaders to is
[`Tools/shader_panel_baselines.json`](../Tools/shader_panel_baselines.json).

## What lives in the libraries

Everything a row used to carry, and each moved there *from the rows* before they were deleted:

* **the controls themselves**, for the seven that used to target a node *inside* a material: the five eye knobs and the
  two decal ones are sockets on `Eye Controls` and `Decal Controls`, built by
  [`Tools/promote_role_controls.py`](../Tools/promote_role_controls.py). Each role declares the group it wears with the
  manifest's `groups` table. The nodes they replaced (`Cry Switch`, `Highlight Colour 0/1`, `UMA Decal Opacity`,
  `UMA Decal Tint`) are gone: one value, one place.
* **the sections**, as interface **panels** - ten on Looper's `Uma Shader`, three on Spork's, one on each new group.
  Socket order inside a panel is the row order the manifest used to describe.
* **the tooltips**, as socket `description`s, written by
  [`Tools/author_interface_panels.py`](../Tools/author_interface_panels.py).
* **the property names**, by naming the sockets for them:
  [`Tools/rename_interface_sockets.py`](../Tools/rename_interface_sockets.py) turns `Crying` into `Eye Cry`, so the key
  the panel derives is `uma_shader_eye_cry` - the property every saved file already holds - with no row needed.

## What the manifest still states, and why

Only what a name cannot. The key is the socket name snaked plus `key_prefix`, so:

* `Eye Cry` → `uma_shader_eye_cry` (Looper) and `spork_eye_cry` (Spork): the prefix does the work, no rows.
* `Decal opacity` → `uma_shader_decal_opacity` (Looper) but `spork_decal_opacity` (Spork) - and the two decal controls
  are deliberately *shared*, because a scene wearing both shaders has one decal opacity, not two. So Spork states those
  two rows and nothing else.

A row that names a socket may be a restatement: `validate` demands `kind` and `default` only of a row that targets a node
inside a material, which is the only kind no interface describes.

## The rules

* **A socket the material feeds is data flowing in, not a knob.** One test keeps every map input out of the panel.
* **A socket the manifest sets itself is not a per-character knob.** `part_inputs` and a texture rule's `set_inputs`
  name sockets whose value is a *part's*: `Toggle If Face [0=Off,1=On]` is 1 on the face and 0 on the body, and the
  drivers read one property on the root empty. Computed from the manifest, so it cannot go stale.
* **One key is one control.** The same socket offered by two roles' groups draws one row; the first role wins
  (`default` first, then by name) and the collision is reported.
* **A stated row wins field by field.** A row naming a node inside a material is passed through untouched.
* **A derived row never drives a link.** On a copy that wires its socket the link decides the value.
* **A socket that set no range of its own is not given the float type's.** Blender reports `±3.4e38` for an interface item
  nobody ranged, and that number goes straight into the custom property's slider.
* **A copy answers only for the shader it was made from.** Both libraries carry an `Eye Controls`, so a group *name*
  cannot decide whose copy a material is; the tag `Shading` writes can. `Tools/verify_shader_roles.py` gates it.
* **A derivation nobody can believe reports instead of inventing.** Rows that cannot be a control are dropped and named;
  the rows that did derive are kept, because they are what works.

## The numbers

`python Tools/verify_setting_derivation.py --selftest` - the rules on synthetic interfaces, 27 checks, no Blender.
`python Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json` - the shipped libraries
against the recorded panel, **63 checks**.

| | Looper | Spork |
|---|---|---|
| rows the panel draws | 27, unchanged in key, section, tooltip and default | 13 (12 + `spork_base`) |
| drivers on 1001/00, before → after | 332 → **332** (246 body, 11 eye, 75 decal, 0 brows) | 126 → **126** (32, 8 face, 11, 75, 0) |
| properties on the root | 27 → **27** | 12 → **12** |
| `verify()` | 155 checked, 0 wrong → **same** | 63 checked, 0 wrong → **same** |

**The picture does not change either.** 1001/00 shaded and rendered from a fixed camera through the pre-promotion
library and through the shipped one: **0 of 409,600 pixels differ, largest channel delta 0.000000**. All seven nodes the
promotion deletes held exactly the value of the socket that replaced them, and no driver named one of them.

## Where the values live

One generated `PropertyGroup` per shader, hanging off the character's root (`uma_values_looper.eye_cry`), built from the
table by `ShaderValues.ensure`: one real RNA property per control, named by its key, in the table's order, carrying the
library's label, tooltip and range. The Custom Properties panel holds **nothing** of ours.

The obvious container, an `IDPropertyGroup`, cannot be done: a nested ID property carries no UI data at all -
`id_properties_ui` answers `does not support UI data` for the group and `Property not found in IDProperty group` for every
nested path, identically on 5.2 and 5.3 - so it would cost every control its tooltip, its slider range and its colour
picker, which is exactly what the derivation exists to supply. Measured for the `PropertyGroup` instead, on both
versions: a driver on `uma_values_looper.eye_cry` follows a write from Python as a flat property does (0.75 in, 0.7500
out); the values survive save, load, **and a re-save by a Blender that has never registered the class**; and a property
with no stated range gets the same fallbacks the loose property had, so a slider never spans the float type.

`key_prefix` stops naming anything - the group is the namespace, so a key is the socket name snaked and two shaders
cannot collide. The field is read once, by `ShaderManifest.describe_key_prefix`, to find the loose property an older
build wrote; `ShaderValues.migrate` lifts it into the group and leaves it in place for a build that predates the
container. Migration runs **before** any seeding, because seeding treats "still the default" as "nothing holds this" and
would otherwise overwrite a look the user set; and the `-1` sentinel an older build wrote is recognised rather than
migrated, because an RNA float clamps it to the property's floor instead of storing it.

Three defects the container shook out, each caught by measuring rather than by the editor: `interface_of` was keeping a
live RNA array as a colour's default; `_is_local_copy` recognised only the loose-property data path, so `status()` would
have called every driven character baked; and `verify_eye_panel.py` still looked a key up by its old prefixed name.

## The changes a user sees, all of them

Five rounds of this, each one line in a diff and none of them a defect:

1. **The Decals section comes before Eye highlights.** Role order is `default` first, then by role name; the file used to
   list the eye rows first.
2. **Three reset-to-default values come from the library**: `Ambient Rimlight Size` 0.1 → 0.4, `Ambient Rimlight
   Intensity` 1.0 → 0.4, `Rimlight Intensity` 1.0 → 0.2. The look is unaffected - a character's value is seeded from the
   copy - so what changes is where the reset button returns to, and it now returns to what the master shows.
3. **Sliders span what their socket accepts**, which is not what the rows advertised: `Diffuse Intensity` and `Shaded
   Intensity` were 0..8 against a socket clamping at 2, `Light Threshold` 0..4 against 1, while four others were 8
   against a socket allowing 10.
4. **Six labels are the socket's own spelling**, because the socket name is now also the property key: `Crying` → `Eye
   Cry`, `Tremble rate` → `Eye Tremble Rate`, `Tremble amount` → `Eye Tremble Amount`, `Highlight colour` → `Eye Color
   Hi0`, `Second highlight colour` → `Eye Color Hi1`, `Toggle World Light Influence` → `World Light`. Spork's three
   hand-written labels (`Highlight colour`, `Light intensity`, `Coloured light`) read as their socket names, which is how
   Looper already spelled them.
5. **The Custom Properties list holds none of the controls.** They live in a generated `PropertyGroup` per shader, so the
   panel is the only place they appear - and each still carries its own tooltip, slider range and colour picker, because
   they are RNA properties rather than ID properties. See *Where the values live*.

## The baseline, and how to change the panel on purpose

`Tools/shader_panel_baselines.json` records every row the panel draws: key, label, kind, section, tooltip, default. The
gate compares against it row by row, in order. It is a *baseline* and not a derivation of the manifest because what a row
carried is deleted with the row - a tooltip that failed to reach the library cannot be recovered from the manifest
afterwards.

```powershell
# the interfaces the gate reads (regenerate after touching a library or a manifest)
blender --background --factory-startup --python Tools/probe_setting_derivation.py -- --dump BuildDev/manifest_recon/interfaces.json
python  Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json

# re-record the panel, only when it is MEANT to change - the gate fails on every difference from this file
blender --background --factory-startup --python Tools/probe_setting_derivation.py -- --baseline Tools/shader_panel_baselines.json
```

## What was measured and rejected

* **"A socket the group's own tree does not read is not a control."** Every driveable socket is read: 27 of 27 on
  Looper's `Uma Shader`, 8 of 8 and 6 of 6 on Spork's. Reading that was its own trap: the tree carries **twelve
  `Group Input` nodes** (built by merging graphs), and an instrument that asks "the" group input reports 26 unread.
* **Scoping a derived row to the role it came from.** `spork_shadow_softness` is derived from the body's group and the
  FACE variant offers it too; scoping it to `default` would stop the face following the slider.
* **Reading `key_prefix` off the expanded manifest.** `expand` drops it once the rows' keys are complete, so
  `spork_base` came out as `base`.
* **A dump with `sort_keys=True`**, and roles sorted by name: the probe wrote both sorted, so the gate measured an
  alphabetical fiction of the interface order and of the role order the panel takes.
* **Keeping three rows whose reset values disagree with the library** - stating them pulled `max` and `soft_max` back
  with them, because any row with a `default` is treated as a whole row.
* **The `IDPropertyGroup` container**, above: measured, and it costs the tooltips.

## Still open

* **Per-role `groups` for a role that has none.** Spork's `face` and `eye_inner` roles still wear the body's group or
  their own unnamed ones.
