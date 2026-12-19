"""Export independently placed effect objects as non-deforming helper bones."""
import math

import bpy
from mathutils import Matrix
from . import animations, nodes
from .convert import rot_fix_matrix, rot_fix_matrix_transpose, to_bl_matrix
from ..core import animation_edit as edit, animations as core_anim
from ..core.model_builder import _write_matrix

ENABLED = 'sc2_m3_independent_transform'
BASE = 'sc2_m3_transform_base'
KINDS = {'particle', 'particle_copy', 'ribbon', 'spline_ribbon', 'light', 'camera', 'force', 'projection', 'warp', 'shadow_box'}


def supported(obj):
    from .parameter_animation import node_kind
    return (obj is not None and obj.parent is not None and obj.parent.type=='ARMATURE'
            and node_kind(obj) in KINDS)


def native_target(obj, doc):
    from .parameter_animation import node_kind, IMPORTED
    kind=node_kind(obj);key=IMPORTED.get(kind)
    index=obj.get(key,-1) if key else -1
    from .native_nodes import COPY
    if not obj.get(COPY) and any(other!=obj and not other.get(COPY) and other.get(key,-1)==index for other in obj.parent.children):
        raise ValueError(f'{obj.name}: 原生节点索引重复，复制节点不能作为独立原生记录')
    entries=doc[getattr(doc.model,nodes.SECTION_FIELD[kind])]
    if not 0<=index<len(entries):raise ValueError(f'{obj.name}: 找不到原生节点记录')
    return entries[index]


def enable(obj):
    if not supported(obj):raise ValueError('请选择特效、灯光或相机节点')
    if nodes.NODE_PROP not in obj:
        from . import archive
        from ..core.document import M3Document
        native_target(obj,M3Document.load_bytes(archive.load(obj.parent)))
        if obj.parent_type!='BONE' or obj.parent_bone not in obj.parent.data.bones:
            raise ValueError('原生节点需要有效的骨骼父级')
        if nodes.BONE_PROP not in obj:obj[nodes.BONE_PROP]=obj.parent_bone
    obj[ENABLED] = True


def helpers(armature):
    names = set(armature.data.bones.keys())
    result = {}
    for obj in sorted(armature.children, key=lambda item: item.name):
        if not obj.get(ENABLED) or not supported(obj):
            continue
        name = '_Effect_' + obj.name
        while name in names:
            name += '_'
        names.add(name)
        result[name] = obj
    return result


def validate(obj):
    arm = obj.parent
    if obj.parent_type != 'BONE' or obj.parent_bone != obj.get(nodes.BONE_PROP):
        raise ValueError(f'{obj.name}: 独立变换需要与节点设置一致的骨骼父级')
    if obj.parent_bone not in arm.data.bones:
        raise ValueError(f'{obj.name}: 绑定骨骼不存在')
    if any(not constraint.mute for constraint in obj.constraints):
        raise ValueError(f'{obj.name}: 请先烘焙物体约束再导出独立变换')
    if any(value <= 0 for value in obj.scale):
        raise ValueError(f'{obj.name}: 独立变换需要正缩放')
    if obj.animation_data and obj.animation_data.action:
        if (any(abs(v) > 1e-6 for v in (*obj.delta_location, *obj.delta_rotation_euler)) or
                any(abs(v-1) > 1e-6 for v in obj.delta_scale) or
                abs(obj.delta_rotation_quaternion.w-1) > 1e-6 or
                any(abs(v) > 1e-6 for v in obj.delta_rotation_quaternion[1:])):
            raise ValueError(f'{obj.name}: 请先将增量变换应用到普通变换再制作物体动画')
    data = obj.animation_data
    if data and (data.drivers or any(not track.mute for track in data.nla_tracks)):
        raise ValueError(f'{obj.name}: 请先烘焙驱动器或 NLA 混合')


def local_matrix(obj, basis):
    if not all(math.isfinite(v) for row in basis for v in row) or basis.determinant() <= 1e-12:
        raise ValueError(f'{obj.name}: 独立变换不允许非有限值、零或负缩放')
    bone = obj.parent.data.bones[obj.parent_bone]
    # Imported gizmos/lights/cameras use an extra -90 degree X aim solely
    # for display. Remove that display rotation before exporting an offset.
    from .parameter_animation import node_kind
    unaim = Matrix.Rotation(math.pi/2,4,'X') if nodes.NODE_PROP not in obj and node_kind(obj) not in ('warp','shadow_box') else Matrix.Identity(4)
    result = (rot_fix_matrix @ Matrix.Translation((0, bone.length, 0)) @
              obj.matrix_parent_inverse @ basis @ unaim @ rot_fix_matrix_transpose)
    rebuilt = Matrix.LocRotScale(*result.decompose())
    if max(abs(result[r][c]-rebuilt[r][c]) for r in range(4) for c in range(4)) > 1e-5:
        raise ValueError(f'{obj.name}: 独立变换含剪切，请先应用父级变换')
    return result


