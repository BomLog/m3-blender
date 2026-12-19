# -*- coding: utf-8 -*-
"""UV editing: moving a UV in Blender survives the export."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

#: M3 stores UVs as int16 scaled by the region's uv_multiply (16), so about 1e-4
QUANTISATION = 0.001


def uv_at(mesh_obj, position, tolerance=1e-4):
    mesh = mesh_obj.data
    layer = mesh.uv_layers[0]
    found = []
    for loop in mesh.loops:
        vertex = mesh.vertices[loop.vertex_index]
        if (vertex.co - position).length <= tolerance:
            found.append(tuple(layer.data[loop.index].uv))
    return found


class TestUVEdit(unittest.TestCase):

    def setUp(self):
        setup()

    def test_uv_edit_round_trips(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        mesh_obj = next(obj for obj in bpy.data.objects
                        if obj.type == 'MESH'
                        and any(modifier.type == 'ARMATURE'
                                for modifier in obj.modifiers))
        self.assertGreaterEqual(len(mesh_obj.data.uv_layers), 1,
                                '导入应当带 UV 层')

        position = mesh_obj.data.vertices[0].co.copy()
        layer = mesh_obj.data.uv_layers[0]
        changed = 0
        for loop in mesh_obj.data.loops:
            vertex = mesh_obj.data.vertices[loop.vertex_index]
            if (vertex.co - position).length <= 1e-4:
                layer.data[loop.index].uv[0] += 0.1
                changed += 1
        self.assertGreater(changed, 0, '至少要有一个循环用到这个顶点')
        edited = uv_at(mesh_obj, position)[0]

        folder = tempfile.mkdtemp(prefix='sc2m3_uv_')
        out = os.path.join(folder, 'uv.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        import_model(out)
        mesh_obj = next(obj for obj in bpy.data.objects
                        if obj.type == 'MESH'
                        and any(modifier.type == 'ARMATURE'
                                for modifier in obj.modifiers))
        after = uv_at(mesh_obj, position)
        self.assertTrue(after, '重新导入后应当还能找到同一个顶点')
        match = min(after, key=lambda uv: abs(uv[0] - edited[0]))
        self.assertAlmostEqual(match[0], edited[0], delta=QUANTISATION)
        self.assertAlmostEqual(match[1], edited[1], delta=QUANTISATION)

    def test_every_uv_layer_is_imported(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        import_model(path)
        mesh_obj = next(obj for obj in bpy.data.objects
                        if obj.type == 'MESH'
                        and any(modifier.type == 'ARMATURE'
                                for modifier in obj.modifiers))
        names = [layer.name for layer in mesh_obj.data.uv_layers]
        self.assertIn('uv0', names)
        self.assertTrue(all(name.startswith('uv') for name in names),
                        f'UV 层应当按 uv0/uv1 命名，实际 {names}')


if __name__ == '__main__':
    unittest.main()
