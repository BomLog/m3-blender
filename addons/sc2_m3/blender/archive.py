# -*- coding: utf-8 -*-
"""Keep the original .m3 bytes inside the .blend.

Export preserves fields outside the supported editing surface by keeping the
original file and patching geometry and supported edits on export. The bytes are
compressed and base64-encoded into a custom property on the armature, so saving
and reloading the .blend keeps the model exportable.
"""

import base64
import hashlib
import zlib

SOURCE_PROP = 'sc2_m3_source'
PATH_PROP = 'sc2_m3_path'
SHA1_PROP = 'sc2_m3_sha1'
VERSION_PROP = 'sc2_m3_version'


def sha1_of(data):
    return hashlib.sha1(data).hexdigest()


def store(obj, data, filepath):
    """Attach the original model bytes to ``obj``."""
    packed = base64.b64encode(zlib.compress(data, 9)).decode('ascii')
    obj[SOURCE_PROP] = packed
    obj[PATH_PROP] = str(filepath)
    obj[SHA1_PROP] = sha1_of(data)
    obj[VERSION_PROP] = len(data)


def has_source(obj):
    return bool(obj.get(SOURCE_PROP))


def load(obj):
    """Return the original model bytes, or ``None`` when the object has none."""
    packed = obj.get(SOURCE_PROP)
    if not packed:
        return None
    return zlib.decompress(base64.b64decode(packed))


def info(obj):
    """Human readable summary of what is archived on ``obj``."""
    if not has_source(obj):
        return None
    return {
        'path': obj.get(PATH_PROP, ''),
        'sha1': obj.get(SHA1_PROP, ''),
        'size': obj.get(VERSION_PROP, 0),
    }


def clear(obj):
    for prop in (SOURCE_PROP, PATH_PROP, SHA1_PROP, VERSION_PROP):
        if prop in obj:
            del obj[prop]