def bind_action(obj, armature, clip):
    """Associate the object's own Action with one of the model's clips."""
    if not supported(obj) or obj.parent != armature:
        raise ValueError('请选择该模型的节点')
    models = {action.get(animations.CLIP_PROP, action.name): action
              for action, _slot in animations.model_actions(armature)}
    if clip not in models:
        raise ValueError('请先新建或选择模型的动画片段')
    enable(obj)
    found = actions(obj, allow_unbound=True)
    action, slot = found.get(clip, (None, None))
    if action is None:
        current = obj.animation_data.action if obj.animation_data else None
        if current and not current.get(animations.CLIP_PROP):
            action, slot = current, obj.animation_data.action_slot
        else:
            action = bpy.data.actions.new(clip + ' / ' + obj.name)
        action.use_fake_user = True
        action[animations.CLIP_PROP] = clip
    action[animations.RATE_PROP] = float(models[clip].get(animations.RATE_PROP, 30.))
    if BASE not in obj:
        capture_default(obj)
    obj.animation_data_create()
    obj.animation_data.action = action
    if slot is None:
        slot, _bag = animations._channelbag(action, obj)
    obj.animation_data.action_slot = slot
    mapping = dict(obj.get(animations.ACTIONS_PROP) or {})
    mapping[clip] = action.name
    obj[animations.ACTIONS_PROP] = mapping
    animations.store_action_ids(obj, [item for item, _slot in animations.model_actions(obj)])
    return action


def capture_default(obj):
    obj[BASE] = [v for row in obj.matrix_basis for v in row]


def actions(obj, allow_unbound=False):
    result = {}
    for action, slot in animations.model_actions(obj):
        clip = action.get(animations.CLIP_PROP)
        if not clip:
            if allow_unbound:
                continue
            raise ValueError(f'{obj.name}: 请先将物体动作关联到模型片段')
        if clip in result:
            raise ValueError(f'{obj.name}: 一个片段只能关联一个物体动作')
        result[clip] = (action, slot)
    return result


def default_basis(obj):
    data = obj.get(BASE)
    return Matrix([data[i:i+4] for i in range(0, 16, 4)]) if data is not None else obj.matrix_basis.copy()


def curves_for(action, slot):
    from .scene_model import _curves_of
    fields = ('location', 'rotation_quaternion', 'rotation_euler', 'rotation_axis_angle', 'scale')
    return {('rotation' if field == 'rotation_quaternion' else field):
            [curve for curve in _curves_of(action, slot) if curve.data_path == field and not curve.mute]
            for field in fields}


def sample_basis(obj, action_slot, frame):
    if action_slot is None:
        return default_basis(obj)
    from .anim_export import _basis_at
    action, slot = action_slot
    basis = default_basis(obj)
    location, rotation, scale = basis.decompose()
    curves = curves_for(action, slot)
    if any(curve.evaluate(frame) <= 0 for curve in curves['scale']):
        raise ValueError(f'{obj.name}: 动画包含零或负缩放')
    return _basis_at(curves, frame, (location, rotation, scale), obj.rotation_mode)


def preview_matrix(obj, armature):
    data = armature.animation_data
    clip = data.action.get(animations.CLIP_PROP, data.action.name) if data and data.action else None
    linked = actions(obj)
    basis = (sample_basis(obj, linked.get(clip), bpy.context.scene.frame_current_final)
             if linked else obj.matrix_basis)
    parent = armature.pose.bones[obj.parent_bone]
    return armature.matrix_world @ parent.matrix @ rot_fix_matrix_transpose @ local_matrix(obj, basis)


