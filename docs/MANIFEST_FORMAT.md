# Writing a shader manifest

A shader is a node group in a `.blend`, plus a `manifest.toml` that says how `Shading` should use it. This page is the
whole contract. If you have built a shader group in Blender and want the add-on to apply it, this is everything you need.

## A shader is a directory

```
operators/shaders/
  blob-1.0/            the directory name is the shader's id
    manifest.toml
    BlobShaders.blend  the only .blend inside it - the shader's library
```

The id and the library are read from the folder, so neither is written in the file. A shader becomes selectable as soon
as its directory holds both; nothing in the add-on names it.

## The shortest file that works

```toml
extends = "uma-shader.interface"          # roles, texture recipes and the outline every shader shares
name = "Blob"                             # what the chooser and the panel call it
supports = ["big"]                        # "big", "mini", or both
key_prefix = "blob_"                      # the start of every ID property this shader writes
group_hints = ["Blob Toon"]               # the node group a shaded material wears
materials = { default = "Blob Body" }     # role -> the library's master material
source_image_nodes = ["mmd_base_tex", "Image Texture"]     # where the model's own maps are found
groups = {}                               # the shared eye/decal groups do not apply to a shader with neither role

[[parts]]
id = "bdy"
match = ["bdy", "body"]                   # a part is any material whose name contains one of these

[[parts]]
id = "hair"
match = ["hair"]                          # `material = "eye"` on a part takes a role declared in `materials`

[[textures.default]]
node = "Diffuse Map"                      # an image node in the default role's material
source = true                             # fill it with the model's own diffuse map
colorspace = "sRGB"
```

Copy [`manifest_template.toml`](manifest_template.toml) and edit it rather than typing from this page.

## Roles, and the groups they wear

A **role** is a kind of material: `default` is the body's, and a shader may add others for parts whose graph is
different. Three keys describe them, and each answers a different question:

* `materials` — role -> the master material in your library (`default` is required).
* `parts` — which material *names* are which part, and a part's `material` names the role that part wears. No `material`
  on a part means `default`, so `mtl_skirt…` and `mtl_bdy…` can share one role and differ only by a `part_inputs` value.
* `groups` — role -> the node group that role's material wears, **when it is not the one `group_hints` names**. The eye
  is the usual case: its graph is its own, so it wears its own group.

```toml
materials = { default = "Blob Body", eye = "Blob Eyes" }
groups = { eye = "Blob Eye Glow" }
group_hints = ["Blob Toon"]        # the default role's group
```

A role declared in `groups` must also be declared in `materials`, and the group's sockets are the controls that role adds
to the panel. A role whose material wears the shared default group needs no entry in `groups`.

## Keys

The table below names every key an author writes. `id`, `blend` and `collection` are not among them: the first two come
from the folder (`<dir>/` and the single `.blend` inside it) and the rest arrive with `extends`.

| key | needed | what it does | change it when |
|---|---|---|---|
| `extends` | yes | the shared half: roles, the eye and decal groups, the outline | never, unless you fork the shared half |
| `name` | yes | the label in the chooser and above the panel | naming the shader |
| `supports` | yes | which models it may shade: `["big"]`, `["mini"]`, `["big", "mini"]` | the shader reads only maps a mini export has, so it can be offered for minis |
| `key_prefix` | yes | every ID property is `<key_prefix><socket name>` | **renaming it renames every saved value** - only for a new shader |
| `group_hints` | yes | the node *group names* a shaded material wears | your group is called something else; without it settings are written and nothing is driven |
| `materials` | yes | role -> master material in your library; `default` is required | your library's materials are named differently, or a part needs a material of its own |
| `groups` | no | role -> the node group that role's material wears, when it is not the shared one | a role's material carries a graph of its own, like the eye |
| `parts` | yes | which material names are which part; the first match wins | a model's parts are being taken for the body |
| `textures` | yes | the image nodes to fill, one recipe block per role | an image node in your materials is not fed |
| `part_inputs` | no | a group input set for one part before the panel is touched | a part needs a switch the panel should not own |
| `settings` | no | rows that rename a control or correct one of its fields | see *Rows you write* |
| `source_image_nodes` | no | node names searched for the model's own maps | your export names its map nodes differently |
| `shipped_textures` | no | images that ship with the add-on, bound by name | your material has a node for a texture the model does not carry |
| `outline` | no | the group, modifier and material of an outline shell | your shader draws its own shell instead of using the shared one |
| `notes` | no | free text that ships with the file | - |

## The panel is your group's interface

`Shading` copies your master materials onto the character's slots and drives their sockets. **The panel's rows are the
group's input sockets** - so a control is a socket, not a line in this file:

* **add a control**: add an input socket to the group. It appears in the panel, under its own section, with its default.
* **its tooltip** is the socket's *Description* field.
* **its section** is the *Panel* its socket sits in (interface panels, in Blender's Group Sockets editor).
* **its slider range** is the socket's *Min* and *Max*.
* **its label and its ID property** are its name: a socket called `Rim Light Size` writes
  `blob_rim_light_size`. Name it the way you want the property named.
* **a colour control** needs a *Color* socket, or Blender draws four numbers instead of a colour picker.
* **a socket the material feeds is not a control** - an image going into it is data, so it is left out of the panel.
* **a socket you set per part is not a control either**: name it in `part_inputs` (or in a texture rule's `set_inputs`)
  and the panel leaves it alone, because one value on the character would drive every part to it.

A control whose socket sits in no panel lands in one section named after the shader.

## Rows you write

Only to contradict what the interface already says. Three shapes, each one line of data per field:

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

Rows are grouped by the section they sit under, in the order you write them. A row that names a socket may omit `kind`
and `default` - the socket supplies them; a row with a `target` must state both. Say the section name where the control
belongs.

## Rules that bite

* **`group_hints` is not optional.** Without it, every setting is written as a property and driven into nothing: the
  sliders move and the material does not follow. The loader refuses that combination rather than letting it be silent.
* **The inherited `groups` names the `eye` role, and the shared half does not declare one.** A shader with no eye role
  therefore writes `groups = {}`, or the loader reports that `groups` names a role `materials` does not declare. A table
  you state **replaces** the inherited one; `materials` is the other way round - a role you state is added, and `null`
  removes one.
* **A bare key after a table belongs to that table.** `settings = false` written below `[materials]` lands *inside* it,
  and the loader says `materials.settings holds bool where a material name belongs`. Keep plain keys at the top of the
  file, above the first `[table]`.
* **`settings = false` declines the inherited rows; omitting the key inherits them.** Use `false` - not an empty table -
  when the shared rows do not apply to your shader.
* **One key is one control.** The same socket in two roles' groups draws one row; the first role wins.
* **A stated row wins field by field**, and may force a socket the material feeds. It is a decision; the rules above are
  defaults.
* **A float socket with no Min/Max** gets the panel's own defaults (0 to 8, soft 0 to 2) rather than an endless slider.

## Checking a shader

1. Put the directory in `operators/shaders/` and restart Blender.
2. Pick it in the Shading panel's **Shader** menu. Anything the file gets wrong is printed under that row, in red - a
   missing `default` material, a part naming a role that does not exist, a key this add-on does not read.
3. Select a character and press **Shading**. Then **Hook up**, and move a slider: the material should follow.
4. A row that does nothing means the socket is not on the group the manifest names - check `group_hints`.

## A worked example

`operators/shaders/example-1.0/manifest.toml` is the smallest shader there is: one map, no controls, offered for minis.
`umashader-0.2.6/manifest.toml` and `spork-1.0/manifest.toml` are the two full ones, with the shared half, per-role
groups and a texture recipe per node.
