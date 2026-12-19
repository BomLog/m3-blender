"""Deterministic SC2Force authoring preview (Art Tools §19, §32).

Fixed 120 Hz replay, exact constant acceleration/linear drag per substep.
Force shapes reuse the spline implementation; not a Domino solver replica.
"""
import math
import bpy
from mathutils import Matrix,Quaternion,Vector
from . import spline_dynamics as dynamics


class Source:
    def __init__(self,doc,clip,matrices,ms,same):
        self.forces=list(doc[doc.model.forces]);self.clip=clip;self.same=same
        self.timeline=dynamics.MatrixTimeline(doc,clip,matrices,ms)

    def time(self,seconds):
        if self.clip is None:return 0.
        seconds=max(0.,seconds)
        span=max(1.,self.clip.end_ms-self.clip.start_ms)
        elapsed=min(seconds*1000.,span) if self.clip.flags&1 else seconds*1000.%span
        return self.clip.start_ms+elapsed


class Environment:
    def __init__(self,arm,doc,clip,consumers=None):
        from . import archive,particle_preview
        from .particle_collisions import Surfaces
        from ..core import animations
        self.sources=[];self.own=None
        self.surfaces=Surfaces(arm,clip)
        ms=bpy.context.scene.frame_current_final*1000./(bpy.context.scene.render.fps/bpy.context.scene.render.fps_base)
        # World channels may cross model boundaries; local channels never do.
        models=[(arm,doc,clip,True)]
        particles=list(doc[doc.model.particle_systems]) if consumers is None else list(consumers)
        if any(p.world_forces for p in particles):
            for other in bpy.context.scene.objects:
                if other==arm or other.type!='ARMATURE' or not archive.info(other):continue
                source=particle_preview.built_document(other)
                if source is not None and source[source.model.forces]:
                    models.append((other,source,particle_preview.current_clip(source,other),False))
        self.matched=(any(dynamics.matches_channels(p.local_forces,p.world_forces,f.channels,same)
            for _,source,_,same in models for f in source[source.model.forces] for p in particles)
            or any(self.surfaces.enabled(p) for p in particles))
        if not self.matched:return
        for owner,source,source_clip,same in models:
            names=[animations.text_of(source[b.name]) for b in source[source.model.bones]]
            matrices=particle_preview._update_matrices(owner,names)
            entry=Source(source,source_clip,matrices,ms,same)
            if same:self.own=entry
            if entry.forces:self.sources.append(entry)

    def matches(self,record):
        local=record.get('local_forces',0) if isinstance(record,dict) else record.local_forces
        world=record.get('world_forces',0) if isinstance(record,dict) else record.world_forces
        return [(source,force) for source in self.sources for force in source.forces
                if dynamics.matches_channels(local,world,force.channels,source.same)]

    def configure(self,simulator):
        for emitter in simulator.emitters:
            selected=self.matches(emitter.record)
            if selected or self.surfaces.enabled(emitter.record):
                emitter.motion_factory=lambda particle,owner,selected=selected: Motion(particle,owner,self,selected)


class Motion:
    def __init__(self,particle,emitter,environment,selected):
        self.particle=particle;self.emitter=emitter;self.environment=environment;self.selected=selected
        self.index=-1;self.position=None;self.velocity=None
        self.collisions=environment.surfaces.enabled(emitter.record)
        self.count=0;self.death=float('inf')

    def step(self,position,velocity,start,dt):
        particle=self.particle;now=start+dt*.5
        local=particle.space is not None
        own=self.environment.own
        frame=own.timeline.at(own.time(now))[self.emitter.bone] if local else Matrix.Identity(4)
        inverse=frame.inverted();basis=frame.to_3x3();inverse_basis=inverse.to_3x3()
        point=frame@(position+velocity*(dt*.5))
        acceleration=Vector(particle.accel);damping=particle._k();vortex=None
        for source,force in self.selected:
            ms=source.time(now);matrix=source.timeline.at(ms)[force.bone]
            weight=dynamics.force_weight(force,matrix.inverted()@point,source.clip,ms)
            if weight<=0:continue
            strength=float(dynamics.animated(force,'strength',source.clip,ms))
            mass=particle.inv_mass
            if force.force_type==2:
                damping+=max(0.,strength*weight*mass)
            elif force.force_type==3:
                if force.shape!=2:vortex=(matrix,strength*mass)
            else:
                acceleration+=inverse_basis@dynamics.force_acceleration(force,matrix,point,basis@velocity,source.clip,ms)*mass
        if vortex is not None:
            matrix,speed=vortex;axis=(matrix.to_3x3()@Vector((0,0,1))).normalized()
            radial=frame@position-matrix.translation
            rotated=Quaternion(axis,speed*dt)@radial
            result=inverse@(matrix.translation+rotated),inverse_basis@(axis.cross(rotated)*speed)
        else:
            decay=math.exp(-damping*dt)
            integral=-math.expm1(-damping*dt)/damping
            result=(position+velocity*integral+acceleration*((dt-integral)/damping),
                    velocity*decay+acceleration*integral)
        if self.collisions and self.death>start:
            from .particle_collisions import response
            a=frame@position;b=frame@result[0]
            hit=self.environment.surfaces.hit(a,b,self.emitter.record,start,dt)
            if hit is not None:
                point,normal,fraction,surface_velocity=hit
                remaining=dt*(1-fraction)
                velocity_world=surface_velocity+response(basis@result[1]-surface_velocity,normal,float(self.emitter.record.get('bounce',0.)),
                                        float(self.emitter.record.get('friction',0.)))
                result=(inverse@(point+normal*1e-5+velocity_world*remaining),inverse_basis@velocity_world)
                self.count+=1
                limit=int(self.emitter.record.get('collide_events_cull',0))
                if limit>0 and self.count>=limit:self.death=start+dt-remaining
        if not all(math.isfinite(v) and abs(v)<1e12 for item in result for v in item):
            raise ValueError('粒子受力发散，请降低力场强度')
        return result

    def sample(self,now):
        elapsed=max(0.,now-self.particle.birth)
        if elapsed>600.:raise ValueError('粒子力场重放超过 600 秒，请缩短粒子寿命')
        count=math.floor(elapsed*120.+1e-9)
        if self.index<0 or count<self.index:
            p=self.particle;self.position=Vector((p.px,p.py,p.pz));self.velocity=Vector((p.vx,p.vy,p.vz));self.index=0
            self.count=0;self.death=float('inf')
        while self.index<count:
            self.position,self.velocity=self.step(self.position,self.velocity,self.particle.birth+self.index/120.,1/120.)
            self.index+=1
        remainder=max(0.,elapsed-count/120.)
        if remainder>1e-10:
            saved_count,saved_death=self.count,self.death
            try:return self.step(self.position,self.velocity,self.particle.birth+count/120.,remainder)
            finally:self.count,self.death=saved_count,saved_death
        return self.position.copy(),self.velocity.copy()


def input_signature(arm):
    from . import archive
    from .preview_inputs import signature
    from . import particle_collisions
    return (signature(arm),tuple((other.name,signature(other)) for other in bpy.context.scene.objects
            if other!=arm and other.type=='ARMATURE' and archive.info(other)),particle_collisions.signature(arm))
