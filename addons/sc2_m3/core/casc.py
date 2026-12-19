# -*- coding: utf-8 -*-
"""Read game files out of StarCraft II's CASC storage.

The importer can only find textures that exist on disk, and most SC2 textures live
inside the game's CASC archives.  CascLib is the standard way to read them; the Max
importer ships a copy, and any CascLib build with the C API works here too.

The DLL is not bundled: point ``casc_dll`` at a CascLib build (or set the
``SC2M3_CASCLIB`` environment variable) and ``game_dir`` at the install folder.
"""

import ctypes
import glob
import os
import struct

DLL_ENV = 'SC2M3_CASCLIB'
GAME_ENV = 'SC2M3_GAME_DIR'

MAX_PATH = 260
FIND_BUFFER = 4096
CASC_INVALID_SIZE = 0xFFFFFFFF


class CascError(Exception):
    """Raised when CascLib or the storage cannot be used."""


def candidate_dlls():
    """Places to look for a CascLib shared library, most specific first."""
    candidates = []
    for variable in (DLL_ENV, 'SC2M3_CASCLIB_PATH'):
        value = os.environ.get(variable)
        if value:
            candidates.append(value)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for filename in (
        'CascLib.dll',
        'CascLib_M3.dll',
        'libcasclib.dylib',
        'libCascLib.dylib',
        'libcasclib.so',
        'libCascLib.so',
    ):
        candidates.append(os.path.join(here, 'vendor', filename))
    return candidates


def candidate_games():
    """Common StarCraft II install locations across Windows, macOS, and Wine."""
    candidates = []
    value = os.environ.get(GAME_ENV)
    if value:
        candidates.append(value)
    if os.name == 'nt':
        for drive in ('C:', 'D:', 'E:', 'F:'):
            candidates.extend([
                f'{drive}\\StarCraft II',
                f'{drive}\\Program Files (x86)\\StarCraft II',
                f'{drive}\\Program Files\\StarCraft II',
                f'{drive}\\Games\\StarCraft II',
            ])
            candidates.extend(glob.glob(f'{drive}\\steam\\steamapps\\common\\StarCraft II'))
            candidates.extend(glob.glob(f'{drive}\\SteamLibrary\\steamapps\\common\\StarCraft II'))
    else:
        home = os.path.expanduser('~')
        candidates.extend([
            '/Applications/StarCraft II',
            os.path.join(home, 'Applications', 'StarCraft II'),
            os.path.join(home, 'Games', 'starcraft-ii', 'drive_c', 'Program Files (x86)', 'StarCraft II'),
            os.path.join(home, '.wine', 'drive_c', 'Program Files (x86)', 'StarCraft II'),
        ])
    return [path for path in candidates if os.path.isdir(path)]


def locate_dll(explicit=''):
    for path in ([explicit] if explicit else []) + candidate_dlls():
        if path and os.path.isfile(path):
            return path
    raise CascError('找不到 CascLib.dll：请在插件偏好设置里指定路径')


def locate_game(explicit=''):
    for path in ([explicit] if explicit else []) + candidate_games():
        if path and os.path.isfile(os.path.join(path, '.build.info')):
            return path
    raise CascError('找不到星际 2 安装目录（需要包含 .build.info）')


