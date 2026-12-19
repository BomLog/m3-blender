"""Ordinary ribbon history preview and persistent geometry/RGBA baking."""
import bisect
import math
import bpy
from mathutils import Matrix,Quaternion,Vector
from ..core import animations
from ..core.ribbon_sim import Trail
from . import particle_bake,particle_preview,particle_forces,spline_dynamics,spline_geometry

PREVIEW='sc2_m3_ribbon_preview'
_states={}
_busy=False


def view_point(context):
    viewer=particle_bake._view_point(context)
    if viewer is None and not bpy.app.background:
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type=='VIEW_3D':return area.spaces.active.region_3d.view_matrix.inverted().translation.copy()
    return viewer


def surface(rows,ribbon,segments=128,viewer=None):
    if not 2<=segments<=2048:raise ValueError('丝带几何采样数需在 2–2048 之间')
    kind=int(ribbon.ribbon_type)
    if kind not in range(4):raise ValueError('不支持的丝带截面')
    ring=2 if kind<2 else max(3,min(32,int(ribbon.sides) or 6))*(2 if kind==3 else 1)
    if not rows:rows=[dict(position=(0,0,0),width=0.,color=(0,0,0,0),twist=0.)]
    lengths=[0.]
    for a,b in zip(rows,rows[1:]):lengths.append(lengths[-1]+math.dist(a['position'],b['position']))
    samples=[]
    for i in range(segments+1):
        distance=lengths[-1]*i/segments;j=min(len(rows)-1,bisect.bisect_right(lengths,distance));k=max(0,j-1)
        t=(distance-lengths[k])/max(1e-12,lengths[j]-lengths[k]);a,b=rows[k],rows[j]
        sample={key:tuple(x+(y-x)*t for x,y in zip(a[key],b[key])) for key in ('position','color')}
        sample.update({key:a[key]+(b[key]-a[key])*t for key in ('width','twist')});samples.append(sample)
    vertices=[];faces=[];uvs=[];colors=[];previous=Vector((1,0,0))
    for i,row in enumerate(samples):
        point=Vector(row['position']);tangent=Vector(samples[min(i+1,segments)]['position'])-Vector(samples[max(0,i-1)]['position'])
        if tangent.length<1e-8:tangent=Vector((0,0,1))
        tangent.normalize()
        side=(Vector(viewer)-point).cross(tangent) if kind==0 and viewer is not None else previous-tangent*previous.dot(tangent)
        if side.length<1e-8:
            axis=min((Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1))),key=lambda a:abs(a.dot(tangent)))
            side=axis.cross(tangent)
        side.normalize();previous=side.copy();side=Quaternion(tangent,row['twist'])@side
        up=tangent.cross(side)
        for j in range(ring):
            if kind<2:offset=side*(row['width'] if j else -row['width'])
            else:
                angle=2*math.pi*j/ring;radius=row['width']
                if kind==3 and j%2:radius*=max(0.,min(1.,ribbon.star_ratio))
                offset=(side*math.cos(angle)+up*math.sin(angle))*radius
            vertices.append(tuple(point+offset));colors.append(row['color'])
        if i:
            for j in range(1 if kind<2 else ring):
                k=(j+1)%ring;faces.append(((i-1)*ring+j,(i-1)*ring+k,i*ring+k,i*ring+j))
                u0=j/(ring if kind>=2 else 1);u1=(j+1)/(ring if kind>=2 else 1)
                uvs.extend(((u0,(i-1)/segments),(u1,(i-1)/segments),(u1,i/segments),(u0,i/segments)))
    return dict(vertices=vertices,faces=faces,uvs=uvs,colors=[colors[v] for face in faces for v in face],
                ring_colors=[row['color'] for row in samples],ring_size=ring)


class Simulation:
    def __init__(self,arm,doc=None):
        self.arm=arm;self.doc=doc if doc is not None else particle_preview.built_document(arm)
        if self.doc is None:raise ValueError('请先导入或转换 M3')
        doc=self.doc;self.clip=particle_preview.current_clip(doc,arm)
        self.ribbons=[(i,r) for i,r in enumerate(doc[doc.model.ribbons]) if not r.spline.entries]
        if not self.ribbons:raise ValueError('模型没有普通丝带')
        names=[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]
        ms=bpy.context.scene.frame_current_final/particle_bake.scene_fps()*1000.
        timeline=spline_dynamics.MatrixTimeline(doc,self.clip,particle_preview._update_matrices(arm,names),ms)
        environment=particle_forces.Environment(arm,doc,self.clip,[r for _,r in self.ribbons])
        self.trails=[]
        for index,ribbon in self.ribbons:
            trail=Trail(ribbon,self.clip,index=index)
            trail.matrix_at=lambda t,trail=trail,bone=ribbon.bone:timeline.at(trail.emitter._ms(t) or 0.)[bone]
            environment.configure(trail);self.trails.append(trail)

    def sample(self,frame,segments=128,viewer=None):
        ms=frame/particle_bake.scene_fps()*1000.;start=getattr(self.clip,'start_ms',0.)
        seconds=max(0.,(ms-start)/1000.);inverse=self.arm.matrix_world.inverted()
        results=[]
        for trail,(_,ribbon) in zip(self.trails,self.ribbons):
            result=surface(trail.at(seconds),ribbon,segments,viewer)
            result['vertices']=[tuple(inverse@Vector(p)) for p in result['vertices']];results.append(result)
        return results


