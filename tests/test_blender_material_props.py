# -*- coding: utf-8 -*-
"""Material properties (blend mode, flags, alpha test) survive an export."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import materials as blender_materials
from sc2_m3.core import materials as core_materials
from sc2_m3.core.document import M3Document


class TestMaterialProperties(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        return armature

    def test_properties_round_trip(self):
        armature = self._import()
        material = next(material for material in bpy.data.materials
                        if material.get(blender_materials.MATERIAL_INDEX_PROP)
                        is not None)

        material[blender_materials.BLEND_MODE_PROP] = 2
        material[blender_materials.FLAGS_PROP] = (
            int(material.get(blender_materials.FLAGS_PROP, 0))
            | blender_materials.FLAG_TWO_SIDED)
        material[blender_materials.ALPHA_TEST_PROP] = 128
        material[blender_materials.PRIORITY_PROP] = 3

        folder = tempfile.mkdtemp(prefix='sc2m3_mat_')
        out = os.path.join(folder, 'materials.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        records = core_materials.read_materials(doc)
        record = next(item for item in records if item['name'])
        self.assertEqual(record['blend_mode'], 2)
        self.assertTrue(record['two_sided'])
        self.assertEqual(record['alpha_test_threshold'], 128)
        self.assertEqual(record['priority'], 3)


if __name__ == '__main__':
    unittest.main()
