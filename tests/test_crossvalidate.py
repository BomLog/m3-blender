# -*- coding: utf-8 -*-
"""Cross-check our parser against the independent one in dds_viewer.

Two parsers written from different starting points agreeing on real game
assets is much stronger evidence than either one agreeing with itself.
"""

import importlib.util
import unittest

from _support import DDS_VIEWER, M3Document, counts, sample


def load_reference_parser():
    if DDS_VIEWER is None:
        return None
    path = DDS_VIEWER / "m3_model.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("dds_viewer_m3_model", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REFERENCE = load_reference_parser()


class TestCrossValidate(unittest.TestCase):

    def setUp(self):
        if REFERENCE is None:
            self.skipTest('reference parser not configured via SC2M3_VIEWER_PATH')

    def _compare(self, name):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')

        ours = counts(M3Document.load(str(path)))
        theirs = REFERENCE.parse_m3(path.read_bytes())

        self.assertEqual(ours['vertices'], len(theirs.vertices), 'vertices')
        self.assertEqual(ours['triangles'], len(theirs.triangles), 'triangles')
        self.assertEqual(ours['bones'], len(theirs.bones), 'bones')
        self.assertEqual(ours['regions'], len(theirs.region_info), 'regions')
        self.assertEqual(ours['batches'], len(theirs.batches), 'batches')
        self.assertEqual(ours['sequences'], len(theirs.animations), 'sequences')

    def test_marine(self):
        self._compare('Marine.m3')

    def test_zealot(self):
        self._compare('Zealot.m3')


if __name__ == '__main__':
    unittest.main()
