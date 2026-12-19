# -*- coding: utf-8 -*-
"""Write the Blender actions back into the model's animation tracks.

The importer bakes every M3 track into an action; exporting runs the same maths
backwards, sample for sample. Unchanged tracks keep their sparse keys; edited and
new channels are resampled into the target model's own clip collections.
"""

import bpy

from ..core import animations as core_animations
from . import animations as blender_animations
from .convert import rot_fix_matrix, rot_fix_matrix_transpose

TRANSFORM_FIELDS = ('location', 'rotation', 'scale')


def track_blocks(doc):
    """clip name -> {anim_id: (section field, track block)}."""
    model = doc.model
    sequences = doc[model.sequences]
    groups = doc[model.sequence_transformation_groups]
    collections = doc[model.sequence_transformation_collections]

    found = {}
    for index, sequence in enumerate(sequences):
        name = core_animations.text_of(doc[sequence.name])
        group = groups[index] if index < len(groups) else None
        blocks = {}
        if group is not None and getattr(group.stc_indices, 'entries', None):
            for stc_index in doc[group.stc_indices]:
                if stc_index >= len(collections):
                    continue
                collection = collections[stc_index]
                anim_ids = (doc[collection.anim_ids]
                            if getattr(collection.anim_ids, 'entries', None) else ())
                anim_refs = (doc[collection.anim_refs]
                             if getattr(collection.anim_refs, 'entries', None) else ())
                for anim_id, reference in zip(anim_ids, anim_refs):
                    kind = reference >> 16
                    track_index = reference & 0xFFFF
                    if kind >= len(core_animations.TRACK_SECTIONS):
                        continue
                    field = core_animations.TRACK_SECTIONS[kind]
                    if not hasattr(collection, field):
                        continue
                    section = doc[getattr(collection, field)]
                    if track_index >= len(section):
                        continue
                    blocks[int(anim_id)] = (field, section[track_index])
        found[name] = blocks
    return found


def _local_from_basis(bone_index, parent_index, basis, rest, relative_inverse):
    """M3 local transform for a Blender ``matrix_basis``."""
    if parent_index < 0:
        return rest[bone_index] @ basis @ rot_fix_matrix_transpose
    return (rot_fix_matrix @ relative_inverse[bone_index].inverted()
            @ basis @ rot_fix_matrix_transpose)


def _local_matrix(armature, bone_name, bone_index, parent_index, rest,
                  relative_inverse):
    """M3 local transform from the pose bone's current matrix_basis."""
    pose_bone = armature.pose.bones.get(bone_name)
    if pose_bone is None:
        return None
    return _local_from_basis(bone_index, parent_index, pose_bone.matrix_basis,
                             rest, relative_inverse)


def _sample_frames(clip, rate=None):
    """Millisecond times to resample a clip at: one key per 30 fps frame.

    The times are derived from frame numbers so they land exactly on Blender's frame
    boundaries; stepping by ``1000 / 30`` accumulated a rounding error that made an
    edited pose come back a fraction of a degree off.
    """
    rate = rate or blender_animations.FRAME_RATE
    start_frame = int(round(int(clip.start_ms) / 1000.0 * rate))
    end_frame = int(round(int(clip.end_ms) / 1000.0 * rate))
    if end_frame < start_frame:
        end_frame = start_frame
    times = sorted({int(clip.start_ms), int(clip.end_ms)} | {
        int(round(frame / rate * 1000.0))
        for frame in range(start_frame, end_frame + 1)
        if clip.start_ms <= frame / rate * 1000.0 <= clip.end_ms})
    if len(times) < 2:
        times.append(times[0] + int(round(1000.0 / rate)))
    return times


def _lerp(frames, values, milliseconds):
    """Linear sample of a sparse track, for comparing edits between keys."""
    if not frames or not values:
        return None
    if milliseconds <= frames[0]:
        return values[0]
    if milliseconds >= frames[-1]:
        return values[-1]
    for index in range(1, len(frames)):
        if milliseconds <= frames[index]:
            span = frames[index] - frames[index - 1]
            ratio = 0.0 if span <= 0 else (milliseconds - frames[index - 1]) / span
            return tuple(a + (b - a) * ratio
                         for a, b in zip(values[index - 1], values[index]))
    return values[-1]