def clear(arm=None):
    for obj in list(bpy.data.objects):
        if obj.get(PREVIEW) and (arm is None or obj.parent==arm):
            mesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
            if mesh.users==0:bpy.data.meshes.remove(mesh)
    for key,item in list(_states.items()):
        if arm is None or item[0]==arm:del _states[key]


def preview(context,arm,segments=128):
    simulation=Simulation(arm);viewer=view_point(context)
    results=simulation.sample(context.scene.frame_current_final,segments,viewer)
    clear(arm);objects=[]
    for (index,_),result in zip(simulation.ribbons,results):
        obj=spline_geometry.make_object(context,arm,simulation.doc,index,result,True)
        del obj[spline_geometry.PREVIEW];obj[PREVIEW]=True;obj.name=f'RibbonPreview{index:02d}'
        objects.append(obj)
    _states[arm.as_pointer()]=(arm,simulation,objects,segments,particle_forces.input_signature(arm))
    if update not in bpy.app.handlers.frame_change_post:bpy.app.handlers.frame_change_post.append(update)
    if reset not in bpy.app.handlers.load_post:bpy.app.handlers.load_post.append(reset)
    if not bpy.app.timers.is_registered(refresh):bpy.app.timers.register(refresh,first_interval=.35)
    return objects


@bpy.app.handlers.persistent
def reset(_):
    _states.clear()


@bpy.app.handlers.persistent
def update(scene,depsgraph=None):
    if _busy:return
    for key,(arm,simulation,objects,segments,signature) in list(_states.items()):
        try:
            if arm.name not in bpy.data.objects or any(o.name not in bpy.data.objects for o in objects):
                _states.pop(key,None);continue
            viewer=view_point(bpy.context)
            results=simulation.sample(scene.frame_current_final,segments,viewer)
            for obj,result,(_,ribbon) in zip(objects,results,simulation.ribbons):
                obj.data.vertices.foreach_set('co',[v for p in result['vertices'] for v in p])
                obj.data.color_attributes['Col'].data.foreach_set('color',[v for c in result['colors'] for v in c])
                obj.data.update()
                spline_geometry.material_uv_frame(obj,simulation.doc,ribbon,simulation.clip,scene.frame_current_final/particle_bake.scene_fps()*1000.)
        except (ReferenceError,ValueError,RuntimeError) as error:
            _states.pop(key,None);print('SC2 M3 ribbon preview: '+str(error))


def refresh():
    global _busy
    _busy=True
    try:
        for key,(arm,simulation,objects,segments,signature) in list(_states.items()):
            try:
                if particle_forces.input_signature(arm)!=signature:preview(bpy.context,arm,segments)
            except (ReferenceError,ValueError,RuntimeError) as error:
                _states.pop(key,None);print('SC2 M3 ribbon refresh: '+str(error))
    finally:_busy=False
    update(bpy.context.scene)
    return .35 if _states else None


def bake(context,arm,start,end,step=1,segments=128,doc=None):
    if end<start or step<1:raise ValueError('丝带烘焙帧范围或步长无效')
    simulation=Simulation(arm,doc);frames=list(range(start,end+1,step))
    if frames[-1]!=end:frames.append(end)
    count=len(frames)
    if count>16384 or count*(segments+1)*sum(2 if r.ribbon_type<2 else max(3,min(32,r.sides or 6))*(2 if r.ribbon_type==3 else 1) for _,r in simulation.ribbons)>5_000_000:
        raise ValueError('丝带烘焙过大，请增加帧步长或降低采样数')
    viewer=view_point(context)
    samples=[simulation.sample(frame,segments,viewer) for frame in frames]
    result=[]
    for i,(index,ribbon) in enumerate(simulation.ribbons):
        poses=[sample[i] for sample in samples]
        obj=spline_geometry.make_object(context,arm,simulation.doc,index,poses[0],False)
        obj.name=f'FX_Ribbon{index:02d}';obj[particle_bake.BAKED_PROP]=True
        obj.shape_key_add(name='Basis',from_mix=False)
        for frame,pose in zip(frames,poses):
            key=obj.shape_key_add(name=f'f{frame}',from_mix=False)
            key.data.foreach_set('co',[v for p in pose['vertices'] for v in p]);key.value=0.
        particle_bake._animate_shape_keys(obj,frames);spline_geometry.bake_colors(obj,poses,frames)
        for frame in frames:spline_geometry.material_uv_frame(obj,simulation.doc,ribbon,simulation.clip,frame/particle_bake.scene_fps()*1000.,frame)
        result.append(obj)
    return result


def unregister():
    for handlers,callback in ((bpy.app.handlers.frame_change_post,update),(bpy.app.handlers.load_post,reset)):
        if callback in handlers:handlers.remove(callback)
    if bpy.app.timers.is_registered(refresh):bpy.app.timers.unregister(refresh)
    _states.clear()
