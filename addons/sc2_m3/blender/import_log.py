# -*- coding: utf-8 -*-
"""Keep a readable report of what the last import did."""

import time

import bpy

LOG_PROP = 'sc2_m3_import_log'


def write(armature, title, lines):
    """Store the report on the armature and in a Text datablock."""
    name = f'SC2M3_{title}'
    text = bpy.data.texts.get(name)
    if text is None:
        text = bpy.data.texts.new(name)
    else:
        text.clear()
    text.write('\n'.join(lines) + '\n')
    if armature is not None:
        armature[LOG_PROP] = name
    return text


def name_of(armature):
    value = armature.get(LOG_PROP) if armature is not None else None
    return str(value) if value else ''


def read(armature):
    """The report text, or an empty string."""
    name = name_of(armature)
    if not name:
        return ''
    text = bpy.data.texts.get(name)
    return '\n'.join(line.body for line in text.lines) if text else ''


class Timer:
    """Collects stage timings for the report."""

    def __init__(self):
        self.start = time.time()
        self.marks = []

    def mark(self, label):
        self.marks.append((label, time.time() - self.start))

    def summary(self):
        total = time.time() - self.start
        parts = [f'{label} {seconds:.2f}s' for label, seconds in self.marks]
        return f'耗时 {total:.2f}s（' + '，'.join(parts) + '）'
