# -*- coding: utf-8 -*-
"""Export an animation-only file (.m3a), as the Art Tools' Export Floater does.

An ``.m3a`` carries the same bones, sequences and key frames as the model it belongs
to, but no geometry: the game loads it on top of a model and drives any track whose
object and track names match.
"""

from ..core.document import M3Document
from . import archive

#: model fields that describe geometry, effects or behaviours (not animation)
STRIPPED_FIELDS = (
    'vertices', 'divisions', 'bone_lookup', 'hittests', 'attachment_volumes',
    'attachment_volumes_addon0', 'attachment_volumes_addon1', 'lights',
    'particles', 'particle_systems', 'particle_copies', 'ribbons', 'projections',
    'forces', 'warps', 'billboards', 'shadow_boxes', 'physics_rigidbodies',
    'physics_constraints', 'physics_joints', 'physics_cloths', 'ik_two_joints',
    'ik_ccd', 'ik_joints', 'one_bone_solvers', 'turret_parts', 'turrets',
    'view_volumes', 'tmd_data', 'attachment_points', 'attachment_points_addon',
)

#: model fields that must survive: animation and the naming the tracks refer to
KEPT_FIELDS = (
    'sequences', 'sequence_transformation_groups',
    'sequence_transformation_collections', 'bones', 'material_references',
    'materials_standard', 'materials_displacement', 'materials_composite',
    'materials_terrain', 'materials_volume', 'materials_creep',
    'materials_volumenoise', 'materials_reflection', 'materials_lensflare',
    'materials_buffer', 'cameras', 'cameras_addon', 'model_name',
)


def export_m3a(context, armature, filepath, transaction=None):
    """Write the model's animation as a standalone .m3a."""
    from . import exporter
    if transaction is None:
        from .export_transaction import ExportTransaction
        with ExportTransaction() as transaction:
            return export_m3a(context,armature,filepath,transaction)
    doc = exporter.prepare_document(context, armature,transaction)
    model = doc.model

    stripped = []
    for field in STRIPPED_FIELDS:
        reference = getattr(model, field, None)
        if reference is None or not getattr(reference, 'entries', None):
            continue
        section = doc[reference]
        if section:
            stripped.append((field, len(section)))
            section.content = []

    doc.share_animation_samples()
    data = exporter.finish_document(context,armature,doc,filepath,transaction)
    return data, stripped


def export_multi_m3a(context, armature, directory, base_name=None, transaction=None):
    """Export one standalone <base>_<clip>.m3a per enabled clip (Art Tools §16.6 MultiAnim)."""
    import os, re
    from pathlib import Path
    from . import animation_sets, exporter
    from ..core import animations as core_animations

    if transaction is None:
        from .export_transaction import ExportTransaction
        with ExportTransaction() as transaction:
            return export_multi_m3a(context, armature, directory, base_name, transaction)

    import bpy as _bpy
    folder = Path(_bpy.path.abspath(str(directory)))
    folder.mkdir(parents=True, exist_ok=True)
    base = (base_name or armature.name or 'Model').strip()

    doc = exporter.prepare_document(context, armature, transaction)
    animation_sets.apply(doc, armature)
    clips = core_animations.read_clips(doc)
    if not clips:
        raise ValueError('该模型没有可导出的动画片段')

    # Strip geometry/effects once on the shared base bytes, then keep one clip per file.
    model = doc.model
    for field in STRIPPED_FIELDS:
        reference = getattr(model, field, None)
        if reference is None or not getattr(reference, 'entries', None):
            continue
        section = doc[reference]
        if section:
            section.content = []
    base_bytes = doc.to_bytes()

    outputs = []
    from . import export_settings
    for clip in clips:
        single = M3Document.load_bytes(base_bytes)
        animation_sets.filter_document(single, {clip.name})
        single.share_animation_samples()
        safe_clip = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', clip.name).strip() or 'Anim'
        out_path = str(folder / f'{base}_{safe_clip}.m3a')
        exporter.write_document(single, out_path, transaction)
        export_settings.commit(out_path, scene=context.scene, textures=(), transaction=transaction)
        outputs.append(out_path)
    return outputs
