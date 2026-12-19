# -*- coding: utf-8 -*-
"""Split export writes lights (or particles) on their own."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import split_export
from sc2_m3.core.document import M3Document


def counts(path):
    doc = M3Document.load(path)
    model = doc.model

    def count(field):
        reference = getattr(model, field)
        return len(doc[reference]) if getattr(reference, 'entries', 0) else 0

    return {
        'bones': count('bones'),
        'lights': count('lights'),
        'particles': count('particle_systems'),
        'ribbons': count('ribbons'),
        'clips': count('sequences'),
        'vertices': count('vertices'),
    }


class TestSplitExport(unittest.TestCase):

    def setUp(self):
        setup()

    def test_light_only_file(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)

        folder = tempfile.mkdtemp(prefix='sc2m3_split_')
        out = os.path.join(folder, 'lights.m3')
        split_export.export_split(bpy.context, armature, 'lights', out)

        result = counts(out)
        self.assertEqual(result['lights'], 1, '灯光应当保留')
        self.assertEqual(result['vertices'], 0, '几何应当被剥掉')
        self.assertEqual(result['bones'], 38)
        self.assertEqual(result['clips'], 24)

    def test_particle_only_file(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')
        armature = import_model(path)

        folder = tempfile.mkdtemp(prefix='sc2m3_split_')
        out = os.path.join(folder, 'particles.m3')
        split_export.export_split(bpy.context, armature, 'particles', out)

        result = counts(out)
        self.assertEqual(result['particles'], 7, '粒子应当全部保留')
        self.assertEqual(result['ribbons'], 11)
        self.assertEqual(result['lights'], 0)
        self.assertEqual(result['vertices'], 0)


if __name__ == '__main__':
    unittest.main()
