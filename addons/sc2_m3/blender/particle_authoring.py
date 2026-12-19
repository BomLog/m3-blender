"""Mesh/spline emitter regions, model particle paths, and auto max-particles."""
import json
import math
import bpy
from mathutils import Vector
from . import scene_model,nodes
from .convert import rot_fix_matrix_transpose
from ..core import animation_edit as edit

MESHES='sc2_m3_emitter_meshes'
SOURCE='sc2_m3_copy_source'
SPLINE='sc2_m3_emitter_spline'
MODELS='sc2_m3_particle_models'
FLAG_MODEL_PARTICLES=0x400000
FLAG_SWAP_YZ_MODELS=0x800000


def add_copy(context,source,bone):
    from . import parameter_animation as params
    if params.node_kind(source)!='particle':raise ValueError('请选择粒子源系统')
    arm=source.parent
    if bone not in arm.data.bones:raise ValueError('副本需要有效骨骼')
    obj=nodes.add(context,arm,'particle_copy',bone,name=source.name+' Instance')
    obj[SOURCE]=params.token(source)
    return obj


def bind_mesh(obj,mesh,append=False):
    if mesh not in scene_model.candidate_meshes(obj.parent):raise ValueError('发射网格必须属于当前模型')
    names=json.loads(obj.get(MESHES,'[]')) if append else []
    if mesh.name not in names:names.append(mesh.name)
    obj[MESHES]=json.dumps(names)
    from .native_nodes import set_values
    set_values(obj,{'emit_shape':7})


def bind_spline(obj,curve_obj):
    from . import parameter_animation as params
    if params.node_kind(obj)!='particle':raise ValueError('请选择粒子发射器节点')
    if curve_obj is None or curve_obj.type!='CURVE':raise ValueError('请选择有效的 Blender 曲线物体')
    obj[SPLINE]=curve_obj.name
    from .native_nodes import set_values
    set_values(obj,{'emit_shape':6})


def set_models(obj,paths,swap_yz=False):
    from . import parameter_animation as params
    from .native_nodes import values as read_values,set_values
    if params.node_kind(obj)!='particle':raise ValueError('请选择粒子发射器节点')
    cleaned=[str(p).strip() for p in paths if str(p).strip()]
    obj[MODELS]=json.dumps(cleaned,ensure_ascii=False)
    flags=int(read_values(obj).get('flags',0))
    if cleaned:
        flags|=FLAG_MODEL_PARTICLES
    else:
        flags&=~FLAG_MODEL_PARTICLES
    if swap_yz and cleaned:
        flags|=FLAG_SWAP_YZ_MODELS
    else:
        flags&=~FLAG_SWAP_YZ_MODELS
    set_values(obj,{'flags':flags})
    return cleaned


def auto_max_particles(obj):
    """Art Tools §19 Auto Max Particles: estimate upper bound from rate/lifespan/squirt."""
    from . import parameter_animation as params
    from .native_nodes import values as read_values,set_values
    if params.node_kind(obj)!='particle':raise ValueError('请选择粒子发射器节点')
    vals=read_values(obj)
    rate=max(0.0,float(vals.get('emit_rate',0.0) or 0.0))
    life=max(0.01,float(vals.get('lifespan',1.0) or 1.0))
    if vals.get('lifespan_randomize'):
        life=max(life,abs(float(vals.get('lifespan_random',life) or life)))
    burst=max(0,int(vals.get('emit_count',0) or 0))
    estimate=int(math.ceil(rate*life*1.15))+burst
    estimate=max(1,min(2000,estimate))
    set_values(obj,{'emit_max':estimate})
    return estimate


def _sample_curve_points(curve_obj,emitter_obj,arm,samples=24):
    """Sample a Blender CURVE into M3 emitter-bone local coordinates."""
    bone_name=emitter_obj.get(nodes.BONE_PROP,'') or emitter_obj.parent_bone
    bone=arm.data.bones.get(bone_name) if bone_name else None
    if bone is not None:
        basis=arm.matrix_world@bone.matrix_local@rot_fix_matrix_transpose
    else:
        basis=arm.matrix_world
    inv=basis.inverted()
    points=[]
    graph=bpy.context.evaluated_depsgraph_get()
    evaluated=curve_obj.evaluated_get(graph)
    mesh=evaluated.to_mesh()
    try:
        if len(mesh.vertices)>=2:
            verts=[inv@(curve_obj.matrix_world@v.co) for v in mesh.vertices]
            if len(verts)>samples and samples>=2:
                step=(len(verts)-1)/(samples-1)
                points=[tuple(verts[round(i*step)]) for i in range(samples)]
            else:
                points=[tuple(v) for v in verts]
    finally:
        evaluated.to_mesh_clear()
    if len(points)<2:
        for spline in curve_obj.data.splines:
            if spline.type=='BEZIER':
                raw=[inv@(curve_obj.matrix_world@p.co) for p in spline.bezier_points]
            else:
                raw=[inv@(curve_obj.matrix_world@Vector(p.co[:3])) for p in spline.points]
            points.extend(tuple(v) for v in raw)
            if len(points)>=2:break
    if len(points)<2:
        raise ValueError(curve_obj.name+': 曲线至少需要两个采样点')
    return points


