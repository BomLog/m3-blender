# -*- coding: utf-8 -*-
"""Texture search paths: ordered list, searching, copying to a folder."""

import os
import shutil
import tempfile
import unittest

import bpy

from blender_support import setup

from sc2_m3.blender import texture_fix, texture_paths

SOURCE = r'docs/hyperion/hyperion.m3'
TEXTURES = r'docs/hyperion/Assets/Textures'


class TestTexturePaths(unittest.TestCase):

    def setUp(self):
        setup()
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        self._backup = texture_paths.path_entries()
        texture_paths.clear_paths()
        texture_paths.set_copy_setting('')

    def tearDown(self):
        texture_paths.clear_paths()
        for path, _enabled in self._backup:
            texture_paths.add_path(path)
        texture_paths.set_copy_setting('')

    def _import_without_textures(self):
        folder = tempfile.mkdtemp(prefix='sc2m3_paths_')
        model = os.path.join(folder, 'hyperion.m3')
        shutil.copyfile(SOURCE, model)
        getattr(bpy.ops.sc2_m3, 'import')(filepath=model)
        armature = next(obj for obj in bpy.data.objects
                        if obj.type == 'ARMATURE')
        return armature, folder

    def test_managed_path_is_used_for_searching(self):
        if not os.path.exists(SOURCE):
            self.skipTest('hyperion.m3 不在')
        armature, _folder = self._import_without_textures()
        self.assertGreater(len(texture_fix.missing(armature)), 0)

        texture_paths.add_path(os.path.abspath(TEXTURES))

        bpy.context.view_layer.objects.active = armature
        armature.select_set(True)
        result = bpy.ops.sc2_m3.texture_search(copy_to='')
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(texture_fix.missing(armature), [])

    def test_paths_can_be_ordered_and_removed(self):
        texture_paths.add_path('C:/first')
        texture_paths.add_path('C:/second')
        self.assertTrue(texture_paths.move_path(1, -1))
        self.assertEqual([path for path, _enabled in texture_paths.path_entries()],
                         ['C:/second', 'C:/first'])
        self.assertTrue(texture_paths.remove_path(0))
        self.assertEqual([path for path, _enabled in texture_paths.path_entries()],
                         ['C:/first'])

    def test_found_textures_can_be_copied(self):
        if not os.path.exists(SOURCE):
            self.skipTest('hyperion.m3 不在')
        armature, _folder = self._import_without_textures()
        texture_paths.add_path(os.path.abspath(TEXTURES))

        copy_dir = tempfile.mkdtemp(prefix='sc2m3_copy_')
        bpy.context.view_layer.objects.active = armature
        armature.select_set(True)
        bpy.ops.sc2_m3.texture_search(copy_to=copy_dir)

        copied = os.path.join(copy_dir, 'Assets', 'Textures')
        self.assertTrue(os.path.isdir(copied))
        names = sorted(os.listdir(copied))
        self.assertGreaterEqual(len(names), 5, f'应当复制贴图，实际 {names}')
        self.assertTrue(any(name.lower().startswith('battlecruiser_diffuse')
                            for name in names))
        self.assertEqual(texture_fix.missing(armature), [])


if __name__ == '__main__':
    unittest.main()
