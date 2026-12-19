"""Renderable additive cards using the DDS viewer's sampled particle data."""

import bpy

from ..core.materials import resolve_texture


def enable_material_preview(mat):
    """Keep exact Cycles addition and a low-opacity EEVEE equivalent.

    EEVEE alpha-over cannot express ONE,ONE blending as a surface closure.
    Mix emission/coverage at coverage <= .001: emitted radiance is preserved,
    background loss stays small, and black texels have exactly zero coverage.
    """
    if mat.get('sc2_m3_eevee_additive'):
        return
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    emission = next(n for n in nodes if n.type == 'EMISSION')
    transparent = next(n for n in nodes if n.type == 'BSDF_TRANSPARENT')
    output = next(n for n in nodes if n.type == 'OUTPUT_MATERIAL')
    output.target = 'CYCLES'
    output = nodes.new('ShaderNodeOutputMaterial')
    output.target = 'EEVEE'
    output.name = 'MaterialPreviewOutput'
    colour = emission.inputs['Color'].links[0].from_socket
    separate = nodes.new('ShaderNodeSeparateXYZ')
    links.new(colour, separate.inputs[0])
    maximum = nodes.new('ShaderNodeMath')
    maximum.operation = 'MAXIMUM'
    links.new(separate.outputs[0], maximum.inputs[0])
    links.new(separate.outputs[1], maximum.inputs[1])
    maximum2 = nodes.new('ShaderNodeMath')
    maximum2.operation = 'MAXIMUM'
    links.new(maximum.outputs[0], maximum2.inputs[0])
    links.new(separate.outputs[2], maximum2.inputs[1])
    maximum2.use_clamp = True
    coverage = nodes.new('ShaderNodeMath')
    coverage.name = 'PreviewCoverage'
    coverage.operation = 'MULTIPLY'
    coverage.inputs[1].default_value = .001
    links.new(maximum2.outputs[0], coverage.inputs[0])
    floor = nodes.new('ShaderNodeMath')
    floor.operation = 'MAXIMUM'
    floor.inputs[1].default_value = 1e-8
    links.new(coverage.outputs[0], floor.inputs[0])
    reciprocal = nodes.new('ShaderNodeMath')
    reciprocal.operation = 'DIVIDE'
    reciprocal.inputs[0].default_value = 1
    links.new(floor.outputs[0], reciprocal.inputs[1])
    compensate = nodes.new('ShaderNodeVectorMath')
    compensate.operation = 'SCALE'
    links.new(colour, compensate.inputs[0])
    links.new(reciprocal.outputs[0], compensate.inputs['Scale'])
    preview_emission = nodes.new('ShaderNodeEmission')
    preview_emission.inputs['Strength'].default_value = emission.inputs['Strength'].default_value
    links.new(compensate.outputs[0], preview_emission.inputs['Color'])
    mix = nodes.new('ShaderNodeMixShader')
    links.new(coverage.outputs[0], mix.inputs[0])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(preview_emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs['Surface'])
    mat.surface_render_method = 'BLENDED'
    mat.use_transparency_overlap = True
    mat['sc2_m3_eevee_additive'] = 1


def material(group, mesh, slots, frames, model_dir, brightness):
    """Store colour per slot and frame, so slot reuse never freezes its tint."""
    record = group['material']
    mat = bpy.data.materials.new('FX_reference_' + record.get('name', 'particle'))
    if mat.node_tree is None:
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    transparent = nodes.new('ShaderNodeBsdfTransparent')
    emission = nodes.new('ShaderNodeEmission')
    emission.inputs['Strength'].default_value = brightness * record.get('hdr_emis', 1.0)
    add = nodes.new('ShaderNodeAddShader')
    links.new(transparent.outputs[0], add.inputs[0])
    links.new(emission.outputs[0], add.inputs[1])
    links.new(add.outputs[0], output.inputs['Surface'])

    texture = nodes.new('ShaderNodeTexImage')
    path = resolve_texture(group['texture'], model_dir)
    if path is not None:
        # The viewer uploads RGBA8_UNorm, without an sRGB decode. Keep a separate
        # image datablock so this does not change a hull material sharing it.
        image = bpy.data.images.load(str(path), check_existing=False)
        image.colorspace_settings.name = 'Non-Color'
        texture.image = image
    texture.extension = 'REPEAT'
    uv = nodes.new('ShaderNodeUVMap')
    uv.uv_map = 'UVMap'
    mapping = nodes.new('ShaderNodeMapping')
    links.new(uv.outputs['UV'], mapping.inputs['Vector'])
    links.new(mapping.outputs['Vector'], texture.inputs['Vector'])
    mat['sc2_m3_mapping'] = mapping.name

    # One nearest-filtered RGBA texel per particle slot and sampled frame.
    # This survives save/reopen and rendering without frame-change handlers.
    data = bpy.data.images.new(mat.name + '_colours', width=slots,
                               height=len(frames), alpha=True, float_buffer=True)
    data.colorspace_settings.name = 'Non-Color'
    data.alpha_mode = 'CHANNEL_PACKED'
    pixels = [0.0] * (slots * len(frames) * 4)
    for row, frame in enumerate(frames):
        for entry in group['frames'].get(frame, ()):
            slot, colour = entry[0], entry[5]
            if slot >= slots:
                continue
            start = (row * slots + slot) * 4
            pixels[start:start + 4] = colour
    data.pixels.foreach_set(pixels)
    data.pack()
    sample = nodes.new('ShaderNodeTexImage')
    sample.name = 'ParticleColours'
    sample.image = data
    sample.interpolation = 'Closest'
    sample.extension = 'EXTEND'
    slot_uv = mesh.uv_layers.new(name='ParticleSlot')
    slot_uv.data.foreach_set('uv', [v for slot in range(slots)
                                  for _ in range(6)
                                  for v in ((slot + .5) / slots, 0.0)])
    mesh.uv_layers.active = mesh.uv_layers['UVMap']
    coords = nodes.new('ShaderNodeUVMap')
    coords.uv_map = 'ParticleSlot'
    separate = nodes.new('ShaderNodeSeparateXYZ')
    combine = nodes.new('ShaderNodeCombineXYZ')
    links.new(coords.outputs['UV'], separate.inputs[0])
    links.new(separate.outputs['X'], combine.inputs['X'])
    for row, frame in enumerate(frames):
        combine.inputs['Y'].default_value = (row + .5) / len(frames)
        combine.inputs['Y'].keyframe_insert('default_value', frame=frame)
    animation = mat.node_tree.animation_data
    bag = animation.action.layers[0].strips[0].channelbag(animation.action_slot)
    for curve in bag.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = 'CONSTANT'
    links.new(combine.outputs[0], sample.inputs['Vector'])

    tint = nodes.new('ShaderNodeMixRGB')
    tint.blend_type = 'MULTIPLY'
    tint.inputs[0].default_value = 1.0
    links.new(texture.outputs['Color'], tint.inputs[1])
    if record.get('vertex_color', True):
        links.new(sample.outputs['Color'], tint.inputs[2])
    else:
        tint.inputs[2].default_value = (1, 1, 1, 1)
    colour = tint.outputs[0]
    if record.get('blend') == 'ALPHAA' and record.get('vertex_alpha', True):
        fade = nodes.new('ShaderNodeMixRGB')
        fade.blend_type = 'MULTIPLY'
        fade.inputs[0].default_value = 1.0
        links.new(colour, fade.inputs[1])
        links.new(sample.outputs['Alpha'], fade.inputs[2])
        colour = fade.outputs[0]
    links.new(colour, emission.inputs['Color'])
    enable_material_preview(mat)
    return mat
