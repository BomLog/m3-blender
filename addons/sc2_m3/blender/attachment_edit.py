# -*- coding: utf-8 -*-
"""Edit attachment points: add, rename, rebind, remove, and write them back.

An attachment point is only a name plus a bone index, so editing it is a matter of
keeping the empties in sync with the scene and rebuilding the ATT_ section on
export.  The empties are the source of truth: their name is the attachment name and
``parent_bone`` is the bone.
"""

import re

import bpy
from mathutils import Matrix, Vector

from ..core import attachments as core_attachments
from . import attachments as blender_attachments

#: Distance in metres above which an empty attachment is considered drifted off its bone.
DRIFT_EPSILON = 1e-3


def collection(armature):
    name = f'{armature.name}_refs'
    existing = bpy.data.collections.get(name)
    if existing is not None:
        for child in existing.children:
            if child.name.endswith('_attachments'):
                return child
        return existing
    return None


def _next_index(armature):
    highest = -1
    for obj in blender_attachments.attachment_objects(armature):
        highest = max(highest, int(obj.get(blender_attachments.ATTACHMENT_INDEX_PROP, -1)))
    return highest + 1


def _reset_empty_to_bone_origin(obj, bone):
    """Align a plain empty attachment cleanly onto ``bone``'s head in local bone space."""
    if obj.type != 'EMPTY' or 'sc2_m3_volume_kind' in obj:
        return
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.location = (0.0, -bone.length, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)


def add(context, armature, bone_name, name=None):
    """Create a new attachment point on ``bone_name``."""
    bone = armature.data.bones.get(bone_name)
    if bone is None:
        return None
    target = collection(armature)
    if target is None:
        target = bpy.data.collections.new(f'{armature.name}_attachments')
        context.scene.collection.children.link(target)

    index = _next_index(armature)
    label = name or f'Ref_New{index:02d}'
    obj = bpy.data.objects.new(label, None)
    obj.empty_display_type = 'ARROWS'
    obj.empty_display_size = max(0.05, armature.dimensions.length * 0.03 or 0.1)
    obj.show_name = True
    obj.show_in_front = True
    obj[blender_attachments.ATTACHMENT_INDEX_PROP] = index
    obj['sc2_m3_bone'] = bone_name

    target.objects.link(obj)
    obj.parent = armature
    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    _reset_empty_to_bone_origin(obj, bone)
    return obj


def rebind(obj, armature, bone_name):
    bone = armature.data.bones.get(bone_name)
    if bone is None:
        return False
    obj.parent = armature
    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    _reset_empty_to_bone_origin(obj, bone)
    obj['sc2_m3_bone'] = bone_name
    return True


def snap_to_bone(obj, armature):
    """Snap a drifted empty attachment back onto its bound bone's head."""
    bone_name = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
    if not bone_name:
        return False
    return rebind(obj, armature, bone_name)


def drift_info(obj, armature, depsgraph=None):
    """Return ``(bone_head_world, drift_distance)`` for an empty attachment.

    Attachment volumes (``Vol_*``) legitimately carry local offsets in ``ATVL``
    and therefore report ``(None, 0.0)``.
    """
    if obj is None or armature is None or armature.type != 'ARMATURE':
        return None, 0.0
    if obj.type != 'EMPTY' or 'sc2_m3_volume_kind' in obj:
        return None, 0.0
    bone_name = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
    if not bone_name or bone_name not in armature.pose.bones:
        return None, 0.0

    eval_obj = obj
    eval_arm = armature
    if depsgraph is not None:
        try:
            eval_obj = obj.evaluated_get(depsgraph) or obj
            eval_arm = armature.evaluated_get(depsgraph) or armature
        except (AttributeError, ReferenceError, RuntimeError):
            eval_obj = obj
            eval_arm = armature

    pose_bone = eval_arm.pose.bones.get(bone_name)
    if pose_bone is None:
        return None, 0.0
    bone_world = eval_arm.matrix_world @ pose_bone.head
    att_world = eval_obj.matrix_world.translation
    return bone_world.copy(), float((att_world - bone_world).length)


