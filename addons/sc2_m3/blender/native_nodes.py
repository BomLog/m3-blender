"""Explicit native node edits, independent copies and recorded deletion intent."""
import json
import math
import uuid
import bpy
from . import nodes,animations,archive
from ..core import animation_edit as edit,animations as core_anim
from ..core.document import M3Document

VALUES='sc2_m3_native_values'
COPY='sc2_m3_native_copy'
ROSTER='sc2_m3_native_node_roster'
DELETED='sc2_m3_native_node_deleted'


def identity(obj):
    from .parameter_animation import IMPORTED,node_kind
    kind=node_kind(obj)
    key=IMPORTED.get(kind)
    return (kind,int(obj[key])) if key and key in obj else None


def remember(arm):
    arm[ROSTER]=json.dumps(sorted({identity(o) for o in arm.children if identity(o) and not o.get(COPY)}))


def needs_build(arm):
    if json.loads(arm.get(DELETED,'[]')):return True
    if any(any(k in o for k in (VALUES,COPY,'sc2_m3_collision_geometry','sc2_m3_joint_frames','sc2_m3_collision_shapes')) for o in arm.children):return True
    roster={tuple(v) for v in json.loads(arm.get(ROSTER,'[]'))}
    return bool(roster-{identity(o) for o in arm.children if not o.get(COPY)})


def values(obj):
    from . import node_parameters
    ident=identity(obj)
    if ident is None:return dict(obj.get(nodes.VALUE_PROP) or {})
    doc=M3Document.load_bytes(archive.load(obj.parent))
    entry=doc[getattr(doc.model,nodes.SECTION_FIELD[ident[0]])][ident[1]]
    aliases={'material':'material_reference_index','fov':'field_of_view','aspect':'aspect_ratio',
             'near':'near_clip' if ident[0]=='camera' else 'near','far':'far_clip' if ident[0]=='camera' else 'far'}
    result={}
    for key,(_label,default) in node_parameters.PARAMETERS[ident[0]].items():
        value=getattr(entry,aliases.get(key,key),default)
        if ident[0]=='particle' and entry.desc.version>=17 and key in (
                'emit_speed_randomize','lifespan_randomize','mass_randomize','world_space'):
            value=int(entry.bit_get('additional_flags',key))
        value=getattr(value,'default',value)
        if key=='fov':value=math.degrees(value)
        if hasattr(value,'r'):value=tuple(getattr(value,a)/255 for a in 'rgba')
        elif hasattr(value,'x'):value=tuple(getattr(value,a) for a in 'xyzw'[:len(default)])
        result[key]=value
    if ident[0]=='physics' and entry.physics_shape.entries:
        shape=doc[entry.physics_shape][0]
        result.update(shape=shape.shape,size=(shape.size0,shape.size1,shape.size2))
    result.update(dict(obj.get(VALUES) or {}))
    return result


def set_values(obj,settings,bone=None):
    if bone is not None and bone not in obj.parent.data.bones:raise ValueError('请选择有效骨骼')
    ident=identity(obj)
    if ident is None:
        current=dict(obj.get(nodes.VALUE_PROP) or {});current.update(settings);obj[nodes.VALUE_PROP]=current
    else:
        current=dict(obj.get(VALUES) or {});current.update(settings);obj[VALUES]=current
    if obj.type=='LIGHT' and 'shape' in settings:
        obj.data.type=nodes.BLENDER_LIGHT_TYPES.get(int(settings['shape']),'POINT')
    if obj.type=='MESH' and (obj.get(nodes.NODE_PROP)=='shadow_box' or 'sc2_m3_shadow_box' in obj):
        if any(k in settings for k in ('length','width','height')):
            full=values(obj)
            x=max(0.05,float(full.get('width',10.0)))*0.5
            y=max(0.05,float(full.get('length',10.0)))*0.5
            z=max(0.05,float(full.get('height',10.0)))*0.5
            coords=[(-x,-y,-z),(x,-y,-z),(x,y,-z),(-x,y,-z),(-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z)]
            if len(obj.data.vertices)==8:
                for v,co in zip(obj.data.vertices,coords):v.co=co
                obj.data.update()
    if bone is not None:
        obj[nodes.BONE_PROP]=bone;obj.parent_bone=bone;obj.parent_type='BONE'


def duplicate(obj):
    from . import parameter_animation as params,clip_lifecycle
    if not identity(obj) and obj.get(nodes.NODE_PROP) not in nodes.SECTION_FIELD:raise ValueError('请选择可编辑节点')
    clone=obj.copy()
    if obj.data:clone.data=obj.data.copy()
    for collection in obj.users_collection:collection.objects.link(clone)
    if identity(obj):clone[COPY]=uuid.uuid4().hex
    if identity(obj):clone[VALUES]=values(obj)
    if params.TOKEN in clone:del clone[params.TOKEN]
    # Copy actions and remap all object NLA references without assigning slots.
    copied={}
    for action,slot in animations.model_actions(obj):
        other=action.copy();clip_lifecycle._tag(other,action.get(animations.CLIP_PROP,action.name));copied[action]=other
    if clone.animation_data:
        data=clone.animation_data
        if data.action in copied:data.action=copied[data.action]
        for track in data.nla_tracks:
            for strip in track.strips:
                if strip.action in copied:strip.action=copied[strip.action]
    clone[animations.ACTIONS_PROP]={a.get(animations.CLIP_PROP,a.name):a.name for a in copied.values()}
    animations.store_action_ids(clone,list(copied.values()))
    _duplicate_bindings(obj,clone)
    return clone


