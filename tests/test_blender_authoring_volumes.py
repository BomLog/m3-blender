# -*- coding: utf-8 -*-
"""Authored hit-test and attachment volumes have real exportable geometry."""
import tempfile
import unittest
from pathlib import Path

import bpy

from blender_support import setup, import_model, DATA
from sc2_m3.blender import exporter
from sc2_m3.core import attachments, references
from sc2_m3.core.document import M3Document


class TestAuthoringVolumes(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_volumes_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'volumes.m3')
        bpy.ops.mesh.primitive_cube_add()
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(
            filepath=self.path, export_animation=False), {'FINISHED'})
        self.arm = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        self.bone = self.arm.data.bones[0].name

    def add(self, kind, shape=0, size=(1, 1, 1)):
        from sc2_m3.blender import volume_authoring
        return volume_authoring.add(bpy.context, self.arm, kind, self.bone,
                                    shape=shape, size=size)

    def write(self):
        exporter.export_m3(bpy.context, self.arm, self.path)
        return M3Document.load(self.path)

    def test_tight_and_fuzzy_shapes_sizes_and_repeat_export(self):
        self.add('tight', shape=0, size=(2, 3, 4))
        self.add('fuzzy', shape=1, size=(.75, 1, 1))
        self.add('fuzzy', shape=2, size=(.5, 2, 1))
        for _ in range(2):
            records = references.read_hittests(self.write())
            self.assertEqual(len(records), 3)
            self.assertEqual([record['shape'] for record in records],
                             ['CUBE', 'SPHERE', 'CAPSULE'])
            self.assertEqual([record['sizes'] for record in records],
                             [(2, 3, 4), (.75, 1, 1), (.5, 2, 1)])
            self.assertEqual([record['bone'] for record in records], [0, 0, 0])

    def test_target_and_shield_have_attachment_and_volume_records(self):
        self.add('target', shape=1, size=(2, 1, 1))
        self.add('shield', shape=0, size=(3, 4, 5))
        for _ in range(2):
            doc = self.write()
            points = attachments.read_attachments(doc)
            # Actual Marine/Zealot ATT_ names use Ref_; Vol_ is the authoring
            # helper prefix (Art Tools section 30), not the exported name.
            self.assertEqual(sorted(point['name'] for point in points),
                             ['Ref_Shield', 'Ref_Target'])
            point_bones = {point['name']: point['bone'] for point in points}
            self.assertEqual(len(set(point_bones.values())), 2,
                             'Each distinct volume needs an unambiguous attachment bone')
            volumes = references.read_attachment_volumes(doc)
            self.assertEqual(len(volumes), 2)
            self.assertEqual(sorted(record['shape'] for record in volumes), ['CUBE', 'SPHERE'])
            self.assertEqual({record['sizes'] for record in volumes}, {(2, 1, 1), (3, 4, 5)})
            expected = {'Ref_Target': ('SPHERE', (2, 1, 1)),
                        'Ref_Shield': ('CUBE', (3, 4, 5))}
            for name, bone_index in point_bones.items():
                linked = [record for record in volumes if record['bone'] == bone_index]
                self.assertEqual(len(linked), 1)
                self.assertEqual((linked[0]['shape'], linked[0]['sizes']), expected[name])
                self.assertEqual(linked[0]['bones'], (bone_index,) * 3)
                self.assertEqual(doc[doc.model.bones][bone_index].parent, 0)
            self.assertEqual(len(self.arm.data.bones), 1, 'Export helpers must not mutate the scene rig')

    def test_size_edits_and_deletions_update_volume_records(self):
        fuzzy = self.add('fuzzy', size=(1, 2, 3))
        target = self.add('target', shape=1, size=(1, 1, 1))
        self.write()
        fuzzy['sc2_m3_volume_size'] = (4, 5, 6)
        target['sc2_m3_volume_size'] = (2, 1, 1)
        for _ in range(2):
            doc = self.write()
            fuzzy_records = [record for record in references.read_hittests(doc)
                             if record['name'].startswith('HitTestFuzzy')]
            self.assertEqual([record['sizes'] for record in fuzzy_records], [(4, 5, 6)])
            self.assertEqual([record['sizes'] for record in references.read_attachment_volumes(doc)],
                             [(2, 1, 1)])
        bpy.data.objects.remove(fuzzy, do_unlink=True)
        bpy.data.objects.remove(target, do_unlink=True)
        doc = self.write()
        self.assertEqual(len(doc[doc.model.hittests]), 0)
        self.assertEqual(len(doc[doc.model.attachment_volumes]), 0)
        self.assertNotIn('Ref_Target', [item['name'] for item in attachments.read_attachments(doc)])

    def test_volume_location_and_rotation_roundtrip(self):
        fuzzy = self.add('fuzzy', size=(2, 3, 4))
        target = self.add('target', size=(1, 2, 3))
        for obj in (fuzzy, target):
            obj.location = (3, 4, 5)
            obj.rotation_euler = (.2, -.3, .4)
        bpy.context.view_layer.update()
        expected_hit = fuzzy.matrix_world.copy()
        expected_target = target.matrix_world.copy()
        self.write()
        self.write()
        setup()
        imported = import_model(self.path)
        bpy.context.view_layer.update()
        hit = next(obj for obj in imported.children
                   if 'sc2_m3_hittest' in obj and obj.name.startswith('HitTestFuzzy'))
        volume = next(obj for obj in imported.children if 'sc2_m3_volume' in obj)
        for obj, expected in ((hit, expected_hit), (volume, expected_target)):
            with self.subTest(object=obj.name):
                self.assertLess(max(abs(obj.matrix_world[i][j] - expected[i][j])
                                    for i in range(4) for j in range(4)), 1e-4)