def world_to_rest_local(armature, world_pos, parent_bone_name='', depsgraph=None):
    """Convert a world point in the current pose into armature rest-local space.

    When ``parent_bone_name`` is animated/posed, maps the point back through
    ``bone.matrix_local @ pose_bone.matrix.inverted()`` so a child bone created
    at the returned head sits exactly on ``world_pos`` in the current frame and
    follows ``parent_bone_name`` across every animation clip.
    """
    eval_arm = armature
    if depsgraph is not None:
        try:
            eval_arm = armature.evaluated_get(depsgraph) or armature
        except (AttributeError, ReferenceError, RuntimeError):
            eval_arm = armature

    world_vec = Vector(world_pos)
    arm_local_posed = eval_arm.matrix_world.inverted() @ world_vec
    if parent_bone_name:
        rest_bone = armature.data.bones.get(parent_bone_name)
        pose_bone = eval_arm.pose.bones.get(parent_bone_name)
        if rest_bone is not None and pose_bone is not None:
            try:
                in_parent = pose_bone.matrix.inverted() @ arm_local_posed
                return rest_bone.matrix_local @ in_parent
            except ValueError:
                pass
    return arm_local_posed


def unique_bone_name(armature, hint):
    """Generate a valid, non-colliding ASCII M3 bone name (1-63 chars)."""
    raw = (hint or '').strip()
    cleaned = re.sub(r'[^A-Za-z0-9_ .-]', '', raw).strip()
    if not cleaned:
        cleaned = 'Ref_Attach'
    base = cleaned[:58]
    existing = set(armature.data.bones.keys())
    if base not in existing:
        return base
    for suffix in range(1, 1000):
        candidate = f'{base[:58]}_{suffix:02d}'
        if candidate not in existing:
            return candidate
    raise ValueError('无法生成唯一的辅助骨骼名称')


def _style_attachment_bone(armature, bone_name):
    """Assign a newly created attachment helper bone to the attachment collection & colour."""
    blender_attachments.style_single_attachment_bone(armature, bone_name)


def add_bone_at_world(armature, world_pos, parent_bone_name='', bone_name='',
                      length=0.1, depsgraph=None):
    """Append an M3-safe helper bone at ``world_pos`` (pose-aware)."""
    from . import bone_structure

    if parent_bone_name and parent_bone_name not in armature.data.bones:
        raise ValueError(f'父骨骼不存在：{parent_bone_name}')
    head = world_to_rest_local(armature, world_pos, parent_bone_name, depsgraph=depsgraph)
    tail = head + Vector((0.0, 0.0, max(0.02, float(length))))
    final_bone = bone_name.strip() if bone_name and bone_name.strip() else unique_bone_name(armature, 'Ref_Attach')
    if final_bone in armature.data.bones:
        final_bone = unique_bone_name(armature, final_bone)
    created = bone_structure.add(armature, final_bone, parent=parent_bone_name,
                                 head=tuple(head), tail=tuple(tail))
    _style_attachment_bone(armature, created.name)
    return created


def _unique_attachment_name(armature, wanted):
    existing = {obj.name for obj in blender_attachments.attachment_objects(armature)}
    if wanted not in existing:
        return wanted
    suffix = 1
    while f'{wanted} {suffix:02d}' in existing:
        suffix += 1
    return f'{wanted} {suffix:02d}'


def add_at_world(context, armature, world_pos, name=None, parent_bone_name='',
                 bone_name=''):
    """Create a helper bone at ``world_pos`` and attach a new attachment point to it."""
    depsgraph = None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except (AttributeError, RuntimeError):
        depsgraph = None

    index = _next_index(armature)
    raw_label = (name or '').strip() or f'Ref_New{index:02d}'
    label = _unique_attachment_name(armature, raw_label)
    wanted_bone = (bone_name or '').strip() or unique_bone_name(armature, label)
    bone = add_bone_at_world(
        armature, world_pos,
        parent_bone_name=parent_bone_name,
        bone_name=wanted_bone,
        depsgraph=depsgraph,
    )
    obj = add(context, armature, bone.name, label)
    if obj is None:
        raise RuntimeError(f'无法在新建骨骼 {bone.name} 上创建附加点')
    context.view_layer.update()
    return obj, bone.name


