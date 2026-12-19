"""Scene clip definitions and isolated native animation snapshots."""
import base64
import copy
import json
import uuid
import zlib
import bpy
from . import animations, archive, event_edit, track_sets
from ..core import animation_edit as edit, animations as core_anim
from ..core.document import M3Document, M3Section

ADDED='sc2_m3_clip_definitions'
REMOVED='sc2_m3_removed_clips'
EXCLUDED='sc2_m3_excluded_actions'


def _clone(source, target, record):
    """Detach every nested section, including unknown tracks and event payloads."""
    result=record.desc.instance(record.desc.instances_to_bytearray([record]))
    for name, field in record.desc.fields.items():
        value=getattr(record,name)
        if getattr(field,'ref_to','') and value.entries:
            original=source[value]
            section=M3Section(desc=original.desc,index_entry=None,
                references=[getattr(result,name)],content=[])
            target.append(section)
            section_index=len(target)-1
            section.content=[_clone(source,target,v) if hasattr(v,'desc') else v for v in original]
            ref=getattr(result,name);ref.index=section_index;ref.entries=len(section)
        elif hasattr(value,'desc') and not hasattr(value,'entries'):
            setattr(result,name,_clone(source,target,value))
    return result


def apply(doc,arm):
    removed=set(json.loads(arm.get(REMOVED,'[]')))
    sequences=edit.section(doc,doc.model,'sequences',2)
    groups=edit.section(doc,doc.model,'sequence_transformation_groups')
    keep=[i for i,s in enumerate(sequences) if core_anim.text_of(doc[s.name]) not in removed]
    sequences.content=[sequences[i] for i in keep]
    groups.content=[groups[i] for i in keep if i<len(groups)]
    collections=edit.section(doc,doc.model,'sequence_transformation_collections',4)
    for name,spec in json.loads(arm.get(ADDED,'{}')).items():
        if spec.get('source'):
            source=M3Document.load_bytes(zlib.decompress(base64.b64decode(spec['source'])))
            original=next(i for i,s in enumerate(source[source.model.sequences])
                          if core_anim.text_of(source[s.name])==spec['clip'])
            seq=_clone(source,doc,source[source.model.sequences][original])
            group=_clone(source,doc,source[source.model.sequence_transformation_groups][original])
            indices=[]
            for index in source[source[source.model.sequence_transformation_groups][original].stc_indices]:
                entry=_clone(source,doc,source[source.model.sequence_transformation_collections][index])
                label=core_anim.text_of(source[source[source.model.sequence_transformation_collections][index].name])
                if label in (spec['clip'],spec['clip']+'_full'):
                    edit.replace_section(doc,entry,'name').content_from_string(name+('_full' if label.endswith('_full') else ''))
                indices.append(len(collections));collections.content.append(entry)
        else:
            seq=sequences.desc.instance();group=groups.desc.instance()
            seq.anim_ms_start=spec['start'];seq.anim_ms_end=spec['end']
            seq.replay_start=seq.replay_end=1;seq.ms_blend=100
            entry=collections.content_add();indices=[len(collections)-1]
            edit.replace_section(doc,entry,'name').content_from_string(name)
            from ..core import priority as core_priority
            entry.priority=int(core_priority.default_priority(name))
        seq.id=seq.index=len(sequences)
        edit.replace_section(doc,seq,'name').content_from_string(name)
        edit.replace_section(doc,group,'name').content_from_string(name)
        edit.replace_section(doc,group,'stc_indices',content=indices)
        sequences.content.append(seq);groups.content.append(group)
    doc.resolve();doc.sync_reference_counts()
    edit.sync_sts(doc)
    doc.resolve();doc.sync_reference_counts()
    return doc


def _name(arm,name):
    if not isinstance(name,str) or not name.strip() or not name.isascii() or any(ord(c)<32 or ord(c)==127 for c in name):
        raise ValueError('请输入有效的 SC2 ASCII 动画名称')
    name=name.strip()
    occupied=set(animations.clip_names(arm))
    if not arm.get('sc2_m3_from_scene'):
        doc=track_sets._doc(arm)
        occupied.update(core_anim.text_of(doc[s.name]) for s in doc[doc.model.sequences])
    if name in occupied:raise ValueError('动画片段名称已存在：'+name)
    return name


def _index(owner,extra=()):
    actions=animations.model_actions(owner)+list(extra)
    mapping={a.get(animations.CLIP_PROP,a.name):a.name for a,_ in actions}
    owner[animations.ACTIONS_PROP]=mapping;owner[animations.CLIPS_PROP]='\n'.join(mapping)
    animations.store_action_ids(owner,[a for a,_ in actions])
    owner[animations.ACTION_SLOTS_PROP]=json.dumps({a[animations.ACTION_ID_PROP]:s.identifier for a,s in actions if s})
    if owner.type=='ARMATURE' and hasattr(owner,'sc2_m3_clip_items'):
        items=owner.sc2_m3_clip_items;items.clear()
        for name in mapping:items.add().clip_name=name


