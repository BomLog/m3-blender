# -*- coding: utf-8 -*-
"""Live update: re-export the model shortly after the scene changes.

The Art Tools' LiveUpdate Floater does the same thing for 3ds Max: edit the model and
the .m3 on disk follows.  Here a depsgraph handler marks the scene dirty and a timer
re-exports once the edits settle.
"""

import os

import bpy

STATE = {
    'enabled': False,
    'dirty': False,
    'armature': None,
    'path': '',
    'interval': 2.0,
    'exports': 0,
    'error': '',
}

TIMER = None


def _mark_dirty(scene=None, depsgraph=None):
    if STATE['enabled']:
        STATE['dirty'] = True


def _object_alive(obj):
    if obj is None:
        return False
    try:
        objects = getattr(bpy.data, 'objects', None)
        return objects is not None and objects.get(obj.name) is obj
    except ReferenceError:
        return False


def _tick():
    if not STATE['enabled']:
        return None
    if not STATE['dirty']:
        return STATE['interval']
    STATE['dirty'] = False
    armature = STATE['armature']
    if not _object_alive(armature):
        stop()
        return None
    try:
        from . import exporter
        exporter.export_m3(bpy.context, armature, STATE['path'])
        STATE['exports'] += 1
        STATE['error'] = ''
    except Exception as error:  # noqa: BLE001 - keep the timer alive, report it
        STATE['error'] = str(error)
    return STATE['interval']


def start(armature, path=None):
    """Begin watching ``armature`` and writing to ``path``."""
    global TIMER
    STATE['armature'] = armature
    STATE['path'] = path or STATE['path'] or _default_path(armature)
    STATE['enabled'] = True
    STATE['dirty'] = False
    STATE['exports'] = 0
    STATE['error'] = ''
    if _mark_dirty not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_mark_dirty)
    if TIMER is None or not bpy.app.timers.is_registered(_tick):
        TIMER = bpy.app.timers.register(_tick, first_interval=STATE['interval'])
    return STATE['path']


def stop():
    global TIMER
    STATE['enabled'] = False
    STATE['dirty'] = False
    STATE['armature'] = None
    if _mark_dirty in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_mark_dirty)
    if TIMER is not None and bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    TIMER = None


def is_running():
    return STATE['enabled']


def _default_path(armature):
    from . import archive
    info = archive.info(armature) or {}
    source = info.get('path') or ''
    if source:
        root, extension = os.path.splitext(source)
        return root + '_live' + (extension or '.m3')
    return os.path.join(bpy.path.abspath('//'), f'{armature.name}_live.m3')


def status():
    return {'enabled': STATE['enabled'], 'path': STATE['path'],
            'exports': STATE['exports'], 'error': STATE['error']}
