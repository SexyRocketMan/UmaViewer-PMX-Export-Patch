# The settings panel, built from the shader's own groups

A settings row is one control: an ID property on the character's root empty, a driver onto a socket, a range, a label.
Until the derivation was wired, every one of them was written out in the shader's manifest - 27 rows for Looper, 12 for
Spork - so a shader with one socket more than its manifest meant editing the manifest as well. The panel now builds its
table from the **group interfaces the copies actually wear**, and the manifest's `settings` become overrides on top.

The gate is [`Tools/verify_setting_derivation.py`](../Tools/verify_setting_derivation.py); the measurement it reads comes
from [`Tools/probe_setting_derivation.py`](../Tools/probe_setting_derivation.py).

## Where it lives

| what | where |
|---|---|
| the pure rules, and the derived table | `ShaderManifest.derive_settings`, `derive_table`, `per_part_sockets`, `key_prefix`, `derivation_problems` |
| reading a copy: which group, what it offers, what it is fed | `UmaShaderControl.shader_group_of`, `interface_of`, `fed_sockets`, `roles_for`, `master_roles` |
| the table itself, per character | `UmaShaderControl.table_for(manifest, roles)`, `cached_table`, `use_table(context, manifest, materials)` |

`use_table(context, manifest=…, materials=…)` is the seam: `materials` is the character whose panel is being built, so
two characters wearing the same shader can be derived from different groups. With no `materials` the library's own
masters stand in - what any copy will offer - and with neither, or with no library in the scene, the manifest's own rows
are the table, which is what every build before this did.

## The rules, and why each one is a rule

* **A socket the material feeds is data flowing in, not a knob.** One test keeps every map input out of the panel, and
  it needs no list: the map inputs in the shipped libraries are all connected.
* **A socket the manifest sets itself is not a per-character knob.** `part_inputs` and a texture rule's `set_inputs`
  name sockets whose value is a *part's*: `Toggle If Face [0=Off,1=On]` is 1 on the face and 0 on the body, and the
  drivers read one property on the root empty, so a control on it would drive both copies to the same number. The list
  is computed from the manifest, so a rule that stops setting a socket stops holding it back in the same edit. Measured
  on Looper: the two sockets a naive derivation would expose are exactly those two, and with this rule the derived
  panel is the file's 27 rows, nothing added and nothing reordered.
* **One key is one control.** The same socket offered by two roles' groups draws one row; the first role wins
  (`default` first, then by name) and the collision is reported. Spork reports nine of them, which is its groups being
  what they are: `Shadow Softness` and four neighbours are on the body's group and the FACE variant both.
* **A stated row wins field by field, and may force a socket the material feeds.** The file is a decision, the filter
  above is a default. A row that names a node *inside* a material has no interface to derive from and is passed
  through untouched - those are the seven rows Looper and Spork still author, and promoting them onto a per-role group
  is the next step.
* **A derived row never drives a link.** A row invented from an interface applies only where the socket is free: on a
  copy that wires it, the link decides the value, so a driver there would be one the panel moves and nothing reads.
  Two materials wearing one group can disagree about this - `Spork Eye Inner` leaves `Base` free while `Spork Shader`
  feeds it - which is why the test is per copy and not per interface.
* **A derivation nobody can believe reports instead of rendering.** An empty table, a stated row no group offers, or a
  per-part socket that has stopped matching is a page of sliders nothing reads, so the table falls back to the file's
  rows and the panel draws the sentences in red above them. `use_table` keeps them in `TABLE_PROBLEMS`, `describe()`
  says `stated` rather than `derived`, and `hook()` puts them in its report's notes.

## The numbers

`python Tools/verify_setting_derivation.py --selftest` - the rules on synthetic interfaces, 21 checks, no Blender.
`python Tools/verify_setting_derivation.py --interfaces BuildDev/manifest_recon/interfaces.json` - the shipped
libraries, 24 checks. The dump is written by
`blender --background --factory-startup --python Tools/probe_setting_derivation.py -- --dump <that file>`.

| shader | stated rows | derived rows | what the derivation adds |
|---|---|---|---|
| `example-1.0` | 0 | 0 | nothing: `settings = false` is what it means, and its five sockets are all fed |
| `spork-1.0` | 12 | 13 | `spork_base` - a colour socket `Spork Eye Inner` leaves free and the graph reads |
| `umashader-0.2.6` | 27 | 27 | nothing: the file's 27 rows, same keys, same order, same sections |

On a real character - 1001/00, `Shading` then `Hook up` - the two builds agree exactly, measured on both sides:

| | before the wiring | after |
|---|---|---|
| drivers | 332 | 332 |
| per role | 246 body, 11 eye, 75 decal, 0 brows | identical |
| properties on the root | 27 | 27 |
| `verify()` | 155 checked, 0 wrong | 155 checked, 0 wrong |

Spork on the same model is likewise identical (126 drivers: 32 body, 8 face, 11 eye, 75 decal; 63 checked, 0 wrong):
1001/00 wears no `eye_inner` copy, so `spork_base` is not in her table at all. That is the per-character half doing its
job - the control appears for a character who wears the role, and nobody else pays for it.

## What was measured and rejected

* **"A socket the group's own tree does not read is not a control."** Every driveable socket is read: 27 of 27 on
  Looper's `Uma Shader`, 8 of 8 and 6 of 6 on Spork's two, so the rule excludes nothing. Reading that was its own trap:
  the tree carries **twelve `Group Input` nodes** (it was built by merging graphs), and an instrument that asks "the"
  group input answers for one of twelve and reports 26 sockets unread. The read set is the union over all of them.
* **Scoping a derived row to the role it came from.** `spork_shadow_softness` is derived from the body's group and the
  FACE variant offers it too; scoping it to `default` would stop the face following the slider. One key, one control,
  driven wherever the socket exists - which is why the collision is reported rather than resolved silently.
* **Reading `key_prefix` off the expanded manifest.** `expand` drops it once the rows' keys are complete, so a derived
  key has no namespace: `spork_base` came out as `base` and would have collided across shaders. The prefix is read from
  the file as its author wrote it (`ShaderManifest.key_prefix`).
* **A dump with `sort_keys=True`.** The probe wrote its interfaces sorted, so the gate measured an alphabetical fiction
  as if it were the interface's order. The dump is written in order now, and the gate asserts the derived panel keeps
  the file's row order, which is what caught it.

## Still open

The seven inner-target rows (five eye, two decal) are still authored by the manifests. Promoting them onto a per-role
group - `Eye Controls`, `Decal Controls` - is `Tools/promote_role_controls.py`, and `docs/archive/`'s manifest handoff
carries that step, the `groups` table that declares it, and the order of what follows.
