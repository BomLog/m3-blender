# -*- coding: utf-8 -*-
"""Create M3 events: an ``EVNT`` record keyed on an ``sdev`` track of a clip.

In the file an event is not a model node: the animation carries an ``sdev`` block
whose frames are times and whose keys are ``EVNT`` records.  Creating one therefore
adds a track to a clip, which is why it lives here and not in ``nodes``.
"""

import json
import bpy

from ..core import animations as core_animations
from ..core import behaviors as core_behaviors

NODE_PROP = 'sc2_m3_node'
CLIP_PROP = 'sc2_m3_event_clip'
NAME_PROP = 'sc2_m3_event_name'
PAYLOAD_PROP = 'sc2_m3_event_payload'
BONE_PROP = 'sc2_m3_event_bone'
TIME_PROP = 'sc2_m3_event_time'
TIMES_PROP = 'sc2_m3_event_times'
ADDED_PROP = 'sc2_m3_events_added'
RENAME_PROP = 'sc2_m3_event_renames'
DELETE_PROP = 'sc2_m3_event_deletes'
COMBINE_PROP = 'sc2_m3_event_combine'

#: All 13 documented Art Tools §33 Event types
EVENT_TYPES = (
    ('Evt_CameraCut', 'Evt_CameraCut（相机切换）'),
    ('Fade', 'Fade（淡入淡出）'),
    ('FootPrintLeft', 'FootPrintLeft（左脚印）'),
    ('FootPrintRight', 'FootPrintRight（右脚印）'),
    ('Light', 'Light（灯光事件）'),
    ('MoviePause', 'MoviePause（影片暂停）'),
    ('MoviePlay', 'MoviePlay（影片播放）'),
    ('MovieRestart', 'MovieRestart（影片重播）'),
    ('RTT', 'RTT（渲染到纹理）'),
    ('Simulate', 'Simulate（物理模拟触发）'),
    ('Sound', 'Sound（音效事件）'),
    ('Spawn', 'Spawn（生成事件）'),
    ('Splat', 'Splat（贴花/投射事件）'),
)


def times_of(obj):
    raw = obj.get(TIMES_PROP)
    if raw:
        try:
            parsed = sorted(set(int(t) for t in json.loads(raw)))
            if len(parsed) > 1:
                return parsed
        except (ValueError, TypeError):
            pass
    return [int(obj.get(TIME_PROP, 0))]


def _save_times(obj, times):
    ordered = sorted(set(int(t) for t in times))
    if len(ordered) > 1:
        obj[TIMES_PROP] = json.dumps(ordered)
    elif TIMES_PROP in obj:
        del obj[TIMES_PROP]
    if ordered:
        obj[TIME_PROP] = ordered[0]
    return ordered


def add_key(obj, time_ms):
    if obj is None or obj.get(NODE_PROP) != 'event':
        raise ValueError('请选择事件对象')
    return _save_times(obj, times_of(obj) + [int(time_ms)])


def remove_key(obj, time_ms):
    if obj is None or obj.get(NODE_PROP) != 'event':
        raise ValueError('请选择事件对象')
    current = times_of(obj)
    target = int(time_ms)
    match = min(current, key=lambda t: abs(t - target))
    if abs(match - target) > 1:
        raise ValueError(f'当前时间 {target} ms 没有事件关键帧')
    if len(current) <= 1:
        raise ValueError('事件至少保留一个关键帧；如需删除请删除事件对象')
    current.remove(match)
    return _save_times(obj, current)


def step_key(obj, current_ms, direction):
    if obj is None or obj.get(NODE_PROP) != 'event':
        raise ValueError('请选择事件对象')
    keys = times_of(obj)
    if not keys:
        return None
    cur = int(current_ms)
    if direction > 0:
        later = [t for t in keys if t > cur]
        return later[0] if later else keys[0]
    earlier = [t for t in keys if t < cur]
    return earlier[-1] if earlier else keys[-1]


