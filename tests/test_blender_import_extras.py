# -*- coding: utf-8 -*-
"""Import log, frame rate, key thinning, bone display, NLA spacing and cancel."""

import unittest

import bpy

from blender_support import sample, setup

from sc2_m3.blender import animations, import_log, importer


class TestImportExtras(unittest.TestCase):

    def setUp(self):
        setup()
        animations.set_frame_rate(30.0)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for action in list(bpy.data.actions):
            bpy.data.actions.remove(action)

    def _import(self, path, **options):
        return getattr(bpy.ops.sc2_m3, 'import')(filepath=str(path), **options)

    def test_import_writes_a_log(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 不在')
        self.assertEqual(self._import(path), {'FINISHED'})
        armature = next(obj for obj in bpy.data.objects
                        if obj.type == 'ARMATURE')
        text_name = import_log.name_of(armature)
        self.assertTrue(text_name)
        text = bpy.data.texts.get(text_name)
        body = '\n'.join(line.body for line in text.lines)
        self.assertIn('骨骼', body)
        self.assertIn('网格', body)
        self.assertIn('Marine.m3', body)

    def test_frame_rate_changes_the_key_frames(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 不在')
        self.assertEqual(self._import(path, frame_rate=60.0), {'FINISHED'})
        action = next(action for action in bpy.data.actions
                      if action.get('sc2_m3_clip') == 'Stand')
        _slot, bag = animations._channelbag(action, _armature())
        last = max(curve.keyframe_points[-1].co[0] for curve in bag.fcurves)
        _slot, bag30 = animations._channelbag(
            action, _armature())
        # 2667 ms at 60 fps is ~160 frames, at 30 fps ~80
        self.assertGreater(last, 100)

    def test_key_thinning_drops_keys(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 不在')
        self.assertEqual(self._import(path), {'FINISHED'})
        dense = _key_count('Walk')
        for action in list(bpy.data.actions):
            bpy.data.actions.remove(action)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        self.assertEqual(self._import(path, min_key_gap=120), {'FINISHED'})
        sparse = _key_count('Walk')
        self.assertLess(sparse, dense, '帧缩放修正应当丢掉一部分关键帧')

    def test_bone_display_shapes(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 不在')
        self.assertEqual(self._import(path, bone_display='BOX'), {'FINISHED'})
        armature = _armature()
        self.assertEqual(armature.data.display_type, 'STICK')
        shapes = {pose_bone.custom_shape.name for pose_bone in armature.pose.bones
                  if pose_bone.custom_shape}
        self.assertEqual(shapes, {'SC2M3_BOX'})

    def test_nla_sequence_spacing(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 不在')
        self.assertEqual(self._import(path, sequence_spacing=10), {'FINISHED'})
        armature = _armature()
        starts = [track.strips[0].frame_start
                  for track in armature.animation_data.nla_tracks]
        self.assertGreater(len(starts), 3)
        self.assertGreater(starts[-1], 100, '片段应当依次排开')

    def test_cancel_removes_what_was_created(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 不在')
        before = importer.snapshot_data()
        stages = importer.import_m3_steps(bpy.context, str(path))
        for _ in range(2):          # read + bones only
            next(stages)
        created = len([obj for obj in bpy.data.objects
                       if obj.name not in before['objects']])
        self.assertGreater(created, 0, '前两个阶段应当已经建了骨架')
        removed = importer.discard_created(before)
        self.assertGreater(removed, 0)
        leftover = [obj.name for obj in bpy.data.objects
                    if obj.name not in before['objects']]
        self.assertEqual(leftover, [], '取消后不应留下任何对象')


def _armature():
    return next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')


def _key_count(clip):
    action = next(action for action in bpy.data.actions
                  if action.get('sc2_m3_clip') == clip)
    _slot, bag = animations._channelbag(action, _armature())
    return sum(len(curve.keyframe_points) for curve in bag.fcurves)


if __name__ == '__main__':
    unittest.main()
