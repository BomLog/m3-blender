"""DDS viewer's static standard-material lighting, expressed as shader nodes.

This is a viewer appearance mode: the camera-relative three-light rig and
Blinn exponent follow m3_render/default_lights and m3_shaders, independently
of scene lights. Scene-lit Principled materials remain available on import.
"""

import math
from pathlib import Path
import bpy
from . import materials, archive
from ..core import materials as core_materials
from ..core.document import M3Document

TEAM_COLOR = (.706, .078, .118)


class MissingTextureError(ValueError):
    pass


class Graph:
    def __init__(self, material):
        self.nodes = material.node_tree.nodes
        self.links = material.node_tree.links

    def put(self, socket, value):
        if hasattr(value, 'node'):
            self.links.new(value, socket)
        else:
            if socket.type in ('VECTOR', 'RGBA'):
                if isinstance(value, (int, float)):
                    value = (value,) * 3
                if socket.type == 'RGBA' and len(value) == 3:
                    value = (*value, 1)
            socket.default_value = value

    def math(self, operation, a, b=0):
        node = self.nodes.new('ShaderNodeMath')
        node.operation = operation
        self.put(node.inputs[0], a)
        self.put(node.inputs[1], b)
        return node.outputs[0]

    def vector(self, operation, a, b=(0, 0, 0)):
        node = self.nodes.new('ShaderNodeVectorMath')
        node.operation = operation
        self.put(node.inputs[0], a)
        self.put(node.inputs['Scale'] if operation == 'SCALE' else node.inputs[1], b)
        return node.outputs['Value' if operation == 'DOT_PRODUCT' else 'Vector']

    def mix(self, a, b, factor):
        node = self.nodes.new('ShaderNodeMixRGB')
        self.put(node.inputs[0], factor)
        self.put(node.inputs[1], a)
        self.put(node.inputs[2], b)
        return node.outputs[0]


def decode_normal(graph, texture,uv_name='uv0'):
    """DXN/DXT5nm stores X in alpha, Y in green; reconstruct positive Z."""
    split = graph.nodes.new('ShaderNodeSeparateXYZ')
    graph.links.new(texture.outputs['Color'], split.inputs[0])
    x = graph.math('SUBTRACT', graph.math('MULTIPLY', texture.outputs['Alpha'], 2), 1)
    y = graph.math('SUBTRACT', graph.math('MULTIPLY', split.outputs['Y'], 2), 1)
    z = graph.math('SQRT', graph.math('MAXIMUM', 0, graph.math('SUBTRACT', 1,
        graph.math('ADD', graph.math('MULTIPLY', x, x), graph.math('MULTIPLY', y, y)))))
    combine = graph.nodes.new('ShaderNodeCombineXYZ')
    combine.name = 'SC2_DXN_Normal'
    for socket, value in zip(combine.inputs, (x, y, z)):
        graph.put(socket, graph.math('ADD', graph.math('MULTIPLY', value, .5), .5))
    normal = graph.nodes.new('ShaderNodeNormalMap')
    normal.uv_map = uv_name
    graph.links.new(combine.outputs[0], normal.inputs['Color'])
    return normal.outputs['Normal']


