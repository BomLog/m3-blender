"""Bake Principled input graphs into explicit SC2 standard layers using Cycles."""
import hashlib
import json
import re
from pathlib import Path
import bpy
from . import dds_write,material_authoring
from .export_transaction import ExportTransaction
from ..core import dds

SLOTS=('diff','spec','gloss','emis1','alpha1','norm')
MANIFEST='.sc2-baked-materials.json'


def shader_of(material):
    if not material or material.node_tree is None:raise ValueError('烘焙需要启用节点的 Principled 材质')
    if material.get('sc2_m3_material_preview_base'):
        raise ValueError('请先恢复原着色图，再烘焙 Principled 材质')
    tree=material.node_tree
    output=next((n for n in tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output),None)
    if output is None or not output.inputs['Surface'].is_linked:
        raise ValueError(material.name+': 缺少连接的 Principled 输出')
    socket=output.inputs['Surface'].links[0].from_socket
    while socket.node.type=='REROUTE' and socket.node.inputs[0].is_linked:
        socket=socket.node.inputs[0].links[0].from_socket
    shader=socket.node
    if shader.type!='BSDF_PRINCIPLED':raise ValueError(material.name+': 当前烘焙需要直接输出的 Principled BSDF')
    if output.inputs['Displacement'].is_linked:raise ValueError(material.name+': 请先将位移应用为几何，再烘焙')
    for name,default in (('Weight',1.),('Transmission Weight',0.),('Coat Weight',0.),
                         ('Sheen Weight',0.),('Subsurface Weight',0.),('Anisotropic IOR Level',0.)):
        value=shader.inputs.get(name)
        if value and (value.is_linked or abs(value.default_value-default)>1e-6):
            raise ValueError(material.name+': SC2 Standard 不支持烘焙 '+name)
    tint=shader.inputs.get('Specular Tint')
    if tint and (tint.is_linked or any(abs(v-1)>1e-6 for v in tint.default_value[:3])):
        raise ValueError(material.name+': 暂不支持 Specular Tint，请使用白色')
    return shader,output


def expression(tree,shader,slot):
    def input(name):
        socket=shader.inputs[name]
        return socket.links[0].from_socket if socket.is_linked else socket.default_value
    def put(socket,value):
        if isinstance(value,bpy.types.NodeSocket):tree.links.new(value,socket)
        else:socket.default_value=value
    def math(operation,a,b):
        node=tree.nodes.new('ShaderNodeMath');node.operation=operation
        put(node.inputs[0],a);put(node.inputs[1],b);return node.outputs[0]
    def vector(operation,a,b):
        node=tree.nodes.new('ShaderNodeVectorMath');node.operation=operation
        put(node.inputs[0],a[:3] if not isinstance(a,bpy.types.NodeSocket) else a)
        put(node.inputs['Scale'] if operation=='SCALE' else node.inputs[1],b)
        return node.outputs[0]
    def clamp(value):return math('MINIMUM',1.,math('MAXIMUM',0.,value))
    if slot=='gloss':return math('SUBTRACT',1.,clamp(input('Roughness')))
    if slot=='alpha1':return clamp(input('Alpha'))
    if slot=='emis1':return vector('SCALE',input('Emission Color'),input('Emission Strength'))
    metal=clamp(input('Metallic'));nonmetal=math('SUBTRACT',1.,metal)
    if slot=='diff':return vector('SCALE',input('Base Color'),nonmetal)
    ior=math('MAXIMUM',1.,input('IOR'))
    f0=math('POWER',math('DIVIDE',math('SUBTRACT',ior,1.),math('ADD',ior,1.)),2.)
    dielectric=math('MULTIPLY',math('MULTIPLY',f0,nonmetal),math('MULTIPLY',2.,input('Specular IOR Level')))
    combine=tree.nodes.new('ShaderNodeCombineXYZ')
    for socket in combine.inputs:put(socket,dielectric)
    return vector('ADD',vector('SCALE',input('Base Color'),metal),combine.outputs[0])