def _duplicate_bindings(source,target):
    """Clone edited parameter curves, not just the archived native defaults."""
    from . import parameter_animation as params,track_sets
    arm=source.parent;current=params.bindings(arm);remap={}
    for prop,spec in list(current.items()):
        if params.find_target(arm,spec)!=source:continue
        new=params.PREFIX+uuid.uuid4().hex;remap[prop]=new
        current[new]=dict(spec,target=params.token(target))
        pointer=arm.sc2_m3_parameter_targets.add();pointer.name=new;pointer.object=target
        arm[new]=arm[prop]
    arm[params.BINDINGS]=json.dumps(current)
    for action,slot in animations.model_actions(arm):
        for layer in action.layers:
            for strip in layer.strips:
                bag=strip.channelbag(slot) if slot else None
                if bag is None:continue
                for curve in list(bag.fcurves):
                    old=next((p for p in remap if curve.data_path==f'["{p}"]'),None)
                    if old is None:continue
                    copy=bag.fcurves.new(f'["{remap[old]}"]',index=curve.array_index,group_name='M3 Parameters')
                    copy.extrapolation=curve.extrapolation;copy.mute=curve.mute
                    copy.keyframe_points.add(len(curve.keyframe_points))
                    for a,b in zip(curve.keyframe_points,copy.keyframe_points):
                        b.co=a.co
                        for key in ('interpolation','easing','amplitude','back','period','handle_left_type','handle_right_type'):
                            setattr(b,key,getattr(a,key))
                        b.handle_left=a.handle_left;b.handle_right=a.handle_right
                    for modifier in curve.modifiers:
                        other=copy.modifiers.new(modifier.type)
                        for prop in modifier.bl_rna.properties:
                            if not prop.is_readonly and prop.type not in ('POINTER','COLLECTION'):
                                setattr(other,prop.identifier,getattr(modifier,prop.identifier))
                    copy.update()
    layout=track_sets.configured(arm)
    for rules in layout.values():
        for rule in rules.values():
            members=rule.get('parameters',[])
            members.extend(remap[p] for p in list(members) if p in remap)
    arm[track_sets.LAYOUT_PROP]=json.dumps(layout)


def remove(obj):
    from . import parameter_animation as params
    arm=obj.parent
    ident=identity(obj)
    if ident and not obj.get(COPY):
        removed=json.loads(arm.get(DELETED,'[]'))
        if list(ident) not in removed:removed.append(list(ident))
        arm[DELETED]=json.dumps(removed)
    for prop,spec in list(params.bindings(arm).items()):
        if params.find_target(arm,spec)==obj:params.unbind(arm,prop)
    bpy.data.objects.remove(obj,do_unlink=True)


