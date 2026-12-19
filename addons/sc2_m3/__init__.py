# -*- coding: utf-8 -*-
"""SC2 M3 — StarCraft II model import/export for Blender 5.2+.

Targets Blender 5.2+ (slotted actions, no Action.fcurves; verified on 5.2.3 LTS and 5.3.x).

The M3 binary core is ported from m3studio / m3addon, which is licensed under
the GNU General Public License v2.0 or later (GPL-2.0-or-later); see
core/structures.xml and NOTICE for original author credits. This add-on is
therefore distributed under GPL-2.0-or-later as well.
"""

ADDON_PACKAGE = __package__ or 'sc2_m3'

bl_info = {
    'name': 'SC2 M3',
    'author': 'm3-blender contributors',
    'version': (0, 5, 0),
    'blender': (5, 2, 0),
    'location': 'File > Import-Export, View3D > SC2 M3',
    'description': '星际争霸 2 模型（.m3 / .m3a）导入、转换、编辑与导出',
    'doc_url': 'https://github.com/BomLog/m3-blender',
    'tracker_url': 'https://github.com/BomLog/m3-blender/issues',
    'category': 'Import-Export',
}


def addon_entry(context=None):
    """Return the registered Addon entry regardless of legacy or Extension package name."""
    import bpy
    ctx = context if context is not None else bpy.context
    prefs = getattr(ctx, 'preferences', None)
    addons = getattr(prefs, 'addons', None)
    if addons is None:
        return None
    for key in (ADDON_PACKAGE, 'sc2_m3'):
        if key:
            entry = addons.get(key)
            if entry is not None:
                return entry
    return None


def addon_preferences(context=None):
    """Return the SC2M3Preferences instance if the add-on is enabled, else None."""
    entry = addon_entry(context)
    return getattr(entry, 'preferences', None) if entry is not None else None


from . import ui  # noqa: E402


def register():
    ui.register()


def unregister():
    ui.unregister()
