# -*- coding: utf-8 -*-
"""Reading a real M3 model must produce the counts the game data has."""

import unittest

from _support import EXPECTED, M3Document, counts, model_name, sample


class TestRead(unittest.TestCase):

    def _check(self, name):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present (extract it into tests/data/ first)')

        doc = M3Document.load(str(path))
        got = counts(doc)

        for key, value in EXPECTED[name].items():
            self.assertEqual(got[key], value, f'{name}: {key}')

        # the vertex buffer must divide evenly by the declared stride
        model = doc.model
        vertex_bytes = len(doc[model.vertices])
        self.assertEqual(vertex_bytes % got['stride'], 0, f'{name}: ragged vertex buffer')

        return doc

    def test_marine(self):
        doc = self._check('Marine.m3')
        self.assertIn('Marine.max', model_name(doc))

    def test_zealot(self):
        self._check('Zealot.m3')

    def test_index_entries_all_resolve(self):
        """Every index entry must resolve to a known structure."""
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        self.assertEqual(len(doc.index_entries), len(doc))
        for section in doc:
            self.assertIsNotNone(section.desc)
            self.assertEqual(len(section.raw_bytes), len(section) * section.desc.size)


if __name__ == '__main__':
    unittest.main()
