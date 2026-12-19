"""Reversible Blender billboard and IK authoring previews."""
import math
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix,Quaternion,Vector
from . import exporter,behavior_authoring
from .convert import rot_fix_matrix,rot_fix_matrix_transpose
from ..core import animations

PROP='sc2_m3_behavior_preview'
PREFIX='SC2 Behavior Preview'
_busy=False


def billboard_matrix(base,camera,mode,look_at):
    """Art Tools §18: M3 -Y faces the camera, +Z follows camera up.

    World/local modes allow rotation only around the specified axis. Camera
    parallel mode depends on camera orientation, never its position.
    """
    location,rotation,scale=base.decompose()
    facing=(camera.translation-location) if look_at else camera.to_quaternion()@Vector((0,0,1))
    if facing.length_squared<1e-12:return base.copy()
    y=-facing.normalized();up=camera.to_quaternion()@Vector((0,1,0))
    x=y.cross(up)
    if x.length_squared<1e-12:
        up=camera.to_quaternion()@Vector((1,0,0));x=y.cross(up)
    x.normalize();z=x.cross(y).normalized()
    desired=Matrix((x,y,z)).transposed().to_quaternion()
    if mode==6:return Matrix.LocRotScale(location,desired,scale)
    axis=Vector((mode%3==0,mode%3==1,mode%3==2))
    if mode>=3:axis=rotation@axis
    # A Y-locked billboard cannot turn its forward axis; align its up instead.
    vector=Vector((0,0,1)) if mode%3==1 else Vector((0,-1,0))
    source=rotation@vector;target=desired@vector
    source-=axis*source.dot(axis);target-=axis*target.dot(axis)
    if min(source.length_squared,target.length_squared)<1e-12:return base.copy()
    source.normalize();target.normalize()
    angle=math.atan2(axis.dot(source.cross(target)),source.dot(target))
    return Matrix.LocRotScale(location,Quaternion(axis,angle)@rotation,scale)


@persistent
def update(scene=None,*args):
    global _busy
    if _busy:return
    scene=scene or getattr(bpy.context,'scene',None)
    if scene is None or scene.camera is None or getattr(bpy.context,'view_layer',None) is None:return
    _busy=True
    try:
        for arm in list(scene.objects):
            if arm.type!='ARMATURE' or arm.pose is None:continue
            constraints=[(bone,c) for bone in arm.pose.bones for c in bone.constraints
                if c.name.startswith(PREFIX+' Billboard') and c.target and not c.mute]
            if not constraints:continue
            # Read the unmodified animated pose; preview rotations never feed back.
            try:
                for _,c in constraints:c.mute=True
                bpy.context.view_layer.update()
                for bone,c in constraints:
                    target=c.target
                    base=arm.matrix_world@bone.matrix@rot_fix_matrix_transpose
                    result=billboard_matrix(base,scene.camera.matrix_world,int(target['mode']),bool(target['look_at']))
                    target.matrix_world=result@rot_fix_matrix
            finally:
                for _,c in constraints:c.mute=False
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


def ground_hit(terrain,point,search_up,search_down):
    """Search only the chosen terrain mesh within the authored vertical interval."""
    up=max(0.,search_up);down=max(0.,search_down)
    if up+down<=0:return None
    evaluated=terrain.evaluated_get(bpy.context.evaluated_depsgraph_get())
    inverse=evaluated.matrix_world.inverted()
    top=point+Vector((0,0,up));bottom=point-Vector((0,0,down))
    origin=inverse@top;delta=inverse@bottom-origin
    hit,position,normal,index=evaluated.ray_cast(origin,delta.normalized(),distance=delta.length)
    return evaluated.matrix_world@position if hit else None


