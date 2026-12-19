# -*- coding: utf-8 -*-
"""Write Anim Props (SEQS fields) back into the archived model.

The Art Tools define an animation as a marked range on the timeline: name, start,
end, movement speed, rarity and flags.  In the M3 that is exactly one ``SEQS``
record, so the values can be patched without touching the tracks.
"""

from ..core import animations as core_animations
from . import animations


CLIP_PROP = animations.CLIP_PROP
START_PROP = animations.CLIP_START_PROP
END_PROP = animations.CLIP_END_PROP
SPEED_PROP = animations.SPEED_PROP
BLEND_PROP = animations.BLEND_PROP
FREQUENCY_PROP = animations.FREQUENCY_PROP
FLAGS_PROP = animations.FLAGS_PROP


def collect(actions):
    """Anim Props keyed by clip name, read from the Blender actions."""
    props = {}
    for action in actions:
        name = action.get(CLIP_PROP)
        if not name:
            continue
        props[name] = {
            'name': name,
            'start_ms': int(action.get(START_PROP, 0) or 0),
            'end_ms': int(action.get(END_PROP, 0) or 0),
            'movement_speed': float(action.get(SPEED_PROP, 0.0) or 0.0),
            'frequency': int(action.get(FREQUENCY_PROP, 0) or 0),
            'flags': int(action.get(FLAGS_PROP, 0) or 0),
            'ms_blend': int(action.get(BLEND_PROP, 0) or 0),
        }
    return props


def apply(doc, props):
    """Patch the SEQS records named in ``props``; returns how many changed."""
    if not props:
        return 0
    model = doc.model
    sequences = doc[model.sequences] if model.sequences.entries else ()
    changed = 0
    for sequence in sequences:
        name = core_animations.text_of(doc[sequence.name])
        record = props.get(name)
        if record is None:
            continue
        sequence.anim_ms_start = int(record['start_ms'])
        sequence.anim_ms_end = int(record['end_ms'])
        if hasattr(sequence, 'movement_speed'):
            sequence.movement_speed = float(record['movement_speed'])
        if hasattr(sequence, 'frequency'):
            sequence.frequency = int(record['frequency'])
        if hasattr(sequence, 'flags'):
            sequence.flags = int(record['flags'])
        if hasattr(sequence, 'ms_blend'):
            sequence.ms_blend = int(record.get('ms_blend', 0))
        changed += 1
    return changed


def validate(props):
    """Sanity check the values before they are written into SEQS.

    The Art Tools' "ranges must not overlap" rule applies to the **authoring
    timeline** in 3ds Max; the exported SEQS records are all zero based, so
    overlapping start/end values here are normal (PsiStorm has eight clips that
    each start at 0).  Only the per record sanity checks make sense.
    """
    problems = []
    for record in props.values():
        start, end = record['start_ms'], record['end_ms']
        if record.get('ms_blend', 0) < 0:
            problems.append(f'{record["name"]}: 混合时间为负')
        if start < 0:
            problems.append(f'{record["name"]}: 起始时间为负')
        if end <= start:
            problems.append(f'{record["name"]}: 结束时间不大于起始时间')
    return problems

#: SEQS.flags bits, as named in the format description
FLAG_BITS = (
    (0x1, '不循环'),
    (0x2, '始终全局'),
    (0x4, '标志 0x4'),
    (0x8, '预览中全局'),
)

#: on the action: the edited anim_sets bytes as "0, 3, 7"
SETS_PROP = 'sc2_m3_clip_sets'


def read_anim_sets(doc):
    """The raw ``anim_sets`` bytes of every clip (the format does not define them)."""
    model = doc.model
    result = {}
    for sequence in doc[model.sequences]:
        name = core_animations.text_of(doc[sequence.name])
        values = (list(doc[sequence.anim_sets])
                  if getattr(sequence.anim_sets, 'entries', None) else [])
        result[name] = [int(value) for value in values]
    return result


def apply_anim_sets(doc, props):
    """Write the edited anim_sets lists back; returns how many clips changed."""
    if not props:
        return 0
    model = doc.model
    changed = 0
    for sequence in doc[model.sequences]:
        name = core_animations.text_of(doc[sequence.name])
        if name not in props:
            continue
        values = [int(value) & 0xFF for value in props[name]]
        current = (list(doc[sequence.anim_sets])
                   if getattr(sequence.anim_sets, 'entries', None) else [])
        if current == values:
            continue
        section = doc.section_for_reference(sequence, 'anim_sets')
        section.content = values
        changed += 1
    return changed


def collect_anim_sets(actions):
    """Edited anim_sets stored on the actions, keyed by clip name."""
    props = {}
    for action in actions:
        name = action.get(CLIP_PROP)
        if not name:
            continue
        text_value = action.get(SETS_PROP)
        if text_value is None:
            continue
        values = []
        for part in str(text_value).replace(';', ',').split(','):
            part = part.strip()
            if not part:
                continue
            try:
                values.append(int(part, 0))
            except ValueError:
                continue
        props[name] = values
    return props
