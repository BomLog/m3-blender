# -*- coding: utf-8 -*-
"""CASC extraction and the progress helper."""

import os
import unittest

import bpy

from blender_support import setup

from sc2_m3.blender import progress
from sc2_m3.core import casc

DLL_CANDIDATES = [
    *casc.candidate_dlls(),
    r'tests\.tmp\compare\M3_Import\CascLib_M3.dll',
]


def find_dll():
    for candidate in DLL_CANDIDATES:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


class TestProgress(unittest.TestCase):

    def setUp(self):
        setup()

    def test_progress_calls_do_not_raise(self):
        progress.begin('测试')
        progress.step(0.5, '一半')
        progress.step(1.5, '超范围')
        progress.end('完成')


class TestCasc(unittest.TestCase):

    def setUp(self):
        setup()

    def test_storage_lists_a_known_texture(self):
        dll = find_dll()
        if dll is None:
            self.skipTest('CascLib DLL 不可用')
        try:
            game = casc.locate_game()
        except casc.CascError:
            self.skipTest('找不到星际 2 安装目录')

        with casc.CascStorage(game, dll) as storage:
            found = storage.find('Glow_Red1.dds')
        self.assertIsNotNone(found)
        self.assertTrue(found.lower().endswith('glow_red1.dds'))

    def test_extract_writes_a_dds(self):
        dll = find_dll()
        if dll is None:
            self.skipTest('CascLib DLL 不可用')
        try:
            game = casc.locate_game()
        except casc.CascError:
            self.skipTest('找不到星际 2 安装目录')

        import tempfile
        target = os.path.join(tempfile.mkdtemp(prefix='sc2m3_casc_'),
                              'Glow_Red1.dds')
        with casc.CascStorage(game, dll) as storage:
            path = storage.extract_to('Glow_Red1.dds', target)
        self.assertIsNotNone(path)
        self.assertTrue(casc.dds_header_ok(path))
        self.assertGreater(os.path.getsize(path), 100)


if __name__ == '__main__':
    unittest.main()
