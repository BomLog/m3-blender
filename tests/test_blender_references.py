# -*- coding: utf-8 -*-
"""Hit test volumes, attachment volumes, lights and cameras in Blender."""

import unittest

import bpy
from mathutils import Matrix

from blender_support import import_model, model_meshes, sample, setup

from sc2_m3.blender import convert, importer, references
from sc2_m3.core import references as core_references
from sc2_m3.core.document import M3Document


def matrix_from_floats(values):
    return Matrix((
        (values[0], values[4], values[8], values[12]),
        (values[1], values[5], values[9], values[13]),
        (values[2], values[6], values[10], values[14]),
        (values[3], values[7], values[11], values[15]),
    ))


class TestBlenderSceneObjects(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self, name='Marine.m3'):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path), path

    def test_objects_are_created(self):
        armature, _path = self._import()
        self.assertEqual(len(references.objects_of(armature, 'hittests')), 4)
        self.assertEqual(len(references.objects_of(armature, 'volumes')), 1)
        self.assertEqual(len(references.objects_of(armature, 'lights')), 1)
        self.assertEqual(len(references.objects_of(armature, 'cameras')), 0)

        for obj in references.objects_of(armature, 'hittests'):
            self.assertEqual(obj.type, 'MESH')
            self.assertEqual(obj.display_type, 'WIRE')
            self.assertTrue(obj.hide_render)

        light = references.objects_of(armature, 'lights')[0]
        self.assertEqual(light.type, 'LIGHT')
        self.assertEqual(light.data.type, 'POINT')
        self.assertGreater(light.data.energy, 0.0)

    def test_model_mesh_count_excludes_volumes(self):
        """Hit test volumes are meshes; they must not be counted as model geometry."""
        armature, _path = self._import()
        self.assertEqual(len(model_meshes(armature)), 2)

        # 2 model meshes + 4 hit test volumes + 1 attachment volume
        all_meshes = [child for child in armature.children if child.type == 'MESH']
        self.assertEqual(len(all_meshes), 7)

    def test_volume_position_matches_the_bone(self):
        """The M3 matrix is relative to the bone, so placement must follow the pose."""
        armature, path = self._import('Zealot.m3')
        bpy.context.view_layer.update()

        doc = M3Document.load(str(path))
        bone_names = importer.bone_order(armature)
        records = core_references.read_hittests(doc)
        objects = {obj.get('sc2_m3_hittest'): obj
                   for obj in references.objects_of(armature, 'hittests')}

        rot_fix_transpose = convert.rot_fix_matrix.transposed()
        for index, record in enumerate(records):
            obj = objects.get(index)
            if obj is None:
                continue
            pose_bone = armature.pose.bones[bone_names[record['bone']]]
            expected = (pose_bone.matrix @ rot_fix_transpose
                        @ matrix_from_floats(record['matrix'])).translation
            delta = (obj.matrix_world.translation - expected).length
            self.assertLess(delta, 1e-5, f'{record["name"]} is misplaced')

    def test_primitive_sizes(self):
        """A sphere of radius r must be 2r across; a capsule spans height + 2r."""
        armature, _path = self._import('Zealot.m3')
        objects = {obj.get('sc2_m3_hittest'): obj
                   for obj in references.objects_of(armature, 'hittests')}
        tight = objects[0]
        # capsule radius 0.299, cylindrical height 0.758
        self.assertAlmostEqual(tight.dimensions.x, 0.299 * 2, places=2)
        self.assertAlmostEqual(tight.dimensions.z, 0.758 + 0.299 * 2, places=2)

        setup()
        armature, _path = self._import('Marine.m3')
        objects = {obj.get('sc2_m3_hittest'): obj
                   for obj in references.objects_of(armature, 'hittests')}
        sphere = objects[0]
        self.assertAlmostEqual(sphere.dimensions.x, 0.375 * 2, places=2)

    def test_visibility_toggles(self):
        armature, _path = self._import()
        lights = references.objects_of(armature, 'lights')
        self.assertFalse(any(obj.hide_viewport for obj in lights))

        armature.sc2_m3_show_lights = False
        self.assertTrue(all(obj.hide_viewport for obj in lights))

        armature.sc2_m3_show_lights = True
        self.assertFalse(any(obj.hide_viewport for obj in lights))

    def test_objects_follow_the_animation(self):
        armature, _path = self._import('Zealot.m3')
        volume = references.objects_of(armature, 'hittests')[0]
        before = volume.matrix_world.translation.copy()

        bpy.context.scene.frame_set(12)
        bpy.context.view_layer.update()
        moved = (volume.matrix_world.translation - before).length
        self.assertGreater(moved, 1e-4, 'the volume did not follow the posed bone')


if __name__ == '__main__':
    unittest.main()
