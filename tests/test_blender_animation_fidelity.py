# -*- coding: utf-8 -*-
"""A whole model's animation must survive an export, not just the edited bone.

The exporter once wrote the translation values into scale tracks, which collapsed the
rig on re-import: every clip looked the same and bones got tiny negative scales.
"""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import animations
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


def scale_values(path, clip_name, bone_name):
    doc = M3Document.load(path)
    model = doc.model
    bones = doc[model.bones]
    names = [core_animations.text_of(doc[bone.name]) for bone in bones]
    if bone_name not in names:
        return None
    index = names.index(bone_name)
    mapping = core_animations.bone_animation_ids(doc)
    for clip in core_animations.read_clips(doc):
        if clip.name != clip_name:
            continue
        for anim_id, track in clip.tracks.items():
            info = mapping.get(anim_id)
            if info and info[0] == index and info[1] == 'scale':
                return [tuple(round(value, 4) for value in item)
                        for item in track.values[:3]]
    return None


class TestAnimationFidelity(unittest.TestCase):

    def setUp(self):
        setup()

    def test_scale_tracks_keep_their_values(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        folder = tempfile.mkdtemp(prefix='sc2m3_fidelity_')
        out = os.path.join(folder, 'marine.m3')

        armature = import_model(path)
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        original = scale_values(str(path), 'Walk', 'HitTestFuzzy02')
        exported = scale_values(out, 'Walk', 'HitTestFuzzy02')
        self.assertIsNotNone(original)
        self.assertIsNotNone(exported)
        for before, after in zip(original, exported):
            for left, right in zip(before, after):
                self.assertAlmostEqual(left, right, places=3,
                                       msg='缩放轨道被写成了别的通道')

    def test_exported_pose_matches_the_original(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        folder = tempfile.mkdtemp(prefix='sc2m3_fidelity_')
        out = os.path.join(folder, 'marine_pose.m3')

        armature = import_model(path)
        animations.assign_action(armature, bpy.data.actions['Walk'])
        bpy.context.scene.frame_set(12)
        bpy.context.view_layer.update()
        before = armature.pose.bones['BoneFootL'].head.copy()

        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        armature = import_model(out)
        animations.assign_action(armature, bpy.data.actions['Walk'])
        bpy.context.scene.frame_set(12)
        bpy.context.view_layer.update()
        after = armature.pose.bones['BoneFootL'].head.copy()

        difference = (before - after).length
        self.assertLess(difference, 0.01,
                        f'导出后脚的位置变了 {difference:.4f} m')


if __name__ == '__main__':
    unittest.main()
