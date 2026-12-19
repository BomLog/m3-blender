# -*- coding: utf-8 -*-
"""Core unit tests for SC2 Art Tools parity features (fuzzy match, naming, priority, particle sim, schema)."""

import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

from _bootstrap import load_core  # noqa: E402

core = load_core()
fuzzy_match = core.fuzzy_match
object_naming = core.object_naming
priority = core.priority
particle_sim = core.particle_sim
document = core.document
model_builder = core.model_builder
effects = core.effects
behaviors = core.behaviors


class TestFuzzyMatching(unittest.TestCase):
    """Art Tools Appendix §49 Fuzzy Matching examples and edge cases."""

    def test_required_first_token_must_be_present(self):
        res = fuzzy_match.match('Attack Left', ['Stand Left', 'Walk Left'])
        self.assertEqual(res['winners'], [])
        self.assertEqual(res['ranked'], [])

    def test_token_order_in_candidate_does_not_matter(self):
        res = fuzzy_match.match('Stand Work Left', ['Left Stand Work', 'Stand Work'])
        self.assertEqual(res['winners'], ['Left Stand Work'])

    def test_earlier_query_token_beats_more_later_tokens(self):
        # Matching token #2 ('A') strictly beats matching tokens #3 & #4 ('B', 'C')
        candidates = ['Stand B C', 'Stand A']
        res = fuzzy_match.match('Stand A B C', candidates)
        self.assertEqual(res['winners'], ['Stand A'])

    def test_fewer_extra_unmatched_tokens_wins_tie(self):
        candidates = ['Stand Ready Extra', 'Stand Ready']
        res = fuzzy_match.match('Stand Ready', candidates)
        self.assertEqual(res['winners'], ['Stand Ready'])

    def test_implicit_00_and_variations_tie_into_random_pool(self):
        candidates = ['Stand', 'Stand 01', 'Stand 02', 'Stand Work']
        res = fuzzy_match.match('Stand', candidates)
        self.assertEqual(set(res['winners']), {'Stand', 'Stand 01', 'Stand 02'})

    def test_ignore_animations_are_excluded(self):
        candidates = ['Stand IGNORE', 'Stand 01']
        res = fuzzy_match.match('Stand', candidates)
        self.assertEqual(res['winners'], ['Stand 01'])

    def test_case_insensitivity_and_empty_query(self):
        self.assertEqual(fuzzy_match.match('', ['Stand'])['winners'], [])
        res = fuzzy_match.match('attack superior', ['Attack Superior 00', 'Attack'])
        self.assertEqual(res['winners'], ['Attack Superior 00'])


class TestPriorityFixes(unittest.TestCase):

    def test_stand_channel_end_beats_stand_channel(self):
        self.assertEqual(priority.default_priority('Stand Channel End'), 8)
        self.assertEqual(priority.default_priority('Stand Channel'), 6)
        self.assertEqual(priority.default_priority('Stand Channel Start'), 8)


class TestObjectNaming(unittest.TestCase):
    """Art Tools §16.5 & §53 Objects / Cliff / Variation / _xtra rules."""

    def test_cliff_tile_valid_and_corner_warning(self):
        ok = object_naming.classify('MarSaraCliff_ACAC_00', 'MarSaraCliff')
        self.assertTrue(ok['valid'])
        self.assertEqual(ok['kind'], 'cliff')
        self.assertEqual(ok['warning'], '')

        warn = object_naming.classify('MarSaraCliff_AXYZ_01', 'MarSaraCliff')
        self.assertTrue(warn['valid'])
        self.assertEqual(warn['kind'], 'cliff')
        self.assertIn('AXYZ', warn['warning'])

    def test_variant_and_xtra_and_base_mismatch(self):
        v = object_naming.classify('Tree_03', 'Tree')
        self.assertTrue(v['valid'])
        self.assertEqual(v['kind'], 'variant')

        x = object_naming.classify('Tree_xtra_lights', 'Tree')
        self.assertTrue(x['valid'])
        self.assertEqual(x['kind'], 'xtra')

        bad_base = object_naming.classify('Rock_00', 'Tree')
        self.assertFalse(bad_base['valid'])

        invalid = object_naming.classify('TreeMain', 'Tree')
        self.assertFalse(invalid['valid'])

        valid_only = object_naming.filter_valid(['Tree_00', 'Tree_xtra', 'BadName'], 'Tree')
        self.assertEqual(valid_only, ['Tree_00', 'Tree_xtra'])


