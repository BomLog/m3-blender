"""Hit-test and attachment volumes with editable dimensions and bone-local transforms."""
import bpy
from mathutils import Matrix
from . import references
from .convert import rot_fix_matrix
from ..core.model_builder import _write_matrix
from ..core.references import VOLUME_SHAPES

KIND = 'sc2_m3_volume_kind'
SIZE = 'sc2_m3_volume_size'
SHAPE = 'sc2_m3_volume_shape'
MANAGED = 'sc2_m3_edit_volumes'


def _unique_volume_name(armature, base):
    existing = {o.name for o in armature.children if KIND in o} | {o.name for o in bpy.data.objects}
    if base not in existing:
        return base
    suffix = 1
    while f'{base} {suffix:02d}' in existing:
        suffix += 1
    return f'{base} {suffix:02d}'


def add(context, armature, kind, bone_name, shape=0, size=(1,1,1), name=None):
    if kind not in ('tight','fuzzy','target','shield') or shape not in (0,1,2,3):
        raise ValueError('体积类型或形状无效')
    if bone_name not in armature.data.bones:
        raise ValueError('请指定有效骨骼')
    if kind == 'tight' and any(o.get(KIND) == 'tight' for o in armature.children):
        raise ValueError('每个模型只允许一个 HitTestTight')
    default_label = {'tight':'HitTestTight','fuzzy':'HitTestFuzzy',
                     'target':'Vol_Target','shield':'Vol_Shield'}[kind]
    if name:
        label = name
    elif kind in ('target', 'shield', 'fuzzy'):
        label = _unique_volume_name(armature, default_label)
    else:
        label = default_label
    record = dict(name=label,shape=VOLUME_SHAPES[shape],sizes=size,vertices=[],faces=[],
                  matrix=None,bone=list(armature.data.bones).index(armature.data.bones[bone_name]))
    obj = references._create_volume(context,armature,[b.name for b in armature.data.bones],
        record,references._collection(context,armature,'hit_tests' if kind in ('tight','fuzzy')
                                     else 'attachment_volumes'),(.9,.5,.1,1),'Volume')
    obj[KIND]=kind;obj[SIZE]=tuple(size);obj[SHAPE]=shape
    armature[MANAGED]=True
    if kind in ('target','shield'):
        obj['sc2_m3_attachment']=-1
    return obj


def local_matrix(obj, armature):
    """Inverse of references._attach, including Blender's bone-tail offset."""
    if any(value <= 0 for value in obj.scale):
        raise ValueError(f'{obj.name}: 体积不允许负缩放或零缩放')
    bone=armature.data.bones.get(obj.parent_bone)
    offset=Matrix.Translation((0,bone.length,0)) if bone else Matrix.Identity(4)
    return rot_fix_matrix @ offset @ obj.matrix_parent_inverse @ obj.matrix_basis


def _section(doc, field, version):
    reference=getattr(doc.model,field)
    if reference.index:
        section=doc[reference.index];section.content=[]
        return section
    return doc.section_for_reference(doc.model,field,version=version)


def apply(doc, armature, bone_names):
    if not armature.get(MANAGED): return
    index={name:i for i,name in enumerate(bone_names)}
    model=doc.model;model.hittest_tight.bone=-1
    original_fuzzy=list(doc[model.hittests])
    original_volumes=list(doc[model.attachment_volumes])
    original_addons={field:list(doc[getattr(model,field)]) for field in
                     ('attachment_volumes_addon0','attachment_volumes_addon1') if hasattr(model,field)}
    volume_sources=[]
    seen_volume_names=set()
    fuzzy=_section(doc,'hittests',1)
    volumes=_section(doc,'attachment_volumes',0)
    count_tight=0
    for obj in armature.children:
        kind=obj.get(KIND)
        if not kind: continue
        if kind in ('target', 'shield'):
            vname = attachment_name(obj)
            if vname in seen_volume_names:
                raise ValueError(f'{obj.name}: 附着体积命名冲突（{vname} 已存在，请重命名或使用自动编号）')
            seen_volume_names.add(vname)
        source=int(obj.get('sc2_m3_volume_source',-1))
        imported=not obj.get('sc2_m3_volume_new',True)
        if obj.parent_bone not in index and not (imported and not obj.parent_bone):
            raise ValueError(f'{obj.name}: 体积骨骼不存在')
        size=tuple(obj.get(SIZE,(1,1,1)))
        shape=int(obj.get(SHAPE,0))
        required=3 if shape==0 else 1 if shape==1 else 2 if shape in (2,3) else 0
        if not imported and any(v <= 0 for v in size[:required]):
            raise ValueError(f'{obj.name}: 体积尺寸必须为正数')
        bone=index.get(obj.parent_bone,-1)
        if kind=='tight':
            count_tight+=1
            if count_tight>1: raise ValueError('每个模型只允许一个 HitTestTight')
            entry=model.hittest_tight;entry.bone=bone
        elif kind=='fuzzy':
            if imported and 0 <= source < len(original_fuzzy):
                entry=original_fuzzy[source];fuzzy.content.append(entry)
            else: entry=fuzzy.content_add()
            entry.bone=bone
        else:
            if imported and 0 <= source < len(original_volumes):
                entry=original_volumes[source];volumes.content.append(entry)
                old_bone=entry.bone0
                if entry.bone1==old_bone: entry.bone1=bone
                if entry.bone2==old_bone: entry.bone2=bone
                entry.bone0=bone
            else:
                entry=volumes.content_add()
                entry.bone0=entry.bone1=entry.bone2=bone
            volume_sources.append(source if imported else -1)
            # ATT_ and ATVL are associated by bone. Give every authored volume a
            # distinct identity even when Target and Shield share a scene parent.
            if obj.get('sc2_m3_volume_new', True):
                bone=helper_bone(doc,bone,obj.name)
                for point in doc[doc.model.attachment_points]:
                    text=doc[point.name].content_to_string() if point.name.entries else ''
                    if text == attachment_name(obj): point.bone=bone
                entry.bone0=entry.bone1=entry.bone2=bone
        entry.shape=shape
        entry.size0,entry.size1,entry.size2=size
        _write_matrix(entry.matrix,local_matrix(obj,armature).transposed())
    # Observed vanilla models carry one zero in each addon array per volume.
    for field in ('attachment_volumes_addon0','attachment_volumes_addon1'):
        if hasattr(model,field):
            original=original_addons[field]
            _section(doc,field,0).content=[original[i] if 0 <= i < len(original) else 0
                                         for i in volume_sources]


def attachment_name(obj):
    return 'Ref_'+obj.name[4:] if obj.name.startswith('Vol_') else obj.name


def helper_bone(doc, parent, name):
    """An unanimated identity child inherits its parent's pose and bind space."""
    model=doc.model
    bones=doc[model.bones.index];rests=doc[model.bone_rests.index]
    index=len(bones);entry=bones.content_add()
    doc.section_for_reference(entry,'name').content_from_string('_Volume_'+name)
    entry.parent=parent;entry.id=index+1
    entry.rotation.default.w=1
    entry.scale.default.x=entry.scale.default.y=entry.scale.default.z=1
    rests.content.append(rests.desc.instance(rests.desc.instances_to_bytearray([rests[parent]])))
    return index


def update_display(obj):
    """Rebuild the wire primitive after size/shape edits; preserve transforms."""
    builder=references._primitive_bmesh(VOLUME_SHAPES[int(obj[SHAPE])],tuple(obj[SIZE]))
    builder.to_mesh(obj.data);builder.free();obj.data.update()
