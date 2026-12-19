# -*- coding: utf-8 -*-
"""M3 animation <-> Blender actions.

Blender 4.4+ replaced ``Action.fcurves`` with slotted actions, so curves live at
``action.layers[0].strips[0].channelbag(slot).fcurves``.  One action is created
per M3 sequence (``SEQS``).

M3 bone tracks are local transforms in M3's bone space, while the Blender rest
bones are rebuilt from the inverse bind matrices and rotated by ``rot_fix``.  The
gap is a constant per-bone correction, so every action is *baked*:

    matrix_basis = left @ LocRotScale(loc, rot, scale) @ right

Every bone is baked in every action, using the M3 default values where a track
does not exist.  That makes the action fully determine the pose — otherwise
bones without tracks would keep whatever the previous action left behind.
"""

import mathutils
import bpy

from ..core import animations as core_animations
from .convert import rot_fix_matrix, rot_fix_matrix_transpose, to_bl_quat, to_bl_vec3

FRAME_RATE = 30


def bone_path(name,property=None):
    """RNA paths must escape names independently of their M3 CHAR encoding."""
    path='pose.bones["'+bpy.utils.escape_identifier(name)+'"]'
    return path+'.'+property if property else path


def set_frame_rate(rate):
    """Use the frame rate the user asked for when converting ms to frames."""
    global FRAME_RATE
    try:
        rate = float(rate)
    except (TypeError, ValueError):
        return FRAME_RATE
    if 1.0 <= rate <= 240.0:
        FRAME_RATE = rate
    return FRAME_RATE
CLIP_PROP = 'sc2_m3_clip'
CLIP_START_PROP = 'sc2_m3_clip_start_ms'
CLIP_END_PROP = 'sc2_m3_clip_end_ms'
#: the remaining SEQS fields, editable as the Art Tools' Anim Props
SPEED_PROP = 'sc2_m3_clip_speed'
FREQUENCY_PROP = 'sc2_m3_clip_frequency'
FLAGS_PROP = 'sc2_m3_clip_flags'
#: fade time in milliseconds, the Art Tools' blend field
BLEND_PROP = 'sc2_m3_clip_blend_ms'

#: on the armature: available clip names and clip -> action name
CLIPS_PROP = 'sc2_m3_clips'
ACTIONS_PROP = 'sc2_m3_actions'
RATE_PROP = 'sc2_m3_frame_rate'
CURVES_PROP = 'sc2_m3_imported_curve_signatures'
REST_PROP = 'sc2_m3_imported_rest_signature'
ACTION_IDS_PROP = 'sc2_m3_action_ids'
ACTION_ID_PROP = 'sc2_m3_action_id'
ACTION_SLOTS_PROP = 'sc2_m3_action_slots'


def store_action_ids(armature,actions):
    import json,uuid
    ids={}
    for action in actions:
        if ACTION_ID_PROP not in action:action[ACTION_ID_PROP]=uuid.uuid4().hex
        ids[action.name]=action[ACTION_ID_PROP]
    armature[ACTION_IDS_PROP]=json.dumps(ids)


def rest_signature(armature):
    import hashlib
    values=[(bone.name,tuple(v for row in bone.matrix_local for v in row)) for bone in armature.data.bones]
    return hashlib.sha256(repr(values).encode()).hexdigest()


def curve_signatures(action,slot):
    """Detect untouched imported curves without numerical roundtrip resampling."""
    import hashlib
    from .scene_model import _curves_of
    result={}
    for curve in _curves_of(action,slot):
        if not curve.data_path.startswith('pose.bones['):continue
        if curve.modifiers:
            # Modifiers require evaluation; never classify them as untouched.
            continue
        values=(curve.mute,curve.extrapolation,
                [(tuple(p.co),tuple(p.handle_left),tuple(p.handle_right),p.interpolation,
                  p.easing,p.amplitude,p.back,p.period) for p in curve.keyframe_points])
        result[curve.data_path+'#'+str(curve.array_index)]=hashlib.sha256(repr(values).encode()).hexdigest()
    return result