class TestImportedVolumePreservation(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder = tempfile.TemporaryDirectory(prefix='sc2m3_imported_volumes_')
        self.addCleanup(self.folder.cleanup)
        self.path = str(Path(self.folder.name) / 'output.m3')

    def snapshot(self, doc):
        return {
            'hittests': references.read_hittests(doc),
            'volumes': references.read_attachment_volumes(doc),
            'addon0': list(doc[doc.model.attachment_volumes_addon0]),
            'addon1': list(doc[doc.model.attachment_volumes_addon1]),
        }

    def assert_same(self, actual, expected):
        if isinstance(expected, float):
            self.assertAlmostEqual(actual, expected, delta=1e-4)
        elif isinstance(expected, dict):
            self.assertEqual(set(actual), set(expected))
            for key in expected:
                with self.subTest(field=key):
                    self.assert_same(actual[key], expected[key])
        elif isinstance(expected, (tuple, list)):
            self.assertEqual(len(actual), len(expected))
            for value, wanted in zip(actual, expected):
                self.assert_same(value, wanted)
        else:
            self.assertEqual(actual, expected)

    def write(self, arm):
        exporter.export_m3(bpy.context, arm, self.path)
        return M3Document.load(self.path)

    def test_unedited_marine_and_zealot_preserve_all_volume_records(self):
        for name in ('Marine.m3', 'Zealot.m3'):
            with self.subTest(sample=name):
                setup()
                source = DATA / name
                before = self.snapshot(M3Document.load(source))
                arm = import_model(source)
                for _ in range(2):
                    self.assert_same(self.snapshot(self.write(arm)), before)

    def mesh_volume_fixture(self):
        """Exercise opaque fields and mesh payload absent from primitive samples."""
        doc = M3Document.load(DATA / 'Marine.m3')
        volume = doc[doc.model.attachment_volumes][0]
        volume.bone0, volume.bone1, volume.bone2 = 30, 29, 31
        doc[doc.model.attachment_volumes_addon0].content = [7]
        doc[doc.model.attachment_volumes_addon1].content = [9]
        fuzzy = doc[doc.model.hittests][0]
        for entry in (volume, fuzzy):
            entry.shape = 4
            entry.size0 = entry.size1 = entry.size2 = 1
            vertices = doc.section_for_reference(entry, 'vertices', version=0)
            for xyz in ((0, 0, 0), (2, 0, 0), (0, 3, 0), (0, 0, 4)):
                vertex = vertices.content_add()
                vertex.x, vertex.y, vertex.z = xyz
            doc.section_for_reference(entry, 'face_data', version=0).content = [
                0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3]
        path = Path(self.folder.name) / 'mesh-volumes.m3'
        path.write_bytes(doc.to_bytes())
        return path

    def test_imported_mesh_payload_bone_triplet_and_addons_are_preserved(self):
        source = self.mesh_volume_fixture()
        before = self.snapshot(M3Document.load(source))
        arm = import_model(source)
        for _ in range(2):
            self.assert_same(self.snapshot(self.write(arm)), before)

    def test_adding_new_volume_preserves_original_mesh_volume_and_addons(self):
        from sc2_m3.blender import volume_authoring
        source = self.mesh_volume_fixture()
        before = self.snapshot(M3Document.load(source))
        arm = import_model(source)
        volume_authoring.add(bpy.context, arm, 'shield', arm.data.bones[0].name,
                             shape=1, size=(2, 1, 1))
        for _ in range(2):
            after = self.snapshot(self.write(arm))
            self.assert_same(after['hittests'], before['hittests'])
            self.assertEqual(len(after['volumes']), len(before['volumes']) + 1)
            self.assert_same(after['volumes'][:len(before['volumes'])], before['volumes'])
            self.assertEqual(after['addon0'], before['addon0'] + [0])
            self.assertEqual(after['addon1'], before['addon1'] + [0])


if __name__ == '__main__':
    unittest.main()
