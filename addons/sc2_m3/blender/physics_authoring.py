"""Collision geometry and explicit two-body joint reference frames."""
import json
import math
import bpy
import bmesh
from mathutils import Matrix,Vector
from . import nodes
from .convert import rot_fix_matrix,rot_fix_matrix_transpose
from ..core import animation_edit as edit,animations
from ..core.model_builder import _write_matrix

GEOMETRY='sc2_m3_collision_geometry'
FRAMES='sc2_m3_joint_frames'
BONES='sc2_m3_joint_bones'


def pick_mesh(obj,source,append=False,index=None):
    if source is None or source.type!='MESH':raise ValueError('请选择有效的碰撞源网格')
    from . import physics_shapes as shapes
    managed=shapes.SHAPES in obj
    if managed:
        index=int(obj.get(shapes.ACTIVE,0)) if index is None else index
        items=shapes.records(obj)
        if not 0<=index<len(items):raise ValueError('碰撞形状索引失效')
        record=items[index]
        if record['shape']!=4:raise ValueError('请先选择凸包形状；三角网格保留原始 BVH')
    bpy.context.view_layer.update()
    world=shapes.world_matrix(obj,record) if managed else obj.matrix_world
    transform=world.inverted()@source.matrix_world
    evaluated=source.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=evaluated.to_mesh()
    try:
        data=(shape_data(obj,index) if managed else json.loads(obj.get(GEOMETRY,'{"vertices":[],"faces":[]}'))) if append else {'vertices':[],'faces':[]}
        offset=len(data['vertices'])
        data['vertices'].extend(tuple(transform@v.co) for v in mesh.vertices)
        data['faces'].extend([i+offset for i in p.vertices] for p in mesh.polygons)
        if len(data['vertices'])<4 or not data['faces']:raise ValueError('碰撞网格需要至少四个顶点和有效表面')
    finally:evaluated.to_mesh_clear()
    if managed:
        convex(data,float(obj.get('sc2_m3_convex_angle',.001)),int(obj.get('sc2_m3_convex_max',255)))
        shapes.edit(obj,index,geometry=data)
    else:obj[GEOMETRY]=json.dumps(data)


def convex(data,angle=.001,max_vertices=255):
    bm=bmesh.new()
    try:
        for co in data['vertices']:
            if not all(math.isfinite(x) for x in co):raise ValueError('碰撞网格含无效坐标')
            bm.verts.new(co)
        bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-6)
        result=bmesh.ops.convex_hull(bm,input=list(bm.verts),use_existing_faces=False)
        unused=[v for v in bm.verts if not v.link_faces]
        if unused:bmesh.ops.delete(bm,geom=unused,context='VERTS')
        bmesh.ops.dissolve_limit(bm,angle_limit=max(0.,angle),verts=list(bm.verts),edges=list(bm.edges))
        bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.normal_update()
        bm.verts.ensure_lookup_table();bm.verts.index_update();bm.faces.ensure_lookup_table()
        if not bm.faces or any(not e.is_manifold for e in bm.edges) or abs(bm.calc_volume())<1e-8:
            raise ValueError('凸包必须是有体积的闭合网格，不能共面')
        if len(bm.verts)>min(255,max_vertices) or len(bm.faces)>255 or sum(len(f.verts) for f in bm.faces)>255:
            raise ValueError('凸包超过单字节拓扑限制，请简化网格或增大合并平面角度')
        vertices=[tuple(v.co) for v in bm.verts]
        faces=[[v.index for v in f.verts] for f in bm.faces]
        return vertices,faces
    finally:bm.free()


