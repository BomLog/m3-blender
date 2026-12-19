"""Rename a model bone without changing native bone indices or animation IDs."""
import json
import bpy
from . import archive,animations,importer,scene_model
from .conversion import _properties
from ..core.document import M3Document
from ..core import animation_edit

ORIGINAL='sc2_m3_before_bone_rename'
NAME_FIELDS=('sc2_m3_bone','sc2_m3_node_bone','sc2_m3_event_bone',
             'sc2_m3_ik_bone_base','sc2_m3_ik_bone_target')


def path_name(path,old,new):
    before=animations.bone_path(old)
    after=animations.bone_path(new)
    return after+path[len(before):] if path.startswith(before) else path


def property_edits(arm,old,new):
    from . import track_sets,behaviour_rig,spline_authoring,physics_authoring
    changes=[]
    for obj in [arm]+list(arm.children_recursive):
        for field in NAME_FIELDS:
            if obj.get(field)==old:changes.append((obj,field,new))
        if 'sc2_m3_parts' in obj:
            parts=obj['sc2_m3_parts'].split(', ')
            changes.append((obj,'sc2_m3_parts',', '.join(new if n==old else n for n in parts)))
        if physics_authoring.BONES in obj:
            names=json.loads(obj[physics_authoring.BONES])
            changes.append((obj,physics_authoring.BONES,json.dumps([new if n==old else n for n in names])))
        if spline_authoring.CONTROLS in obj:
            values=json.loads(obj[spline_authoring.CONTROLS])
            for point in values:
                if point.get('bone')==old:point['bone']=new
            changes.append((obj,spline_authoring.CONTROLS,json.dumps(values)))
    if track_sets.LAYOUT_PROP in arm:
        layout=track_sets.configured(arm)
        for sets in layout.values():
            for spec in sets.values():
                spec['bones']=[new if n==old else n for n in spec.get('bones',[])]
                channels=spec.get('bone_channels',{})
                if old in channels:channels[new]=channels.pop(old)
        changes.append((arm,track_sets.LAYOUT_PROP,json.dumps(layout)))
    if behaviour_rig.BEHAVIORS_PROP in arm:
        values=_properties(arm)[behaviour_rig.BEHAVIORS_PROP]
        for spec in values.values():
            spec['bones']=[new if n==old else n for n in spec['bones']]
            parts=spec.get('parts',{})
            if old in parts:parts[new]=parts.pop(old)
        changes.append((arm,behaviour_rig.BEHAVIORS_PROP,values))
    return changes


def binding_snapshot(arm):
    """Blender also renames outside bindings; retain even unresolved destinations.

    Simply renaming back on failure would capture previously unresolved bindings
    to the new name. Restore those fields exactly after Blender's reverse rename.
    """
    saved=[]
    for obj in bpy.data.objects:
        if obj.parent==arm:saved.append((obj,'parent_bone',obj.parent_bone))
        owners=[obj]+(list(obj.pose.bones) if obj.type=='ARMATURE' and obj.pose else [])
        for owner in owners:
            for constraint in owner.constraints:
                for target,field in (('target','subtarget'),('pole_target','pole_subtarget')):
                    if getattr(constraint,target,None)==arm and hasattr(constraint,field):
                        saved.append((constraint,field,getattr(constraint,field)))
    for block in bpy.data.user_map():
        data=getattr(block,'animation_data',None)
        if not data:continue
        for curve in data.drivers:
            for variable in curve.driver.variables:
                for target in variable.targets:
                    if target.id in (arm,arm.data):
                        for field in ('bone_target','data_path'):
                            saved.append((target,field,getattr(target,field)))
    return saved