def apply(doc,arm,entries):
    from . import parameter_animation as params
    copies=doc[doc.model.particle_copies]
    for obj in arm.children:
        if SOURCE not in obj:continue
        sources=[o for o in arm.children if o.get(params.TOKEN)==obj[SOURCE]]
        if len(sources)!=1 or params.node_kind(sources[0])!='particle':raise ValueError(obj.name+': 粒子源系统已删除或身份重复')
        source=entries.get(sources[0].name);entry=entries.get(obj.name)
        if source is None or entry is None:raise ValueError('粒子复制系统缺少导出记录')
        index=next(i for i,item in enumerate(copies) if item is entry)
        indices=list(doc[source.copy_indices])
        if index not in indices:edit.replace_section(doc,source,'copy_indices',content=indices+[index])
    regions={o.name:int(o[scene_model.REGION_PROP]) for o in scene_model.candidate_meshes(arm) if scene_model.REGION_PROP in o}
    for obj in arm.children:
        if MESHES in obj:
            names=json.loads(obj[MESHES])
            if not names or any(n not in regions for n in names):raise ValueError(obj.name+': 发射网格已删除或不属于模型')
            entry=entries.get(obj.name)
            if entry is None or entry.desc.history.name!='PAR_':raise ValueError('网格发射只能用于粒子节点')
            edit.replace_section(doc,entry,'emit_shape_regions',content=[regions[n] for n in names])
        if SPLINE in obj:
            curve_name=str(obj[SPLINE])
            curve_obj=bpy.data.objects.get(curve_name)
            if curve_obj is None or curve_obj.type!='CURVE':
                raise ValueError(obj.name+': 样条发射曲线不存在：'+curve_name)
            entry=entries.get(obj.name)
            if entry is None or entry.desc.history.name!='PAR_':raise ValueError('样条发射只能用于粒子节点')
            pts=_sample_curve_points(curve_obj,obj,arm)
            section=edit.replace_section(doc,entry,'emit_shape_spline')
            for x,y,z in pts:
                pt=section.content_add()
                pt.location.default.x,pt.location.default.y,pt.location.default.z=float(x),float(y),float(z)
        if MODELS in obj:
            paths=json.loads(obj[MODELS])
            entry=entries.get(obj.name)
            if entry is None or entry.desc.history.name!='PAR_':raise ValueError('模型粒子只能用于粒子节点')
            section=edit.replace_section(doc,entry,'model_paths')
            for path in paths:
                item=section.content_add()
                doc.section_for_reference(item,'path').content_from_string(str(path))
            if paths:
                entry.flags|=FLAG_MODEL_PARTICLES
            else:
                entry.flags&=~FLAG_MODEL_PARTICLES


def sampler(arm,indices):
    cache={}
    def refresh():
        scene=bpy.context.scene;frame=scene.frame_current_final
        objects=[o for o in scene_model.candidate_meshes(arm) if o.get(scene_model.REGION_PROP) in indices]
        signature=(frame,[(o.name,tuple(v for row in o.matrix_world for v in row),
            tuple(tuple(v.co) for v in o.data.vertices),
            tuple(tuple(c.color) for c in o.data.color_attributes.active_color.data) if o.data.color_attributes.active_color else ()) for o in objects])
        if cache.get('signature')!=signature:
            triangles=[];weights=[];graph=bpy.context.evaluated_depsgraph_get()
            for obj in scene_model.candidate_meshes(arm):
                if obj.get(scene_model.REGION_PROP) not in indices:continue
                evaluated=obj.evaluated_get(graph);mesh=evaluated.to_mesh()
                try:
                    mesh.calc_loop_triangles();color=mesh.color_attributes.active_color
                    for tri in mesh.loop_triangles:
                        points=[obj.matrix_world@mesh.vertices[i].co for i in tri.vertices]
                        normal=(points[1]-points[0]).cross(points[2]-points[0]);area=normal.length/2
                        red=[max(0.,color.data[loop if color.domain=='CORNER' else vertex].color[0]) if color else 1.
                             for vertex,loop in zip(tri.vertices,tri.loops)]
                        weight=area*sum(red)/3
                        if weight>0:triangles.append((points,normal.normalized(),red));weights.append(weight)
                finally:evaluated.to_mesh_clear()
            cache.update(signature=signature,triangles=triangles,weights=weights,frame=frame)
    def sample(rng):
        if cache.get('frame')!=bpy.context.scene.frame_current_final:refresh()
        if not cache['triangles']:return None
        points,normal,red=rng.choices(cache['triangles'],cache['weights'])[0]
        corner=rng.choices(range(3),red)[0]
        values=[rng.gammavariate(2 if i==corner else 1,1) for i in range(3)]
        total=sum(values);position=sum((p*(w/total) for p,w in zip(points,values)),points[0]*0)
        return tuple(position),tuple(normal)
    sample.refresh=refresh
    return sample


def configure_simulator(simulator,arm,doc):
    for emitter in simulator.emitters:
        entry=doc[doc.model.particle_systems][emitter.record.get('source_index',emitter.record['index'])]
        if entry.emit_shape==7 and hasattr(entry,'emit_shape_regions'):
            emitter.mesh_sampler=sampler(arm,set(doc[entry.emit_shape_regions]))
        elif entry.emit_shape==6 and hasattr(entry,'emit_shape_spline') and entry.emit_shape_spline.entries:
            emitter.spline_points=[(p.location.default.x,p.location.default.y,p.location.default.z)
                                   for p in doc[entry.emit_shape_spline]]
