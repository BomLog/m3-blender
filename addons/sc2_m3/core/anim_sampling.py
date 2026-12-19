# -*- coding: utf-8 -*-
"""Sample M3 animation references at a time inside a clip.

Particle properties (emit rate, lifespan, size, colours, UV offsets …) are stored
as animation references: a header carrying an animation id plus the static default
used when the clip has no track for that id.  This is the piece that lets the
particle emitters follow the animation like the game does.
"""


def _header_id(reference):
    header = getattr(reference, 'header', None)
    if header is None:
        return None
    return getattr(header, 'id', None)


def reference_value(reference, clip, ms, force_linear=False):
    """Value of ``reference`` at ``ms`` inside ``clip`` (default when untracked)."""
    if reference is None:
        return None

    default = getattr(reference, 'default', None)
    anim_id = _header_id(reference)
    if clip is None or anim_id is None:
        return default

    track = clip.tracks.get(anim_id)
    if track is None:
        return default
    return track.sample(ms, default if default is not None else 0.0,
                        force_linear=force_linear)


def as_float(value, default=0.0):
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    inner = getattr(value, 'default', value)
    if isinstance(inner, (int, float)):
        return float(inner)
    try:
        return float(inner)
    except (TypeError, ValueError):
        return default


def as_vec(value, size=3, default=0.0):
    """Tuple of ``size`` floats from a VEC/COL struct or a plain tuple."""
    if value is None:
        return (default,) * size
    if isinstance(value, (tuple, list)):
        values = list(value)
        return tuple(float(item) for item in values[:size]) + (default,) * max(0, size - len(values))
    names = ('x', 'y', 'z', 'w') if size <= 4 else ()
    if all(hasattr(value, name) for name in names[:size]):
        return tuple(float(getattr(value, name)) for name in names[:size])

    # COLV0 / VEC4 styles
    for order in (('r', 'g', 'b', 'a'), ('x', 'y', 'z', 'w')):
        if all(hasattr(value, name) for name in order[:size]):
            return tuple(float(getattr(value, name)) for name in order[:size])
    return (default,) * size


def as_rgba(value, default=(1.0, 1.0, 1.0, 1.0)):
    """Colour in 0..1 from a COLV0 (bytes) or a float tuple."""
    if value is None:
        return default
    if isinstance(value, (tuple, list)):
        values = [float(item) for item in value][:4]
        if any(item > 1.0 for item in values):
            values = [item / 255.0 for item in values]
        while len(values) < 4:
            values.append(1.0)
        return tuple(values)

    channels = [float(getattr(value, name, 0.0)) for name in ('r', 'g', 'b', 'a')]
    if any(channel > 1.0 for channel in channels):
        channels = [channel / 255.0 for channel in channels]
    return tuple(channels)
