"""Texture conversion with deterministic compression and dependency validation."""
import hashlib
import json
import os
from pathlib import Path
import bpy
import numpy as np
from ..core import dds,materials as core_materials
from . import material_authoring,scene_model,archive,texture_paths
from .export_transaction import ExportTransaction, atomic

MAKE_DDS_PROP='sc2_m3_make_dds'
CACHE_DDS_PROP='sc2_m3_cache_dds'
USE_MOPAQ_PROP='sc2_m3_use_mopaq_textures'
FORMAT_PROP='sc2_m3_dds_format'
MIPS_PROP='sc2_m3_dds_mips'
PACKAGE_PROP='sc2_m3_package_textures'
PROVENANCE='sc2_m3_dds_sources'
MANIFEST='.sc2-textures.json'
COLORSPACES={'sRGB':'srgb','Non-Color':'noncolor','Linear Rec.709':'linear_rec709'}


def enabled(scene=None):
    return bool((scene or bpy.context.scene).get(MAKE_DDS_PROP,False))


def pixels(image):
    width,height=image.size
    if width<=0 or height<=0:raise ValueError(image.name+': 图像没有像素')
    data=np.empty(width*height*4,np.float32);image.pixels.foreach_get(data)
    return data.reshape(height,width,4)[::-1].copy()


def encoded(image,format='AUTO',mips=True,normal=False):
    data=pixels(image)
    if normal:format='BC3N'
    elif format=='AUTO':format='BC3' if np.any(data[...,3]<.999) else 'BC1'
    return dds.encode(data,format,mips,srgb=image.colorspace_settings.name=='sRGB' and not normal)


def write(image,path,format='RGBA8',mips=False,normal=False):
    atomic(path,encoded(image,format,mips,normal))
    return str(path)


SPECIAL_SLOT_TO_SPEC_KEY = {
    ('displacement', 'norm'): 'norm_path',
    ('displacement', 'strength'): 'strength_path',
    ('terrain', 'terrain'): 'mask_path',
    ('splatterrainbake', 'diff'): 'diff_path',
    ('splatterrainbake', 'norm'): 'norm_path',
    ('splatterrainbake', 'spec'): 'spec_path',
    ('volume', 'color'): 'color_path',
    ('volumenoise', 'color'): 'color_path',
}


def _collect_material_sources(mat, results, visited):
    from . import special_materials
    if mat is None or mat.as_pointer() in visited:
        return
    visited.add(mat.as_pointer())
    kind = special_materials.kind_of(mat)
    if kind == 'creep':
        if mat.get(special_materials.MASK):
            results.append((mat, 'creep', bpy.path.abspath(mat[special_materials.MASK]), None, None))
        return
    if kind == 'composite':
        spec = special_materials.get_spec(mat)
        for item in spec.get('sections', ()):
            if item.get('enabled', True) and item.get('material'):
                sub = bpy.data.materials.get(item['material'])
                _collect_material_sources(sub, results, visited)
        return
    if kind is not None:
        spec = special_materials.get_spec(mat)
        for (skind, slot), key in SPECIAL_SLOT_TO_SPEC_KEY.items():
            if skind != kind:
                continue
            if kind == 'terrain' and spec.get('mask_constant'):
                continue
            if kind in ('volume', 'volumenoise') and spec.get('color_constant', True):
                continue
            path = spec.get(key, '')
            if path:
                results.append((mat, slot, bpy.path.abspath(path), None, None))
        return
    tree = mat.node_tree
    if mat.get('sc2_m3_material_preview_base'):
        backup = bpy.data.materials.get(mat.get('sc2_m3_preview_backup', ''))
        tree = backup.node_tree if backup else None
    if tree:
        for slot, node in material_authoring.image_nodes(tree).items():
            if 'sc2_m3_layer_' + slot in mat:
                continue
            if node.image.filepath:
                results.append((mat, slot, bpy.path.abspath(node.image.filepath), node.image, node))
    for slot in material_authoring.SLOTS:
        spec = mat.get('sc2_m3_layer_' + slot)
        if spec and not spec.get('disabled') and not spec.get('constant') and spec.get('path'):
            results.append((mat, slot, bpy.path.abspath(spec['path']), None, None))


def sources(arm):
    """Physical sources for explicit layers and node images, before flattening paths."""
    results = []
    visited = set()
    for mat in scene_model._materials_of(scene_model.candidate_meshes(arm)):
        _collect_material_sources(mat, results, visited)
    return results


def _physical(path,arm):
    candidate=Path(path)
    if candidate.is_file():return candidate.resolve()
    model_dir=Path((archive.info(arm) or {}).get('path','')).parent
    found=core_materials.resolve_texture(path,model_dir,texture_paths.managed_paths())
    if found:return Path(found).resolve()
    raise ValueError('找不到贴图：'+path)