def _rebuild_track(doc, block, bone_field, times, matrices):
    """Replace a track's keys with freshly sampled ones."""
    frames_section = doc.section_for_reference(block, 'frames')
    frames_section.content = list(times)

    keys_section = doc.section_for_reference(block, 'keys')
    for matrix in matrices:
        location, quaternion, scale = matrix.decompose()
        entry = keys_section.content_add()
        if entry is None:
            return False
        if bone_field == 'rotation':
            entry.x = quaternion.x
            entry.y = quaternion.y
            entry.z = quaternion.z
            entry.w = quaternion.w
        elif bone_field == 'scale':
            entry.x, entry.y, entry.z = scale.x, scale.y, scale.z
        elif bone_field == 'location':
            entry.x, entry.y, entry.z = location.x, location.y, location.z
        else:
            return False
    return True


def _curves_for(channelbag, bone_name):
    """The three transform curves of a bone, keyed by channel name."""
    if channelbag is None:
        return {}
    paths = {
        'location': blender_animations.bone_path(bone_name,'location'),
        'rotation': blender_animations.bone_path(bone_name,'rotation_quaternion'),
        'scale': blender_animations.bone_path(bone_name,'scale'),
        'rotation_euler': blender_animations.bone_path(bone_name,'rotation_euler'),
        'rotation_axis_angle': blender_animations.bone_path(bone_name,'rotation_axis_angle'),
    }
    found = {}
    for channel, path in paths.items():
        curves = [curve for curve in channelbag.fcurves
                  if curve.data_path == path]
        if curves:
            found[channel] = sorted(curves, key=lambda curve: curve.array_index)
    return found


def _basis_at(curves, frame, defaults, rotation_mode='QUATERNION'):
    """matrix_basis of a bone at a frame, evaluated straight from the f-curves.

    Evaluating the curves avoids a frame_set per key, which is what made exporting a
    rigged model slow: the depsgraph re-evaluates the whole armature each time.
    """
    import mathutils

    location_default, rotation_default, scale_default = defaults
    location = list(location_default)
    rotation = list(rotation_default)
    scale = list(scale_default)
    for channel, values in (('location', location), ('rotation', rotation),
                            ('scale', scale)):
        axes = curves.get(channel)
        if not axes:
            continue
        for curve in axes:
            axis = curve.array_index
            if axis < len(values):
                values[axis] = curve.evaluate(frame)

    # Blender stores the quaternion curves as w, x, y, z
    quaternion = mathutils.Quaternion((rotation[0], rotation[1], rotation[2],
                                       rotation[3]))
    if rotation_mode not in ('QUATERNION', 'AXIS_ANGLE'):
        angles = list(quaternion.to_euler(rotation_mode))
        for curve in curves.get('rotation_euler', ()):
            angles[curve.array_index] = curve.evaluate(frame)
        quaternion = mathutils.Euler(angles, rotation_mode).to_quaternion()
    elif rotation_mode == 'AXIS_ANGLE':
        axis, angle = quaternion.to_axis_angle()
        values = [angle, *axis]
        for curve in curves.get('rotation_axis_angle', ()):
            values[curve.array_index] = curve.evaluate(frame)
        quaternion = mathutils.Quaternion(values[1:], values[0])
    matrix = mathutils.Matrix.Translation(location)
    matrix = matrix @ quaternion.to_matrix().to_4x4()
    for axis in range(3):
        matrix[axis][0] *= scale[0]
        matrix[axis][1] *= scale[1]
        matrix[axis][2] *= scale[2]
    return matrix


def _action_channelbag(action, armature):
    animation_data = armature.animation_data
    slot = animation_data.action_slot if animation_data else None
    if slot is None:
        return None
    try:
        return action.layers[0].strips[0].channelbag(slot)
    except (AttributeError, IndexError, TypeError):
        return None


def _channel_is_static(curves, defaults):
    """True when every curve of a channel only repeats the rest value."""
    for curve in curves:
        axis = curve.array_index
        expected = defaults[axis] if axis < len(defaults) else None
        if expected is None:
            return False
        for point in curve.keyframe_points:
            if abs(point.co[1] - expected) > 1e-4:
                return False
    return True


