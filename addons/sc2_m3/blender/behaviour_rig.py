# -*- coding: utf-8 -*-
"""Runtime behaviour, set up as Blender constraints: aiming, LookAt, ragdoll.

Turrets, LookAt and ragdolls are game behaviour, not stored animation.  In Blender
they become constraints (and, for a ragdoll, rigid bodies), so the rig behaves the
same way while you animate or render.
"""

import bpy

from ..core import behaviors as core_behaviors

AIM_TARGET_PROP = 'sc2_m3_aim_target'
LOOK_TARGET_PROP = 'sc2_m3_look_target'
BEHAVIORS_PROP = 'sc2_m3_turret_behaviors'
REMOVED_PROP = 'sc2_m3_removed_turrets'

# Art Tools §18 Turret / LookAt IDs & 6 Angular Presets (radians + 0..1 weights)
LOOKAT_ID_PRESETS = (
    ('Turret_Behavior', 'Turret_Behavior（通用炮塔）', ''),
    ('EyeLeft', 'EyeLeft（左眼 LookAt）', ''),
    ('EyeRight', 'EyeRight（右眼 LookAt）', ''),
    ('EyeHead', 'EyeHead（头部/双目）', ''),
    ('Chest', 'Chest（胸腔 LookAt）', ''),
    ('Turret_Left', 'Turret_Left（左炮塔）', ''),
    ('Turret_Right', 'Turret_Right（右炮塔）', ''),
)

import math as _math
TURRET_PRESETS = {
    'SquintyEyes': dict(yaw_enabled=True, yaw_limited=True, yaw_min=_math.radians(-15), yaw_max=_math.radians(15), yaw_weight=0.5,
                        pitch_enabled=True, pitch_limited=True, pitch_min=_math.radians(-10), pitch_max=_math.radians(10), pitch_weight=0.5),
    'DefaultEyes': dict(yaw_enabled=True, yaw_limited=True, yaw_min=_math.radians(-30), yaw_max=_math.radians(30), yaw_weight=1.0,
                        pitch_enabled=True, pitch_limited=True, pitch_min=_math.radians(-20), pitch_max=_math.radians(20), pitch_weight=1.0),
    'Default': dict(yaw_enabled=True, yaw_limited=False, yaw_min=_math.radians(-180), yaw_max=_math.radians(180), yaw_weight=1.0,
                    pitch_enabled=True, pitch_limited=True, pitch_min=_math.radians(-45), pitch_max=_math.radians(45), pitch_weight=1.0),
    'Stiff': dict(yaw_enabled=True, yaw_limited=True, yaw_min=_math.radians(-20), yaw_max=_math.radians(20), yaw_weight=0.25,
                  pitch_enabled=True, pitch_limited=True, pitch_min=_math.radians(-15), pitch_max=_math.radians(15), pitch_weight=0.25),
    'Med': dict(yaw_enabled=True, yaw_limited=True, yaw_min=_math.radians(-45), yaw_max=_math.radians(45), yaw_weight=0.5,
                pitch_enabled=True, pitch_limited=True, pitch_min=_math.radians(-30), pitch_max=_math.radians(30), pitch_weight=0.5),
    'Loose': dict(yaw_enabled=True, yaw_limited=True, yaw_min=_math.radians(-75), yaw_max=_math.radians(75), yaw_weight=0.85,
                  pitch_enabled=True, pitch_limited=True, pitch_min=_math.radians(-50), pitch_max=_math.radians(50), pitch_weight=0.85),
}


def orient_part_matrix(armature, bone_name, mode, target_obj=None, current_forward=None):
    """Compute a 16-float row-major PATU matrix_forward for the 5 Art Tools §18 helpers."""
    from mathutils import Matrix, Vector
    from .convert import rot_fix_matrix_transpose
    if bone_name not in armature.data.bones:
        raise ValueError('部件骨骼不存在：' + str(bone_name))
    bpy.context.view_layer.update()
    bone_world = armature.matrix_world @ armature.pose.bones[bone_name].matrix @ rot_fix_matrix_transpose

    if current_forward and len(current_forward) == 16:
        cur = Matrix([current_forward[i:i+4] for i in range(0, 16, 4)]).transposed()
    else:
        cur = Matrix.Identity(4)

    if mode == 'ALIGN_LOCAL':
        mat = Matrix.Identity(4)
    elif mode == 'ALIGN_WORLD':
        mat = bone_world.to_quaternion().inverted().to_matrix().to_4x4()
    elif mode == 'POINT_AT':
        if target_obj is None:
            raise ValueError('Point at a Node 需要指定目标物体')
        origin = bone_world.translation
        direction = target_obj.matrix_world.translation - origin
        if direction.length < 1e-6:
            raise ValueError('目标物体与骨骼位置重合')
        world_rot = direction.normalized().to_track_quat('Y', 'Z').to_matrix().to_4x4()
        mat = (bone_world.to_quaternion().inverted().to_matrix().to_4x4() @ world_rot)
    elif mode == 'FLIP_FORWARD':
        # Rotate 180 deg around local Z (reverses +Y forward, keeps +Z up)
        mat = cur @ Matrix.Rotation(_math.pi, 4, 'Z')
    elif mode == 'FLIP_UP':
        # Rotate 180 deg around local Y (reverses +Z up, keeps +Y forward)
        mat = cur @ Matrix.Rotation(_math.pi, 4, 'Y')
    else:
        raise ValueError('未知炮塔轴向操作：' + str(mode))
    rot = mat.to_quaternion().to_matrix().to_4x4()
    return [float(v) for row in rot.transposed() for v in row]


