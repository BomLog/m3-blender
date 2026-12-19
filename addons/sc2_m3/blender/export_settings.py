# -*- coding: utf-8 -*-
"""Export options: animation compression and a commit folder.

The Art Tools' Export Floater exposes an animation quality (which is really how much
the keys are thinned), a commit build path, and bone reduction.  Here the thinning is
a tolerance over the resampled tracks, and unused bones are reported rather than
removed because every bone index is referenced by skin weights, attachments and
animation tracks.
"""

import os
import shutil

import bpy

from ..core import animations as core_animations

#: scene properties the exporter reads
TOLERANCE_PROP = 'sc2_m3_anim_tolerance'
COMMIT_PROP = 'sc2_m3_commit_path'
REDUCE_PROP = 'sc2_m3_bone_reduction'
OUTPUT_MODE_PROP = 'sc2_m3_output_mode'
SUBDIVIDE_PROP = 'sc2_m3_subdivide_meshes'
CHUNK_SIZE_PROP = 'sc2_m3_chunk_size'
SUBDIVIDE_HEIGHT_PROP = 'sc2_m3_subdivide_height'
SEPARATE_MESHES_PROP = 'sc2_m3_separate_meshes'
MOVE_TO_ZERO_PROP = 'sc2_m3_move_to_zero'
DEFAULT_STAND_PROP = 'sc2_m3_default_stand'

OUTPUT_MODES = (
    ('COMPLETE', 'Complete (.m3)', '同时导出模型几何与动画'),
    ('MODEL', 'Model Only (.m3)', '仅导出模型几何与骨架，不含动画'),
    ('ANIM', 'Anim (.m3a)', '仅导出动画到单个 .m3a'),
    ('MULTIANIM', 'MultiAnim (多 .m3a)', '为每个启用片段分别导出 <名称>_<片段>.m3a'),
)

QUALITY_CHOICES = (
    ('0.0', 'Uncompressed', '保留所有关键帧'),
    ('0.001', 'Ultra', '误差 0.001'),
    ('0.005', 'High', '误差 0.005'),
    ('0.02', 'Med', '误差 0.02'),
    ('0.05', 'Low', '误差 0.05'),
)


def output_mode(scene=None):
    scene = scene or bpy.context.scene
    value = str(scene.get(OUTPUT_MODE_PROP, 'COMPLETE') or 'COMPLETE')
    return value if value in ('COMPLETE', 'MODEL', 'ANIM', 'MULTIANIM') else 'COMPLETE'


def subdivide_settings(scene=None):
    scene = scene or bpy.context.scene
    return (
        bool(scene.get(SUBDIVIDE_PROP, False)),
        max(0.1, float(scene.get(CHUNK_SIZE_PROP, 8.0) or 8.0)),
        bool(scene.get(SUBDIVIDE_HEIGHT_PROP, False)),
    )


def separate_meshes(scene=None):
    scene = scene or bpy.context.scene
    return bool(scene.get(SEPARATE_MESHES_PROP, True))


def move_to_zero(scene=None):
    scene = scene or bpy.context.scene
    return bool(scene.get(MOVE_TO_ZERO_PROP, False))


def default_stand(scene=None):
    scene = scene or bpy.context.scene
    return bool(scene.get(DEFAULT_STAND_PROP, False))


