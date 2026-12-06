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
is an error the loader reports; if your library must share a folder with another, name its file with `blend = "<file>"`.

## The shortest file that works

```toml
extends = "uma-shader.interface"          # the half every shader shares
name = "Blob"                             # what the chooser and the panel call it
uma_types = ["full-size"]                 # "full-size", "mini", or both
property_prefix = "blob_"                 # the start of every Custom Property this shader writes
shader_group = ["Blob Toon"]              # the node group a shaded material wears
role_materials = { default = "Blob Body" }# role -> the library's master material
model_map_nodes = ["mmd_base_tex", "Image Texture"]   # where a model's own map node is looked for
role_groups = {}                          # the shared eye/decal groups do not apply to a shader with neither role

[[bodyparts]]
id = "bdy"
name_contains = ["bdy", "body"]           # a bodypart is any material whose name contains one of these

[[bodyparts]]
id = "hair"
name_contains = ["hair"]

[[maps]]
node = "Diffuse Map"                      # an image node in the material this bodypart wears
source = true                             # fill it with the map the model's material carried
colorspace = "sRGB"
```

Copy [`manifest_template.toml`](manifest_template.toml) and edit it. Both this example and the template are loaded
through the real loader by `Tools/verify_manifest_guide.py`, so what is printed here works.

## What `extends` gives you

`extends = "uma-shader.interface"` folds in the half both shipped shaders state identically. Concretely:

| it brings | contents |
|---|---|
| `role_materials` | `brows = "Uma Brows"`, `decal = "Uma Decal"`, `outline = "Uma Outline Material"` - material names **your library has to contain** if you route a bodypart to those roles |
| `role_groups` | `eye = ["Cry system", "NodeGroup"]`, `decal = "Decal Shader"` |
| `maps` | one rule per image node for `brows`, `eye` (`Iris Map` plus `Highlight Map 0/1/2` looked up as `eyehi00/01/02`) and `decal` |
| `outline` | the `Uma Outline v2` shell: group, modifier, material, the attributes it reads, and the socket that takes the material |
| `collection`, `sun` | the library collection `Shading` appends, and the light-direction empty |
| `settings` | **none** - the shared half states no rows |

So the eye's maps are already bound, and a shader that adds nothing to them needs no eye rule at all. Add a rule only for
an image node the shared rules do not cover.

## Roles, bodyparts and groups

A **role** is a name for a look. It is not a material and not a bodypart: it is the thing that says "this kind of surface
wears this library material, and its controls are these node groups". Everything else points at it.

Three keys, three different questions:

* **`role_materials`** - role -> the master material in your library. `default` is required. **Roles are yours**: `eye`,
  `face`, `trim`, `tail`, any name, declared by appearing in this table. The shared half adds `brows`, `decal` and
  `outline` - a library without `Uma Brows` cannot serve the `brows` role and the run says so.
* **`bodyparts`** - which material *names* are which bodypart, and which role each wears. The list is tried in order and
  the **first** block with any `name_contains` substring in the material's name wins, so put specific families before
  general ones (`eye` before `bdy` if a name contains both). No `role` means `default`. A bodypart's **`id`** is the name
  the rest of the file uses for it - the `part` of its `maps` rules, the `bodypart` of a `bodypart_sockets` block, and
  the text the map search looks for - so name it like the export's own stem: `bdy`, `hair`, `tail`, `face`, `eye`.
* **`role_groups`** - role -> the node group or groups that role's material wears, in the order their controls should
  read. `shader_group` is the set of names any role may wear; `role_groups` is the per-role answer when that is not
  enough, and a role may wear **more than one** graph. The inherited table is
  `{eye = [Cry system, NodeGroup], decal = Decal Shader}`, and **a table you state replaces it**, so restate every role
  you need if you state one.

**A material that no `name_contains` names is not shaded at all**, and the run lists them: `N slot(s) matched no
'bodyparts' rule`. Check that list against your `bodyparts` first when a bodypart looks wrong.

