# Writing a shader manifest

A shader is a node group in a `.blend`, plus a `manifest.toml` that says how `Shading` should use it. This page is the
whole contract. If you have built a shader group in Blender and want the add-on to apply it, this is everything you need.

## A shader is a directory

```
operators/shaders/
  blob-1.0/            the directory name is the shader's id
    manifest.toml
    BlobShaders.blend  the shader's library: exactly one .blend here
```

The id and the library are read from the folder, so neither is written in the file. Two `.blend` files in the directory
is an error the loader reports; if your library must share a folder, name its file with `blend = "<file name>"`.

## The shortest file that works

```toml
extends = "uma-shader.interface"          # the half every shader shares: roles, recipes, the outline
name = "Blob"                             # what the chooser and the panel call it
supports = ["big"]                        # "big", "mini", or both
key_prefix = "blob_"                      # the start of every ID property this shader writes
group_hints = ["Blob Toon"]               # the node group a shaded material wears
materials = { default = "Blob Body" }     # role -> the library's master material
source_image_nodes = ["mmd_base_tex", "Image Texture"]   # where a model's own map nodes are found
groups = {}                               # the shared eye/decal groups do not apply to a shader with neither role

[[parts]]
id = "bdy"
match = ["bdy", "body"]                   # a part is any material whose name contains one of these

[[parts]]
id = "hair"
match = ["hair"]

[[textures.default]]
node = "Diffuse Map"                      # an image node in the default role's material
source = true                             # fill it with the map the model's material already had
colorspace = "sRGB"
```

Copy [`manifest_template.toml`](manifest_template.toml) and edit it. Both this example and the template are loaded
through the real loader by `Tools/verify_manifest_guide.py`, so what is printed here works.

## Roles, parts and groups

Three keys, three different questions:

* **`materials`** — role -> the master material in your library. `default` is required. **Roles are yours**: `eye`,
  `face`, `skirt`, `tail` and any other name you like, declared by appearing in this table. The shared half adds
  `brows`, `decal` and `outline` for you.
* **`parts`** — which material *names* are which part, and which role each part wears. The `parts` list is tried in
  order and the **first** rule with any `match` substring in the material's name wins, so put the specific families
  before the general ones (`eye` before `bdy` if a name contains both). A part's `id` is yours to name. No `material`
  on a part means `default`.
* **`groups`** — role -> the node group that role's material wears, **when it is not one of the `group_hints` names**.
  This is the override; `group_hints` is the set every role falls back on.

**A material that no `match` names is not shaded at all.** It is left as the model shipped it, with no message. If a part
of the model looks wrong, the missing `match` is the first thing to check.

```toml
materials = { default = "Blob Body", eye = "Blob Eyes" }
group_hints = ["Blob Toon", "Blob Eye Glow"]   # body, hair, face and skirt wear the first; the eyes the second
# or, to be explicit about the eye instead of listing its group above:
# groups = { eye = "Blob Eye Glow" }
```

The eye's group is the usual reason to need `groups`: a role whose material wears a graph of its own. A role named in
`groups` must also be declared in `materials`.

## The panel is your group's interface

`Shading` copies your master materials onto the character's slots and drives their sockets. **The panel's rows are the
group's input sockets** - so a control is a socket, not a line in this file:

* **add a control**: add an input socket to the group. It appears in the panel, with its default.
* **its tooltip** is the socket's *Description* field; **its section** is the interface *Panel* the socket sits in;
  **its slider range** is the socket's *Min* and *Max*.
* **its label and its ID property** are its name: a socket called `Rim Light Size` writes `blob_rim_light_size`. Name it
  the way you want the property named.
* **a colour control** needs a *Color* socket, or Blender draws four numbers instead of a picker.
* **a socket the material feeds is not a control** - an image going into it is data, so it is left out of the panel.