def bake(context,obj,directory,size=1024,format='AUTO',margin=8):
    """Replace only the target mesh's slots after all maps have safely committed."""
    if context.mode!='OBJECT' or obj is None or obj.type!='MESH':raise ValueError('请在物体模式选择要烘焙的网格')
    if not obj.data.uv_layers:raise ValueError('材质烘焙需要第一套 UV，且 UV 应位于 0–1 范围且不重叠')
    if size<8 or size>4096 or size&(size-1):raise ValueError('烘焙尺寸须为 8–4096 的二次幂')
    if format not in ('AUTO','RGBA8','BC1','BC3'):raise ValueError('不支持的 DDS 格式')
    if obj.data.users>1:raise ValueError('请先将共享网格数据设为独立，再烘焙材质')
    if any(m.type!='ARMATURE' and (m.show_render or m.show_viewport) for m in obj.modifiers):
        raise ValueError('请先应用非骨架修改器，再按导出几何烘焙')
    if any(not 0<=v<=1 for uv in obj.data.uv_layers[0].data for v in uv.uv):
        raise ValueError('烘焙目标的第一套 UV 必须位于 0–1 范围')
    originals=[slot.material for slot in obj.material_slots]
    if not originals or any(m is None for m in originals):raise ValueError('每个材质槽都需要有效 Principled 材质')
    for mat in originals:shader_of(mat)
    directory=Path(bpy.path.abspath(str(directory))).resolve()
    if directory.exists() and not directory.is_dir():raise ValueError('烘焙输出必须是目录')
    manifest=directory/MANIFEST
    previous=json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
    scene=None;mesh=None;target=None;temporary_materials=[];images=[];outputs=[];committed=False
    selected=list(context.selected_objects);active=context.view_layer.objects.active
    # Copy source materials twice: working graphs can be rewired, delivered graphs
    # remain editable originals with explicit SC2 layer properties.
    materials=list(dict.fromkeys(originals));delivered={}
    result={};jobs={}
    source_names={m:m.get('sc2_m3_bake_source',m.name) for m in materials}
    owner=hashlib.sha256((obj.name+'\0'+'\0'.join(source_names[m] for m in materials)).encode()).hexdigest()[:10]
    try:
        scene=bpy.data.scenes.new('SC2 Material Bake');scene.render.engine='CYCLES'
        scene.cycles.device='CPU';scene.cycles.samples=1;scene.cycles.use_denoising=False
        scene.render.bake.margin=margin;scene.render.bake.use_clear=True
        scene.render.bake.use_selected_to_active=False;scene.render.bake.normal_space='TANGENT'
        mesh=obj.data.copy();target=bpy.data.objects.new('SC2 Bake Target',mesh)
        target.matrix_world=obj.matrix_world;scene.collection.objects.link(target)
        mesh.uv_layers.active_index=0;mesh.uv_layers[0].active_render=True
        scene.view_layers[0].objects.active=target;target.select_set(True,view_layer=scene.view_layers[0])
        for mat in materials:
            delivered[mat]=mat.copy();outputs.append(delivered[mat])
            delivered[mat].name=source_names[mat]+' SC2 baked'
            delivered[mat]['sc2_m3_bake_source']=source_names[mat]
            for layer in material_authoring.SLOTS:
                key='sc2_m3_layer_'+layer
                if key in delivered[mat]:del delivered[mat][key]
            delivered[mat][material_authoring.STANDARD_PROP]={'specularity':32.,'hdr_spec':1.,'hdr_emis':1.}
        for slot in SLOTS:
            working={};targets={}
            for mat in materials:
                copy=mat.copy();temporary_materials.append(copy);working[mat]=copy
                shader,output=shader_of(copy);tree=copy.node_tree
                if slot!='norm':
                    emission=tree.nodes.new('ShaderNodeEmission')
                    value=expression(tree,shader,slot)
                    tree.links.new(value,emission.inputs['Color'])
                    tree.links.new(emission.outputs[0],output.inputs['Surface'])
                image=bpy.data.images.new('SC2 Bake '+slot,width=size,height=size,alpha=True,float_buffer=True)
                image.colorspace_settings.name='Non-Color';images.append(image);targets[mat]=image
                node=tree.nodes.new('ShaderNodeTexImage');node.image=image
                for other in tree.nodes:other.select=False
                node.select=True;tree.nodes.active=node
            mesh.materials.clear()
            for mat in originals:mesh.materials.append(working[mat])
            with context.temp_override(scene=scene,view_layer=scene.view_layers[0],object=target,
                                       active_object=target,selected_objects=[target],selected_editable_objects=[target]):
                status=bpy.ops.object.bake(type='NORMAL' if slot=='norm' else 'EMIT')
                if status!={'FINISHED'}:raise RuntimeError('Cycles 材质烘焙未完成')
            for index,mat in enumerate(materials):
                pixels=dds_write.pixels(targets[mat])
                if slot=='alpha1':
                    from .materials import BLEND_MODE_PROP
                    if BLEND_MODE_PROP not in mat:
                        delivered[mat][BLEND_MODE_PROP]=1 if (pixels[...,:3]<.999).any() else 0
                # HDR emission is factored into the Standard multiplier.
                scale=max(1.,float(pixels[...,:3].max())) if slot=='emis1' else 1.
                pixels[...,:3]/=scale
                pixels[...,3]=1.
                name=re.sub(r'[^A-Za-z0-9_-]+','_',obj.name).strip('_') or 'Model'
                path=directory/f'{name}_{owner}_{index}_{slot}.dds'
                codec='BC3N' if slot=='norm' else ('BC1' if format=='AUTO' else format)
                data=dds.encode(pixels,codec,True,srgb=slot in ('diff','spec','emis1'))
                jobs[path]=data;result.setdefault(mat,{})[slot]=str(path)
                delivered[mat]['sc2_m3_layer_'+slot]={'path':str(path),'uv_source':0,
                    'channels':3 if slot in ('gloss','alpha1') else 0,'flags':0xec}
                if slot=='emis1':
                    settings=dict(delivered[mat].get(material_authoring.STANDARD_PROP) or {})
                    settings['hdr_emis']=scale;delivered[mat][material_authoring.STANDARD_PROP]=settings
            mesh.materials.clear()
            for copy in working.values():bpy.data.materials.remove(copy);temporary_materials.remove(copy)
            for image in targets.values():bpy.data.images.remove(image);images.remove(image)
        for path,data in jobs.items():
            if path.exists() and path.read_bytes()!=data and previous.get(path.name)!=hashlib.sha256(path.read_bytes()).hexdigest():
                raise ValueError('烘焙目标已有用户文件：'+str(path))
        with ExportTransaction() as transaction:
            for path,data in jobs.items():
                transaction.write(path,data);previous[path.name]=hashlib.sha256(data).hexdigest()
            transaction.write(manifest,json.dumps(previous,indent=2).encode())
            for slot,mat in zip(obj.material_slots,originals):slot.material=delivered[mat]
        committed=True
        return [result[mat] for mat in originals]
    finally:
        if not committed:
            for slot,mat in zip(obj.material_slots,originals):slot.material=mat
        if target:bpy.data.objects.remove(target,do_unlink=True)
        if mesh:bpy.data.meshes.remove(mesh)
        if scene:bpy.data.scenes.remove(scene)
        for mat in temporary_materials:bpy.data.materials.remove(mat)
        for image in images:bpy.data.images.remove(image)
        if not committed:
            for mat in outputs:bpy.data.materials.remove(mat)
        for item in context.view_layer.objects:item.select_set(item in selected)
        context.view_layer.objects.active=active
