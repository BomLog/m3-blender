"""Append bones to a native skeleton while retaining all existing indices."""
import math
import bpy
from mathutils import Vector
from . import animations,archive,importer,bone_edit
from .conversion import _properties
from .convert import rot_fix_matrix
from ..core import animation_edit,model_builder
from ..core.document import M3Document

ORIGINAL='sc2_m3_before_bone_structure'


def add_many(arm,specs):
    """Append a preset chain as one transaction, including archive/baseline edits."""
    specs=list(specs)
    if not specs:return []
    actions=bone_edit.editable_actions(arm)
    saved=[(block,_properties(block)) for block in [arm]+[a for a,_ in actions]]
    names=set(arm.data.bones.keys())
    active=bpy.context.view_layer.objects.active;selected=list(bpy.context.selected_objects)
    mode=active.mode if active else 'OBJECT'
    active_bone=arm.data.bones.active.name if arm.data.bones.active else None
    selection=[(b.name,b.select) for b in arm.pose.bones]
    added=[]
    try:
        for spec in specs:added.append(add(arm,**spec).name)
    except Exception:
        if not added:raise  # add() already restores its own failed attempt.
        if bpy.context.object and bpy.context.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        for obj in bpy.context.selected_objects:obj.select_set(False)
        bpy.context.view_layer.objects.active=arm;arm.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT')
        for bone in list(arm.data.edit_bones):
            if bone.name not in names:arm.data.edit_bones.remove(bone)
        bpy.ops.object.mode_set(mode='OBJECT')
        for block,props in saved:
            for key in list(block.keys()):
                if key not in props:del block[key]
            for key,value in props.items():block[key]=value
        arm.data.bones.active=arm.data.bones.get(active_bone) if active_bone else None
        for name,select in selection:arm.pose.bones[name].select=select
        for obj in bpy.context.selected_objects:obj.select_set(False)
        for obj in selected:obj.select_set(True)
        bpy.context.view_layer.objects.active=active
        if mode=='POSE' and active:bpy.ops.object.mode_set(mode='POSE')
        bpy.context.view_layer.update()
        raise
    return added


def add(arm,name,parent='',head=(0,0,0),tail=(0,0,.1)):
    actions=bone_edit.editable_actions(arm)
    if not isinstance(name,str) or not name.isascii() or any(ord(c)<32 or ord(c)==127 for c in name):
        raise ValueError('骨骼名称需要 ASCII 且不能包含控制字符')
    name=name.strip()
    if not name or len(name)>63 or name in arm.data.bones:raise ValueError('骨骼名须为 1–63 个字符且不能重名')
    if parent and parent not in arm.data.bones:raise ValueError('父骨骼不存在：'+parent)
    if len(head)!=3 or len(tail)!=3 or not all(math.isfinite(v) for v in (*head,*tail)):
        raise ValueError('骨骼坐标须为有限三维数值')
    if (Vector(tail)-Vector(head)).length<1e-5:raise ValueError('骨骼头尾不能重合')
    names=importer.bone_order(arm);raw=archive.load(arm)
    native=bool(raw) and not arm.get('sc2_m3_from_scene')
    if not native:names=list(arm.data.bones.keys())
    doc=M3Document.load_bytes(raw) if native else None
    if doc:
        if len(names)!=len(doc[doc.model.bones]) or set(names)!=set(arm.data.bones.keys()):
            raise ValueError('请先恢复未登记的骨骼增删或改名')
        if doc.model.bone_anim_sets.entries:raise ValueError('BSET 尚未验证，不能扩展骨架')
        if len(doc[doc.model.bone_rests])!=len(names):raise ValueError('骨骼与静止矩阵数量不一致')
    if len(names)>=32767:raise ValueError('骨骼数量超过 M3 父级索引范围')
    saved=[(block,_properties(block)) for block in [arm]+[a for a,_ in actions]]
    unchanged={a for a,_ in actions if a.get(animations.REST_PROP)==animations.rest_signature(arm)}
    active=bpy.context.view_layer.objects.active;selected=list(bpy.context.selected_objects)
    mode=active.mode if active else 'OBJECT'
    active_bone=arm.data.bones.active.name if arm.data.bones.active else None
    selection=[(b.name,b.select) for b in arm.pose.bones]
    if not arm.visible_get() or bpy.context.view_layer.objects.get(arm.name)!=arm:
        raise ValueError('请先显示目标骨架并放入当前视图层')
    try:
        if bpy.context.object and bpy.context.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.context.view_layer.objects.active=arm;arm.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT')
        bone=arm.data.edit_bones.new(name);bone.head=head;bone.tail=tail
        if parent:bone.parent=arm.data.edit_bones[parent]
        bpy.ops.object.mode_set(mode='OBJECT')
        if name not in arm.data.bones:raise ValueError('Blender 未接受新骨骼')
        if doc:
            matrix=arm.data.bones[name].matrix_local
            local=(rot_fix_matrix @ arm.data.bones[parent].matrix_local.inverted() @ matrix @ rot_fix_matrix.transposed()
                   if parent else matrix @ rot_fix_matrix.transposed())
            location,rotation,scale=local.decompose()
            section=doc[doc.model.bones];entry=section.content_add()
            animation_edit.replace_section(doc,entry,'name').content_from_string(name)
            entry.id=max([b.id for b in section]+[0])+1
            entry.parent=names.index(parent) if parent else -1
            for axis,value in zip('xyz',location):setattr(entry.location.default,axis,value)
            for axis,value in zip('wxyz',rotation):setattr(entry.rotation.default,axis,value)
            for axis,value in zip('xyz',scale):setattr(entry.scale.default,axis,value)
            rest=doc[doc.model.bone_rests].content_add()
            model_builder._write_matrix(rest.matrix,(rot_fix_matrix @ matrix.inverted()).transposed())
            # Newly appended bones may receive weights; include their index in the
            # skinning prefix without changing any existing bone's position.
            doc.model.skin_bone_count=len(section)
            if ORIGINAL not in arm:arm[ORIGINAL]=arm[archive.SOURCE_PROP]
            archive.store(arm,doc.to_bytes(),arm.get(archive.PATH_PROP,''))
        arm[importer.BONE_ORDER_PROP]=names+[name]
        for action in unchanged:action[animations.REST_PROP]=animations.rest_signature(arm)
    except Exception:
        if arm.mode!='EDIT':bpy.ops.object.mode_set(mode='EDIT')
        if name in arm.data.edit_bones:arm.data.edit_bones.remove(arm.data.edit_bones[name])
        bpy.ops.object.mode_set(mode='OBJECT')
        for block,props in saved:
            for key in list(block.keys()):
                if key not in props:del block[key]
            for key,value in props.items():block[key]=value
        raise
    finally:
        if arm.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        arm.data.bones.active=arm.data.bones.get(active_bone) if active_bone else None
        for bone_name,select in selection:arm.pose.bones[bone_name].select=select
        for obj in bpy.context.selected_objects:obj.select_set(False)
        for obj in selected:obj.select_set(True)
        bpy.context.view_layer.objects.active=active
        if mode=='POSE' and active:bpy.ops.object.mode_set(mode='POSE')
        bpy.context.view_layer.update()
    return arm.data.bones[name]
