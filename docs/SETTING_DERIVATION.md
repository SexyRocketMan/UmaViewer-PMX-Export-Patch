# The settings panel, built from the shader's own groups

The panel **is** the shader's interface. A settings row is one control - an ID property on the character's root empty, a
driver onto a socket, a range, a label - and every one of them now comes from the node group its copies wear: a socket's
name is the row's label *and* the property it drives, an interface **panel** is its section, its `description` is the
tooltip, its default and range are the control's.

**Looper's manifest states no setting; Spork's states two.** A control's property is its socket's name and the namespace it lives in is the
generated group on the character, so not even the decal controls - which used to share Looper's names - need a row.

| file | before the rework | after |
|---|---|---|
| `umashader-0.2.6/manifest.toml` | 302 lines, 27 rows | **68 lines, no rows** |
| `spork-1.0/manifest.toml` | 172 lines, 12 rows | **83 lines, 2 rows** |
| `uma-shader.interface.toml` | 45 lines of JSON, 7 inner-target rows | a flat `.toml`, no settings, and a note on each block |

The gate is [`Tools/verify_setting_derivation.py`](../Tools/verify_setting_derivation.py); the measurement it reads comes
from [`Tools/probe_setting_derivation.py`](../Tools/probe_setting_derivation.py); the panel it holds the shaders to is
[`Tools/shader_panel_baselines.json`](../Tools/shader_panel_baselines.json).

## What lives in the libraries

Everything a row used to carry, and each moved there *from the rows* before they were deleted:

* **the controls themselves**, for the seven that used to target a node *inside* a material: the eye and decal knobs are
  sockets on the eye role's own group and the decal role's, built by
  [`Tools/promote_role_controls.py`](../Tools/promote_role_controls.py). Each role declares the group it wears with the
  manifest's `role_groups` table - `role_groups = { eye = ["Cry system", "NodeGroup"], decal = "Decal Shader" }`. The nodes they replaced
  (`Cry Switch`, `Highlight Colour 0/1`, `UMA Decal Opacity`, `UMA Decal Tint`) are gone: one value, one place.
* **the sections**, as interface **panels** - ten on Looper's `Uma Shader`, three on Spork's, and one on each role group
  (`Eye highlights`, `Decals`), so a role's controls are grouped the way the file grouped them. Socket order inside a
  panel is the row order the manifest used to describe.
* **the tooltips and the defaults**, as socket `description`s and `default_value`s: the tooltips by
  [`Tools/author_interface_panels.py`](../Tools/author_interface_panels.py), and the defaults are what makes a fresh
  character look like the shipped one - a promoted socket starts at the group's own default, which is `0` unless the
  value is carried across. `Cry system` therefore ships `Eye Tremble Rate` at 2.0 and `Eye Tremble Amount` at 0.15, and
  `Decal Shader` ships opacity at 1.0 and a white tint; the panel seeds a new character from those.
* **the property names**, by naming the sockets for them:
  [`Tools/rename_interface_sockets.py`](../Tools/rename_interface_sockets.py) turns `Crying` into `Eye Cry`, so the key
  the panel derives is `uma_shader_eye_cry` - the property every saved file already holds - with no row needed.

## What the manifest still states, and why

Only what a name cannot. The key is the socket name snaked plus `property_prefix`, so:

* `Eye Cry` → `uma_shader_eye_cry` (Looper) and `spork_eye_cry` (Spork): the prefix does the work, no rows.
* `Decal opacity` → `uma_shader_decal_opacity` (Looper) but `spork_decal_opacity` (Spork) - and the two decal controls
  are deliberately *shared*, because a scene wearing both shaders has one decal opacity, not two. So Spork states those
  two rows and nothing else. It is the only settings block either manifest has.

A row that names a socket may be a restatement: `validate` demands `kind` and `default` only of a row that targets a node
inside a material, which is the only kind no interface describes.

## The rules

* **A socket the material feeds is data flowing in, not a knob.** One test keeps every map input out of the panel.
* **A socket the manifest sets itself is not a per-character knob.** `bodypart_sockets` and a texture rule's `set_inputs`
  name sockets whose value is a *part's*: `Toggle If Face [0=Off,1=On]` is 1 on the face and 0 on the body, and the
  drivers read one property on the root empty. Computed from the manifest, so it cannot go stale.
* **One key is one control.** The same socket offered by two roles' groups draws one row; the first role wins
  (`default` first, then by name) and the collision is reported.
* **A role may wear several groups.** `groups = { eye = ["Cry system", "NodeGroup"] }` derives one interface from all of
  them, in the declared order - the eye's cry controls live on the first graph and its highlight colours on the second.
  The first group wins a socket two of them offer. **A socket is fed only when every group offering it links it**: the
  eye's `Highlight threshold` is a link on one graph and a free socket on the other, and a union of the fed sets would
  have dropped the knob. `ShaderManifest.merge_interfaces` owns the rule; the gate's selftest holds both halves of it.