def write_convex(doc,shape,vertices,faces):
    """PHSH/DMSE half edges: paired twins, per-face successors and first loops.

    Layout, plane sign, volume, surface area and centroid independently checked
    against the CASC protoss_base_pads_death_04 asset (PHSH v3).
    """
    verts=edit.replace_section(doc,shape,'vertices');planes=edit.replace_section(doc,shape,'plane_equations')
    loops=edit.replace_section(doc,shape,'loops');polygons=edit.replace_section(doc,shape,'polygons')
    vectors=[Vector(v) for v in vertices]
    for v in vectors:
        entry=verts.content_add();entry.x,entry.y,entry.z=v
    halfedges={};paired={}
    for polygon,face in enumerate(faces):
        for a,b in zip(face,face[1:]+face[:1]):
            if (a,b) in halfedges:raise ValueError('碰撞凸包包含重复或反向表面')
            halfedges[a,b]=polygon
    for a,b in halfedges:
        if (a,b) in paired:continue
        if (b,a) not in halfedges:raise ValueError('凸包拓扑必须闭合')
        for i,(x,y) in enumerate(((a,b),(b,a))):
            paired[x,y]=len(loops);entry=loops.content_add()
            entry.unknown00=1 if i==0 else 255;entry.vertex=x;entry.polygon=halfedges[x,y]
    volume=area=0.;centroid=Vector((0,0,0))
    for polygon,face in enumerate(faces):
        a,b,c=[vectors[i] for i in face[:3]];normal=(b-a).cross(c-a).normalized()
        plane=planes.content_add();plane.x,plane.y,plane.z=normal;plane.w=normal.dot(a)
        polygons.content.append(paired[face[0],face[1]])
        for i,x in enumerate(face):
            y=face[(i+1)%len(face)];z=face[(i+2)%len(face)]
            loops[paired[x,y]].loop=paired[y,z]
        for i in range(1,len(face)-1):
            b,c=vectors[face[i]],vectors[face[i+1]]
            tetra=a.dot(b.cross(c))/6;volume+=tetra;centroid+=(a+b+c)*(tetra/4)
            area+=(b-a).cross(c-a).length/2
    if volume<=1e-8:raise ValueError('凸包面朝向或体积无效')
    shape.vertices_count=len(verts);shape.polygons_count=len(planes);shape.loops_count=len(loops)
    shape.polygons_center.x,shape.polygons_center.y,shape.polygons_center.z=centroid/volume
    shape.unknown8d41b3f8=volume;shape.unknown56fece2=area
    shape.size0=shape.size1=shape.size2=0.


def write_geometry(doc,shape,obj):
    raw=obj.get(GEOMETRY)
    if not raw:raise ValueError(obj.name+': 凸包需要先拾取碰撞网格')
    vertices,faces=convex(json.loads(raw),float(obj.get('sc2_m3_convex_angle',.001)),int(obj.get('sc2_m3_convex_max',255)))
    write_convex(doc,shape,vertices,faces)


def bind_joint(obj,bone1,bone2,world1=None,world2=None):
    arm=obj.parent
    if bone1==bone2 or any(name not in arm.data.bones for name in (bone1,bone2)):
        raise ValueError('关节需要两根不同的有效骨骼')
    bpy.context.view_layer.update()
    anchor=obj.matrix_world.copy()
    frames=[]
    for bone,world in zip((bone1,bone2),(world1,world2)):
        basis=arm.matrix_world@arm.pose.bones[bone].matrix@rot_fix_matrix_transpose
        local=basis.inverted()@(world if world is not None else anchor)
        if any(abs(s-1)>1e-4 for s in local.to_scale()):raise ValueError('关节参考坐标系不允许缩放')
        frames.append([float(x) for row in local for x in row])
    obj[BONES]=json.dumps([bone1,bone2]);obj[FRAMES]=json.dumps(frames)


def align_joint(obj, action):
    """Apply one of the 7 Art Tools §18 Physics Joint axis/alignment operations."""
    arm = obj.parent
    if arm is None or arm.type != 'ARMATURE':
        raise ValueError('请选择属于 M3 骨架的物理关节节点')
    if BONES in obj:
        bone1, bone2 = json.loads(obj[BONES])
    else:
        vals = dict(obj.get(nodes.VALUE_PROP) or {})
        vals.update(dict(obj.get('sc2_m3_native_values') or {}))
        names = [b.name for b in arm.data.bones]
        b1 = int(vals.get('bone1', 0)); b2 = int(vals.get('bone2', min(1, len(names) - 1)))
        if not (0 <= b1 < len(names) and 0 <= b2 < len(names)) or b1 == b2:
            raise ValueError('请先绑定关节的两根不同骨骼')
        bone1, bone2 = names[b1], names[b2]
    bpy.context.view_layer.update()
    def _bone_world(name):
        return arm.matrix_world @ arm.pose.bones[name].matrix @ rot_fix_matrix_transpose

    cur = obj.matrix_world.copy()
    loc, rot, _scale = cur.decompose()
    if action == 'RESET_AXIS':
        new_world = Matrix.Translation(loc)
    elif action == 'ALIGN_POS_BONE1':
        new_world = Matrix.Translation(_bone_world(bone1).translation) @ rot.to_matrix().to_4x4()
    elif action == 'ALIGN_POS_BONE2':
        new_world = Matrix.Translation(_bone_world(bone2).translation) @ rot.to_matrix().to_4x4()
    elif action == 'ALIGN_ROT_BONE1':
        new_world = Matrix.Translation(loc) @ _bone_world(bone1).to_quaternion().to_matrix().to_4x4()
    elif action == 'ALIGN_ROT_BONE2':
        new_world = Matrix.Translation(loc) @ _bone_world(bone2).to_quaternion().to_matrix().to_4x4()
    elif action == 'ROTATE_FWD_90':
        new_world = cur @ Matrix.Rotation(math.pi * 0.5, 4, 'Z')
    elif action == 'ROTATE_UP_90':
        new_world = cur @ Matrix.Rotation(math.pi * 0.5, 4, 'Y')
    else:
        raise ValueError('未知关节对齐操作：' + str(action))
    obj.matrix_world = new_world
    bind_joint(obj, bone1, bone2, new_world, new_world)
    return bone1, bone2