class CascStorage:
    """A thin wrapper around CascLib's C API."""

    def __init__(self, game_dir, dll_path):
        self.game_dir = game_dir
        loader = getattr(ctypes, 'WinDLL', None)
        try:
            if loader is not None:
                self.library = loader(dll_path, use_last_error=True)
            else:
                self.library = ctypes.CDLL(dll_path, use_errno=True)
        except (OSError, AttributeError) as error:
            raise CascError(f'加载 {os.path.basename(dll_path)} 失败：{error}') from error
        self._bind()
        self.handle = ctypes.c_void_p()
        errors = []
        # CascLib's LPCTSTR depends on whether the library was built with UNICODE (Windows)
        # or narrow UTF-8 char* (POSIX / ANSI Windows builds).
        utf8_bytes = game_dir.encode('utf-8')
        narrow_buf = ctypes.create_string_buffer(utf8_bytes, (len(utf8_bytes) + 2) * 2)
        paths = ((ctypes.create_unicode_buffer(game_dir), narrow_buf)
                 if os.name == 'nt' else (narrow_buf,))
        for path in paths:
            if self.library.CascOpenStorage(path, 0xFFFFFFFF, ctypes.byref(self.handle)):
                break
            err = ctypes.get_last_error() if hasattr(ctypes, 'get_last_error') else ctypes.get_errno()
            errors.append(err)
        else:
            raise CascError(
                f'打不开 CASC 存储：{game_dir}；库={dll_path}；'
                f'错误码：{errors}')

    def _bind(self):
        lib = self.library
        lib.CascOpenStorage.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
                                        ctypes.POINTER(ctypes.c_void_p)]
        lib.CascOpenStorage.restype = ctypes.c_bool
        lib.CascCloseStorage.argtypes = [ctypes.c_void_p]
        lib.CascCloseStorage.restype = ctypes.c_bool
        lib.CascOpenFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                     ctypes.c_uint32, ctypes.c_uint32,
                                     ctypes.POINTER(ctypes.c_void_p)]
        lib.CascOpenFile.restype = ctypes.c_bool
        lib.CascReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        lib.CascReadFile.restype = ctypes.c_bool
        lib.CascGetFileSize.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        lib.CascGetFileSize.restype = ctypes.c_uint32
        lib.CascCloseFile.argtypes = [ctypes.c_void_p]
        lib.CascCloseFile.restype = ctypes.c_bool
        lib.CascFindFirstFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                          ctypes.c_void_p, ctypes.c_char_p]
        lib.CascFindFirstFile.restype = ctypes.c_void_p
        lib.CascFindNextFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.CascFindNextFile.restype = ctypes.c_bool
        if hasattr(lib, 'CascFindClose'):
            lib.CascFindClose.argtypes = [ctypes.c_void_p]
            lib.CascFindClose.restype = ctypes.c_bool

    def close(self):
        if self.handle:
            self.library.CascCloseStorage(self.handle)
            self.handle = ctypes.c_void_p()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    @staticmethod
    def _matches_query(found_path, query):
        """Ensure ``*name`` wildcard hits match on a path boundary, not a substring."""
        norm_found = found_path.replace('\\', '/').lstrip('/').casefold()
        norm_query = query.replace('\\', '/').lstrip('/').casefold()
        if not norm_found or not norm_query:
            return False
        if '/' in norm_query:
            return norm_found == norm_query or norm_found.endswith('/' + norm_query)
        base = norm_found.rsplit('/', 1)[-1]
        return base == norm_query

    def find(self, name):
        """The storage path of a file, searched by relative path or exact base name."""
        clean = (name or '').strip()
        if not clean:
            return None
        # Direct open check first when a full archive path is supplied
        if '\\' in clean or '/' in clean:
            probe = clean.replace('/', '\\')
            file_handle = ctypes.c_void_p()
            if self.library.CascOpenFile(self.handle, probe.encode('utf-8'), 0, 0,
                                         ctypes.byref(file_handle)):
                self.library.CascCloseFile(file_handle)
                return probe
        base_name = clean.replace('\\', '/').rsplit('/', 1)[-1]
        buffer = ctypes.create_string_buffer(FIND_BUFFER)
        mask = f'*{base_name}'.encode('utf-8')
        handle = self.library.CascFindFirstFile(self.handle, mask, buffer, None)
        if not handle or handle == ctypes.c_void_p(-1).value:
            return None
        fallback = None
        try:
            while True:
                found = buffer.raw.split(b'\0', 1)[0].decode('latin-1')
                if found:
                    if self._matches_query(found, clean):
                        return found
                    if fallback is None and self._matches_query(found, base_name):
                        fallback = found
                ctypes.memset(buffer, 0, FIND_BUFFER)
                if not self.library.CascFindNextFile(handle, buffer):
                    break
        finally:
            if hasattr(self.library, 'CascFindClose'):
                self.library.CascFindClose(handle)
        return fallback

    def read(self, storage_path):
        """The bytes of a storage file, or None when it cannot be opened."""
        file_handle = ctypes.c_void_p()
        if not self.library.CascOpenFile(self.handle,
                                         storage_path.encode('utf-8'), 0, 0,
                                         ctypes.byref(file_handle)):
            return None
        try:
            high = ctypes.c_uint32(0)
            size = self.library.CascGetFileSize(file_handle, ctypes.byref(high))
            if not size or size == CASC_INVALID_SIZE or high.value != 0:
                return None
            buffer = ctypes.create_string_buffer(size)
            read = ctypes.c_uint32(0)
            if not self.library.CascReadFile(file_handle, buffer, size,
                                             ctypes.byref(read)):
                return None
            return buffer.raw[:read.value]
        finally:
            self.library.CascCloseFile(file_handle)

    def extract_to(self, name, target):
        """Write the file called ``name`` to ``target``; returns the path or None."""
        storage_path = self.find(name)
        if storage_path is None:
            return None
        data = self.read(storage_path)
        if not data:
            return None
        folder = os.path.dirname(target)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(target, 'wb') as handle:
            handle.write(data)
        return target


def dds_header_ok(path):
    """Cheap sanity check for a DDS file written from the storage."""
    try:
        with open(path, 'rb') as handle:
            head = handle.read(4)
    except OSError:
        return False
    return head == b'DDS '
