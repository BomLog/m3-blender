# -*- coding: utf-8 -*-
"""Names survive the CHAR section whatever characters they contain."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'tools'))

from _bootstrap import load_core  # noqa: E402

core = load_core()


class TestCharSections(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.doc = core.document.M3Document.load('tests/data/Marine.m3')
        model = cls.doc.model
        cls.sequence = cls.doc[model.sequences][0]

    def _round_trip(self, text):
        section = self.doc.section_for_reference(self.sequence, 'name')
        section.content_from_string(text)
        # a CHAR section is bytes: every value has to fit in one byte
        self.assertTrue(all(0 <= value <= 255 for value in section.content))
        return core.animations.text_of(section)

    def test_ascii(self):
        self.assertEqual(self._round_trip('Walk Start'), 'Walk Start')

    def test_chinese(self):
        self.assertEqual(self._round_trip('站立'), '站立')

    def test_empty(self):
        self.assertEqual(self._round_trip(''), '')


if __name__ == '__main__':
    unittest.main()
