# -*- coding: utf-8 -*-
"""Read M3 animation: sequences, their transformation collections and tracks.

Layout, as seen from a model:

    MODL.sequences            -> SEQS       one clip: name, start/end ms, flags
    MODL.sequence_transformation_groups -> STG_  per sequence, lists STC_ indices
    MODL.sequence_transformation_collections -> STC_

A ``STC_`` is one "animation" layer of a sequence.  It holds

    anim_ids  : uint32[]  animation ids, one per track
    anim_refs : uint32[]  (track kind << 16) | (index into that kind's section)

and the track sections themselves (``sd3v``, ``sd4q``, ``sdev`` …).  Each track
block is ``{frames: int32[] ms, flags, fend, keys: <value type>[]}``.

Animation ids are the same ids stored in ``BONE.location/rotation/scale`` headers,
which is how a track is matched to the property it animates.
"""

TRACK_SECTIONS = (
    'sdev', 'sd2v', 'sd3v', 'sd4q', 'sdcc', 'sdr3', 'sdu8',
    'sds6', 'sdu6', 'sds3', 'sdu3', 'sdfg', 'sdmb',
)

#: bone fields that carry an animation id, in the order used by the exporter
BONE_ANIMATED_FIELDS = ('location', 'rotation', 'scale', 'batching')


def text_of(section):
    """Read a CHAR section as text (UTF-8 when the bytes are valid UTF-8)."""
    if section is None:
        return ''
    data = bytes(c & 0xFF for c in section if c != 0)
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return ''.join(chr(byte) for byte in data)


class TrackKeys:
    """One animation track: key times in ms plus decoded values."""

    __slots__ = ('kind', 'frames', 'values', 'interpolation')

    def __init__(self, kind, frames, values, interpolation=1):
        self.kind = kind
        self.frames = frames
        self.values = values
        self.interpolation = interpolation

    def __len__(self):
        return len(self.frames)

    def sample(self, ms, default, force_linear=False):
        """Value at ``ms``; constant tracks hold the previous key.

        ``force_linear`` overrides the stored interpolation: texture scroll
        tracks are authored as two keys (0 -> -1) at interpolation 0, which is
        meant to glide, not step.
        """
        frames = self.frames
        if not frames:
            return default
        if ms <= frames[0]:
            return self.values[0]
        if ms >= frames[-1]:
            return self.values[-1]

        low, high = 0, len(frames) - 1
        while low + 1 < high:
            middle = (low + high) // 2
            if frames[middle] <= ms:
                low = middle
            else:
                high = middle

        if self.interpolation == 0 and not force_linear:
            return self.values[low]

        span = frames[high] - frames[low]
        factor = 0.0 if span == 0 else (ms - frames[low]) / span
        start, end = self.values[low], self.values[high]
        if isinstance(start, tuple) and len(start) == 4 and self.kind == 'sd4q':
            return _nlerp(start, end, factor)
        if isinstance(start, tuple):
            return tuple(a + (b - a) * factor for a, b in zip(start, end))
        return start + (end - start) * factor

    def __repr__(self):
        return f'TrackKeys({self.kind}, {len(self.frames)} keys)'


def _nlerp(start, end, factor):
    """Normalised linear interpolation with sign flip for the shortest arc."""
    if sum(a * b for a, b in zip(start, end)) < 0.0:
        end = tuple(-value for value in end)
    mixed = tuple(a + (b - a) * factor for a, b in zip(start, end))
    length = sum(value * value for value in mixed) ** 0.5
    if length < 1e-12:
        return start
    return tuple(value / length for value in mixed)


class Clip:
    """One SEQS record plus every track that belongs to it."""

    __slots__ = ('name', 'start_ms', 'end_ms', 'movement_speed', 'frequency', 'flags',
                 'ms_blend', 'replay_start', 'replay_end', 'tracks')

    def __init__(self, name, start_ms, end_ms, movement_speed=0.0, frequency=0,
                 flags=0, ms_blend=0, replay_start=1, replay_end=1):
        self.name = name
        self.start_ms = start_ms
        self.end_ms = end_ms
        self.movement_speed = movement_speed
        self.frequency = frequency
        self.flags = flags
        self.ms_blend = ms_blend
        self.replay_start = replay_start
        self.replay_end = replay_end
        self.tracks = {}

    @property
    def duration_ms(self):
        return max(0, self.end_ms - self.start_ms)

    def __repr__(self):
        return f'Clip({self.name!r}, {self.start_ms}-{self.end_ms}, {len(self.tracks)} tracks)'


