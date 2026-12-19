# -*- coding: utf-8 -*-
"""Creating an event adds an EVNT key to the clip's sdev track."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import animations, event_edit
from sc2_m3.core import behaviors as core_behaviors
from sc2_m3.core.document import M3Document


class TestEventCreation(unittest.TestCase):

    def setUp(self):
        setup()

    def test_event_becomes_a_track_key(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature

        for action in bpy.data.actions:
            if action.get(animations.CLIP_PROP) == 'Stand':
                animations.assign_action(armature, action)
                break

        event_edit.add(bpy.context, armature, 'Stand', 'Evt_Test',
                       armature.data.bones[0].name, 'Payload', 100)

        folder = tempfile.mkdtemp(prefix='sc2m3_event_')
        out = os.path.join(folder, 'event.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        names = [entry['name'] for entry in core_behaviors.read_events(doc)]
        self.assertIn('Evt_Test', names)

        found = next(entry for entry in core_behaviors.read_events(doc)
                     if entry['name'] == 'Evt_Test')
        self.assertEqual(found['payload'], 'Payload')
        self.assertEqual(found['time'], 100)


if __name__ == '__main__':
    unittest.main()
