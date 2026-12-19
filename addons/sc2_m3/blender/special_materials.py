"""Special SC2 material authoring: Creep, Displacement, Terrain, SplatTerrainBake, Volume, Volume Noise and Composite."""
import json
from pathlib import Path
import bpy
from ..core import animation_edit as edit, materials as core_materials, model_builder
from . import materials

TYPE = 'sc2_m3_material_type'
MASK = 'sc2_m3_creep_mask'
LOW = 'sc2_m3_creep_required_low'
CHANNEL = 'sc2_m3_creep_channel'
SOURCE = 'sc2_m3_creep_source'
SPEC = 'sc2_m3_special_spec'
SPECIAL_SOURCE = 'sc2_m3_special_source'

PREVIEW_TRANSPARENT = 'SC2 Creep (invisible without game creep)'
PREVIEW_NOTE = 'Creep surfaces render only when touching game creep; Blender cannot simulate map creep.'
PREVIEW_NOTE_PROP = 'sc2_m3_creep_preview_note'
# Shared M3 LAYR channel enumeration: 0 RGB, 1 RGBA, 2 A, 3 R, 4 G, 5 B.
CHANNELS = (2, 3, 4, 5)

SPECIAL_TYPES = {
    'displacement': 2,
    'composite': 3,
    'terrain': 4,
    'volume': 5,
    'creep': 7,
    'volumenoise': 8,
    'splatterrainbake': 9,
}
TYPE_TO_KIND = {value: key for key, value in SPECIAL_TYPES.items()}
COMPOSITE_ALLOWED_TYPES = {1, 2, 4, 7}  # Standard, Displacement, Terrain, Creep

KIND_LABELS = {
    'creep': 'SC2 Creep（菌毯）',
    'displacement': 'SC2 Displacement（置换/扭曲）',
    'terrain': 'SC2 Terrain（地形融合）',
    'splatterrainbake': 'SC2 SplatTerrainBake（喷溅地形烘焙）',
    'volume': 'SC2 Volume（体积雾）',
    'volumenoise': 'SC2 Volume Noise（体积噪波）',
    'composite': 'SC2 Composite（合成材质）',
}

SECTION_SPECS = {
    'displacement': ('materials_displacement', 4, 23),
    'composite': ('materials_composite', 2, 23),
    'terrain': ('materials_terrain', 1, 23),
    'volume': ('materials_volume', 0, 23),
    'creep': ('materials_creep', 1, 23),
    'volumenoise': ('materials_volumenoise', 0, 25),
    'splatterrainbake': ('materials_splatterrainbake', 0, 26),
}

VOLUME_BLEND_MODES = ((0, 'Blend（透明混合）'), (1, 'Add（相加）'), (2, 'Mod（相乘变暗）'))
VOLUME_FALLOFF_TYPES = ((0, 'Linear（线性）'), (1, 'Exponential（指数）'))


def kind_of(material):
    if material is None:
        return None
    value = str(material.get(TYPE, '') or '')
    return value if value in SPECIAL_TYPES else None


def is_special(material):
    return kind_of(material) is not None


def default_spec(kind):
    if kind == 'displacement':
        return {
            'priority': 0,
            'strength_factor': 1.0,
            'flags': 0,
            'norm_path': '',
            'strength_path': '',
            'strength_channel': 2,
        }
    if kind == 'terrain':
        return {
            'mask_path': '',
            'mask_constant': False,
            'mask_color': [1.0, 1.0, 1.0, 1.0],
            'mask_channel': 2,
        }
    if kind == 'splatterrainbake':
        return {
            'diff_path': '',
            'norm_path': '',
            'spec_path': '',
        }
    if kind == 'volume':
        return {
            'blend_mode': 0,
            'falloff_type': 0,
            'density': 1.0,
            'alpha_threshold': 0,
            'cast_shadows': True,
            'color_constant': True,
            'color': [0.6, 0.75, 0.9, 1.0],
            'color_path': '',
        }
    if kind == 'volumenoise':
        return {
            'density': 1.0,
            'near_plane': 0.0,
            'falloff': 1.0,
            'alpha_threshold': 0,
            'draw_before_transparency': False,
            'cast_shadows': True,
            'color_constant': True,
            'color': [0.7, 0.8, 0.95, 1.0],
            'color_path': '',
            'noise_frequency': 0.5,
            'noise_amplitude': 0.8,
            'translation': [0.0, 0.0, 0.0],
            'rotation': [0.0, 0.0, 0.0],
            'scale': [1.0, 1.0, 1.0],
            'scroll_rate': [0.0, 0.0, 0.0],
        }
    if kind == 'composite':
        return {
            'priority': 0,
            'sections': [],
        }
    raise ValueError('不支持的特殊材质类型：' + str(kind))


def get_spec(material):
    kind = kind_of(material)
    if kind is None or kind == 'creep':
        return {}
    base = default_spec(kind)
    raw = material.get(SPEC)
    if raw:
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                base.update(loaded)
        except (ValueError, TypeError):
            pass
    return base


