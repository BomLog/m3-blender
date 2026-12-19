"""Per-body collision shape edits with detached native geometry references."""
import copy
import json
import math
import bpy
from mathutils import Matrix,Vector
from . import exporter,parameter_animation
from .convert import to_bl_matrix,rot_fix_matrix_transpose
from ..core import animation_edit
from ..core.model_builder import _write_matrix

SHAPES='sc2_m3_collision_shapes'
ACTIVE='sc2_m3_collision_active'


def records(obj):
    if parameter_animation.node_kind(obj)!='physics':raise ValueError('请选择物理刚体节点')
    if SHAPES in obj:return json.loads(obj[SHAPES])
    doc=exporter.build_document(bpy.context,obj.parent);body=doc.scene_nodes[obj.name]
    result=[]
    for i,shape in enumerate(doc[body.physics_shape]):
        result.append({'source':i,'shape':shape.shape,'size':[shape.size0,shape.size1,shape.size2],
            'matrix':[list(row) for row in to_bl_matrix(shape.matrix)]})
    return result


def validate(record):
    kind=int(record['shape']);size=record['size'];matrix=Matrix(record['matrix'])
    if kind not in range(6) or len(size)!=3:raise ValueError('碰撞形状或尺寸无效')
    if not all(math.isfinite(v) and v>=0 for v in size):raise ValueError('碰撞尺寸必须为非负有限数值')
    required=3 if kind==0 else 1 if kind==1 else 2 if kind in (2,3) else 0
    if any(v<=0 for v in size[:required]):raise ValueError('碰撞尺寸必须大于零')
    if not all(math.isfinite(v) for row in matrix for v in row) or matrix.determinant()<=1e-10:
        raise ValueError('碰撞坐标系不能有负缩放、零缩放或无效数值')
    loc,rot,scale=matrix.decompose();rebuilt=Matrix.LocRotScale(loc,rot,scale)
    if max(abs(matrix[i][j]-rebuilt[i][j]) for i in range(4) for j in range(4))>1e-4:
        raise ValueError('碰撞坐标系不能含剪切')


def save(obj,items,index):
    if not items:raise ValueError('刚体至少需要一个碰撞形状')
    for item in items:validate(item)
    obj[SHAPES]=json.dumps(items);obj[ACTIVE]=max(0,min(index,len(items)-1))


def add(obj,kind=0,size=(1,1,1),matrix=None):
    if kind not in range(5):raise ValueError('新建只支持基本形状和凸包；三角网格需保留原生 BVH')
    items=records(obj);items.append({'source':None,'shape':kind,'size':list(size),
        'matrix':[list(row) for row in (matrix if matrix is not None else Matrix.Identity(4))]})
    save(obj,items,len(items)-1);return len(items)-1


def edit(obj,index,*,kind=None,size=None,matrix=None,geometry=None):
    items=records(obj)
    if not 0<=index<len(items):raise ValueError('碰撞形状索引无效')
    record=items[index]
    if kind is not None:
        if kind==5 and record['shape']!=5:raise ValueError('不能制造新的三角碰撞 BVH')
        record['shape']=kind
    if size is not None:record['size']=list(size)
    if matrix is not None:record['matrix']=[list(row) for row in matrix]
    if geometry is not None:
        if record['shape']!=4:raise ValueError('仅凸包支持网格编辑；三角网格保留原始 BVH')
        record['geometry']=geometry
    save(obj,items,index)


def duplicate(obj,index):
    items=records(obj)
    if not 0<=index<len(items):raise ValueError('碰撞形状索引无效')
    items.append(copy.deepcopy(items[index]));save(obj,items,len(items)-1)


def remove(obj,index):
    items=records(obj)
    if not 0<=index<len(items):raise ValueError('碰撞形状索引无效')
    del items[index];save(obj,items,index)


def world_matrix(obj,record):
    arm=obj.parent;bone=arm.pose.bones[obj.get('sc2_m3_node_bone') or obj.parent_bone]
    return arm.matrix_world@bone.matrix@rot_fix_matrix_transpose@Matrix(record['matrix'])


def apply(doc,arm,entries):
    from .clip_lifecycle import _clone
    from .physics_authoring import convex,write_convex
    for obj in arm.children:
        if SHAPES not in obj:continue
        body=entries.get(obj.name)
        if body is None:raise ValueError(obj.name+': 找不到碰撞刚体')
        items=records(obj)
        if not items:raise ValueError('刚体至少需要一个碰撞形状')
        original=doc[body.physics_shape];version=original.desc.version
        originals=list(original);result=[]
        doc.resolve();doc.sync_reference_counts()
        for item in items:
            validate(item);index=item['source'];source=None
            if index is not None:
                if not 0<=index<len(originals):raise ValueError('原生碰撞形状索引失效')
                source=originals[index]
            same=source is not None and source.shape==item['shape']
            shape=_clone(doc,doc,source) if same else original.desc.instance()
            shape.shape=item['shape'];shape.size0,shape.size1,shape.size2=item['size']
            _write_matrix(shape.matrix,Matrix(item['matrix']).transposed())
            if shape.shape==5 and not same:raise ValueError('三角网格必须保留有效原生 BVH')
            if shape.shape==4:
                if 'geometry' in item:
                    if version<2:raise ValueError('PHSH v1 凸包拓扑尚未验证；可编辑尺寸/坐标系或保留原生网格')
                    vertices,faces=convex(item['geometry'],float(obj.get('sc2_m3_convex_angle',.001)),int(obj.get('sc2_m3_convex_max',255)))
                    write_convex(doc,shape,vertices,faces)
                elif not same:raise ValueError('新建凸包需要先拾取碰撞网格')
            result.append(shape)
        animation_edit.replace_section(doc,body,'physics_shape',version=version,content=result)
