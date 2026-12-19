"""Reversible Bullet proxy preview of M3 bodies, joint frames and Simulate events.

Bullet is an authoring preview, not the game's Domino solver. Export always
temporarily mutes these constraints; the authored actions remain authoritative.
"""
import math
import json
import bpy
import bmesh
from mathutils import Matrix,Vector
from . import particle_preview,scene_model
from .convert import rot_fix_matrix,rot_fix_matrix_transpose,to_bl_matrix
from ..core import anim_sampling as sampling,animations

PROP='sc2_m3_physics_preview'
CONSTRAINT='SC2 Physics Preview'
WORLD_STATE='sc2_m3_physics_world_restore'


def clear(arm):
    for bone in arm.pose.bones:
        for constraint in list(bone.constraints):
            if constraint.name==CONSTRAINT:
                constraint.driver_remove('influence');bone.constraints.remove(constraint)
    for obj in list(bpy.data.objects):
        if obj.get(PROP)==arm.name:
            data=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
            if data and not data.users:bpy.data.meshes.remove(data)
    for scene in bpy.data.scenes:
        if WORLD_STATE not in scene or any(o.get(PROP) for o in scene.objects):continue
        state=json.loads(scene[WORLD_STATE]);world=scene.rigidbody_world
        if world:
            if state['existed']:
                world.point_cache.frame_start=state['start'];world.point_cache.frame_end=state['end']
            elif not any(o.rigid_body or o.rigid_body_constraint for o in scene.objects):
                collections=[world.collection,world.constraints]
                with bpy.context.temp_override(scene=scene):bpy.ops.rigidbody.world_remove()
                for collection in collections:
                    if collection and not collection.objects and not collection.users:bpy.data.collections.remove(collection)
        del scene[WORLD_STATE]


def simulate_time(doc,clip):
    if clip is None:return None
    times=[]
    for track in clip.tracks.values():
        if track.kind!='sdev':continue
        for time,key in zip(track.frames,track.values):
            name=animations.text_of(doc[key.name])
            if name.lower() in ('simulate','evt_simulate'):times.append(time)
    return min(times) if times else None


def dynamic(body,clip,ms,event):
    if body.simulation_type==0 or body.flags&0x80:return False
    ref=getattr(body,'unknown8de065e8',None)
    value=bool(sampling.reference_value(ref,clip,ms)) if ref is not None else False
    return value or (event is not None and ms>=event and not body.flags&0x100)


def triangle_geometry(doc,shape):
    """Decode native triangles only; the game's BVH remains untouched.

    MT16/MT32 store three vertex indices followed by adjacency metadata.
    PHSH v3 XYZ values are relative to mesh_offset (Max importer lines
    9304–9314); mesh_extent/quantization describe the BVH, not vertex scale.
    """
    version=shape.desc.version
    if version==3:
        vertices=doc[shape.mesh_vertices]
        faces=[entry for ref in (shape.mesh_faces16,shape.mesh_faces32) for entry in doc[ref]]
        fields=('unknown4c11db70','unknown2e003dc5','unknownfa325055')
        indices=[tuple(int(getattr(face,k)) for k in fields) for face in faces]
    else:raise ValueError('三角碰撞预览目前支持已验证的 PHSH v3；旧版本保留原始数据')
    points=[(v.x,v.y,v.z) for v in vertices]
    if not points or not indices:raise ValueError('三角碰撞网格没有有效顶点或三角面')
    if any(not math.isfinite(v) for point in points for v in point):raise ValueError('三角碰撞网格包含无效坐标')
    if any(i<0 or i>=len(points) for face in indices for i in face):raise ValueError('三角碰撞网格索引越界')
    matrix=to_bl_matrix(shape.matrix)
    offset=Vector((shape.mesh_offset.x,shape.mesh_offset.y,shape.mesh_offset.z))
    if not all(math.isfinite(v) for v in offset):raise ValueError('三角碰撞网格包含无效偏移')
    return [tuple(matrix@(Vector(point)+offset)) for point in points],indices