def terrain_samples(context,arm,names,joints,terrain,start,end):
    """Bake targets in forward order so later scrubbing is deterministic."""
    original=context.scene.frame_current;result=[[] for _ in joints];previous=[None]*len(joints)
    try:
        for frame in range(start,end+1):
            context.scene.frame_set(frame);context.view_layer.update()
            for i,entry in enumerate(joints):
                point=arm.matrix_world@arm.pose.bones[names[entry.bone_target]].head
                goal=ground_hit(terrain,point,entry.search_up,entry.search_down)
                current=previous[i] if previous[i] is not None else point
                if goal is None:current=point
                else:
                    delta=goal-current;distance=delta.length
                    if distance>max(0.,entry.goal_threshold):
                        current=current+delta*(min(distance,max(0.,entry.search_speed))/distance)
                result[i].append((frame,current.copy(),goal is not None));previous[i]=current
    finally:context.scene.frame_set(original)
    return result


def clear(arm):
    for bone in (arm.pose.bones if arm.pose else ()):
        for constraint in list(bone.constraints):
            if constraint.name.startswith(PREFIX):
                constraint.driver_remove('influence');bone.constraints.remove(constraint)
    for obj in list(bpy.data.objects):
        if obj.get(PROP)==arm.name:bpy.data.objects.remove(obj,do_unlink=True)


def build(context,arm,terrain=None,start=None,end=None):
    doc=exporter.build_document(context,arm)
    names=[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]
    boards=list(doc[doc.model.billboards]);joints=list(doc[doc.model.ik_joints])
    if boards and context.scene.camera is None:raise ValueError('Billboard 预览需要场景相机')
    chains=[behavior_authoring.chain(arm,names[e.bone_base],names[e.bone_target]) for e in joints]
    if terrain is not None:
        from . import scene_model,particle_preview
        if terrain.type!='MESH' or scene_model.mesh_armature(terrain)==arm or terrain.get(PROP):
            raise ValueError('IK 地形必须是当前模型之外的独立网格')
        clip=particle_preview.current_clip(doc,arm);fps=context.scene.render.fps/context.scene.render.fps_base
        start=(round(clip.start_ms*fps/1000) if clip else context.scene.frame_start) if start is None else start
        end=(round(clip.end_ms*fps/1000) if clip else context.scene.frame_end) if end is None else end
        if end<start or end-start>2000:raise ValueError('IK 预览范围必须为 1–2001 帧')
    clear(arm);created=[]
    samples=terrain_samples(context,arm,names,joints,terrain,start,end) if terrain is not None else None
    for entry in boards:
        bone=arm.pose.bones[names[entry.bone]];mode=int(entry.billboard_type)
        target=bpy.data.objects.new(PREFIX+' '+bone.name,None)
        context.scene.collection.objects.link(target);target[PROP]=arm.name
        target['mode']=mode;target['look_at']=bool(entry.camera_look_at)
        target.hide_render=True;target.hide_set(True)
        constraint=bone.constraints.new('COPY_ROTATION');constraint.target=target
        constraint.owner_space='WORLD';constraint.target_space='WORLD'
        constraint.name=PREFIX+' Billboard'
    for index,(entry,chain) in enumerate(zip(joints,chains)):
        tip=arm.pose.bones[chain[-1]]
        target=bpy.data.objects.new('IK target '+chain[-1],None);context.scene.collection.objects.link(target)
        target[PROP]=arm.name;target.empty_display_type='SPHERE';target.empty_display_size=.12
        target.matrix_world.translation=arm.matrix_world@tip.head
        constraint=tip.constraints.new('IK');constraint.name=PREFIX+' IK';constraint.target=target
        constraint.chain_count=len(chain);constraint.use_tail=False;constraint.iterations=64
        if samples is not None:
            for frame,position,contact in samples[index]:
                target.location=position;target['contact']=float(contact)
                target.keyframe_insert('location',frame=frame);target.keyframe_insert('["contact"]',frame=frame)
            from .scene_model import _curves_of
            for curve in _curves_of(target.animation_data.action,target.animation_data.action_slot):
                for key in curve.keyframe_points:key.interpolation='LINEAR' if curve.data_path=='location' else 'CONSTANT'
            driver=constraint.driver_add('influence').driver;variable=driver.variables.new();variable.name='contact'
            variable.targets[0].id=target;variable.targets[0].data_path='["contact"]';driver.expression='contact'
            target['terrain']=terrain.name
        created.append(target)
    context.scene.frame_set(context.scene.frame_current)
    context.view_layer.update();update(context.scene);return created
