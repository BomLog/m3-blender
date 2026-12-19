"""M3 node/material channels authored as real Blender armature Action curves."""
import json
import uuid
import math
import bpy
from ..core import animation_edit as edit, animations as core_anim
from ..core.schema import structures, M3FieldStructure
from . import animations, nodes, material_authoring, materials, scene_model

BINDINGS = 'sc2_m3_parameter_bindings'
TOKEN = 'sc2_m3_parameter_target'
PREFIX = 'sc2_m3_anim_'
NODE_TAGS = {'light':'LITE','camera':'CAM_','force':'FOR_','projection':'PROJ',
             'particle_copy':'PARC',
             'particle':'PAR_','ribbon':'RIB_','spline_ribbon':'RIB_',
             'warp':'WRP_','shadow_box':'SHBX','billboard':'BBSC','ik':'IKJT','physics':'PHRB','joint':'PHYJ'}
KINDS = {'FloatAnimationReference':'sdr3','Vector2AnimationReference':'sd2v',
         'Vector3AnimationReference':'sd3v','ColorAnimationReference':'sdcc',
         'UInt32AnimationReference':'sdu3','UInt16AnimationReference':'sdu6',
         'Int16AnimationReference':'sds6','FlagAnimationReference':'sdfg'}
LAYER_KEYS = {'color_value':'color','color_multiply':'rgb_multiply','color_add':'rgb_add',
              'color_brightness':'alpha','uv_flipbook_frame':'flipbook_frame'}
IMPORTED = {'particle':'sc2_m3_particle','ribbon':'sc2_m3_ribbon','force':'sc2_m3_force',
            'particle_copy':'sc2_m3_particle_copy',
            'projection':'sc2_m3_projection','light':'sc2_m3_light','camera':'sc2_m3_camera',
            'warp':'sc2_m3_warp','shadow_box':'sc2_m3_shadow_box','billboard':'sc2_m3_billboard','ik':'sc2_m3_ik',
            'physics':'sc2_m3_physics','joint':'sc2_m3_joint'}


def bindings(armature):
    return json.loads(armature.get(BINDINGS,'{}'))


def label(armature,spec):
    target=find_target(armature,spec)
    detail = spec.get('slot','')
    if target and 'point' in spec:
        from . import spline_authoring as spline
        try:detail = f'控制点 {spline.point_index(target,spec["point"])+1}'
        except ValueError:detail = '控制点已删除'
    return (target.name if target else '目标已删除')+' / '+detail+' '+spec['field']


def unbind(armature,prop):
    current=bindings(armature)
    current.pop(prop,None)
    for action,slot in animations.model_actions(armature):
        for layer in action.layers:
            for strip in layer.strips:
                bag=strip.channelbag(slot) if slot else None
                if bag:
                    for curve in list(bag.fcurves):
                        if curve.data_path==f'["{prop}"]':bag.fcurves.remove(curve)
    if prop in armature:del armature[prop]
    index=armature.sc2_m3_parameter_targets.find(prop)
    if index>=0:armature.sc2_m3_parameter_targets.remove(index)
    armature[BINDINGS]=json.dumps(current,ensure_ascii=False)
    from . import track_sets
    layout = track_sets.configured(armature)
    changed = False
    for rules in layout.values():
        for rule in rules.values():
            if prop in rule.get('parameters',()):
                rule['parameters'].remove(prop)
                changed = True
    if changed:
        armature[track_sets.LAYOUT_PROP] = json.dumps(layout,ensure_ascii=False)


def _all_model_materials(armature):
    from . import special_materials
    direct = list(scene_model._materials_of(scene_model.candidate_meshes(armature)))
    seen = {m.as_pointer() for m in direct}
    result = list(direct)
    for mat in direct:
        if special_materials.kind_of(mat) == 'composite':
            for item in special_materials.get_spec(mat).get('sections', ()):
                sub = bpy.data.materials.get(item.get('material', ''))
                if sub is not None and sub.as_pointer() not in seen:
                    seen.add(sub.as_pointer())
                    result.append(sub)
    return result


def find_target(armature,spec):
    for prop,item in bindings(armature).items():
        if item==spec:
            pointer=armature.sc2_m3_parameter_targets.get(prop)
            if pointer:return pointer.object if spec['type']=='node' else pointer.material
    candidates=armature.children if spec['type']=='node' else _all_model_materials(armature)
    matches=[item for item in candidates if item.get(TOKEN)==spec['target']]
    if len(matches)>1:raise ValueError('复制的动画目标身份重复，请重新绑定通道')
    return matches[0] if matches else None