def _sync_layer_props(material, kind, spec):
    """Mirror special-material texture paths into sc2_m3_layer_* for DDS/preview pipelines."""
    if kind == 'displacement':
        material['sc2_m3_layer_norm'] = {'path': spec.get('norm_path', ''), 'colorspace': 'Non-Color'}
        material['sc2_m3_layer_strength'] = {'path': spec.get('strength_path', ''), 'colorspace': 'Non-Color'}
    elif kind == 'terrain':
        material['sc2_m3_layer_terrain'] = {
            'path': '' if spec.get('mask_constant') else spec.get('mask_path', ''),
            'constant': bool(spec.get('mask_constant', False)),
            'colorspace': 'Non-Color',
        }
    elif kind == 'splatterrainbake':
        material['sc2_m3_layer_diff'] = {'path': spec.get('diff_path', ''), 'colorspace': 'sRGB'}
        material['sc2_m3_layer_norm'] = {'path': spec.get('norm_path', ''), 'colorspace': 'Non-Color'}
        material['sc2_m3_layer_spec'] = {'path': spec.get('spec_path', ''), 'colorspace': 'Non-Color'}
    elif kind in ('volume', 'volumenoise'):
        material['sc2_m3_layer_color'] = {
            'path': '' if spec.get('color_constant', True) else spec.get('color_path', ''),
            'constant': bool(spec.get('color_constant', True)),
            'colorspace': 'sRGB',
        }


def set_spec(material, spec):
    kind = kind_of(material)
    if kind is None or kind == 'creep':
        raise ValueError('该材质不是可配置的特殊材质')
    merged = default_spec(kind)
    merged.update(spec)
    _validate_spec(kind, merged)
    material[SPEC] = json.dumps(merged, ensure_ascii=False)
    _sync_layer_props(material, kind, merged)
    _rebuild_preview(material, kind, merged)
    return merged


def _validate_path(path, label):
    text = str(path or '').strip()
    if not text:
        return ''
    if text.startswith('Assets/') or text.startswith('Assets\\'):
        return text
    if Path(bpy.path.abspath(text)).is_file():
        return text
    raise ValueError(f'找不到{label}文件：{text}')


def _validate_spec(kind, spec):
    if kind == 'displacement':
        ch = int(spec.get('strength_channel', 2))
        if ch not in CHANNELS:
            raise ValueError('置换强度遮罩通道只能为 M3 Alpha=2、R=3、G=4、B=5')
    elif kind == 'terrain':
        ch = int(spec.get('mask_channel', 2))
        if ch not in CHANNELS:
            raise ValueError('地形遮罩通道只能为 M3 Alpha=2、R=3、G=4、B=5')
    elif kind in ('volume', 'volumenoise'):
        if not 0 <= int(spec.get('alpha_threshold', 0)) <= 255:
            raise ValueError('Alpha Threshold 必须在 0–255 之间')
    elif kind == 'composite':
        for item in spec.get('sections', ()):
            mat_name = str(item.get('material', '') or '')
            if not mat_name:
                continue
            sub = bpy.data.materials.get(mat_name)
            if sub is not None:
                sub_kind = kind_of(sub)
                sub_type = SPECIAL_TYPES.get(sub_kind, 1) if sub_kind else 1
                if sub_type not in COMPOSITE_ALLOWED_TYPES:
                    raise ValueError(f'SC2 Composite 仅支持 Standard / Displacement / Terrain / Creep 子材质，不支持：{sub.name}')


def _transparent(material):
    nodes = material.node_tree.nodes
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    output.location = (220, 0)
    transparent = nodes.new('ShaderNodeBsdfTransparent')
    transparent.name = PREVIEW_TRANSPARENT
    material.node_tree.links.new(transparent.outputs['BSDF'], output.inputs['Surface'])
    material.surface_render_method = 'DITHERED'
    material.diffuse_color = (0., 0., 0., 0.)
    material[PREVIEW_NOTE_PROP] = PREVIEW_NOTE


def _load_preview_image(path, colorspace='sRGB', model_dir='', search_roots=()):
    if not path:
        return None
    physical = Path(bpy.path.abspath(path))
    if not physical.is_file() and model_dir:
        found = core_materials.resolve_texture(path, model_dir, search_roots)
        if found:
            physical = Path(found)
    if not physical.is_file():
        return None
    try:
        image = bpy.data.images.load(str(physical), check_existing=True)
        if image.colorspace_settings.name != colorspace:
            image.colorspace_settings.name = colorspace
        return image
    except RuntimeError:
        return None


