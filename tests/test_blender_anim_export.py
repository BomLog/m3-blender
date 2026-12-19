# -*- coding: utf-8 -*-
"""Animation export: an edit made in Blender survives a save and reload."""

import math
import os
import tempfile
import unittest

import bpy
from mathutils import Euler

from blender_support import import_model, sample, setup

from sc2_m3.blender import animations as blender_animations

BONE = 'BoneSpine02'


def assign_stand(armature):
    for action in bpy.data.actions:
        if action.get(blender_animations.CLIP_PROP) == 'Stand':
            blender_animations._assign_action(
                armature, action,
                action.slots[0] if len(action.slots) else None)
            return action
    return None


class TestAnimationExport(unittest.TestCase):

    def setUp(self):
        setup()

    def test_edited_pose_survives_export(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        action = assign_stand(armature)
        if action is None:
            self.skipTest('Marine.m3 has no Stand clip')

        scene = bpy.context.scene
        scene.frame_set(10)
        bone = armature.pose.bones[BONE]
        original = bone.matrix_basis.copy()

        bone.rotation_quaternion = Euler(
            (math.radians(25.0), 0.0, 0.0), 'XYZ').to_quaternion()
        bone.keyframe_insert('rotation_quaternion', frame=10)
        scene.frame_set(10)
        edited = bone.matrix_basis.copy()
        self.assertFalse(
            all(abs(edited[row][column] - original[row][column]) < 1e-6
                for row in range(4) for column in range(4)),
            '编辑应当改变姿态')

        folder = tempfile.mkdtemp(prefix='sc2m3_anim_')
        out = os.path.join(folder, 'edited.m3')
        bpy.ops.sc2_m3.export(filepath=out)
        self.assertTrue(os.path.exists(out))

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        again = import_model(out)
        assign_stand(again)
        bpy.context.scene.frame_set(10)
        reloaded = again.pose.bones[BONE].matrix_basis.copy()

        difference = max(abs(reloaded[row][column] - edited[row][column])
                         for row in range(4) for column in range(4))
        self.assertLess(difference, 1e-4,
                        f'导出后姿态应当保持，实测差 {difference:.4f}')

    def test_export_keeps_every_clip(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        import_model(path)
        before = sorted(action.get(blender_animations.CLIP_PROP)
                        for action in bpy.data.actions
                        if action.get(blender_animations.CLIP_PROP))
        folder = tempfile.mkdtemp(prefix='sc2m3_anim_')
        out = os.path.join(folder, 'plain.m3')
        bpy.ops.sc2_m3.export(filepath=out)

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        for action in list(bpy.data.actions):
            bpy.data.actions.remove(action)
        import_model(out)
        after = sorted(action.get(blender_animations.CLIP_PROP)
                       for action in bpy.data.actions
                       if action.get(blender_animations.CLIP_PROP))
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