def convert_materials(armature,transaction=None):
    if transaction is None:
        with ExportTransaction() as transaction:
            return convert_materials(armature,transaction)
    jobs={};updates=[];scene=bpy.context.scene;resolved=[];roles={}
    for mat,slot,path,image,node in sources(armature):
        saved=json.loads(mat.get(PROVENANCE,'{}')).get(slot,{})
        managed=False
        if path.lower().endswith('.dds'):
            if os.path.normcase(os.path.abspath(path))!=os.path.normcase(saved.get('target','')):continue
            path=saved['source'];managed=True
        source=_physical(path,armature);normal=slot=='norm'
        spec=mat.get('sc2_m3_layer_'+slot,{})
        colorspace='Non-Color' if normal else (image.colorspace_settings.name if image else
            spec.get('colorspace',saved.get('colorspace','sRGB')))
        if colorspace not in COLORSPACES:raise ValueError(str(source)+': 尚不支持此色彩空间：'+str(colorspace))
        role='normal' if normal else colorspace
        resolved.append((mat,slot,image,node,source,managed,normal,colorspace,role))
        roles.setdefault(source,set()).add(role)
    for mat,slot,image,node,source,managed,normal,colorspace,role in resolved:
        # Keep the default name deterministic, independent of material iteration.
        primary=next(key for key in (*COLORSPACES,'normal') if key in roles[source])
        suffix='' if role==primary else '_'+('normal' if normal else COLORSPACES[colorspace])
        target=source.with_name(source.stem+suffix+'.dds')
        if target in jobs and jobs[target][0]!=source:raise ValueError('DDS 输出重名冲突：'+str(source)+' / '+str(jobs[target][0]))
        if target in jobs and (jobs[target][1],jobs[target][3])!=(normal,colorspace):raise ValueError(str(source)+': DDS 变体文件名冲突：'+str(target))
        # Managed DDS nodes retain their identity for retargeting, but encoding
        # always reloads the original source rather than recompressing a DDS.
        jobs[target]=(source,normal,None if managed else image,colorspace)
        updates.append((mat,slot,image,node,target,source,colorspace))
    prepared={}
    use_cache=bool(scene.get(CACHE_DDS_PROP,False))
    fmt=str(scene.get(FORMAT_PROP,'AUTO'))
    use_mips=bool(scene.get(MIPS_PROP,True))
    for target,(source,normal,image,colorspace) in jobs.items():
        stamp=target.with_suffix('.dds.sc2.json')
        old=json.loads(stamp.read_text()) if stamp.exists() else {}
        stat=source.stat()
        cache_key={'source':str(source),'source_size':stat.st_size,'source_mtime_ns':stat.st_mtime_ns,
                   'format':fmt,'mips':use_mips,'normal':bool(normal),'colorspace':colorspace}
        cached_hit=(use_cache and target.exists() and old.get('output')
                    and all(old.get(k)==v for k,v in cache_key.items())
                    and hashlib.sha256(target.read_bytes()).hexdigest()==old.get('output'))
        if cached_hit:
            data=target.read_bytes()
        else:
            temporary=None
            try:
                if image is None or normal:
                    temporary=bpy.data.images.load(str(source),check_existing=False);image=temporary
                    image.colorspace_settings.name='Non-Color' if normal else colorspace
                data=encoded(image,fmt,use_mips,normal)
            finally:
                if temporary:bpy.data.images.remove(temporary)
            if target.exists() and target.read_bytes()!=data:
                if old.get('output')!=hashlib.sha256(target.read_bytes()).hexdigest():
                    raise ValueError('DDS 已存在且不是本工具生成的版本：'+str(target))
        meta=dict(cache_key,output=hashlib.sha256(data).hexdigest())
        prepared[target]=(data,stamp,meta)
    # Validate and encode everything before replacing files or scene references.
    _restore_sources_on_failure(transaction,updates)
    for target,(data,stamp,meta) in prepared.items():
        if not target.exists() or target.read_bytes()!=data:transaction.write(target,data)
        transaction.write(stamp,json.dumps(meta,sort_keys=True).encode())
    for mat,slot,image,node,target,source,colorspace in updates:
        saved=json.loads(mat.get(PROVENANCE,'{}'));saved[slot]={'source':str(source),'target':str(target),'colorspace':colorspace}
        mat[PROVENANCE]=json.dumps(saved)
        if image:
            if node and len(roles[source])>1 and image.users>1:
                original=image;image=image.copy();image.name=original.name+' '+('Normal' if slot=='norm' else 'Color')
                node.image=image
                def restore_node(node=node,original=original,duplicate=image):
                    node.image=original
                    if duplicate.users==0:bpy.data.images.remove(duplicate)
                transaction.undo.append(restore_node)
            image.filepath=str(target);image.name=target.name
            image.colorspace_settings.name=colorspace
            image.reload()
        else:
            from . import special_materials
            kind = special_materials.kind_of(mat)
            if slot=='creep':
                mat[special_materials.MASK]=str(target)
                spec=dict(mat.get('sc2_m3_layer_creep',{}));spec['path']=str(target)
                mat['sc2_m3_layer_creep']=spec
            elif kind and (kind, slot) in SPECIAL_SLOT_TO_SPEC_KEY:
                sp = special_materials.get_spec(mat)
                sp[SPECIAL_SLOT_TO_SPEC_KEY[(kind, slot)]] = str(target)
                mat[special_materials.SPEC] = json.dumps(sp, ensure_ascii=False)
                layer_key = 'sc2_m3_layer_' + slot
                if layer_key in mat:
                    spec=dict(mat[layer_key]);spec['path']=str(target);mat[layer_key]=spec
            elif 'sc2_m3_layer_'+slot in mat:
                spec=dict(mat['sc2_m3_layer_'+slot]);spec['path']=str(target);mat['sc2_m3_layer_'+slot]=spec
            else:
                for image in bpy.data.images:
                    if os.path.normcase(bpy.path.abspath(image.filepath))==os.path.normcase(str(target)):image.reload()
    return len(prepared)


