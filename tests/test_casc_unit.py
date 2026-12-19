# -*- coding: utf-8 -*-
"""Pure-Python unit tests for CASC boundary checks and path matching."""

import ctypes
import unittest

from _bootstrap import load_core

core = load_core()
casc = core.casc


class _FakeCascLib:
    """Stub CascLib C API for boundary testing without an actual game archive."""

    def __init__(self, reported_size=0, reported_high=0, files=()):
        self.reported_size = reported_size
        self.reported_high = reported_high
        self.files = list(files)
        self._cursor = 0
        self.closed_files = 0
        self.closed_finds = 0

    def CascOpenFile(self, _storage, path_bytes, _locale, _flags, handle_ptr):
        target = path_bytes.decode("utf-8").replace("/", "\\").casefold()
        for entry in self.files:
            if entry.replace("/", "\\").casefold() == target:
                ctypes.cast(handle_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = 0x1234
                return True
        if not self.files:
            ctypes.cast(handle_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = 0x1234
            return True
        return False

    def CascGetFileSize(self, _file_handle, high_ptr):
        ctypes.cast(high_ptr, ctypes.POINTER(ctypes.c_uint32))[0] = self.reported_high
        return self.reported_size

    def CascReadFile(self, _file_handle, buf, size, read_ptr):
        payload = b"DDS " + b"\x00" * max(0, size - 4)
        ctypes.memmove(buf, payload, size)
        ctypes.cast(read_ptr, ctypes.POINTER(ctypes.c_uint32))[0] = size
        return True

    def CascCloseFile(self, _file_handle):
        self.closed_files += 1
        return True

    def CascFindFirstFile(self, _storage, _mask, buf, _listfile):
        self._cursor = 0
        if not self.files:
            return ctypes.c_void_p(-1).value
        encoded = self.files[0].encode("latin-1") + b"\x00"
        ctypes.memmove(buf, encoded, len(encoded))
        return 0x5678

    def CascFindNextFile(self, _handle, buf):
        self._cursor += 1
        if self._cursor >= len(self.files):
            return False
        encoded = self.files[self._cursor].encode("latin-1") + b"\x00"
        ctypes.memmove(buf, encoded, len(encoded))
        return True

    def CascFindClose(self, _handle):
        self.closed_finds += 1
        return True


def _make_stub_storage(lib):
    storage = casc.CascStorage.__new__(casc.CascStorage)
    storage.game_dir = "dummy"
    storage.library = lib
    storage.handle = ctypes.c_void_p(0x9999)
    return storage


class TestCascBoundaries(unittest.TestCase):

    def test_invalid_file_size_sentinel_does_not_allocate_4gb(self):
        lib = _FakeCascLib(reported_size=casc.CASC_INVALID_SIZE, reported_high=0)
        storage = _make_stub_storage(lib)
        self.assertIsNone(storage.read(r"Assets\Textures\bad.dds"))
        self.assertEqual(lib.closed_files, 1)

    def test_oversized_64bit_file_is_rejected_cleanly(self):
        lib = _FakeCascLib(reported_size=128, reported_high=1)
        storage = _make_stub_storage(lib)
        self.assertIsNone(storage.read(r"Assets\Textures\huge.dds"))
        self.assertEqual(lib.closed_files, 1)

    def test_valid_file_reads_expected_bytes(self):
        lib = _FakeCascLib(reported_size=16, reported_high=0)
        storage = _make_stub_storage(lib)
        data = storage.read(r"Assets\Textures\ok.dds")
        self.assertEqual(data, b"DDS " + b"\x00" * 12)
        self.assertEqual(lib.closed_files, 1)

    def test_find_skips_substring_prefix_collisions(self):
        lib = _FakeCascLib(files=[
            r"Mods\Core.SC2Mod\Base.SC2Assets\Assets\Textures\DarkZealot_Diffuse.dds",
            r"Mods\Liberty.SC2Mod\Base.SC2Assets\Assets\Textures\Zealot_Diffuse.dds",
        ])
        storage = _make_stub_storage(lib)
        found = storage.find("Zealot_Diffuse.dds")
        self.assertEqual(
            found,
            r"Mods\Liberty.SC2Mod\Base.SC2Assets\Assets\Textures\Zealot_Diffuse.dds",
        )
        self.assertEqual(lib.closed_finds, 1)

    def test_find_matches_relative_path_suffix(self):
        lib = _FakeCascLib(files=[
            r"Mods\Custom.SC2Mod\Assets\Units\Other\Marine.m3",
            r"Mods\Liberty.SC2Mod\Base.SC2Assets\Assets\Units\Terran\Marine\Marine.m3",
        ])
        storage = _make_stub_storage(lib)
        # Force wildcard walk by passing a sub-path that isn't an exact archive root path
        found = storage.find("Assets/Units/Terran/Marine/Marine.m3")
        self.assertEqual(
            found,
            r"Mods\Liberty.SC2Mod\Base.SC2Assets\Assets\Units\Terran\Marine\Marine.m3",
        )


if __name__ == "__main__":
    unittest.main()