def write_motion(doc, obj, entry, linked):
    from .anim_export import _rebuild_track, _sample_frames
    from ..core.schema import structures
    groups = edit.clip_groups(doc)
    clips = {clip.name: clip for clip in core_anim.read_clips(doc)}
    model_rates = {action.get(animations.CLIP_PROP, action.name):
                   float(action.get(animations.RATE_PROP, 30.))
                   for action, _slot in animations.model_actions(obj.parent)}
    used = set(core_anim.animation_owners(doc))
    collections = doc[doc.model.sequence_transformation_collections]
    for collection in collections:
        used.update(doc[collection.anim_ids])
    next_id = 0x50000000
    for field in ('location', 'rotation', 'scale'):
        while next_id in used:
            next_id += 1
        reference = getattr(entry, field)
        reference.header.id = next_id
        reference.header.flags = 6
        reference.header.interpolation = 1
        used.add(next_id)
    for name, (action, slot) in linked.items():
        if name not in groups:
            raise ValueError(f'{obj.name}: 关联片段 {name} 不存在')
        indices = list(doc[groups[name].stc_indices])
        if not indices:
            raise ValueError(f'{name}: 缺少动画轨道集')
        # Shared native collections must be detached before adding clip-local keys.
        if any(indices[0] in doc[group.stc_indices] for other, group in groups.items() if other != name):
            original = collections[indices[0]]
            clone = collections.desc.instance(collections.desc.instances_to_bytearray([original]))
            indices[0] = len(collections)
            collections.content.append(clone)
            edit.replace_section(doc, groups[name], 'stc_indices', content=indices)
            doc.resolve()
            doc.sync_reference_counts()
        rate = model_rates.get(name, float(action.get(animations.RATE_PROP, 30.)))
        clip = clips[name]
        times = set(_sample_frames(clip, rate))
        from . import camera_cut
        bone_index=next(i for i,bone in enumerate(doc[doc.model.bones]) if bone is entry)
        times.update(camera_cut.points(doc,clip,bone_index))
        for curves in curves_for(action, slot).values():
            for curve in curves:
                for i, point in enumerate(curve.keyframe_points):
                    time = round(point.co.x / rate * 1000)
                    times.add(time)
                    if i and curve.keyframe_points[i-1].interpolation == 'CONSTANT':
                        times.add(time-1)
        times = sorted(t for t in times if clip.start_ms <= t <= clip.end_ms)
        matrices = [local_matrix(obj, sample_basis(obj, (action, slot), time*rate/1000)) for time in times]
        collection = collections[indices[0]]
        tracks = edit.tracks(doc, collection)
        for field, kind in (('location', 'sd3v'), ('rotation', 'sd4q'), ('scale', 'sd3v')):
            block = structures['SD4Q' if kind == 'sd4q' else 'SD3V'].get_version(0).instance()
            _rebuild_track(doc, block, field, times, matrices)
            block.flags = 1
            block.fend = clip.end_ms
            tracks[getattr(entry, field).header.id] = (kind, block)
        doc.resolve()
        doc.sync_reference_counts()
        edit.write_tracks(doc, collection, tracks)
        doc.resolve()
        doc.sync_reference_counts()


def apply(doc, armature, node_entries):
    bones = doc[doc.model.bones.index]
    rests = doc[doc.model.bone_rests.index]
    index_of = {core_anim.text_of(doc[bone.name]): i for i, bone in enumerate(bones)}
    for name, obj in helpers(armature).items():
        validate(obj)
        parent = index_of.get(obj.parent_bone)
        if parent is None:
            raise ValueError(f'{obj.name}: 导出的模型缺少绑定骨骼')
        linked = actions(obj)
        local = local_matrix(obj, default_basis(obj) if linked else obj.matrix_basis)
        index = len(bones)
        entry = bones.content_add()
        edit.replace_section(doc, entry, 'name').content_from_string(name)
        entry.id = max((bone.id for bone in bones[:-1]), default=0) + 1
        entry.parent = parent
        location, rotation, scale = local.decompose()
        entry.location.default.x, entry.location.default.y, entry.location.default.z = location
        entry.rotation.default.w, entry.rotation.default.x, entry.rotation.default.y, entry.rotation.default.z = rotation
        entry.scale.default.x, entry.scale.default.y, entry.scale.default.z = scale
        parent_bind = to_bl_matrix(rests[parent].matrix).inverted()
        _write_matrix(rests.content_add().matrix, (parent_bind @ local).inverted().transposed())
        target = node_entries.get(obj.name)
        if target is None:
            target = native_target(obj,doc)
            node_entries[obj.name] = target
        target.bone = index
        if obj.get(nodes.NODE_PROP) == 'spline_ribbon':
            for control in doc[target.spline]:
                if control.bone == parent:
                    control.bone = index
        if linked:
            # Make the helper's references visible before allocating animation IDs.
            doc.resolve()
            doc.sync_reference_counts()
            write_motion(doc, obj, entry, linked)