def _restore_sources_on_failure(transaction,updates):
    materials={mat for mat,slot,image,node,target,source,colorspace in updates}
    images={image for mat,slot,image,node,target,source,colorspace in updates if image}
    targets={os.path.normcase(str(target)) for mat,slot,image,node,target,source,colorspace in updates}
    images.update(image for image in bpy.data.images
                  if os.path.normcase(bpy.path.abspath(image.filepath)) in targets)
    extra_keys=['sc2_m3_creep_mask','sc2_m3_layer_creep','sc2_m3_special_spec',
                'sc2_m3_layer_strength','sc2_m3_layer_terrain','sc2_m3_layer_color']
    for mat in materials:
        values={key:(key in mat,mat[key].to_dict() if hasattr(mat.get(key),'to_dict') else mat.get(key))
                for key in [PROVENANCE]+['sc2_m3_layer_'+slot for slot in material_authoring.SLOTS]+extra_keys}
        def restore_material(mat=mat,values=values):
            for key,(exists,value) in values.items():
                if exists:mat[key]=value
                elif key in mat:del mat[key]
        transaction.undo.append(restore_material)
    for image in images:
        before=np.empty(len(image.pixels),np.float32);image.pixels.foreach_get(before)
        state=(image.filepath,image.name,image.colorspace_settings.name,before)
        def restore_image(image=image,state=state):
            path,name,colorspace,pixels_before=state
            image.filepath=path;image.name=name;image.colorspace_settings.name=colorspace
            image.reload()
            image.pixels.foreach_set(pixels_before);image.update()
        transaction.undo.append(restore_image)


def package(doc,arm,root,transaction=None):
    """Validate dependency collisions before copying; return package-relative files."""
    if transaction is None:
        with ExportTransaction() as transaction:
            return package(doc,arm,root,transaction)
    candidates={}
    for mat,slot,path,image,node in sources(arm):
        source=_physical(path,arm);key=source.name.casefold()
        if key in candidates and candidates[key].read_bytes()!=source.read_bytes():
            raise ValueError('SC2 贴图重名但内容不同：'+str(source)+' / '+str(candidates[key]))
        candidates[key]=source
    jobs={};layers=[]
    for record in core_materials.read_materials(doc):
        for spec in record['layers'].values():
            if spec['constant'] or not spec['path']:continue
            name=core_materials.texture_name(spec['path']);key=name.casefold()
            source=candidates.get(key) or _physical(spec['path'],arm)
            relative='Assets/Textures/'+name
            data=source.read_bytes()
            if key in jobs and jobs[key][1]!=data:raise ValueError('SC2 贴图名称冲突：'+name)
            if source.suffix.lower()!='.dds':raise ValueError(name+': 游戏贴图需要 DDS，请启用制作 DDS')
            jobs[key]=(relative,data)
            layers.append((spec['reference_index'],relative))
    manifest=Path(root)/MANIFEST
    managed=json.loads(manifest.read_text()) if manifest.exists() else {}
    for relative,data in jobs.values():
        target=Path(root)/relative
        if target.exists() and target.read_bytes()!=data:
            if managed.get(relative)!=hashlib.sha256(target.read_bytes()).hexdigest():
                raise ValueError('资源包中已有不同内容的同名贴图：'+str(target))
    for relative,data in jobs.values():
        transaction.write(Path(root)/relative,data);managed[relative]=hashlib.sha256(data).hexdigest()
    transaction.write(manifest,json.dumps(managed,sort_keys=True).encode())
    for index,relative in layers:doc.set_string(doc[index][0].color_bitmap,relative)
    return [relative for relative,data in jobs.values()]
