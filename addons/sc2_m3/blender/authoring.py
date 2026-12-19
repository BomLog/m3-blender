# -*- coding: utf-8 -*-
"""Authoring presets: build a rig and its attachment points from SC2 conventions.

The Art Tools workflow starts from a rig and marks attachment points on it; this
module supplies the standard pieces so a model can be assembled in Blender instead
of being edited only after an import.
"""

import bpy

from . import attachment_edit

#: name -> (parent, head, tail) in metres, the usual StarCraft II humanoid chain
BONE_PRESETS = {
    'Main': (None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.2)),
    'Root': ('Main', (0.0, 0.0, 0.0), (0.0, 0.0, 0.1)),
    'BoneSpine01': ('Root', (0.0, 0.0, 0.45), (0.0, 0.0, 0.6)),
    'BoneSpine02': ('BoneSpine01', (0.0, 0.0, 0.6), (0.0, 0.0, 0.75)),
    'BoneChest': ('BoneSpine02', (0.0, 0.0, 0.75), (0.0, 0.0, 0.9)),
    'BoneHead': ('BoneChest', (0.0, 0.0, 0.95), (0.0, 0.0, 1.2)),
    'BoneArmL': ('BoneChest', (0.18, 0.0, 0.88), (0.42, 0.0, 0.78)),
    'BoneArmR': ('BoneChest', (-0.18, 0.0, 0.88), (-0.42, 0.0, 0.78)),
    'BoneForearmL': ('BoneArmL', (0.42, 0.0, 0.78), (0.62, 0.0, 0.68)),
    'BoneForearmR': ('BoneArmR', (-0.42, 0.0, 0.78), (-0.62, 0.0, 0.68)),
    'BoneLegL': ('Root', (0.12, 0.0, 0.42), (0.12, 0.0, 0.2)),
    'BoneLegR': ('Root', (-0.12, 0.0, 0.42), (-0.12, 0.0, 0.2)),
    'BoneFootL': ('BoneLegL', (0.12, 0.0, 0.05), (0.12, 0.14, 0.02)),
    'BoneFootR': ('BoneLegR', (-0.12, 0.0, 0.05), (-0.12, 0.14, 0.02)),
}

#: attachment point name -> the bone it belongs on (used by add_full_attachment_set)
ATTACHMENT_PRESETS = {
    'Ref_Origin': 'Root',
    'Ref_Center': 'BoneSpine01',
    'Ref_Head': 'BoneHead',
    'Ref_Weapon': 'BoneForearmR',
    'Ref_Weapon 01': 'BoneForearmL',
    'Ref_Hardpoint': 'BoneChest',
    'Ref_Hardpoint 01': 'BoneArmL',
    'Ref_Hardpoint 02': 'BoneArmR',
    'Vol_Target': 'BoneChest',
}

#: full Art Tools §28 SC2 Attachment Point catalog -> preferred bone
ATTACHMENT_CATALOG = {
    'Ref_Origin': 'Root',
    'Ref_Center': 'BoneSpine01',
    'Ref_Head': 'BoneHead',
    'Ref_Overhead': 'BoneHead',
    'Ref_Chest': 'BoneChest',
    'Ref_Waist': 'BoneSpine01',
    'Ref_Weapon': 'BoneForearmR',
    'Ref_Weapon 01': 'BoneForearmL',
    'Ref_Weapon Left': 'BoneForearmL',
    'Ref_Weapon Right': 'BoneForearmR',
    'Ref_Hardpoint': 'BoneChest',
    'Ref_Hardpoint 01': 'BoneArmL',
    'Ref_Hardpoint 02': 'BoneArmR',
    'Ref_TurretY': 'BoneChest',
    'Ref_TurretZ': 'BoneChest',
    'Ref_Hit': 'BoneChest',
    'Ref_Target': 'BoneChest',
    'Ref_Damage': 'BoneChest',
    'Ref_Engine': 'Root',
    'Ref_Exhaust': 'Root',
    'Ref_Shield': 'BoneChest',
    'Ref_StatusBar': 'BoneHead',
    'Ref_FootLeft': 'BoneFootL',
    'Ref_FootRight': 'BoneFootR',
    'Ref_HandLeft': 'BoneForearmL',
    'Ref_HandRight': 'BoneForearmR',
    'Ref_Portrait': 'BoneHead',
    'Vol_Target': 'BoneChest',
    'Vol_Shield': 'BoneChest',
}

#: bit prefixes the Art Tools use; kept in the operator descriptions
ATTACHMENT_HELP = {
    'Ref_': '参考点：武器挂点、特效起点等',
    'Vol_': '体积挂点：受伤/选中等体积',
    'HitTest': '命中测试',
}


def bone_preset_items(self, context):
    return [(name, name, '') for name in BONE_PRESETS]


