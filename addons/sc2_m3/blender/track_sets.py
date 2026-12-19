# -*- coding: utf-8 -*-
"""Track sets: the split body animation data the Art Tools edit per clip.

Each set is an ``STC_`` record: a name, whether it plays concurrently, and the list
of bone channels it drives.  Blender has no equivalent object, so edits are stored
on the armature and applied when the file is written.
"""

import bpy

from ..core import animations as core_animations
from . import archive
from ..core.document import M3Document

NAME_PROP = 'sc2_m3_trackset_name_%d'
CONCURRENT_PROP = 'sc2_m3_trackset_concurrent_%d'
PRIORITY_PROP = 'sc2_m3_trackset_priority_%d'
LAYOUT_PROP = 'sc2_m3_trackset_layout'
DEFAULT_PROP = 'sc2_m3_trackset_export_default'
COMPONENTS = ('location', 'rotation', 'scale')


def configured(armature):
    import json
    return json.loads(armature.get(LAYOUT_PROP, '{}'))


def configure(armature, clip, name, bones=(), anim_ids=(), concurrent=True, priority=1,
              parameters=(), bone_channels=None):
    import json
    if not clip or not name:
        raise ValueError('轨道集需要片段名和名称')
    if not 0 <= int(priority) <= 65535:
        raise ValueError('轨道集优先级必须在 0–65535 范围内')
    channels = {}
    for bone, fields in (bone_channels or {}).items():
        if isinstance(fields,str) or set(fields)-set(COMPONENTS):
            raise ValueError('骨骼通道仅支持位置、旋转和缩放')
        selected = [field for field in COMPONENTS if field in fields]
        if selected:channels[bone] = selected
    missing = (set(bones) | set(channels)) - set(armature.data.bones.keys())
    if missing:
        raise ValueError('轨道集骨骼不存在：' + '、'.join(sorted(missing)))
    layout = configured(armature)
    layout.setdefault(clip, {})[name] = dict(bones=list(dict.fromkeys(bones)),
        anim_ids=list(dict.fromkeys(map(int, anim_ids))), concurrent=bool(concurrent),
        priority=int(priority), parameters=list(dict.fromkeys(parameters)), bone_channels=channels)
    armature[LAYOUT_PROP] = json.dumps(layout, ensure_ascii=False)


def membership(armature, clip, name):
    """Editable membership, including native groups that have no local rule yet."""
    rule = configured(armature).get(clip,{}).get(name)
    if rule is not None:return rule
    for entry in sets_for_clip(armature,clip):
        if edited_name(armature,entry)!=name:continue
        channels, identifiers = {}, []
        for track in entry['tracks']:
            if track['kind']=='bone' and track['field'] in COMPONENTS:
                channels.setdefault(track['bone_name'],[]).append(track['field'])
            else:identifiers.append(track['anim_id'])
        return dict(bones=[],bone_channels=channels,anim_ids=identifiers,parameters=[],
                    concurrent=edited_concurrent(armature,entry),priority=edited_priority(armature,entry))
    return None


def remove(armature, clip, name):
    import json
    layout = configured(armature)
    layout.setdefault(clip, {})[name] = {'removed': True}
    armature[LAYOUT_PROP] = json.dumps(layout, ensure_ascii=False)


def set_export_default(armature,clip,enabled):
    import json
    values=json.loads(armature.get(DEFAULT_PROP,'{}'))
    values[clip]=bool(enabled)
    armature[DEFAULT_PROP]=json.dumps(values,ensure_ascii=False)


