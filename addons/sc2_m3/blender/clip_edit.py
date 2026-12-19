"""Rename a clip and its scene associations while retaining source identity."""
import json
import bpy

from . import animations, event_edit, track_sets
from ..core import animation_edit, animations as core_anim

RENAMES_PROP = 'sc2_m3_clip_renames'
EXPLICIT_NAME_PROP = 'sc2_m3_explicit_clip_name'


def apply_source_names(doc, armature):
    """Apply original -> current names once, only to a freshly loaded archive."""
    mapping = json.loads(armature.get(RENAMES_PROP, '{}'))
    groups = doc[doc.model.sequence_transformation_groups]
    for index, sequence in enumerate(doc[doc.model.sequences]):
        original = core_anim.text_of(doc[sequence.name])
        name = mapping.get(original, original)
        if name == original:
            continue
        animation_edit.replace_section(doc, sequence, 'name').content_from_string(name)
        if index < len(groups):
            animation_edit.replace_section(doc, groups[index], 'name').content_from_string(name)
    doc.resolve()
    doc.sync_reference_counts()
    from . import clip_lifecycle
    if armature.get(clip_lifecycle.ADDED) or armature.get(clip_lifecycle.REMOVED):
        clip_lifecycle.apply(doc,armature)
    return doc


def rename(armature, old, new):
    """Validate all associations before modifying any Blender data."""
    if not isinstance(new, str) or any(ord(c) < 32 or ord(c) == 127 for c in new):
        raise ValueError('片段名称不能包含换行或控制字符')
    if not new.isascii():
        raise ValueError('片段名称请使用 SC2 动画标记（ASCII 名称，如 Stand Work）')
    new = new.strip()
    if not new:
        raise ValueError('片段名称不能为空')
    model_actions = animations.model_actions(armature)
    names = [a.get(animations.CLIP_PROP, a.name) for a, _ in model_actions]
    if old not in names:
        raise ValueError(f'动画片段不存在：{old}')
    if len(names) != len(set(names)):
        raise ValueError('动画片段名称重复，请先拆分重复动作')
    if old == new:
        return new
    occupied = set(names)
    if not armature.get('sc2_m3_from_scene'):
        # Unloaded/deleted Blender Actions do not remove archived M3 sequences.
        # They must still reserve their names to avoid duplicate SEQS on export.
        from . import archive
        from ..core.document import M3Document
        raw = archive.load(armature)
        if raw:
            source_doc = apply_source_names(M3Document.load_bytes(raw), armature)
            occupied.update(core_anim.text_of(source_doc[s.name]) for s in source_doc[source_doc.model.sequences])
    if new in occupied:
        raise ValueError(f'动画片段名称已存在：{new}')

    owners = [armature] + list(armature.children)
    actions_by_owner = {owner: animations.model_actions(owner) for owner in owners}
    changed = {a for actions in actions_by_owner.values() for a, _ in actions
               if a.get(animations.CLIP_PROP, a.name) == old}
    # Actions store clip metadata globally. Reject shared edits before changing
    # anything, including owners that reference an inactive action by its index.
    changed_names = {a.name for a in changed}
    changed_ids = {a.get(animations.ACTION_ID_PROP) for a in changed} - {None}
    for obj in bpy.data.objects:
        if obj in owners:
            continue
        data = obj.animation_data
        used = ([data.action] + [s.action for t in data.nla_tracks for s in t.strips]) if data else []
        indexed = set((obj.get(animations.ACTIONS_PROP) or {}).values())
        identities = json.loads(obj.get(animations.ACTION_IDS_PROP, '{}'))
        if (changed.intersection(used) or changed_names.intersection(indexed) or
                changed_ids.intersection(identities.get(name) for name in indexed)):
            raise ValueError(f'{obj.name} 共用该动画动作，请先使动作独立')
    if armature.library or any(a.library for a in changed):
        raise ValueError('链接库动画不能直接重命名，请先本地化')

    settings = {}
    for prop in (track_sets.LAYOUT_PROP, track_sets.DEFAULT_PROP):
        values = json.loads(armature.get(prop, '{}'))
        if new in values:
            raise ValueError(f'{new}: 已有轨道集配置，不能覆盖')
        if old in values:
            values[new] = values.pop(old)
        settings[prop] = json.dumps(values, ensure_ascii=False)
    mapping = json.loads(armature.get(RENAMES_PROP, '{}'))
    from . import clip_lifecycle
    definitions=json.loads(armature.get(clip_lifecycle.ADDED,'{}'))
    if old in definitions:
        definitions[new]=definitions.pop(old)
    else:
        source = next((key for key, value in mapping.items() if value == old), old)
        mapping[source] = new
        mapping = {key: value for key, value in mapping.items() if key != value}

    # Keep Action datablock labels independent: Blender globally uniquifies
    # them, whereas M3 clip names need only be unique within this model.
    for action in changed:
        action[animations.CLIP_PROP] = new
        action[EXPLICIT_NAME_PROP] = new
        # Clip indexes are custom properties, not Blender ID users. Retain an
        # inactive clip that has no NLA strip when saving and reopening.
        action.use_fake_user = True
    for owner, actions in actions_by_owner.items():
        if not any(a in changed for a, _ in actions):
            continue
        index = {a.get(animations.CLIP_PROP, a.name): a.name for a, _ in actions}
        order = [new if name == old else name for name in animations.clip_names(owner)]
        index = {name: index[name] for name in dict.fromkeys(order + list(index)) if name in index}
        owner[animations.ACTIONS_PROP] = index
        owner[animations.CLIPS_PROP] = '\n'.join(index)
        animations.store_action_ids(owner, [a for a, _ in actions])
        if owner.animation_data:
            for track in owner.animation_data.nla_tracks:
                if track.name == old and any(s.action in changed for s in track.strips):
                    track.name = new
                for strip in track.strips:
                    if strip.action in changed and strip.name == old:
                        strip.name = new
    for event in event_edit.events(armature):
        if event.get(event_edit.CLIP_PROP) == old:
            event[event_edit.CLIP_PROP] = new
    for item in getattr(armature, 'sc2_m3_clip_items', ()):
        if item.clip_name == old:
            item.clip_name = new
    for prop, value in settings.items():
        armature[prop] = value
    armature[RENAMES_PROP] = json.dumps(mapping, ensure_ascii=False)
    armature[clip_lifecycle.ADDED]=json.dumps(definitions)
    from . import animation_sets
    animation_sets.remap(armature,old,new)
    return new