def token(target):
    if TOKEN not in target: target[TOKEN]=uuid.uuid4().hex
    return target[TOKEN]


def node_kind(obj):
    kind=obj.get(nodes.NODE_PROP)
    if kind in NODE_TAGS:return kind
    return next((kind for kind,prop in IMPORTED.items() if prop in obj),None)


def reference_kind(reference):
    kind=KINDS.get(reference.desc.history.name)
    if kind is None:raise ValueError('该字段不支持参数动画')
    return kind


def default_value(reference):
    value=reference.default
    if isinstance(value,(int,float)):return float(value)
    if hasattr(value,'r'):return tuple(getattr(value,a)/255 for a in ('r','g','b','a'))
    return tuple(getattr(value,a) for a in ('x','y','z') if hasattr(value,a))


def _bind(armature,target,spec,reference,value=None):
    reference_kind(reference)
    current=bindings(armature)
    identity = token(target)
    # A copied target must get its own identity even when its first binding is
    # for a different field from every existing binding on the original.
    owners = []
    for prop,item in current.items():
        pointer = armature.sc2_m3_parameter_targets.get(prop)
        if item['target']==identity and pointer:
            owner = pointer.object if item['type']=='node' else pointer.material
            if owner is not None:owners.append(owner)
    if owners and target not in owners:
        identity = target[TOKEN] = uuid.uuid4().hex
    spec=dict(spec,target=identity)
    for prop,existing in current.items():
        if existing==spec:
            if find_target(armature,existing)==target:return prop
            target[TOKEN]=uuid.uuid4().hex
            spec['target']=target[TOKEN]
            break
    prop=PREFIX+uuid.uuid4().hex
    source=None
    if not armature.get('sc2_m3_from_scene'):
        from . import archive
        from ..core.document import M3Document
        raw=archive.load(armature)
        if raw and not (spec['type']=='node' and nodes.NODE_PROP in target):
            source=M3Document.load_bytes(raw)
            from . import clip_edit
            clip_edit.apply_source_names(source,armature)
            if spec['type']=='material':
                index=target.get(materials.MATERIAL_INDEX_PROP,-1)
                refs=source[source.model.material_references]
                if not 0<=index<len(refs):
                    source=None
                elif spec.get('slot','').startswith('section:') or spec.get('slot','') == '':
                    pass
                else:
                    existing_layer=(getattr(source[source.model.materials_standard][refs[index].material_index],
                                            'layer_'+spec['slot']) if refs[index].type==1 else None)
                    if existing_layer is None or not existing_layer.entries:source=None
            if 'point' in spec:
                from . import spline_authoring as spline
                if spline.point_index(target,spec['point'],source=True)<0:
                    source=None
            if source is not None:
                reference=resolve_target(source,armature,spec,{},source=True)
                value=default_value(reference)
    current[prop]=spec
    pointer=armature.sc2_m3_parameter_targets.add();pointer.name=prop
    if spec['type']=='node':pointer.object=target
    else:pointer.material=target
    armature[prop]=default_value(reference) if value is None else value
    armature.id_properties_ui(prop).update(description=f"{target.name}: {spec['field']}")
    armature[BINDINGS]=json.dumps(current,ensure_ascii=False)
    if source is not None:
        clips={clip.name:clip for clip in core_anim.read_clips(source)}
        for action,slot in animations.model_actions(armature):
            clip=clips.get(action.get(animations.CLIP_PROP))
            track=clip.tracks.get(reference.header.id) if clip else None
            if track is None or not track.values:continue
            rate=float(action.get(animations.RATE_PROP,30.))
            if slot is None:slot,bag=animations._channelbag(action,armature)
            else:
                layer=action.layers[0] if action.layers else action.layers.new('Base')
                strip=layer.strips[0] if layer.strips else layer.strips.new(type='KEYFRAME')
                bag=strip.channelbag(slot,ensure=True)
            width=len(track.values[0]) if isinstance(track.values[0],tuple) else 1
            for axis in range(width):
                keys=[]
                for time,sample in zip(track.frames,track.values):
                    component=sample[axis] if isinstance(sample,tuple) else sample
                    if track.kind=='sdcc':component/=255
                    keys.append((time*rate/1000,component))
                curve=animations._write_curve(bag,f'["{prop}"]',axis,keys,'M3 Parameters')
                if curve and reference.header.interpolation==0:
                    for point in curve.keyframe_points:point.interpolation='CONSTANT'
    return prop


