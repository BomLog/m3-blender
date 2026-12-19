# -*- coding: utf-8 -*-
"""Effect gizmos in Blender: particles, ribbons, projections, forces."""

import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import effects


class TestBlenderEffects(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self, name='PsiStorm.m3'):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path)

    def test_particles_and_ribbons_are_created(self):
        armature = self._import()

        particles = effects.objects_of(armature, 'particles')
        ribbons = effects.objects_of(armature, 'ribbons')
        self.assertEqual(len(particles), 7)
        self.assertEqual(len(ribbons), 11)
        self.assertEqual([obj.name for obj in particles][:3],
                         ['Particle00', 'Particle01', 'Particle02'])
        self.assertEqual([obj.name for obj in ribbons][0], 'Ribbon00')

        for obj in effects.all_objects(armature):
            self.assertEqual(obj.type, 'MESH')
            self.assertTrue(obj.hide_render)
            self.assertIsNotNone(obj.parent_bone)

    def test_gizmos_sit_on_their_bones(self):
        armature = self._import()
        bpy.context.view_layer.update()

        for obj in effects.all_objects(armature):
            pose_bone = armature.pose.bones.get(obj.parent_bone)
            self.assertIsNotNone(pose_bone, obj.parent_bone)
            delta = (obj.matrix_world.translation - pose_bone.head).length
            self.assertLess(delta, 1e-4, f'{obj.name} is not on {obj.parent_bone}')

    def test_gizmos_follow_the_animation(self):
        armature = self._import()
        bpy.context.view_layer.update()
        before = {obj.name: obj.matrix_world.translation.copy()
                  for obj in effects.all_objects(armature)}

        bpy.context.scene.frame_set(10)
        bpy.context.view_layer.update()

        moved = max((obj.matrix_world.translation - before[obj.name]).length
                    for obj in effects.all_objects(armature))
        self.assertGreater(moved, 1e-4, 'the effect gizmos did not follow the pose')

    def test_visibility_toggle(self):
        armature = self._import()
        objects = effects.all_objects(armature)
        self.assertFalse(any(obj.hide_viewport for obj in objects))

        armature.sc2_m3_show_effects = False
        self.assertTrue(all(obj.hide_viewport for obj in objects))

        armature.sc2_m3_show_effects = True
        self.assertFalse(any(obj.hide_viewport for obj in objects))

    def test_effect_gizmos_are_not_model_meshes(self):
        armature = self._import()
        model_meshes = [child for child in armature.children
                        if child.type == 'MESH' and 'sc2_m3_region' in child]
        effect_meshes = [child for child in armature.children if child.type == 'MESH'
                         and 'sc2_m3_effect' in child]
        self.assertEqual(len(effect_meshes), 18)
        self.assertNotIn(effect_meshes[0], model_meshes)

    def test_model_without_effects(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        self.assertEqual(effects.all_objects(armature), [])


if __name__ == '__main__':
    unittest.main()
