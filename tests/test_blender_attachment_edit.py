# -*- coding: utf-8 -*-
"""Attachment point editing survives an export."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import attachments
from sc2_m3.core import attachments as core_attachments
from sc2_m3.core.document import M3Document


class TestAttachmentEdit(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        return armature

    def test_add_rename_remove_round_trip(self):
        armature = self._import()
        before = attachments.attachment_objects(armature)
        self.assertGreater(len(before), 2)

        armature.data.bones.active = armature.data.bones[5]
        bpy.ops.sc2_m3.attachment_add(name='Ref_Test')
        added = bpy.data.objects.get('Ref_Test')
        self.assertIsNotNone(added)
        self.assertEqual(added.parent_bone, armature.data.bones[5].name)

        before[0].name = 'Ref_Renamed'
        victim = before[-1].name
        bpy.context.view_layer.objects.active = bpy.data.objects[victim]
        bpy.ops.sc2_m3.attachment_remove()

        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        folder = tempfile.mkdtemp(prefix='sc2m3_att_')
        out = os.path.join(folder, 'attachments.m3')
        bpy.ops.sc2_m3.export(filepath=out)

        doc = M3Document.load(out)
        names = [record['name']
                 for record in core_attachments.read_attachments(doc)]
        self.assertIn('Ref_Renamed', names)
        self.assertIn('Ref_Test', names)
        self.assertNotIn(victim, names)


if __name__ == '__main__':
    unittest.main()