def bind_node(armature,obj,field):
    kind=node_kind(obj)
    if obj.parent!=armature or kind is None:raise ValueError('请选择该模型的灯光、相机或特效节点')
    entry=structures[NODE_TAGS[kind]].get_version(nodes.SECTION_VERSION[kind]).instance()
    reference=getattr(entry,field,None)
    if reference is None or not hasattr(reference,'header'):raise ValueError('该字段不是动画字段')
    value=(obj.get(nodes.VALUE_PROP) or {}).get(field)
    return _bind(armature,obj,dict(type='node',kind=kind,field=field),reference,value)


def bind_spline(armature,obj,index,field):
    from . import spline_authoring as spline
    if not spline.supported(obj) or obj.parent!=armature:
        raise ValueError('请选择该模型的样条丝带')
    if field not in spline.SCALARS:
        raise ValueError('请选择控制点速度、速度系数、偏航或俯仰动画字段')
    items = spline.controls(obj)
    spline.check_index(items,index)
    reference = getattr(structures['SRIB'].get_version(0).instance(),field)
    token = spline.point_token(obj,index)
    return _bind(armature,obj,dict(type='node',kind=node_kind(obj),point=token,field=field),
                 reference,items[index][field])


MATERIAL_STRUCT_MAP = {
    None: ('MAT_', 20),
    'displacement': ('DIS_', 4),
    'composite': ('CMP_', 2),
    'terrain': ('TER_', 1),
    'volume': ('VOL_', 0),
    'creep': ('CREP', 1),
    'volumenoise': ('VON_', 0),
    'splatterrainbake': ('STBM', 0),
}


def bind_material_property(armature, material, field, section_index=-1):
    """Bind a material-level animatable parameter (Standard parallax_height, DIS/VOL/VON, or Composite section alpha_factor)."""
    from . import special_materials
    if material not in _all_model_materials(armature):
        raise ValueError('请选择该模型使用的材质')
    kind = special_materials.kind_of(material)
    if kind == 'composite':
        if section_index < 0:
            raise ValueError('Composite 材质请指定要制作动画的子层序号')
        entry = structures['CMS_'].get_version(0).instance()
        reference = getattr(entry, field, None)
        if reference is None or not hasattr(reference, 'header'):
            raise ValueError('该字段不是动画字段')
        spec = special_materials.get_spec(material)
        enabled = [s for s in spec.get('sections', ()) if s.get('enabled', True) and s.get('material')]
        if not 0 <= section_index < len(enabled):
            raise ValueError('合成子层序号超出范围')
        value = float(enabled[section_index].get('opacity', 1.0)) if field == 'alpha_factor' else None
        return _bind(armature, material, dict(type='material', slot=f'section:{section_index}', field=field), reference, value)
    tag, ver = MATERIAL_STRUCT_MAP[kind]
    entry = structures[tag].get_version(ver).instance()
    reference = getattr(entry, field, None)
    if reference is None or not hasattr(reference, 'header'):
        raise ValueError('该材质类型不支持此动画字段')
    if kind is None:
        value = material_authoring.editable_record(material, armature).get(field)
    else:
        sp = special_materials.get_spec(material)
        value = sp.get(field)
    return _bind(armature, material, dict(type='material', slot='', field=field), reference, value)


def bind_material(armature,material,slot,field):
    if material not in _all_model_materials(armature):
        raise ValueError('请选择该模型使用的材质')
    if slot == '' or slot.startswith('section:'):
        idx = int(slot.split(':', 1)[1]) if slot.startswith('section:') else -1
        return bind_material_property(armature, material, field, section_index=idx)
    if slot not in material_authoring.SLOTS:raise ValueError('材质图层不存在')
    entry=structures['LAYR'].get_version(26).instance()
    reference=getattr(entry,field,None)
    if reference is None or not hasattr(reference,'header'):raise ValueError('该字段不是动画字段')
    spec=material_authoring.editable_record(material,armature)['layers'].get(slot)
    if spec is None or spec.get('disabled'):raise ValueError('请先创建该材质图层')
    value=spec.get(LAYER_KEYS.get(field,field))
    if value is None:
        value={'color_multiply':1.,'color_brightness':1.,'uv_tiling':(1.,1.)}.get(field)
    return _bind(armature,material,dict(type='material',slot=slot,field=field),reference,value)


