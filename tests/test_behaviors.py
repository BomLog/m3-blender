# -*- coding: utf-8 -*-
"""The behaviour readers see turrets and rigid bodies in real models."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

from _bootstrap import load_core  # noqa: E402

core = load_core()

DATA = HERE / "data"


def sample(name):
    path = DATA / name
    return str(path) if path.exists() else None


class TurretTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = sample('MissileTurret.m3')
        if path is None:
            raise unittest.SkipTest('MissileTurret.m3 不在本地样本里')
        cls.doc = core.document.M3Document.load(path)

    def test_turret_has_a_name_and_parts(self):
        turrets = core.behaviors.read_turrets(self.doc)
        self.assertEqual(len(turrets), 1)
        self.assertTrue(turrets[0]['name'])
        self.assertEqual(len(turrets[0]['parts']), 1)

    def test_turret_part_points_at_a_bone(self):
        parts = core.behaviors.read_turret_parts(self.doc)
        self.assertEqual(len(parts), 1)
        self.assertTrue(parts[0]['bone_name'], '骨骼名应当解析出来')

    def test_summary_counts_the_turret(self):
        summary = core.behaviors.summary(self.doc)
        self.assertEqual(summary['turrets'], 1)
        self.assertEqual(summary['turret_parts'], 1)


class RigidBodyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = sample('Thor.m3')
        if path is None:
            raise unittest.SkipTest('Thor.m3 不在本地样本里')
        cls.doc = core.document.M3Document.load(path)

    def test_rigid_body_is_attached_to_a_bone(self):
        bodies = core.behaviors.read_rigid_bodies(self.doc)
        self.assertEqual(len(bodies), 1)
        self.assertTrue(bodies[0]['bone_name'])


class EmptyModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = sample('PsiStorm.m3')
        if path is None:
            raise unittest.SkipTest('PsiStorm.m3 不在本地样本里')
        cls.doc = core.document.M3Document.load(path)

    def test_effect_model_has_no_behaviours_but_its_events(self):
        summary = core.behaviors.summary(self.doc)
        # every clip ends with an Evt_SeqEnd key, so events are expected here
        self.assertEqual(summary['turrets'], 0)
        self.assertEqual(summary['rigid_bodies'], 0)
        self.assertEqual(summary['warps'], 0)
        self.assertGreaterEqual(summary['events'], 1,
                                '片段结束事件应当能读出来')
        names = [entry['name'] for entry in core.behaviors.read_events(self.doc)]
        self.assertIn('Evt_SeqEnd', names)


if __name__ == '__main__':
    unittest.main()