def _read_block(doc, block):
    frames = list(doc[block.frames]) if block.frames.entries else []
    keys = doc[block.keys] if block.keys.entries else ()
    return frames, list(keys)


def _decode_keys(doc, block):
    """Read a track block's keys as a list of plain values."""
    ref = block.keys
    if not ref.entries:
        return []

    section = doc[ref]
    name = section.desc.history.name

    values = []
    for value in section:
        if name == 'VEC3':
            values.append((value.x, value.y, value.z))
        elif name == 'VEC2':
            values.append((value.x, value.y))
        elif name == 'VEC4':
            values.append((value.x, value.y, value.z, value.w))
        elif name == 'QUAT':
            values.append((value.w, value.x, value.y, value.z))
        elif name == 'COL':
            values.append((value.r, value.g, value.b, value.a))
        else:
            values.append(value)
    return values


def read_clips(doc):
    """Every SEQS of the model, with its tracks keyed by animation id."""
    model = doc.model
    sequences = doc[model.sequences]
    groups = doc[model.sequence_transformation_groups]
    collections = doc[model.sequence_transformation_collections]

    clips = []
    for index, sequence in enumerate(sequences):
        clip = Clip(
            name=text_of(doc[sequence.name]),
            start_ms=sequence.anim_ms_start,
            end_ms=sequence.anim_ms_end,
            movement_speed=getattr(sequence, 'movement_speed', 0.0),
            frequency=getattr(sequence, 'frequency', 0),
            flags=getattr(sequence, 'flags', 0),
            ms_blend=getattr(sequence, 'ms_blend', 0) or 0,
            replay_start=getattr(sequence, 'replay_start', 1) or 0,
            replay_end=getattr(sequence, 'replay_end', 1) or 0,
        )

        group = groups[index] if index < len(groups) else None
        if group is None or not group.stc_indices.entries:
            clips.append(clip)
            continue

        for stc_index in doc[group.stc_indices]:
            if stc_index >= len(collections):
                continue
            collection = collections[stc_index]
            anim_ids = doc[collection.anim_ids] if collection.anim_ids.entries else ()
            anim_refs = doc[collection.anim_refs] if collection.anim_refs.entries else ()

            for anim_id, reference in zip(anim_ids, anim_refs):
                kind_index = reference >> 16
                track_index = reference & 0xFFFF
                if kind_index >= len(TRACK_SECTIONS):
                    continue
                field = TRACK_SECTIONS[kind_index]
                if not hasattr(collection, field):
                    continue
                track_section = doc[getattr(collection, field)]
                if track_index >= len(track_section):
                    continue

                block = track_section[track_index]
                frames = list(doc[block.frames]) if block.frames.entries else []
                values = _decode_keys(doc, block)

                if field == 'sdev':
                    # events are kept but not played back as transforms
                    clip.tracks[anim_id] = TrackKeys(field, frames, values,
                                                     getattr(block, 'flags', 1))
                    continue

                clip.tracks[anim_id] = TrackKeys(field, frames, values,
                                                 getattr(block, 'flags', 1))

        clips.append(clip)

    return clips


def bone_animation_ids(doc):
    """Map animation id -> (bone index, property, interpolation) for animated fields."""
    model = doc.model
    mapping = {}
    for bone_index, bone in enumerate(doc[model.bones]):
        for field in BONE_ANIMATED_FIELDS:
            reference = getattr(bone, field, None)
            if reference is None:
                continue
            header = getattr(reference, 'header', None)
            if header is None:
                continue
            identifier = int(getattr(header, 'id', -1))
            if identifier <= 0:
                # a default reference (id 0 / -1) means "not animated"
                continue
            mapping[identifier] = (bone_index, field,
                                   int(getattr(header, 'interpolation', 1)))
    return mapping


