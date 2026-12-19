# -*- coding: utf-8 -*-
"""Manage where textures are searched for, and apply found files to materials.

The importer can only check a short list of guesses.  This module keeps an ordered
list of search folders (like the Max importer's texture path tool), optionally walks
their sub folders, can copy what it finds into a project folder, and binds the result
back onto the material nodes so the export writes the new name.
"""

import os
import shutil

import bpy

from ..core import materials as core_materials


def preferences():
    from .. import addon_preferences
    return addon_preferences()


#: used by tests/scripts when the add-on has no preferences (not enabled)
_FALLBACK = {'paths': [], 'subfolders': True, 'copy_to': ''}


def _prefs_or_none():
    try:
        return preferences()
    except (AttributeError, KeyError, TypeError):
        return None


def path_entries():
    """[(path, enabled)] from the preferences, or the fallback list."""
    prefs = _prefs_or_none()
    if prefs is None:
        return list(_FALLBACK['paths'])
    entries = []
    for entry in getattr(prefs, 'texture_paths', ()):
        entries.append(((entry.path or '').strip(), bool(entry.enabled)))
    return entries


def managed_paths(only_enabled=True):
    """The ordered search folders, enabled ones first."""
    paths = []
    for path, enabled in path_entries():
        if not path:
            continue
        if only_enabled and not enabled:
            continue
        paths.append(path)
    return paths


def recursive():
    prefs = _prefs_or_none()
    if prefs is None:
        return bool(_FALLBACK['subfolders'])
    return bool(getattr(prefs, 'search_subfolders', True))


def copy_setting():
    prefs = _prefs_or_none()
    if prefs is None:
        return _FALLBACK['copy_to']
    return (getattr(prefs, 'copy_textures_to', '') or '').strip()


def set_copy_setting(path):
    prefs = _prefs_or_none()
    if prefs is None:
        _FALLBACK['copy_to'] = path or ''
    else:
        prefs.copy_textures_to = path or ''


def clear_paths():
    prefs = _prefs_or_none()
    if prefs is None:
        _FALLBACK['paths'] = []
        return
    prefs.texture_paths.clear()


def legacy_paths():
    prefs = _prefs_or_none()
    raw = getattr(prefs, 'texture_roots', '') if prefs is not None else ''
    return [part.strip() for part in (raw or '').split(';') if part.strip()]


def search_roots(model_dir):
    """Every folder worth trying, in order, with the sub folder flag."""
    deep = recursive()
    roots = []
    if model_dir:
        model = str(model_dir)
        roots.append((model, deep))
        roots.append((os.path.join(model, 'Textures'), deep))
        roots.append((os.path.join(model, 'Assets', 'Textures'), deep))
    for path in legacy_paths() + managed_paths():
        roots.append((path, deep))
    seen = set()
    unique = []
    for path, flag in roots:
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or not os.path.isdir(path):
            continue
        seen.add(key)
        unique.append((path, flag))
    return unique


def _match_case_insensitive_relpath(root, relative):
    """Resolve ``relative`` (POSIX slashes) inside ``root`` case-insensitively."""
    current = root
    for segment in [part for part in relative.split('/') if part and part != '.']:
        candidate = os.path.join(current, segment)
        if os.path.exists(candidate):
            current = candidate
            continue
        try:
            entries = os.listdir(current)
        except OSError:
            return None
        wanted = segment.casefold()
        hit = next((entry for entry in entries if entry.casefold() == wanted), None)
        if hit is None:
            return None
        current = os.path.join(current, hit)
    return current if os.path.isfile(current) else None


def find_texture(relative_path, model_dir, roots=None):
    """The first file matching the M3 relative path, or its base name."""
    name = os.path.basename((relative_path or '').replace('\\', '/'))
    if not name:
        return None
    relative = (relative_path or '').replace('\\', '/').lstrip('/')
    roots = roots if roots is not None else search_roots(model_dir)

    for root, recursive in roots:
        direct = os.path.join(root, *relative.split('/'))
        if os.path.isfile(direct):
            return direct
        if os.name != 'nt':
            ci_direct = _match_case_insensitive_relpath(root, relative)
            if ci_direct:
                return ci_direct
        flat = os.path.join(root, name)
        if os.path.isfile(flat):
            return flat
        if os.name != 'nt':
            ci_flat = _match_case_insensitive_relpath(root, name)
            if ci_flat:
                return ci_flat
        if recursive:
            found = _walk_for(root, name)
            if found:
                return found
    return None


