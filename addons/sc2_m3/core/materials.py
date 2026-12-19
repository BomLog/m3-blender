# -*- coding: utf-8 -*-
"""Read the material graph of an M3 document.

Kept free of ``bpy`` so it can be inspected and tested with a plain interpreter;
``blender/materials.py`` turns these records into Blender materials.

A material is a ``MAT_`` record referenced by ``MATM`` (type + index).  Each
``MAT_`` points at up to 18 ``LAYR`` records, one per texture slot.  A layer is
either a bitmap (``color_bitmap`` path) or a constant colour (``flags.color``).
"""

from .schema import M3StructureData  # noqa: F401  (type reference for readers)

FLAG_DRAW_GEOMETRY = 0x80000000

MATERIAL_TYPE_TO_MODEL_REFERENCE = {
    1: 'materials_standard',
    2: 'materials_displacement',
    3: 'materials_composite',
    4: 'materials_terrain',
    5: 'materials_volume',
    7: 'materials_creep',
    8: 'materials_volumenoise',
    9: 'materials_splatterrainbake',
    10: 'materials_reflection',
    11: 'materials_lensflare',
    12: 'materials_buffer',
}

MATERIAL_TYPE_TO_LAYERS = {
    1: ['diff', 'decal', 'spec', 'gloss', 'emis1', 'emis2', 'envi', 'envi_mask',
        'alpha1', 'alpha2', 'norm', 'height', 'light', 'ao'],
    2: ['norm', 'strength'],
    3: [],
    4: ['terrain'],
    5: ['color', 'unknown1', 'unknown2'],
    7: ['creep'],
    8: ['color', 'noise1', 'noise2'],
    9: ['diff', 'spec', 'norm'],
    10: ['norm', 'strength', 'blur'],
    11: ['color', 'unknown'],
    12: [],
}

# layers that hold colour data and therefore need an sRGB image
COLOR_LAYERS = {'diff', 'decal', 'emis1', 'emis2', 'color', 'terrain', 'creep'}

# bit names in LAYR.flags
LAYER_FLAG_COLOR = 'color'
LAYER_FLAG_INVERT = 'color_invert'
LAYER_FLAG_ADD = 'color_add'
LAYER_FLAG_MULTIPLY = 'color_mult'


def unpack_color(col):
    """COL holds 8-bit channels (stored as b, g, r, a) -> 0..1 RGBA."""
    return (col.r / 255.0, col.g / 255.0, col.b / 255.0, col.a / 255.0)


def text_of(section):
    if section is None:
        return ''
    return ''.join(chr(c) for c in section if c != 0)


def _bit_get(instance, field_name, bit_name):
    try:
        return instance.bit_get(field_name, bit_name)
    except (KeyError, AttributeError):
        return False


def _read_layer(doc, layer_reference):
    """Turn one LAYR reference into a plain record, or ``None`` when empty."""
    if not getattr(layer_reference, 'entries', 0):
        return None
    section = doc[layer_reference]
    if not len(section):
        return None
    layer = section[0]

    path = ''
    if getattr(layer, 'color_bitmap', None) is not None and layer.color_bitmap.entries:
        path = text_of(doc[layer.color_bitmap]).strip()

    is_constant = _bit_get(layer, 'flags', LAYER_FLAG_COLOR)
    color = (1.0, 1.0, 1.0, 1.0)
    if is_constant:
        try:
            color = unpack_color(layer.color_value.default)
        except AttributeError:
            color = (1.0, 1.0, 1.0, 1.0)

    record = {
        'path': path,
        'constant': bool(is_constant),
        'color': color,
        'invert': _bit_get(layer, 'flags', LAYER_FLAG_INVERT),
        'add': _bit_get(layer, 'flags', LAYER_FLAG_ADD),
        'multiply': _bit_get(layer, 'flags', LAYER_FLAG_MULTIPLY),
        'uv_source': getattr(layer, 'uv_source', 0),
        'channels': int(getattr(layer, 'color_channels', 3)),
        'version': layer.desc.version,
        'reference_index': layer_reference.index,
        'flags': getattr(layer, 'flags', 0),
        'rgb_multiply': float(getattr(getattr(layer, 'color_multiply', None), 'default', 1.0)),
        'rgb_add': float(getattr(getattr(layer, 'color_add', None), 'default', 0.0)),
    }
    record.update(_read_uv(layer))
    for field in ('fresnel_type','fresnel_exponent','fresnel_min','fresnel_max_offset',
                  'fresnel_yaw','fresnel_pitch','noise_type','noise_amplitude','noise_frequency',
                  'video_channel','video_frame_rate','video_frame_start','video_frame_end',
                  'video_mode','video_sync_timing'):
        if hasattr(layer, field):
            record[field] = getattr(layer, field)
        elif field.startswith('fresnel_'):
            record[field] = 0
    for field in ('video_play', 'video_restart'):
        ref = getattr(layer, field, None)
        if ref is not None:
            record[field] = int(getattr(ref, 'default', 0))
    for field in ('fresnel_translation','fresnel_invert_mask','uv_triplanar_offset','uv_triplanar_scale'):
        value=getattr(layer,field,None);value=getattr(value,'default',value)
        if value is not None:record[field]=tuple(getattr(value,a) for a in 'xyz')
    brightness=getattr(layer,'color_brightness',None)
    record['alpha']=brightness.default if brightness and (brightness.header.flags&2 or brightness.default!=brightness.null) else 1.
    return record