* **A stated row wins field by field.** A row naming a node inside a material is passed through untouched.
* **A derived row never drives a link.** On a copy that wires its socket the link decides the value.
* **A socket that set no range of its own is not given the float type's.** Blender reports `±3.4e38` for an interface item
  nobody ranged, and that number goes straight into the custom property's slider.
* **A copy answers only for the shader it was made from.** Two libraries can name the same group - both did, as
  `Eye Controls`, before Looper's became `Cry system` - so a group *name* cannot decide whose copy a material is; the tag
  `Shading` writes can. `Tools/verify_shader_roles.py` gates it.
* **A derivation nobody can believe reports instead of inventing.** Rows that cannot be a control are dropped and named;
  the rows that did derive are kept, because they are what works.

## The numbers

`python Tools/verify_setting_derivation.py --selftest` - the rules on synthetic interfaces, 27 checks, no Blender.
`python Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json` - the shipped libraries
against the recorded panel, **63 checks**.

| | Looper | Spork |
|---|---|---|
| rows the panel draws | **28** - the eye role wears two groups, so its four cry controls and two highlight colours are six rows | **14**, six of them eye rows it had lost while the shared `role_groups` still named `Eye Controls` |
| drivers on 1001/00, before → after | 294 → **302** (205 body, 4 → 12 eye, 85 decal) | 128 → **129** (24 body, 8 face, 11 → 12 eye, 85 decal) |
| keys held on the root | 26/26 → **28/28** | 12/13 → **13/14** (`spork_base` is the one a shaded character never gets) |
| `verify()` | 134 → **136 checked, 0 wrong** | 58 → **59 checked, 0 wrong** |