def _rebuild_preview(material, kind, spec, model_dir='', search_roots=()):
    if material.node_tree is None:
        material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    if kind == 'creep':
        _transparent(material)
        return
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    output.location = (320, 0)

    if kind == 'displacement':
        transparent = nodes.new('ShaderNodeBsdfTransparent')
        transparent.name = 'SC2 Displacement (screen-space refraction)'
        links.new(transparent.outputs['BSDF'], output.inputs['Surface'])
        material.surface_render_method = 'BLENDED'
        material.diffuse_color = (0.4, 0.8, 1.0, 0.25)
        material[PREVIEW_NOTE_PROP] = 'Displacement distorts the SC2 screen buffer in-game; Blender displays transparent surface.'
        return

    if kind == 'terrain':
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.name = 'SC2 Terrain Preview'
        bsdf.inputs['Base Color'].default_value = (0.36, 0.32, 0.25, 1.0)
        bsdf.inputs['Roughness'].default_value = 0.85
        links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
        has_mask = False
        if spec.get('mask_constant'):
            col = spec.get('mask_color', [1, 1, 1, 1])
            bsdf.inputs['Alpha'].default_value = float(col[3] if len(col) >= 4 else 1.0)
            has_mask = True
        elif spec.get('mask_path'):
            img = _load_preview_image(spec['mask_path'], 'Non-Color', model_dir, search_roots)
            if img is not None:
                tex = nodes.new('ShaderNodeTexImage')
                tex.image = img
                tex.label = f'{img.name} [terrain]'
                tex.location = (-360, -120)
                ch = int(spec.get('mask_channel', 2))
                if ch == 2:
                    links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
                else:
                    sep = nodes.new('ShaderNodeSeparateXYZ')
                    sep.location = (-160, -120)
                    links.new(tex.outputs['Color'], sep.inputs['Vector'])
                    links.new(sep.outputs[('X', 'Y', 'Z')[max(0, min(2, ch - 3))]], bsdf.inputs['Alpha'])
                has_mask = True
        material.surface_render_method = 'BLENDED' if has_mask else 'DITHERED'
        material.diffuse_color = (0.36, 0.32, 0.25, 1.0)
        material[PREVIEW_NOTE_PROP] = 'SC2 Terrain samples the map ground beneath the model at runtime; preview uses placeholder terrain tone.'
        return

    if kind == 'splatterrainbake':
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.name = 'SC2 SplatTerrainBake'
        bsdf.inputs['Roughness'].default_value = 0.65
        links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
        diff_img = _load_preview_image(spec.get('diff_path', ''), 'sRGB', model_dir, search_roots)
        if diff_img is not None:
            tex = nodes.new('ShaderNodeTexImage')
            tex.image = diff_img
            tex.label = f'{diff_img.name} [diff]'
            tex.location = (-400, 220)
            links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
            links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
        norm_img = _load_preview_image(spec.get('norm_path', ''), 'Non-Color', model_dir, search_roots)
        if norm_img is not None:
            tex = nodes.new('ShaderNodeTexImage')
            tex.image = norm_img
            tex.label = f'{norm_img.name} [norm]'
            tex.location = (-400, -40)
            nmap = nodes.new('ShaderNodeNormalMap')
            nmap.location = (-160, -40)
            links.new(tex.outputs['Color'], nmap.inputs['Color'])
            links.new(nmap.outputs['Normal'], bsdf.inputs['Normal'])
        spec_img = _load_preview_image(spec.get('spec_path', ''), 'Non-Color', model_dir, search_roots)
        if spec_img is not None:
            tex = nodes.new('ShaderNodeTexImage')
            tex.image = spec_img
            tex.label = f'{spec_img.name} [spec]'
            tex.location = (-400, -300)
            bw = nodes.new('ShaderNodeRGBToBW')
            bw.location = (-160, -300)
            links.new(tex.outputs['Color'], bw.inputs['Color'])
            links.new(bw.outputs['Val'], bsdf.inputs['Specular IOR Level'])
        material.surface_render_method = 'BLENDED' if diff_img is not None else 'DITHERED'
        material.diffuse_color = (0.5, 0.5, 0.5, 1.0)
        material[PREVIEW_NOTE_PROP] = 'SC2 SplatTerrainBake bakes Diffuse/Normal/Specular paths onto terrain splats.'
        return

    if kind in ('volume', 'volumenoise'):
        vol = nodes.new('ShaderNodeVolumePrincipled')
        vol.name = 'SC2 Volume' if kind == 'volume' else 'SC2 Volume Noise'
        vol.location = (60, -140)
        col = tuple(spec.get('color', (0.6, 0.75, 0.9, 1.0)))[:3]
        vol.inputs['Color'].default_value = (*col, 1.0)
        vol.inputs['Emission Color'].default_value = (*col, 1.0)
        density = max(0.0, float(spec.get('density', 1.0)))
        if kind == 'volumenoise':
            coord = nodes.new('ShaderNodeTexCoord')
            coord.location = (-640, -180)
            mapping = nodes.new('ShaderNodeMapping')
            mapping.location = (-460, -180)
            mapping.inputs['Location'].default_value = tuple(spec.get('translation', (0.0, 0.0, 0.0)))
            mapping.inputs['Rotation'].default_value = tuple(spec.get('rotation', (0.0, 0.0, 0.0)))
            mapping.inputs['Scale'].default_value = tuple(spec.get('scale', (1.0, 1.0, 1.0)))
            links.new(coord.outputs['Object'], mapping.inputs['Vector'])
            noise = nodes.new('ShaderNodeTexNoise')
            noise.location = (-260, -180)
            noise.inputs['Scale'].default_value = max(0.01, float(spec.get('noise_frequency', 0.5)) * 4.0)
            links.new(mapping.outputs['Vector'], noise.inputs['Vector'])
            mul = nodes.new('ShaderNodeMath')
            mul.operation = 'MULTIPLY'
            mul.location = (-80, -180)
            mul.inputs[1].default_value = density * max(0.0, float(spec.get('noise_amplitude', 0.8)))
            links.new(noise.outputs['Fac'], mul.inputs[0])
            links.new(mul.outputs['Value'], vol.inputs['Density'])
        else:
            vol.inputs['Density'].default_value = density
        links.new(vol.outputs['Volume'], output.inputs['Volume'])
        material.surface_render_method = 'BLENDED'
        material.diffuse_color = (*col, min(0.65, max(0.15, density * 0.35)))
        material[PREVIEW_NOTE_PROP] = (
            'SC2 Volume requires watertight closed mesh; Blender approximates via Principled Volume.'
            if kind == 'volume' else
            'SC2 Volume Noise uses two scrolling 3D Perlin noise textures on Ultra+ settings; Blender approximates via 3D Noise Volume.'
        )
        return

    if kind == 'composite':
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.name = 'SC2 Composite Preview'
        bsdf.inputs['Base Color'].default_value = (0.55, 0.55, 0.6, 1.0)
        links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
        # Pick first enabled visible sub-material colour hint
        for item in spec.get('sections', ()):
            if not item.get('enabled', True):
                continue
            sub = bpy.data.materials.get(item.get('material', ''))
            if sub is not None:
                bsdf.inputs['Base Color'].default_value = tuple(sub.diffuse_color[:3]) + (1.0,)
                bsdf.inputs['Alpha'].default_value = max(0.0, min(1.0, float(item.get('opacity', 1.0))))
                break
        material.surface_render_method = 'BLENDED'
        material.diffuse_color = tuple(bsdf.inputs['Base Color'].default_value)
        material[PREVIEW_NOTE_PROP] = 'SC2 Composite stacks sub-materials in SC2 pass order (Terrain first, Creep last); Blender shows primary layer approximation.'