class TestDocumentUpgradeAndCoreFixes(unittest.TestCase):

    def test_upgrade_model_version_preserves_references_and_adds_fields(self):
        doc = document.M3Document.new('MODL', 23)
        old_bones_ref = doc.model.bones
        self.assertEqual(doc.model.desc.version, 23)
        self.assertFalse(hasattr(doc.model, 'materials_volumenoise'))
        self.assertFalse(hasattr(doc.model, 'materials_splatterrainbake'))

        doc.upgrade_model_version(25)
        self.assertEqual(doc.model.desc.version, 25)
        self.assertIs(doc.model.bones, old_bones_ref)
        self.assertTrue(hasattr(doc.model, 'materials_volumenoise'))

        doc.upgrade_model_version(26)
        self.assertEqual(doc.model.desc.version, 26)
        self.assertIs(doc.model.bones, old_bones_ref)
        self.assertTrue(hasattr(doc.model, 'materials_splatterrainbake'))

        # Serializes and reloads cleanly as MODL v26
        reloaded = document.M3Document.load_bytes(doc.to_bytes())
        self.assertEqual(reloaded.model.desc.version, 26)

    def test_read_projections_uses_ortho_box_extents(self):
        doc = document.M3Document.new('MODL', 23)
        proj_sec = doc.section_for_reference(doc.model, 'projections', version=4)
        p = proj_sec.content_add()
        p.bone = 0
        p.projection_type = 0
        p.layer = 6
        p.box_offset_x_left.default = -2.0
        p.box_offset_x_right.default = 4.0
        p.box_offset_y_front.default = -1.5
        p.box_offset_y_back.default = 3.5
        p.far.default = 12.0
        reloaded = document.M3Document.load_bytes(doc.to_bytes())
        recs = effects.read_projections(reloaded)
        self.assertEqual(len(recs), 1)
        self.assertAlmostEqual(recs[0]['width'], 6.0)
        self.assertAlmostEqual(recs[0]['length'], 5.0)
        self.assertEqual(recs[0]['layer'], 6)

    def test_read_events_resolves_bone_name(self):
        doc = document.M3Document.new('MODL', 23)
        bones = doc.section_for_reference(doc.model, 'bones', version=1)
        b0 = bones.content_add()
        doc.section_for_reference(b0, 'name').content_from_string('Root')
        b1 = bones.content_add()
        doc.section_for_reference(b1, 'name').content_from_string('WeaponBone')
        stcs = doc.section_for_reference(doc.model, 'sequence_transformation_collections', version=4)
        stc = stcs.content_add()
        sdev = doc.section_for_reference(stc, 'sdev', version=0)
        blk = sdev.content_add()
        frames = doc.section_for_reference(blk, 'frames')
        frames.content = [100]
        keys = doc.section_for_reference(blk, 'keys', version=2)
        ev = keys.content_add()
        doc.section_for_reference(ev, 'name').content_from_string('Sound')
        ev.bone = 1
        reloaded = document.M3Document.load_bytes(doc.to_bytes())
        events = behaviors.read_events(reloaded)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['bone_name'], 'WeaponBone')


class TestParticleSimEnhancements(unittest.TestCase):

    def test_emit_type_2_splits_up_and_down_when_z_offset_is_zero(self):
        rec = {
            'index': 0, 'bone': 0, 'emit_rate': 200.0, 'emit_max': 200,
            'emit_speed': 5.0, 'lifespan': 2.0, 'emit_type': 2, 'emit_shape': 0,
        }
        sim = particle_sim.Simulator([rec], seed=42)
        sim.advance(0.1)
        sim.advance(0.1)
        zs = [p.vz for p in sim.emitters[0].particles]
        self.assertTrue(any(z > 0 for z in zs))
        self.assertTrue(any(z < 0 for z in zs))

    def test_spline_emitter_respects_bounds(self):
        rec = {
            'index': 0, 'bone': 0, 'emit_rate': 100.0, 'emit_max': 100,
            'emit_speed': 0.0, 'lifespan': 2.0, 'emit_shape': 6,
            'emit_shape_spline': [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)],
            'spline_bounds_min': 0.5, 'spline_bounds_max': 0.8,
        }
        sim = particle_sim.Simulator([rec], seed=7)
        sim.advance(0.1)
        self.assertGreater(len(sim.emitters[0].particles), 0)
        for p in sim.emitters[0].particles:
            self.assertGreaterEqual(p.px, 4.99)
            self.assertLessEqual(p.px, 8.01)

    def test_cutout_respects_flags_bit_0x10(self):
        # When flags explicitly has bit 0x10 OFF, cutout is ignored (samples can fall inside cutout)
        rec_off = {
            'index': 0, 'bone': 0, 'emit_rate': 500.0, 'emit_max': 500,
            'emit_speed': 0.0, 'lifespan': 2.0, 'emit_shape': 2,
            'emit_shape_radius': 2.0, 'emit_shape_radius_cutout': 1.9,
            'flags': 0,
        }
        sim_off = particle_sim.Simulator([rec_off], seed=1)
        sim_off.advance(0.1)
        dists_off = [math.sqrt(p.px**2 + p.py**2 + p.pz**2) for p in sim_off.emitters[0].particles]
        self.assertTrue(any(d < 1.85 for d in dists_off))

        # When flags has bit 0x10 ON, every sample stays outside inner radius
        rec_on = dict(rec_off, flags=0x10)
        sim_on = particle_sim.Simulator([rec_on], seed=1)
        sim_on.advance(0.1)
        dists_on = [math.sqrt(p.px**2 + p.py**2 + p.pz**2) for p in sim_on.emitters[0].particles]
        self.assertTrue(all(d >= 1.89 for d in dists_on))

    def test_kill_sphere_distance_limit_prunes_far_particles(self):
        rec = {
            'index': 0, 'bone': 0, 'emit_rate': 100.0, 'emit_max': 100,
            'emit_speed': 10.0, 'lifespan': 5.0, 'emit_type': 4,
            'distance_limit': 2.0, 'rotation_flags': 0x4,
        }
        sim = particle_sim.Simulator([rec], seed=3)
        for _ in range(15):
            sim.advance(0.05)
        for p in sim.emitters[0].particles:
            x, y, z = p.position(sim.time)
            self.assertLessEqual(math.sqrt(x * x + y * y + z * z), 2.05)

    def test_simulate_init_prepump_populates_at_first_step(self):
        rec = {
            'index': 0, 'bone': 0, 'emit_rate': 30.0, 'emit_max': 50,
            'emit_speed': 1.0, 'lifespan': 1.0, 'flags': 0x4000000,
        }
        sim = particle_sim.Simulator([rec], seed=9)
        sim.advance(1.0 / 60.0)
        # Without pre-pump, 30 * (1/60) < 1 particle; with pre-pump we get steady-state cloud immediately
        self.assertGreater(len(sim.emitters[0].particles), 10)


if __name__ == '__main__':
    unittest.main()
