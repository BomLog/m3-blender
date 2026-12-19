"""Sample authored M3 lights/cameras and clip projectors against actual surfaces."""
import math
import random
from pathlib import Path
import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix,Vector,Euler
from . import nodes,parameter_animation,particle_preview,scene_model,archive,viewer_materials
from ..core import anim_sampling as sampling,materials

ENABLED='sc2_m3_node_preview'
PREVIEW='sc2_m3_projected_preview'
_cache={}
_busy=False


def sampled(entry,field,clip,ms):
    value=getattr(entry,field)
    return sampling.reference_value(value,clip,ms) if hasattr(value,'default') else value


def clip_polygon(vertices,planes):
    """Sutherland–Hodgman clipping in projector space (including frustum)."""
    for normal,offset in planes:
        output=[]
        if not vertices:break
        a=vertices[-1];da=normal.dot(a)+offset
        for b in vertices:
            db=normal.dot(b)+offset
            if (da>=0)!=(db>=0):output.append(a+(b-a)*(da/(da-db)))
            if db>=0:output.append(b)
            a,da=b,db
        vertices=output
    return vertices


def projection_volume(entry,clip,ms):
    val=lambda f:float(sampled(entry,f,clip,ms))
    if entry.projection_type==1:
        near,far=max(.001,val('near')),val('far');y=math.tan(val('field_of_view')/2);x=y*val('aspect_ratio')
        if far<=near or min(x,y)<=0:raise ValueError('投影视锥范围无效')
        planes=[((1,0,x),0),((-1,0,x),0),((0,1,y),0),((0,-1,y),0),((0,0,1),-near),((0,0,-1),far)]
        uv=lambda p:(.5+p.x/(2*x*max(.001,p.z)),.5+p.y/(2*y*max(.001,p.z)))
    else:
        low=[val('box_offset_'+s) for s in ('x_left','y_front','z_bottom')]
        high=[val('box_offset_'+s) for s in ('x_right','y_back','z_top')]
        if any(b<=a for a,b in zip(low,high)):raise ValueError('投影盒体每轴上界必须大于下界')
        planes=[]
        for axis in range(3):
            n=[0,0,0];n[axis]=1;planes.append((n,-low[axis]));planes.append(([-v for v in n],high[axis]))
        near,far=low[2],high[2]
        uv=lambda p:((p.x-low[0])/(high[0]-low[0]),(p.y-low[1])/(high[1]-low[1]))
    return [(Vector(n),d) for n,d in planes],uv,near,far


def projection_birth(entry,clip,ms):
    """Replay Alive transitions, independent of playback/scrubbing order."""
    start=getattr(clip,'start_ms',0)
    if ms<start:return None,None
    active=bool(sampled(entry,'active',clip,start))
    birth=start if active else None;off=None
    track=clip.tracks.get(entry.active.header.id) if clip else None
    if track:
        for time,value in zip(track.frames,track.values):
            if time<=start:continue
            if time>ms:break
            state=bool(value)
            if state!=active:
                if state:birth=time;off=None
                else:off=time
                active=state
    return birth,off


def projection_alpha(entry,clip,ms):
    birth,off=projection_birth(entry,clip,ms)
    if birth is None:return 0.
    # Sample ranges once per birth. Deterministic preview randomness makes
    # jumping backward and rendering individual frames agree with playback.
    rng=random.Random((int(entry.bone)<<32)^round(birth))
    durations=[]
    for phase in ('attack','hold','decay'):
        low=max(0.,float(getattr(entry,'lifetime_'+phase)))
        high=max(0.,float(getattr(entry,'lifetime_'+phase+'_to')))
        durations.append(rng.uniform(low,high) if high>low else low)
    attack,hold,decay=durations
    a,m,z=[float(getattr(entry,'alpha_'+s)) for s in ('init','mid','end')]
    seconds=(ms-birth)/1000
    decay_start=attack+hold
    if off is not None:decay_start=min(decay_start,max(0.,(off-birth)/1000))
    if seconds<decay_start:
        return a+(m-a)*seconds/attack if seconds<attack else m
    initial=a+(m-a)*decay_start/attack if decay_start<attack else m
    t=seconds-decay_start
    return initial+(z-initial)*t/decay if decay>0 and t<decay else 0.