def bake_offset_to_bone(context, obj, armature, parent_bone_name=None, bone_name=''):
    """Create a helper bone at a drifted attachment's current world position and rebind."""
    if obj is None or armature is None or armature.type != 'ARMATURE':
        raise ValueError('请先选中模型的附加点')
    if obj.type != 'EMPTY' or 'sc2_m3_volume_kind' in obj:
        raise ValueError('仅空物体附加点需要按位移建骨重绑')

    depsgraph = None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except (AttributeError, RuntimeError):
        depsgraph = None

    eval_obj = obj
    if depsgraph is not None:
        try:
            eval_obj = obj.evaluated_get(depsgraph) or obj
        except (AttributeError, ReferenceError, RuntimeError):
            eval_obj = obj
    world_pos = eval_obj.matrix_world.translation.copy()

    current_bone = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
    if parent_bone_name is None:
        parent_bone_name = current_bone if current_bone in armature.data.bones else (
            armature.data.bones[0].name if armature.data.bones else ''
        )
    wanted_bone = (bone_name or '').strip() or unique_bone_name(armature, obj.name)
    bone = add_bone_at_world(
        armature, world_pos,
        parent_bone_name=parent_bone_name,
        bone_name=wanted_bone,
        depsgraph=depsgraph,
    )
    if not rebind(obj, armature, bone.name):
        raise RuntimeError(f'重绑到新建骨骼 {bone.name} 失败')
    context.view_layer.update()
    return bone.name


def remove(obj):
    bpy.data.objects.remove(obj, do_unlink=True)


def _section(doc, model):
    """The ATT_ section, created (at version 1) when the model has none yet."""
    index = getattr(model.attachment_points, 'index', -1)
    # index 0 means "no section" in the format: doc[0] is the file header, and
    # treating it as the attachment section once truncated the whole model
    if isinstance(index, int) and 0 < index < len(doc):
        section = doc[index]
        if section.desc.history.name == 'ATT_':
            return section
    return doc.section_for_reference(model, 'attachment_points', version=1)


def apply(doc, armature, bone_names):
    """Sync the ATT_ section with the empties; returns the new count.

    Records are updated in place so an untouched attachment keeps its CHAR
    section; only a renamed or added point gets a new one.
    """
    model = doc.model
    if not hasattr(model, 'attachment_points'):
        return 0

    objects = blender_attachments.attachment_objects(armature)
    index_of = {name: position for position, name in enumerate(bone_names)}

    # always resolve the *section* (reading through the reference returns the content
    # list once the model has points); ATT_ v1 is the layout everything else uses
    section = _section(doc, model)
    existing = len(section)

    written = 0
    for position, obj in enumerate(objects):
        bone_name = obj.parent_bone or obj.get('sc2_m3_bone') or ''
        bone_index = index_of.get(bone_name)
        if bone_index is None:
            continue
        if position < existing:
            entry = section[position]
        else:
            entry = section.content_add()
            if entry is None:
                break
            if hasattr(entry, 'unknown00'):
                entry.unknown00 = -1
        entry.bone = bone_index
        current = core_attachments.text_of(doc[entry.name]) if entry.name.entries else ''
        from . import volume_authoring
        name = volume_authoring.attachment_name(obj) if volume_authoring.KIND in obj else obj.name
        if current != name:
            name_section = doc.section_for_reference(entry, 'name')
            name_section.content_from_string(name)
        written += 1

    if existing > written:
        section.content = section.content[:written]

    # SC2 5.0.15 requires MODL.attachment_points_addon (U16_) to stay in sync with ATT_.
    if hasattr(model, 'attachment_points_addon'):
        addon_ref = model.attachment_points_addon
        prev = list(doc[addon_ref]) if getattr(addon_ref, 'entries', 0) and 0 < addon_ref.index < len(doc) else []
        if written > 0:
            synced = prev[:written] + [65535] * max(0, written - len(prev))
            if prev != synced or not getattr(addon_ref, 'entries', 0):
                doc.section_for_reference(model, 'attachment_points_addon', version=0).content = synced
        elif getattr(addon_ref, 'entries', 0):
            addon_ref.entries = 0
            addon_ref.index = 0

    armature['sc2_m3_attachment_count'] = written
    return written
