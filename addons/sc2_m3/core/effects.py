# -*- coding: utf-8 -*-
"""Read the effects of an M3 model: particle systems, ribbons, projections, forces.

M3 stores no names for these: a ``PAR_`` record starts with its bone index.  The
import names them ``Particle00``, ``Ribbon00`` … in file order.

Everything here is plain data; ``blender/effects.py`` turns it into visible
placeholders.
"""


def _float(value, default=0.0):
    """Read a plain float field or the default of an animation reference."""
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    inner = getattr(value, 'default', None)
    try:
        return float(inner)
    except (TypeError, ValueError):
        return default


#: ``MAT_.blend_mode`` order as used by the Art Tools
BLEND_MODES = ('OPAQUE', 'ALPHAB', 'ADD', 'ALPHAA', 'MOD', 'MOD2', 'UNK6', 'UNK7')

#: which material layer holds the effect's colour, most likely first
TEXTURE_SLOTS = ('diff', 'emis1', 'emis2', 'decal', 'color', 'terrain', 'creep')


def blend_mode_name(value):
    if 0 <= value < len(BLEND_MODES):
        return BLEND_MODES[value]
    return 'OPAQUE'


_ATLAS_PATTERN = __import__('re').compile(r'(\d+)\s*[xX]\s*(\d+)')


def atlas_grid(texture_path):
    """``LightningBlue4x2.dds`` really is a 4x2 atlas of eight bolts."""
    if not texture_path:
        return 0, 0
    name = texture_path.replace('\\', '/').split('/')[-1]
    name = name.rsplit('.', 1)[0]
    matches = _ATLAS_PATTERN.search(name)
    if not matches:
        return 0, 0
    columns = int(matches.group(1))
    rows = int(matches.group(2))
    if 1 <= columns <= 16 and 1 <= rows <= 16 and (columns > 1 or rows > 1):
        return rows, columns
    return 0, 0


def effect_material_info(doc):
    """Material index -> what an effect needs: layers, blend mode, shader flags."""
    from .materials import read_materials

    info = {}
    for record in read_materials(doc):
        layers = []
        for slot in TEXTURE_SLOTS:
            layer = record['layers'].get(slot)
            if not layer or not layer.get('path'):
                continue
            flipbook_rows = layer.get('flipbook_rows', 0)
            flipbook_cols = layer.get('flipbook_cols', 0)
            if not flipbook_rows and not flipbook_cols:
                # the game picks a cell from these atlases through UV animation;
                # the grid is not stored in the layer for these models
                flipbook_rows, flipbook_cols = atlas_grid(layer['path'])

            layers.append({
                'slot': slot,
                'texture': layer['path'],
                'atlas_rows': flipbook_rows,
                'atlas_cols': flipbook_cols,
                'uv_offset': layer.get('uv_offset', (0.0, 0.0)),
                'uv_tiling': layer.get('uv_tiling', (1.0, 1.0)),
                'uv_offset_ref': layer.get('uv_offset_ref'),
                'uv_flipbook_ref': layer.get('uv_flipbook_ref'),
                'flipbook_rows': flipbook_rows,
                'flipbook_cols': flipbook_cols,
                'flipbook_frame': layer.get('flipbook_frame', 0),
                'add': bool(layer.get('add')),
                'multiply': bool(layer.get('multiply')),
                'invert': bool(layer.get('invert')),
            })

        info[record['index']] = {
            'index': record['index'],
            'name': record['name'],
            'texture': layers[0]['texture'] if layers else '',
            'layers': layers,
            'blend': blend_mode_name(record['blend_mode']),
            'unshaded': bool(record['unshaded']),
            'two_sided': bool(record['two_sided']),
            'vertex_color': bool(record['vertex_color']),
        }
    return info


def _color(reference):
    if reference is None:
        return (1.0, 1.0, 1.0, 1.0)
    value = getattr(reference, 'default', None)
    if value is None:
        return (1.0, 1.0, 1.0, 1.0)
    return (value.r / 255.0, value.g / 255.0, value.b / 255.0, value.a / 255.0)


