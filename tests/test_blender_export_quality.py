# -*- coding: utf-8 -*-
"""Export quality: thinning removes keys without moving the pose much."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import animations, export_settings
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


def key_count(path):
    doc = M3Document.load(path)
    total = 0
    for clip in core_animations.read_clips(doc):
        for track in clip.tracks.values():
            total += len(track.frames)
    return total


class TestExportQuality(unittest.TestCase):

    def setUp(self):
        setup()
        bpy.context.scene[export_settings.TOLERANCE_PROP] = 0.0

    def tearDown(self):
        bpy.context.scene[export_settings.TOLERANCE_PROP] = 0.0

    def _export(self, armature, tolerance):
        bpy.context.scene[export_settings.TOLERANCE_PROP] = tolerance
        folder = tempfile.mkdtemp(prefix='sc2m3_quality_')
        out = os.path.join(folder, 'quality.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)
        return out

    def test_thinning_removes_keys(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)

        full = self._export(armature, 0.0)
        thin = self._export(armature, 0.05)

        before = key_count(full)
        after = key_count(thin)
        self.assertLess(after, before, '压缩后关键帧应当更少')
        self.assertLess(os.path.getsize(thin), os.path.getsize(full),
                        '压缩后文件应当更小')

    def test_pose_stays_close(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        animations.assign_action(armature, bpy.data.actions['Walk'])
        bpy.context.scene.frame_set(12)
        bpy.context.view_layer.update()
        before = armature.pose.bones['BoneFootL'].head.copy()

        thin = self._export(armature, 0.05)

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        armature = import_model(thin)
        animations.assign_action(armature, bpy.data.actions['Walk'])
        bpy.context.scene.frame_set(12)
        bpy.context.view_layer.update()
        after = armature.pose.bones['BoneFootL'].head.copy()

        difference = (before - after).length
        self.assertLess(difference, 0.05,
                        f'压缩后脚的位置移动了 {difference:.4f} m')


if __name__ == '__main__':
    unittest.main()
