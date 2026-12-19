# -*- coding: utf-8 -*-
"""Split export: write only the lights (or only the particles) of a model.

The Art Tools' Export Floater has "Split Lights" and "Split Particles" for exactly
this: a small .m3 with the light (or particle) records that can be swapped in while
iterating, instead of re-exporting the whole model.
"""

import os

from ..core.document import M3Document
from . import archive
from . import m3a_export

#: kind -> the model fields that should survive the split
KEEP_FIELDS = {
    'lights': ('lights', 'cameras', 'cameras_addon'),
    'particles': ('particle_systems', 'particle_copies', 'ribbons',
                  'projections', 'forces', 'warps'),
}

#: fields the split always keeps: bones, animation, names, materials
BASE_FIELDS = m3a_export.KEPT_FIELDS


def export_split(context, armature, kind, filepath, transaction=None):
    """Write an .m3 that carries only the requested node kind."""
    if kind not in KEEP_FIELDS:
        raise ValueError(f'未知的拆分类型：{kind}')
    from . import exporter
    if transaction is None:
        from .export_transaction import ExportTransaction
        with ExportTransaction() as transaction:
            return export_split(context,armature,kind,filepath,transaction)
    doc = exporter.prepare_document(context, armature,transaction)
    model = doc.model
    keep = set(KEEP_FIELDS[kind]) | set(BASE_FIELDS)

    stripped = []
    for field in m3a_export.STRIPPED_FIELDS:
        if field in keep:
            continue
        reference = getattr(model, field, None)
        if reference is None or not getattr(reference, 'entries', None):
            continue
        section = doc[reference]
        if section:
            stripped.append(field)
            section.content = []

    doc.prune_unreferenced()
    data = exporter.finish_document(context,armature,doc,filepath,transaction)
    return data, stripped
