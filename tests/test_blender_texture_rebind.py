# -*- coding: utf-8 -*-
"""Missing textures are reported in the panel and can be re-bound."""

import os
import shutil
import tempfile
import unittest

import bpy

from blender_support import setup

from sc2_m3.blender import texture_fix
from sc2_m3.core.document import M3Document

SOURCE = r'docs/hyperion/hyperion.m3'


class TestTextureRebind(unittest.TestCase):

    def setUp(self):
        setup()
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)

    def test_missing_textures_are_listed_and_rebound(self):
        if not os.path.exists(SOURCE):
            self.skipTest('hyperion.m3 not built')

        folder = tempfile.mkdtemp(prefix='sc2m3_tex_')
        model = os.path.join(folder, 'hyperion.m3')
        shutil.copyfile(SOURCE, model)          # no Assets/Textures next to it

        getattr(bpy.ops.sc2_m3, 'import')(filepath=model)
        armature = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        pending = texture_fix.missing(armature)
        self.assertGreaterEqual(len(pending), 5, '这个模型应当有不少缺失贴图')
        self.assertTrue(all(record['material'] for record in pending))
        self.assertTrue(all(record['path'].startswith('Assets/Textures/')
                            for record in pending))

        # a replacement with a different name, so the export has to write it
        replacement = os.path.join(folder, 'hull_replacement.png')
        image = bpy.data.images.new('hull_replacement', 8, 8, alpha=True)
        image.pixels = [0.8, 0.5, 0.2, 1.0] * 64
        image.filepath_raw = replacement
        image.file_format = 'PNG'
        image.save()
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature

        target = pending[0]
        result = bpy.ops.sc2_m3.texture_rebind(index=0, filepath=replacement)
        self.assertEqual(result, {'FINISHED'})
        left = texture_fix.missing(armature)
        self.assertEqual(len(left), len(pending) - 1)
        self.assertNotIn(target['name'], [record['name'] for record in left])

        out = os.path.join(folder, 'rebound.m3')
        self.assertEqual(bpy.ops.sc2_m3.export(filepath=out), {'FINISHED'})
        doc = M3Document.load(out)
        paths = [layer['path']
                 for record in __import__('sc2_m3.core.materials',
                                          fromlist=['read_materials']
                                          ).read_materials(doc)
                 for layer in record['layers'].values()]
        self.assertTrue(any(path.endswith('hull_replacement.png')
                            for path in paths),
                        f'导出应当写入新贴图名，实际 {paths[:4]}')

    def test_report_lists_material_and_slot(self):
        if not os.path.exists(SOURCE):
            self.skipTest('hyperion.m3 not built')
        folder = tempfile.mkdtemp(prefix='sc2m3_tex2_')
        model = os.path.join(folder, 'hyperion.m3')
        shutil.copyfile(SOURCE, model)
        getattr(bpy.ops.sc2_m3, 'import')(filepath=model)
        armature = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
        lines = texture_fix.missing_report(armature)
        self.assertTrue(lines)
        self.assertIn('/', lines[0])
        self.assertIn('.dds', lines[0])


if __name__ == '__main__':
    unittest.main()