def apply(doc,arm,entries):
    from . import clip_lifecycle,parameter_animation as params
    used=set(core_anim.animation_owners(doc));next_id=0x65000000
    for collection in doc[doc.model.sequence_transformation_collections]:used.update(doc[collection.anim_ids])
    bones={core_anim.text_of(doc[b.name]):i for i,b in enumerate(doc[doc.model.bones])}
    for obj in sorted(arm.children,key=lambda o:o.name):
        ident=identity(obj)
        if not ident:continue
        kind,index=ident;section=edit.section(doc,doc.model,nodes.SECTION_FIELD[kind],nodes.SECTION_VERSION[kind])
        if VALUES in obj or COPY in obj:nodes.prepare_section(section,kind)
        if not 0<=index<len(section):raise ValueError(obj.name+': 原生记录不存在')
        entry=section[index]
        if obj.get(COPY):
            doc.resolve();doc.sync_reference_counts()
            entry=clip_lifecycle._clone(doc,doc,entry);section.content.append(entry)
            if kind=='particle_copy':
                for source in doc[doc.model.particle_systems]:
                    indices=list(doc[source.copy_indices])
                    if index in indices:edit.replace_section(doc,source,'copy_indices',content=indices+[len(section)-1])
            # Every animation reference of the copy receives an independent ID,
            # and every clip's original track is detached under that ID.
            doc.resolve();doc.sync_reference_counts()
            pending=[entry];refs=[]
            while pending:
                record=pending.pop()
                if record.desc.history.name in params.KINDS:refs.append(record);continue
                for field in record.desc.fields.values():
                    value=getattr(record,field.name)
                    if not hasattr(value,'desc'):continue
                    if getattr(field,'ref_to',''):
                        if value.entries:pending.extend(v for v in doc[value] if hasattr(v,'desc'))
                    else:pending.append(value)
            remap={}
            for ref in refs:
                old=ref.header.id
                if not old or old not in remap:
                    while next_id in used:next_id+=1
                    fresh=next_id;used.add(fresh)
                    if old:remap[old]=fresh
                ref.header.id=remap[old] if old else fresh
            for collection in doc[doc.model.sequence_transformation_collections]:
                tracks=edit.tracks(doc,collection)
                for old,new in remap.items():
                    if old in tracks:
                        field,block=tracks[old];tracks[new]=(field,clip_lifecycle._clone(doc,doc,block))
                edit.write_tracks(doc,collection,tracks)
        entries[obj.name]=entry
        settings=dict(obj.get(VALUES) or {})
        aliases={'material':'material_reference_index','fov':'field_of_view','aspect':'aspect_ratio',
                 'near':'near_clip' if kind=='camera' else 'near','far':'far_clip' if kind=='camera' else 'far'}
        nodes.write_values(entry,{aliases.get(k,k):v for k,v in settings.items()})
        if 'fov' in settings:entry.field_of_view.default=math.radians(settings['fov'])
        if 'material' in settings:
            material=int(settings['material'])
            if not 0<=material<len(doc[doc.model.material_references]):raise ValueError(obj.name+': 材质不存在')
            entry.material_reference_index=material
        if nodes.BONE_PROP in obj:
            if obj[nodes.BONE_PROP] not in bones:raise ValueError(obj.name+': 骨骼不存在')
            if hasattr(entry,'bone'):entry.bone=bones[obj[nodes.BONE_PROP]]
        if kind=='ik' and (settings or any(k.startswith('sc2_m3_ik_bone') for k in obj.keys())):
            from .behavior_authoring import write_ik
            write_ik(doc,entry,obj)
        if kind=='joint' and ('sc2_m3_joint_frames' in obj or any(k in settings for k in ('bone1','bone2'))):
            from .physics_authoring import write_joint
            write_joint(doc,entry,obj)
        if kind=='physics' and (settings or 'sc2_m3_collision_geometry' in obj):
            from . import physics_authoring as physics
            source=doc[entry.physics_shape]
            if not source:raise ValueError(obj.name+': 物理刚体没有碰撞形状')
            if any(key in settings for key in ('shape','size')) or physics.GEOMETRY in obj:
                # PHSH sections may be shared by native bodies. Detach before
                # the legacy first-shape edit, then compound edits can reuse it.
                doc.resolve();doc.sync_reference_counts()
                content=[clip_lifecycle._clone(doc,doc,item) for item in source]
                edit.replace_section(doc,entry,'physics_shape',version=source.desc.version,content=content)
            shape=doc[entry.physics_shape][0]
            if 'shape' in settings:shape.shape=int(settings['shape'])
            if 'size' in settings:shape.size0,shape.size1,shape.size2=settings['size']
            if physics.GEOMETRY in obj and shape.shape==4:
                if shape.desc.version<2:raise ValueError('旧版 PHSH 凸包请复制为新建物理节点后编辑几何')
                physics.write_geometry(doc,shape,obj)
                from .volume_authoring import local_matrix
                from ..core.model_builder import _write_matrix
                _write_matrix(shape.matrix,local_matrix(obj,obj.parent).transposed())
    doc.resolve();doc.sync_reference_counts()


def prune(doc,arm):
    existing={identity(o) for o in arm.children if identity(o) and not o.get(COPY)}
    removed={tuple(v) for v in json.loads(arm.get(DELETED,'[]'))}
    removed.update(tuple(v) for v in json.loads(arm.get(ROSTER,'[]')) if tuple(v) not in existing)
    if not removed:return
    from .parameter_animation import _live_animation_references
    previous={r.header.id for r in _live_animation_references(doc)}
    for kind in {kind for kind,index in removed}:
        section=edit.section(doc,doc.model,nodes.SECTION_FIELD[kind],nodes.SECTION_VERSION[kind])
        indices={old:new for new,old in enumerate(i for i in range(len(section)) if (kind,i) not in removed)}
        fields={'particle':('collide_system','trail_system'),'projection':('collide_splat',)}.get(kind,())
        if kind=='particle_copy':
            for particle in doc[doc.model.particle_systems]:
                edit.replace_section(doc,particle,'copy_indices',content=[indices[i] for i in doc[particle.copy_indices] if i in indices])
        for particle in doc[doc.model.particle_systems]:
            for field in fields:
                index=getattr(particle,field,-1)
                if index>=0:setattr(particle,field,indices.get(index,-1))
        section.content=[entry for i,entry in enumerate(section) if (kind,i) not in removed]
    # Drop channels whose removed node was their last live owner.
    doc.resolve();doc.sync_reference_counts()
    live={r.header.id for r in _live_animation_references(doc)}
    orphaned=previous-live
    for collection in doc[doc.model.sequence_transformation_collections]:
        tracks=edit.tracks(doc,collection)
        filtered={i:v for i,v in tracks.items() if i not in orphaned or v[0]=='sdev'}
        if len(filtered)!=len(tracks):edit.write_tracks(doc,collection,filtered)