def _mask_path(path):
    from .material_authoring import export_layer_spec
    if path.startswith('//'):
        path = bpy.path.abspath(path)
    return export_layer_spec({'path': path})['path']


def _prepare_target_mesh(arm, mesh):
    if arm is None or arm.type != 'ARMATURE' or mesh is None or mesh.type != 'MESH':
        raise ValueError('请选择模型网格与其所属骨架')
    if mesh not in arm.children or 'sc2_m3_region' not in mesh:
        raise ValueError('请选择已转换的单个 M3 网格区域')
    if mesh.library or mesh.data.library or mesh.data.users != 1:
        raise ValueError('请先将网格设为本地独立数据')
    if len(mesh.material_slots) > 1 or any(p.material_index != 0 for p in mesh.data.polygons):
        raise ValueError('该区域包含多个材质批次，请先拆分为单材质网格')


def create(context, arm, mesh, mask_path='', required_low=False, channel=2):
    """Assign a new independent Creep material to one region, preserving old materials."""
    _prepare_target_mesh(arm, mesh)
    path = mask_path.strip() if mask_path else ''
    if path and not Path(bpy.path.abspath(path)).is_file():
        raise ValueError('找不到菌毯遮罩文件：' + path)
    if channel not in CHANNELS:
        raise ValueError('遮罩通道只能为 M3 Alpha=2、R=3、G=4、B=5')
    old = list(mesh.data.materials)
    fake_users = {mat: mat.use_fake_user for mat in old if mat}
    material = bpy.data.materials.new(mesh.name + '_Creep')
    try:
        if material.node_tree is None:
            material.use_nodes = True
        material[TYPE] = 'creep'
        material[MASK] = path
        material[LOW] = bool(required_low)
        material[CHANNEL] = int(channel)
        material[materials.MATERIAL_INDEX_PROP] = -1
        material['sc2_m3_layer_creep'] = {'path': path, 'colorspace': 'Non-Color'}
        _transparent(material)
        for mat in fake_users:
            mat.use_fake_user = True
        mesh.data.materials.clear()
        mesh.data.materials.append(material)
    except Exception:
        mesh.data.materials.clear()
        for mat in old:
            mesh.data.materials.append(mat)
        for mat, value in fake_users.items():
            mat.use_fake_user = value
        bpy.data.materials.remove(material)
        raise
    return material


def create_special(context, arm, mesh, kind, spec=None, assign=True, name=None):
    """Create any special material type (displacement/terrain/splatterrainbake/volume/volumenoise/composite/creep)."""
    if kind not in SPECIAL_TYPES:
        raise ValueError('不支持的特殊材质类型：' + str(kind))
    if kind == 'creep':
        s = spec or {}
        return create(context, arm, mesh, mask_path=s.get('mask_path', ''),
                      required_low=bool(s.get('required_low', False)),
                      channel=int(s.get('channel', 2)))
    if assign:
        _prepare_target_mesh(arm, mesh)
    merged = default_spec(kind)
    if spec:
        merged.update(spec)
    # Validate referenced local files if provided
    for key, label in (('norm_path', '法线贴图'), ('strength_path', '强度遮罩'),
                       ('mask_path', '地形遮罩'), ('diff_path', '漫反射贴图'),
                       ('spec_path', '高光贴图'), ('color_path', '颜色贴图')):
        if key in merged and merged[key]:
            merged[key] = _validate_path(merged[key], label)
    _validate_spec(kind, merged)

    suffix = {
        'displacement': 'Displacement',
        'terrain': 'Terrain',
        'splatterrainbake': 'SplatTerrainBake',
        'volume': 'Volume',
        'volumenoise': 'VolumeNoise',
        'composite': 'Composite',
    }[kind]
    base_name = name or ((mesh.name + '_' + suffix) if mesh is not None else ('SC2_' + suffix))
    old = list(mesh.data.materials) if (assign and mesh is not None) else []
    fake_users = {mat: mat.use_fake_user for mat in old if mat}
    material = bpy.data.materials.new(base_name)
    try:
        if material.node_tree is None:
            material.use_nodes = True
        material[TYPE] = kind
        material[materials.MATERIAL_INDEX_PROP] = -1
        material[SPEC] = json.dumps(merged, ensure_ascii=False)
        _sync_layer_props(material, kind, merged)
        _rebuild_preview(material, kind, merged)
        if assign and mesh is not None:
            for mat in fake_users:
                mat.use_fake_user = True
            mesh.data.materials.clear()
            mesh.data.materials.append(material)
    except Exception:
        if assign and mesh is not None:
            mesh.data.materials.clear()
            for mat in old:
                mesh.data.materials.append(mat)
            for mat, value in fake_users.items():
                mat.use_fake_user = value
        bpy.data.materials.remove(material)
        raise
    return material


