"""Native behavior records with explicit validation and editable bone selection."""
import bpy
from . import nodes
from ..core import animations,animation_edit as edit


def chain(arm,base,target):
    if base not in arm.data.bones or target not in arm.data.bones:raise ValueError('IK 骨骼不存在')
    result=[];bone=arm.data.bones[target]
    while bone:
        result.append(bone.name)
        if bone.name==base:break
        bone=bone.parent
    if bone is None or len(result)<3:raise ValueError('IK 起点和末端必须属于至少三根骨骼的父子链')
    return result[::-1]


def append(doc,section,obj,bone_index):
    kind=obj[nodes.NODE_PROP];entry=section.content_add()
    if hasattr(entry,'bone'):entry.bone=bone_index
    if kind=='billboard':entry.up.w=entry.forward.w=1.
    nodes.write_values(entry,obj.get(nodes.VALUE_PROP) or {})
    if kind=='ik':write_ik(doc,entry,obj)
    return True


def write_ik(doc,entry,obj):
    names=[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]
    for field in ('bone_base','bone_target'):
        name=obj.get('sc2_m3_ik_'+field)
        if name:
            if name not in names:raise ValueError('IK 骨骼不存在：'+name)
            setattr(entry,field,names.index(name))
    if max(entry.bone_base,entry.bone_target)>=len(names):raise ValueError('IK 骨骼索引无效')
    bones=chain(obj.parent,names[entry.bone_base],names[entry.bone_target])
    edit.replace_section(doc,entry,'dependents',content=[names.index(n) for n in bones[1:]])


def validate(doc):
    ref=getattr(doc.model,'shadow_boxes',None)
    if ref is not None and len(doc[ref])>1:raise ValueError('每个模型只能有一个 ShadowBox')
    seen=set()
    for entry in doc[doc.model.billboards]:
        if entry.bone in seen:raise ValueError('同一骨骼不能有重复 Billboard 行为')
        if entry.billboard_type not in range(7):raise ValueError('Billboard 类型必须在 0–6 范围')
        seen.add(entry.bone)
