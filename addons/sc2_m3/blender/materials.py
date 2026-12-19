# -*- coding: utf-8 -*-
"""Turn M3 material records into Blender materials, and write edits back.

Mapping used here (an approximation of the SC2 shader, not a reimplementation):

    diff    -> Base Color
    norm    -> Normal (Normal Map node)
    emis1/2 -> Emission Color + Emission Strength
    alpha1  -> Alpha
    gloss   -> inverted into Roughness
    spec    -> Specular IOR Level
    flags   -> backface culling, alpha test threshold, blend mode

The diffuse alpha channel is deliberately *not* used as transparency: in SC2 it
is a team-colour mask and the game forces that layer's alpha to 1.
"""

from pathlib import Path

import bpy

from ..core import anim_compat as core_anim_compat
from ..core import materials as core_materials

MATERIAL_INDEX_PROP = 'sc2_m3_material'

# the Art Tools' material properties (MAT_ fields), editable in the panel
BLEND_MODE_PROP = 'sc2_m3_blend_mode'
FLAGS_PROP = 'sc2_m3_flags'
ALPHA_TEST_PROP = 'sc2_m3_alpha_test'
PRIORITY_PROP = 'sc2_m3_priority'

#: MAT_.flags bits the panel exposes
FLAG_TWO_SIDED = 0x8
FLAG_UNSHADED = 0x10
FLAG_NO_SHADOWS = 0x20


def read_flags(material,default=core_materials.FLAG_DRAW_GEOMETRY):
    """Blender ID integers are signed int32; M3 stores a uint32 bit mask."""
    return int(material.get(FLAGS_PROP,default)) & 0xffffffff


def store_flags(material,value):
    value=int(value)&0xffffffff
    material[FLAGS_PROP]=value if value<0x80000000 else value-0x100000000

# blend modes: 0 opaque, 1 blend, 2 add, 3 alpha add, 4 mod, 5 mod2x,
# 6 premultiplied blend, 7 blend add
TRANSLUCENT_BLEND_MODES = {1, 2, 3, 4, 5, 6, 7}


class MaterialBuildResult:
    def __init__(self):
        self.materials = {}
        self.loaded_textures = 0
        self.missing_textures = []

    def __repr__(self):
        return (f'MaterialBuildResult(materials={len(self.materials)}, '
                f'textures={self.loaded_textures}, missing={len(self.missing_textures)})')


def _uv_chain(nodes, links):
    """One shared TexCoord -> Mapping feeding every image node of a material."""
    existing = nodes.get('SC2M3_MAPPING')
    if existing is not None:
        return existing
    coordinates = nodes.new('ShaderNodeTexCoord')
    coordinates.location = (-1000, 260)
    mapping = nodes.new('ShaderNodeMapping')
    mapping.name = 'SC2M3_MAPPING'
    mapping.location = (-820, 260)
    links.new(coordinates.outputs['UV'], mapping.inputs['Vector'])
    return mapping


def _image_node(nodes, image, colorspace, location, slot, mapping=None):
    node = nodes.new('ShaderNodeTexImage')
    node.image = image
    node.location = location
    node.label = f'{image.name} [{slot}]'
    if image.colorspace_settings.name != colorspace:
        image.colorspace_settings.name = colorspace
    return node


def ensure_uv_chain(material):
    """Give every image node of ``material`` a shared TexCoord -> Mapping chain."""
    if material is None or material.node_tree is None:
        return None
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    mapping = _uv_chain(nodes, links)
    for node in nodes:
        if node.bl_idname != 'ShaderNodeTexImage':
            continue
        if node.inputs['Vector'].is_linked:
            continue
        links.new(mapping.outputs['Vector'], node.inputs['Vector'])
    material['sc2_m3_mapping'] = mapping.name
    return mapping


