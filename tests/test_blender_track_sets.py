# -*- coding: utf-8 -*-
"""Track sets: split body layers are visible and editable."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import track_sets
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


class TestTrackSets(unittest.TestCase):

    def setUp(self):
        setup()

    def test_split_body_clip_has_two_sets(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        sets = track_sets.sets_for_clip(armature, 'Cover')
        self.assertEqual(len(sets), 2, 'Cover 应当是拆分身体动画')
        names = sorted(entry['name'] for entry in sets)
        self.assertIn('Cover_Shield', names)
        self.assertIn('Cover_full', names)

    def test_rename_survives_export(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        sets = track_sets.sets_for_clip(armature, 'Cover')
        target = next(entry for entry in sets if entry['name'] == 'Cover_Shield')
        track_sets.rename(armature, target['index'], 'Cover_ArmNew')

        folder = tempfile.mkdtemp(prefix='sc2m3_ts_')
        out = os.path.join(folder, 'tracksets.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        names = [entry['name'] for entry in core_animations.read_track_sets(doc)
                 if entry['clip'] == 'Cover']
        self.assertIn('Cover_ArmNew', names)
        self.assertNotIn('Cover_Shield', names)

    def test_priority_survives_export(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        sets = track_sets.sets_for_clip(armature, 'Cover')
        target = next(entry for entry in sets if entry['name'] == 'Cover_full')
        track_sets.set_priority(armature, target['index'], 10)
        self.assertEqual(
            track_sets.edited_priority(armature, target), 10)

        folder = tempfile.mkdtemp(prefix='sc2m3_prio_')
        out = os.path.join(folder, 'priority.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        after = {entry['name']: entry['priority']
                 for entry in core_animations.read_track_sets(doc)
                 if entry['clip'] == 'Cover'}
        self.assertEqual(after.get('Cover_full'), 10)
        self.assertEqual(after.get('Cover_Shield'), target and 11)




if __name__ == '__main__':
    unittest.main()