def _walk_for(root, name):
    wanted = name.lower()
    for folder, _dirs, files in os.walk(root):
        for candidate in files:
            if candidate.lower() == wanted:
                return os.path.join(folder, candidate)
    return None


def copy_target(prefs=None):
    """Where found textures are copied to, or '' when copying is off."""
    folder = copy_setting() if prefs is None else (
        (getattr(prefs, 'copy_textures_to', '') or '').strip())
    if not folder:
        return ''
    return os.path.join(folder, 'Assets', 'Textures')


def apply(armature, model_dir=None, copy_to='', progress=None):
    """Search every missing texture and bind it; returns (bound, still_missing)."""
    from . import texture_fix

    prefs = _prefs_or_none()
    if model_dir is None:
        from . import archive
        info = archive.info(armature)
        model_dir = os.path.dirname(info['path']) if info else ''
    roots = search_roots(model_dir)
    if copy_to:
        target_dir = os.path.join(copy_to, 'Assets', 'Textures')
    else:
        target_dir = copy_target(prefs)
    if target_dir:
        os.makedirs(target_dir, exist_ok=True)

    bound = []
    pending = texture_fix.missing(armature)
    for index, record in enumerate(pending):
        if progress is not None:
            progress(index, len(pending), record['name'])
        found = find_texture(record['path'], model_dir, roots)
        if found is None:
            continue
        target = found
        if target_dir:
            target = os.path.join(target_dir, os.path.basename(found))
            try:
                if os.path.normcase(os.path.abspath(found)) != os.path.normcase(
                        os.path.abspath(target)):
                    shutil.copyfile(found, target)
            except OSError:
                target = found
        if texture_fix._bind_record(armature, record, target):
            bound.append((record, target))
    return bound, texture_fix.missing(armature)


def report(armature):
    """A readable line per missing texture with the folders that were tried."""
    from . import texture_fix

    prefs = preferences()
    lines = []
    for record in texture_fix.missing(armature):
        lines.append(f"{record['material']} / {record['slot']}: {record['name']}")
    if lines:
        lines.append('')
        lines.append('搜索路径：')
        for path, recursive in search_roots(''):
            lines.append(f'  {path}' + ('（含子目录）' if recursive else ''))
    return lines


def add_path(path):
    prefs = _prefs_or_none()
    if not path:
        return None
    if prefs is None:
        for existing, _enabled in _FALLBACK['paths']:
            if os.path.normcase(os.path.abspath(existing)) == os.path.normcase(
                    os.path.abspath(path)):
                return existing
        _FALLBACK['paths'].append((path, True))
        return path
    for entry in prefs.texture_paths:
        if os.path.normcase(os.path.abspath(entry.path)) == os.path.normcase(
                os.path.abspath(path)):
            entry.enabled = True
            return entry
    entry = prefs.texture_paths.add()
    entry.path = path
    entry.enabled = True
    return entry


def remove_path(index):
    prefs = _prefs_or_none()
    if prefs is None:
        if 0 <= index < len(_FALLBACK['paths']):
            _FALLBACK['paths'].pop(index)
            return True
        return False
    if not 0 <= index < len(prefs.texture_paths):
        return False
    prefs.texture_paths.remove(index)
    return True


def move_path(index, direction):
    prefs = _prefs_or_none()
    target = index + direction
    if prefs is None:
        paths = _FALLBACK['paths']
        if not (0 <= index < len(paths)) or not (0 <= target < len(paths)):
            return False
        paths[index], paths[target] = paths[target], paths[index]
        return True
    if not (0 <= index < len(prefs.texture_paths)):
        return False
    if not (0 <= target < len(prefs.texture_paths)):
        return False
    prefs.texture_paths.move(index, target)
    return True