def animate_material_uv(material, layers, clip, clips, frames, fps=30.0):
    """Keyframe the UV scroll of ``material`` from its first scrolling layer.

    The fallback rules live in :mod:`sc2_m3.core.anim_compat` so the imported
    materials and the baked cards resolve animation identically.
    """
    if material is None or not layers or not frames:
        return False
    mapping_name = material.get('sc2_m3_mapping')
    if not mapping_name:
        return False
    mapping = material.node_tree.nodes.get(mapping_name)
    if mapping is None:
        return False

    for layer in layers:
        if core_anim_compat.uv_mode(layer, clips, clip) != core_anim_compat.SCROLL:
            continue
        location = mapping.inputs['Location']
        moved = False
        previous = None
        for frame in frames:
            seconds = float(frame) / max(1.0, fps)
            _mode, offset, _tiling = core_anim_compat.layer_uv(
                layer, clips, seconds, clip)
            value = (offset[0], offset[1], 0.0)
            location.default_value = value
            location.keyframe_insert('default_value', frame=frame)
            if previous is not None and value != previous:
                moved = True
            previous = value
        if moved:
            return True
    return False


def _get_image(path, model_dir, search_roots, cache, stats):
    if not path:
        return None
    if path in cache:
        return cache[path]

    resolved = core_materials.resolve_texture(path, model_dir, search_roots)
    image = None
    if resolved is not None:
        try:
            image = bpy.data.images.load(str(resolved), check_existing=True)
            stats.loaded_textures += 1
        except RuntimeError:
            image = None
    if image is None:
        stats.missing_textures.append(path)

    cache[path] = image
    return image


def _find_node(nodes, idname):
    """Find a node by its type id.

    Node *names* are translated in a non-English UI ("原理化 BSDF"), so looking
    them up by the English label breaks on a Chinese Blender.
    """
    return next((node for node in nodes if node.bl_idname == idname), None)