def _spec_from_record(kind, record):
    spec = default_spec(kind)
    layers = record.get('layers', {})
    if kind == 'displacement':
        spec['priority'] = int(record.get('priority', 0))
        spec['strength_factor'] = float(record.get('strength_factor', 1.0))
        spec['flags'] = int(record.get('flags', 0))
        spec['norm_path'] = layers.get('norm', {}).get('path', '')
        spec['strength_path'] = layers.get('strength', {}).get('path', '')
        spec['strength_channel'] = int(layers.get('strength', {}).get('channels', 2))
    elif kind == 'terrain':
        layer = layers.get('terrain', {})
        spec['mask_constant'] = bool(layer.get('constant', False))
        spec['mask_path'] = '' if spec['mask_constant'] else layer.get('path', '')
        spec['mask_color'] = list(layer.get('color', (1.0, 1.0, 1.0, 1.0)))
        spec['mask_channel'] = int(layer.get('channels', 2))
    elif kind == 'splatterrainbake':
        spec['diff_path'] = layers.get('diff', {}).get('path', '')
        spec['norm_path'] = layers.get('norm', {}).get('path', '')
        spec['spec_path'] = layers.get('spec', {}).get('path', '')
    elif kind == 'volume':
        spec['blend_mode'] = int(record.get('volume_blend_mode', 0))
        spec['falloff_type'] = int(record.get('volume_falloff_type', 0))
        spec['density'] = float(record.get('density', 1.0))
        spec['alpha_threshold'] = int(record.get('volume_alpha_threshold', 0))
        spec['cast_shadows'] = bool(int(record.get('volume_flags', 0x20)) & 0x20)
        layer = layers.get('color', {})
        spec['color_constant'] = bool(layer.get('constant', True)) if layer else True
        spec['color'] = list(layer.get('color', (0.6, 0.75, 0.9, 1.0)))
        spec['color_path'] = '' if spec['color_constant'] else layer.get('path', '')
    elif kind == 'volumenoise':
        spec['density'] = float(record.get('density', 1.0))
        spec['near_plane'] = float(record.get('near_plane', 0.0))
        spec['falloff'] = float(record.get('falloff', 1.0))
        spec['alpha_threshold'] = int(record.get('volume_alpha_threshold', 0))
        spec['draw_before_transparency'] = bool(record.get('draw_before_transparency', False))
        spec['cast_shadows'] = bool(int(record.get('volume_flags', 0x20)) & 0x20)
        layer = layers.get('color', {})
        spec['color_constant'] = bool(layer.get('constant', True)) if layer else True
        spec['color'] = list(layer.get('color', (0.7, 0.8, 0.95, 1.0)))
        spec['color_path'] = '' if spec['color_constant'] else layer.get('path', '')
        spec['noise_frequency'] = float(record.get('noise_frequency', 0.5))
        spec['noise_amplitude'] = float(record.get('noise_amplitude', 0.8))
        for vec in ('translation', 'rotation', 'scale', 'scroll_rate'):
            spec[vec] = list(record.get(vec, spec[vec]))
    elif kind == 'composite':
        spec['priority'] = int(record.get('priority', 0))
        spec['sections'] = [
            {'material': '', 'material_reference_index': int(s['material_reference_index']),
             'enabled': True, 'opacity': float(s.get('alpha_factor', 1.0))}
            for s in record.get('sections', ())
        ]
    return spec


def build_preview(material, record, model_dir='', search_roots=()):
    """Archive baseline distinguishes untouched native fields from explicit edits."""
    kind = TYPE_TO_KIND.get(record['type'])
    if kind is None:
        return
    material[TYPE] = kind
    if kind == 'creep':
        layer = record.get('layers', {}).get('creep', {})
        material[LOW] = bool(record.get('creep_required_low', False))
        material[MASK] = layer.get('path', '')
        material[CHANNEL] = int(layer.get('channels', 2))
        material[SOURCE] = json.dumps({'mask': material[MASK], 'low': bool(material[LOW]),
                                       'channel': material[CHANNEL], 'name': record['name']})
        material['sc2_m3_layer_creep'] = {'path': material[MASK], 'colorspace': 'Non-Color'}
        _transparent(material)
        return
    spec = _spec_from_record(kind, record)
    material[SPEC] = json.dumps(spec, ensure_ascii=False)
    material[SPECIAL_SOURCE] = json.dumps({'name': record['name'], 'spec': spec}, ensure_ascii=False)
    _sync_layer_props(material, kind, spec)
    _rebuild_preview(material, kind, spec, model_dir, search_roots)


