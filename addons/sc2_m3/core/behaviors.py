# -*- coding: utf-8 -*-
"""Read the M3 behaviour data: turrets, physics, warps, IK, events, billboards.

These sections do not draw anything by themselves; they tell the engine how parts
of a model move or react (a turret aims, a rigid body falls, an event triggers).
The importer turns them into placeholders so the data is visible and editable.
"""


def _float(reference, default=0.0):
    if reference is None:
        return default
    value = getattr(reference, 'default', reference if isinstance(reference,(int,float)) else None)
    if value is None:
        return default
    if isinstance(value, (tuple, list)):
        return float(value[0]) if value else default
    return float(value)


def _text(doc, reference):
    """CHAR sections are byte arrays; the text is everything up to the NUL."""
    if reference is None or not getattr(reference, 'entries', None):
        return ''
    entries = doc[reference]
    if not entries:
        return ''
    return ''.join(chr(code) for code in entries if code)



def _bone_name(doc, index):
    bones = doc[doc.model.bones]
    if 0 <= index < len(bones):
        return _text(doc, bones[index].name)
    return ''


def _section(doc, field):
    model = doc.model
    reference = getattr(model, field, None)
    if reference is None or not getattr(reference, 'entries', None):
        return ()
    return doc[reference]


def read_turrets(doc):
    """Turrets: a name plus the parts (bones) it drives."""
    turrets = []
    for index, record in enumerate(_section(doc, 'turrets')):
        parts = []
        reference = getattr(record, 'parts', None)
        if reference is not None and getattr(reference, 'entries', None):
            parts = list(doc[reference])
        turrets.append({
            'index': index,
            'name': _text(doc, getattr(record, 'name', None)) or f'Turret{index:02d}',
            'parts': parts,
        })
    return turrets


def read_turret_parts(doc):
    """Turret parts: bone, group and the yaw/pitch flags."""
    parts = []
    for index, record in enumerate(_section(doc, 'turret_parts')):
        bone = int(getattr(record, 'bone', 0) or 0)
        parts.append({
            'index': index,
            'bone': bone,
            'bone_name': _bone_name(doc, bone),
            'group': int(getattr(record, 'group_id', 0) or 0),
            'yaw_flags': int(getattr(record, 'yaw_flags', 0) or 0),
        })
    return parts


def read_rigid_bodies(doc):
    bodies = []
    for index, record in enumerate(_section(doc, 'physics_rigidbodies')):
        bone = int(getattr(record, 'bone', 0) or 0)
        bodies.append({
            'index': index,
            'bone': bone,
            'bone_name': _bone_name(doc, bone),
            'simulation_type': int(getattr(record, 'simulation_type', 0) or 0),
            'material': int(getattr(record, 'physical_material', 0) or 0),
        })
    return bodies


def read_warps(doc):
    warps = []
    for index, record in enumerate(_section(doc, 'warps')):
        bone = int(getattr(record, 'bone', 0) or 0)
        warps.append({
            'index': index,
            'bone': bone,
            'bone_name': _bone_name(doc, bone),
            'radius': _float(getattr(record, 'radius', None)),
            'strength': _float(getattr(record, 'strength', None)),
        })
    return warps


def read_ik_joints(doc):
    joints = []
    for index, record in enumerate(_section(doc, 'ik_joints')):
        base = int(getattr(record, 'bone_base', 0) or 0)
        target = int(getattr(record, 'bone_target', 0) or 0)
        joints.append({
            'index': index,
            'base': base,
            'base_name': _bone_name(doc, base),
            'target': target,
            'target_name': _bone_name(doc, target),
        })
    return joints


def read_events(doc):
    """Every EVNT record in the file.

    Events are not a model section: each one is a key of an ``sdev`` track inside an
    animation collection, so they are gathered by walking those blocks.
    """
    model = doc.model
    collections = doc[model.sequence_transformation_collections]
    events = []
    for collection in collections:
        reference = getattr(collection, 'sdev', None)
        if reference is None or not getattr(reference, 'entries', None):
            continue
        for block in doc[reference]:
            frames = list(doc[block.frames]) if getattr(
                block.frames, 'entries', None) else []
            keys = list(doc[block.keys]) if getattr(
                block.keys, 'entries', None) else []
            for index, key in enumerate(keys):
                bone_idx = int(getattr(key, 'bone', -1) if getattr(key, 'bone', None) is not None else -1)
                events.append({
                    'index': len(events),
                    'name': _text(doc, getattr(key, 'name', None)) or '',
                    'bone': bone_idx,
                    'bone_name': _bone_name(doc, bone_idx) if bone_idx >= 0 else '',
                    'payload': _text(doc, getattr(key, 'payload', None)),
                    'time': frames[index] if index < len(frames) else 0,
                })
    return events


def read_billboards(doc):
    billboards = []
    for index, record in enumerate(_section(doc, 'billboards')):
        bone = int(getattr(record, 'bone', 0) or 0)
        billboards.append({
            'index': index,
            'bone': bone,
            'bone_name': _bone_name(doc, bone),
            'kind': int(getattr(record, 'billboard_type', 0) or 0),
        })
    return billboards


def read_shadow_box(doc):
    boxes = _section(doc, 'shadow_boxes')
    if not boxes:
        return None
    record = boxes[0]
    bone = int(getattr(record, 'bone', 0) or 0)
    return {
        'bone': bone,
        'bone_name': _bone_name(doc, bone),
        'length': _float(getattr(record, 'length', None)),
        'width': _float(getattr(record, 'width', None)),
        'height': _float(getattr(record, 'height', None)),
    }


def summary(doc):
    """Counts per behaviour kind, used by the panel."""
    return {
        'turrets': len(read_turrets(doc)),
        'turret_parts': len(read_turret_parts(doc)),
        'rigid_bodies': len(read_rigid_bodies(doc)),
        'warps': len(read_warps(doc)),
        'ik_joints': len(read_ik_joints(doc)),
        'events': len(read_events(doc)),
        'billboards': len(read_billboards(doc)),
        'shadow_box': 1 if read_shadow_box(doc) is not None else 0,
    }