def _read_uv(layer):
    """UV transform of a layer: offset, tiling and flipbook grid."""
    def pair(field_name):
        value = getattr(layer, field_name, None)
        value = getattr(value,'default',value)
        if value is None:
            return (0.0, 0.0)
        return (float(getattr(value, 'x', 0.0)), float(getattr(value, 'y', 0.0)))

    offset = pair('uv_offset')
    tiling = pair('uv_tiling')
    if tiling == (0.0, 0.0):
        tiling = (1.0, 1.0)

    return {
        'uv_angle': tuple(getattr(layer.uv_angle.default,a) for a in 'xyz'),
        'uv_offset': offset,
        'uv_tiling': tiling,
        'uv_offset_ref': getattr(layer, 'uv_offset', None),
        'uv_flipbook_ref': getattr(layer, 'uv_flipbook_frame', None),
        'flipbook_rows': int(getattr(layer, 'uv_flipbook_rows', 0) or 0),
        'flipbook_cols': int(getattr(layer, 'uv_flipbook_cols', 0) or 0),
        'flipbook_frame': int(getattr(getattr(layer, 'uv_flipbook_frame', None),
                                      'default', 0) or 0),
    }


def read_materials(doc):
    """All material references of a model, in ``MATM`` order."""
    model = doc.model
    references = doc[model.material_references]
    materials = []

    for index, reference in enumerate(references):
        material_type = getattr(reference, 'type', 1)
        model_field = MATERIAL_TYPE_TO_MODEL_REFERENCE.get(material_type)
        record = {
            'index': index,
            'type': material_type,
            'name': '',
            'blend_mode': 0,
            'flags': 0,
            'priority': 0,
            'two_sided': False,
            'unshaded': False,
            'alpha_test_threshold': 0,
            'specularity': 0.0,
            'hdr_emis': 1.0,
            'vertex_color': False,
            'layers': {},
            'supported': False,
        }

        if model_field is None or not hasattr(model, model_field):
            materials.append(record)
            continue

        section = doc[getattr(model, model_field)]
        if reference.material_index >= len(section):
            materials.append(record)
            continue
        material = section[reference.material_index]

        record['name'] = text_of(doc[material.name]) if material.name.entries else ''
        record['supported'] = True
        if material_type == 1:
            record['additional_flags'] = int(getattr(material, 'additional_flags', 0) or 0)
            record['depth_blend_falloff'] = float(getattr(material, 'depth_blend_falloff', 0.0) or 0.0)
            record['spec_mode'] = int(getattr(material, 'spec_mode', 0) or 0)
            record['rtt_channels_used'] = int(getattr(material, 'rtt_channels_used', 0) or 0)
            parallax = getattr(material, 'parallax_height', None)
            record['parallax_height'] = float(getattr(parallax, 'default', 0.0)) if parallax is not None else 0.0
        elif material_type == 2:
            strength = getattr(material, 'strength_factor', None)
            record['strength_factor'] = float(getattr(strength, 'default', 1.0)) if strength is not None else 1.0
        elif material_type == 3:
            sections = []
            if getattr(material, 'sections', None) is not None and material.sections.entries:
                for sec in doc[material.sections]:
                    alpha_ref = getattr(sec, 'alpha_factor', None)
                    sections.append({
                        'material_reference_index': int(getattr(sec, 'material_reference_index', 0)),
                        'alpha_factor': float(getattr(alpha_ref, 'default', 1.0)) if alpha_ref is not None else 1.0,
                    })
            record['sections'] = sections
        elif material_type == 5:
            record['volume_blend_mode'] = int(getattr(material, 'unknown00', 0) or 0)
            record['volume_falloff_type'] = int(getattr(material, 'unknown01', 0) or 0)
            density = getattr(material, 'density', None)
            record['density'] = float(getattr(density, 'default', 1.0)) if density is not None else 1.0
            record['volume_alpha_threshold'] = int(getattr(material, 'unknown02', 0) or 0)
            record['volume_flags'] = int(getattr(material, 'unknown03', 0x20) or 0)
        elif material_type == 7:
            record['creep_required_low'] = bool(getattr(material, 'unknownda1b4eb3', 0))
        elif material_type == 8:
            record['volume_falloff_type'] = int(getattr(material, 'unknown50762f82', 0) or 0)
            record['draw_before_transparency'] = bool(int(getattr(material, 'flags', 0) or 0) & 0x1)
            for attr, default in (('density', 1.0), ('near_plane', 0.0), ('falloff', 1.0)):
                ref = getattr(material, attr, None)
                record[attr] = float(getattr(ref, 'default', default)) if ref is not None else default
            for attr, default in (('scroll_rate', (0.0, 0.0, 0.0)), ('translation', (0.0, 0.0, 0.0)),
                                  ('scale', (1.0, 1.0, 1.0)), ('rotation', (0.0, 0.0, 0.0))):
                ref = getattr(material, attr, None)
                val = getattr(ref, 'default', None) if ref is not None else None
                record[attr] = tuple(float(getattr(val, a)) for a in 'xyz') if val is not None else default
            record['volume_alpha_threshold'] = int(getattr(material, 'alpha_threshhold', 0) or 0)
            record['volume_flags'] = int(getattr(material, 'unknown1d13acfe', 0x20) or 0)
            noise_freq, noise_amp = 0.5, 0.8
            for slot_name in ('layer_noise1', 'layer_noise2'):
                ref = getattr(material, slot_name, None)
                if ref is not None and ref.entries:
                    lsec = doc[ref]
                    if len(lsec):
                        noise_freq = float(getattr(lsec[0], 'noise_frequency', noise_freq))
                        noise_amp = float(getattr(lsec[0], 'noise_amplitude', noise_amp))
                        break
            record['noise_frequency'] = noise_freq
            record['noise_amplitude'] = noise_amp
        record['blend_mode'] = getattr(material, 'blend_mode', 0)
        record['flags'] = int(getattr(material, 'flags', 0) or 0)
        record['priority'] = int(getattr(material, 'priority', 0) or 0)
        record['specularity'] = getattr(material, 'specularity', 0.0)
        record['hdr_spec'] = getattr(material, 'hdr_spec', 1.0)
        record['material_class'] = getattr(material, 'material_class', 0)
        record['emis1_op'] = getattr(material, 'blend_mode_emis1', 2)
        record['emis2_op'] = getattr(material, 'blend_mode_emis2', 2)
        record['envi_op'] = getattr(material,'blend_mode_layer',2)
        for field in ('hdr_envi_const','hdr_envi_diff','hdr_envi_spec'):
            record[field]=getattr(material,field,1. if field=='hdr_envi_const' else 0.)
        record['alpha_test_threshold'] = getattr(material, 'alpha_test_threshold', 0)
        if material_type in (5, 8):
            record['alpha_test_threshold'] = record['volume_alpha_threshold']
        record['hdr_emis'] = getattr(material, 'hdr_emis', 1.0)
        record['two_sided'] = _bit_get(material, 'flags', 'two_sided')
        record['unshaded'] = _bit_get(material, 'flags', 'unshaded')
        record['vertex_color'] = _bit_get(material, 'flags', 'vertex_color')
        record['vertex_alpha'] = _bit_get(material,'flags','vertex_alpha') or _bit_get(material,'additional_flags','vertex_alpha')

        for slot in MATERIAL_TYPE_TO_LAYERS.get(material_type, []):
            field_name = 'creepLayer' if material_type==7 and slot=='creep' else 'layer_' + slot
            if not hasattr(material, field_name):
                continue
            layer = _read_layer(doc, getattr(material, field_name))
            if layer is None:
                continue
            if not layer['path'] and not layer['constant']:
                continue
            record['layers'][slot] = layer
            if material_type==7:record['creep_mask_channel']=layer['channels']
            if material_type==4:record['terrain_mask_channel']=layer['channels']

        materials.append(record)

    return materials


def texture_name(relative_path):
    """Filename part of an M3 texture path (which always uses forward slashes)."""
    return relative_path.replace('\\', '/').rsplit('/', 1)[-1]


def resolve_texture(relative_path, model_dir, search_roots=()):
    """Find a texture on disk.

    M3 stores paths like ``Assets/Textures/Foo_Diffuse.dds``.  Search order:
    next to the model, the model directory prefixed with the full path and up to
    three parent directories, then every configured search root.
    """
    from pathlib import Path

    if not relative_path:
        return None

    relative = relative_path.replace('\\', '/').lstrip('/')
    local_name = texture_name(relative)
    model_dir = Path(model_dir)

    candidates = [model_dir / local_name]
    directory = model_dir
    for _ in range(4):
        candidates.append(directory / relative)
        if directory.parent == directory:
            break
        directory = directory.parent

    for root in search_roots:
        candidates.append(Path(root) / relative)

    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None