def _tag(action,name):
    from .clip_edit import EXPLICIT_NAME_PROP
    action[animations.CLIP_PROP]=name;action[EXPLICIT_NAME_PROP]=name
    action[animations.ACTION_ID_PROP]=uuid.uuid4().hex;action.use_fake_user=True


def create(arm,name,start=0,end=1000):
    name=_name(arm,name)
    if start<0 or end<=start:raise ValueError('片段需要有效起止时间')
    action=bpy.data.actions.new(name);_tag(action,name)
    action[animations.CLIP_START_PROP]=int(start);action[animations.CLIP_END_PROP]=int(end)
    action[animations.RATE_PROP]=bpy.context.scene.render.fps/bpy.context.scene.render.fps_base
    for key,value in ((animations.FLAGS_PROP,0),(animations.FREQUENCY_PROP,0),
                      (animations.SPEED_PROP,0.),(animations.BLEND_PROP,100)):
        action[key]=value
    slot,_=animations._channelbag(action,arm)
    if not arm.get('sc2_m3_from_scene'):
        values=json.loads(arm.get(ADDED,'{}'));values[name]={'start':int(start),'end':int(end)}
        arm[ADDED]=json.dumps(values)
    _index(arm,[(action,slot)]);animations.assign_action(arm,action)
    return action


def duplicate(arm,old,new):
    new=_name(arm,new)
    source_action=animations.action_for_clip(arm,old)
    if source_action is None:raise ValueError('动画片段不存在：'+old)
    definitions=json.loads(arm.get(ADDED,'{}'))
    if not arm.get('sc2_m3_from_scene'):
        doc=track_sets._doc(arm);track_sets.apply(doc,arm)
        definitions[new]={'clip':old,'source':base64.b64encode(zlib.compress(doc.to_bytes(),9)).decode('ascii')}
    settings={prop:json.loads(arm.get(prop,'{}')) for prop in (track_sets.LAYOUT_PROP,track_sets.DEFAULT_PROP)}
    owners=[arm]+list(arm.children)
    sources=[(o,a,s) for o in owners for a,s in animations.model_actions(o) if a.get(animations.CLIP_PROP)==old]
    result=None
    for owner,action,slot in sources:
        cloned=action.copy();cloned.name=new if owner==arm else owner.name+'_'+new;_tag(cloned,new)
        cloned_slot=next((s for s in cloned.slots if slot and s.identifier==slot.identifier),None)
        _index(owner,[(cloned,cloned_slot)])
        if owner==arm:result=cloned
    for event in list(event_edit.events(arm)):
        if event.get(event_edit.CLIP_PROP)==old:
            cloned=event.copy();cloned[event_edit.CLIP_PROP]=new
            for collection in event.users_collection:collection.objects.link(cloned)
    for prop,values in settings.items():
        if old in values:values[new]=copy.deepcopy(values[old])
        arm[prop]=json.dumps(values)
    arm[ADDED]=json.dumps(definitions)
    animations.assign_action(arm,result)
    from . import animation_sets
    animation_sets.remap(arm,old,new,copy=True)
    return result


def remove(arm,name):
    if name not in animations.clip_names(arm):raise ValueError('动画片段不存在：'+name)
    for owner in [arm]+list(arm.children):
        linked=[a for a,_ in animations.model_actions(owner) if a.get(animations.CLIP_PROP)==name]
        if not linked:continue
        excluded=set(json.loads(owner.get(EXCLUDED,'[]')))
        for action in linked:
            if animations.ACTION_ID_PROP not in action:action[animations.ACTION_ID_PROP]=uuid.uuid4().hex
            excluded.add(action[animations.ACTION_ID_PROP]);action.use_fake_user=True
        owner[EXCLUDED]=json.dumps(sorted(excluded))
        if owner.animation_data and owner.animation_data.action in linked:owner.animation_data.action=None
        _index(owner)
    definitions=json.loads(arm.get(ADDED,'{}'))
    if name in definitions:del definitions[name]
    else:
        removed=set(json.loads(arm.get(REMOVED,'[]')));removed.add(name);arm[REMOVED]=json.dumps(sorted(removed))
    arm[ADDED]=json.dumps(definitions)
    for prop in (track_sets.LAYOUT_PROP,track_sets.DEFAULT_PROP):
        values=json.loads(arm.get(prop,'{}'));values.pop(name,None);arm[prop]=json.dumps(values)
    for event in list(event_edit.events(arm)):
        if event.get(event_edit.CLIP_PROP)==name:bpy.data.objects.remove(event,do_unlink=True)
    remaining=animations.clip_names(arm)
    from . import animation_sets
    animation_sets.remap(arm,name)
    if remaining:animations.assign_clip(arm,remaining[0])
