"""Port of the viewer's card shading to OSL, so Blender evaluates their maths."""

import os

import bpy

OSL_SOURCE = '''
/* SC2 M3 effect card: the viewer's fade chain, evaluated by Cycles.
   Alpha and premultiply follow m3_shaders.PSMaterial; effect textures are
   authored opaque, so luminance stands in for the missing alpha channel. */
shader sc2_m3_card(
    string Texture = "",
    color Tint = color(1.0, 1.0, 1.0),
    float Coverage = 0.9,
    int Premultiply = 1,
    int ClampOutput = 1,
    output color Out = 0.0,
    output float Alpha = 0.0)
{
    point uv = point(0.0);
    getattribute("uv", uv);

    float texel_alpha = 1.0;
    color texel = texture(Texture, uv[0], uv[1], "alpha", texel_alpha);
    color rgb = texel * Tint;

    float luma = max(max(rgb[0], rgb[1]), rgb[2]);
    float alpha = clamp(texel_alpha * luma * Coverage, 0.0, 1.0);
    if (Premultiply != 0) {
        rgb *= alpha;
    }
    if (ClampOutput != 0) {
        rgb = clamp(rgb, 0.0, 1.0);
    }
    Out = rgb;
    Alpha = alpha;
}
'''


def build(material, texture_path, tint=(1.0, 1.0, 1.0), coverage=0.9,
          premultiply=True, clamp_output=True):
    """Replace ``material``'s tree with the OSL card shader."""
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    for node in list(tree.nodes):
        tree.nodes.remove(node)

    source = bpy.data.texts.get('sc2_m3_card.osl')
    if source is None:
        source = bpy.data.texts.new('sc2_m3_card.osl')
    source.clear()
    source.write(OSL_SOURCE)

    script = tree.nodes.new('ShaderNodeScript')
    script.mode = 'INTERNAL'
    script.script = source
    script.location = (0, 0)
    # OSL reads files by name, so a relative blender path resolves to nothing
    absolute = bpy.path.abspath(texture_path) if texture_path else ''
    script.inputs['Texture'].default_value = absolute
    script.inputs['Tint'].default_value = (*tint, 1.0)
    script.inputs['Coverage'].default_value = coverage
    script.inputs['Premultiply'].default_value = 1 if premultiply else 0
    script.inputs['ClampOutput'].default_value = 1 if clamp_output else 0

    emission = tree.nodes.new('ShaderNodeEmission')
    emission.location = (300, 100)
    transparent = tree.nodes.new('ShaderNodeBsdfTransparent')
    transparent.location = (300, -100)
    mix = tree.nodes.new('ShaderNodeMixShader')
    mix.location = (520, 0)
    output = tree.nodes.new('ShaderNodeOutputMaterial')
    output.location = (720, 0)

    tree.links.new(script.outputs['Out'], emission.inputs['Color'])
    tree.links.new(script.outputs['Alpha'], emission.inputs['Strength'])
    tree.links.new(script.outputs['Alpha'], mix.inputs['Fac'])
    tree.links.new(transparent.outputs['BSDF'], mix.inputs[1])
    tree.links.new(emission.outputs['Emission'], mix.inputs[2])
    tree.links.new(mix.outputs['Shader'], output.inputs['Surface'])
    material.surface_render_method = 'BLENDED'
    return material


def enable_osl(scene):
    scene.render.engine = 'CYCLES'
    scene.cycles.shading_system = True