def configured(armature):
    """Editable per-part settings, with native orientations retained by default."""
    result={}
    from . import archive
    from ..core.document import M3Document
    raw=archive.load(armature)
    if raw:
        doc=M3Document.load_bytes(raw);parts=doc[doc.model.turret_parts]
        names=[doc[b.name].content_to_string() for b in doc[doc.model.bones]]
        for group in doc[doc.model.turrets]:
            name=doc[group.name].content_to_string();spec={'bones':[],'parts':{}}
            for index in doc[group.parts]:
                part=parts[index];bone=names[part.bone];spec['bones'].append(bone)
                values={k:float(getattr(part,k,0.)) for k in ('yaw_min','yaw_max','pitch_min','pitch_max','yaw_weight','pitch_weight')}
                values.update(yaw_limited=bool(part.yaw_flags&2),pitch_limited=bool(part.pitch_flags&2),
                    main=bool(part.flags&1),group_id=int(part.group_id),
                    forward=[getattr(getattr(part.matrix_forward,a),b) for a in 'xyzw' for b in 'xyzw'])
                spec['parts'][bone]=values
            result[name]=spec
    for name,spec in (armature.get(BEHAVIORS_PROP) or {}).items():result[name]=spec.to_dict() if hasattr(spec,'to_dict') else dict(spec)
    import json
    for name in json.loads(armature.get(REMOVED_PROP,'[]')):result.pop(name,None)
    return result


def set_part(armature,name,bone,settings,remove=False):
    from mathutils import Matrix
    if bone not in armature.data.bones:raise ValueError('部件骨骼不存在')
    spec=configured(armature).get(name,{'bones':[],'parts':{}})
    spec=dict(spec);names=list(spec['bones']);parts=dict(spec.get('parts',{}))
    if remove:
        names=[n for n in names if n!=bone];parts.pop(bone,None)
        if not names:return remove_behavior(armature,name)
    else:
        if bone not in names:names.append(bone)
        values=dict(parts.get(bone,{}));values.update(settings)
        for axis in ('yaw','pitch'):
            if not 0<=values.get(axis+'_weight',1)<=1:raise ValueError('部件权重必须在 0–1 之间')
            if values.get(axis+'_min',0)>values.get(axis+'_max',0):raise ValueError('角度下限不能大于上限')
        if 'forward' in values:
            import math
            if len(values['forward'])!=16 or not all(math.isfinite(v) for v in values['forward']):
                raise ValueError('炮塔轴向需要 16 个有限数值')
            matrix=Matrix([values['forward'][i:i+4] for i in range(0,16,4)])
            basis=matrix.to_3x3();identity=basis.transposed()@basis
            if abs(basis.determinant()-1)>1e-4 or any(abs(identity[i][j]-float(i==j))>1e-4 for i in range(3) for j in range(3)):
                raise ValueError('炮塔轴向需要无缩放旋转坐标系')
        parts[bone]=values
    mains=set()
    for i,part_name in enumerate(names):
        values=parts.get(part_name,{})
        group=int(values.get('group_id',1))
        if not 0<=group<=255:raise ValueError('炮塔组号须在 0–255 之间')
        if values.get('main',i==0):
            if group in mains:raise ValueError('同一组只能有一个主炮塔骨骼')
            mains.add(group)
    configure(armature,name,names,parts=parts)


def remove_behavior(armature,name):
    import json
    current=dict(armature.get(BEHAVIORS_PROP) or {});current.pop(name,None)
    armature[BEHAVIORS_PROP]=current
    removed=set(json.loads(armature.get(REMOVED_PROP,'[]')));removed.add(name)
    armature[REMOVED_PROP]=json.dumps(sorted(removed))


def rename_behavior(armature,old,new):
    if not new or new in configured(armature):raise ValueError('行为名称为空或已存在')
    spec=configured(armature).get(old)
    if spec is None:raise ValueError('找不到行为')
    remove_behavior(armature,old);configure(armature,new,list(spec['bones']),**{k:v for k,v in spec.items() if k!='bones'})


