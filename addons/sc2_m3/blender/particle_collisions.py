"""Static and rigid animated scene surfaces for particle/ribbon previews."""
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

TERRAIN='sc2_m3_particle_terrain'
OBJECTS='sc2_m3_particle_colliders'


def targets(arm):
    terrain=arm.get(TERRAIN,'');collection=arm.get(OBJECTS,'');result=[]
    if terrain:
        obj=bpy.context.scene.objects.get(terrain)
        if obj is None or obj.type!='MESH':raise ValueError('粒子地形网格不存在：'+terrain)
        result.append((obj,2))
    if collection:
        group=bpy.data.collections.get(collection)
        if group is None:raise ValueError('粒子碰撞集合不存在：'+collection)
        result.extend((obj,4) for obj in group.all_objects if obj.type=='MESH' and obj.name in bpy.context.scene.objects)
    return result


def signature(arm):
    from .preview_inputs import signature as inputs
    return tuple((obj.name,kind,inputs(obj),
                  tuple(tuple(v.co) for v in obj.data.vertices),tuple(tuple(f.vertices) for f in obj.data.polygons))
                 for obj,kind in targets(arm))


class Surfaces:
    def __init__(self,arm,clip=None):
        self.trees=[]
        self.clip=clip;self.fps=bpy.context.scene.render.fps/bpy.context.scene.render.fps_base
        graph=bpy.context.evaluated_depsgraph_get()
        for obj,kind in targets(arm):
            from .collision_motion import Transform
            motion=Transform(obj)
            if motion.animated and (obj.data.shape_keys or any(m.show_viewport for m in obj.modifiers)):
                raise ValueError(obj.name+'：运动碰撞预览暂需固定网格拓扑，请先应用修改器')
            evaluated=obj.evaluated_get(graph);mesh=evaluated.to_mesh()
            try:
                vertices=[v.co.copy() for v in mesh.vertices]
                faces=[tuple(f.vertices) for f in mesh.polygons]
                if faces:self.trees.append((kind,BVHTree.FromPolygons(vertices,faces),motion))
            finally:evaluated.to_mesh_clear()

    def enabled(self,record):
        flags=record.get('flags',0) if isinstance(record,dict) else record.flags
        return bool((flags&6) and any(kind&flags for kind,_,_ in self.trees))

    def hit(self,start,end,record,time=0.,dt=0.):
        flags=record.get('flags',0);closest=None
        origin=float(getattr(self.clip,'start_ms',0.))/1000.
        for kind,tree,motion in self.trees:
            if not flags&kind:continue
            a=motion.at((origin+time)*self.fps);b=motion.at((origin+time+dt)*self.fps)
            local_start=a.inverted()@start;local_end=b.inverted()@end
            direction=local_end-local_start;length=direction.length
            if length<1e-12:continue
            point,normal,index,distance=tree.ray_cast(local_start,direction.normalized(),length)
            fraction=distance/length if point is not None else 1.
            if point is not None and (closest is None or fraction<closest[2]):
                if normal.dot(direction)>0:normal=-normal
                at_hit=motion.at((origin+time+dt*fraction)*self.fps)
                velocity=(b@point-a@point)/dt if dt else Vector()
                normal=(at_hit.inverted().transposed().to_3x3()@normal).normalized()
                closest=at_hit@point,normal,fraction,velocity
        return closest


def response(velocity,normal,bounce,friction):
    normal_speed=velocity.dot(normal)
    tangent=velocity-normal*normal_speed
    return tangent*(1-max(0.,min(1.,friction)))-normal*min(0.,normal_speed)*max(0.,min(1.,bounce))
