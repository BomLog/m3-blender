"""Explicit SC2 layers plus a conservative Principled import into standard materials."""
import bpy
from ..core import materials as core_materials
from . import materials

SLOTS = ('diff', 'norm', 'spec', 'gloss', 'emis1', 'emis2', 'alpha1', 'alpha2',
         'decal', 'envi', 'envi_mask', 'height', 'light', 'ao')
LAYER_PROP = 'sc2_m3_layer_settings'
STANDARD_PROP = 'sc2_m3_standard'
UV_SOURCES = ((0,'UV0'),(1,'UV1'),(2,'反射立方体环境'),(3,'反射球面环境'),
              (4,'平面局部 Z'),(5,'平面世界 Z'),(6,'粒子翻页'),(7,'立方体环境'),
              (8,'球面环境'),(9,'UV2'),(10,'UV3'),(11,'平面局部 X'),(12,'平面局部 Y'),
              (13,'平面世界 X'),(14,'平面世界 Y'),(15,'屏幕空间'),
              (16,'三平面局部'),(17,'三平面世界'),(18,'三平面世界（局部 Z）'))

# Art Tools §36 Standard Material Presets & Specular Highlights Presets
STANDARD_PRESETS = (
    ('SPECULAR', 'Specular（标准高光）', '通用单位与环境：Diffuse/Normal/Spec/Gloss/Emis1/Decal/Height/Light/AO'),
    ('EMISSIVE', 'Emissive（双自发光）', '启用 Emissive 2 通道'),
    ('ENVIRONMENT', 'Environment（环境反射）', '启用 Environment 与 Enviro Mask 通道'),
    ('MASK', 'Mask（双遮罩 / 粒子与投影）', '启用 Alpha Mask 1/2 通道，常用于粒子与投影器'),
)
SPECULAR_PRESETS = (
    ('CUSTOM', 'Custom（自定义）', None),
    ('MATTE', 'Matte（哑光，4）', 4.0),
    ('BROAD', 'Broad（宽，8）', 8.0),
    ('MEDIUM', 'Medium（中，16）', 16.0),
    ('SMALL', 'Small（小，32）', 32.0),
    ('TIGHT', 'Tight（紧，64）', 64.0),
    ('SPECULAR', 'Specular（锐利，128）', 128.0),
)
# (prop_name, bit_mask, inverted, group, label)
STANDARD_FLAG_DEFS = (
    ('flag_hit_test', 0x40, True, 'BASIC', 'Hit Test（逐像素命中测试）'),
    ('flag_two_sided', 0x8, False, 'BASIC', '2-Sided（双面绘制）'),
    ('flag_double_lambert', 0x80000, False, 'BASIC', 'Double Lambert（双朗伯光照）'),
    ('flag_unlit', 0x10, False, 'BASIC', 'Unlit（无光照）'),
    ('flag_accept_splats', 0x200000, False, 'BASIC', 'Accept Splats（接受喷溅）'),
    ('flag_only_splats', 0x2000000, False, 'BASIC', 'Only Accept Splats（仅接受喷溅）'),
    ('flag_no_fog', 0x4, False, 'MISC', 'Normal Blend / Legacy 0x4（SC2 v19+ 需法线混合参数，非粒子去雾）'),
    ('flag_vertex_color', 0x1, False, 'BASIC', 'Use Vertex Color（使用顶点色）'),
    ('flag_vertex_alpha', 0x2, False, 'BASIC', 'Use Vertex Alpha（使用顶点 Alpha）'),
    ('flag_receive_shadows', 0x80, True, 'BASIC', 'Receive Shadows（接收阴影）'),
    ('flag_disable_soft', 0x40000, False, 'BASIC', 'Disable Soft（禁用深度软混合）'),
    ('flag_draw_geometry', core_materials.FLAG_DRAW_GEOMETRY, False, 'PASSES', 'Draw Geometry（主场景几何体通道）'),
    ('flag_z_fill', 0x100, False, 'PASSES', 'Z Fill Pass（预深度写入）'),
    ('flag_cast_shadows', 0x20, True, 'PASSES', 'Cast Shadows（投射阴影）'),
    ('flag_transparent_shadows', 0x4000, False, 'PASSES', 'Transparent Shadows（透明阴影）'),
    ('flag_decal_lighting', 0x8000, False, 'MISC', 'Decal Lighting（贴花光照）'),
    ('flag_transparent_depth', 0x10000, False, 'MISC', 'Transparency Affects DOF（透明影响景深）'),
    ('flag_transparent_lights', 0x20000, False, 'MISC', 'Local Lights on Transparencies（透明局部光）'),
    ('flag_no_highlighting', 0x20000000, False, 'MISC', 'Exclude From Highlighting（排除高亮）'),
    ('flag_background_object', 0x4000000, False, 'MISC', 'Background Object（背景对象）'),
    ('flag_clamp_output', 0x40000000, False, 'MISC', 'Clamp Output（钳制输出）'),
    ('flag_decal_low', 0x400000, False, 'COMPAT', 'Decal Required on Low End'),
    ('flag_emis_low', 0x800000, False, 'COMPAT', 'Emissive Required on Low End'),
    ('flag_spec_low', 0x1000000, False, 'COMPAT', 'Specular Required on Low End'),
    ('flag_zfill_low', 0x10000000, False, 'COMPAT', 'Z-Fill Required on Low End'),
)