def model_actions(armature):
    """Resolve actions through this rig's clip index, active action and NLA."""
    found = {}
    data = armature.animation_data
    import json
    excluded=set(json.loads(armature.get('sc2_m3_excluded_actions','[]')))
    remembered=json.loads(armature.get(ACTION_SLOTS_PROP,'{}'))

    def add(action, slot=None):
        if action is None:
            return
        if action.get(ACTION_ID_PROP) in excluded:
            return
        slots = getattr(action, 'slots', ())
        if slot is None and action.get(ACTION_ID_PROP) in remembered:
            slot=next((s for s in slots if s.identifier==remembered[action[ACTION_ID_PROP]]),None)
        if slot is None and len(slots) == 1:
            slot = slots[0]
        if slots and slot is None:
            raise ValueError(f'{action.name}: 多个 Action slot，无法确定目标骨架的动画槽')
        previous = found.get(action.name)
        if previous is not None and previous[1] != slot:
            raise ValueError(f'{action.name}: 同一骨架引用了多个动画槽，请拆分动作')
        found[action.name] = (action, slot)

    if data is not None:
        add(data.action, data.action_slot)
        for track in data.nla_tracks:
            for strip in track.strips:
                add(strip.action, getattr(strip, 'action_slot', None))
    mapping = armature.get(ACTIONS_PROP, {})
    import json
    identities=json.loads(armature.get(ACTION_IDS_PROP,'{}'))
    for action_name in mapping.values():
        if action_name not in found:
            action=bpy.data.actions.get(action_name)
            if action is None and action_name in identities:
                matches=[a for a in bpy.data.actions if a.get(ACTION_ID_PROP)==identities[action_name]]
                if len(matches)>1:raise ValueError('复制的动作身份重复，请为目标骨架重新选择动作')
                action=matches[0] if matches else None
            add(action)
    return list(found.values())

#: sequences the game uses by default, in priority order
DEFAULT_CLIP_ORDER = ('Stand', 'Stand 01', 'Portrait Stand', 'Stand Work')


def ms_to_frame(ms):
    return ms / 1000.0 * FRAME_RATE


def frame_to_ms(frame):
    return int(round(frame / FRAME_RATE * 1000.0))


def _channelbag(action, armature):
    """Return (slot, channelbag) for an armature action, creating them if needed."""
    slot = action.slots[0] if len(action.slots) else \
        action.slots.new(id_type='OBJECT', name=armature.name)

    layer = action.layers[0] if len(action.layers) else action.layers.new('Base')
    strip = layer.strips[0] if len(layer.strips) else layer.strips.new(type='KEYFRAME')
    return slot, strip.channelbag(slot, ensure=True)


def _write_curve(bag, data_path, index, keys, group):
    if not keys:
        return None
    curve = bag.fcurves.find(data_path, index=index) or \
        bag.fcurves.new(data_path, index=index, group_name=group)

    curve.keyframe_points.add(len(keys))
    coordinates = []
    for frame, value in keys:
        coordinates.append(frame)
        coordinates.append(value)
    curve.keyframe_points.foreach_set('co', coordinates)
    for point in curve.keyframe_points:
        point.interpolation = 'LINEAR'
    curve.update()
    return curve


def _rest_data(armature, bone_names, parent_indices):
    """Rest matrices and inverse parent-relative rest matrices, in M3 bone order.

    Blender's ``armature.data.bones`` is ordered by hierarchy, which does not
    match the M3 bone indices, so everything is looked up by name here.
    """
    rest = []
    for name in bone_names:
        bone = armature.data.bones.get(name)
        rest.append(bone.matrix_local.copy() if bone is not None
                    else mathutils.Matrix.Identity(4))

    relative_inverse = {}
    for index, parent_index in enumerate(parent_indices):
        if parent_index < 0:
            continue
        relative = rest[parent_index].inverted() @ rest[index]
        relative_inverse[index] = relative.inverted()
    return rest, relative_inverse


def _basis(index, parent_index, local, rest, relative_inverse):
    """Blender ``matrix_basis`` for one M3 local transform.

    The mesh deform of a pose bone is ``P @ R^-1``, and ``R = bind @ rot_fix``
    because the rest bones were rebuilt from the inverse bind matrices.  Solving
    ``P = W @ rot_fix`` (``W`` being the M3 world transform) gives
    ``basis = R^-1 @ M @ rot_fix`` for a root and
    ``basis = rel^-1 @ rot_fix^-1 @ M @ rot_fix`` for a child.
    """
    if parent_index < 0:
        return rest[index].inverted() @ local @ rot_fix_matrix
    return relative_inverse[index] @ rot_fix_matrix_transpose @ local @ rot_fix_matrix


def _defaults(bone):
    return (to_bl_vec3(bone.location.default),
            to_bl_quat(bone.rotation.default),
            to_bl_vec3(bone.scale.default))


def _thin_times(times, minimum_gap):
    """Drop keys closer than ``minimum_gap`` ms; the first and last always stay."""
    ordered = sorted(times)
    if minimum_gap <= 0 or len(ordered) < 3:
        return ordered
    kept = [ordered[0]]
    for value in ordered[1:-1]:
        if value - kept[-1] >= minimum_gap:
            kept.append(value)
    kept.append(ordered[-1])
    return kept


