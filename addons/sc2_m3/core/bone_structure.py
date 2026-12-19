"""Conservative unused-bone removal with explicit M3 index ownership.

Only unreferenced leaves are removable. Geometry lookup positions and animation
IDs never change; their bone indices and the parallel IREF array do. Ambiguous
native structures must be understood before allowing their indices to move.
"""
from . import animations,animation_edit

DIRECT={
    'BONE':('parent',),'REGN':('root_bone',),'BAT_':('bone',),'EVNT':('bone',),
    **{tag:('bone',) for tag in ('ATT_','LITE','PATU','PAR_','PARC','PROJ','FOR_',
        'SSGS','BBSC','SRIB','RIB_','SHBX','CAM_','WRP_')},
    'PHRB':('bone','bone_fb'),
    'PHYJ':('bone1','bone2'),'ATVL':('bone0','bone1','bone2'),
    'IKJT':('bone_base','bone_target'),
}
UNRESOLVED={'BSET','PHCL','PHCC','PHCT','IK2J','IKCC','PAOB','TMD_','VVOL'}
SENTINELS={-1,65535,4294967295}


def records(doc):
    """Include inline structures (notably MODL.hittest_tight) exactly once."""
    seen=set()
    def walk(record):
        if not hasattr(record,'desc') or id(record) in seen:return
        seen.add(id(record));yield record
        for field in record.desc.fields:
            yield from walk(getattr(record,field))
    for section in doc:
        if not section.desc.history.primitive:
            for record in section:yield from walk(record)


def inventory(doc):
    """Validate before mutation; return scalar and vector bone-index locations."""
    total=len(doc[doc.model.bones]);scalars=[];vectors=[]
    def index(value,label):
        if value not in SENTINELS and not 0<=value<total:
            raise ValueError(f'{label}: 无效骨骼索引 {value}（共 {total} 根）')
    def vector(owner,field,label):
        ref=getattr(owner,field)
        if not ref.entries:return
        section=doc[ref]
        if ref.entries!=len(doc[ref.index]):raise ValueError(label+'：共享列表长度不一致')
        for value in section:index(value,label)
        vectors.append((owner,field,list(section)))
    for record in records(doc):
        tag=record.desc.history.name
        if tag in UNRESOLVED:raise ValueError(tag+'：原生骨骼索引语义尚未验证，不能精简或删除骨骼')
        if tag=='MSEC':
            if record.node_index:raise ValueError('MSEC.node_index 非零：尚不能重映射骨架')
            # Keep index zero fixed while its interpretation remains uncertain.
            if total:scalars.append((record,'node_index',0))
        for field in DIRECT.get(tag,()):
            if not hasattr(record,field):continue
            value=getattr(record,field);index(value,tag+'.'+field)
            scalars.append((record,field,value))
        if tag=='IKJT':vector(record,'dependents','IKJT.dependents')
    vector(doc.model,'bone_lookup','MODL.bone_lookup')
    return scalars,vectors


def unused(doc):
    """Used by importer diagnostics; unresolved native payloads retain all bones."""
    try:scalars,vectors=inventory(doc)
    except ValueError:return []
    used={value for _,_,value in scalars}
    used.update(value for _,_,values in vectors for value in values)
    used.update(info[0] for info in animations.bone_animation_ids(doc).values())
    return [i for i in range(len(doc[doc.model.bones])) if i not in used]


def remove_unused(doc,indices=None):
    """Remove selected unused leaves, or all currently unused leaves, atomically."""
    if indices is not None and not indices:return 0
    scalars,vectors=inventory(doc)
    candidates=set(unused(doc))
    requested=list(candidates if indices is None else indices)
    if len(set(requested))!=len(requested) or not set(requested)<=candidates:
        raise ValueError('只能删除未被蒙皮、动画、子骨骼或节点引用的骨骼，且索引不能重复')
    if not requested:return 0
    bones=doc[doc.model.bones];rests=doc[doc.model.bone_rests]
    if len(rests)!=len(bones):raise ValueError('骨骼与静止矩阵数量不一致，不能精简')
    removed=set(requested);keep=[i for i in range(len(bones)) if i not in removed]
    if not keep:raise ValueError('不能删除模型的全部骨骼')
    mapping={old:new for new,old in enumerate(keep)}
    # All validation is complete. No references can target a removed bone.
    for record,field,value in scalars:
        if value in mapping:setattr(record,field,mapping[value])
    for owner,field,values in vectors:
        animation_edit.replace_section(doc,owner,field,content=[mapping.get(value,value) for value in values])
    bones.content=[bones[i] for i in keep]
    rests.content=[rests[i] for i in keep]
    doc.model.skin_bone_count-=sum(i<doc.model.skin_bone_count for i in removed)
    doc.sync_reference_counts()
    return len(removed)
