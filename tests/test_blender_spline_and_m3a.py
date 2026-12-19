# -*- coding: utf-8 -*-
"""Spline ribbons and a .m3a still importing."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import animations, nodes
from sc2_m3.core.document import M3Document


class TestSplineRibbon(unittest.TestCase):

    def setUp(self):
        setup()

    def test_spline_ribbon_writes_its_control_record(self):
        path = sample('SpineCrawler.m3')
        if path is None:
            self.skipTest('SpineCrawler.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature

        folder = tempfile.mkdtemp(prefix='sc2m3_spline_')
        out = os.path.join(folder, 'spline.m3')

        before = M3Document.load(path)
        ribbons_before = len(before[before.model.ribbons])

        nodes.add(bpy.context, armature, 'spline_ribbon',
                  armature.data.bones[0].name, values={'velocity': 6.0})
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        ribbons = doc[doc.model.ribbons]
        self.assertEqual(len(ribbons), ribbons_before + 1)
        added = ribbons[-1]
        self.assertEqual(added.spline.entries, 1, '样条丝带应当带 SRIB 记录')
        control = doc[added.spline][0]
        self.assertAlmostEqual(control.velocity.default, 6.0, places=2)


class TestM3AImport(unittest.TestCase):

    def setUp(self):
        setup()

    def test_animation_file_imports_with_its_clips(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        folder = tempfile.mkdtemp(prefix='sc2m3_m3a_import_')
        out = os.path.join(folder, 'anim.m3a')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export_m3a(filepath=out)

        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        for action in list(bpy.data.actions):
            bpy.data.actions.remove(action)
        armature = import_model(out)
        clips = [action for action in bpy.data.actions
                 if action.get(animations.CLIP_PROP)]
        self.assertEqual(len(armature.data.bones), 38)
        self.assertEqual(len(clips), 24, '.m3a 里的片段应当全部导入')
        self.assertEqual(len([obj for obj in bpy.data.objects
                              if obj.type == 'MESH'
                              and any(modifier.type == 'ARMATURE'
                                      for modifier in obj.modifiers)]), 0,
                         '.m3a 没有几何')


if __name__ == '__main__':
    unittest.main()