def build_action(clip, doc, armature, bone_names, bind_scales, name,
                 minimum_key_gap=0):
    """Bake one M3 clip into a Blender action."""
    model = doc.model
    bones = doc[model.bones]
    ids = core_animations.bone_animation_ids(doc)
    rest, relative_inverse = _rest_data(
        armature, bone_names, [bone.parent for bone in bones])

    action = bpy.data.actions.new(name)
    action[RATE_PROP] = FRAME_RATE
    action.use_fake_user = True
    action[CLIP_PROP] = clip.name
    action[CLIP_START_PROP] = int(clip.start_ms)
    action[CLIP_END_PROP] = int(clip.end_ms)
    # the rest of the SEQS record: the Art Tools call these the Anim Props
    action[SPEED_PROP] = float(getattr(clip, 'movement_speed', 0.0) or 0.0)
    action[FREQUENCY_PROP] = int(getattr(clip, 'frequency', 0) or 0)
    action[FLAGS_PROP] = int(getattr(clip, 'flags', 0) or 0)
    action[BLEND_PROP] = int(getattr(clip, 'ms_blend', 0) or 0)

    slot, bag = _channelbag(action, armature)

    # group track times per bone so the three channels share one time base
    per_bone = {}
    for anim_id, track in clip.tracks.items():
        info = ids.get(anim_id)
        if info is None:
            continue
        bone_index, field, _interpolation = info
        if field not in ('location', 'rotation', 'scale'):
            continue
        per_bone.setdefault(bone_index, {})[field] = track

    for bone_index, bone in enumerate(bones):
        if bone_index >= len(bone_names):
            continue
        bone_name = bone_names[bone_index]
        tracks = per_bone.get(bone_index, {})

        # Bones without tracks still need their M3 default pose, otherwise they
        # would keep whatever the previously assigned action left behind.
        times = set()
        for track in tracks.values():
            times.update(track.frames)
        if not times:
            times.add(int(clip.start_ms))
        elif minimum_key_gap:
            times = set(_thin_times(times, minimum_key_gap))

        default_loc, default_rot, default_scale = _defaults(bone)
        data_paths = {
            'location': bone_path(bone_name,'location'),
            'rotation': bone_path(bone_name,'rotation_quaternion'),
            'scale': bone_path(bone_name,'scale'),
        }
        curves = {'location': [[], [], []], 'rotation': [[], [], [], []],
                  'scale': [[], [], []]}

        previous_quaternion = None
        for millisecond in sorted(times):
            frame = ms_to_frame(millisecond)
            location = tracks['location'].sample(millisecond, default_loc) \
                if 'location' in tracks else default_loc
            rotation = tracks['rotation'].sample(millisecond, default_rot) \
                if 'rotation' in tracks else default_rot
            scale = tracks['scale'].sample(millisecond, default_scale) \
                if 'scale' in tracks else default_scale

            local = mathutils.Matrix.LocRotScale(
                mathutils.Vector(location), mathutils.Quaternion(rotation),
                mathutils.Vector(scale))
            matrix = _basis(bone_index, bone.parent, local, rest, relative_inverse)
            baked_location, baked_rotation, baked_scale = matrix.decompose()

            if previous_quaternion is not None:
                baked_rotation.make_compatible(previous_quaternion)
            previous_quaternion = baked_rotation

            for axis in range(3):
                curves['location'][axis].append((frame, baked_location[axis]))
                curves['scale'][axis].append((frame, baked_scale[axis]))
            for axis in range(4):
                curves['rotation'][axis].append((frame, baked_rotation[axis]))

        for channel, axes in curves.items():
            for axis, keys in enumerate(axes):
                _write_curve(bag, data_paths[channel], axis, keys, bone_name)

    import json
    action[CURVES_PROP]=json.dumps(curve_signatures(action,slot))
    action[REST_PROP]=rest_signature(armature)
    return action, slot


def import_animations(context, doc, armature, bone_names, bind_scales,
                      minimum_key_gap=0):
    """Create one action per M3 sequence. Returns ``(actions, default)``."""
    clips = core_animations.read_clips(doc)

    actions = []
    used_names = set()
    for clip in clips:
        base = clip.name or f'Animation_{len(actions)}'
        unique = base
        counter = 1
        while unique in used_names:
            counter += 1
            unique = f'{base}.{counter:03d}'
        used_names.add(unique)

        action, slot = build_action(clip, doc, armature, bone_names, bind_scales,
                                    unique, minimum_key_gap=minimum_key_gap)
        actions.append((action, slot, clip))

    for pose_bone in armature.pose.bones:
        pose_bone.rotation_mode = 'QUATERNION'

    default = _pick_default(actions)
    if default is not None:
        _assign_action(armature, default[0], default[1])

    if actions:
        context.scene.render.fps = int(round(FRAME_RATE))
        context.scene.frame_start = 0
        context.scene.frame_end = max(
            1, int(round(ms_to_frame(max(clip.end_ms for _a, _s, clip in actions)))))

    return actions, default


