# -*- coding: utf-8 -*-
"""Export several models from one scene, as the Art Tools' Objects source does.

Every model in the scene becomes its own file, sharing a base name and a two digit
variation suffix: ``Tree_00.m3``, ``Tree_01.m3``, ...  The armature origin is the
pivot the game uses.
"""

import os

import bpy

from . import archive
from . import exporter


def m3_armatures(context=None):
    """Every armature in the scene that came from an .m3, sorted by name."""
    armatures = [obj for obj in bpy.data.objects
                 if obj.type == 'ARMATURE' and archive.has_source(obj)]
    armatures.sort(key=lambda obj: obj.name)
    return armatures


def variant_name(base, index):
    return f'{base}_{index:02d}.m3'


def export_variants(context, folder, base, armatures=None, validate_naming=False):
    """Write one file per model; returns [(path, size)]."""
    from ..core import object_naming
    models = list(armatures) if armatures is not None else m3_armatures(context)
    if not models:
        raise ValueError('场景里没有导入过的 M3 模型')
    if not base:
        raise ValueError('需要一个基础名称')

    os.makedirs(folder, exist_ok=True)
    written = []
    if validate_naming:
        valid = [arm for arm in models if object_naming.classify(arm.name, base)['valid']]
        if not valid:
            raise ValueError(f'没有符合 Objects 命名规则的模型（期望 {base}_00 / {base}_ACAC_00 / {base}_xtra*）')
        for armature in valid:
            path = os.path.join(folder, f'{armature.name}.m3')
            exporter.export_m3(context, armature, path)
            written.append((path, os.path.getsize(path)))
        return written
    for index, armature in enumerate(models):
        path = os.path.join(folder, variant_name(base, index))
        exporter.export_m3(context, armature, path)
        written.append((path, os.path.getsize(path)))
    return written