def resolve_composite_imports(records, built_materials):
    """Link imported Composite sections to the created Blender sub-material names."""
    for record in records:
        if record['type'] != 3:
            continue
        mat = built_materials.get(record['index'])
        if mat is None:
            continue
        spec = get_spec(mat)
        sections = []
        for item in spec.get('sections', ()):
            ref_idx = item.get('material_reference_index', -1)
            sub = built_materials.get(ref_idx)
            if sub is not None:
                sub.use_fake_user = True
            sections.append({
                'material': sub.name if sub is not None else '',
                'enabled': True,
                'opacity': float(item.get('opacity', 1.0)),
            })
        spec['sections'] = sections
        mat[SPEC] = json.dumps(spec, ensure_ascii=False)
        mat[SPECIAL_SOURCE] = json.dumps({'name': record['name'], 'spec': spec}, ensure_ascii=False)
        _rebuild_preview(mat, 'composite', spec)


def _clear_layer_ref(doc, entry, field_name):
    ref = getattr(entry, field_name)
    for section in doc:
        section.references[:] = [r for r in section.references if r is not ref]
    ref.index = ref.entries = 0


def _patch_layer_slot(doc, entry, field_name, slot, path='', constant=False,
                      color=(1.0, 1.0, 1.0, 1.0), channel=0, uv_source=0,
                      flags=0xec, path_changed=True, channel_changed=True):
    from .clip_lifecycle import _clone
    if not constant and not path:
        if path_changed:
            _clear_layer_ref(doc, entry, field_name)
        return
    ref = getattr(entry, field_name)
    if ref.entries:
        source = doc[ref]
        layer = _clone(doc, doc, source[0])
        edit.replace_section(doc, entry, field_name, version=source.desc.version, content=[layer])
        if path_changed:
            if constant:
                for section in doc:
                    section.references[:] = [r for r in section.references if r is not layer.color_bitmap]
                layer.color_bitmap.index = layer.color_bitmap.entries = 0
                layer.flags |= 0x400
                for c, v in zip(('r', 'g', 'b', 'a'), color):
                    setattr(layer.color_value.default, c, round(max(0.0, min(1.0, float(v))) * 255))
            else:
                edit.replace_section(doc, layer, 'color_bitmap').content_from_string(_mask_path(path))
                layer.flags &= ~0x400
        if channel_changed:
            layer.color_channels = int(channel)
    else:
        layer_spec = {'channels': int(channel), 'flags': int(flags), 'uv_source': int(uv_source)}
        if constant:
            layer_spec['constant'] = True
            layer_spec['color'] = tuple(float(v) for v in color)
        else:
            layer_spec['path'] = _mask_path(path)
        model_builder.write_layer(doc, entry, slot, layer_spec)


def _patch_entry(doc, entry, material, baseline):
    """Patch a CREP entry (kept compatible with existing creep tests)."""
    from .clip_lifecycle import _clone
    mask = str(material.get(MASK, ''))
    low = bool(material.get(LOW, False))
    channel = int(material.get(CHANNEL, 2))
    mask_changed = baseline is None or mask != baseline['mask']
    channel_changed = baseline is None or channel != baseline['channel']
    if channel_changed and channel not in CHANNELS:
        raise ValueError(material.name + '：无效 M3 遮罩通道')
    if baseline is None or low != baseline['low']:
        if not hasattr(entry, 'unknownda1b4eb3'):
            if low:
                raise ValueError('CREP v0 没有低画质字段，请新建独立 Creep 材质')
        else:
            entry.unknownda1b4eb3 = int(low)
    if not mask_changed and not channel_changed:
        return
    if not mask:
        if mask_changed:
            _clear_layer_ref(doc, entry, 'creepLayer')
        return
    if entry.creepLayer.entries:
        source = doc[entry.creepLayer]
        layer = _clone(doc, doc, source[0])
        edit.replace_section(doc, entry, 'creepLayer', version=source.desc.version, content=[layer])
        if mask_changed:
            edit.replace_section(doc, layer, 'color_bitmap').content_from_string(_mask_path(mask))
            layer.flags &= ~0x400
        if channel_changed:
            layer.color_channels = channel
    else:
        model_builder.write_layer(doc, entry, 'creep', {'path': _mask_path(mask), 'channels': channel, 'flags': 0xec})