def shape_geometry(doc,shape):
    if shape.shape==5:return triangle_geometry(doc,shape)
    bm=bmesh.new()
    try:
        kind=shape.shape
        if kind==0:
            bmesh.ops.create_cube(bm,size=2)
            for v in bm.verts:v.co=Vector((v.co.x*shape.size0,v.co.y*shape.size1,v.co.z*shape.size2))
        elif kind in (1,2):
            bmesh.ops.create_uvsphere(bm,u_segments=16,v_segments=12,radius=max(.001,shape.size0))
            if kind==2:
                for v in bm.verts:v.co.z+=math.copysign(shape.size1/2,v.co.z)
        elif kind==3:bmesh.ops.create_cone(bm,cap_ends=True,cap_tris=False,segments=16,radius1=shape.size0,radius2=shape.size0,depth=shape.size1)
        elif kind==4:
            for v in doc[shape.vertices]:bm.verts.new((v.x,v.y,v.z))
            bmesh.ops.convex_hull(bm,input=list(bm.verts),use_existing_faces=False)
            unused=[v for v in bm.verts if not v.link_faces]
            if unused:bmesh.ops.delete(bm,geom=unused,context='VERTS')
        else:raise ValueError('未知碰撞形状：'+str(kind))
        bm.verts.ensure_lookup_table();bm.verts.index_update()
        matrix=to_bl_matrix(shape.matrix)
        return [tuple(matrix@v.co) for v in bm.verts],[[v.index for v in f.verts] for f in bm.faces]
    finally:bm.free()