def sequence_names(doc):
    model = doc.model
    return [text_of(doc[sequence.name]) for sequence in doc[model.sequences]]


def read_track_sets(doc):
    """Every STC of every clip: the Art Tools call these track sets.

    A clip usually owns one set named ``<clip>_full``, but split body animation
    gives it several: ``Cover`` has ``Cover_Shield`` plus ``Cover_full``, so the
    shield keeps its own tracks while the body plays the rest.
    """
    model = doc.model
    sequences = doc[model.sequences]
    groups = doc[model.sequence_transformation_groups]
    collections = doc[model.sequence_transformation_collections]
    bones = doc[model.bones]
    ids = bone_animation_ids(doc)
    owners = animation_owners(doc)

    sets = []
    for sequence_index, sequence in enumerate(sequences):
        clip_name = text_of(doc[sequence.name])
        group = groups[sequence_index] if sequence_index < len(groups) else None
        if group is None or not getattr(group.stc_indices, 'entries', None):
            continue
        for stc_index in doc[group.stc_indices]:
            if stc_index >= len(collections):
                continue
            collection = collections[stc_index]
            name = text_of(doc[collection.name]) if collection.name.entries else ''
            tracks = []
            anim_ids = (doc[collection.anim_ids]
                        if getattr(collection.anim_ids, 'entries', None) else ())
            anim_refs = (doc[collection.anim_refs]
                         if getattr(collection.anim_refs, 'entries', None) else ())
            for position, anim_id in enumerate(anim_ids):
                value_kind = ''
                if position < len(anim_refs):
                    kind_index = anim_refs[position] >> 16
                    if kind_index < len(TRACK_SECTIONS):
                        value_kind = TRACK_SECTIONS[kind_index]
                info = ids.get(int(anim_id))
                if info is not None:
                    bone_index, field, _interpolation = info
                    bone_name = (text_of(doc[bones[bone_index].name])
                                 if bone_index < len(bones) else '')
                    tracks.append({'anim_id':int(anim_id),'bone': bone_index, 'bone_name': bone_name,
                                   'field': field, 'kind': 'bone',
                                   'value_kind': value_kind})
                    continue
                owner = owners.get(int(anim_id))
                if owner is None:
                    tracks.append({'anim_id':int(anim_id),'bone': -1, 'bone_name': '', 'kind': 'unknown',
                                   'field': value_kind or '?',
                                   'target': f'id {int(anim_id)} ({value_kind})'})
                    continue
                tracks.append({'anim_id':int(anim_id),'bone': -1, 'bone_name': '', 'kind': 'other',
                               'field': owner['field'],
                               'value_kind': value_kind,
                               'target': f"{owner['section']}#{owner['index']}"})
            sets.append({
                'index': stc_index,
                'clip': clip_name,
                'name': name,
                'concurrent': int(getattr(collection, 'concurrent', 0) or 0),
                'priority': int(getattr(collection, 'priority', 0) or 0),
                'tracks': tracks,
            })
    return sets


def track_sets_for(doc, clip_name):
    return [entry for entry in read_track_sets(doc) if entry['clip'] == clip_name]


def animation_owners(doc):
    """Map every animation id in the file to the field that owns it.

    ``bone_animation_ids`` only covers bones; materials, lights and other entries
    carry animation references too, and a track set can drive those instead (Marine's
    ``Cover_full`` does exactly that).
    """
    owners = {}
    for section in doc:
        tag = section.desc.history.name
        for index, entry in enumerate(section):
            desc = getattr(entry, 'desc', None)
            fields = getattr(desc, 'fields', None)
            if not fields:
                continue
            for name in fields:
                try:
                    value = getattr(entry, name, None)
                except (AttributeError, TypeError):
                    continue
                header = getattr(value, 'header', None)
                if header is None:
                    continue
                identifier = getattr(header, 'id', None)
                if identifier is None or identifier in owners:
                    continue
                owners[int(identifier)] = {
                    'section': tag,
                    'index': index,
                    'field': name,
                }
    return owners