def change_type(obj, event_type, custom_name=''):
    if obj is None or obj.get(NODE_PROP) != 'event':
        raise ValueError('请选择事件对象')
    name = custom_name.strip() if event_type == 'CUSTOM' else str(event_type).strip()
    if not name:
        raise ValueError('事件名称不能为空')
    obj[NAME_PROP] = name
    obj.name = name if name.startswith('Evt_') else f'Evt_{name}'
    return name


def add(context, armature, clip_name, name, bone_name='', payload='',
        time_ms=0, collection=None, times=None):
    """Create the placeholder object for one event."""
    label = name if str(name).startswith('Evt_') else f'Evt_{name}'
    obj = bpy.data.objects.new(label, None)
    obj.empty_display_type = 'PLAIN_AXES'
    obj.empty_display_size = 0.15
    obj.show_name = True
    target = collection or bpy.data.collections.get(f'{armature.name}_events')
    if target is None:
        target = bpy.data.collections.new(f'{armature.name}_events')
        context.scene.collection.children.link(target)
    target.objects.link(obj)
    obj.parent = armature
    obj[NODE_PROP] = 'event'
    obj[CLIP_PROP] = clip_name
    obj[NAME_PROP] = name
    obj[PAYLOAD_PROP] = payload
    obj[BONE_PROP] = bone_name
    _save_times(obj, times if times else [int(time_ms)])
    return obj


def events(armature):
    return [obj for obj in bpy.data.objects
            if obj.get(NODE_PROP) == 'event'
            and obj.parent == armature]


def _replace_section(doc, owner, field):
    # The first export may have just created this reference. Replacing its value
    # must disconnect that pending section as well as references loaded from disk.
    reference = getattr(owner, field)
    for section in doc:
        section.references[:] = [ref for ref in section.references if ref is not reference]
    return doc.section_for_reference(owner, field)


def _clip_collections(doc):
    """clip name -> the STC_ collection that belongs to it."""
    model = doc.model
    sequences = doc[model.sequences]
    groups = doc[model.sequence_transformation_groups]
    collections = doc[model.sequence_transformation_collections]
    mapping = {}
    for index, sequence in enumerate(sequences):
        name = core_animations.text_of(doc[sequence.name])
        group = groups[index] if index < len(groups) else None
        if group is None or not getattr(group.stc_indices, 'entries', None):
            continue
        indices = [stc for stc in doc[group.stc_indices]
                   if stc < len(collections)]
        if indices:
            mapping[name] = collections[indices[0]]
    return mapping


def _values(doc, collection, field):
    reference = getattr(collection, field, None)
    if reference is None or not getattr(reference, 'entries', None):
        return []
    return list(doc[reference])


def apply(doc, armature, bone_names):
    """Write the pending events into their clips; returns how many were added."""
    objects = events(armature)
    if not objects:
        return 0
    pending = objects

    index_of = {name: position for position, name in enumerate(bone_names)}
    mappings = _clip_collections(doc)

    # group by collection: appending one event at a time created a fresh U32_ section
    # per event and the writer rejects two sections for the same reference
    grouped = {}
    for obj in pending:
        collection = mappings.get(obj.get(CLIP_PROP, ''))
        if collection is None:
            continue
        grouped.setdefault(id(collection), (collection, []))[1].append(obj)

    used_ids = {int(anim_id) for collection in doc[doc.model.sequence_transformation_collections]
                for anim_id in _values(doc, collection, 'anim_ids')}
    next_id = 0x5E000000
    added = 0
    for collection, items in grouped.values():
        sdev_section = (doc[collection.sdev]
                        if getattr(collection.sdev, 'entries', None)
                        else _replace_section(doc, collection, 'sdev'))
        anim_ids = _values(doc, collection, 'anim_ids')
        anim_refs = _values(doc, collection, 'anim_refs')

        kind = core_animations.TRACK_SECTIONS.index('sdev')
        for obj in items:
            block = sdev_section.content_add()
            if block is None:
                break
            track_index = len(sdev_section) - 1

            event_times = times_of(obj)
            frames_section = _replace_section(doc, block, 'frames')
            frames_section.content = list(event_times)

            keys_section = _replace_section(doc, block, 'keys')
            event_name = str(obj.get(NAME_PROP, obj.name))
            payload = str(obj.get(PAYLOAD_PROP, ''))
            bone_idx = index_of.get(obj.get(BONE_PROP, ''), -1)
            for _t in event_times:
                key = keys_section.content_add()
                if key is not None:
                    _replace_section(doc, key, 'name').content_from_string(event_name)
                    if payload:
                        _replace_section(doc, key, 'payload').content_from_string(payload)
                    key.id = -1
                    key.bone = bone_idx
                    key.flags = 4

            while next_id in used_ids:
                next_id += 1
            anim_ids.append(next_id)
            used_ids.add(next_id)
            next_id += 1
            anim_refs.append((kind << 16) | track_index)
            added += 1

        if added:
            ids_section = _replace_section(doc, collection, 'anim_ids')
            ids_section.content = anim_ids
            refs_section = _replace_section(doc, collection, 'anim_refs')
            refs_section.content = anim_refs

    return added