def export_layer_spec(spec, use_mopaq=None):
    result=dict(spec)
    path=str(result.get('path','')).replace('\\','/')
    if use_mopaq is None:
        scene = getattr(bpy.context, 'scene', None)
        use_mopaq = bool(scene.get('sc2_m3_use_mopaq_textures', True)) if scene is not None else True
    if use_mopaq and (path.startswith('/') or (len(path)>1 and path[1]==':')):
        path='Assets/Textures/'+core_materials.texture_name(path)
    result['path']=path
    return result


def editable_record(material, armature):
    """Read current authoring values, retaining imported fields the preview omits."""
    result = collect(material)
    if armature is None or armature.get('sc2_m3_from_scene'):
        return result
    from . import archive
    from ..core.document import M3Document
    raw = archive.load(armature)
    if not raw:
        return result
    doc = M3Document.load_bytes(raw)
    index = material.get(materials.MATERIAL_INDEX_PROP, -1)
    record = next((r for r in core_materials.read_materials(doc) if r['index'] == index), None)
    if record is None or record['type'] != 1:
        return result
    entry, _ = materials._material_record_section(doc, record)
    for key in ('specularity','hdr_spec','hdr_emis','blend_mode_emis1','blend_mode_emis2',
                'blend_mode_layer','material_class','spec_mode','depth_blend_falloff',
                'hdr_envi_const','hdr_envi_diff','hdr_envi_spec','rtt_channels_used'):
        if hasattr(entry, key):
            result[key] = getattr(entry, key)
    if hasattr(entry, 'parallax_height'):
        result['parallax_height'] = float(entry.parallax_height.default)
    result.update(dict(material.get(STANDARD_PROP) or {}))
    result['layers'] = record['layers']
    for slot, spec in result['layers'].items():
        layer = doc[getattr(entry,'layer_'+slot)][0]
        for key in ('uv_offset','uv_tiling','uv_angle','uv_triplanar_offset','uv_triplanar_scale'):
            if hasattr(layer, key):
                value = getattr(layer, key).default
                spec[key] = tuple(getattr(value,a) for a in ('x','y','z') if hasattr(value,a))
        for key in ('fresnel_translation','fresnel_invert_mask'):
            if hasattr(layer, key):
                value = getattr(layer, key)
                spec[key] = tuple(getattr(value,a) for a in ('x','y','z'))
        spec['alpha'] = layer.color_brightness.default
        for key in ('uv_flipbook_rows','uv_flipbook_cols','fresnel_type','fresnel_exponent',
                    'fresnel_min','fresnel_max_offset','fresnel_yaw','fresnel_pitch',
                    'video_channel','video_frame_rate','video_frame_start','video_frame_end',
                    'video_mode','video_sync_timing'):
            if hasattr(layer, key):
                spec[key] = getattr(layer, key)
        for key in ('video_play', 'video_restart'):
            if hasattr(layer, key):
                spec[key] = int(getattr(layer, key).default)
    for slot in SLOTS:
        key = 'sc2_m3_layer_'+slot
        if key in material:
            result['layers'].setdefault(slot,{}).update(dict(material[key]))
    return result


def image_layer(node, slot):
    path = node.image.filepath or node.image.name
    result = {'path': 'Assets/Textures/' + core_materials.texture_name(path),
              'channels': 0, 'uv_source': 1 if slot == 'decal' else 0}
    # A directly connected UV Map supplies an explicit material UV selection.
    if node.inputs['Vector'].is_linked:
        source = node.inputs['Vector'].links[0].from_node
        if source.type == 'UVMAP' and source.uv_map in ('uv0','uv1','uv2','uv3'):
            result['uv_source'] = (0,1,9,10)[int(source.uv_map[-1])]
    result.update(dict(node.get(LAYER_PROP) or {}))
    return result


