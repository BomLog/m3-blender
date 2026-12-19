# -*- coding: utf-8 -*-
"""Live update re-exports the model after a change."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import live_update


class TestLiveUpdate(unittest.TestCase):

    def setUp(self):
        setup()
        live_update.stop()

    def tearDown(self):
        live_update.stop()

    def test_change_triggers_an_export(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)

        folder = tempfile.mkdtemp(prefix='sc2m3_live_')
        out = os.path.join(folder, 'live.m3')
        live_update.start(armature, out)
        self.assertTrue(live_update.is_running())

        mesh = next(obj for obj in bpy.data.objects
                    if obj.type == 'MESH'
                    and any(modifier.type == 'ARMATURE'
                            for modifier in obj.modifiers))
        mesh.data.vertices[0].co.x += 0.05
        bpy.context.view_layer.update()
        self.assertTrue(live_update.STATE['dirty'], '改动应当标记为待更新')

        live_update._tick()
        self.assertTrue(os.path.exists(out))
        self.assertEqual(live_update.STATE['exports'], 1)
        self.assertEqual(live_update.STATE['error'], '')

    def test_stop_removes_the_handler(self):
        live_update.stop()
        self.assertFalse(live_update.is_running())
        self.assertNotIn(live_update._mark_dirty,
                         bpy.app.handlers.depsgraph_update_post)


if __name__ == '__main__':
    unittest.main()