def _patch_special_entry(doc, kind, entry, material, baseline_spec, resolve_submaterial=None):
    spec = get_spec(material)
    _validate_spec(kind, spec)
    base = baseline_spec

    if kind == 'displacement':
        entry.priority = int(spec['priority'])
        entry.flags = int(spec['flags'])
        entry.strength_factor.default = float(spec['strength_factor'])
        norm_changed = base is None or spec['norm_path'] != base.get('norm_path')
        str_changed = base is None or spec['strength_path'] != base.get('strength_path')
        ch_changed = base is None or spec['strength_channel'] != base.get('strength_channel')
        if norm_changed:
            _patch_layer_slot(doc, entry, 'layer_norm', 'norm', path=spec['norm_path'], channel=0)
        if str_changed or ch_changed:
            _patch_layer_slot(doc, entry, 'layer_strength', 'strength', path=spec['strength_path'],
                              channel=int(spec['strength_channel']),
                              path_changed=str_changed, channel_changed=ch_changed)
        return

    if kind == 'terrain':
        path_changed = (base is None or spec['mask_path'] != base.get('mask_path')
                        or spec['mask_constant'] != base.get('mask_constant')
                        or spec['mask_color'] != base.get('mask_color'))
        ch_changed = base is None or spec['mask_channel'] != base.get('mask_channel')
        if path_changed or ch_changed:
            _patch_layer_slot(doc, entry, 'layer_terrain', 'terrain',
                              path=spec['mask_path'], constant=bool(spec['mask_constant']),
                              color=spec['mask_color'], channel=int(spec['mask_channel']),
                              path_changed=path_changed, channel_changed=ch_changed)
        if hasattr(entry, 'unknown633fd422'):
            entry.unknown633fd422 = 0
        return

    if kind == 'splatterrainbake':
        for slot, key in (('diff', 'diff_path'), ('norm', 'norm_path'), ('spec', 'spec_path')):
            if base is None or spec[key] != base.get(key):
                _patch_layer_slot(doc, entry, 'layer_' + slot, slot, path=spec[key], channel=0)
        return

    if kind == 'volume':
        entry.unknown00 = int(spec['blend_mode'])
        entry.unknown01 = int(spec['falloff_type'])
        entry.density.default = float(spec['density'])
        entry.unknown02 = int(spec['alpha_threshold'])
        vol_flags = int(getattr(entry, 'unknown03', 0x20))
        entry.unknown03 = (vol_flags | 0x20) if spec.get('cast_shadows', True) else (vol_flags & ~0x20)
        color_changed = (base is None or spec['color_constant'] != base.get('color_constant')
                         or spec['color'] != base.get('color') or spec['color_path'] != base.get('color_path'))
        if color_changed:
            _patch_layer_slot(doc, entry, 'layer_color', 'color',
                              path=spec['color_path'], constant=bool(spec['color_constant']),
                              color=spec['color'], channel=0, uv_source=0 if spec['color_constant'] else 15)
        return

    if kind == 'volumenoise':
        entry.unknown50762f82 = 0  # FalloffType locked to Linear per SC2 spec
        entry.flags = 1 if spec.get('draw_before_transparency', False) else 0
        entry.density.default = float(spec['density'])
        entry.near_plane.default = float(spec['near_plane'])
        entry.falloff.default = float(spec['falloff'])
        entry.alpha_threshhold = int(spec['alpha_threshold'])
        von_flags = int(getattr(entry, 'unknown1d13acfe', 0x20))
        entry.unknown1d13acfe = (von_flags | 0x20) if spec.get('cast_shadows', True) else (von_flags & ~0x20)
        for field in ('scroll_rate', 'translation', 'scale', 'rotation'):
            target = getattr(entry, field).default
            for axis, value in zip(('x', 'y', 'z'), spec[field]):
                setattr(target, axis, float(value))
        color_changed = (base is None or spec['color_constant'] != base.get('color_constant')
                         or spec['color'] != base.get('color') or spec['color_path'] != base.get('color_path'))
        if color_changed:
            _patch_layer_slot(doc, entry, 'layer_color', 'color',
                              path=spec['color_path'], constant=bool(spec['color_constant']),
                              color=spec['color'], channel=0, uv_source=0 if spec['color_constant'] else 15)
        noise_changed = (base is None or spec['noise_frequency'] != base.get('noise_frequency')
                         or spec['noise_amplitude'] != base.get('noise_amplitude'))
        if noise_changed or not entry.layer_noise1.entries or not entry.layer_noise2.entries:
            for slot in ('noise1', 'noise2'):
                layer = model_builder.write_layer(doc, entry, slot, {'flags': 0xec, 'channels': 0})
                layer.noise_type = 2
                layer.noise_frequency = float(spec['noise_frequency'])
                layer.noise_amplitude = float(spec['noise_amplitude'])
        return

    if kind == 'composite':
        entry.priority = int(spec['priority'])
        existing_cms = list(doc[entry.sections]) if entry.sections.entries else []
        cms_section = edit.replace_section(doc, entry, 'sections', version=0, content=[])
        enabled_items = [item for item in spec.get('sections', ()) if item.get('enabled', True) and item.get('material')]
        for idx, item in enumerate(enabled_items):
            sub_mat = bpy.data.materials.get(item['material'])
            if sub_mat is None:
                raise ValueError(f'{material.name}: 找不到合成子材质 {item["material"]}')
            sub_index = resolve_submaterial(sub_mat)
            if idx < len(existing_cms):
                from .clip_lifecycle import _clone
                cms = _clone(doc, doc, existing_cms[idx])
                cms_section.content.append(cms)
            else:
                cms = cms_section.content_add()
            cms.material_reference_index = int(sub_index)
            cms.alpha_factor.default = float(item.get('opacity', 1.0))
        return


