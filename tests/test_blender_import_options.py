# -*- coding: utf-8 -*-
"""Import options: module switches, offset, scale, smooth angle."""

import unittest

import bpy

from blender_support import sample, setup

HYPERION = r'docs/hyperion/hyperion.m3'


class TestImportOptions(unittest.TestCase):

    def setUp(self):
        setup()
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        import os
        if not os.path.exists(HYPERION):
            self.skipTest('hyperion.m3 不在')

    def _import(self, **options):
        return getattr(bpy.ops.sc2_m3, 'import')(filepath=HYPERION, **options)

    def test_modules_can_be_switched_off(self):
        self.assertEqual(self._import(import_effects=False,
                                      import_collision=False,
                                      import_events=False), {'FINISHED'})
        self.assertEqual(len([o for o in bpy.data.objects
                              if o.get('sc2_m3_hittest')]), 0)
        self.assertEqual(len([o for o in bpy.data.objects
                              if o.get('sc2_m3_behavior')]), 0)
        self.assertEqual(len([o for o in bpy.data.objects
                              if o.get('sc2_m3_effect')]), 0)

    def test_modules_are_imported_by_default(self):
        self.assertEqual(self._import(), {'FINISHED'})
        hittests = [o for o in bpy.data.objects if o.get('sc2_m3_hittest')]
        events = [o for o in bpy.data.objects if o.get('sc2_m3_behavior')]
        self.assertGreater(len(hittests), 0, '模型自带命中体积')
        self.assertGreater(len(events), 0, '模型自带事件')

    def test_offset_and_scale_are_applied(self):
        self.assertEqual(self._import(offset=(1.0, 2.0, 3.0), scale=2.0),
                         {'FINISHED'})
        armature = next(obj for obj in bpy.data.objects
                        if obj.type == 'ARMATURE')
        self.assertAlmostEqual(armature.location.x, 1.0, places=3)
        self.assertAlmostEqual(armature.location.z, 3.0, places=3)
        self.assertAlmostEqual(armature.scale.x, 2.0, places=3)


if __name__ == '__main__':
    unittest.main()