def _vec3(reference):
    if reference is None:
        return (0.0, 0.0, 0.0)
    value = getattr(reference, 'default', None)
    if value is None:
        return (0.0, 0.0, 0.0)
    return (value.x, value.y, value.z)


def read_particles(doc):
    """Particle emitters in file order."""
    model = doc.model
    records = []

    for index, system in enumerate(doc[model.particle_systems]):
        records.append({
            'index': index,
            'name': f'Particle{index:02d}',
            'bone': int(getattr(system, 'bone', -1)),
            'material': int(getattr(system, 'material_reference_index', -1)),
            'emit_rate': _float(getattr(system, 'emit_rate', None), None),
            'emit_speed': _float(getattr(system, 'emit_speed', None), 1.0),
            'emit_speed_random': _float(getattr(system, 'emit_speed_random', None)),
            'emit_angle_x': _float(getattr(system, 'emit_angle_x', None), 0.0),
            'emit_angle_y': _float(getattr(system, 'emit_angle_y', None), 0.0),
            'emit_spread_x': _float(getattr(system, 'emit_spread_x', None), 0.0),
            'emit_spread_y': _float(getattr(system, 'emit_spread_y', None), 0.0),
            'lifespan': _float(getattr(system, 'lifespan', None), 1.0),
            'lifespan_random': _float(getattr(system, 'lifespan_random', None)),
            'size': _vec3(getattr(system, 'size', None)),
            'color_init': _color(getattr(system, 'color_init', None)),
            'color_mid': _color(getattr(system, 'color_mid', None)),
            'color_end': _color(getattr(system, 'color_end', None)),
            'size_anim_mid': _float(getattr(system, 'size_anim_mid', None), 0.5),
            'color_anim_mid': _float(getattr(system, 'color_anim_mid', None), 0.5),
            'alpha_anim_mid': _float(getattr(system, 'alpha_anim_mid', None), 0.5),
            'size_hold': _float(getattr(system, 'size_hold', None), 0.0),
            'color_hold': _float(getattr(system, 'color_hold', None), 0.0),
            'alpha_hold': _float(getattr(system, 'alpha_hold', None), 0.0),
            'particle_type': int(getattr(system, 'particle_type', 0)),
            'emit_type': int(getattr(system, 'emit_type', 0)),
            'emit_shape': int(getattr(system, 'emit_shape', 0)),
            'emit_shape_size': _vec3(getattr(system, 'emit_shape_size', None)),
            'emit_shape_size_cutout': _vec3(getattr(system, 'emit_shape_size_cutout',
                                                  None)),
            'emit_shape_radius': _float(getattr(system, 'emit_shape_radius', None)),
            'emit_shape_radius_cutout': _float(
                getattr(system, 'emit_shape_radius_cutout', None)),
            'instance_tail': _float(getattr(system, 'instance_tail', None), 1.0),
            'mass': _float(getattr(system, 'mass', None), 0.001),
            'mass2': _float(getattr(system, 'mass2', None), 1.0),
            'gravity': _float(getattr(system, 'gravity', None)),
            'drag': _float(getattr(system, 'drag', None)),
            'world_space': bool(getattr(system, 'world_space', 0)),
            'distance_limit': _float(getattr(system, 'distance_limit', None)),
            'flags': int(getattr(system, 'flags', 0)),
            'refs': {
                name: getattr(system, name, None)
                for name in ('emit_rate', 'emit_speed', 'emit_speed_random',
                             'emit_angle_x', 'emit_angle_y', 'emit_spread_x',
                             'emit_spread_y', 'lifespan', 'lifespan_random',
                             'size', 'color_init', 'color_mid', 'color_end',
                             'mass', 'drag', 'gravity', 'emit_shape_size',
                             'emit_shape_size_cutout', 'emit_shape_radius',
                             'emit_shape_radius_cutout')
                if hasattr(system, name)
            },
        })
        record=records[-1]
        # Keep static toggles and animated overlay references together. Newer
        # PAR_ versions packed the four legacy toggles into additional_flags.
        for name in system.desc.fields:
            value=getattr(system,name)
            if hasattr(value,'default'):
                record['refs'][name]=value
                default=value.default
                record.setdefault(name,_color(value) if hasattr(default,'r') else
                    tuple(getattr(default,axis) for axis in 'xyzw' if hasattr(default,axis)) if hasattr(default,'x') else default)
            elif isinstance(value,(int,float)):record.setdefault(name,value)
        for name in ('world_space','mass_randomize','emit_speed_randomize','lifespan_randomize'):
            if hasattr(system,'additional_flags'):record[name]=bool(system.bit_get('additional_flags',name))
        if hasattr(system,'emit_shape_spline') and system.emit_shape_spline.entries:
            record['emit_shape_spline']=[(p.location.default.x,p.location.default.y,p.location.default.z)
                                         for p in doc[system.emit_shape_spline]]
        else:
            record['emit_shape_spline']=[]
        if hasattr(system,'model_paths') and system.model_paths.entries:
            record['model_paths']=[doc[item.path].content_to_string()
                                   for item in doc[system.model_paths] if item.path.entries]
        else:
            record['model_paths']=[]
    return records