def editable_actions(arm):
    """Common ownership and preview guard for transactional skeleton editing."""
    if arm is None or arm.type!='ARMATURE':raise ValueError('请选择模型骨架')
    if bpy.context.mode not in ('OBJECT','POSE'):raise ValueError('请先退出编辑模式')
    if arm.data.users>1 or arm.library or arm.data.library:raise ValueError('请先将共享或链接骨架设为本地独立数据')
    actions=animations.model_actions(arm);owned={a for a,_ in actions}
    for action,slot in actions:
        if action.library:raise ValueError(action.name+'：请先将链接动作复制为本地动作')
        if len(action.slots)>1:raise ValueError(action.name+'：改名前请将多槽动作拆分为独立动作')
    for obj in bpy.data.objects:
        if obj==arm:continue
        animation=obj.animation_data
        used=([animation.action]+[s.action for t in animation.nla_tracks for s in t.strips]) if animation else []
        indexed=set((obj.get(animations.ACTIONS_PROP) or {}).values())
        identities=set(json.loads(obj.get(animations.ACTION_IDS_PROP,'{}')).values())
        if (owned.intersection(used) or indexed.intersection(a.name for a in owned) or
                identities.intersection(a.get(animations.ACTION_ID_PROP) for a in owned)):
            raise ValueError('动作由另一对象共用，请先复制为独立动作：'+obj.name)
    if any(c.name.startswith(('SC2 Behavior Preview','SC2 Physics')) for bone in arm.pose.bones for c in bone.constraints):
        raise ValueError('请先清除行为/物理预览，再修改骨骼名')
    return actions


def rename(arm,old,new):
    actions=editable_actions(arm)
    if not isinstance(new,str) or not new.isascii() or any(ord(c)<32 or ord(c)==127 for c in new):
        raise ValueError('骨骼名请使用 ASCII，且不能包含控制字符')
    new=new.strip()
    if not new or len(new)>63:
        raise ValueError('骨骼名需要 1–63 个 ASCII 字符')
    if old not in arm.data.bones:raise ValueError('原骨骼不存在：'+old)
    if old==new:return
    if new in arm.data.bones:raise ValueError('骨骼名已存在：'+new)
    meshes=[obj for obj in bpy.data.objects if obj.type=='MESH' and scene_model.mesh_armature(obj)==arm]
    if any(old in obj.vertex_groups and new in obj.vertex_groups for obj in meshes):
        raise ValueError('目标名称与已有顶点组冲突')
    names=importer.bone_order(arm);raw=archive.load(arm);native=raw and not arm.get('sc2_m3_from_scene')
    data=None
    if native:
        if set(names)!=set(arm.data.bones.keys()):raise ValueError('骨架已有未登记的结构修改，请先恢复原骨骼名')
        doc=M3Document.load_bytes(raw);bones=doc[doc.model.bones]
        if len(names)!=len(bones):raise ValueError('原生骨骼数量不一致')
        name=animation_edit.replace_section(doc,bones[names.index(old)],'name')
        name.content_from_string(new);doc.prune_unreferenced();data=doc.to_bytes()
    edits=property_edits(arm,old,new)
    blocks=list(dict.fromkeys([arm]+[obj for obj,_,_ in edits]+[a for a,_ in actions]))
    saved=[(block,_properties(block)) for block in blocks]
    groups=[(group,group.name) for obj in meshes for group in obj.vertex_groups]
    bindings=binding_snapshot(arm)
    paths=[(curve,curve.data_path) for action,slot in actions for curve in scene_model._curves_of(action,slot)]
    rest=animations.rest_signature(arm)
    unchanged_rest={a for a,_ in actions if a.get(animations.REST_PROP)==rest}
    try:
        bone=arm.data.bones[old]
        bone.name=new
        if bone.name!=new:raise ValueError('Blender 未接受目标骨骼名')
        for obj in meshes:
            if old in obj.vertex_groups:obj.vertex_groups[old].name=new
        for curve,path in paths:curve.data_path=path_name(path,old,new)
        for action,_ in actions:
            if animations.CURVES_PROP in action:
                signatures=json.loads(action[animations.CURVES_PROP])
                action[animations.CURVES_PROP]=json.dumps({path_name(k,old,new):v for k,v in signatures.items()})
            if action in unchanged_rest:action[animations.REST_PROP]=animations.rest_signature(arm)
        for obj,field,value in edits:obj[field]=value
        if importer.BONE_ORDER_PROP in arm:arm[importer.BONE_ORDER_PROP]=[new if n==old else n for n in names]
        if data is not None:
            if ORIGINAL not in arm:arm[ORIGINAL]=arm[archive.SOURCE_PROP]
            archive.store(arm,data,arm.get(archive.PATH_PROP,''))
    except Exception:
        if new in arm.data.bones:arm.data.bones[new].name=old
        for group,name in groups:group.name=name
        for target,field,value in bindings:
            if getattr(target,field)!=value:setattr(target,field,value)
        for curve,path in paths:curve.data_path=path
        for block,props in saved:
            for key in list(block.keys()):
                if key not in props:del block[key]
            for key,value in props.items():block[key]=value
        raise
    bpy.context.view_layer.update()
