"""Take the rain (wet) and dirt wiring back out of the two shipped shader libraries.

    blender --background --factory-startup --python Tools/strip_shader_weather.py -- [--write] [<library.blend> ...]

Without `--write` it measures and prints; with it, each file is saved in place (Blender keeps its own `.blend1`).

**Run it with Blender 5.2**, the version the libraries are saved with - a `.blend` carries the version that wrote it,
and that stamp is the file's own floor. 4.2 cannot open a 5.x stamp at all, 4.5 opens one but *rewrites* `Uma Outlines`
on save (six conversion nodes where 5.2 has direct links), and saving from 5.3 raises the stamp above the add-on's
declared `blender_version_min`. `Tools/verify_shader_library.py` fails when a library is stamped above that floor.

Why a script and not `git revert`. The feature was *iterated*, not added: the rain wiring was built five times
(copies -> shared groups -> back to copies -> a per-material `Dry/Wet` group -> into the master material), so a
commit's lines no longer exist to un-apply. All 28 weather commits conflict against today's tree (27 measured
individually; reverting the range in order stops at its first step) and the `.blend` files are binary anyway. What
*is* separable is the finished shape, so this removes it by name:

* the wet images and their `Dry/Wet …` mixes plus the `Dry/Wet` value node;
* `Dirt Map` image nodes;
* the dirt block inside the shared groups - the separate-colour, the coverage maths, the amount maths and the
  MULTIPLY taps - and the three interface sockets `Dirt Map`, `Dirt`, `Dirt Tint`;
* frames and reroutes left dangling, and the two reroute chains the taps were spliced into.

A MIX in the delete set is spliced, not dropped: at rest the property driving it is 0, which makes it a pass-through
of one of its two inputs, so that input's source is wired straight to whatever consumed the mix. Which input is the
pass-through is read from the graph, not assumed - the source that is neither weather-named nor a group-input socket
(a group input carries the dirt tint). When that test is ambiguous the node is reported and the run exits FAIL: the
tool may say "I cannot tell", never guess, because guessing here silently re-wires a shader.

`EXTRA_COLLAPSE` is measured, not guessed. The taps were spliced in between reroutes, so the strip leaves short
reroute chains that carried nothing but the feature: 8 in `Uma Shader` (group) and two pairs in the `Uma Shader`
material. A chain is collapsed only when its whole boundary is a single source, which makes the rewire a
pass-through. A blanket collapse is wrong and was measured wrong - this library uses reroutes for layout everywhere
(92 nodes file-wide), including ones the pre-feature library already had.

Measured on the 2.35.42 libraries: 18 nodes out of `Umashaders-0.2.6.blend` and 35 out of `SporkShaders.blend`,
6 + 14 splices, no ambiguity. Afterwards the 0.2.6 group is link-for-link and socket-for-socket identical to its
pre-feature state (`7b0befe^`: 234 links, 27 inputs), and what still differs is unlinked layout debris that the
pre-feature library also had (27 such nodes then, 19 now). `Tools/verify_shader_library.py` is the check that keeps
it so.
"""
import os
import re
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
WRITE = "--write" in argv
GIVEN = [a for a in argv if not a.startswith("--")]

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIBRARIES = [os.path.join(HERE, "..", "..", "uma_addon_agemasen", "uma_addon", "addons", "uma_addon",
                                 "operators", "shaders", name)
                     for name in ("Umashaders-0.2.6.blend", "SporkShaders.blend")]
LIBRARIES = GIVEN or DEFAULT_LIBRARIES

#: What the feature is called in a graph.
WEATHER = re.compile(r"^(Wet .*Map|Dry/Wet.*|Dirt Map|Dirt .*|UMA Dirt.*)$", re.I)
#: The sockets the groups' interfaces grew for it.
WEATHER_SOCKETS = {"Dirt Map", "Dirt", "Dirt Tint"}
#: Reroute chains that only ever carried it. A chain that is not a single source is refused, not collapsed.
EXTRA_COLLAPSE = {
    "group:Uma Shader": [["Reroute.147", "Reroute.148", "Reroute.149", "Reroute.150",
                          "Reroute.151", "Reroute.152", "Reroute.153", "Reroute.154"]],
    "material:Uma Shader": [["Reroute.010", "Reroute.011"], ["Reroute.008", "Reroute.009"]],
}


def is_weather(name):
    return bool(WEATHER.match(name))


def in_note(node):
    """Inside a frame that carries a label, i.e. inside a message somebody wrote rather than layout."""
    frame = node.parent
    return frame is not None and frame.bl_idname == "NodeFrame" and bool(frame.label)


def out_by_id(node, ident):
    for socket in node.outputs:
        if socket.identifier == ident:
            return socket
    raise KeyError("%s has no output %s" % (node.name, ident))


def weather_sources(tree):
    """The named nodes, plus the reroute chains carrying a wet/dirt image or one of the sockets about to go."""
    marked = {n.name for n in tree.nodes if is_weather(n.name)}
    changed = True
    while changed:
        changed = False
        for link in tree.links:
            node, source = link.to_node, link.from_node
            if node.name in marked:
                continue
            from_weather_socket = (source.bl_idname == "NodeGroupInput"
                                   and link.from_socket.name in WEATHER_SOCKETS)
            carried_by_reroute = (node.bl_idname == "NodeReroute" and source.name in marked)
            if from_weather_socket or carried_by_reroute:
                marked.add(node.name)
                changed = True
    return marked