def _pick_default(actions):
    by_name = {clip.name: (action, slot) for action, slot, clip in actions}
    for name in DEFAULT_CLIP_ORDER:
        if name in by_name:
            return by_name[name]

    candidates = [(action, slot) for action, slot, clip in actions
                  if 'stand' in clip.name.lower() and 'death' not in clip.name.lower()]
    if candidates:
        return candidates[0]
    return (actions[0][0], actions[0][1]) if actions else None


def _assign_action(armature, action, slot):
    if armature.animation_data is None:
        armature.animation_data_create()
    armature.animation_data.action = action
    try:
        armature.animation_data.action_slot = slot
    except (AttributeError, TypeError):
        pass


def assign_action(armature, action):
    """Assign an existing action to an armature, picking a matching slot."""
    if action is None:
        return False
    import json
    identifier=json.loads(armature.get(ACTION_SLOTS_PROP,'{}')).get(action.get(ACTION_ID_PROP))
    slot = next((s for s in action.slots if s.identifier==identifier),None) if identifier else (
        action.slots[0] if len(action.slots)==1 else None)
    if slot is None:
        return False
    _assign_action(armature, action, slot)
    return True


# ---------------------------------------------------------------- clip index

def store_clip_index(armature, actions):
    """Remember which action belongs to which M3 clip, for the UI dropdown."""
    names = []
    mapping = {}
    for action, _slot, clip in actions:
        names.append(clip.name)
        mapping[clip.name] = action.name
    armature[CLIPS_PROP] = '\n'.join(names)
    armature[ACTIONS_PROP] = mapping
    store_action_ids(armature,[action for action,_slot,_clip in actions])

    # fill the UI list used by the panel
    if hasattr(armature, 'sc2_m3_clip_items'):
        items = armature.sc2_m3_clip_items
        items.clear()
        for name in names:
            items.add().clip_name = name
        armature.sc2_m3_clip_index = 0


def push_clips_to_nla(armature, actions, spacing=0):
    """Put every clip on its own muted NLA track.

    That is Blender's own animation library: the NLA editor lists all clips,
    each can be unmuted or soloed to play, and the strips can be edited like any
    other NLA data.  Muted by default so the assigned action keeps playing.
    """
    if armature.animation_data is None:
        armature.animation_data_create()
    data = armature.animation_data

    # NLA tracks cannot carry custom properties, so they are identified by name
    clip_names = {clip.name for _action, _slot, clip in actions}
    for track in list(data.nla_tracks):
        if track.name in clip_names:
            data.nla_tracks.remove(track)

    cursor = 0
    for action, slot, clip in actions:
        track = data.nla_tracks.new()
        track.name = clip.name

        if spacing > 0:
            # lay the clips out one after another with a gap, like the Art Tools do
            start = cursor
            cursor = start + max(1, int(round(ms_to_frame(
                max(0, clip.end_ms - clip.start_ms))))) + int(spacing)
        else:
            start = int(round(ms_to_frame(clip.start_ms)))
        # NOTE: never assign ``strip.action_slot`` here — doing so crashes
        # Blender 5.2 with an access violation. The slot is bound automatically
        # from the strip's action and the armature it lives on.
        strip = track.strips.new(clip.name, start, action)
        strip.mute = True
        if strip.action_slot is None and slot is not None:
            # the auto-bind failed; drop the strip rather than risk a crash
            data.nla_tracks.remove(track)

    return data.nla_tracks


def clip_names(armature):
    raw = armature.get(CLIPS_PROP, '')
    return [name for name in raw.split('\n') if name]


def action_for_clip(armature, clip_name):
    mapping = armature.get(ACTIONS_PROP)
    if mapping is None:
        return None
    try:
        action_name = mapping.to_dict().get(clip_name)
    except AttributeError:
        action_name = mapping.get(clip_name) if hasattr(mapping, 'get') else None
    if not action_name:
        return None
    return bpy.data.actions.get(action_name)


def assign_clip(armature, clip_name):
    """Switch an armature to the action of ``clip_name``."""
    action = action_for_clip(armature, clip_name)
    if action is None:
        return False
    result=assign_action(armature, action)
    from . import animation_sets
    animation_sets.update_timeline(bpy.context.scene,armature,action)
    return result
