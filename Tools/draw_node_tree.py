"""Draw the JSON `Tools/dump_node_tree.py` writes: one picture per node tree, in their real positions.

    python Tools/draw_node_tree.py <node_tree.json> <out-prefix>

Needs matplotlib and nothing else - Blender's own python has no matplotlib here, which is why the reading and the
drawing are two scripts. Each tree becomes `<out-prefix>.<n>-<name>.png`; a tree whose nodes are a sub-group is
coloured differently so the structure of the mechanism reads at a glance.
"""
import json
import os
import re
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402  (backend first)
from matplotlib.patches import FancyBboxPatch        # noqa: E402

#: Geometry nodes colours by what a node does, so the shape of a group is visible before reading a label.
PALETTE = {
    "GeometryNodeGroup": "#cfe3ff",
    "NodeGroupInput": "#ffe9c7",
    "NodeGroupOutput": "#ffe9c7",
    "GeometryNodeInputNamedAttribute": "#d8f0d0",
    "GeometryNodeSetPosition": "#e6d6ff",
    "GeometryNodeDeleteGeometry": "#ffd6d6",
    "GeometryNodeSetMaterialIndex": "#ffd6d6",
    "GeometryNodeSetMaterial": "#ffd6d6",
    "GeometryNodeSwitch": "#fff3b8",
    "FunctionNodeBooleanMath": "#fff3b8",
    "FunctionNodeCompare": "#fff3b8",
}
ROW = 22.0
HEADER = 12.0


def draw(tree, path):
    nodes = tree["nodes"]
    if not nodes:
        return None
    left = min(node["location"][0] for node in nodes)
    right = max(node["location"][0] + node["size"][0] for node in nodes)
    top = max(node["location"][1] for node in nodes)
    bottom = min(node["location"][1] - node["size"][1] for node in nodes)
    span_x, span_y = max(right - left, 1.0), max(top - bottom, 1.0)
    figure, axes = plt.subplots(figsize=(max(min(span_x / 105.0, 34.0), 6.0), max(min(span_y / 105.0, 24.0), 4.0)))
    axes.set_xlim(left - 40, right + 40)
    axes.set_ylim(bottom - 40, top + 40)
    axes.axis("off")

    positions = {}
    for node in nodes:
        width, height = node["size"]
        x, y = node["location"]
        positions[node["name"]] = (x, y, width, height)
        axes.add_patch(FancyBboxPatch((x, y - height), width, height,
                                      boxstyle="round,pad=0,rounding_size=6", linewidth=1.0,
                                      edgecolor="#555555", facecolor=PALETTE.get(node["type"], "#f2f2f2")))
        label = node["name"] if len(node["name"]) <= 30 else node["name"][:29] + "\u2026"
        axes.text(x + 7, y - HEADER - 6, label, fontsize=7, va="top", ha="left")

    for link in tree["links"]:
        source = positions.get(link["from"])
        target = positions.get(link["to"])
        if source is None or target is None:
            continue
        source_row = next((node for node in nodes if node["name"] == link["from"]), None)
        target_row = next((node for node in nodes if node["name"] == link["to"]), None)
        row_out = source_row["inputs"].get("out:" + link["from_socket"], 1) if source_row else 1
        row_in = target_row["inputs"].get(link["to_socket"], 1) if target_row else 1
        x0, y0 = source[0] + source[2], source[1] - HEADER - ROW * row_out
        x1, y1 = target[0], target[1] - HEADER - ROW * row_in
        mid = (x0 + x1) / 2.0
        axes.plot([x0, mid, mid, x1], [y0, y0, y1, y1], color="#808080", linewidth=0.7)

    axes.set_title("%s   %d nodes, %d links" % (tree["name"], len(nodes), len(tree["links"])), fontsize=10)
    figure.savefig(path, dpi=110, bbox_inches="tight", facecolor="white")
    plt.close(figure)
    return path


def main(argv):
    if len(argv) < 2:
        raise SystemExit("usage: python Tools/draw_node_tree.py <node_tree.json> <out-prefix>")
    source, prefix = argv[0], argv[1]
    with open(source, encoding="utf-8") as handle:
        trees = json.load(handle)
    written = []
    for index, tree in enumerate(trees):
        slug = re.sub(r"[^a-z0-9]+", "-", tree["name"].lower()).strip("-")
        path = "%s.%d-%s.png" % (prefix, index, slug)
        if draw(tree, path):
            written.append(path)
            print("[draw]", path)
    print("[draw] %d picture(s)" % len(written))
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
