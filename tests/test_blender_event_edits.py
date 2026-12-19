# -*- coding: utf-8 -*-
"""Event records can be renamed and deleted before export."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import event_edit
from sc2_m3.core import behaviors as core_behaviors
from sc2_m3.core.document import M3Document


def names(path):
    return [entry['name'] for entry in
            core_behaviors.read_events(M3Document.load(path))]


class TestEventEdits(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        return armature

    def _export(self, armature, name):
        folder = tempfile.mkdtemp(prefix='sc2m3_eedit_')
        out = os.path.join(folder, name)
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)
        return out

    def test_rename(self):
        armature = self._import()
        self.assertIn('Evt_SeqEnd', names(sample('Marine.m3')))
        event_edit.queue_rename(armature, 'Evt_SeqEnd', 'Evt_End')
        out = self._export(armature, 'renamed.m3')
        exported = names(out)
        self.assertIn('Evt_End', exported)
        self.assertNotIn('Evt_SeqEnd', exported)

    def test_delete(self):
        armature = self._import()
        event_edit.queue_delete(armature, 'Evt_SeqEnd')
        out = self._export(armature, 'deleted.m3')
        self.assertEqual(len(names(out)), 0, '事件应当被删空')

    def test_combine_keeps_one_per_track(self):
        armature = self._import()
        event_edit.set_combine(armature, True)
        out = self._export(armature, 'combined.m3')
        # Marine has one sequence-end event per clip, so nothing should disappear
        self.assertEqual(len(names(out)), len(names(sample('Marine.m3'))))


if __name__ == '__main__':
    unittest.main()