def write_joint(doc,entry,obj):
    names=[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]
    values=dict(obj.get(nodes.VALUE_PROP) or {});values.update(dict(obj.get('sc2_m3_native_values') or {}))
    if BONES in obj:selected=json.loads(obj[BONES])
    else:
        indices=[int(values.get('bone1',entry.bone1)),int(values.get('bone2',entry.bone2))]
        if any(i<0 or i>=len(names) for i in indices):raise ValueError(obj.name+': 关节骨骼索引无效')
        selected=[names[i] for i in indices]
    if selected[0]==selected[1] or any(name not in names for name in selected):raise ValueError(obj.name+': 关节需要两根不同的有效骨骼')
    bodies={body.bone for body in nodes._section(doc,'physics')}
    indices=[names.index(name) for name in selected]
    if any(i not in bodies for i in indices):raise ValueError(obj.name+': 关节两端骨骼都需要物理刚体')
    entry.bone1,entry.bone2=indices
    if FRAMES in obj:
        frames=[Matrix([values[i:i+4] for i in range(0,16,4)]) for values in json.loads(obj[FRAMES])]
    else:
        from .volume_authoring import local_matrix
        parent=obj.parent.data.bones.get(obj.parent_bone)
        anchor=(parent.matrix_local@rot_fix_matrix_transpose if parent else Matrix.Identity(4))@local_matrix(obj,obj.parent)
        frames=[(obj.parent.data.bones[n].matrix_local@rot_fix_matrix_transpose).inverted()@anchor for n in selected]
    for field,frame in zip(('matrix1','matrix2'),frames):_write_matrix(getattr(entry,field),frame.transposed())


def shape_data(obj,index):
    from . import physics_shapes as shapes,exporter
    record=shapes.records(obj)[index]
    if record['shape']!=4:raise ValueError('仅凸包支持内部网格编辑')
    if 'geometry' in record:return record['geometry']
    doc=exporter.build_document(bpy.context,obj.parent)
    shape=doc[doc.scene_nodes[obj.name].physics_shape][index]
    from .physics_preview import shape_geometry
    vertices,faces=shape_geometry(doc,shape)
    inverse=Matrix(record['matrix']).inverted()
    return {'vertices':[tuple(inverse@Vector(v)) for v in vertices],'faces':faces}


def edit_mesh(obj):
    from . import physics_shapes as shapes
    if shapes.SHAPES in obj:
        index=int(obj.get(shapes.ACTIVE,0));record=shapes.records(obj)[index]
        data=shape_data(obj,index)
        mesh=bpy.data.meshes.new(obj.name+'_Collision');mesh.from_pydata(data['vertices'],[],data['faces']);mesh.update()
        display=bpy.data.objects.new(mesh.name,mesh);bpy.context.collection.objects.link(display)
        display['sc2_m3_collision_edit']=obj.name;display['sc2_m3_collision_shape_index']=index
        display['sc2_m3_collision_shape_snapshot']=obj[shapes.SHAPES]
        display.matrix_world=shapes.world_matrix(obj,record);display.display_type='WIRE';display.hide_render=True
        return display
    if GEOMETRY not in obj:
        from . import native_nodes,archive
        from ..core.document import M3Document
        ident=native_nodes.identity(obj)
        if not ident or ident[0]!='physics':raise ValueError('请先拾取碰撞网格')
        doc=M3Document.load_bytes(archive.load(obj.parent));body=doc[doc.model.physics_rigidbodies][ident[1]]
        shape=doc[body.physics_shape][0]
        if shape.shape!=4:raise ValueError('当前只支持凸包几何编辑；三角碰撞网格保留原始 BVH')
        from .physics_preview import shape_geometry
        vertices,faces=shape_geometry(doc,shape)
        from .volume_authoring import local_matrix
        inverse=local_matrix(obj,obj.parent).inverted()
        obj[GEOMETRY]=json.dumps({'vertices':[tuple(inverse@Vector(p)) for p in vertices],'faces':faces})
    data=json.loads(obj[GEOMETRY]);mesh=bpy.data.meshes.new(obj.name+'_Collision')
    mesh.from_pydata(data['vertices'],[],data['faces']);mesh.update()
    display=bpy.data.objects.new(mesh.name,mesh);bpy.context.collection.objects.link(display)
    display['sc2_m3_collision_edit']=obj.name;display.matrix_world=obj.matrix_world.copy();display.display_type='WIRE'
    return display