def _find_doc_material_entry(doc, armature, mat):
    from ..core import materials as core_materials
    refs = doc[doc.model.material_references]
    index = mat.get(materials.MATERIAL_INDEX_PROP, -1)
    if not 0 <= index < len(refs):
        # Look up by name among all material entries (e.g., newly authored special material)
        for rec in core_materials.read_materials(doc):
            if rec['name'] == mat.name:
                index = rec['index']
                break
    if not 0 <= index < len(refs):
        raise ValueError('找不到动画绑定的材质')
    ref = refs[index]
    model_field = core_materials.MATERIAL_TYPE_TO_MODEL_REFERENCE.get(ref.type)
    if not model_field or not hasattr(doc.model, model_field):
        raise ValueError('不支持的材质引用类型')
    section = doc[getattr(doc.model, model_field)]
    if not 0 <= ref.material_index < len(section):
        raise ValueError('材质索引越界')
    return ref.type, section[ref.material_index]


def resolve_target(doc,armature,spec,node_entries,source=False):
    if spec['type']=='node':
        obj=find_target(armature,spec)
        if obj is None:raise ValueError('动画绑定的节点已删除，请先移除该参数绑定')
        entry=node_entries.get(obj.name)
        if entry is None:
            kind=spec['kind'];index=obj.get(IMPORTED.get(kind,''),-1)
            values=doc[getattr(doc.model,nodes.SECTION_FIELD[kind])]
            if not 0 <= index < len(values):raise ValueError(f'{obj.name}: 找不到动画目标节点')
            entry=values[index]
        if 'point' in spec:
            from . import spline_authoring as spline
            index = spline.point_index(obj,spec['point'],source=source)
            points = doc[entry.spline]
            if not 0<=index<len(points):
                raise ValueError('找不到动画绑定的样条控制点')
            entry = points[index]
    else:
        mat=find_target(armature,spec)
        if mat is None:
            raise ValueError('动画绑定的材质已删除，请先移除该参数绑定')
        slot = spec.get('slot', '')
        mat_type, mat_entry = _find_doc_material_entry(doc, armature, mat)
        if slot == '':
            entry = mat_entry
        elif slot.startswith('section:'):
            if mat_type != 3:
                raise ValueError('找不到动画绑定的 Composite 材质')
            sec_idx = int(slot.split(':', 1)[1])
            cms_list = doc[mat_entry.sections]
            if not 0 <= sec_idx < len(cms_list):
                raise ValueError('找不到动画绑定的 Composite 子层')
            entry = cms_list[sec_idx]
        else:
            field_name = 'creepLayer' if mat_type == 7 and slot == 'creep' else 'layer_' + slot
            if not hasattr(mat_entry, field_name):
                raise ValueError('该材质类型没有图层：' + slot)
            layers=doc[getattr(mat_entry, field_name)]
            if not len(layers):raise ValueError('动画绑定的材质层已移除，请先移除该参数绑定')
            entry=layers[0]
    reference=getattr(entry,spec['field'],None)
    if reference is None or not hasattr(reference,'header'):raise ValueError('目标版本不支持此动画字段')
    reference_kind(reference)
    return reference


def _write_keys(doc,block,kind,values):
    keys=edit.replace_section(doc,block,'keys')
    for value in values:
        if kind in ('sdr3','sdu3','sdu6','sds6','sdfg'):
            keys.content.append(float(value) if kind=='sdr3' else int(round(value)))
        else:
            item=keys.content_add()
            axes=('r','g','b','a') if kind=='sdcc' else ('x','y') if kind=='sd2v' else ('x','y','z')
            for axis,component in zip(axes,value):
                setattr(item,axis,round(max(0,min(1,component))*255) if kind=='sdcc' else float(component))


def _live_animation_references(doc):
    """Ignore detached source sections left behind while rebuilding controls."""
    pending=[doc.model]
    seen=set()
    while pending:
        item=pending.pop()
        if id(item) in seen:continue
        seen.add(id(item))
        if item.desc.history.name in KINDS:
            yield item
            continue
        for field in item.desc.fields.values():
            if not isinstance(field,M3FieldStructure):continue
            value=getattr(item,field.name)
            if field.desc.history.name in ('Reference','SmallReference'):
                if value.entries and value.index:
                    section=doc[value]
                    if section and not section.desc.history.primitive:pending.extend(section)
            else:pending.append(value)