def apply_membership(doc, armature, parameter_ids=None):
    """Partition current tracks after all bone/material/effect tracks are written."""
    from ..core import animation_edit as edit
    layout = configured(armature)
    import json
    export_defaults=json.loads(armature.get(DEFAULT_PROP,'{}'))
    for clip in export_defaults:layout.setdefault(clip,{})
    if not layout:
        return
    groups = edit.clip_groups(doc)
    collections = edit.section(doc, doc.model, 'sequence_transformation_collections', 4)
    bone_ids = core_animations.bone_animation_ids(doc)
    bones = doc[doc.model.bones]
    names = {i: core_animations.text_of(doc[b.name]) for i, b in enumerate(bones)}
    for clip, rules in layout.items():
        if clip not in groups:
            raise ValueError(f'{clip}: 轨道集分配的片段不存在')
        group = groups[clip]
        indices = list(doc[group.stc_indices])
        # A collection can be shared by clips; detach before a per-clip edit.
        elsewhere = {i for other in groups.values() if other is not group for i in doc[other.stc_indices]}
        for position, index in enumerate(indices):
            if index in elsewhere:
                original = collections[index]
                clone = collections.desc.instance(collections.desc.instances_to_bytearray([original]))
                indices[position] = len(collections)
                collections.content.append(clone)
        entries = {core_animations.text_of(doc[collections[i].name]): i for i in indices}
        original = {name: edit.tracks(doc, collections[i]) for name, i in entries.items()}
        pool = {identifier: value for values in original.values() for identifier, value in values.items()}
        active = {name: rule for name, rule in rules.items() if not rule.get('removed')}
        destinations = {}
        for name, rule in active.items():
            channels = rule.get('bone_channels',{})
            missing = (set(rule['bones']) | set(channels)) - set(names.values())
            if missing:
                raise ValueError(f'{name}: 轨道集骨骼不存在：{", ".join(sorted(missing))}')
            wanted = set(rule['anim_ids'])
            for prop in rule.get('parameters',()):
                identifier=(parameter_ids or {}).get(prop)
                if identifier is None:
                    raise ValueError(f'{name}: 参数通道绑定已移除')
                if identifier in pool:wanted.add(identifier)
            if wanted - set(pool):
                raise ValueError(f'{name}: 指定动画 ID 不在片段 {clip} 内')
            wanted.update(identifier for identifier, (bone, field, _) in bone_ids.items()
                          if (names.get(bone) in rule['bones'] or
                              field in channels.get(names.get(bone),())) and identifier in pool)
            for identifier in wanted:
                if identifier in destinations:
                    raise ValueError(f'{clip}: 同一通道被分配给多个轨道集')
                destinations[identifier] = name
        fallback = next((n for n in entries if n not in rules and n.endswith('_full')), None)
        fallback = fallback or next((n for n in entries if n not in rules), None)
        if fallback is None:
            fallback = clip + '_full'
            while fallback in rules:
                fallback += '_rest'
        output = {name: {} for name in entries if name not in rules or name in active}
        output.setdefault(fallback, {})
        output.update({name: {} for name in active if name not in output})
        for name, values in original.items():
            for identifier, value in values.items():
                destination = destinations.get(identifier, fallback if name in rules else name)
                output[destination][identifier] = value
        for name, values in output.items():
            if name not in entries:
                entries[name] = len(collections)
                entry = collections.content_add()
                edit.replace_section(doc, entry, 'name').content_from_string(name)
            entry = collections[entries[name]]
            if name in active:
                entry.concurrent = int(active[name]['concurrent'])
                entry.priority = int(active[name]['priority'])
            edit.write_tracks(doc, entry, values)
        exported=[entries[name] for name in output if export_defaults.get(clip,True) or name in active]
        edit.replace_section(doc, group, 'stc_indices', content=exported)
    doc.resolve()
    doc.sync_reference_counts()


def _doc(armature):
    raw = archive.load(armature)
    if raw is None:
        return None
    from . import clip_edit
    return clip_edit.apply_source_names(M3Document.load_bytes(raw), armature)


def track_sets(armature):
    """Track sets of this model, read from its archived data."""
    doc = _doc(armature)
    if doc is None:
        return []
    return core_animations.read_track_sets(doc)


def sets_for_clip(armature, clip_name):
    return [entry for entry in track_sets(armature)
            if entry['clip'] == clip_name]


def rename(armature, index, name):
    armature[NAME_PROP % index] = name


def set_concurrent(armature, index, value):
    armature[CONCURRENT_PROP % index] = 1 if value else 0


def set_priority(armature, index, value):
    armature[PRIORITY_PROP % index] = int(value)


def edited_name(armature, entry):
    return armature.get(NAME_PROP % entry['index'], entry['name'])


def edited_concurrent(armature, entry):
    return bool(armature.get(CONCURRENT_PROP % entry['index'],
                             entry['concurrent']))


def edited_priority(armature, entry):
    return int(armature.get(PRIORITY_PROP % entry['index'],
                            entry['priority']))


def apply(doc, armature):
    """Write the edited names and concurrent flags back; returns the count."""
    model = doc.model
    collections = doc[model.sequence_transformation_collections]
    changed = 0
    for entry in core_animations.read_track_sets(doc):
        index = entry['index']
        if index >= len(collections):
            continue
        collection = collections[index]

        name = armature.get(NAME_PROP % index)
        if name and name != entry['name']:
            from ..core.animation_edit import replace_section
            section = replace_section(doc, collection, 'name')
            section.content_from_string(str(name))
            changed += 1

        flag = armature.get(CONCURRENT_PROP % index)
        if flag is not None and int(flag) != entry['concurrent']:
            if hasattr(collection, 'concurrent'):
                collection.concurrent = int(flag)
                changed += 1

        priority = armature.get(PRIORITY_PROP % index)
        if priority is not None and int(priority) != entry['priority']:
            if hasattr(collection, 'priority'):
                collection.priority = int(priority)
                changed += 1
    return changed
