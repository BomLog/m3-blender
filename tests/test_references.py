# -*- coding: utf-8 -*-
"""Scene object records: hit tests, attachment volumes, lights, cameras."""

import unittest

from _support import M3Document, core, sample

references = core.references


class TestSceneObjectsRead(unittest.TestCase):

    def test_marine_hit_tests(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        records = references.read_hittests(doc)

        self.assertEqual(len(records), 4)
        self.assertEqual(records[0]['name'], 'HitTestTight')
        self.assertEqual(records[0]['shape'], 'SPHERE')
        self.assertAlmostEqual(records[0]['sizes'][0], 0.375, places=3)
        self.assertEqual(records[1]['name'], 'HitTestFuzzy')
        self.assertEqual(records[-1]['shape'], 'CAPSULE')
        for record in records:
            self.assertGreaterEqual(record['bone'], 0)
            self.assertEqual(record['faces'], [])

    def test_zealot_capsule_sizes(self):
        path = sample('Zealot.m3')
        if path is None:
            self.skipTest('Zealot.m3 not present')

        doc = M3Document.load(str(path))
        tight = references.read_hittests(doc)[0]
        self.assertEqual(tight['shape'], 'CAPSULE')
        self.assertAlmostEqual(tight['sizes'][0], 0.299, places=2)
        self.assertAlmostEqual(tight['sizes'][1], 0.758, places=2)
        # the capsule is lifted by its matrix
        self.assertAlmostEqual(tight['matrix'][14], 0.678, places=2)

    def test_attachment_volumes(self):
        path = sample('Zealot.m3')
        if path is None:
            self.skipTest('Zealot.m3 not present')

        doc = M3Document.load(str(path))
        volumes = references.read_attachment_volumes(doc)
        self.assertEqual(len(volumes), 2)
        for volume in volumes:
            self.assertEqual(volume['shape'], 'SPHERE')
            self.assertGreater(volume['sizes'][0], 0.0)

    def test_lights_and_cameras(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        lights = references.read_lights(doc)
        self.assertEqual(len(lights), 1)
        self.assertEqual(lights[0]['shape'], 'POINT')
        self.assertEqual(len(lights[0]['color']), 3)
        self.assertEqual(references.read_cameras(doc), [])


if __name__ == '__main__':
    unittest.main()