def tolerance(scene=None):
    scene = scene or bpy.context.scene
    try:
        return float(scene.get(TOLERANCE_PROP, 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def commit_path(scene=None):
    scene = scene or bpy.context.scene
    return str(scene.get(COMMIT_PROP, '') or '')


def _thin(values, frames, tolerance_value):
    """Keep the first, the last and every key that moves by more than the tolerance."""
    if len(values) <= 2 or tolerance_value <= 0.0:
        return list(range(len(values)))
    keep = [0]
    last_kept = 0
    for index in range(1, len(values) - 1):
        previous = values[last_kept]
        current = values[index]
        if any(abs(a - b) > tolerance_value
               for a, b in zip(previous, current)):
            keep.append(index)
            last_kept = index
    keep.append(len(values) - 1)
    return keep


def _unique_owner(doc, block):
    """True when no other block points at this block's frame or key section."""
    frames_index = block.frames.index
    keys_index = block.keys.index
    model = doc.model
    collections = doc[model.sequence_transformation_collections]
    for collection in collections:
        for field in ('sd3v', 'sd4q'):
            reference = getattr(collection, field, None)
            if reference is None or not getattr(reference, 'entries', None):
                continue
            for other in doc[reference]:
                if other is block:
                    continue
                if other.frames.index == frames_index:
                    return False
                if other.keys.index == keys_index:
                    return False
    return True


def thin_tracks(doc, tolerance_value):
    """Drop keys that the tolerance cannot see; returns (before, after) counts."""
    if tolerance_value <= 0.0:
        return 0, 0
    before = after = 0

    model = doc.model
    collections = doc[model.sequence_transformation_collections]
    for collection in collections:
        for field in ('sd3v', 'sd4q'):
            reference = getattr(collection, field, None)
            if reference is None or not getattr(reference, 'entries', None):
                continue
            section = doc[reference]
            for block in section:
                frames = (list(doc[block.frames])
                          if getattr(block.frames, 'entries', None) else [])
                values = core_animations._decode_keys(doc, block)
                if len(frames) < 3 or len(frames) != len(values):
                    continue
                keep = _thin(values, frames, tolerance_value)
                # Preserve both sides of explicit millisecond cuts, including
                # a held pre-cut value equal to earlier keys.
                protected={j for i in range(1,len(frames)) if frames[i]-frames[i-1]==1 for j in (i-1,i)}
                keep=sorted(set(keep)|protected)
                before += len(frames)
                after += len(keep)
                if len(keep) == len(frames):
                    continue

                # truncate the existing sections when this block owns them, so no
                # dead sections are left behind and the file actually shrinks
                if (block.frames.entries == len(frames)
                        and block.keys.entries == len(values)
                        and _unique_owner(doc, block)):
                    frames_section = doc[block.frames]
                    keys_section = doc[block.keys]
                    frames_section.content = [frames[index] for index in keep]
                    keys = keys_section.content
                    keys_section.content = [keys[index] for index in keep]
                    continue

                frames_section = doc.section_for_reference(block, 'frames')
                frames_section.content = [frames[index] for index in keep]

                keys_section = doc.section_for_reference(block, 'keys')
                for index in keep:
                    entry = keys_section.content_add()
                    if entry is None:
                        break
                    value = values[index]
                    if len(value) == 4:
                        entry.x, entry.y, entry.z, entry.w = value
                    else:
                        entry.x, entry.y, entry.z = value
    return before, after


def commit(filepath, scene=None, textures=(), transaction=None):
    """Copy an exported file into the commit folder, if one is set."""
    if transaction is None:
        from .export_transaction import ExportTransaction
        with ExportTransaction() as transaction:
            return commit(filepath,scene,textures,transaction)
    target_dir = commit_path(scene)
    if not target_dir:
        return None
    target = os.path.join(target_dir, os.path.basename(filepath))
    from pathlib import Path
    from . import dds_write
    import json,hashlib
    manifest=Path(target_dir)/dds_write.MANIFEST
    managed=json.loads(manifest.read_text()) if manifest.exists() else {}
    sources=[(Path(filepath),Path(target))]+[(Path(filepath).parent/p,Path(target_dir)/p) for p in textures]
    for source,destination in sources:
        if not source.is_file():raise ValueError('提交依赖不存在：'+str(source))
        if destination!=Path(target) and destination.exists() and destination.read_bytes()!=source.read_bytes():
            key=destination.relative_to(target_dir).as_posix()
            if managed.get(key)!=hashlib.sha256(destination.read_bytes()).hexdigest():
                raise ValueError('提交贴图名称冲突：'+str(destination))
    for source,destination in sources:
        if source.resolve()!=destination.resolve():transaction.write(destination,source.read_bytes())
        if destination!=Path(target):managed[destination.relative_to(target_dir).as_posix()]=hashlib.sha256(source.read_bytes()).hexdigest()
    if textures:transaction.write(manifest,json.dumps(managed,sort_keys=True).encode())
    return target


def unused_bones(doc):
    from ..core.bone_structure import unused
    return unused(doc)


def reduction_enabled(scene=None):
    scene = scene or bpy.context.scene
    return bool(scene.get(REDUCE_PROP, False))


def reduce_bones(doc):
    from ..core.bone_structure import remove_unused
    return remove_unused(doc)


def commit_models(context, scope='CURRENT', validate_naming=False, base_name=''):
    """Standalone Art Tools Commit (§16.3-4): Make DDS=True, Use Mopaq=True, Cache DDS=False."""
    from pathlib import Path
    from . import dds_write, editor_preview, exporter, m3a_export
    from ..core import object_naming
    scene = context.scene
    target_dir = commit_path(scene).strip()
    if not target_dir:
        raise ValueError('请先在导出设置中指定提交目录（Commit Path）')
    folder = Path(bpy.path.abspath(target_dir)).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    arms = editor_preview.models(context, scope)
    if validate_naming and len(arms) > 1:
        base = base_name or (Path(bpy.data.filepath).stem if bpy.data.filepath else '')
        valid_arms = [a for a in arms if object_naming.classify(a.name, base)['valid']]
        if not valid_arms:
            raise ValueError(f'没有符合 Objects 提交命名规则的模型（基础名：{base or "<任意>"}）')
        arms = valid_arms

    # Commit enforces Make DDS=True, Use Mopaq=True, Cache DDS=False, Package=True;
    # restore user's original scene flags afterwards.
    overrides = {
        dds_write.MAKE_DDS_PROP: True,
        dds_write.USE_MOPAQ_PROP: True,
        dds_write.CACHE_DDS_PROP: False,
        dds_write.PACKAGE_PROP: True,
    }
    saved = {k: (k in scene, scene.get(k)) for k in overrides}
    mode = output_mode(scene)
    written = []
    try:
        for k, v in overrides.items():
            scene[k] = v
        for arm in arms:
            if mode == 'MULTIANIM':
                paths = m3a_export.export_multi_m3a(context, arm, str(folder), base_name=arm.name)
                written.extend(paths)
            elif mode == 'ANIM':
                out = str(folder / f'{arm.name}.m3a')
                m3a_export.export_m3a(context, arm, out)
                written.append(out)
            elif mode == 'MODEL':
                out = str(folder / f'{arm.name}.m3')
                exporter.export_model_only(context, arm, out)
                written.append(out)
            else:
                out = str(folder / f'{arm.name}.m3')
                exporter.export_m3(context, arm, out)
                written.append(out)
    finally:
        for k, (exists, val) in saved.items():
            if exists:
                scene[k] = val
            elif k in scene:
                del scene[k]
    return written