```toml
role_materials = { default = "Nebula Body", eye = "Nebula Eye" }
shader_group = ["Nebula Toon"]                 # the body, hair, face and trim wear this one
role_groups = { eye = "Nebula Iris Glow" }     # the eyes wear a graph of their own - note `decal` is now dropped
```

## The panel is your group's interface

`Shading` copies your master materials onto the character's slots and drives their sockets. **The panel's rows are the
group's input sockets** - so a control is a socket, not a line in this file:

* **add a control**: add an input socket to the group. It appears in the panel, with its default.
* **its tooltip** is the socket's *Description*; **its section** is the interface *Panel* the socket sits in; **its
  slider range** is the socket's *Min* and *Max*.
* **its label and its Custom Property** are its name: a socket called `Rim Light Size` writes `blob_rim_light_size`. Name
  it the way you want the property named.
* **a colour control** needs a *Color* socket, or Blender draws four numbers instead of a picker.
* **a socket the material feeds is not a control** - an image going into it is data, so it is left out of the panel.
  With several groups on one role, a socket is data only if **every** group offering it is wired.

**A socket you set per bodypart is not a panel control.** One `bodypart_sockets` block naming a socket takes that socket
off the panel for every bodypart; the blocks themselves are per bodypart, so one that needs a different value gets its
own block. A socket you leave unnamed is driven with one value into every bodypart, which overwrites whatever the master
material had baked there.

```toml
# a bodypart's own value, set before the panel is touched
[[bodypart_sockets]]
bodypart = "trim"                         # a bodypart id from `bodyparts`
group = "Nebula Toon"
input = "Glow Line"                       # a socket on that group
value = 1

# the same from a map rule: switch a group socket on when this map is bound
[[maps]]
node = "Emi Map"
replace = ["diff", "emi"]
optional = true
colorspace = "Non-Color"
set_inputs = [{ group = "Nebula Toon", input = "Emission Toggle", value = 1 }]
```

## Map rules

One `[[maps]]` block per image node, and the block says which bodypart it is for. A rule with no `part` is the fallback
every bodypart without rules of its own takes:

| field | what it does |
|---|---|
| `part` | a bodypart id from `bodyparts`, or left out for the fallback. `decal` is the one reserved name: it is the recipe the decal materials take, and no bodypart needs to exist for it |
| `node` | the image node's **name** in that bodypart's material. A rule naming a node the material has not got does nothing at shading time and is reported by the gate - check the spelling |
| `source = true` | fill it with the map the model's own material carried. Both this and `replace` start from an image node of the **model's** material whose name is in `model_map_nodes`; with no such node there is nothing to derive from, and the run says the slot was left alone |
| `replace = ["find", "substitute"]` | **exactly two entries**: the model's map filename with `find` replaced by `substitute` - `["diff", "ctrl"]` turns `tex_bdy1000_00_diff.png` into `..._ctrl.png`. This is how a second map is found beside the first |
| `keywords = ["base"]` | when the substituted file is not there, search the folder for the bodypart id plus these keywords |
| `colorspace` | the colour space that node expects: `sRGB` for a map shown as colour, `Non-Color` for one read as data (control mask, base, normal). Those are the two the libraries use, and anything else is reported before a run starts |
| `optional = true` | a map the export may not have: no message when it is missing |
| `set_inputs` | group sockets to set when the map is bound, as above |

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
role = "decal"
target = { node = "UMA Decal Opacity", socket = "Value" }
key = "blob_decal_opacity"
name = "Decal opacity"
kind = "number"
default = 1.0
```

Rows sit under the section they belong to, in the order written. A row that names a socket may omit `kind` and `default`
- the socket supplies them; a row with a `target` must state both, and `role` says which copies it is about.

Rows **are** inherited: leaving `settings` out means "use the shared half's rows". `settings = false` declines them, and
cannot sit beside `[[settings.…]]` blocks.

## Keys

The table names every key an author writes. `id` and `blend` come from the folder; `collection`, `sun` and the outline
arrive with `extends`.

| key | needed | what it does | change it when |
|---|---|---|---|
| `extends` | yes | the shared half | never, unless you fork the shared half |
| `name` | yes | the label in the chooser and above the panel | naming the shader |
| `uma_types` | no, `["full-size"]` | which models it may shade: `["full-size"]`, `["mini"]`, or both | the shader reads only maps a mini export has |
| `property_prefix` | yes | every Custom Property is this plus the socket name | **renaming it renames every saved value** - only for a new shader |
| `shader_group` | no, `["Uma Shader"]` | the node group names a shaded material may wear | your group is called something else; with no name matching, settings are written and nothing is driven |
| `role_materials` | yes | role -> master material; `default` required | your materials are named differently, or a bodypart needs its own look |
| `role_groups` | no | role -> the group or groups that role wears, when `shader_group` is not enough | a role's material carries a graph of its own, like the eye |
| `bodyparts` | yes | material name substrings -> bodypart, and the role each wears | a bodypart of the model is not being shaded |
| `maps` | yes | one block per image node, each naming its bodypart (or none, for the fallback) | an image node is not fed |
| `bodypart_sockets` | no | a group socket set for one bodypart, and taken off the panel | a bodypart needs a switch or a value the panel must not own |
| `settings` | no | rows that rename a control or correct one of its fields; **inherited unless `false`** | a saved property name must survive, or a field is wrong |
| `model_map_nodes` | no | node names searched on the **model's** material to find its own maps | the model's material names its map node differently - if it has none of these, nothing can be derived |
| `shipped_textures` | no | images that ship with the add-on, bound by name: `{ blush = "shipped_textures/blush.png" }` | a material has a node for a texture no model carries |
| `outline` | no | `group`, `modifier`, `material`, `source_attribute`, `width_attribute`, `width`, `inputs` | your shader builds its own shell |
| `notes` | no | free text that stays in the file | - |

## Rules that bite

* **`shader_group` is not optional in effect.** With no name matching the group your materials wear, every setting is
  written as a property and driven into nothing: the sliders move and the material does not follow. The loader refuses
  that combination rather than letting it be silent.
* **The inherited `role_groups` names the `eye` and `decal` roles, and the shared half declares no eye role.** A shader
  with no eye role therefore has to write `role_groups = {}`, or the loader reports that `role_groups` names a role
  `role_materials` does not declare. `role_materials` is the other way round - a role you state is added to the inherited
  ones, and `null` removes one.
* **A bare key after a table belongs to that table.** `settings = false` written below `[role_materials]` lands *inside*
  it, and the loader says `role_materials.settings holds bool where a material name belongs`. Keep plain keys above the
  first `[table]`.
* **One key is one control.** The same socket in two roles' groups draws one row; the first role wins.
* **A stated row wins field by field**, and may force a socket the material feeds. It is a decision; the filters above
  are defaults.
* **A float socket with no Min/Max** gets the panel's defaults, 0 to 8 with soft 0 to 2, rather than an endless slider.

## Checking a shader

1. Put the directory in `operators/shaders/` and restart Blender.
2. Pick it in the Shading panel's **Shader** menu. What the file gets wrong is printed under that row in red: a missing
   `default` material, a bodypart naming a role that does not exist, a map rule with no `source` or a `replace` that is
   not two entries, a map rule filed under a role instead of a bodypart id, a colour space Blender does not know, a key
   this add-on does not read.
3. Select a character and press **Shading**, then **Hook up**, and move a slider: the material should follow. The
   outline shell is the **Outlines** button, not Shading.
4. A slider that does nothing means the socket is not on the group the manifest names - check `shader_group` and
   `role_groups`.
5. A bodypart that looks untouched means no `name_contains` claimed it. The run lists them in its notes - `N slot(s)
   matched no 'bodyparts' rule` - so compare that list against your `bodyparts` before looking anywhere else.

## Worked examples

`operators/shaders/example-1.0/manifest.toml` is the smallest shader there is: one map, no controls, offered for minis.
`umashader-0.2.6/manifest.toml` and `spork-1.0/manifest.toml` are the two full ones - per-role groups, a rule per image
node, and the rows that keep a saved property name.