def _average_color(image):
    """Rough average colour of an image, for the solid-mode viewport colour."""
    try:
        import array

        width, height = image.size
        if not width or not height:
            return None
        buffer = array.array('f', bytes(4 * 4 * width * height))
        image.pixels.foreach_get(buffer)
    except (RuntimeError, ValueError, AttributeError):
        return None

    total = [0.0, 0.0, 0.0]
    samples = 0
    step = max(1, (width * height) // 4096)
    for pixel in range(0, width * height, step):
        offset = pixel * 4
        total[0] += buffer[offset]
        total[1] += buffer[offset + 1]
        total[2] += buffer[offset + 2]
        samples += 1

    if not samples:
        return None
    return tuple(channel / samples for channel in total)


def build_material(record, model_dir, search_roots, image_cache, stats):
    """Create one Blender material from a material record."""
    name = record['name'] or f'Material_{record["index"]}'
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    material[MATERIAL_INDEX_PROP] = record['index']

    # the Art Tools' material properties, kept on the material so the panel can
    # edit them and the exporter can write them back
    material[BLEND_MODE_PROP] = int(record.get('blend_mode', 0))
    store_flags(material,record.get('flags',0))
    material[ALPHA_TEST_PROP] = int(record.get('alpha_test_threshold', 0))
    material[PRIORITY_PROP] = int(record.get('priority', 0))

    from . import special_materials
    if record['type'] in special_materials.TYPE_TO_KIND:
        if record['type'] == 7:
            material[special_materials.CHANNEL] = int(record.get('creep_mask_channel', 3))
        special_materials.build_preview(material, record, model_dir=str(model_dir), search_roots=search_roots)
        return material

    nodes = material.node_tree.nodes
    links = material.node_tree.links
    bsdf = _find_node(nodes, 'ShaderNodeBsdfPrincipled')
    output = _find_node(nodes, 'ShaderNodeOutputMaterial')
    if bsdf is None:
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    if output is None:
        output = nodes.new('ShaderNodeOutputMaterial')

    # a fresh material is already wired BSDF -> Surface; only add the link when
    # nothing feeds the surface yet (do not compare node wrappers by identity)
    if not output.inputs['Surface'].is_linked:
        links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])

    layers = record['layers']

    diffuse = layers.get('diff') or layers.get('color')
    diffuse_node = None
    if diffuse is not None:
        if diffuse['constant']:
            bsdf.inputs['Base Color'].default_value = diffuse['color']
        else:
            image = _get_image(diffuse['path'], model_dir, search_roots, image_cache, stats)
            if image is not None:
                node = _image_node(nodes, image, 'sRGB', (-460, 240), 'diff')
                links.new(node.outputs['Color'], bsdf.inputs['Base Color'])
                diffuse_node = node
            else:
                bsdf.inputs['Base Color'].default_value = (0.35, 0.35, 0.35, 1.0)
    else:
        bsdf.inputs['Base Color'].default_value = (0.02, 0.02, 0.02, 1.0)

    normal = layers.get('norm')
    if normal is not None and not normal['constant']:
        image = _get_image(normal['path'], model_dir, search_roots, image_cache, stats)
        if image is not None:
            node = _image_node(nodes, image, 'Non-Color', (-460, -60), 'norm')
            normal_map = nodes.new('ShaderNodeNormalMap')
            normal_map.location = (-180, -60)
            normal_map.uv_map = 'uv0'
            links.new(node.outputs['Color'], normal_map.inputs['Color'])
            links.new(normal_map.outputs['Normal'], bsdf.inputs['Normal'])

    emission = layers.get('emis1') or layers.get('emis2')
    if emission is not None:
        if emission['constant']:
            bsdf.inputs['Emission Color'].default_value = emission['color']
            bsdf.inputs['Emission Strength'].default_value = 1.0
        else:
            image = _get_image(emission['path'], model_dir, search_roots, image_cache, stats)
            if image is not None:
                node = _image_node(nodes, image, 'sRGB', (-460, 540), 'emis')
                links.new(node.outputs['Color'], bsdf.inputs['Emission Color'])
                strength = record['hdr_emis'] if record['hdr_emis'] else 1.0
                bsdf.inputs['Emission Strength'].default_value = max(0.0, min(10.0, strength))

    alpha = layers.get('alpha1') or layers.get('alpha2')
    transparent = record['alpha_test_threshold'] > 0 or \
        record['blend_mode'] in TRANSLUCENT_BLEND_MODES
    if alpha is not None and not alpha['constant']:
        image = _get_image(alpha['path'], model_dir, search_roots, image_cache, stats)
        if image is not None:
            node = _image_node(nodes, image, 'Non-Color', (-460, -360), 'alpha')
            # M3 stores which channel of the alpha texture to use: 0 R, 1 G,
            # 2 B, 3 A. Using luminance instead turns smoke plates opaque.
            channel = int(alpha.get('channels', 3))
            if channel >= 3:
                links.new(node.outputs['Alpha'], bsdf.inputs['Alpha'])
            else:
                separate = nodes.new('ShaderNodeSeparateXYZ')
                separate.location = (-200, -360)
                links.new(node.outputs['Color'], separate.inputs['Vector'])
                socket = ('X', 'Y', 'Z')[max(0, min(2, channel))]
                links.new(separate.outputs[socket], bsdf.inputs['Alpha'])
            transparent = True
    elif alpha is not None and alpha['constant']:
        bsdf.inputs['Alpha'].default_value = alpha['color'][3]

    gloss = layers.get('gloss')
    if gloss is not None and not gloss['constant']:
        image = _get_image(gloss['path'], model_dir, search_roots, image_cache, stats)
        if image is not None:
            node = _image_node(nodes, image, 'Non-Color', (-460, -660), 'gloss')
            invert = nodes.new('ShaderNodeInvert')
            invert.location = (-180, -660)
            links.new(node.outputs['Color'], invert.inputs['Color'])
            links.new(invert.outputs['Color'], bsdf.inputs['Roughness'])
    else:
        bsdf.inputs['Roughness'].default_value = 0.6

    if 'spec' in layers:
        specular_value = record['specularity'] / 100.0 if record['specularity'] else 0.5
        bsdf.inputs['Specular IOR Level'].default_value = max(0.0, min(1.0, specular_value))


    # unshaded effect materials are emissive with an alpha mask: the game never
    # lights them, it just adds/alpha-composites the emissive texture, so a
    # Principled diffuse surface would render them dark
    if record['unshaded'] and record['blend_mode'] in (1, 2, 3):
        emit_layer = layers.get('emis1') or layers.get('emis2') or layers.get('diff')
        emit_node = None
        for node in nodes:
            if node.bl_idname == 'ShaderNodeTexImage' and node.label in ('emis', 'diff'):
                if emit_layer is not None and emit_layer.get('path', '').endswith(
                        node.image.name):
                    emit_node = node
                    break
        if emit_node is None:
            for node in nodes:
                if node.bl_idname == 'ShaderNodeTexImage' and node.label in ('emis', 'diff'):
                    emit_node = node
                    break

        emission = nodes.new('ShaderNodeEmission')
        emission.location = (-120, -420)
        strength = record.get('hdr_emis') or 1.0
        emission.inputs['Strength'].default_value = max(0.5, min(6.0, strength * 0.6))
        if emit_node is not None:
            links.new(emit_node.outputs['Color'], emission.inputs['Color'])

        transparent = nodes.new('ShaderNodeBsdfTransparent')
        transparent.location = (-120, -600)
        mix = nodes.new('ShaderNodeMixShader')
        mix.location = (120, -460)

        alpha = layers.get('alpha1') or layers.get('alpha2')
        if alpha is not None and not alpha['constant']:
            image = _get_image(alpha['path'], model_dir, search_roots, image_cache, stats)
            if image is not None:
                node = _image_node(nodes, image, 'Non-Color', (-500, -620), 'alpha1')
                channel = int(alpha.get('channels', 3))
                if channel >= 3:
                    links.new(node.outputs['Alpha'], mix.inputs['Fac'])
                else:
                    separate = nodes.new('ShaderNodeSeparateXYZ')
                    separate.location = (-260, -620)
                    links.new(node.outputs['Color'], separate.inputs['Vector'])
                    links.new(separate.outputs[('X', 'Y', 'Z')[max(0, min(2, channel))]],
                              mix.inputs['Fac'])
            else:
                mix.inputs['Fac'].default_value = 0.45
        else:
            # no alpha layer: the emissive texture's own luminance becomes the mask,
            # otherwise the plate is a hard edged white sheet
            if emit_node is not None:
                luminance = nodes.new('ShaderNodeRGBToBW')
                luminance.location = (-260, -760)
                links.new(emit_node.outputs['Color'], luminance.inputs['Color'])
                coverage = nodes.new('ShaderNodeMath')
                coverage.operation = 'MULTIPLY'
                coverage.location = (-60, -760)
                coverage.inputs[1].default_value = 0.9
                links.new(luminance.outputs['Val'], coverage.inputs[0])
                links.new(coverage.outputs['Value'], mix.inputs['Fac'])
            else:
                mix.inputs['Fac'].default_value = 1.0

        coverage = nodes.new('ShaderNodeMath')
        coverage.operation = 'MULTIPLY'
        coverage.location = (20, -700)
        coverage.inputs[1].default_value = 0.08
        if mix.inputs['Fac'].is_linked:
            links.new(mix.inputs['Fac'].links[0].from_socket, coverage.inputs[0])
            links.new(coverage.outputs['Value'], mix.inputs['Fac'])
        else:
            mix.inputs['Fac'].default_value = mix.inputs['Fac'].default_value * 0.32

        links.new(transparent.outputs['BSDF'], mix.inputs[1])
        links.new(emission.outputs['Emission'], mix.inputs[2])
        links.new(mix.outputs['Shader'], output.inputs['Surface'])
        material.surface_render_method = 'BLENDED'
        material.use_transparency_overlap = False
        for node in list(nodes):
            if node.bl_idname in ('ShaderNodeBsdfPrincipled', 'ShaderNodeAddShader'):
                nodes.remove(node)
        return material

    # materials with no colour layer at all (only norm / strength / gloss) are
    # screen space distortion effects: the game never draws them as surfaces, so
    # rendering them opaque black would bury the effect
    colour_slots = {'diff', 'color', 'emis1', 'emis2', 'decal', 'terrain', 'creep'}
    if not (colour_slots & set(layers)) and record['blend_mode'] == 0:
        for node in list(nodes):
            if node.bl_idname in ('ShaderNodeBsdfPrincipled', 'ShaderNodeEmission',
                                  'ShaderNodeMixShader', 'ShaderNodeAddShader'):
                nodes.remove(node)
        transparent = nodes.new('ShaderNodeBsdfTransparent')
        transparent.location = (80, -380)
        links.new(transparent.outputs['BSDF'], output.inputs['Surface'])
        material.surface_render_method = 'BLENDED'
        material.diffuse_color = (0.0, 0.0, 0.0, 0.0)
        return material

    # additive materials (2 = add, 3 = alpha add): the game adds them, so black
    # parts of the texture must vanish instead of rendering as opaque plates
    if record['blend_mode'] in (2, 3):
        # True additive: Add Shader(Emission, Transparent). Cycles accumulates it
        # into the blown out core the game shows; EEVEE Next cannot sum layers, so
        # effects there look flat.
        emission = nodes.new('ShaderNodeEmission')
        emission.location = (-160, -380)
        # hdr_emis is the artist's brightness multiplier (3..7 for PsiStorm) and is
        # what makes the additive layers blow out to white
        strength = record.get('hdr_emis') or 1.0
        emission.inputs['Strength'].default_value = max(1.0, min(20.0, strength))
        transparent = nodes.new('ShaderNodeBsdfTransparent')
        transparent.location = (-160, -540)
        additive = nodes.new('ShaderNodeAddShader')
        additive.location = (80, -380)

        source_node = diffuse_node
        for wanted in ('emis', 'diff'):
            for node in nodes:
                if node.bl_idname == 'ShaderNodeTexImage' and node.label == wanted:
                    source_node = node
                    break
            if source_node is not None and source_node.label == wanted:
                break
        if source_node is None:
            for node in nodes:
                if node.bl_idname == 'ShaderNodeTexImage':
                    source_node = node
                    break

        if source_node is not None:
            links.new(source_node.outputs['Color'], emission.inputs['Color'])

        links.new(emission.outputs['Emission'], additive.inputs[0])
        links.new(transparent.outputs['BSDF'], additive.inputs[1])
        links.new(additive.outputs['Shader'], output.inputs['Surface'])
        material.surface_render_method = 'BLENDED'
        material.use_transparency_overlap = False

    if record['unshaded']:
        bsdf.inputs['Roughness'].default_value = 1.0
        bsdf.inputs['Specular IOR Level'].default_value = 0.0

    material.use_backface_culling = not record['two_sided']

    if transparent:
        if record['alpha_test_threshold'] > 0:
            material.surface_render_method = 'DITHERED'
            material.alpha_threshold = min(1.0, record['alpha_test_threshold'] / 255.0)
        else:
            material.surface_render_method = 'BLENDED'
    else:
        material.surface_render_method = 'DITHERED'
        bsdf.inputs['Alpha'].default_value = 1.0

    material.diffuse_color = (0.8, 0.8, 0.8, 1.0)
    diffuse_image = _get_image(
        (layers.get('diff') or {}).get('path', ''), model_dir, search_roots, image_cache, stats)
    if diffuse_image is not None:
        average = _average_color(diffuse_image)
        if average is not None:
            # solid mode with "Material" colour shows this, so the model is not grey
            material.diffuse_color = (*average, 1.0)
    return material