def projection_world(entry,world,doc,clip,ms):
    if not entry.flags&1 or clip is None:return world
    birth,_=projection_birth(entry,clip,ms)
    if birth is None:return world
    from .spline_dynamics import MatrixTimeline
    timeline=MatrixTimeline(doc,clip,{entry.bone:world},ms)
    return timeline.at(birth)[entry.bone]


def projection_depth_alpha(entry,depth,near,far):
    # PROJ.splatAtt stores 1/(1-startFraction); confirmed by the Max importer.
    factor=float(entry.attenuation_distance)
    if factor<=0:return 1.
    return max(0.,min(1.,factor*(far-depth)/max(1e-9,far-near)))


def projected_geometry(context,entry,world,clip,ms):
    planes,uv,near,far=projection_volume(entry,clip,ms)
    offset=Vector(sampling.as_vec(sampled(entry,'offset',clip,ms),3))
    angles=[float(sampled(entry,k,clip,ms)) for k in ('pitch','yaw','roll')]
    matrix=world@Matrix.Translation(offset)@Euler(angles).to_matrix().to_4x4();inverse=matrix.inverted()
    vertices=[];faces=[];uvs=[];colors=[];alpha=projection_alpha(entry,clip,ms)
    if alpha<=0:return vertices,faces,uvs,colors
    graph=context.evaluated_depsgraph_get()
    for obj in context.scene.objects:
        if obj.type!='MESH' or obj.get(PREVIEW) or obj.get('sc2_m3_behavior') or obj.get('sc2_m3_spline_geometry') or obj.get('sc2_m3_volume_kind'):continue
        evaluated=obj.evaluated_get(graph);mesh=evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles();transform=inverse@obj.matrix_world
            for triangle in mesh.loop_triangles:
                mat=obj.material_slots[triangle.material_index].material if triangle.material_index<len(obj.material_slots) else None
                if mat is None or not int(mat.get('sc2_m3_flags',0))&0x200000:continue
                polygon=clip_polygon([transform@mesh.vertices[i].co for i in triangle.vertices],planes)
                if len(polygon)<3:continue
                start=len(vertices)
                normal=(matrix.to_3x3()@(polygon[1]-polygon[0]).cross(polygon[2]-polygon[0])).normalized()
                vertices.extend(tuple(matrix@p+normal*.0005) for p in polygon)
                faces.append(tuple(range(start,start+len(polygon))))
                for p in polygon:
                    coord=uv(p);uvs.append(coord)
                    edge=max(0.,min(*coord,1-coord[0],1-coord[1]))
                    falloff=max(0.,float(sampled(entry,'falloff',clip,ms)))
                    fade=min(1.,edge/falloff) if falloff>0 else 1.
                    fade*=projection_depth_alpha(entry,p.z,near,far)
                    colors.append((1.,1.,1.,max(0.,min(1.,alpha*fade))))
        finally:evaluated.to_mesh_clear()
    return vertices,faces,uvs,colors


def clear(arm):
    for obj in list(bpy.data.objects):
        if obj.get(PREVIEW)==arm.name:
            mesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
            if not mesh.users:bpy.data.meshes.remove(mesh)


