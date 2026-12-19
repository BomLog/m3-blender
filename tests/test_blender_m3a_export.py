# -*- coding: utf-8 -*-
"""Animation-only export: .m3a keeps the clips and drops the geometry."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


class TestM3AExport(unittest.TestCase):

    def setUp(self):
        setup()

    def test_geometry_is_dropped_and_clips_kept(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature

        folder = tempfile.mkdtemp(prefix='sc2m3_m3a_')
        out = os.path.join(folder, 'anim.m3a')
        result = bpy.ops.sc2_m3.export_m3a(filepath=out)
        self.assertEqual(result, {'FINISHED'})
        self.assertTrue(os.path.exists(out))

        original = M3Document.load(str(path))
        written = M3Document.load(out)

        self.assertEqual(len(written[written.model.vertices]), 0)
        self.assertEqual(len(written[written.model.divisions]), 0)
        self.assertEqual(len(written[written.model.bones]),
                         len(original[original.model.bones]))

        before = [clip.name for clip in core_animations.read_clips(original)]
        after = [clip.name for clip in core_animations.read_clips(written)]
        self.assertEqual(before, after)

        self.assertLess(os.path.getsize(out), os.path.getsize(str(path)),
                        '.m3a 应当比模型小')


if __name__ == '__main__':
    unittest.main()
