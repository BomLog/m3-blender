"""Bake a Blender target camera into the selected M3 effect-object clip."""
import bpy
from mathutils import Matrix
from . import effect_transforms,parameter_animation,animations,scene_model

CONSTRAINT='SC2 Camera Target'


def bind(camera,target):
    if camera is None or parameter_animation.node_kind(camera)!='camera':raise ValueError('请选择 M3 相机')
    if target is None or target==camera or target.parent==camera:raise ValueError('请选择独立的相机目标')
    effect_transforms.enable(camera)
    constraint=camera.constraints.get(CONSTRAINT) or camera.constraints.new('TRACK_TO')
    constraint.name=CONSTRAINT;constraint.target=target;constraint.track_axis='TRACK_NEGATIVE_Z';constraint.up_axis='UP_Y'
    constraint.mute=False
    return constraint


def bake(context,camera,clip,start,end):
    constraint=camera.constraints.get(CONSTRAINT)
    if constraint is None or constraint.target is None:raise ValueError('先指定相机目标')
    if end<start or end-start>10000:raise ValueError('烘焙范围必须为 1–10001 帧')
    if clip not in {a.get(animations.CLIP_PROP,a.name) for a,s in animations.model_actions(camera.parent)}:
        raise ValueError('模型片段不存在')
    scene=context.scene;original=scene.frame_current;muted=constraint.mute
    samples=[]
    try:
        constraint.mute=False
        for frame in range(start,end+1):
            scene.frame_set(frame);context.view_layer.update()
            graph=context.evaluated_depsgraph_get();evaluated=camera.evaluated_get(graph)
            parent=camera.parent.evaluated_get(graph)
            bone=parent.pose.bones[camera.parent_bone]
            space=parent.matrix_world@bone.matrix@Matrix.Translation((0,bone.length,0))@camera.matrix_parent_inverse
            basis=space.inverted()@evaluated.matrix_world
            rebuilt=Matrix.LocRotScale(*basis.decompose())
            if max(abs(rebuilt[r][c]-basis[r][c]) for r in range(4) for c in range(4))>1e-5:
                raise ValueError('相机目标烘焙产生剪切，请改用没有非均匀缩放的父骨骼')
            samples.append(basis)
        constraint.mute=True
        effect_transforms.bind_action(camera,camera.parent,clip)
        camera.rotation_mode='QUATERNION'
        previous=None
        for frame,matrix in enumerate(samples,start):
            scene.frame_set(frame);context.view_layer.update();camera.matrix_basis=matrix
            q=camera.rotation_quaternion.copy()
            if previous and previous.dot(q)<0:q.negate()
            camera.rotation_quaternion=q;previous=q
            for path in ('location','rotation_quaternion','scale'):camera.keyframe_insert(path,frame=frame)
        for curve in scene_model._curves_of(camera.animation_data.action,camera.animation_data.action_slot):
            if curve.data_path in ('location','rotation_quaternion','scale'):
                for key in curve.keyframe_points:
                    if start<=key.co.x<=end:key.interpolation='LINEAR'
    except Exception:
        constraint.mute=muted;raise
    finally:scene.frame_set(original)