Spork's eye rows came back with the shared `role_groups` fix rather than with any change to its own manifest: the eyeballed
`Eye Controls` its inherited table named had stopped existing, so the role resolved to nothing and its controls were
drawn from no interface at all. Its decals also came back - `Uma Decal` had arrived in Spork's library with
`Decal Map.001`, and a recipe naming `Decal Map` found nothing, which left every decal on mmd_tools' lit material in
silence (`Umashader.image_node` now matches Blender's `.###` suffix).

The eye role's count falls because four rows now drive four sockets on **one** group - `Cry system` - where eleven
targets used to be written across two materials.

**The fixture was re-exported on 2026-12-06**: `HeadlessExports/1001_00.pmx` had been overwritten by a tool that takes an
output path as its first argument, and re-exporting 1001/00 with the current exporter gives a file with a different slot
list - 85 decal drivers where the old export had 75, 205 body drivers where it had 246. The figures above are a
**same-fixture** A/B (HEAD's library against the current one); the earlier round's 332 drivers and 155 checked belong to
the old export, whose content `../uma_bugrepro/verify/1001_00.pmx` reproduces (246 body drivers, and 335 / 154 on the
current library). The re-export is a real 1001/00 export, not a byte-for-byte replacement.

**The picture does not change either.** 1001/00 shaded and rendered from a fixed camera through the pre-promotion
library and through the shipped one: **0 of 409,600 pixels differ, largest channel delta 0.000000**. All seven nodes the
promotion deletes held exactly the value of the socket that replaced them, and no driver named one of them.

## Where the values live: loose ID properties, and why not a container

The values are one ID property per control on the character's root empty - `uma_shader_eye_cry`, `spork_eye_cry`,
`uma_shader_decal_opacity` - with the tooltip, range and colour subtype written through `id_properties_ui`. That is
visibly untidy (27 entries in the Custom Properties panel) and it is the only shape that works, which two containers
were measured to prove:

* **an `IDPropertyGroup`**, `root["uma_shader"] = {id, values{…}}`, cannot carry the UI data at all: `id_properties_ui`
  answers `does not support UI data` for the group and `Property not found in IDProperty group` for every nested path,
  identically on 5.2 and 5.3. It would cost every control its tooltip, slider range and colour picker.
* **a generated `PropertyGroup`** (`uma_values_looper.eye_cry`) gives all of that back and leaves the Custom Properties
  panel empty: it drove correctly, kept its metadata, and survived save, load, and a re-save by a Blender that never
  registered the class. It was shipped, then measured once more **in a Blender with the add-on disabled**, where every
  driven socket read **0** - `Diffuse Intensity` 1.75 → 0.0, `Global Color` white → black - because an RNA path from a
  class only we register does not resolve, and an unresolved driver path reads zero in silence. A character opened
  without the add-on would have been dark, and its values unreachable. Reverted.

So the rule is the property format's own: **an ID property resolves in any Blender, an RNA path resolves only where the
class exists.** The prefix is what keeps two shaders' values apart on one character, since a container cannot be the
namespace - and the alphabetical clustering it gives the Custom Properties list is the tidiest that list can be.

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
5. **The Custom Properties list is the value editor of last resort**, and deliberately so: it is the only place the
   controls can be seen and changed in a Blender without this add-on. See *Where the values live* for the two
   containers that were built, measured and taken back out.
6. **Two eye controls are gone and one arrived**, because the eye graph was rebuilt: `Eye Color Hi0` / `Eye Color Hi1`
   were rows on nodes the new graph does not have, and `Cry system` offers `Highlight threshold` instead - so the panel
   is **26 rows**, and `Highlight threshold` is the one row with no tooltip yet. Everything else is unchanged in key,
   order, label, section, tooltip and default: the baseline gate failed on exactly those two differences (two keys
   missing, one new) before the baseline was re-recorded, and on nothing else.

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

## Where the values could live: every type, measured

The values are loose ID properties, and that was decided by measurement rather than by taste. Each row below is a probe
on Blender 4.2.23, 4.5.14, 5.2.0 and 5.3.0 unless it says otherwise, and the decisive test is always the same one: save a
file, reopen it in a Blender with **no add-on enabled**, and read the driven socket.

| storage | tooltip / range / picker | drives without the add-on | entries in Custom Properties | editable without the add-on |
|---|---|---|---|---|
| loose ID properties (`root["uma_shader_eye_cry"]`) - **shipping** | yes, `id_properties_ui` | **yes** | 27 | yes, Custom Properties |
| nested `IDPropertyGroup` (`root["uma_shader"]["values"][x]`) | **no** - impossible | yes | 1 | yes |
| `PropertyGroup` + `PointerProperty` | yes, full RNA | **no** - reads 0 | 0 | no |
| node group datablock, values as **interface defaults** | yes - description, min/max, colour subtype; no soft range/step/precision | **yes** | **0** | yes, in the node group's interface |
| legacy `["_RNA_UI"]` | no - ignored since 3.x | yes | 27 | yes |

Two of those are dead ends for reasons worth writing down, because both look like they should work:

* **Nested UI data does not exist at any level.** The binding takes one bare name and looks it up with
  `IDP_GetPropertyFromGroup`, and `IDP_ui_data_type()` returns `IDP_UI_DATA_TYPE_UNSUPPORTED` for an `IDPropertyGroup`
  itself - which is why the group is refused with `does not support UI data` and every path form with `Property not
  found in IDProperty group`. It is a data-model limit, not a gap in the binding, and no release note from 4.5 to 5.3
  mentions nested or path-based UI data. A nested container therefore costs every tooltip, slider range and colour
  picker.
* **A `PropertyGroup`'s data does not survive the add-on.** It has the richest UI - real RNA properties - and it is
  unreachable in a file opened without the class: the driver caches its resolved pointer, so an in-session test looks
  healthy and only a save/reload shows the zero. Since 5.0 the data is not even in the custom-properties container.

**And one route does meet all four**, measured the same way: a **node group datablock per character** whose 27
*interface* inputs are the values. Save it, reopen with nothing registered, and a driver reading
`interface.items_tree["Eye Cry"].default_value` still reads 0.42 on both 4.5 and 5.2 - one path, no version branch. The
interface carries a description, `min_value`/`max_value`, a colour subtype and interface **panels** to fold 27 sockets
into sections, and its defaults are what Blender's own Group Sockets editor edits. What it does not carry is
`soft_min`/`soft_max`/`step`/`precision`, and the place a user without the add-on edits moves from the character's Custom
Properties to that group's interface. Two traps found on the way: a material's **embedded** node tree is not a usable
driver target across a reload (it reads 0 while still holding the value), and a datablock with no user is **purged on
save** - `use_fake_user` is not optional.

## What was measured and rejected

* **"A socket the group's own tree does not read is not a control."** Every driveable socket is read: 27 of 27 on
  Looper's `Uma Shader`, 8 of 8 and 6 of 6 on Spork's. Reading that was its own trap: the tree carries **twelve
  `Group Input` nodes** (built by merging graphs), and an instrument that asks "the" group input reports 26 unread.
* **Scoping a derived row to the role it came from.** `spork_shadow_softness` is derived from the body's group and the
  FACE variant offers it too; scoping it to `default` would stop the face following the slider.
* **Reading `property_prefix` off the expanded manifest.** `expand` drops it once the rows' keys are complete, so
  `spork_base` came out as `base`.
* **A dump with `sort_keys=True`**, and roles sorted by name: the probe wrote both sorted, so the gate measured an
  alphabetical fiction of the interface order and of the role order the panel takes.
* **Keeping three rows whose reset values disagree with the library** - stating them pulled `max` and `soft_max` back
  with them, because any row with a `default` is treated as a whole row.
* **The `IDPropertyGroup` container**, above: measured, and it costs the tooltips.

## Still open

* **Per-role `role_groups` for a role that has none.** Spork's `face` and `eye_inner` roles still wear the body's group or
  their own unnamed ones.
* **`Highlight threshold` on `Cry system`** is the panel's one undocumented control: it has no socket `description`, and
  its default is `0.0` while the socket of that name on the eye material's other group sits at `0.3`. It feeds a group's
  **Offset** input rather than a threshold comparison, so both the name and the range want a second look before they are
  written into the guide.
