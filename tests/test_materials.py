# -*- coding: utf-8 -*-
"""Material records read from real models."""

import unittest

from _support import DATA, M3Document, core, sample

materials = core.materials


class TestMaterialRead(unittest.TestCase):

    def test_marine_material(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        records = materials.read_materials(doc)

        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record['name'], 'marine')
        self.assertEqual(record['type'], 1)
        self.assertEqual(record['blend_mode'], 0)
        self.assertFalse(record['two_sided'])
        self.assertEqual(set(record['layers']), {'diff', 'decal', 'spec', 'norm'})
        self.assertEqual(record['layers']['diff']['path'],
                         'Assets/Textures/marine_diffuse_blood.dds')
        self.assertEqual(record['layers']['norm']['path'],
                         'Assets/Textures/Marine_Normal_Blood.dds')

    def test_zealot_materials(self):
        path = sample('Zealot.m3')
        if path is None:
            self.skipTest('Zealot.m3 not present')

        doc = M3Document.load(str(path))
        records = materials.read_materials(doc)
        self.assertEqual(len(records), 6)

        names = [record['name'] for record in records]
        self.assertIn('Standard_7', names)
        self.assertIn('t Glow A', names)

        glow = next(record for record in records if record['name'] == 't Glow A')
        self.assertTrue(glow['two_sided'])
        self.assertEqual(glow['blend_mode'], 2)
        self.assertIn('emis1', glow['layers'])

        # an additive material with no diffuse layer must still be readable
        emissive_only = [record for record in records
                         if 'diff' not in record['layers'] and 'emis1' in record['layers']]
        self.assertTrue(emissive_only)

    def test_texture_resolution(self):
        model_dir = DATA
        found = materials.resolve_texture(
            'Assets/Textures/marine_diffuse_blood.dds', model_dir)
        if found is None:
            self.skipTest('texture not extracted into tests/data')

        self.assertTrue(found.is_file())
        self.assertEqual(found.name, 'marine_diffuse_blood.dds')

    def test_texture_resolution_falls_back_to_basename(self):
        model_dir = DATA
        found = materials.resolve_texture('Assets/Textures/whatever.dds', model_dir)
        self.assertIsNone(found)

    def test_search_roots_are_used(self):
        model_dir = DATA / 'no_such_dir'
        expected = DATA / 'Assets' / 'Textures' / 'marine_diffuse_blood.dds'
        if not expected.is_file():
            self.skipTest('texture not extracted into tests/data')

        found = materials.resolve_texture('Assets/Textures/marine_diffuse_blood.dds',
                                          model_dir, search_roots=[DATA])
        self.assertEqual(found, expected)


if __name__ == '__main__':
    unittest.main()