def attachment_preset_items(self, context):
    return [(name, name, '') for name in ATTACHMENT_PRESETS]


def _edit_bones(armature):
    if armature.mode != 'EDIT':
        bpy.context.view_layer.objects.active = armature
        bpy.ops.object.mode_set(mode='EDIT')
    return armature.data.edit_bones


def add_bone(armature, name, parent_name=None, head=None, tail=None):
    """Add a bone to an armature, creating the preset chain if given."""
    preset = BONE_PRESETS.get(name)
    if preset is not None:
        default_parent, default_head, default_tail = preset
        parent_name = parent_name if parent_name is not None else default_parent
        head = head or default_head
        tail = tail or default_tail

    bones = _edit_bones(armature)
    if name in bones:
        return bones[name]
    bone = bones.new(name)
    bone.head = head or (0.0, 0.0, 0.0)
    bone.tail = tail or (0.0, 0.0, 0.1)
    if parent_name and parent_name in bones:
        bone.parent = bones[parent_name]
        bone.use_connect = False
    return bone


def add_preset_bone(context, armature, name):
    """Add one preset bone, and its missing ancestors."""
    chain = []
    current = name
    while current is not None and current not in armature.data.bones:
        chain.append(current)
        preset = BONE_PRESETS.get(current)
        current = preset[0] if preset else None

    from . import archive
    if archive.has_source(armature) and not armature.get('sc2_m3_from_scene'):
        return _native_presets(armature,reversed(chain))

    added = []
    for item in reversed(chain):
        preset = BONE_PRESETS.get(item, (None, None, None))
        bones = _edit_bones(armature)
        if item in bones:
            continue
        parent = preset[0]
        bone = bones.get(item) or bones.new(item)
        bone.head = preset[1] or (0.0, 0.0, 0.0)
        bone.tail = preset[2] or (0.0, 0.0, 0.1)
        if parent and parent in bones:
            bone.parent = bones[parent]
        added.append(item)

    bpy.ops.object.mode_set(mode='OBJECT')
    return added


def resolve_bone(armature, wanted):
    """The bone a preset should use: its own name, else a close relative."""
    bones = armature.data.bones
    if wanted in bones:
        return wanted
    # Marine calls its arm bones differently than the preset: fall back to the
    # first bone whose name contains the same limb keyword
    for keyword in ('Forearm', 'Arm', 'Hand', 'Head', 'Chest', 'Spine', 'Leg',
                    'Foot', 'Root', 'Main'):
        if keyword.lower() not in wanted.lower():
            continue
        for bone in bones:
            if keyword.lower() in bone.name.lower():
                return bone.name
    return None


def add_preset_attachment(context, armature, preset_name, bone_name=None):
    """Create one of the standard attachment points."""
    bone_name = bone_name or ATTACHMENT_CATALOG.get(preset_name) or ATTACHMENT_PRESETS.get(preset_name)
    bone_name = resolve_bone(armature, bone_name) if bone_name else None
    if bone_name is None and armature.data.bones:
        if preset_name in ATTACHMENT_CATALOG and preset_name not in ATTACHMENT_PRESETS:
            bone_name = armature.data.bones[0].name
    if bone_name is None:
        return None
    if preset_name.startswith('Vol_'):
        from . import volume_authoring
        vkind = 'shield' if 'shield' in preset_name.lower() else 'target'
        return volume_authoring.add(context, armature, vkind, bone_name, name=preset_name)
    existing = {obj.name for obj in attachment_edit.blender_attachments
                .attachment_objects(armature)}
    name = preset_name
    suffix = 1
    while name in existing:
        name = f'{preset_name} {suffix:02d}'
        suffix += 1
    return attachment_edit.add(context, armature, bone_name, name)


def add_full_attachment_set(context, armature):
    """Every preset attachment point that fits this rig."""
    created = []
    for name, bone in ATTACHMENT_PRESETS.items():
        if bone not in armature.data.bones:
            continue
        obj = add_preset_attachment(context, armature, name, bone)
        if obj is not None:
            created.append(obj)
    return created


def _native_presets(armature,names):
    from .bone_structure import add_many
    specs=[]
    for name in names:
        parent,head,tail=BONE_PRESETS.get(name,('',(0,0,0),(0,0,.1)))
        specs.append(dict(name=name,parent=parent or '',head=head,tail=tail))
    return add_many(armature,specs)


def add_humanoid_rig(context, armature):
    """Fill in the standard humanoid chain."""
    from . import archive
    if archive.has_source(armature) and not armature.get('sc2_m3_from_scene'):
        return _native_presets(armature,[name for name in BONE_PRESETS if name not in armature.data.bones])
    created = []
    for name in BONE_PRESETS:
        created.extend(add_preset_bone(context, armature, name))
    return created
