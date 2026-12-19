# -*- coding: utf-8 -*-
"""Regression tests for SC2 5.0.15 runtime invariants in sc2_m3."""
import unittest

from _support import M3Document, core

model_builder = core.model_builder


class TestSC25015Invariants(unittest.TestCase):
    def test_attachments_populate_attachment_points_addon(self):
        bones = [{
            'name': 'Root',
            'parent': -1,
            'location': (0.0, 0.0, 0.0),
            'rotation': (1.0, 0.0, 0.0, 0.0),
            'scale': (1.0, 1.0, 1.0),
            'matrix': [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
        }]
        attachments = [
            {'name': 'Ref_Origin', 'bone': 0},
            {'name': 'Ref_Center', 'bone': 0},
        ]
        doc = model_builder.build('AttTest', bones, [], [], attachments=attachments, version=29)
        reloaded = M3Document.load_bytes(doc.to_bytes())
        atts = reloaded[reloaded.model.attachment_points]
        addon = list(reloaded[reloaded.model.attachment_points_addon])
        self.assertEqual(len(atts), 2)
        self.assertEqual(addon, [65535, 65535])

    def test_zero_region_vfx_model_has_default_msec(self):
        bones = [{
            'name': 'Root',
            'parent': -1,
            'location': (0.0, 0.0, 0.0),
            'rotation': (1.0, 0.0, 0.0, 0.0),
            'scale': (1.0, 1.0, 1.0),
            'matrix': [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
        }]
        doc = model_builder.build('PureVFX', bones, [], [], version=29)
        reloaded = M3Document.load_bytes(doc.to_bytes())
        div = reloaded[reloaded.model.divisions][0]
        self.assertGreaterEqual(len(reloaded[div.msec]), 1)

    def test_mat_v20_bit4_normal_blend_populates_factor_array(self):
        bones = [{
            'name': 'Root',
            'parent': -1,
            'location': (0.0, 0.0, 0.0),
            'rotation': (1.0, 0.0, 0.0, 0.0),
            'scale': (1.0, 1.0, 1.0),
            'matrix': [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
        }]
        mats = [{
            'name': 'Flag0x4Guard',
            'flags': 0x800040F4,  # bit 0x4 set
            'additional_flags': 0x0D,
            'depth_blend_falloff': 0.2,
            'blend_mode': 3,
        }]
        doc = model_builder.build('MatGuard', bones, mats, [], version=29)
        reloaded = M3Document.load_bytes(doc.to_bytes())
        mt = reloaded[reloaded.model.materials_standard][0]
        self.assertEqual(mt.additional_flags, 0x0D)
        self.assertEqual(len(reloaded[mt.normal_blend_mask_factor]), 8)


if __name__ == '__main__':
    unittest.main()
