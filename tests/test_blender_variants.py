# -*- coding: utf-8 -*-
"""Multi model export: several models from one scene get numbered variants."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import variants
from sc2_m3.core.document import M3Document


class TestVariantExport(unittest.TestCase):

    def setUp(self):
        setup()

    def test_two_models_become_two_files(self):
        first = sample('Marine.m3')
        second = sample('Zealot.m3')
        if first is None or second is None:
            self.skipTest('需要 Marine.m3 和 Zealot.m3')

        import_model(first)
        import_model(second)

        models = variants.m3_armatures()
        self.assertEqual(len(models), 2)

        folder = tempfile.mkdtemp(prefix='sc2m3_variants_')
        written = variants.export_variants(bpy.context, folder, 'TestTree')
        self.assertEqual(len(written), 2)

        names = sorted(os.path.basename(path) for path, _size in written)
        self.assertEqual(names, ['TestTree_00.m3', 'TestTree_01.m3'])

        for path, _size in written:
            self.assertTrue(os.path.exists(path))
            doc = M3Document.load(path)
            self.assertGreater(len(doc[doc.model.bones]), 0,
                               '每个变体都要有自己的骨骼')
            self.assertGreater(len(doc[doc.model.vertices]), 0)

    def test_missing_models_is_an_error(self):
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        folder = tempfile.mkdtemp(prefix='sc2m3_variants_')
        with self.assertRaises(ValueError):
            variants.export_variants(bpy.context, folder, 'Empty')


if __name__ == '__main__':
    unittest.main()