def apply(doc,armature,node_entries):
    current=bindings(armature)
    if not current:return {}
    groups=edit.clip_groups(doc)
    collections=doc[doc.model.sequence_transformation_collections]
    clips={clip.name:clip for clip in core_anim.read_clips(doc)}
    used=set(core_anim.animation_owners(doc))
    for collection in collections:used.update(doc[collection.anim_ids])
    next_id=0x60000000
    doc.resolve();doc.sync_reference_counts()
    owners={}
    for reference in _live_animation_references(doc):
        owners.setdefault(reference.header.id,set()).add(id(reference))
    targets={}
    for prop,spec in current.items():
        reference=resolve_target(doc,armature,spec,node_entries)
        original=reference.header.id
        shared='point' in spec and original and len(owners.get(original,()))>1
        if original==0 or shared:
            while next_id in used:next_id+=1
            reference.header.id=next_id;used.add(next_id)
            if shared:
                # Preserve all original clips, including those without authored
                # curves. Never overwrite the track still used by another point.
                for collection in collections:
                    values=edit.tracks(doc,collection)
                    if original in values:
                        values[next_id]=values[original]
                        edit.write_tracks(doc,collection,values)
        targets[prop]=reference
    actions=animations.model_actions(armature)
    linear=set()
    for action,slot in actions:
        for curve in scene_model._curves_of(action,slot):
            if any(p.interpolation!='CONSTANT' for p in curve.keyframe_points):
                linear.add(curve.data_path)
    paths={curve.data_path for action,slot in actions for curve in scene_model._curves_of(action,slot)}
    for prop,reference in targets.items():
        if f'["{prop}"]' in paths:
            reference.header.interpolation=int(f'["{prop}"]' in linear)
    for action,slot in actions:
        name=action.get(animations.CLIP_PROP)
        curves=scene_model._curves_of(action,slot)
        selected={prop:[c for c in curves if c.data_path==f'["{prop}"]' and not c.mute]
                  for prop in current}
        selected={prop:curves for prop,curves in selected.items() if curves}
        if not selected:continue
        if name not in groups:raise ValueError(f'{action.name}: 参数动画没有对应的 M3 片段')
        indices=list(doc[groups[name].stc_indices])
        if not indices:raise ValueError(f'{name}: 缺少动画轨道集')
        clip=clips[name];rate=float(action.get(animations.RATE_PROP,30.))
        for prop,curves in selected.items():
            reference=targets[prop];kind=reference_kind(reference)
            identifier=reference.header.id
            collection=next((collections[i] for i in indices if identifier in doc[collections[i].anim_ids]),collections[indices[0]])
            values=edit.tracks(doc,collection)
            blocks=edit.section(doc,collection,kind)
            block=blocks.content_add()
            constant=all(p.interpolation=='CONSTANT' for c in curves for p in c.keyframe_points)
            reference.header.flags=6
            key_times={int(round(p.co.x/rate*1000)) for c in curves for p in c.keyframe_points}
            # Header interpolation is shared by clips. With any linear clip,
            # preserve step changes to M3's millisecond precision using a hold
            # sample immediately before each discontinuity.
            if reference.header.interpolation:
                key_times.update(int(round(p.co.x/rate*1000))-1 for c in curves
                                 for i,p in enumerate(c.keyframe_points) if i>0 and
                                 c.keyframe_points[i-1].interpolation=='CONSTANT')
            samples=set() if constant else {int(round(frame/rate*1000)) for frame in
                range(math.ceil(clip.start_ms*rate/1000),math.floor(clip.end_ms*rate/1000)+1)}
            times=sorted({clip.start_ms,clip.end_ms}|{t for t in key_times|samples if clip.start_ms<=t<=clip.end_ms})
            baseline=default_value(reference)
            components=list(baseline) if isinstance(baseline,tuple) else [baseline]
            output=[]
            for time in times:
                value=components.copy()
                for curve in curves:
                    if curve.array_index<len(value):value[curve.array_index]=curve.evaluate(time*rate/1000)
                if not all(math.isfinite(v) for v in value):raise ValueError('参数动画含非有限数值')
                output.append(tuple(value) if len(value)>1 else value[0])
            edit.replace_section(doc,block,'frames',content=times)
            block.flags=reference.header.interpolation;block.fend=clip.end_ms
            _write_keys(doc,block,kind,output)
            values[identifier]=(kind,block)
            edit.write_tracks(doc,collection,values)
    doc.resolve();doc.sync_reference_counts()
    return {prop:reference.header.id for prop,reference in targets.items()}