def build_materials(doc, model_dir, search_roots=()):
    """Create Blender materials for every material reference of ``doc``."""
    stats = MaterialBuildResult()
    model_dir = Path(model_dir)
    image_cache = {}

    records = core_materials.read_materials(doc)
    for record in records:
        try:
            material = build_material(record, model_dir, search_roots, image_cache, stats)
        except Exception as error:  # noqa: BLE001 - one bad material must not stop import
            print(f'[sc2_m3] 材质 {record["name"]!r} 构建失败：{error}')
            material = bpy.data.materials.new(record['name'] or f'Material_{record["index"]}')
            if material.node_tree is None:
                material.use_nodes = True
            material[MATERIAL_INDEX_PROP] = record['index']
        stats.materials[record['index']] = material

    from . import special_materials
    special_materials.resolve_composite_imports(records, stats.materials)
    return stats


# --------------------------------------------------------------- write back

def apply_edits(doc, armature, search_roots=()):
    """Push renamed materials and replaced textures back into the document.

    Only differences are written, so an untouched import/export keeps the
    original strings exactly as they were.
    """
    changed = 0
    for record in core_materials.read_materials(doc):
        material = _find_material(record, armature)
        if material is None:
            continue
        from . import special_materials
        if special_materials.is_special(material):continue
        if record['name'] and material.name != record['name']:
            changed += _rename_material(doc, record, material.name)
        changed += _write_back_layers(doc, record, material)
        changed += _write_back_properties(doc, record, material)
    return changed


