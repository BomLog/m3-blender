"""Explicit unused-leaf removal, with staged armature data and rollback."""
import base64
import json
import zlib
import bpy
from . import animations,archive,bone_edit,importer,scene_model
from .conversion import _properties
from .bone_structure import ORIGINAL
from ..core import bone_structure as core
from ..core.document import M3Document


def _path_targets(path,name):
    escaped=bpy.utils.escape_identifier(name)
    return any(path.startswith(prefix+'["'+escaped+'"]') for prefix in ('pose.bones','bones','data.bones'))


def _settings(arm,name,names):
    """Protect named bindings; remap pending numeric settings before export."""
    index=names.index(name);edits=[]
    from . import track_sets,behaviour_rig
    for obj in [arm]+list(arm.children_recursive):
        if any(obj.get(field)==name for field in bone_edit.NAME_FIELDS):raise ValueError(obj.name+'：骨骼仍有名称绑定')
        if name in json.loads(obj.get('sc2_m3_joint_bones','[]')):raise ValueError(obj.name+'：骨骼仍被关节引用')
        if any(point.get('bone')==name for point in json.loads(obj.get('sc2_m3_spline_controls','[]'))):
            raise ValueError(obj.name+'：骨骼仍被样条控制点引用')
    for sets in track_sets.configured(arm).values():
        for rule in sets.values():
            if name in rule.get('bones',()) or name in rule.get('bone_channels',{}):raise ValueError('骨骼仍被轨道集引用')
    for rule in (arm.get(behaviour_rig.BEHAVIORS_PROP) or {}).values():
        if name in rule.get('bones',()) or name in rule.get('parts',{}):raise ValueError('骨骼仍被炮塔引用')
    for target,field,value in bone_edit.binding_snapshot(arm):
        if getattr(target,'id',None)==arm.data:
            raise ValueError('驱动器直接引用骨架数据；请先改为通过骨架对象访问，再删除骨骼')
        if value==name or field=='data_path' and _path_targets(value,name):
            raise ValueError('骨骼仍被父级绑定、约束或驱动器引用')
    for obj in bpy.data.objects:
        if obj.type=='MESH' and scene_model.mesh_armature(obj)==arm and name in obj.vertex_groups:
            raise ValueError(obj.name+'：请先移除该骨骼的顶点组')
        owners=[obj]+(list(obj.pose.bones) if obj.pose else [])
        for owner in owners:
            for constraint in owner.constraints:
                for target in getattr(constraint,'targets',()):
                    if target.target==arm and target.subtarget==name:raise ValueError('骨骼仍被 Armature 约束引用')
        if obj.pose:
            for bone in obj.data.bones:
                for field in ('bbone_custom_handle_start','bbone_custom_handle_end'):
                    if getattr(bone,field,None)==arm.data.bones[name]:raise ValueError('骨骼仍被 B-Bone 控制柄引用')
            for bone in obj.pose.bones:
                if bone.custom_shape_transform==arm.pose.bones[name]:raise ValueError('骨骼仍被自定义显示变换引用')
    for obj in [arm]+list(arm.children_recursive):
        for field in ('sc2_m3_node_values','sc2_m3_native_values'):
            if field not in obj:continue
            values=_properties(obj)[field]
            for key in ('bone','bone1','bone2','bone0','bone_base','bone_target','bone_end'):
                if key not in values:continue
                value=int(values[key])
                if value==index:raise ValueError(obj.name+'：骨骼仍被 '+key+' 引用')
                if value not in core.SENTINELS and not 0<=value<len(names):raise ValueError(obj.name+'：无效骨骼索引')
                if index<value<len(names):values[key]=value-1
            edits.append((obj,field,values))
    return edits


def _curves(actions,name,native):
    """Only unchanged one-key importer defaults may be discarded."""
    result=[]
    for action,slot in actions:
        current=animations.curve_signatures(action,slot)
        baseline=json.loads(action.get(animations.CURVES_PROP,'{}'))
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    if slot and bag.slot_handle!=slot.handle:continue
                    for curve in bag.fcurves:
                        if not _path_targets(curve.data_path,name):continue
                        key=curve.data_path+'#'+str(curve.array_index)
                        if (not native or len(curve.keyframe_points)!=1 or curve.modifiers or
                                key not in baseline or current.get(key)!=baseline[key]):
                            raise ValueError(action.name+'：骨骼存在用户关键帧或修改过的默认曲线')
                        point=curve.keyframe_points[0]
                        props={k:getattr(curve,k) for k in ('extrapolation','mute','lock','select','color_mode','auto_smoothing')}
                        props['color']=tuple(curve.color)
                        keyprops={k:getattr(point,k) for k in ('interpolation','easing','amplitude','back','period',
                            'handle_left_type','handle_right_type','type','select_control_point','select_left_handle','select_right_handle')}
                        keyprops.update({k:tuple(getattr(point,k)) for k in ('co','handle_left','handle_right')})
                        result.append((bag,curve,curve.data_path,curve.array_index,curve.group.name if curve.group else None,props,keyprops))
        handled={item[1] for item in result}
        if any(_path_targets(c.data_path,name) and c not in handled for c in scene_model._curves_of(action,slot)):
            raise ValueError(action.name+'：该动作结构尚不支持骨骼删除')
    return result


def _restore_curve(item):
    bag,_,path,index,group,props,keyprops=item
    curve=bag.fcurves.new(path,index=index,**({'group_name':group} if group else {}))
    for key,value in props.items():setattr(curve,key,value)
    curve.keyframe_points.add(1);point=curve.keyframe_points[0]
    for key,value in keyprops.items():setattr(point,key,value)
    curve.update()