def queue_rename(armature, old, new):
    """Remember that every event called ``old`` should become ``new``."""
    renames = dict(armature.get(RENAME_PROP) or {})
    renames[str(old)] = str(new)
    armature[RENAME_PROP] = renames


def queue_delete(armature, name):
    """Remember that every event called ``name`` should be removed."""
    names = set((armature.get(DELETE_PROP) or '').split('\n')) - {''}
    names.add(str(name))
    armature[DELETE_PROP] = '\n'.join(sorted(names))


def set_combine(armature, flag=True):
    armature[COMBINE_PROP] = bool(flag)


def _event_blocks(doc):
    model = doc.model
    for collection in doc[model.sequence_transformation_collections]:
        reference = getattr(collection, 'sdev', None)
        if reference is None or not getattr(reference, 'entries', None):
            continue
        for block in doc[reference]:
            yield block


def _names(doc, block):
    frames = list(doc[block.frames]) if getattr(block.frames, 'entries', None) else []
    keys = list(doc[block.keys]) if getattr(block.keys, 'entries', None) else []
    named = []
    for index, key in enumerate(keys):
        named.append((index, core_animations.text_of(doc[key.name])
                      if key.name.entries else '', key,
                      frames[index] if index < len(frames) else 0))
    return frames, keys, named


def _write_block(doc, block, frames, keys):
    """Replace a block's frames and keys with the given lists."""
    frames_section = _replace_section(doc, block, 'frames')
    frames_section.content = list(frames)
    keys_section = _replace_section(doc, block, 'keys')
    keys_section.content = list(keys)


def apply_edits(doc, armature):
    """Rename, delete and de-duplicate events; returns how many records changed."""
    renames = dict(armature.get(RENAME_PROP) or {})
    deletes = set((armature.get(DELETE_PROP) or '').split('\n')) - {''}
    combine = bool(armature.get(COMBINE_PROP, False))
    if not renames and not deletes and not combine:
        return 0

    changed = 0
    for block in _event_blocks(doc):
        frames, keys, named = _names(doc, block)
        if not keys:
            continue

        kept_frames = []
        kept_keys = []
        seen = set()
        for _index, name, key, time in named:
            # rename first so a delete can name either the old or the new name
            new_name = renames.get(name)
            if new_name:
                _replace_section(doc, key, 'name').content_from_string(new_name)
                name = new_name
                changed += 1
            if name in deletes:
                changed += 1
                continue
            if combine:
                signature = (name, getattr(key, 'bone', -1))
                if signature in seen:
                    changed += 1
                    continue
                seen.add(signature)
            kept_frames.append(time)
            kept_keys.append(key)

        if len(kept_keys) != len(keys):
            _write_block(doc, block, kept_frames, kept_keys)

    return changed


def read_events(doc):
    """Events of every clip, as {clip: [(name, bone)]}."""
    result = {}
    for clip in core_animations.read_clips(doc):
        entries = []
        for anim_id, track in clip.tracks.items():
            if track.kind != 'sdev':
                continue
            entries.append((anim_id, len(track.frames)))
        if entries:
            result[clip.name] = entries
    return result
