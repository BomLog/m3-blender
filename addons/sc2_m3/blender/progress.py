# -*- coding: utf-8 -*-
"""A progress bar for the long import / export runs.

Blender draws ``window_manager.progress_*`` in the status bar, and
``workspace.status_text_set`` puts the current stage next to it.  Both are no-ops in
background mode, so every call is guarded.
"""

import bpy

_state = {'active': False, 'workspace': None}


def begin(title=''):
    """Start the bar; safe to call when there is no window manager."""
    window_manager = getattr(bpy.context, 'window_manager', None)
    if window_manager is None:
        return
    try:
        window_manager.progress_begin(0, 100)
        _state['active'] = True
    except (AttributeError, RuntimeError):
        _state['active'] = False
    set_text(title)
    update(0.0, title)


def update(fraction, text=''):
    """Move the bar; ``fraction`` runs from 0 to 1."""
    fraction = max(0.0, min(1.0, float(fraction)))
    window_manager = getattr(bpy.context, 'window_manager', None)
    if _state['active'] and window_manager is not None:
        try:
            window_manager.progress_update(int(fraction * 100))
        except (AttributeError, RuntimeError):
            pass
    if text:
        set_text(text)


def step(fraction, text):
    update(fraction, text)


def end(text=''):
    window_manager = getattr(bpy.context, 'window_manager', None)
    if _state['active'] and window_manager is not None:
        try:
            window_manager.progress_end()
        except (AttributeError, RuntimeError):
            pass
    _state['active'] = False
    set_text(text)


def set_text(text):
    """Show a one line status message (no-op without a workspace)."""
    workspace = getattr(bpy.context, 'workspace', None)
    if workspace is None:
        _state['workspace'] = None
        return
    try:
        workspace.status_text_set(text or None)
    except (AttributeError, RuntimeError, TypeError):
        pass