def _channels_animated(action, bone_names, bones=None, slot=None):
    """{(bone_index, channel)} the action actually animates.

    The action's own slot is used: the armature's currently assigned action may be
    nothing at all, and the conversion still has to see every clip's channels.
    """
    channelbag = None
    if len(getattr(action, 'slots', ())):
        try:
            channelbag = action.layers[0].strips[0].channelbag(slot or action.slots[0])
        except (AttributeError, IndexError, TypeError):
            channelbag = None
    found = set()
    if channelbag is None:
        channelbag = action if hasattr(action, 'fcurves') else None
    if channelbag is None:
        return found
    for bone_index, bone_name in enumerate(bone_names):
        curves = _curves_for(channelbag, bone_name)
        if curves.get('rotation_euler') or curves.get('rotation_axis_angle'):
            found.add((bone_index, 'rotation'))
        defaults = (blender_animations._defaults(bones[bone_index])
                    if bones is not None and bone_index < len(bones)
                    else None)
        for channel in ('location', 'rotation', 'scale'):
            axes = curves.get(channel)
            if not axes:
                continue
            if defaults is not None:
                # _defaults already returns a Blender quaternion (w, x, y, z), the
                # same order the curves use
                if channel == 'rotation':
                    values = defaults[1]
                elif channel == 'location':
                    values = defaults[0]
                else:
                    values = defaults[2]
                if _channel_is_static(axes, values):
                    # the old tools key every bone; baking those constant rest keys
                    # made bones that never move come back rotated
                    continue
            found.add((bone_index, channel))
    return found


def _doc_bone_indices(doc, bones):
    """Name -> index in the M3 bone section (the armature order can differ)."""
    mapping = {}
    for index, bone in enumerate(bones):
        if getattr(bone, 'name', None) is not None and bone.name.entries:
            mapping[core_animations.text_of(doc[bone.name])] = index
    return mapping


def _ensure_ids(animated, bones, ids, doc, bone_names):
    """One animation id per bone channel, shared by every clip that uses it.

    Real files reuse the same id across clips: the bone header can only hold one, and
    each clip has its own block for it.  Allocating per clip made the second clip
    overwrite the first one's id, so its track became orphaned and the import paired a
    quaternion track with a location field.
    """
    allocated = {}
    next_id = max(ids) + 1 if ids else 1
    used = set(core_animations.animation_owners(doc))
    for collection in doc[doc.model.sequence_transformation_collections]:
        used.update(doc[collection.anim_ids])
    doc_index = _doc_bone_indices(doc, bones)
    for bone_index, channel in sorted(animated):
        # the armature's bone order is hierarchical; find the bone by name
        index = doc_index.get(bone_names[bone_index], bone_index)
        if not 0 <= index < len(bones):
            continue
        reference = getattr(bones[index], channel, None)
        header = getattr(reference, 'header', None) if reference else None
        if header is None:
            continue
        existing = int(getattr(header, 'id', -1) or -1)
        if existing > 0:
            allocated[(bone_index, channel)] = existing
            ids.setdefault(existing, (bone_index, channel, 1))
            continue
        if next_id >= 0xffffffff:next_id = 1
        while next_id in used:
            next_id += 1
        if next_id >= 0xffffffff:raise ValueError('没有可用的动画 ID')
        header.id = next_id
        used.add(next_id)
        if hasattr(header, 'interpolation'):
            header.interpolation = 1
        allocated[(bone_index, channel)] = next_id
        ids[next_id] = (bone_index, channel, 1)
        next_id += 1
    return allocated


def _ensure_clip_tracks(doc, collection, channels, allocated, blocks, armature,
                        bone_names):
    """Give this clip a block for every channel it animates; returns new tracks."""
    created = {}
    sections = {}
    for bone_index, channel in sorted(channels):
        anim_id = allocated.get((bone_index, channel))
        if anim_id is None or anim_id in blocks or anim_id in created:
            continue
        kind = 'sd4q' if channel == 'rotation' else 'sd3v'
        if kind not in sections:
            reference = getattr(collection, kind, None)
            index = getattr(reference, 'index', 0) if reference else 0
            if 0 < index < len(doc):
                sections[kind] = doc[index]
            else:
                sections[kind] = doc.section_for_reference(collection, kind,
                                                           version=0)
            for name in ('anim_ids', 'anim_refs'):
                ref = getattr(collection, name, None)
                idx = getattr(ref, 'index', 0) if ref else 0
                sections[name] = (doc[idx] if 0 < idx < len(doc)
                                  else doc.section_for_reference(collection, name))
        section = sections[kind]
        block = section.content_add()
        if block is None:
            continue
        kind_index = core_animations.TRACK_SECTIONS.index(kind)
        track_index = len(section) - 1
        sections['anim_ids'].content = list(sections['anim_ids'].content) + [anim_id]
        sections['anim_refs'].content = list(sections['anim_refs'].content) + [
            (kind_index << 16) | track_index]
        created[anim_id] = (kind, block, bone_index, channel)
    return created