def build(record, model_dir, search_roots=(), target=None):
    """Build a sampled Standard surface with the DDS viewer's lighting rules."""
    if record['type'] != 1:raise ValueError('请选择 Standard 材质')
    paths={}
    for slot,layer in record['layers'].items():
        if layer['constant']:continue
        path=core_materials.resolve_texture(layer['path'],model_dir,search_roots)
        if path is None:
            path=next((bpy.path.abspath(i.filepath) for i in bpy.data.images
                       if i.filepath and Path(i.filepath).name.lower()==Path(layer['path']).name.lower()
                       and Path(bpy.path.abspath(i.filepath)).exists()),None)
        if path is None:raise MissingTextureError('找不到贴图：'+layer['path'])
        paths[slot]=path
    material = target or bpy.data.materials.new(record['name'])
    if material.node_tree is None:
        material.use_nodes = True
    material.node_tree.nodes.clear()
    material[materials.MATERIAL_INDEX_PROP] = record['index']
    material[materials.BLEND_MODE_PROP] = record['blend_mode']
    materials.store_flags(material,record['flags'])
    material[materials.PRIORITY_PROP] = record['priority']
    material[materials.ALPHA_TEST_PROP] = record['alpha_test_threshold']
    material['sc2_m3_viewer_appearance'] = True
    graph = Graph(material)
    geometry = graph.nodes.new('ShaderNodeNewGeometry')
    cache, layers = {}, {}
    team = record['material_class'] != 2 and record['layers'].get('diff', {}).get('channels') == 1
    for slot, layer in sorted(record['layers'].items(),key=lambda item:item[0]!='norm'):
        if layer['constant']:
            colour, alpha = layer['color'][:3], layer['color'][3]
            texture = None
        else:
            path = paths[slot]
            if str(path) not in cache:
                import hashlib
                image_name='SC2Preview_'+hashlib.sha1(str(path).encode()).hexdigest()
                image=bpy.data.images.get(image_name)
                if image is None:
                    image = bpy.data.images.load(str(path), check_existing=False);image.name=image_name
                image.colorspace_settings.name = 'Non-Color'
                image.alpha_mode = 'CHANNEL_PACKED'
                cache[str(path)] = image
            texture = graph.nodes.new('ShaderNodeTexImage')
            texture.image = cache[str(path)]
            texture.label = f'{texture.image.name} [{slot}]'
            texture.name = 'SC2_' + slot
            from . import material_mapping
            source=layer['uv_source']
            coordinates=material_mapping.coordinates(graph,geometry,source,layer,layers.get('norm') or geometry.outputs['Normal'])
            mapping = graph.nodes.new('ShaderNodeMapping')
            mapping.name='SC2_UV_'+slot
            mapping.inputs['Location'].default_value = (*layer['uv_offset'], 0)
            mapping.inputs['Scale'].default_value = (*layer['uv_tiling'], 1)
            mapping.inputs['Rotation'].default_value=layer.get('uv_angle',(0.,0.,0.))
            rows=max(1,layer.get('flipbook_rows',1));cols=max(1,layer.get('flipbook_cols',1))
            if rows>1 or cols>1:
                frame=int(layer.get('flipbook_frame',0))%(rows*cols)
                mapping.inputs['Scale'].default_value=(layer['uv_tiling'][0]/cols,layer['uv_tiling'][1]/rows,1)
                mapping.inputs['Location'].default_value=(layer['uv_offset'][0]+frame%cols/cols,
                    layer['uv_offset'][1]+frame//cols/rows,0)
            graph.put(mapping.inputs[0],coordinates)
            graph.links.new(mapping.outputs[0], texture.inputs['Vector'])
            colour, alpha = texture.outputs['Color'], texture.outputs['Alpha']
            if source in (16,17,18):
                colour,alpha=material_mapping.triplanar(graph,texture.image,coordinates,geometry.outputs['Normal'],source==16)
            elif not layer['flags']&4 or not layer['flags']&8:
                axes=material_mapping.split(graph,mapping.outputs[0])
                for i,flag in enumerate((4,8)):
                    if not layer['flags']&flag:axes[i]=graph.math('MINIMUM',1,graph.math('MAXIMUM',0,axes[i]))
                graph.put(texture.inputs['Vector'],material_mapping.vector(graph,axes))
        if slot == 'norm':
            layers[slot] = decode_normal(graph, texture,layer.get('uv_name','uv0')) if texture else None
            continue
        channel = layer['channels']
        if channel == 0:
            alpha = 1.0
        elif channel == 2:
            colour = alpha
        elif channel in (3, 4, 5):
            separate = graph.nodes.new('ShaderNodeSeparateXYZ')
            graph.put(separate.inputs[0], colour)
            colour = alpha = separate.outputs[channel - 3]
        if slot == 'diff' and team:
            colour = graph.mix(TEAM_COLOR, colour, alpha)
            alpha = 1.0
        alpha=graph.math('MULTIPLY',alpha,layer.get('alpha',1.))
        if layer['invert']:
            colour = graph.vector('SUBTRACT', (1,1,1), colour)
            alpha = graph.math('SUBTRACT', 1, alpha)
        mult = layer['rgb_multiply'] if layer['multiply'] else 1
        add = layer['rgb_add'] if layer['add'] else 0
        colour = graph.vector('ADD', graph.vector('SCALE', colour, mult), (add,add,add))
        alpha = graph.math('ADD', graph.math('MULTIPLY', alpha, mult), add)
        if layer['flags'] & 0x20 and layer['flags'] & 0xc0:
            colour = graph.vector('MINIMUM', graph.vector('MAXIMUM', colour, (0,0,0)), (1,1,1))
            alpha = graph.math('MINIMUM', graph.math('MAXIMUM', alpha, 0), 1)
        if layer.get('fresnel_type',0):
            normal=layers.get('norm') or geometry.outputs['Normal']
            direction=graph.vector('SCALE',geometry.outputs['Incoming'],-1)
            if layer.get('fresnel_type') in (3,4):direction=layer.get('fresnel_translation',(0.,0.,1.))
            elif layer['flags']&0x10000:
                direction=graph.vector('ADD',graph.vector('MULTIPLY',direction,
                    layer.get('fresnel_invert_mask',(1.,1.,1.))),layer.get('fresnel_translation',(0.,0.,0.)))
                if layer['flags']&0x8000:direction=graph.vector('NORMALIZE',direction)
            dot=graph.vector('DOT_PRODUCT',normal,direction)
            dot=graph.math('MINIMUM',1,graph.math('MAXIMUM',0,graph.math('MULTIPLY',dot,-1))) if layer['flags']&0x20000 else graph.math('ABSOLUTE',dot)
            fac=graph.math('POWER',graph.math('MAXIMUM',.0001,graph.math('SUBTRACT',1,dot)),layer.get('fresnel_exponent',4.))
            if layer['fresnel_type'] in (2,4):fac=graph.math('SUBTRACT',1,fac)
            fac=graph.math('ADD',layer.get('fresnel_min',0.),graph.math('MULTIPLY',fac,layer.get('fresnel_max_offset',1.)))
            fac=graph.math('MINIMUM',1,graph.math('MAXIMUM',0,fac))
            colour=graph.vector('SCALE',colour,fac);alpha=graph.math('MULTIPLY',alpha,fac)
        layers[slot] = (colour, alpha)

    normal = layers.get('norm') or geometry.outputs['Normal']
    view = geometry.outputs['Incoming']
    diffuse_light = (.36, .38, .43)
    if 'ao' in layers:diffuse_light=graph.vector('SCALE',diffuse_light,layers['ao'][1])
    specular_light = 0.0
    for index, (direction, colour) in enumerate((
        ((-.45,.65,.62),(1.02,.98,.92)),
        ((.75,.15,-.55),(.26,.30,.38)),
        ((0,-.8,.2),(.10,.10,.12)))):
        transform = graph.nodes.new('ShaderNodeVectorTransform')
        transform.vector_type = 'VECTOR'
        transform.convert_from = 'CAMERA'
        transform.convert_to = 'WORLD'
        length = math.sqrt(sum(x*x for x in direction))
        # Shader camera space points +Z into the view; the viewer's OpenGL
        # camera coordinates use +Z towards the eye.
        vec_in = transform.inputs.get('Vector') or transform.inputs[0]
        vec_in.default_value = (direction[0]/length, direction[1]/length,
                                -direction[2]/length)
        light = transform.outputs.get('Vector') or transform.outputs[0]
        ndl = graph.math('MAXIMUM', 0, graph.vector('DOT_PRODUCT', normal, light))
        diffuse_light = graph.vector('ADD', diffuse_light, graph.vector('SCALE', colour, ndl))
        if index == 0:
            halfway = graph.vector('NORMALIZE', graph.vector('ADD', view, light))
            exponent = max(record['specularity'], .0001)
            if 'gloss' in layers:
                gloss = layers['gloss'][1]
                exponent = graph.math('MULTIPLY', graph.math('MULTIPLY', gloss, gloss), exponent)
            specular_light = graph.math('MULTIPLY', graph.math('POWER',
                graph.math('MAXIMUM', .0001, graph.vector('DOT_PRODUCT', normal, halfway)), exponent),
                graph.math('MULTIPLY', graph.math('GREATER_THAN', ndl, 0), record['hdr_spec']))
    if record['unshaded']:
        diffuse_light, specular_light = (1,1,1), 0
    if 'light' in layers:diffuse_light,specular_light=graph.vector('SCALE',layers['light'][0],2),0
    diffuse, alpha = layers.get('diff', ((0,0,0), 1))
    diffuse=graph.vector('SCALE',diffuse,alpha)
    if 'decal' in layers:
        diffuse = graph.mix(diffuse, *layers['decal'])
    result = graph.vector('MULTIPLY', diffuse, diffuse_light)
    if 'spec' in layers:
        result = graph.vector('ADD', result, graph.vector('SCALE', layers['spec'][0], specular_light))
    for slot in ('emis1', 'emis2'):
        if slot in layers:
            colour, alpha = layers[slot]
            op = record.get(slot+'_op', 2)
            if op in (0,1):
                result = graph.vector('MULTIPLY', result, graph.vector('SCALE', colour, 2 if op==1 else 1))
            elif op == 3:
                result = graph.mix(result, colour, alpha)
            elif op in (4,5):
                result=graph.vector('ADD',result,graph.vector('SCALE',TEAM_COLOR,graph.math('MULTIPLY',alpha,record['hdr_emis'])))
            else:
                result = graph.vector('ADD', result, graph.vector('SCALE', colour,
                    graph.math('MULTIPLY', alpha if op==2 else 1, record['hdr_emis'])))
    if 'envi' in layers:
        env,ea=layers['envi'];mask,ma=layers.get('envi_mask',((1,1,1),1))
        if record['layers'].get('envi_mask',{}).get('channels')==1:mask=graph.vector('SCALE',mask,ma)
        mask=graph.vector('SCALE',mask,ea);ma=graph.math('MULTIPLY',ma,ea)
        if record.get('hdr_envi_diff',0)>0 or record.get('hdr_envi_spec',0)>0:
            light=graph.vector('ADD',(record.get('hdr_envi_const',1),)*3,
                graph.vector('ADD',graph.vector('SCALE',diffuse_light,record.get('hdr_envi_diff',0)),
                    (0,0,0) if not record.get('hdr_envi_spec') else graph.vector('SCALE',(1,1,1),graph.math('MULTIPLY',specular_light,record['hdr_envi_spec']))))
            env=graph.vector('MULTIPLY',env,light)
        op=record.get('envi_op',2)
        if op==3:result=graph.mix(result,env,ma)
        elif op in (0,2):result=graph.vector('MULTIPLY' if op==0 else 'ADD',result,graph.vector('MULTIPLY',env,mask))
    vertex=None
    if record.get('vertex_color') or record.get('vertex_alpha'):
        vertex=graph.nodes.new('ShaderNodeVertexColor')
        if record.get('vertex_color'):result=graph.vector('MULTIPLY',result,vertex.outputs['Color'])
    emission = graph.nodes.new('ShaderNodeEmission')
    graph.links.new(result, emission.inputs['Color'])
    output = graph.nodes.new('ShaderNodeOutputMaterial')
    opacity=vertex.outputs['Alpha'] if vertex and record.get('vertex_alpha') else 1.
    for slot in ('alpha1','alpha2'):
        if slot in layers:opacity=graph.math('MULTIPLY',opacity,layers[slot][1])
    cutout=1.
    if record.get('alpha_test_threshold',0):
        cutout=graph.math('SUBTRACT',1,graph.math('LESS_THAN',opacity,record['alpha_test_threshold']/255.))
        opacity=graph.math('MULTIPLY',opacity,cutout)
    blend=record['blend_mode']
    if blend or 'alpha1' in layers or 'alpha2' in layers:
        transparent=graph.nodes.new('ShaderNodeBsdfTransparent')
        if blend in (4,5):
            graph.put(transparent.inputs['Color'],graph.vector('SCALE',result,2 if blend==5 else 1))
            graph.links.new(transparent.outputs[0],output.inputs['Surface'])
            material.surface_render_method='BLENDED';material.use_backface_culling=not record['two_sided']
            return material
        if blend in (2,3,7):
            graph.links.new(graph.vector('SCALE',result,opacity if blend==3 else cutout),emission.inputs['Color'])
            mixer=graph.nodes.new('ShaderNodeAddShader')
            graph.links.new(transparent.outputs[0],mixer.inputs[0]);graph.links.new(emission.outputs[0],mixer.inputs[1])
        else:
            mixer=graph.nodes.new('ShaderNodeMixShader');graph.put(mixer.inputs[0],opacity)
            graph.links.new(transparent.outputs[0],mixer.inputs[1]);graph.links.new(emission.outputs[0],mixer.inputs[2])
        graph.links.new(mixer.outputs[0],output.inputs['Surface'])
        material.surface_render_method='BLENDED'
    else:graph.links.new(emission.outputs[0], output.inputs['Surface'])
    material.use_backface_culling = not record['two_sided']
    return material


def apply(armature):
    """Replace imported region surfaces, retaining originals as datablocks."""
    info = archive.info(armature) or {}
    raw = archive.load(armature)
    if not raw:
        raise ValueError('模型没有 M3 源数据')
    records = {r['index']:r for r in core_materials.read_materials(M3Document.load_bytes(raw))}
    targets = [(obj, slot) for obj in armature.children if 'sc2_m3_region' in obj
               for slot in obj.material_slots if slot.material is not None]
    replacements = {}
    try:
        for obj, slot in targets:
            old = slot.material
            index = old.get(materials.MATERIAL_INDEX_PROP)
            record = records.get(index)
            if record is None or record['type'] != 1 or record['blend_mode'] != 0:
                continue
            if old.get('sc2_m3_viewer_appearance'):
                continue
            if old not in replacements:
                replacements[old] = build(record, str(Path(info.get('path', '')).parent))
    except Exception:
        for new in replacements.values():
            bpy.data.materials.remove(new)
        raise
    for old, new in replacements.items():
        # Keep M3 material names stable on export; retain the old node graph.
        name = old.name
        old.name = name + ' [before DDS]'
        old.use_fake_user = True
        new.name = name
    for obj, slot in targets:
        if slot.material in replacements:
            slot.material = replacements[slot.material]
    return len(replacements)