def _remove_curve(item):
    item[0].fcurves.remove(item[1])


def remove(arm,name):
    actions=bone_edit.editable_actions(arm)
    # Driver/custom ID references need not increment ID.users. Replacing this
    # datablock would silently detach them from the edited skeleton.
    if set(bpy.data.user_map().get(arm.data,()))-{arm}:
        raise ValueError('骨架数据仍被其他数据块直接引用，不能替换骨架数据')
    if name not in arm.data.bones:raise ValueError('骨骼不存在：'+name)
    if len(arm.data.bones)<2 or arm.data.bones[name].children:raise ValueError('只能删除没有子骨骼的非唯一骨骼')
    if arm.pose.bones[name].constraints:raise ValueError('请先清除待删除骨骼的约束')
    if not arm.visible_get() or bpy.context.view_layer.objects.get(arm.name)!=arm:raise ValueError('请先显示目标骨架')
    names=importer.bone_order(arm);raw=archive.load(arm)
    native=bool(raw) and not arm.get('sc2_m3_from_scene')
    if not native:names=list(arm.data.bones.keys())
    if set(names)!=set(arm.data.bones.keys()):raise ValueError('请先恢复未登记的骨骼增删或改名')
    index=names.index(name);edits=_settings(arm,name,names)
    curves=_curves(actions,name,native)
    data=None
    if native:
        doc=M3Document.load_bytes(raw)
        if len(doc[doc.model.bones])!=len(names):raise ValueError('原生骨骼数量不一致')
        core.remove_unused(doc,[index]);doc.prune_unreferenced();data=doc.to_bytes()
        # Duplicated clips retain whole source documents, including EVNT indices.
        from .clip_lifecycle import ADDED
        definitions=json.loads(arm.get(ADDED,'{}'))
        for definition in definitions.values():
            if not definition.get('source'):continue
            source=M3Document.load_bytes(zlib.decompress(base64.b64decode(definition['source'])))
            source_count=len(source[source.model.bones])
            if source_count>len(names):raise ValueError('复制片段骨架与当前骨架不同，不能删除')
            if index>=source_count:continue  # Bone appended after this snapshot.
            core.remove_unused(source,[index]);source.prune_unreferenced()
            definition['source']=base64.b64encode(zlib.compress(source.to_bytes(),9)).decode('ascii')
        if definitions:edits.append((arm,ADDED,json.dumps(definitions)))
    for block in (arm,arm.data):
        animation=block.animation_data
        if animation and any(_path_targets(c.data_path,name) for c in animation.drivers):raise ValueError('骨骼存在驱动器')
    for action,slot in animations.model_actions(arm.data):
        if any(_path_targets(c.data_path,name) for c in scene_model._curves_of(action,slot)):
            raise ValueError('骨架数据上仍有引用此骨骼的动作')
    blocks=list(dict.fromkeys([arm]+[a for a,_ in actions]+[o for o,_,_ in edits]))
    saved=[(block,_properties(block)) for block in blocks]
    unchanged={a for a,_ in actions if a.get(animations.REST_PROP)==animations.rest_signature(arm)}
    original=arm.data;staged=None;helper=None;removed=[];success=False
    active=bpy.context.view_layer.objects.active;selected=list(bpy.context.selected_objects)
    mode=active.mode if active else 'OBJECT'
    try:
        if active and active.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        staged=original.copy();helper=bpy.data.objects.new('SC2 Bone Delete Staging',staged)
        bpy.context.scene.collection.objects.link(helper)
        for obj in bpy.context.selected_objects:obj.select_set(False)
        helper.select_set(True);bpy.context.view_layer.objects.active=helper
        bpy.ops.object.mode_set(mode='EDIT');staged.edit_bones.remove(staged.edit_bones[name])
        bpy.ops.object.mode_set(mode='OBJECT')
        new_rest=animations.rest_signature(helper)
        if data is not None:
            if ORIGINAL not in arm:arm[ORIGINAL]=arm[archive.SOURCE_PROP]
            archive.store(arm,data,arm.get(archive.PATH_PROP,''))
        for obj,field,value in edits:obj[field]=value
        arm[importer.BONE_ORDER_PROP]=[n for n in names if n!=name]
        for action,_ in actions:
            if animations.CURVES_PROP in action:
                baseline=json.loads(action[animations.CURVES_PROP])
                action[animations.CURVES_PROP]=json.dumps({k:v for k,v in baseline.items() if not _path_targets(k,name)})
            if action in unchanged:action[animations.REST_PROP]=new_rest
        for item in curves:
            _remove_curve(item);removed.append(item)
        arm.data=staged
        success=True
    except Exception:
        if arm.data!=original:arm.data=original
        for item in removed:_restore_curve(item)
        for block,props in saved:
            for key in list(block.keys()):
                if key not in props:del block[key]
            for key,value in props.items():block[key]=value
        raise
    finally:
        if helper:
            if helper.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
            bpy.data.objects.remove(helper,do_unlink=True)
        if not success and staged:bpy.data.armatures.remove(staged)
        for obj in bpy.context.selected_objects:obj.select_set(False)
        for obj in selected:obj.select_set(True)
        bpy.context.view_layer.objects.active=active
        if active and mode=='POSE':bpy.ops.object.mode_set(mode='POSE')
        bpy.context.view_layer.update()
    if success and original.users==0:
        label=original.name;bpy.data.armatures.remove(original);staged.name=label
