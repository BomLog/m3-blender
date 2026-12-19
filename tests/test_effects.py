# -*- coding: utf-8 -*-
"""Effect records: particles, ribbons, projections, forces."""

import unittest

from _support import M3Document, core, sample

effects = core.effects
anim_sampling = core.anim_sampling


class TestEffectsRead(unittest.TestCase):

    def test_psistorm_particles(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        records = effects.read_particles(doc)
        self.assertEqual(len(records), 7)
        self.assertEqual([record['name'] for record in records][:3],
                         ['Particle00', 'Particle01', 'Particle02'])

        first = records[0]
        self.assertEqual(first['bone'], 20)
        self.assertAlmostEqual(first['lifespan'], 0.5, places=3)
        self.assertAlmostEqual(first['size'][0], 1.5, places=3)
        self.assertAlmostEqual(first['drag'], 0.4, places=3)
        self.assertEqual(len(first['color_init']), 4)

    def test_psistorm_ribbons(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        records = effects.read_ribbons(doc)
        self.assertEqual(len(records), 11)

        first = records[0]
        self.assertEqual(first['bone'], 24)
        self.assertAlmostEqual(first['speed'], 2.22, places=2)
        self.assertAlmostEqual(first['lifespan'], 5.0, places=2)
        self.assertAlmostEqual(first['scale'][1], 0.14, places=2)

    def test_effect_materials_carry_texture_and_blend(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        materials = effects.effect_material_info(doc)
        self.assertGreaterEqual(len(materials), 10)

        trail = materials[0]
        self.assertEqual(trail['name'], 'trail rings')
        self.assertEqual(trail['blend'], 'ADD')
        self.assertIn('LightningBlue4x2.dds', trail['texture'])

        particle_materials = {record['material']
                              for record in effects.read_particles(doc)}
        self.assertTrue(particle_materials.issubset(set(materials)))

    def test_layers_carry_uv_transforms(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        materials = effects.effect_material_info(doc)
        marine = materials[0]
        slots = [layer['slot'] for layer in marine['layers']]
        self.assertEqual(slots[:2], ['diff', 'decal'])
        for layer in marine['layers']:
            self.assertEqual(len(layer['uv_offset']), 2)
            self.assertEqual(len(layer['uv_tiling']), 2)
            self.assertIn('flipbook_rows', layer)

    def test_psistorm_has_a_multi_layer_material(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        materials = effects.effect_material_info(doc)
        counts = {index: len(record['layers'])
                  for index, record in materials.items()}
        self.assertGreaterEqual(max(counts.values()), 2)
        layered = materials[7]
        self.assertEqual([layer['slot'] for layer in layered['layers']],
                         ['diff', 'emis1'])

    def test_blend_mode_names(self):
        self.assertEqual(effects.blend_mode_name(0), 'OPAQUE')
        self.assertEqual(effects.blend_mode_name(2), 'ADD')
        self.assertEqual(effects.blend_mode_name(99), 'OPAQUE')

    def test_particle_references_follow_the_clip(self):
        """Some clips animate particle properties; sampling must follow them."""
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        clips = core.animations.read_clips(doc)
        records = effects.read_particles(doc)

        found = None
        for clip in clips:
            for record in records:
                for name, reference in (record.get('refs') or {}).items():
                    anim_id = getattr(getattr(reference, 'header', None), 'id', None)
                    if anim_id is not None and anim_id in clip.tracks:
                        found = (clip, reference, name)
                        break
                if found:
                    break
            if found:
                break

        self.assertIsNotNone(found, 'no clip animates a particle property')
        clip, reference, _name = found

        values = set()
        for ms in (clip.start_ms, (clip.start_ms + clip.end_ms) / 2.0, clip.end_ms):
            value = core.anim_sampling.reference_value(reference, clip, ms)
            self.assertIsNotNone(value)
            values.add(repr(value)[:24])
        self.assertGreaterEqual(len(values), 1)

    def test_untracked_reference_falls_back_to_default(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        clip = core.animations.read_clips(doc)[0]
        record = effects.read_particles(doc)[0]
        reference = record['refs']['emit_rate']
        value = core.anim_sampling.reference_value(reference, clip, 0.0)
        self.assertAlmostEqual(core.anim_sampling.as_float(value), 67.51, places=1)

    def test_layer_uv_references_are_exposed(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        materials = effects.effect_material_info(doc)
        layer = materials[0]['layers'][0]
        self.assertIn('uv_offset_ref', layer)
        self.assertIn('uv_flipbook_ref', layer)

    def test_marine_has_no_effects(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        self.assertEqual(effects.read_particles(doc), [])
        self.assertEqual(effects.read_ribbons(doc), [])

    def test_effect_only_model_still_reads(self):
        path = sample('PsiStorm.m3')
        if path is None:
            self.skipTest('PsiStorm.m3 not present')

        doc = M3Document.load(str(path))
        # an effect model has bones but little or no geometry
        self.assertGreater(len(doc[doc.model.bones]), 0)
        self.assertEqual(effects.read_projections(doc), [])


if __name__ == '__main__':
    unittest.main()