def build(context,arm,start=None,end=None):
    from . import exporter
    doc=exporter.build_document(context,arm);bodies=list(doc[doc.model.physics_rigidbodies])
    if not bodies:raise ValueError('模型没有物理刚体')
    clip=particle_preview.current_clip(doc,arm);scene=context.scene;fps=scene.render.fps/scene.render.fps_base
    start=round(clip.start_ms*fps/1000) if start is None and clip else (scene.frame_start if start is None else start)
    end=round(clip.end_ms*fps/1000) if end is None and clip else (scene.frame_end if end is None else end)
    if end<start or end-start>2000:raise ValueError('预览范围必须为 1–2001 帧')
    names=[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]
    event=simulate_time(doc,clip);geometry=[]
    for body in bodies:
        vertices=[];faces=[];parts=[];has_triangles=False
        for shape in doc[body.physics_shape]:
            has_triangles=has_triangles or shape.shape==5
            vs,fs=shape_geometry(doc,shape);parts.append((vs,fs));offset=len(vertices);vertices.extend(vs);faces.extend([[i+offset for i in f] for f in fs])
        if not vertices:raise ValueError('物理刚体缺少有效碰撞几何')
        geometry.append((vertices,faces,parts,has_triangles))
    clear(arm);original=scene.frame_current;selected=list(context.selected_objects);active=context.view_layer.objects.active
    if WORLD_STATE not in scene:
        world=scene.rigidbody_world
        if world and world.point_cache.is_baked:raise ValueError('请先解除场景刚体缓存烘焙，再建立 M3 物理预览')
        scene[WORLD_STATE]=json.dumps({'existed':world is not None,
            'start':world.point_cache.frame_start if world else 1,'end':world.point_cache.frame_end if world else 250})
    samples=[]
    try:
        for frame in range(start,end+1):
            scene.frame_set(frame);context.view_layer.update()
            samples.append([(arm.matrix_world@arm.pose.bones[names[b.bone]].matrix@rot_fix_matrix_transpose,
                dynamic(b,clip,frame*1000/fps,event)) for b in bodies])
        scene.frame_set(start);proxies={}
        for i,(body,(vertices,faces,parts,has_triangles)) in enumerate(zip(bodies,geometry)):
            mesh=bpy.data.meshes.new('Physics '+names[body.bone]);mesh.from_pydata(vertices,[],faces);mesh.update()
            proxy=bpy.data.objects.new(mesh.name,mesh);context.scene.collection.objects.link(proxy)
            proxy[PROP]=arm.name;proxy.display_type='WIRE';proxy.hide_render=True
            with context.temp_override(object=proxy,active_object=proxy,selected_objects=[proxy],selected_editable_objects=[proxy]):bpy.ops.rigidbody.object_add()
            rigid=proxy.rigid_body;rigid.type='PASSIVE' if body.simulation_type==0 else 'ACTIVE';rigid.collision_shape='CONVEX_HULL'
            if has_triangles:
                # Bullet MESH retains concavity even for mixed triangle/primitive
                # bodies; a convex hull would bridge holes and open surfaces.
                rigid.collision_shape='MESH';rigid.mesh_source='BASE'
            rigid.mass=max(.001,body.mass);rigid.friction=max(0.,body.friction);rigid.restitution=max(0.,min(1.,body.bounce))
            rigid.linear_damping=max(0.,min(1.,body.damping_linear));rigid.angular_damping=max(0.,min(1.,body.damping_angular))
            rigid.use_margin=True;rigid.collision_margin=.001
            if len(parts)>1 and not has_triangles:
                rigid.collision_shape='COMPOUND'
                for j,(vs,fs) in enumerate(parts):
                    child_mesh=bpy.data.meshes.new(proxy.name+f' Shape {j+1}')
                    child_mesh.from_pydata(vs,[],fs);child_mesh.update()
                    child=bpy.data.objects.new(child_mesh.name,child_mesh);scene.collection.objects.link(child)
                    child[PROP]=arm.name;child.parent=proxy;child.matrix_basis=Matrix.Identity(4)
                    child.display_type='WIRE';child.hide_render=True
                    with context.temp_override(object=child,active_object=child,selected_objects=[child],selected_editable_objects=[child]):bpy.ops.rigidbody.object_add()
                    child.rigid_body.type=rigid.type;child.rigid_body.collision_shape='CONVEX_HULL'
                    child.rigid_body.use_margin=True;child.rigid_body.collision_margin=.001
                    child.rigid_body.friction=rigid.friction;child.rigid_body.restitution=rigid.restitution
            for f,values in enumerate(samples,start):
                matrix,is_dynamic=values[i];proxy.matrix_world=matrix;rigid.kinematic=not is_dynamic
                proxy.keyframe_insert('location',frame=f);proxy.keyframe_insert('rotation_euler',frame=f)
                proxy.keyframe_insert('rigid_body.kinematic',frame=f)
            proxies[body.bone]=proxy
            target=bpy.data.objects.new('Physics frame '+names[body.bone],None);scene.collection.objects.link(target)
            target[PROP]=arm.name;target.parent=proxy;target.matrix_basis=rot_fix_matrix
            constraint=arm.pose.bones[names[body.bone]].constraints.new('COPY_TRANSFORMS')
            constraint.name=CONSTRAINT;constraint.target=target
            if body.simulation_type==0:constraint.influence=0.
            else:
                driver=constraint.driver_add('influence').driver;variable=driver.variables.new();variable.name='keyed'
                variable.targets[0].id=proxy;variable.targets[0].data_path='rigid_body.kinematic';driver.expression='1-keyed'
        for joint in doc[doc.model.physics_joints]:
            if joint.bone1 not in proxies or joint.bone2 not in proxies:raise ValueError('关节缺少预览刚体')
            obj=bpy.data.objects.new('Physics joint',None);scene.collection.objects.link(obj);obj[PROP]=arm.name
            obj.matrix_world=samples[0][next(i for i,b in enumerate(bodies) if b.bone==joint.bone1)][0]@to_bl_matrix(joint.matrix1)
            with context.temp_override(object=obj,active_object=obj,selected_objects=[obj],selected_editable_objects=[obj]):bpy.ops.rigidbody.constraint_add()
            c=obj.rigid_body_constraint;c.object1=proxies[joint.bone1];c.object2=proxies[joint.bone2]
            c.type={0:'POINT',1:'HINGE',2:'GENERIC',3:'FIXED'}.get(joint.joint_type,'POINT');c.disable_collisions=not bool(joint.shape_collision_value)
            if joint.joint_type==1:c.use_limit_ang_z=bool(joint.limit_bool);c.limit_ang_z_lower=joint.limit_min;c.limit_ang_z_upper=joint.limit_max
            if joint.joint_type==2:
                for axis in 'xyz':
                    setattr(c,'use_limit_lin_'+axis,True);setattr(c,'limit_lin_'+axis+'_lower',0.);setattr(c,'limit_lin_'+axis+'_upper',0.)
                    setattr(c,'use_limit_ang_'+axis,True);setattr(c,'limit_ang_'+axis+'_lower',-joint.limit_angle);setattr(c,'limit_ang_'+axis+'_upper',joint.limit_angle)
        scene.rigidbody_world.point_cache.frame_start=start;scene.rigidbody_world.point_cache.frame_end=end
        scene.frame_set(start);return list(proxies.values())
    except Exception:
        clear(arm);scene.frame_set(original);raise
    finally:
        for obj in context.selected_objects:obj.select_set(False)
        for obj in selected:
            if obj.name in bpy.data.objects:obj.select_set(True)
        context.view_layer.objects.active=active