def apply(doc, armature, bone_names, clips=None):
    """Resample the transform tracks whose animation actually changed.

    Everything is evaluated from the f-curves: no frame_set, so a 24 clip model
    exports in a second or two, and untouched tracks keep their original sparse keys.
    """
    model = doc.model
    # resolve the section itself: reading a reference whose entry count is stale gives
    # a copy, and writing the new animation ids into a copy loses them
    bone_index = getattr(model.bones, 'index', 0)
    bones = (doc[bone_index] if 0 < bone_index < len(doc) else doc[model.bones])
    parents = [bone.parent for bone in bones]
    rest, relative_inverse = blender_animations._rest_data(
        armature, bone_names, parents)
    ids = core_animations.bone_animation_ids(doc)
    all_clips = {clip.name: clip for clip in core_animations.read_clips(doc)}
    from . import camera_cut
    cut_points={name:{index:camera_cut.points(doc,clip,index) for index in range(len(bones))}
                for name,clip in all_clips.items()}
    collections_by_name = {}
    for collection in doc[model.sequence_transformation_collections]:
        name_section = (doc[collection.name]
                        if getattr(collection.name, 'entries', None) else None)
        if name_section is not None:
            collections_by_name[core_animations.text_of(name_section)] = collection
    # A renamed/copied native clip can retain independently named Track Sets.
    # New bone channels belong to its default set, not a same-named set elsewhere.
    from ..core.animation_edit import clip_groups
    for name, group in clip_groups(doc).items():
        candidates=[doc[model.sequence_transformation_collections][i] for i in doc[group.stc_indices]]
        if candidates:
            collections_by_name[name]=next((c for c in candidates
                if core_animations.text_of(doc[c.name]).endswith('_full')),candidates[0])

    actions = {}
    slots = {}
    for action, slot in blender_animations.model_actions(armature):
        name = action.get(blender_animations.CLIP_PROP)
        if name:
            actions[name] = action
            slots[name] = slot

    if not actions:
        return 0

    # allocate one animation id per animated bone channel, shared by every clip
    animated_by_action = {}
    unchanged_by_action = {}
    all_animated = set()
    for name, action in actions.items():
        import json
        untouched=set()
        original=json.loads(action.get(blender_animations.CURVES_PROP,'{}'))
        if (original and not armature.get('sc2_m3_from_scene') and
                action.get(blender_animations.REST_PROP)==blender_animations.rest_signature(armature)):
            current=blender_animations.curve_signatures(action,slots[name])
            for index,bone_name in enumerate(bone_names):
                for channel,path,width in (('location','location',3),('rotation','rotation_quaternion',4),('scale','scale',3)):
                    keys=[blender_animations.bone_path(bone_name,path)+f'#{i}' for i in range(width)]
                    if all(key in original and current.get(key)==original[key] for key in keys):
                        if channel!='rotation' or armature.pose.bones[bone_name].rotation_mode=='QUATERNION':
                            untouched.add((index,channel))
        untouched={item for item in untouched if not cut_points.get(name,{}).get(item[0])}
        unchanged_by_action[name]=untouched
        channels = _channels_animated(action, bone_names,
                                     None if armature.get('sc2_m3_from_scene') else bones,
                                     slots[name])
        channels -= untouched
        animated_by_action[name] = channels
        all_animated |= channels
    allocated = _ensure_ids(all_animated, bones, ids, doc, bone_names)

    scene = bpy.context.scene
    previous_frame = scene.frame_current
    animation_data = armature.animation_data or armature.animation_data_create()
    previous_action = animation_data.action
    previous_slot = animation_data.action_slot
    pose_defaults = {name: (tuple(armature.pose.bones[name].location),
                            tuple(armature.pose.bones[name].matrix_basis.to_quaternion()),
                            tuple(armature.pose.bones[name].scale)) for name in bone_names}

    updated = 0
    try:
        for clip_name, blocks in track_blocks(doc).items():
            if clips is not None and clip_name not in clips:
                continue
            action = actions.get(clip_name)
            clip = all_clips.get(clip_name)
            if action is None or clip is None:
                continue
            rate = float(action.get(blender_animations.RATE_PROP,
                         armature.get(blender_animations.RATE_PROP,
                                      blender_animations.FRAME_RATE)))

            wanted = {}
            for anim_id, (section_field, block) in blocks.items():
                info = ids.get(anim_id)
                if info is None:
                    continue
                bone_index, bone_field, _interpolation = info
                if (bone_index,bone_field) in unchanged_by_action.get(clip_name,()):
                    continue
                if bone_field not in TRANSFORM_FIELDS:
                    continue
                if section_field not in ('sd3v', 'sd4q'):
                    continue
                if bone_index >= len(bone_names):
                    continue
                wanted[anim_id] = (section_field, block, bone_index, bone_field)

            # a model built from scratch has no tracks yet: create the ones the
            # action animates so its motion is exported instead of dropped
            collection = collections_by_name.get(clip_name)
            if collection is not None:
                wanted.update(_ensure_clip_tracks(
                    doc, collection, animated_by_action.get(clip_name, ()),
                    allocated, set(wanted), armature, bone_names))

            if not wanted:
                continue

            blender_animations._assign_action(
                armature, action,
                slots[clip_name])
            channelbag = _action_channelbag(action, armature)

            curves = {}
            defaults = {}
            basis_cache = {}

            def basis(bone_index, milliseconds):
                key = (bone_index, int(milliseconds))
                if key in basis_cache:
                    return basis_cache[key]
                bone_name = bone_names[bone_index]
                if bone_index not in curves:
                    curves[bone_index] = _curves_for(channelbag, bone_name)
                if bone_index not in defaults:
                    defaults[bone_index] = blender_animations._defaults(
                        bones[bone_index])
                    if armature.get('sc2_m3_from_scene'):
                        defaults[bone_index] = pose_defaults[bone_name]
                frame = milliseconds / 1000.0 * rate
                matrix = _basis_at(curves[bone_index], frame,
                                   defaults[bone_index],
                                   armature.pose.bones[bone_name].rotation_mode)
                basis_cache[key] = matrix
                return matrix

            changed = {}
            for anim_id, (section_field, block, bone_index,
                          bone_field) in wanted.items():
                frames = (list(doc[block.frames])
                          if getattr(block.frames, 'entries', None) else [])
                if cut_points.get(clip_name,{}).get(bone_index):
                    changed[anim_id] = wanted[anim_id]
                    continue
                values = core_animations._decode_keys(doc, block)
                if not frames or len(frames) != len(values):
                    changed[anim_id] = wanted[anim_id]
                    continue

                # compare at the file's keys *and* at the action's own keys, so an
                # edit inserted between two file keys is not missed
                bone_curves = curves.get(bone_index)
                if bone_curves is None:
                    bone_curves = _curves_for(channelbag, bone_names[bone_index])
                    curves[bone_index] = bone_curves
                action_times = set()
                for channel_curves in bone_curves.values():
                    for curve in channel_curves:
                        for point in curve.keyframe_points:
                            action_times.add(
                                int(round(point.co[0] / rate * 1000.0)))
                check_times = sorted(set(int(frame) for frame in frames)
                                     | action_times)

                ok = True
                for milliseconds in check_times:
                    stored = _lerp(frames, values, milliseconds)
                    if stored is None:
                        ok = False
                        break
                    local = _local_from_basis(
                        bone_index, parents[bone_index],
                        basis(bone_index, milliseconds), rest,
                        relative_inverse)
                    location, quaternion, scale = local.decompose()
                    if bone_field == 'rotation':
                        expected = (quaternion.w, quaternion.x, quaternion.y,
                                    quaternion.z)
                        dot = sum(a * b for a, b in zip(stored, expected))
                        if dot < 0.0:
                            stored = tuple(-value for value in stored)
                    elif bone_field == 'scale':
                        expected = (scale.x, scale.y, scale.z)
                    else:
                        expected = (location.x, location.y, location.z)
                    if any(abs(a - b) > 1e-3
                           for a, b in zip(stored, expected)):
                        ok = False
                        break
                if not ok:
                    changed[anim_id] = wanted[anim_id]

            if not changed:
                continue

            times = _sample_frames(clip, rate)
            cached = {}
            bone_times = {}
            for bone_index in {item[2] for item in changed.values()}:
                bone_times[bone_index]=sorted(set(times)|cut_points.get(clip_name,{}).get(bone_index,set()))
                cached[bone_index] = [
                    _local_from_basis(bone_index, parents[bone_index],
                                      basis(bone_index, milliseconds), rest,
                                      relative_inverse)
                    for milliseconds in bone_times[bone_index]]

            for anim_id, (section_field, block, bone_index,
                          bone_field) in changed.items():
                if _rebuild_track(doc, block, bone_field, bone_times[bone_index],
                                  cached[bone_index]):
                    updated += 1
    finally:
        animation_data.action = previous_action
        if previous_slot is not None:
            animation_data.action_slot = previous_slot
        scene.frame_set(previous_frame)
    return updated
