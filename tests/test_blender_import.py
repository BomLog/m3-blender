# -*- coding: utf-8 -*-
"""Importing an M3 must produce the skeleton and geometry the file describes."""

import unittest

import bpy

from blender_support import import_model, positions, region_objects, sample, setup

EXPECTED = {
    'Marine.m3': dict(bones=38, regions=2, vertices=[1552, 126], uvs=2),
    'Zealot.m3': dict(bones=43, regions=2, vertices=[2619, 28], uvs=2),
}


class TestBlenderImport(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self, name):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path)

    def test_skeleton_and_meshes(self):
        for name, expected in EXPECTED.items():
            with self.subTest(model=name):
                setup()
                armature = self._import(name)
                self.assertEqual(len(armature.data.bones), expected['bones'])

                objects = region_objects(armature)
                self.assertEqual(len(objects), expected['regions'])
                self.assertEqual([len(obj.data.vertices) for obj in objects],
                                 expected['vertices'])
                for obj in objects:
                    self.assertIsNotNone(obj.find_armature())
                    self.assertEqual(len(obj.data.uv_layers), expected['uvs'])
                    self.assertGreater(len(obj.vertex_groups), 0)

    def test_tangents_and_handedness_are_imported(self):
        """M3 tangents land in attributes, matching the bytes in the file."""
        from sc2_m3.core import vertexfmt
        from sc2_m3.core.document import M3Document

        armature = self._import('Marine.m3')
        mesh = region_objects(armature)[0].data

        tangent = mesh.attributes.get('sc2_m3_tangent')
        sign = mesh.attributes.get('sc2_m3_bitangent_sign')
        self.assertIsNotNone(tangent, 'tangent attribute missing')
        self.assertIsNotNone(sign, 'bitangent sign attribute missing')
        self.assertEqual(len(tangent.data), len(mesh.loops))
        self.assertEqual(len(sign.data), len(mesh.loops))

        doc = M3Document.load(str(sample('Marine.m3')))
        desc = vertexfmt.vertex_description(doc.model.vertex_flags)
        raw = doc[doc.model.vertices].raw_bytes
        vertices = desc.instances(buffer=bytes(raw), count=len(raw) // desc.size)

        for corner in (0, 5, 17):
            vertex = vertices[mesh.loops[corner].vertex_index]
            expected = (vertex.tan.x / 127.5 - 1.0, vertex.tan.y / 127.5 - 1.0,
                        vertex.tan.z / 127.5 - 1.0)
            actual = tuple(tangent.data[corner].vector)
            for a, b in zip(actual, expected):
                self.assertAlmostEqual(a, b, places=4)

            expected_sign = 1.0 if vertex.sign >= 128 else -1.0
            self.assertAlmostEqual(sign.data[corner].value, expected_sign)

    def test_vertex_data_summary_for_the_panel(self):
        from sc2_m3 import ui

        armature = self._import('Marine.m3')
        summary = ui.vertex_data_summary(armature)
        self.assertIsNotNone(summary)
        self.assertEqual(summary['uv_layers'], ['uv0', 'uv1'])
        self.assertTrue(summary['custom_normals'])
        self.assertTrue(summary['tangents'])
        self.assertTrue(summary['bitangent_sign'])
        self.assertEqual(summary['colors'], [])

    def test_bind_pose_is_rest_pose(self):
        """With animation cleared the deform is identity: the mesh shows the file."""
        import mathutils

        armature = self._import('Marine.m3')
        if armature.animation_data:
            armature.animation_data_clear()
        for pose_bone in armature.pose.bones:
            pose_bone.matrix_basis = mathutils.Matrix()
        bpy.context.view_layer.update()

        depsgraph = bpy.context.evaluated_depsgraph_get()

        for obj in region_objects(armature):
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            try:
                self.assertEqual(len(mesh.vertices), len(obj.data.vertices))
                worst = max((evaluated.matrix_world @ mesh.vertices[index].co
                             - obj.matrix_world @ obj.data.vertices[index].co).length
                            for index in range(len(mesh.vertices)))
                self.assertLess(worst, 1e-4, f'{obj.name} moved at rest pose')
            finally:
                evaluated.to_mesh_clear()

    def test_archive_holds_original_bytes(self):
        from sc2_m3.blender import archive

        armature = self._import('Marine.m3')
        data = archive.load(armature)
        self.assertIsNotNone(data)
        self.assertEqual(data[:4], b'43DM')
        self.assertEqual(len(data), sample('Marine.m3').stat().st_size)

    def test_survives_blend_reload(self):
        from sc2_m3.blender import archive

        armature = self._import('Marine.m3')
        expected = archive.load(armature)
        path = bpy.app.tempdir + '/sc2_m3_archive_test.blend'
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)

        armatures = [obj for obj in bpy.data.objects if obj.type == 'ARMATURE']
        self.assertEqual(len(armatures), 1)
        self.assertEqual(archive.load(armatures[0]), expected)


if __name__ == '__main__':
    unittest.main()
