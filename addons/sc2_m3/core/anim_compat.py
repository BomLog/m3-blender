# -*- coding: utf-8 -*-
"""Animation compatibility layer.

Every M3 the game ships stores its animation slightly differently: a clip that is
missing the track the effect needs, a UV scroll authored as two keys at
``interpolation = 0``, a flipbook atlas with no ``uv_flipbook_frame`` track at
all, or no clips whatsoever.  This module is the single place that knows those
rules, so the importer, the bake and the particle preview all resolve animation
the same way instead of each keeping its own fallbacks.

Nothing here imports bpy; everything works on the structures produced by
``sc2_m3.core.animations``.
"""

from . import anim_sampling

#: Canonical frame rate of the game data (3ds Max / editor both use 30).
FPS = 30.0

#: UV units per second used when a scroll layer has no authored track.
SCROLL_RATE = 0.45

#: Atlas cells per second used when a flipbook layer has no authored track.
FLIPBOOK_RATE = 12.0

#: UV tracks are authored to glide even though their interpolation byte is 0.
UV_FORCE_LINEAR = True

#: Emission rate used when the model leaves it at zero with no track at all.
#: Many effects (warp casts, gas spawns) let the game's actor system drive the
#: rate, so the M3 alone would never spawn anything.
FALLBACK_RATE = 18.0

FLIPBOOK = 'flipbook'
SCROLL = 'scroll'
STILL = 'still'


def header_id(reference):
    """Animation id of a reference, or ``None`` when it has none."""
    if reference is None:
        return None
    header = getattr(reference, 'header', None)
    return getattr(header, 'id', None) if header is not None else None


def clip_with_track(reference, clips, preferred=None):
    """The clip that actually animates ``reference``.

    ``preferred`` (usually the clip being played) wins when it has the track;
    otherwise the first clip that does is used, which is what makes
    ``TendrilStreak5C`` scroll while ``Stand`` is playing.
    """
    anim_id = header_id(reference)
    if anim_id is None:
        return preferred
    if preferred is not None and anim_id in getattr(preferred, 'tracks', {}):
        return preferred
    for clip in clips or ():
        if anim_id in getattr(clip, 'tracks', {}):
            return clip
    return preferred


def has_track(reference, clip):
    anim_id = header_id(reference)
    if anim_id is None or clip is None:
        return False
    return anim_id in getattr(clip, 'tracks', {})


def sample(reference, clips, ms, preferred=None, force_linear=UV_FORCE_LINEAR):
    """Value of ``reference`` at ``ms``, following the compatibility rules."""
    clip = clip_with_track(reference, clips, preferred)
    return anim_sampling.reference_value(reference, clip, ms,
                                         force_linear=force_linear)


def sample_vec(reference, clips, ms, size=2, preferred=None,
               force_linear=UV_FORCE_LINEAR):
    value = sample(reference, clips, ms, preferred=preferred,
                   force_linear=force_linear)
    return anim_sampling.as_vec(value, size)


def clip_span_ms(clip):
    """Duration of a clip in milliseconds, never negative."""
    if clip is None:
        return 0.0
    return max(0.0, float(getattr(clip, 'end_ms', 0.0))
               - float(getattr(clip, 'start_ms', 0.0)))


def clip_frames(clip, fps=FPS, minimum=2):
    """Frame count covering a clip, with a floor for degenerate clips."""
    frames = int(round(clip_span_ms(clip) / 1000.0 * max(1.0, fps)))
    return max(minimum, frames + 1)


def repeat_frames(frames, step, repeat):
    """Extend a frame list so a short clip loops instead of freezing."""
    frames = list(frames)
    if repeat <= 1 or len(frames) < 2:
        return frames
    span = frames[-1] - frames[0] + max(1, step)
    extended = []
    for index in range(int(repeat)):
        extended.extend(frame + index * span for frame in frames)
    return extended


def flipbook_grid(layer):
    """``(rows, cols)`` of a layer's atlas, ``(1, 1)`` when it is not one."""
    if not layer:
        return 1, 1
    rows = max(1, int(layer.get('flipbook_rows') or 1))
    cols = max(1, int(layer.get('flipbook_cols') or 1))
    return rows, cols


def is_flipbook(layer):
    rows, cols = flipbook_grid(layer)
    return rows > 1 or cols > 1


def uv_mode(layer, clips=None, preferred=None):
    """How a layer's texture animates: ``flipbook``, ``scroll`` or ``still``."""
    if not layer:
        return STILL
    if is_flipbook(layer):
        return FLIPBOOK
    if header_id(layer.get('uv_offset_ref')) is not None:
        return SCROLL
    return STILL


def flipbook_cell(layer, clips, seconds, preferred=None):
    """Atlas cell index at ``seconds``; falls back to a constant rate."""
    rows, cols = flipbook_grid(layer)
    total = rows * cols
    reference = layer.get('uv_flipbook_ref') if layer else None
    clip = clip_with_track(reference, clips, preferred)
    tracked = has_track(reference, clip)
    if tracked:
        cell = sample(reference, clips, seconds * 1000.0, preferred=clip,
                      force_linear=UV_FORCE_LINEAR)
        try:
            index = int(anim_sampling.as_float(cell, 0.0))
        except (TypeError, ValueError):
            index = 0
    else:
        index = int(seconds * FLIPBOOK_RATE)
    return int(index) % max(1, total)


def flipbook_uv(layer, clips, seconds, preferred=None):
    """``(u, v)`` origin of the current atlas cell."""
    rows, cols = flipbook_grid(layer)
    index = flipbook_cell(layer, clips, seconds, preferred)
    return (index % cols) / float(cols), (index // cols) / float(rows)


def uv_offset(layer, clips, seconds, preferred=None):
    """``(u, v)`` scroll offset; synthesised when nothing is authored."""
    reference = layer.get('uv_offset_ref') if layer else None
    if header_id(reference) is not None:
        clip = clip_with_track(reference, clips, preferred)
        if has_track(reference, clip):
            return sample_vec(reference, clips, seconds * 1000.0, 2,
                              preferred=clip)
    # no track anywhere: the game still scrolls these streak textures. Stay in
    # [-1, 0] so the offset wraps instead of accumulating without bound.
    return (-((seconds * SCROLL_RATE) % 1.0), 0.0)


def layer_uv(layer, clips, seconds, preferred=None):
    """Resolved UV state for a layer: mode, offset and tile scale."""
    if not layer:
        return STILL, (0.0, 0.0), (1.0, 1.0)
    if is_flipbook(layer):
        rows, cols = flipbook_grid(layer)
        return FLIPBOOK, flipbook_uv(layer, clips, seconds, preferred), \
            (1.0 / cols, 1.0 / rows)
    tiling = layer.get('uv_tiling') or (1.0, 1.0)
    return SCROLL, uv_offset(layer, clips, seconds, preferred), \
        (float(tiling[0]), float(tiling[1]))


def effective_rate(record, sampled_rate, lifespan=None):
    """Emission rate to use, filling in for effects the game drives itself.

    A zero rate with no animation track is common: the rate lives in the game's
    effect data, not the model.  In that case saturate the emitter instead
    (``emit_max`` particles per ``lifespan`` seconds), which reproduces the look
    without inventing an arbitrary number.
    """
    sampled = float(sampled_rate or 0.0)
    if sampled > 0.0:
        return sampled

    life = float(lifespan if lifespan is not None
                 else (record or {}).get('lifespan') or 0.0)
    emit_max = int((record or {}).get('emit_max') or 0)
    if emit_max > 0 and life > 1e-4:
        return min(600.0, emit_max / life)
    return FALLBACK_RATE
