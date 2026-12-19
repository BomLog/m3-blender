"""Reversible authoring preview of Art Tools turret frames, limits and weights."""
import math
import json
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix,Quaternion,Vector
from . import behaviour_rig
from .convert import rot_fix_matrix,rot_fix_matrix_transpose

PREFIX='SC2 Behavior Preview Turret'
PROP='sc2_m3_turret_preview'
_busy=False


def aim_matrix(base,frame,target,settings):
    direction=frame.to_quaternion().inverted()@(target-frame.translation)
    if direction.length_squared<1e-12:return base.copy()
    yaw=math.atan2(direction.x,-direction.y)
    pitch=math.atan2(direction.z,math.hypot(direction.x,direction.y))
    angles=[]
    for axis,angle in (('yaw',yaw),('pitch',pitch)):
        if settings.get(axis+'_limited',False):
            angle=max(settings.get(axis+'_min',0.),min(settings.get(axis+'_max',0.),angle))
        angles.append(angle*settings.get(axis+'_weight',1.))
    turn=Quaternion((0,0,1),angles[0])@Quaternion((1,0,0),-angles[1])
    orientation=frame.to_quaternion()
    position,rotation,scale=base.decompose()
    return Matrix.LocRotScale(position,orientation@turn@orientation.inverted()@rotation,scale)


def clear(arm,behavior=None):
    for bone in arm.pose.bones:
        for constraint in list(bone.constraints):
            if constraint.name.startswith(PREFIX) and (behavior is None or constraint.target and constraint.target.get('behavior')==behavior):
                if constraint.target:
                    for name,muted in json.loads(constraint.target.get('previous_constraints','[]')):
                        previous=bone.constraints.get(name)
                        if previous:previous.mute=muted
                bone.constraints.remove(constraint)
    for obj in list(bpy.data.objects):
        if obj.get(PROP)==arm.name and (behavior is None or obj.get('behavior')==behavior):bpy.data.objects.remove(obj,do_unlink=True)


def build(context,arm,behavior,target):
    spec=behaviour_rig.configured(arm).get(behavior)
    if spec is None:raise ValueError('炮塔行为不存在：'+behavior)
    if target is None or target==arm or target.parent==arm:raise ValueError('请选择模型以外的独立瞄准目标')
    if any(name not in arm.pose.bones for name in spec['bones']):raise ValueError('炮塔部件骨骼不存在')
    for name in spec['bones']:
        if any(c.name.startswith(PREFIX) and c.target and c.target.get('behavior')!=behavior for c in arm.pose.bones[name].constraints):
            raise ValueError('该骨骼已由另一炮塔预览控制：'+name)
    clear(arm,behavior)
    for name in spec['bones']:
        helper=bpy.data.objects.new(PREFIX+' '+name,None);context.scene.collection.objects.link(helper)
        helper[PROP]=arm.name;helper['behavior']=behavior;helper['aim_target']=target.name
        old=[(c.name,c.mute) for c in arm.pose.bones[name].constraints if c.name in ('SC2 Aim','SC2 Aim Limit')]
        helper['previous_constraints']=json.dumps(old)
        for old_name,_ in old:arm.pose.bones[name].constraints[old_name].mute=True
        helper.hide_render=True;helper.hide_set(True)
        constraint=arm.pose.bones[name].constraints.new('COPY_ROTATION')
        constraint.name=PREFIX;constraint.owner_space='WORLD';constraint.target_space='WORLD';constraint.target=helper
    register();update()


@persistent
def update(scene=None,*args):
    global _busy
    if _busy:return
    scene=scene or getattr(bpy.context,'scene',None)
    if scene is None or getattr(bpy.context,'view_layer',None) is None:return
    _busy=True
    try:
        for arm in list(scene.objects):
            if arm.type!='ARMATURE' or not arm.pose:continue
            constraints=[(b,c) for b in arm.pose.bones for c in b.constraints
                if c.name.startswith(PREFIX) and c.target and not c.mute]
            if not constraints:continue
            muted=[]
            try:
                for bone,constraint in constraints:constraint.mute=True;muted.append(constraint)
                bpy.context.view_layer.update()
                bases={b.name:arm.matrix_world@b.matrix@rot_fix_matrix_transpose for b in arm.pose.bones}
                settings=behaviour_rig.configured(arm);desired={};main_directions={}
                # One group shares the main bone's target direction, keeping the
                # positional offsets documented for head/chest LookAt rigs.
                for behavior,spec in settings.items():
                    for i,name in enumerate(spec['bones']):
                        values=dict(spec);values.update(spec.get('parts',{}).get(name,{}))
                        if values.get('main',i==0):
                            main_directions[(behavior,int(values.get('group_id',1)))]=name
                entries={b.name:c for b,c in constraints}
                for bone in sorted(arm.pose.bones,key=lambda b:len(b.parent_recursive)):
                    base=bases[bone.name]
                    if bone.parent:
                        parent=bone.parent.name
                        base=desired[parent]@bases[parent].inverted()@base
                    constraint=entries.get(bone.name)
                    if constraint is not None:
                        helper=constraint.target;behavior=helper['behavior'];spec=settings.get(behavior)
                        target=scene.objects.get(helper['aim_target'])
                        if spec is not None and target is not None:
                            values=dict(spec);values.update(spec.get('parts',{}).get(bone.name,{}))
                            forward=values.get('forward')
                            local=Matrix([forward[i:i+4] for i in range(0,16,4)]).transposed() if forward else Matrix.Identity(4)
                            frame=base@local;goal=target.matrix_world.translation
                            main=main_directions.get((behavior,int(values.get('group_id',1))))
                            if main in bases and main!=bone.name:
                                goal=frame.translation+goal-bases[main].translation
                            base=aim_matrix(base,frame,goal,values)
                        helper.matrix_world=base@rot_fix_matrix
                    desired[bone.name]=base
            finally:
                for constraint in muted:constraint.mute=False
                bpy.context.view_layer.update()
    finally:_busy=False


def tick():
    update();return .1


def register():
    for handlers in (bpy.app.handlers.frame_change_post,bpy.app.handlers.render_pre):
        if update not in handlers:handlers.append(update)
    if not bpy.app.timers.is_registered(tick):bpy.app.timers.register(tick,first_interval=.1,persistent=True)


def unregister():
    for handlers in (bpy.app.handlers.frame_change_post,bpy.app.handlers.render_pre):
        if update in handlers:handlers.remove(update)
    if bpy.app.timers.is_registered(tick):bpy.app.timers.unregister(tick)