def strip_tree(tree, where, report):
    doomed = [n for n in tree.nodes if is_weather(n.name)]
    if not doomed:
        return
    marked = weather_sources(tree)

    splices = []
    for node in doomed:
        if node.bl_idname != "ShaderNodeMix":
            continue
        linked = [(l.from_node, l.from_socket) for l in tree.links if l.to_node == node]
        candidates = [c for c in linked
                      if c[0].name not in marked
                      and not (c[0].bl_idname == "NodeGroupInput" and c[1].name in WEATHER_SOCKETS)
                      and c[1].type in ("RGBA", "VECTOR")]
        if len(candidates) != 1:
            report["ambiguous"].append({"where": where, "mix": node.name,
                                        "candidates": ["%s.%s" % (c[0].name, c[1].name) for c in candidates]})
            continue
        source, socket = candidates[0]
        consumers = [l.to_socket for l in tree.links if l.from_node == node]
        splices.append((node.name, source.name, socket.identifier, socket.name, consumers))

    for mix_name, source_name, socket_id, socket_name, consumers in splices:
        mix = tree.nodes[mix_name]
        for target in consumers:
            for link in list(tree.links):
                if link.from_node == mix and link.to_socket == target:
                    tree.links.remove(link)
                    break
            new = tree.links.new(out_by_id(tree.nodes[source_name], socket_id), target)
            report["spliced"].append({"where": where, "mix": mix_name,
                                      "from": "%s.%s" % (source_name, socket_name),
                                      "to": "%s.%s" % (new.to_node.name, new.to_socket.name)})
        report["deleted"].append({"where": where, "node": mix_name, "type": mix.bl_idname})
        tree.nodes.remove(mix)

    for node in doomed:
        if node.name in tree.nodes:
            report["deleted"].append({"where": where, "node": node.name, "type": node.bl_idname})
            tree.nodes.remove(node)

    for item in list(tree.interface.items_tree):
        if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT":
            if item.name in WEATHER_SOCKETS:
                report["sockets"].append({"where": where, "socket": item.name})
                tree.interface.remove(item)

    changed = True
    while changed:
        changed = False
        for node in list(tree.nodes):
            if node.bl_idname == "NodeReroute":
                dangling = (not any(l.to_node == node for l in tree.links)
                            or not any(l.from_node == node for l in tree.links))
                if dangling and not in_note(node):
                    report["pruned"].append("%s/%s" % (where, node.name))
                    tree.nodes.remove(node)
                    changed = True
            elif node.bl_idname == "NodeFrame":
                # A frame's *label* is text a person wrote - the shaders carry messages that way, and one of them
                # ("If you see this, tell Spork …") was empty and was deleted by the first version of this tool.
                # Only an unlabelled, empty frame is layout debris.
                if not node.label and not any(child.parent == node for child in tree.nodes):
                    report["pruned"].append("%s/%s" % (where, node.name))
                    tree.nodes.remove(node)
                    changed = True


def collapse_named(where, tree, report):
    for chain in EXTRA_COLLAPSE.get(where, []):
        present = [name for name in chain if name in tree.nodes]
        if not present:
            continue
        component = set(present)
        ins = [l for l in tree.links if l.to_node.name in component and l.from_node.name not in component]
        outs = [l for l in tree.links if l.from_node.name in component and l.to_node.name not in component]
        if len(ins) != 1:
            report["ambiguous"].append({"where": where, "chain": chain,
                                        "why": "%d sources into the chain" % len(ins)})
            continue
        source = ins[0].from_socket
        for out in outs:
            tree.links.new(source, out.to_socket)
        for name in present:
            report["collapsed"].append("%s/%s" % (where, name))
            tree.nodes.remove(tree.nodes[name])


def weather_left():
    left = []
    for material in bpy.data.materials:
        if material.node_tree:
            left += ["material:%s/%s" % (material.name, n.name)
                     for n in material.node_tree.nodes if is_weather(n.name)]
    for group in bpy.data.node_groups:
        left += ["group:%s/%s" % (group.name, n.name) for n in group.nodes if is_weather(n.name)]
    return left


def run(path):
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    report = {"file": os.path.basename(path), "deleted": [], "spliced": [], "sockets": [],
              "pruned": [], "collapsed": [], "ambiguous": [], "left": []}
    for material in bpy.data.materials:
        if material.node_tree:
            strip_tree(material.node_tree, "material:%s" % material.name, report)
    for group in bpy.data.node_groups:
        strip_tree(group, "group:%s" % group.name, report)
    for material in bpy.data.materials:
        if material.node_tree:
            collapse_named("material:%s" % material.name, material.node_tree, report)
    for group in bpy.data.node_groups:
        collapse_named("group:%s" % group.name, group, report)
    report["left"] = weather_left()

    print("\n== %s" % path)
    print("   deleted %d nodes, %d splices, %d sockets, %d pruned, %d collapsed, %d ambiguous, %d left"
          % (len(report["deleted"]), len(report["spliced"]), len(report["sockets"]), len(report["pruned"]),
             len(report["collapsed"]), len(report["ambiguous"]), len(report["left"])))
    for entry in report["spliced"]:
        print("   splice  %-26s %-18s %s -> %s"
              % (entry["where"], entry["mix"], entry["from"], entry["to"]))
    for entry in report["ambiguous"]:
        print("   AMBIGUOUS %s" % entry)
    for entry in report["left"]:
        print("   LEFT    %s" % entry)
    if WRITE:
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
        print("   written")
    return report


reports = [run(path) for path in LIBRARIES]
bad = sum(len(r["ambiguous"]) + len(r["left"]) for r in reports)
print("\nRESULT: %s - %d node(s) removed, %d splice(s), %d ambiguous, %d weather node(s) left"
      % ("FAIL" if bad else "PASS", sum(len(r["deleted"]) for r in reports),
         sum(len(r["spliced"]) for r in reports),
         sum(len(r["ambiguous"]) for r in reports), sum(len(r["left"]) for r in reports)))
