"""Current Standard material settings and sampled animation in viewport/render."""
import json
from pathlib import Path
import bpy
from bpy.app.handlers import persistent
from . import archive,animations,scene_model,material_authoring,viewer_materials
from ..core import materials as core_materials,animations as core_anim,anim_sampling

ENABLED='sc2_m3_material_preview'
BASE='sc2_m3_material_preview_base'
_cache={}
_busy=False


def _plain(value):
    if hasattr(value,'to_dict'):value=value.to_dict()
    if hasattr(value,'to_list'):value=value.to_list()
    if isinstance(value,dict):return {k:_plain(v) for k,v in value.items() if not k.endswith('_ref')}
    if isinstance(value,(list,tuple)):return [_plain(v) for v in value]
    return value


def enable(arm):
    mats=scene_model._materials_of(scene_model.candidate_meshes(arm))
    from . import special_materials
    for mat in mats:
        if special_materials.is_special(mat):continue
        if BASE not in mat:
            record=material_authoring.editable_record(mat,arm)
            serialized=json.dumps(_plain(record))
            backup=mat.copy();backup.name=mat.name+' [before live preview]';backup.use_fake_user=True
            mat[BASE]=serialized
            mat['sc2_m3_preview_backup']=backup.name
    arm[ENABLED]=True
    register()
    refresh(arm,force=True)


def disable(arm):
    arm[ENABLED]=False
    # Preserve all authored properties when restoring the original node graph.
    for mat in scene_model._materials_of(scene_model.candidate_meshes(arm)):
        if BASE not in mat:continue
        backup=bpy.data.materials.get(mat.get('sc2_m3_preview_backup',''))
        if backup is None:raise ValueError(mat.name+': 预览前材质副本已删除')
        for key in mat.keys():
            if key.startswith('sc2_m3_') and key not in (BASE,'sc2_m3_preview_backup','sc2_m3_viewer_appearance'):
                backup[key]=mat[key]
        name=mat.name
        # ID remapping includes parameter-binding RNA pointers and all shared
        # material slots. Swapping mesh slots alone leaves animation on an orphan.
        mat.user_remap(backup)
        bpy.data.materials.remove(mat)
        backup.name=name;backup.use_fake_user=False
    _cache.pop(arm.as_pointer(),None)


def refresh(arm,force=False):
    global _busy
    if _busy or not arm.get(ENABLED):return False
    _busy=True
    try:
        from .preview_inputs import signature
        from . import exporter,parameter_animation
        key=arm.as_pointer();sig=signature(arm)
        previous=_cache.get(key)
        if force or previous is None or previous[0]!=sig:
            doc=exporter.build_document(bpy.context,arm)
            _cache[key]=(signature(arm),doc,{})
        _,doc,rendered=_cache[key]
        action=arm.animation_data.action if arm.animation_data else None
        name=action.get(animations.CLIP_PROP) if action else None
        clip=next((c for c in core_anim.read_clips(doc) if c.name==name),None)
        ms=bpy.context.scene.frame_current_final*1000/(bpy.context.scene.render.fps/bpy.context.scene.render.fps_base)
        if clip:
            ms=(clip.start_ms+(ms-clip.start_ms)%(clip.end_ms-clip.start_ms)
                if not clip.flags&1 and ms>clip.end_ms else max(clip.start_ms,min(ms,clip.end_ms)))
        model_dir=str(Path((archive.info(arm) or {}).get('path','')).parent)
        from . import dds_write
        physical={(mat.as_pointer(),slot):path for mat,slot,path,_image,_node in dds_write.sources(arm)}
        for record in core_materials.read_materials(doc):
            if record['type']!=1:continue
            from . import materials
            mat=materials._find_material(record,arm)
            if mat is None or BASE not in mat:continue
            standard,_=materials._material_record_section(doc,record)
            users=[obj for obj in scene_model.candidate_meshes(arm) if mat in list(obj.data.materials)]
            for slot,layer in record['layers'].items():
                source=physical.get((mat.as_pointer(),slot))
                if source and not layer['constant']:layer['path']=source
                channel={0:0,1:1,6:0,9:2,10:3}.get(layer['uv_source'])
                if channel is not None and not layer['constant']:
                    names={obj.data.uv_layers[channel].name for obj in users if len(obj.data.uv_layers)>channel}
                    if len(names)>1:raise ValueError(mat.name+': 共用材质的网格需要统一第 '+str(channel+1)+' 套 UV 名称')
                    if names:layer['uv_name']=next(iter(names))
                entry=doc[getattr(standard,'layer_'+slot)][0]
                for field,target in (('color_value','color'),('color_multiply','rgb_multiply'),
                    ('color_add','rgb_add'),('color_brightness','alpha'),('uv_offset','uv_offset'),
                    ('uv_tiling','uv_tiling'),('uv_angle','uv_angle'),('uv_flipbook_frame','flipbook_frame'),
                    ('uv_triplanar_offset','uv_triplanar_offset'),('uv_triplanar_scale','uv_triplanar_scale')):
                    ref=getattr(entry,field,None)
                    if ref is None:continue
                    if field=='color_brightness' and not ref.header.flags&2 and ref.default==ref.null:continue
                    value=anim_sampling.reference_value(ref,clip,ms)
                    if field=='color_value':value=anim_sampling.as_rgba(value)
                    elif field in ('uv_offset','uv_tiling'):value=anim_sampling.as_vec(value,2)
                    elif field in ('uv_angle','uv_triplanar_offset','uv_triplanar_scale'):value=anim_sampling.as_vec(value,3)
                    else:value=anim_sampling.as_float(value,0.)
                    layer[target]=value
                for field in ('fresnel_type','fresnel_exponent','fresnel_min','fresnel_max_offset'):
                    layer[field]=getattr(entry,field,0)
            current=repr(_plain(record))
            if rendered.get(mat.name)!=current:
                viewer_materials.build(record,model_dir,target=mat)
                rendered[mat.name]=current
        arm['sc2_m3_material_preview_error']=''
        return True
    except Exception as error:
        arm['sc2_m3_material_preview_error']=str(error)
        if force:raise
        return False
    finally:_busy=False


@persistent
def frame_update(scene=None,depsgraph=None):
    if _busy:return
    objects=getattr(bpy.data,'objects',None)
    if objects is None or getattr(bpy.context,'scene',None) is None:return
    for obj in list(objects):
        if obj.type=='ARMATURE' and obj.get(ENABLED):refresh(obj)


def tick():
    frame_update()
    return .35


@persistent
def load_update(_=None):
    _cache.clear()
    register()


def register():
    if frame_update not in bpy.app.handlers.frame_change_post:bpy.app.handlers.frame_change_post.append(frame_update)
    if load_update not in bpy.app.handlers.load_post:bpy.app.handlers.load_post.append(load_update)
    if not bpy.app.timers.is_registered(tick):bpy.app.timers.register(tick,first_interval=.35)


def unregister():
    if frame_update in bpy.app.handlers.frame_change_post:bpy.app.handlers.frame_change_post.remove(frame_update)
    if load_update in bpy.app.handlers.load_post:bpy.app.handlers.load_post.remove(load_update)
    if bpy.app.timers.is_registered(tick):bpy.app.timers.unregister(tick)
    _cache.clear()
