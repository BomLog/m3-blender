"""Deterministic RIB_ segment births, sharing particle ramps and dynamics."""
import math
from . import anim_sampling as sampling, effects
from .particle_sim import Emitter, IDENTITY, transform_direction
from .particle_curves import ramp


def record(ribbon, index=0):
    result = {'index': index, 'refs': {}, 'ribbon': True}
    aliases = dict(emit_speed='speed', emit_speed_random='speed2',
        lifespan_random='lifespan2', size='scale', rotation='twist',
        color_init='color_base', color_mid='color_mid', color_end='color_tip',
        emit_angle_x='yaw', emit_angle_y='pitch', emit_spread_x='spread_x',
        emit_spread_y='spread_y')
    names = ('bone material_reference_index lifespan drag mass mass2 gravity '
             'local_forces world_forces noise_amplitude noise_frequency '
             'noise_cohesion noise_edge flags friction bounce active parent_velocity').split()
    for target, source in [(n,n) for n in names]+list(aliases.items()):
        value = getattr(ribbon,source,None)
        if value is None:continue
        if hasattr(value,'header'):
            result['refs'][target]=value
            if target.startswith('color_'):value=effects._color(value)
            elif target in ('size','rotation'):value=effects._vec3(value)
            else:value=effects._float(value)
        result[target]=value
    for target,source in (('size','scale'),('color','color'),('alpha','alpha'),('rotation','twist')):
        result[target+'_anim_mid']=getattr(ribbon,source+'_anim_mid',.5)
        result[target+'_hold']=getattr(ribbon,source+'_anim_mid_time',0.)
        result[target+'_smoothing']=getattr(ribbon,source+'_smoothing',0)
    for target,source in (('emit_speed_randomize','speed_randomize'),
            ('lifespan_randomize','lifespan_randomize'),('mass_randomize','mass_randomize'),('world_space','world_space')):
        bit={'speed_randomize':1,'lifespan_randomize':2,'mass_randomize':4,'world_space':8}[source]
        result[target]=bool(getattr(ribbon,'additional_flags',0)&bit) if hasattr(ribbon,'additional_flags') else bool(getattr(ribbon,source,0))
    # RIB_ v8 offset 588: viewer RIBBON_VARIATIONS calls the schema's
    # length_var_* fields the Speed overlay (Art Tools Emission, item 13).
    for target,source in (('yaw','yaw'),('pitch','pitch'),('speed','length'),('size','scale'),('alpha','alpha')):
        for suffix in ('shape','amplitude','frequency'):
            key=target+'_var_'+suffix;value=getattr(ribbon,source+'_var_'+suffix)
            if hasattr(value,'header'):result['refs'][key]=value;value=effects._float(value)
            result[key]=value
    return result


class RibbonEmitter(Emitter):
    def _ms(self,now):
        return super()._ms(max(0.,now))


