"""Probe: can `Set Material Index` take its index from a face attribute, and does that survive a Join Geometry?

    blender --background --factory-startup --python Tools/probe_shell_slot_field.py

Answers, in order:
  * is `Material Index` a *field* socket on `GeometryNodeSetMaterialIndex` in this build?
  * can an `Attribute` node (INT, FACE) feed it, and does the evaluated mesh come back with per-face indices?
  * does the attribute survive `Flip Faces` + `Join Geometry` (the shape of the shipped outline group)?
"""
import sys

import bpy

report = []


def say(line):
    print(line)
    report.append(line)


bpy.ops.wm.read_factory_settings(use_empty=True)

# 1. the socket
group = bpy.data.node_groups.new("probe", 'GeometryNodeTree')
group.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
group.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
nodes, links = group.nodes, group.links
into = nodes.new("NodeGroupInput")
out = nodes.new("NodeGroupOutput")
setter = nodes.new("GeometryNodeSetMaterialIndex")
field = setter.inputs["Material Index"]
say("SET_MATERIAL_INDEX Material Index: type=%s is_field=%s enabled=%s"
    % (field.bl_idname, getattr(field, "is_inactive", "?"), field.enabled))

# 2. an attribute on it
attribute = nodes.new("GeometryNodeInputNamedAttribute")
attribute.data_type = 'INT'
attribute.inputs["Name"].default_value = "uma_shell_slot"
links.new(attribute.outputs["Attribute"], field)
links.new(into.outputs[0], setter.inputs["Geometry"])
links.new(setter.outputs[0], out.inputs[0])
say("LINK attribute -> Material Index: %d link(s) on the socket"
    % len(setter.inputs["Material Index"].links))

# 3. evaluate: a cube with three materials and a per-face index attribute
mesh = bpy.data.meshes.new("cube")
import bmesh
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=2.0)
bm.to_mesh(mesh)
bm.free()
for name in ("mat0", "mat1", "mat2"):
    mesh.materials.append(bpy.data.materials.new(name))
obj = bpy.data.objects.new("probe cube", mesh)
bpy.context.scene.collection.objects.link(obj)
values = [(polygon.index % 3) for polygon in mesh.polygons]
attr = mesh.attributes.new("uma_shell_slot", 'INT', 'FACE')
attr.data.foreach_set("value", values)
modifier = obj.modifiers.new("probe", 'NODES')
modifier.node_group = group
evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
result = evaluated.to_mesh()
got = [polygon.material_index for polygon in result.polygons]
say("EVALUATED indices %s (asked %s) -> %s" % (got, values, "OK" if got == values else "WRONG"))
evaluated.to_mesh_clear()

# 4. through Flip Faces and a Join, like the shipped group
group2 = bpy.data.node_groups.new("probe2", 'GeometryNodeTree')
group2.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
group2.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
n2, l2 = group2.nodes, group2.links
i2 = n2.new("NodeGroupInput")
o2 = n2.new("NodeGroupOutput")
flip = n2.new("GeometryNodeFlipFaces")
join = n2.new("GeometryNodeJoinGeometry")
set2 = n2.new("GeometryNodeSetMaterialIndex")
attr2 = n2.new("GeometryNodeInputNamedAttribute")
attr2.data_type = 'INT'
attr2.inputs["Name"].default_value = "uma_shell_slot"
l2.new(i2.outputs[0], flip.inputs[0])
l2.new(attr2.outputs["Attribute"], set2.inputs["Material Index"])
l2.new(flip.outputs[0], set2.inputs["Geometry"])
l2.new(set2.outputs[0], join.inputs[0])
l2.new(i2.outputs[0], join.inputs[0])
l2.new(join.outputs[0], o2.inputs[0])
modifier.node_group = group2
evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
result = evaluated.to_mesh()
copies = [polygon.material_index for polygon in result.polygons]
say("FLIP+JOIN indices %s over %d face(s) (asked %s twice) -> %s"
    % (copies, len(copies), values,
       "OK" if copies == values + values or copies == values * 2 else "UNEXPECTED"))
evaluated.to_mesh_clear()

ok = (len(setter.inputs["Material Index"].links) == 1 and got == values)
sys.exit(0 if ok else 1)