def _write_standard_submaterial(doc, refs, mat):
    """Append a Standard material that is referenced only by a Composite material."""
    from . import material_authoring
    spec = material_authoring.collect(mat)
    standard = edit.section(doc, doc.model, 'materials_standard', 20)
    entry = standard.content_add()
    model_builder.populate_standard_material(doc, entry, spec, len(standard) - 1)
    ref = refs.content_add()
    ref.type = 1
    ref.material_index = len(standard) - 1
    return len(refs) - 1


def apply(doc, arm):
    """Assign deterministic per-document references for all special materials."""
    regions = [obj for obj in arm.children if obj.type == 'MESH' and 'sc2_m3_region' in obj]
    authored = [(obj, obj.material_slots[0].material) for obj in regions if obj.material_slots and
                obj.material_slots[0].material and is_special(obj.material_slots[0].material)]
    if not authored:
        return
    refs = edit.section(doc, doc.model, 'material_references')
    ordinary = bool(arm.get('sc2_m3_from_scene'))
    assigned = {}
    owners = {}

    # Cache original native entries per MATM index before any mutation.
    original = {}
    for i, ref in enumerate(refs):
        kind = TYPE_TO_KIND.get(ref.type)
        if kind is None:
            continue
        field_name = SECTION_SPECS[kind][0]
        if hasattr(doc.model, field_name):
            sec = doc[getattr(doc.model, field_name)]
            if ref.material_index < len(sec):
                original[i] = (ref.type, sec[ref.material_index])

    def ensure_material(mat, allow_ordinary_slot=True):
        if mat in assigned:
            return assigned[mat]
        kind = kind_of(mat)
        if kind is None:
            # Standard sub-material referenced by a Composite
            src = int(mat.get(materials.MATERIAL_INDEX_PROP, -1))
            if 0 <= src < len(refs) and refs[src].type == 1:
                assigned[mat] = src
                return src
            idx = _write_standard_submaterial(doc, refs, mat)
            assigned[mat] = idx
            return idx

        mtype = SPECIAL_TYPES[kind]
        field_name, sec_ver, min_modl = SECTION_SPECS[kind]
        if doc.model.desc.version < min_modl:
            doc.upgrade_model_version(min_modl)
        section = edit.section(doc, doc.model, field_name, sec_ver)
        source = int(mat.get(materials.MATERIAL_INDEX_PROP, -1))

        if kind == 'creep':
            baseline = json.loads(mat[SOURCE]) if SOURCE in mat and not ordinary else None
        else:
            baseline = json.loads(mat[SPECIAL_SOURCE]) if SPECIAL_SOURCE in mat and not ordinary else None

        if baseline is not None:
            if not 0 <= source < len(refs) or refs[source].type != mtype or refs[source].material_index >= len(section):
                raise ValueError(f'{mat.name}：原生 {KIND_LABELS[kind]} 材质索引失效')
            index = source
            if source in owners and owners[source] != mat:
                refs.content.append(refs[source].copy())
                index = len(refs) - 1
            reference = refs[index]
            entry = original[source][1]
            if kind == 'creep':
                changed = (str(mat.get(MASK, '')) != baseline['mask'] or bool(mat.get(LOW, False)) != baseline['low'] or
                           int(mat.get(CHANNEL, 2)) != baseline['channel'] or mat.name != baseline['name'])
            else:
                changed = (mat.name != baseline.get('name', '') or get_spec(mat) != baseline.get('spec'))
            if changed:
                from .clip_lifecycle import _clone
                entry = _clone(doc, doc, entry)
                section.content.append(entry)
                reference.material_index = len(section) - 1
                edit.replace_section(doc, entry, 'name').content_from_string(mat.name)
                if kind == 'creep':
                    _patch_entry(doc, entry, mat, baseline)
                else:
                    _patch_special_entry(doc, kind, entry, mat, baseline.get('spec'),
                                         resolve_submaterial=lambda sub: ensure_material(sub, allow_ordinary_slot=False))
        else:
            if ordinary and allow_ordinary_slot:
                if not 0 <= source < len(refs):
                    raise ValueError(mat.name + '：普通材质引用未分配')
                index = source
                reference = refs[index]
            else:
                reference = refs.content_add()
                index = len(refs) - 1
            entry = section.content_add()
            reference.type = mtype
            reference.material_index = len(section) - 1
            edit.replace_section(doc, entry, 'name').content_from_string(mat.name)
            if kind == 'creep':
                _patch_entry(doc, entry, mat, None)
            else:
                _patch_special_entry(doc, kind, entry, mat, None,
                                     resolve_submaterial=lambda sub: ensure_material(sub, allow_ordinary_slot=False))
        assigned[mat] = index
        owners[index] = mat
        return index

    # Export non-composite special materials first, then composite materials.
    ordered = sorted(authored, key=lambda pair: (kind_of(pair[1]) == 'composite', int(pair[0]['sc2_m3_region'])))
    for obj, mat in ordered:
        index = ensure_material(mat, allow_ordinary_slot=True)
        found = []
        for division in doc[doc.model.divisions]:
            found.extend(b for b in doc[division.batches] if b.region_index == int(obj['sc2_m3_region']))
        if len(found) != 1:
            raise ValueError(obj.name + '：特殊材质编辑要求一个区域对应一个批次')
        found[0].material_reference_index = index
    doc.resolve()
    doc.sync_reference_counts()