class Trail:
    """Queries replay on rewind; birth times never depend on frame sampling."""
    def __init__(self,ribbon,clip=None,matrix_at=None,index=0,seed=1,max_points=2048):
        self.ribbon=ribbon;self.clip=clip;self.matrix_at=matrix_at or (lambda t:IDENTITY)
        self.start=float(getattr(clip,'start_ms',0.));self.duration=max(1.,float(getattr(clip,'end_ms',1.))-self.start)
        self.emitter=RibbonEmitter(record(ribbon,index),seed,clip,self.start,self.duration)
        self.emitter.sizes=self.emitter.record['size']
        self.emitters=[self.emitter];self.rate=max(0.,float(ribbon.divisions))
        if not math.isfinite(self.rate) or self.rate>2000:raise ValueError('丝带每秒分段数需在 0–2000 之间')
        self.max_points=max_points;self.reset()

    def reset(self):
        self.emitter.random.seed(self.emitter.seed);self.emitter.particles.clear()
        self.next_birth=0;self.time=-1.
        if self.ribbon.flags&0x800:
            span=max(0.,float(self.sample('lifespan',0.)),float(self.sample('lifespan2',0.)))
            if self.ribbon.cull_method and not self.ribbon.flags&0x1000:
                speed=max(abs(float(self.sample('speed',0.))),abs(float(self.sample('speed2',0.))))
                span=float(self.sample('length',0.))/speed if speed>.001 else 15.
            if span>600.:raise ValueError('丝带预模拟超过 600 秒，请降低寿命或长度')
            self.next_birth=-min(self.max_points,math.ceil(span*self.rate))

    def sample(self,name,t):
        ms=self.emitter._ms(t)
        return sampling.reference_value(getattr(self.ribbon,name),self.clip,self.start if ms is None else ms)

    def at(self,now):
        if not math.isfinite(now) or not 0<=now<=600:raise ValueError('丝带重放时间需在 0–600 秒之间')
        if now<self.time:self.reset()
        emitter=self.emitter
        if self.rate:
            count=math.floor(now*self.rate+1e-9)
            for i in range(self.next_birth,count+1):
                birth=i/self.rate
                if not self.sample('active',birth):continue
                emitter.matrix=self.matrix_at(birth)
                particle=emitter._spawn(birth)
                particle.accel=tuple(float(getattr(self.ribbon,n)) for n in ('gravity_x','gravity_y','gravity'))
                if self.ribbon.flags&0x10:
                    delta=1/120.;before=self.matrix_at(max(0.,birth-delta));after=emitter.matrix
                    velocity=tuple((after[j][3]-before[j][3])/delta for j in range(3))
                    if not emitter.world_space:
                        from .particle_sim import inverse_affine
                        velocity=transform_direction(inverse_affine(after),*velocity)
                    factor=float(self.sample('parent_velocity',birth))
                    particle.vx+=velocity[0]*factor;particle.vy+=velocity[1]*factor;particle.vz+=velocity[2]*factor
                emitter.particles.append(particle)
                if len(emitter.particles)>self.max_points:emitter.particles.pop(0)
            self.next_birth=count+1
        emitter.matrix=self.matrix_at(now)
        for p in emitter.particles:
            if p.motion is not None:p.motion.sample(now)
        timed=not self.ribbon.cull_method or bool(self.ribbon.flags&0x1000)
        emitter.particles[:]=[p for p in emitter.particles if (not timed or p.birth+p.life>now)
                             and (p.motion is None or p.motion.death>now)]
        self.time=now
        rows=[]
        def appearance(row,particle,age):
            row.update(width=max(0.,ramp(age,particle.sizes,particle.size_mid,particle.size_hold,particle.size_mode))*.5,
                       color=tuple(ramp(age,[c[i] for c in particle.colors],particle.alpha_mid if i==3 else particle.color_mid,
                           particle.alpha_hold if i==3 else particle.color_hold,particle.color_mode) for i in range(4)),
                       twist=ramp(age,particle.rotations,particle.rotation_mid,particle.rotation_hold,particle.rotation_mode))
        for p in reversed(emitter.particles):
            row=dict(position=p.position(now),particle=p);appearance(row,p,p.age(now));rows.append(row)
        if rows and self.sample('active',now):
            head=dict(rows[0]);head['position']=tuple(emitter.matrix[j][3] for j in range(3))
            appearance(head,head['particle'],0.);rows.insert(0,head)
        if self.ribbon.cull_method and rows:
            limit=max(0.,float(self.sample('length',now)));total=0.;clipped=[rows[0]]
            for a,b in zip(rows,rows[1:]):
                distance=math.dist(a['position'],b['position'])
                if total+distance>limit:
                    t=(limit-total)/max(distance,1e-12);end=dict(b)
                    for key in ('position','color'):end[key]=tuple(x+(y-x)*t for x,y in zip(a[key],b[key]))
                    for key in ('width','twist'):end[key]=a[key]+(b[key]-a[key])*t
                    clipped.append(end);break
                clipped.append(b);total+=distance
            rows=clipped
            lengths=[0.]
            for a,b in zip(rows,rows[1:]):lengths.append(lengths[-1]+math.dist(a['position'],b['position']))
            for row,distance in zip(rows,lengths):appearance(row,row['particle'],distance/max(1e-12,lengths[-1]))
        for row in rows:del row['particle']
        return rows
