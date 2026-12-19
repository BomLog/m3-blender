# -*- coding: utf-8 -*-
"""Visible, editable placeholders for the M3 behaviour data.

Turrets, rigid bodies, warps, IK joints, events, billboards and the shadow box have
no geometry of their own, so import gives each one an empty (or a box for the shadow
volume) in ``<model>_behaviors``.  They are bone parented, so they follow the
animation, and their records are copied onto the object as custom properties for
inspection and editing.
"""

import bpy

from ..core import behaviors as core_behaviors

COLLECTION_SUFFIX = 'behaviors'
PROP = 'sc2_m3_behavior'

#: kind -> (display type, colour, size)
DISPLAY = {
    'turret': ('ARROWS', (0.95, 0.55, 0.15, 1.0), 0.35),
    'physics': ('SPHERE', (0.35, 0.45, 0.95, 1.0), 0.25),
    'warp': ('CIRCLE', (0.55, 0.25, 0.95, 1.0), 0.4),
    'ik': ('SINGLE_ARROW', (0.25, 0.95, 0.55, 1.0), 0.2),
    'event': ('PLAIN_AXES', (0.95, 0.85, 0.2, 1.0), 0.18),
    'billboard': ('CUBE', (0.2, 0.85, 0.95, 1.0), 0.16),
    'shadow_box': ('CUBE', (0.6, 0.6, 0.6, 1.0), 0.3),
}


def _collection(context, armature):
    name = f'{armature.name}_{COLLECTION_SUFFIX}'
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        context.scene.collection.children.link(collection)
    return collection


def _bone(armature, name):
    return armature.data.bones.get(name) if name else None


def _place(obj, armature, bone_name):
    """Bone parent the object and park it at the bone head."""
    bone = _bone(armature, bone_name)
    if bone is None:
        obj.parent = armature
        obj.location = (0.0, 0.0, 0.0)
        return
    obj.parent = armature
    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    head = bone.head_local
    obj.location = head
    obj.matrix_parent_inverse.identity()
    obj.location = (0.0, -bone.length, 0.0)


def _empty(context, collection, armature, name, kind, bone_name=''):
    obj = bpy.data.objects.new(name, None)
    collection.objects.link(obj)
    display, colour, size = DISPLAY.get(kind, ('PLAIN_AXES', (1, 1, 1, 1), 0.2))
    obj.empty_display_type = display
    obj.empty_display_size = size
    obj.color = colour
    obj.show_name = True
    _place(obj, armature, bone_name)
    obj[PROP] = kind
    return obj


def _shadow_box(context, collection, armature, record):
    length = max(0.05, record['length'])
    width = max(0.05, record['width'])
    height = max(0.05, record['height'])
    x, y, z = width * 0.5, length * 0.5, height * 0.5
    vertices = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z),
                (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
             (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    mesh = bpy.data.meshes.new('ShadowBox')
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new('ShadowBox', mesh)
    collection.objects.link(obj)
    _place(obj, armature, record['bone_name'])
    obj[PROP] = 'shadow_box'
    obj.display_type = 'WIRE'
    for key in ('length', 'width', 'height'):
        obj[f'sc2_m3_{key}'] = float(record[key])
    return obj


def build(context, armature, doc):
    """Create the placeholders; returns the objects."""
    collection = _collection(context, armature)
    created = []

    all_parts = core_behaviors.read_turret_parts(doc)
    for turret in core_behaviors.read_turrets(doc):
        part_indices = turret.get('parts') or ()
        parts = [all_parts[i] for i in part_indices if 0 <= i < len(all_parts)] if part_indices else all_parts
        bone_names = [part['bone_name'] for part in parts]
        obj = _empty(context, collection, armature, turret['name'], 'turret',
                     bone_names[0] if bone_names else '')
        obj['sc2_m3_parts'] = ', '.join(bone_names)
        obj['sc2_m3_part_count'] = len(parts)
        created.append(obj)

    for body in core_behaviors.read_rigid_bodies(doc):
        label = body['bone_name'] or f"{body['index']:02d}"
        obj = _empty(context, collection, armature, f'Physics_{label}',
                     'physics', body['bone_name'])
        obj['sc2_m3_simulation'] = body['simulation_type']
        obj['sc2_m3_physics']=body['index']
        obj['sc2_m3_physical_material'] = body['material']
        created.append(obj)

    for warp in core_behaviors.read_warps(doc):
        obj = _empty(context, collection, armature,
                     f"Warp{warp['index']:02d}", 'warp', warp['bone_name'])
        obj['sc2_m3_radius'] = warp['radius']
        obj['sc2_m3_warp']=warp['index']
        obj['sc2_m3_strength'] = warp['strength']
        created.append(obj)

    for joint in core_behaviors.read_ik_joints(doc):
        obj = _empty(context, collection, armature,
                     f"IK{joint['index']:02d}", 'ik', joint['base_name'])
        obj['sc2_m3_target'] = joint['target_name']
        obj['sc2_m3_ik']=joint['index']
        created.append(obj)

    for event in core_behaviors.read_events(doc):
        obj = _empty(context, collection, armature, event['name'], 'event',
                     event['bone_name'])
        obj['sc2_m3_payload'] = event['payload']
        created.append(obj)

    for billboard in core_behaviors.read_billboards(doc):
        obj = _empty(context, collection, armature,
                     f"Billboard{billboard['index']:02d}", 'billboard',
                     billboard['bone_name'])
        obj['sc2_m3_kind'] = billboard['kind']
        obj['sc2_m3_billboard']=billboard['index']
        created.append(obj)

    counts = core_behaviors.summary(doc)
    armature['sc2_m3_behaviors'] = ', '.join(
        f'{name} {count}' for name, count in counts.items() if count)

    box = core_behaviors.read_shadow_box(doc)
    if box is not None:
        obj=_shadow_box(context,collection,armature,box);obj['sc2_m3_shadow_box']=0;created.append(obj)
    from ..core.animations import text_of
    names=[text_of(doc[b.name]) for b in doc[doc.model.bones]]
    for index,entry in enumerate(doc[doc.model.physics_joints]):
        bone=names[entry.bone1] if 0<=entry.bone1<len(names) else ''
        obj=_empty(context,collection,armature,f'Joint{index:02d}','joint',bone)
        obj['sc2_m3_joint']=index;created.append(obj)

    return created


def objects(armature):
    collection = bpy.data.collections.get(f'{armature.name}_{COLLECTION_SUFFIX}')
    return list(collection.all_objects) if collection is not None else []
