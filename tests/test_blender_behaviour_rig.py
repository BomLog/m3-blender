# -*- coding: utf-8 -*-
"""Turret aiming and LookAt as Blender constraints."""

import unittest

import bpy
from mathutils import Vector

from blender_support import import_model, sample, setup

from sc2_m3.blender import behaviour_rig


class TestBehaviourRig(unittest.TestCase):

    def setUp(self):
        setup()

    def test_turret_bones_come_from_the_m3(self):
        path = sample('MissileTurret.m3')
        if path is None:
            self.skipTest('MissileTurret.m3 not present')
        armature = import_model(path)
        yaw, pitch = behaviour_rig.turret_bones(armature)
        self.assertEqual(yaw, 'Ref_TurretZ',
                         '骨架里应当有 M3 记录的炮塔部件骨骼')

    def test_turret_follows_its_target(self):
        path = sample('MissileTurret.m3')
        if path is None:
            self.skipTest('MissileTurret.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        yaw, pitch = behaviour_rig.turret_bones(armature)
        target = behaviour_rig.setup_turret(bpy.context, armature, yaw, pitch)
        self.assertIsNotNone(target)

        types = [constraint.type
                 for constraint in armature.pose.bones[yaw].constraints]
        self.assertIn('TRACK_TO', types)

        before = armature.pose.bones[yaw].matrix.copy()
        target.location = Vector((5.0, 5.0, 2.0))
        bpy.context.view_layer.update()
        after = armature.pose.bones[yaw].matrix.copy()
        moved = max(abs(after[row][column] - before[row][column])
                    for row in range(4) for column in range(4))
        self.assertGreater(moved, 0.1, '移动目标后炮塔应当转动')

    def test_lookat_rotates_the_head(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        head = next((bone.name for bone in armature.data.bones
                     if 'head' in bone.name.lower()), '')
        if not head:
            self.skipTest('Marine has no head bone')
        target = behaviour_rig.setup_lookat(bpy.context, armature, head)
        self.assertIsNotNone(target)

        before = armature.pose.bones[head].matrix.copy()
        target.location = Vector((0.0, 6.0, 1.2))
        bpy.context.view_layer.update()
        after = armature.pose.bones[head].matrix.copy()
        moved = max(abs(after[row][column] - before[row][column])
                    for row in range(4) for column in range(4))
        self.assertGreater(moved, 0.1)


if __name__ == '__main__':
    unittest.main()