def _ensure_target(context, armature, name):
    existing = bpy.data.objects.get(name)
    if existing is not None:
        return existing
    target = bpy.data.objects.new(name, None)
    target.empty_display_type = 'SPHERE'
    target.empty_display_size = 0.3
    target.show_in_front = True
    collection = bpy.data.collections.get(f'{armature.name}_refs')
    if collection is None:
        collection = bpy.data.collections.new(f'{armature.name}_refs')
        context.scene.collection.children.link(collection)
    collection.objects.link(target)
    # park it in front of the model so the constraint has somewhere to look
    target.location = armature.matrix_world @ __import__('mathutils').Vector(
        (0.0, 0.0, 0.0)) + __import__('mathutils').Vector((0.0, 0.0, 0.6))
    target[AIM_TARGET_PROP if 'Aim' in name or 'aim' in name else LOOK_TARGET_PROP] = True
    return target


def _clear_track_constraints(pose_bone):
    for constraint in list(pose_bone.constraints):
        if constraint.name in ('SC2 Aim','SC2 Aim Limit'):
            pose_bone.constraints.remove(constraint)


def _track(pose_bone, target, track_axis, up_axis, limit=None):
    constraint = pose_bone.constraints.new('TRACK_TO')
    constraint.target = target
    constraint.track_axis = track_axis
    constraint.up_axis = up_axis
    constraint.name = 'SC2 Aim'
    if limit is not None:
        rotation = pose_bone.constraints.new('LIMIT_ROTATION')
        rotation.name = 'SC2 Aim Limit'
        rotation.owner_space = 'LOCAL'
        for axis in ('x', 'y', 'z'):
            setattr(rotation, f'use_limit_{axis}', axis == limit)
            if axis == limit:
                setattr(rotation, f'min_{axis}', -3.14159)
                setattr(rotation, f'max_{axis}', 3.14159)
    return constraint


def setup_turret(context, armature, yaw_bone, pitch_bone='', target_name='AimTarget',
                 behavior_name='Turret_Behavior'):
    """Make a turret aim at an empty: yaw around Y, pitch around X."""
    pose_bones = armature.pose.bones
    if yaw_bone not in pose_bones or (pitch_bone and pitch_bone not in pose_bones) or not behavior_name:
        return None
    target = _ensure_target(context, armature, target_name)

    yaw = pose_bones[yaw_bone]
    _clear_track_constraints(yaw)
    _track(yaw, target, 'TRACK_Y', 'UP_Z', 'y')

    if pitch_bone and pitch_bone in pose_bones:
        pitch = pose_bones[pitch_bone]
        _clear_track_constraints(pitch)
        _track(pitch, target, 'TRACK_Y', 'UP_Z', 'x')
    configure(armature,behavior_name,[yaw_bone]+([pitch_bone] if pitch_bone else []))
    return target


def setup_lookat(context, armature, bone_name, target_name='LookTarget',behavior_name='Head'):
    """Make a bone look at an empty (the head, usually)."""
    if bone_name not in armature.pose.bones or not behavior_name:
        return None
    target = _ensure_target(context, armature, target_name)
    pose_bone = armature.pose.bones[bone_name]
    _clear_track_constraints(pose_bone)
    _track(pose_bone, target, 'TRACK_Y', 'UP_Z', 'x')
    configure(armature,behavior_name,[bone_name],yaw_limited=True,pitch_limited=True,
              yaw_min=-0.7853981634,yaw_max=0.7853981634,
              pitch_min=-0.2617993878,pitch_max=0.6981317008)
    return target


def configure(armature,name,bones,**settings):
    """Store game behavior separately from its optional Blender aiming preview."""
    if not name or not bones or any(bone not in armature.data.bones for bone in bones):
        raise ValueError('行为需要名称和有效骨骼')
    behaviors=dict(armature.get(BEHAVIORS_PROP) or {})
    spec=dict(behaviors.get(name) or {})
    spec.update(bones=list(dict.fromkeys(bones)))
    spec.update(settings)
    behaviors[name]=spec
    armature[BEHAVIORS_PROP]=behaviors
    import json
    armature[REMOVED_PROP]=json.dumps([n for n in json.loads(armature.get(REMOVED_PROP,'[]')) if n!=name])