**A socket set per part is not a control either.** Name it in `part_inputs` (or a texture rule's `set_inputs`) and the
panel leaves it alone; leave it unnamed and the panel drives **one value into every part** - so a per-part value baked
into a master material is overwritten unless the manifest claims that socket.

```toml
# one part's own value, set before the panel is touched; `part` is a part id above
[[part_inputs]]
part = "face"
group = "Blob Toon"
input = "Toggle If Face"                  # a socket on that group
value = 1

# the same, from a texture rule: switch a group socket on when this map is bound
[[textures.default]]
node = "Emi Map"
replace = ["diff", "emi"]
colorspace = "Non-Color"
set_inputs = [{ group = "Blob Toon", input = "Emission Toggle", value = 1 }]
```

## Texture rules

One `[[textures.<role>]]` block per image node, in the role's material:

| field | what it does |
|---|---|
| `node` | the image node's **name** in that material. A recipe naming a node the material has not got does nothing at shading time and is reported by the gate - check the spelling |
| `source = true` | fill it with the map the model's own material carried |
| `replace = ["find", "substitute"]` | **exactly two entries**: the model's map filename with `find` replaced by `substitute` - `["diff", "ctrl"]` turns `tex_bdy1000_00_diff.png` into `..._ctrl.png` |
| `keywords = ["base"]` | when the substituted file does not exist, search the folder for the part id plus these keywords |
| `colorspace` | Blender's own colour space for the map: `sRGB` for colour, `Non-Color` for data (control, normal, mask) |
| `optional = true` | a map the export may not have: no message when it is missing |
| `set_inputs` | group sockets to set when the map is bound, as shown above |

`source` and `replace` are alternatives; a rule needs one of them. A map that is expected and not found is printed.

## Rows you write

Only to contradict what the interface already says. Three shapes:

```toml
# 1. keep a property name a saved file already uses, when the socket's name would change it
[[settings."Eye highlights"]]
input = "Eye Cry"
key = "uma_shader_eye_cry"

# 2. correct one field - here the label and the reset value; everything else still comes from the socket
[[settings."Rimlight"]]
input = "Rim Light Size"
name = "Rim width"
default = 0.1

# 3. a control that lives inside a material rather than on the group, which no interface can describe
[[settings."Decals"]]
material = "decal"
target = { node = "UMA Decal Opacity", socket = "Value" }
key = "blob_decal_opacity"
name = "Decal opacity"
kind = "number"
default = 1.0
```

Rows sit under the section they belong to, in the order written. A row that names a socket may omit `kind` and `default`
- the socket supplies them; a row with a `target` must state both.

**The shared half states no rows**, so `settings = false` is only for saying "this shader has none": it cannot sit beside
`[[settings.…]]` blocks.

## Keys

The table names every key an author writes. `id` and `blend` come from the folder; `collection`, `sun` and the outline
arrive with `extends`.

| key | needed | what it does | change it when |
|---|---|---|---|
| `extends` | yes | the shared half: roles, recipes, outline | never, unless you fork the shared half |
| `name` | yes | the label in the chooser and above the panel | naming the shader |
| `supports` | yes | which models it may shade: `["big"]`, `["mini"]`, or both | the shader reads only maps a mini export has |
| `key_prefix` | yes | every ID property is this plus the socket name | **renaming it renames every saved value** - only for a new shader |
| `group_hints` | yes | the group names a shaded material may wear | your group is called something else; without it settings are written and nothing is driven |
| `materials` | yes | role -> master material; `default` required | your materials are named differently, or a part needs its own |
| `groups` | no | role -> the node group that role wears, overriding `group_hints` | a role's material carries a graph of its own, like the eye |
| `parts` | yes | material name substrings -> part, and the role each wears | a part of the model is not being shaded |
| `textures` | yes | one recipe block per role, one row per image node | an image node is not fed |
| `part_inputs` | no | a group socket set for one part | a part needs a switch the panel must not own |
| `settings` | no | rows that rename a control or correct one of its fields | a saved property name must survive, or a field is wrong |
| `source_image_nodes` | no | node names searched on the **model's** material to find its own maps | your export names its map nodes differently |
| `shipped_textures` | no | images that ship with the add-on, bound by name: `{ blush = "shipped_textures/blush.png" }` | a material has a node for a texture no model carries |
| `outline` | no | `group`, `modifier`, `material`, `source_attribute`, `width_attribute`, `width`, and `inputs` - the socket names the outline group takes | your shader builds its own shell |
| `notes` | no | free text that stays in the file | - |

## Rules that bite

* **`group_hints` is not optional.** Without it every setting is written as a property and driven into nothing: the
  sliders move and the material does not follow. The loader refuses that combination rather than letting it be silent.
* **The inherited `groups` names the `eye` role, and the shared half declares no eye role.** A shader with no eye role
  writes `groups = {}`, or the loader reports that `groups` names a role `materials` does not declare. A table you
  state **replaces** the inherited one; `materials` is the other way round - a role you state is added, and `null`
  removes one.
* **A bare key after a table belongs to that table.** `settings = false` written below `[materials]` lands *inside* it,
  and the loader says `materials.settings holds bool where a material name belongs`. Keep plain keys above the first
  `[table]`.
* **One key is one control.** The same socket in two roles' groups draws one row; the first role wins.
* **A stated row wins field by field**, and may force a socket the material feeds. It is a decision; the filters above
  are defaults.
* **A float socket with no Min/Max** gets the panel's defaults, 0 to 8 with soft 0 to 2, rather than an endless slider.

## Checking a shader

1. Put the directory in `operators/shaders/` and restart Blender.
2. Pick it in the Shading panel's **Shader** menu. What the file gets wrong is printed under that row in red: a missing
   `default` material, a part naming a role that does not exist, a texture rule with no `source` or a `replace` that is
   not two entries, a key this add-on does not read.
3. Select a character and press **Shading**, then **Hook up**, and move a slider: the material should follow.
4. A slider that does nothing means the socket is not on the group the manifest names - check `group_hints` and `groups`.
5. A part that looks untouched means no `match` claimed it - see *Roles, parts and groups*.

## Worked examples

`operators/shaders/example-1.0/manifest.toml` is the smallest shader there is: one map, no controls, offered for minis.
`umashader-0.2.6/manifest.toml` and `spork-1.0/manifest.toml` are the two full ones - per-role groups, a recipe per
image node, and the rows that keep a saved property name.