def image_nodes(tree):
    """The explicit and direct Principled images actually consumed by collect."""
    result={}
    if tree is None:return result
    for node in tree.nodes:
        if node.type!='TEX_IMAGE' or node.image is None:continue
        label=node.label.strip().lower()
        slot=next((s for s in SLOTS if label.endswith('['+s+']') or label==s),None)
        if label=='diffuse':slot='diff'
        if slot:result[slot]=node
    shader=next((n for n in tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
    if shader:
        for socket,slot in (('Base Color','diff'),('Emission Color','emis1'),('Alpha','alpha1'),('Roughness','gloss'),('Normal','norm')):
            if slot in result:continue
            strength=shader.inputs.get('Emission Strength')
            if slot=='emis1' and strength and not strength.is_linked and strength.default_value<=0:continue
            value=shader.inputs.get(socket)
            if value is None or not value.is_linked:continue
            node=value.links[0].from_node
            if slot=='norm':
                if node.type!='NORMAL_MAP' or not node.inputs['Color'].is_linked:continue
                node=node.inputs['Color'].links[0].from_node
            if node.type=='TEX_IMAGE' and node.image:result[slot]=node
    return result


def collect(material):
    record = dict(name=material.name, flags=materials.read_flags(material),
                  blend_mode=int(material.get(materials.BLEND_MODE_PROP, 0)),
                  priority=int(material.get(materials.PRIORITY_PROP, 0)),
                  alpha_test_threshold=int(material.get(materials.ALPHA_TEST_PROP, 0)),
                  specularity=32.0, hdr_spec=1.0, hdr_emis=1.0, layers={})
    record.update(dict(material.get(STANDARD_PROP) or {}))
    import json
    base=material.get('sc2_m3_material_preview_base')
    if base:
        saved=json.loads(base)
        saved.update({k:record[k] for k in ('name','flags','blend_mode','priority','alpha_test_threshold')})
        saved.update(dict(material.get(STANDARD_PROP) or {}))
        record=saved
    layers = record['layers']
    tree = material.node_tree
    shader = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if tree else None
    if tree and not base:
        for node in tree.nodes:
            if node.type != 'TEX_IMAGE' or node.image is None:
                continue
            label = node.label.strip().lower()
            slot = next((s for s in SLOTS if label.endswith('['+s+']') or label == s), None)
            if label == 'diffuse': slot = 'diff'
            if slot:
                layers[slot] = image_layer(node, slot)
        if shader:
            # Standard uses gloss (1 - roughness) and coloured specular F0.
            # A metallic surface contributes its base colour to specular and
            # removes it from diffuse. Texture arithmetic stays explicit.
            rough=shader.inputs.get('Roughness');metal=shader.inputs.get('Metallic')
            metallic=float(metal.default_value) if metal and not metal.is_linked else 0.
            if rough and 'gloss' not in layers:
                if not rough.is_linked:layers['gloss']={'constant':True,'color':(1-float(rough.default_value),)*3+(1.,),'channels':3}
                elif rough.links[0].from_node.type=='TEX_IMAGE':
                    layers['gloss']=image_layer(rough.links[0].from_node,'gloss');layers['gloss'].update(flags=0xfc,invert=True,channels=3)
            normal=shader.inputs.get('Normal')
            if normal and normal.is_linked and 'norm' not in layers:
                source=normal.links[0].from_node
                if source.type=='NORMAL_MAP' and source.inputs['Color'].is_linked:
                    image=source.inputs['Color'].links[0].from_node
                    if image.type=='TEX_IMAGE' and image.image:layers['norm']=image_layer(image,'norm')
            for socket, slot in (('Base Color','diff'),('Emission Color','emis1'),('Alpha','alpha1')):
                value = shader.inputs.get(socket)
                if slot in layers or value is None:
                    continue
                emission_strength=shader.inputs.get('Emission Strength')
                if (slot=='emis1' and emission_strength is not None and
                        not emission_strength.is_linked and emission_strength.default_value<=0):
                    continue
                if value.is_linked:
                    link = value.links[0]
                    if link.from_node.type == 'TEX_IMAGE' and link.from_node.image:
                        layers[slot] = image_layer(link.from_node, slot)
                        if slot == 'alpha1':
                            layers[slot]['channels'] = 2 if link.from_socket.name == 'Alpha' else 3
                else:
                    color = value.default_value
                    color = tuple(color) if socket != 'Alpha' else (color,)*4
                    if slot == 'diff' or (slot == 'emis1' and max(color[:3]) > 0) or (
                            slot == 'alpha1' and color[0] < 1):
                        layers[slot] = {'constant': True, 'color': color, 'channels': 0}
            emission = shader.inputs.get('Emission Strength')
            if emission and STANDARD_PROP not in material:
                record['hdr_emis'] = float(emission.default_value)
            diffuse=layers.get('diff')
            if diffuse and diffuse.get('constant'):
                color=diffuse['color'];ior=shader.inputs.get('IOR')
                index=float(ior.default_value) if ior and not ior.is_linked else 1.5
                f0=((max(1.,index)-1)/(max(1.,index)+1))**2
                if 'spec' not in layers:layers['spec']={'constant':True,'channels':0,'color':tuple(f0*(1-metallic)+c*metallic for c in color[:3])+(1.,)}
                if metallic:layers['diff']=dict(diffuse,color=tuple(c*(1-metallic) for c in color[:3])+(color[3],))
    if not layers.get('diff'):
        layers['diff'] = {'constant': True, 'color': tuple(material.diffuse_color), 'channels':0}
    # Explicit constant layers are stored on the material, image layers on nodes.
    for slot in SLOTS:
        key = 'sc2_m3_layer_' + slot
        if key in material:
            spec = dict(material[key])
            if spec.get('disabled'):
                layers.pop(slot, None)
            else:
                layers[slot] = export_layer_spec(spec)
    if 'alpha1' in layers and materials.BLEND_MODE_PROP not in material:
        record['blend_mode'] = 1
    return record


def apply(doc, armature):
    """Apply explicitly authored settings to imported records without replacing others."""
    from ..core.model_builder import write_layer
    from . import special_materials
    for record in core_materials.read_materials(doc):
        material = materials._find_material(record, armature)
        if material is None or record['type'] != 1 or special_materials.is_special(material):
            continue
        entry, _ = materials._material_record_section(doc, record)
        std = dict(material.get(STANDARD_PROP) or {})
        for key, value in std.items():
            if key == 'parallax_height' and hasattr(entry, 'parallax_height'):
                entry.parallax_height.default = float(value)
            elif hasattr(entry, key) and isinstance(value, (int, float)):
                setattr(entry, key, value)
        # Keep additional_flags in sync with depth_blend_falloff and vertex color/alpha flags.
        if std or materials.FLAGS_PROP in material:
            add_flags = int(getattr(entry, 'additional_flags', 0))
            if 'depth_blend_falloff' in std:
                add_flags = (add_flags | 0x1) if float(std['depth_blend_falloff']) != 0.0 else (add_flags & ~0x1)
            if materials.FLAGS_PROP in material:
                mat_flags = int(getattr(entry, 'flags', 0))
                if mat_flags & 0x1:
                    add_flags |= 0x4
                if mat_flags & 0x2:
                    add_flags |= 0x8
            entry.additional_flags = add_flags
        rtt_mask = int(getattr(entry, 'rtt_channels_used', 0))
        for slot in SLOTS:
            key = 'sc2_m3_layer_' + slot
            node = materials._find_image_node(material,slot)
            spec = dict(material[key]) if key in material else (
                image_layer(node,slot) if node and node.image and LAYER_PROP in node else None)
            if spec is None:
                continue
            reference = getattr(entry,'layer_'+slot,None)
            if reference is None:
                raise ValueError(f'{material.name}: 此材质版本不支持 {slot}')
            if spec.get('disabled'):
                for section in doc:
                    section.references[:]=[ref for ref in section.references if ref is not reference]
                reference.entries = 0
                reference.index = 0
            else:
                layer = write_layer(doc,entry,slot,export_layer_spec(spec))
                vc = int(getattr(layer, 'video_channel', -1))
                if 0 <= vc <= 6:
                    rtt_mask |= (1 << vc)
        if hasattr(entry, 'rtt_channels_used'):
            entry.rtt_channels_used = rtt_mask
        from ..core.model_builder import ensure_normal_blend_factors
        ensure_normal_blend_factors(doc, entry)
    special_materials.apply(doc,armature)