def apply(doc,armature,bone_names):
    """Write TRGD/PATU for explicitly authored behaviors, retaining other groups."""
    import json
    settings=armature.get(BEHAVIORS_PROP) or {}
    removed=set(json.loads(armature.get(REMOVED_PROP,'[]')))
    if not settings and not removed:return
    from mathutils import Matrix
    from ..core.model_builder import _write_matrix
    index={name:i for i,name in enumerate(bone_names)}
    groups=(doc[doc.model.turrets.index] if doc.model.turrets.index else
            doc.section_for_reference(doc.model,'turrets',version=0))
    parts=(doc[doc.model.turret_parts.index] if doc.model.turret_parts.index else
           doc.section_for_reference(doc.model,'turret_parts',version=4))
    if settings and parts.desc.version==1:
        desc=parts.desc.history.get_version(4)
        for part in parts:
            fresh=desc.instance()
            for field in desc.fields:
                if not hasattr(part,field):setattr(part,field,getattr(fresh,field))
            part.quat_up0.w=part.quat_up1.w=1.
            part.yaw_weight=part.pitch_weight=1.
            part.desc=desc
        parts.desc=desc
    existing={doc[g.name].content_to_string():g for g in groups if g.name.entries}
    groups.content=[g for g in groups if doc[g.name].content_to_string() not in removed]
    from ..core import animation_edit as edit
    for name,spec in settings.items():
        names=list(spec['bones'])
        if any(bone not in index for bone in names):
            raise ValueError(f'{name}: 行为骨骼不存在')
        group=existing.get(name)
        previous=list(doc[group.parts]) if group is not None else []
        if group is None:
            group=groups.content_add()
            doc.section_for_reference(group,'name').content_from_string(name)
        indices=[]
        by_bone={parts[p].bone:p for p in previous}
        for i,bone in enumerate(names):
            if index[bone] in by_bone:
                # Detach before editing: native behaviors can share PATU indices.
                part=parts[by_bone[index[bone]]].copy();part_index=len(parts);parts.content.append(part)
            else:
                part_index=len(parts);part=parts.content_add()
                # Identity orientation is the bone-local frame used by the vanilla
                # MissileTurret PATU. Keep imported orientations on existing parts.
                _write_matrix(part.matrix_forward,Matrix.Identity(4))
                for field in ('quat_up0','quat_up1'):
                    if hasattr(part,field):getattr(part,field).w=1.0
            part.bone=index[bone]
            values=dict(spec);values.update(dict(spec.get('parts',{}).get(bone,{}) or {}))
            part.flags=(part.flags & ~1) | int(values.get('main',i==0))
            part.group_id=int(values.get('group_id',1))
            if 'forward' in values:
                forward=values['forward'];matrix=Matrix([forward[n:n+4] for n in range(0,16,4)])
                _write_matrix(part.matrix_forward,matrix)
            for axis in ('yaw','pitch'):
                enabled = bool(values.get(axis+'_enabled', True))
                if not enabled:
                    setattr(part,axis+'_flags',getattr(part,axis+'_flags')&~2)
                    setattr(part,axis+'_min',0.0)
                    setattr(part,axis+'_max',0.0)
                    if hasattr(part,axis+'_weight'):
                        setattr(part,axis+'_weight',0.0)
                else:
                    setattr(part,axis+'_flags',(getattr(part,axis+'_flags')&~2)|(2 if values.get(axis+'_limited',False) else 0))
                    setattr(part,axis+'_min',float(values.get(axis+'_min',0.)))
                    setattr(part,axis+'_max',float(values.get(axis+'_max',0.)))
                    if hasattr(part,axis+'_weight'):
                        weight=1. if len(names)==1 else float(i==0 if axis=='yaw' else i==len(names)-1)
                        setattr(part,axis+'_weight',float(values.get(axis+'_weight',weight)))
            indices.append(part_index)
        edit.replace_section(doc,group,'parts',content=indices)
    doc.resolve();doc.sync_reference_counts()
    used=sorted({i for group in groups for i in doc[group.parts]})
    remap={old:new for new,old in enumerate(used)}
    for group in groups:edit.replace_section(doc,group,'parts',content=[remap[i] for i in doc[group.parts]])
    parts.content=[parts[i] for i in used]


def turret_bones(armature, doc=None):
    """Bones the model marks as turret parts, as (yaw, pitch) candidates."""
    bones = []
    if doc is not None:
        for part in core_behaviors.read_turret_parts(doc):
            name = part['bone_name']
            if name and name in armature.pose.bones:
                bones.append(name)
    if not bones:
        bones = [bone.name for bone in armature.data.bones
                 if 'Turret' in bone.name or 'turret' in bone.name]
    yaw = bones[0] if bones else ''
    pitch = ''
    for name in bones[1:]:
        if 'Pitch' in name or 'Y' in name:
            pitch = name
            break
    return yaw, pitch


def has_behaviour(armature):
    """Whether any bone carries our aiming constraints."""
    for pose_bone in armature.pose.bones:
        for constraint in pose_bone.constraints:
            if constraint.name in ('SC2 Aim', 'SC2 Aim Limit'):
                return True
    return False
