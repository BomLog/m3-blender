# -*- coding: utf-8 -*-
"""One end to end pass: import, edit everything, export, re-import, verify."""

import os
import tempfile
import unittest

import bpy
from mathutils import Euler

from blender_support import import_model, sample, setup

from sc2_m3.blender import (animations, attachments, authoring, event_edit,
                            materials as blender_materials, nodes)
from sc2_m3.core import behaviors as core_behaviors
from sc2_m3.core import materials as core_materials
from sc2_m3.core.document import M3Document


class TestEndToEnd(unittest.TestCase):

    def setUp(self):
        setup()

    def test_edits_survive_the_round_trip(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature

        # 1. material: rename and make it additive + two sided
        material = next(material for material in bpy.data.materials
                        if material.get(blender_materials.MATERIAL_INDEX_PROP)
                        is not None)
        material.name = 'e2e_material'
        material[blender_materials.BLEND_MODE_PROP] = 2
        material[blender_materials.FLAGS_PROP] = (
            int(material.get(blender_materials.FLAGS_PROP, 0))
            | blender_materials.FLAG_TWO_SIDED)

        # 2. attachment point: rename the first one and add a preset
        points = attachments.attachment_objects(armature)
        points[0].name = 'Ref_E2E'
        authoring.add_preset_attachment(bpy.context, armature, 'Ref_Head')

        # 3. animation: turn one bone and add an event
        for action in bpy.data.actions:
            if action.get(animations.CLIP_PROP) == 'Stand':
                animations.assign_action(armature, action)
                break
        bpy.context.scene.frame_set(10)
        bone = armature.pose.bones['BoneSpine02']
        bone.rotation_quaternion = Euler((0.4, 0.0, 0.0), 'XYZ').to_quaternion()
        bone.keyframe_insert('rotation_quaternion', frame=10)
        bpy.context.scene.frame_set(10)
        edited = bone.matrix_basis.copy()

        event_edit.add(bpy.context, armature, 'Stand', 'Evt_E2E',
                       armature.data.bones[0].name, 'payload', 250)

        # 4. a new light node
        nodes.add_light(bpy.context, armature, armature.data.bones[0].name,
                        intensity=4.5, name='LightE2E')

        folder = tempfile.mkdtemp(prefix='sc2m3_e2e_')
        out = os.path.join(folder, 'marine_e2e.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        # --- re-import and check every edit ---
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        for action in list(bpy.data.actions):
            bpy.data.actions.remove(action)
        armature = import_model(out)

        material = next((material for material in bpy.data.materials
                         if material.name == 'e2e_material'), None)
        self.assertIsNotNone(material, '材质改名应当保留')
        self.assertEqual(int(material.get(blender_materials.BLEND_MODE_PROP)), 2)
        self.assertTrue(int(material.get(blender_materials.FLAGS_PROP))
                        & blender_materials.FLAG_TWO_SIDED)

        names = [obj.name for obj in attachments.attachment_objects(armature)]
        self.assertIn('Ref_E2E', names, '附加点改名应当保留')
        self.assertIn('Ref_Head', names, '新增的预设附加点应当保留')

        for action in bpy.data.actions:
            if action.get(animations.CLIP_PROP) == 'Stand':
                animations.assign_action(armature, action)
                break
        bpy.context.scene.frame_set(10)
        reloaded = armature.pose.bones['BoneSpine02'].matrix_basis.copy()
        difference = max(abs(reloaded[row][column] - edited[row][column])
                         for row in range(4) for column in range(4))
        # the track is resampled at frame boundaries, so a fraction of a degree of
        # interpolation error is expected; a lost edit would be two orders larger
        self.assertLess(difference, 0.01, f'骨骼姿态变化 {difference:.4f}')

        doc = M3Document.load(out)
        events = [entry['name'] for entry in core_behaviors.read_events(doc)]
        self.assertIn('Evt_E2E', events, '新建的事件应当保留')

        lights = len(doc[doc.model.lights])
        self.assertGreaterEqual(lights, 2, '新建的灯光应当保留')

        records = core_materials.read_materials(doc)
        record = next((item for item in records
                       if item['name'] == 'e2e_material'), None)
        self.assertIsNotNone(record)
        self.assertEqual(record['blend_mode'], 2)


if __name__ == '__main__':
    unittest.main()
