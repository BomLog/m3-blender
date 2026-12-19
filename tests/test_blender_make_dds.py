# -*- coding: utf-8 -*-
"""Make DDS: a swapped PNG texture is written as DDS and referenced."""

import os
import tempfile
import unittest

import bpy

from blender_support import import_model, sample, setup

from sc2_m3.blender import dds_write
from sc2_m3.blender import materials as blender_materials
from sc2_m3.core import materials as core_materials
from sc2_m3.core.document import M3Document


class TestMakeDDS(unittest.TestCase):

    def setUp(self):
        setup()
        bpy.context.scene[dds_write.MAKE_DDS_PROP] = False

    def tearDown(self):
        bpy.context.scene[dds_write.MAKE_DDS_PROP] = False

    def test_swapped_texture_becomes_dds(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        folder = tempfile.mkdtemp(prefix='sc2m3_dds_')
        png = os.path.join(folder, 'swapped.png')
        image = bpy.data.images.new('swapped', 8, 8, alpha=True)
        image.pixels = [0.8, 0.2, 0.1, 1.0] * 64
        image.filepath_raw = png
        image.file_format = 'PNG'
        image.save()

        armature = import_model(path)
        bpy.context.view_layer.objects.active = armature
        material = next(m for m in bpy.data.materials
                        if m.get(blender_materials.MATERIAL_INDEX_PROP) is not None)
        node = next(node for node in material.node_tree.nodes
                    if node.bl_idname == 'ShaderNodeTexImage'
                    and node.label.endswith('[diff]'))
        node.image = image

        out = os.path.join(folder, 'dds.m3')
        bpy.context.scene[dds_write.MAKE_DDS_PROP] = True
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.export(filepath=out)

        target = os.path.splitext(png)[0] + '.dds'
        self.assertTrue(os.path.exists(target), '应当写出 DDS')
        with open(target, 'rb') as handle:
            magic = handle.read(4)
        self.assertEqual(magic, b'DDS ')

        doc = M3Document.load(out)
        paths = [layer['path']
                 for record in core_materials.read_materials(doc)
                 for layer in record['layers'].values()]
        self.assertTrue(any(path.lower().endswith('swapped.dds') for path in paths),
                        f'材质路径应当指向新 DDS，实际 {paths[:3]}')


if __name__ == '__main__':
    unittest.main()