def _write_back_properties(doc, record, material):
    """Blend mode, flags, alpha test and priority: the Art Tools' material panel."""
    model = doc.model
    field = core_materials.MATERIAL_TYPE_TO_MODEL_REFERENCE.get(record['type'])
    if field is None or not hasattr(model, field):
        return 0
    section = doc[getattr(model, field)]

    references = doc[model.material_references]
    if record['index'] >= len(references):
        return 0
    material_index = references[record['index']].material_index
    if material_index >= len(section):
        return 0
    entry = section[material_index]
    changed = 0

    blend = int(material.get(BLEND_MODE_PROP, record['blend_mode']))
    if hasattr(entry, 'blend_mode') and blend != int(getattr(entry, 'blend_mode', 0)):
        entry.blend_mode = blend
        changed += 1

    flags = read_flags(material,record['flags'])
    if hasattr(entry, 'flags') and flags != int(getattr(entry, 'flags', 0)):
        entry.flags = flags
        changed += 1

    alpha = int(material.get(ALPHA_TEST_PROP, record['alpha_test_threshold']))
    if hasattr(entry, 'alpha_test_threshold') and \
            alpha != int(getattr(entry, 'alpha_test_threshold', 0)):
        entry.alpha_test_threshold = alpha
        changed += 1

    priority = int(material.get(PRIORITY_PROP, record['priority']))
    if hasattr(entry, 'priority') and priority != int(getattr(entry, 'priority', 0)):
        entry.priority = priority
        changed += 1
    return changed


