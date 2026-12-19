# -*- coding: utf-8 -*-
"""Extra compatibility-layer tests: emission rate fallbacks."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

from _bootstrap import load_core  # noqa: E402

core = load_core()
anim_compat = core.anim_compat
particle_sim = core.particle_sim


def record(**overrides):
    base = {
        'index': 0, 'name': 'Particle00', 'bone': -1,
        'emit_rate': 0.0, 'emit_max': 60, 'lifespan': 0.3,
        'emit_speed': 1.0, 'particle_type': 0, 'refs': {},
    }
    base.update(overrides)
    return base


class TestEffectiveRate(unittest.TestCase):
    def test_positive_rate_is_kept(self):
        self.assertEqual(anim_compat.effective_rate(record(), 25.0), 25.0)

    def test_zero_rate_saturates_the_emitter(self):
        # 60 particles living 0.3 s means 200 spawns per second at capacity
        value = anim_compat.effective_rate(record(emit_max=60, lifespan=0.3), 0.0)
        self.assertAlmostEqual(value, 200.0, places=2)

    def test_zero_rate_without_capacity_uses_the_default(self):
        value = anim_compat.effective_rate(record(emit_max=0), 0.0)
        self.assertEqual(value, anim_compat.FALLBACK_RATE)

    def test_zero_lifespan_does_not_divide_by_zero(self):
        value = anim_compat.effective_rate(record(emit_max=10, lifespan=0.0), 0.0)
        self.assertEqual(value, anim_compat.FALLBACK_RATE)

    def test_rate_is_clamped(self):
        value = anim_compat.effective_rate(record(emit_max=100000, lifespan=0.01), 0.0)
        self.assertLessEqual(value, 600.0)


class FakeHeader:
    def __init__(self, anim_id):
        self.id = anim_id


class FakeReference:
    """A reference with a zero default and no track in the active clip."""

    def __init__(self):
        self.header = FakeHeader(424242)
        self.default = 0.0


class TestSimulatorFallback(unittest.TestCase):
    def test_untracked_zero_rate_still_spawns(self):
        item = record()
        item['refs'] = {'emit_rate': FakeReference()}
        simulator = particle_sim.Simulator([item], seed=1, clip=None)
        for _ in range(6):
            simulator.advance(0.05)
        self.assertGreater(simulator.particle_count, 0)

    def test_explicit_zero_after_construction_stops_emission(self):
        simulator = particle_sim.Simulator([record(emit_rate=50.0)], seed=1, clip=None)
        for _ in range(3):
            simulator.advance(0.05)
        simulator.emitters[0].rate = 0.0
        simulator.emitters[0].refs.clear()
        for _ in range(20):
            simulator.advance(0.05)
        self.assertEqual(simulator.particle_count, 0)


if __name__ == '__main__':
    unittest.main()