def refresh(arm,force=False):
    global _busy
    if _busy or not arm.get(ENABLED):return False
    _busy=True
    try:
        from . import exporter,preview_inputs
        sig=preview_inputs.signature(arm);key=arm.as_pointer()
        if force or key not in _cache or _cache[key][0]!=sig:
            doc=exporter.build_document(bpy.context,arm);_cache[key]=(preview_inputs.signature(arm),doc)
        doc=_cache[key][1];clip=particle_preview.current_clip(doc,arm)
        scene=bpy.context.scene;ms=scene.frame_current_final*1000*scene.render.fps_base/scene.render.fps
        projections=[]
        for name,entry in doc.scene_nodes.items():
            obj=bpy.data.objects.get(name)
            if obj is None:continue
            kind=parameter_animation.node_kind(obj);val=lambda field:sampled(entry,field,clip,ms)
            if kind=='camera' and obj.type=='CAMERA':
                data=obj.data;data.sensor_fit='VERTICAL' if entry.use_vertical_fov else 'HORIZONTAL'
                data.angle=max(.01,min(math.pi-.01,float(val('field_of_view'))))
                data.clip_start=max(.001,float(val('near_clip')));data.clip_end=max(data.clip_start+.01,float(val('far_clip')))
                amount=max(0.,min(1.,float(val('depth_of_field'))));data.dof.use_dof=amount>0
                data.dof.focus_distance=max(.001,float(val('focal_depth')))
                data.dof.aperture_fstop=max(.1,2.8/max(.01,amount))
            elif kind=='light' and obj.type=='LIGHT':
                data=obj.data;data.type={0:'SUN',1:'POINT',2:'SPOT'}.get(entry.shape,'POINT')
                data.color=sampling.as_vec(val('color'),3);data.energy=max(0.,float(val('intensity')))*(1 if entry.shape==0 else 40)
                data.use_shadow=bool(entry.flags&1);data.specular_factor=max(0.,float(val('spec_intensity'))) if entry.flags&2 else 0.
                if data.type!='SUN':
                    data.use_custom_distance=True;data.cutoff_distance=max(.001,float(val('attenuation_far')))
                if data.type=='SPOT':
                    outer=max(.01,min(math.pi,float(val('falloff'))));inner=max(0.,min(outer,float(val('hotspot'))))
                    data.spot_size=outer;data.spot_blend=1-inner/outer
            elif kind=='projection':
                from . import effect_transforms
                if obj.get(effect_transforms.ENABLED):world=effect_transforms.preview_matrix(obj,arm)
                else:
                    from .convert import rot_fix_matrix_transpose
                    world=arm.matrix_world@arm.pose.bones[obj.parent_bone].matrix@rot_fix_matrix_transpose
                world=projection_world(entry,world,doc,clip,ms)
                projections.append((obj,entry,projected_geometry(bpy.context,entry,world,clip,ms)))
        clear(arm)
        records=materials.read_materials(doc);model_dir=str(Path((archive.info(arm) or {}).get('path','')).parent)
        for source,entry,(verts,faces,uvs,colors) in projections:
            if not faces:continue
            mesh=bpy.data.meshes.new('Splat '+source.name);mesh.from_pydata(verts,[],faces);mesh.update()
            mesh.uv_layers.new(name='uv0').data.foreach_set('uv',[c for p in uvs for c in p])
            mesh.color_attributes.new(name='Col',type='FLOAT_COLOR',domain='CORNER').data.foreach_set('color',[c for p in colors for c in p])
            obj=bpy.data.objects.new(mesh.name,mesh);bpy.context.scene.collection.objects.link(obj);obj[PREVIEW]=arm.name
            if entry.material_reference_index<len(records):
                record=dict(records[entry.material_reference_index])
                # Decal lifetime and edge alpha also apply to an opaque source.
                if record.get('blend_mode',0)==0:record['blend_mode']=1
                record['vertex_color']=True;record['vertex_alpha']=True
                name='SC2 Splat '+source.name;mat=bpy.data.materials.get(name) or bpy.data.materials.new(name)
                viewer_materials.build(record,model_dir,target=mat);mesh.materials.append(mat)
        arm['sc2_m3_node_preview_error']='';return True
    except Exception as error:
        arm['sc2_m3_node_preview_error']=str(error)
        if force:raise
        return False
    finally:_busy=False


@persistent
def update(scene=None,*args):
    objects=getattr(bpy.data,'objects',None)
    if objects is None or getattr(bpy.context,'scene',None) is None:return
    for obj in list(objects):
        if obj.type=='ARMATURE' and obj.get(ENABLED):refresh(obj)


def tick():
    update();return .35


@persistent
def load(_=None):
    _cache.clear();register()


def register():
    for handlers,callback in ((bpy.app.handlers.frame_change_post,update),(bpy.app.handlers.load_post,load),(bpy.app.handlers.render_pre,update)):
        if callback not in handlers:handlers.append(callback)
    if not bpy.app.timers.is_registered(tick):bpy.app.timers.register(tick,first_interval=.35)


def unregister():
    for handlers,callback in ((bpy.app.handlers.frame_change_post,update),(bpy.app.handlers.load_post,load),(bpy.app.handlers.render_pre,update)):
        if callback in handlers:handlers.remove(callback)
    if bpy.app.timers.is_registered(tick):bpy.app.timers.unregister(tick)
    _cache.clear()
