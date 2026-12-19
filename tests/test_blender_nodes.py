# -*- coding: utf-8 -*-
"""Creating new nodes: a light and a camera end up in the exported model."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import nodes
from sc2_m3.core.document import M3Document


class TestNodeCreation(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')
        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        return armature

    def _export(self, armature):
        folder = tempfile.mkdtemp(prefix='sc2m3_nodes_')
        out = os.path.join(folder, 'nodes.m3')
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)
        return M3Document.load(out)

    def test_new_light_is_written(self):
        armature = self._import()
        doc_before = M3Document.load(sample('Marine.m3'))
        lights_before = len(doc_before[doc_before.model.lights])

        bone = armature.data.bones[0].name
        light = nodes.add_light(bpy.context, armature, bone,
                                intensity=3.5, name='LightNew01')
        self.assertIsNotNone(light)

        doc = self._export(armature)
        lights = doc[doc.model.lights]
        self.assertEqual(len(lights), lights_before + 1)
        entry = lights[-1]
        self.assertEqual(entry.shape, 1)
        self.assertAlmostEqual(entry.intensity.default, 3.5, places=3)

    def test_new_camera_creates_the_section(self):
        armature = self._import()
        doc_before = M3Document.load(sample('Marine.m3'))
        cameras_before = len(doc_before[doc_before.model.cameras]) \
            if doc_before.model.cameras.entries else 0

        bone = armature.data.bones[0].name
        camera = nodes.add_camera(bpy.context, armature, bone, fov=60.0,
                                  name='CameraNew01')
        self.assertIsNotNone(camera)

        doc = self._export(armature)
        cameras = doc[doc.model.cameras]
        self.assertEqual(len(cameras), cameras_before + 1)
        entry = cameras[-1]
        name = ''.join(chr(code) for code in doc[entry.name] if code)
        self.assertEqual(name, 'CameraNew01')
        self.assertAlmostEqual(entry.field_of_view.default, __import__('math').radians(60.0), places=5)

    def test_every_node_kind_is_written(self):
        armature = self._import()
        bone = armature.data.bones[0].name
        created = {}
        for kind in ('light', 'camera', 'force', 'projection', 'particle',
                     'ribbon'):
            created[kind] = nodes.add(bpy.context, armature, kind, bone)

        doc = self._export(armature)
        model = doc.model
        counts = {}
        for kind, field in nodes.SECTION_FIELD.items():
            reference = getattr(model, field)
            counts[kind] = len(doc[reference]) if getattr(reference, 'entries', 0) else 0
        for kind in created:
            self.assertGreaterEqual(counts[kind], 1,
                                    f'{kind} 应当写进 {nodes.SECTION_FIELD[kind]}')



if __name__ == '__main__':
    unittest.main()
