# -*- coding: utf-8 -*-
"""The animation priority table from the Art Tools appendix."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

from _bootstrap import load_core  # noqa: E402

core = load_core()
priority = core.priority


class TestPriorityTable(unittest.TestCase):

    def test_known_names(self):
        self.assertEqual(priority.default_priority('Attack'), 9)
        self.assertEqual(priority.default_priority('Walk'), 5)
        self.assertEqual(priority.default_priority('GLStand'), 12)
        self.assertEqual(priority.default_priority('Death'), 11)
        self.assertEqual(priority.default_priority('Cover'), 4)
        self.assertEqual(priority.default_priority('Stand'), 3)

    def test_specific_stand_names_win_over_the_generic_rule(self):
        self.assertEqual(priority.default_priority('Stand Work'), 6)
        self.assertEqual(priority.default_priority('Stand Unpowered Start'), 10)
        self.assertEqual(priority.default_priority('Stand Victory'), 7)

    def test_unknown_names_fall_back_to_five(self):
        self.assertEqual(priority.default_priority('SomethingElse'), 5)
        self.assertEqual(priority.default_priority(''), 5)

    def test_explain_reports_the_pattern(self):
        value, pattern = priority.explain('Walk Start Left')
        self.assertEqual(value, 6)
        self.assertEqual(pattern, '^Walk Start')


if __name__ == '__main__':
    unittest.main()