def read_particle_instances(doc):
    records=read_particles(doc);result=list(records);copies=doc[doc.model.particle_copies]
    for record,source in zip(records,doc[doc.model.particle_systems]):
        for index in doc[source.copy_indices]:
            if not 0<=index<len(copies):raise ValueError('粒子副本索引越界')
            copy=copies[index];item=dict(record)
            item.update(source_index=record['index'],index=len(result),bone=copy.bone,
                name='ParticleCopy%02d'%index,refs=dict(record['refs']))
            for field in ('emit_rate','emit_count'):
                reference=getattr(copy,field);item[field]=reference.default;item['refs'][field]=reference
            result.append(item)
    return result


def read_ribbons(doc):
    """Ribbon emitters in file order."""
    model = doc.model
    records = []

    for index, ribbon in enumerate(doc[model.ribbons]):
        records.append({
            'index': index,
            'name': f'Ribbon{index:02d}',
            'bone': int(getattr(ribbon, 'bone', -1)),
            'material': int(getattr(ribbon, 'material_reference_index', -1)),
            'speed': _float(getattr(ribbon, 'speed', None), 1.0),
            'lifespan': _float(getattr(ribbon, 'lifespan', None), 1.0),
            'scale': _vec3(getattr(ribbon, 'scale', None)),
            'divisions': _float(getattr(ribbon, 'divisions', None), 1.0),
            'color_base': _color(getattr(ribbon, 'color_base', None)),
            'color_end': _color(getattr(ribbon, 'color_end', None)),
            'gravity': _float(getattr(ribbon, 'gravity', None)),
            'flags': int(getattr(ribbon, 'flags', 0)),
        })
    return records


def read_projections(doc):
    model = doc.model
    records = []
    for index, projection in enumerate(doc[model.projections]):
        x_left = _float(getattr(projection, 'box_offset_x_left', None), 0.0)
        x_right = _float(getattr(projection, 'box_offset_x_right', None), 0.0)
        y_front = _float(getattr(projection, 'box_offset_y_front', None), 0.0)
        y_back = _float(getattr(projection, 'box_offset_y_back', None), 0.0)
        far = _float(getattr(projection, 'far', None), 0.0)
        records.append({
            'index': index,
            'name': f'Projection{index:02d}',
            'bone': int(getattr(projection, 'bone', -1)),
            'material': int(getattr(projection, 'material_reference_index', -1)),
            'projection_type': int(getattr(projection, 'projection_type', 0)),
            'layer': int(getattr(projection, 'layer', 0)),
            'near': _float(getattr(projection, 'near', None), 0.1),
            'far': far,
            'attenuation_distance': _float(getattr(projection, 'attenuation_distance', None), 0.0),
            'length': abs(y_back - y_front) or far,
            'width': abs(x_right - x_left) or far,
            'flags': int(getattr(projection, 'flags', 0)),
        })
    return records


def read_forces(doc):
    model = doc.model
    records = []
    section = getattr(model, 'forces', None)
    if section is None or not getattr(section, 'entries', 0):
        return records

    for index, force in enumerate(doc[section]):
        records.append({
            'index': index,
            'name': f'Force{index:02d}',
            'bone': int(getattr(force, 'bone', -1)),
            'flags': int(getattr(force, 'flags', 0)),
        })
    return records