def _find_material(record, armature):
    """A material belongs to this model when it sits in one of its slots."""
    for obj in armature.children:
        if obj.type != 'MESH':
            continue
        for slot in obj.material_slots:
            material = slot.material
            if material is not None and material.get(MATERIAL_INDEX_PROP) == record['index']:
                return material

    for material in bpy.data.materials:
        if material.get(MATERIAL_INDEX_PROP) == record['index']:
            return material
    return None


def _material_record_section(doc, record):
    model_field = core_materials.MATERIAL_TYPE_TO_MODEL_REFERENCE.get(record['type'])
    if not model_field or not hasattr(doc.model, model_field):
        return None, None
    references = doc[doc.model.material_references]
    if record['index'] >= len(references):
        return None, None
    reference = references[record['index']]
    section = doc[getattr(doc.model, model_field)]
    if reference.material_index >= len(section):
        return None, None
    return section[reference.material_index], reference


def _rename_material(doc, record, new_name):
    material, _reference = _material_record_section(doc, record)
    if material is None:
        return 0
    doc.set_string(material.name, new_name)
    return 1


def _write_back_layers(doc, record, material):
    """Update a layer path when the Blender image was swapped for another file."""
    changed = 0
    for slot, layer in record['layers'].items():
        node = _find_image_node(material, slot)
        if node is None or node.image is None:
            continue

        new_name = core_materials.texture_name(node.image.filepath or node.image.name)
        if not new_name:
            continue
        if new_name.lower() == core_materials.texture_name(layer['path']).lower():
            continue

        layer_section = doc[layer['reference_index']] if layer['reference_index'] < len(doc) else None
        if layer_section is None or not len(layer_section):
            continue
        doc.set_string(layer_section[0].color_bitmap, f'Assets/Textures/{new_name}')
        changed += 1
    return changed


def _find_image_node(material, slot):
    """Locate the image node of a slot, by label first and by wiring second."""
    for node in material.node_tree.nodes:
        if node.bl_idname == 'ShaderNodeTexImage' and node.label.endswith(f'[{slot}]'):
            return node

    wanted = {'diff': 'Base Color', 'norm': 'Normal', 'emis1': 'Emission Color',
              'emis2': 'Emission Color', 'alpha1': 'Alpha', 'alpha2': 'Alpha'}
    socket = wanted.get(slot)
    if socket is None:
        return None
    for link in material.node_tree.links:
        if link.to_socket.name == socket and link.from_node.bl_idname == 'ShaderNodeTexImage':
            return link.from_node
    return None
