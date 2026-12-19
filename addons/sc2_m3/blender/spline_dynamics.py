"""Art Tools ch.21 semantics, with deterministic authoring-side noise.

The manual specifies noise controls, not Blizzard's noise kernel. Use seeded
smooth lattice noise; do not claim bit-identical engine simulation.
"""
import math
from mathutils import Matrix, Quaternion, Vector
from ..core import anim_sampling as sampling


def ramp(values, factor, midpoint):
    midpoint = max(0., min(1., float(midpoint)))
    if factor <= 0.:
        return values[0]
    if factor >= 1.:
        return values[2]
    if factor < midpoint:
        return values[0] + (values[1]-values[0])*factor/midpoint
    return values[1] + (values[2]-values[1])*(factor-midpoint)/max(1e-12, 1.-midpoint)


def length_factors(points):
    distances = [0.]
    for a, b in zip(points, points[1:]):
        distances.append(distances[-1]+(b-a).length)
    total = distances[-1]
    return [d/total for d in distances] if total > 1e-9 else [0.]*len(points)


def random_value(x, y=0, z=0, seed=0):
    # Integer hash is independent of Python's hash seed and playback order.
    n = (x*374761393 + y*668265263 + z*2147483647 + seed*1274126177) & 0xffffffff
    n = ((n ^ (n >> 13))*1274126177) & 0xffffffff
    return ((n ^ (n >> 16))/4294967295.)*2.-1.


def noise(point, seed=0):
    cell = [math.floor(v) for v in point]
    weights = [v-c for v, c in zip(point, cell)]
    weights = [v*v*(3.-2.*v) for v in weights]
    result = 0.
    for x in (0,1):
        for y in (0,1):
            for z in (0,1):
                weight = math.prod(weights[i] if bit else 1.-weights[i]
                                   for i, bit in enumerate((x,y,z)))
                result += weight*random_value(cell[0]+x,cell[1]+y,cell[2]+z,seed)
    return result


def noise_offset(ribbon, point, factor, seconds):
    amplitude = float(ribbon.noise_amplitude)
    if amplitude == 0.:
        return Vector()
    edge = max(0., float(ribbon.noise_edge))
    fade = min(1., factor/edge) if edge else 1.
    drift = float(ribbon.noise_cohesion)*seconds
    coordinate = Vector(point)*float(ribbon.noise_frequency)+Vector((drift,drift*.73,drift*.37))
    return Vector(tuple(noise(coordinate, axis+1) for axis in range(3)))*amplitude*fade


def gravity_offset(ribbon, seconds, up):
    # Chapter 21: mass, drag, world space and collisions are unused for SRIB.
    return Vector(up)*float(ribbon.gravity)*(.5*seconds*seconds)


def animated(entry, field, clip, ms):
    return sampling.reference_value(getattr(entry, field), clip, ms)


def matches_channels(local, world, channels, same_model):
    """FOR_ packs the local 16-bit mask below the world 16-bit mask."""
    return bool((int(local) & int(channels) & 0xffff) if same_model else 0) or bool(
        int(world) & (int(channels) >> 16))


def force_weight(force, local, clip, ms):
    if force.flags & 4:
        return 1.
    width = max(0., float(animated(force,'width',clip,ms)))
    height = max(0., float(animated(force,'height',clip,ms)))
    length = max(0., float(animated(force,'length',clip,ms)))
    x,y,z = local
    radius = local.length
    shape = int(force.shape)
    if width <= 0.:
        return 0.
    if shape in (0,3,4):
        inside = radius <= width and (shape == 0 or z >= 0.)
        if shape == 4 and radius > 1e-12:
            # The schema stores a cone angle factor; interpret it in radians
            # for this experimental authoring simulator, not as engine proof.
            inside = inside and z/radius >= math.cos(min(math.pi,height)*.5)
        radial_fraction = radius/width
        vertical_fraction = (z/width if shape in (3,4) else (z/width+1.)*.5)
    elif shape == 1:
        inside = math.hypot(x,y)<=width and abs(z)<=height*.5
        radial_fraction = math.hypot(x,y)/width
        vertical_fraction = (z/max(height,1e-12))+.5
    elif shape == 2:
        inside = abs(x)<=width*.5 and abs(y)<=length*.5 and abs(z)<=height*.5
        radial_fraction = 0.
        vertical_fraction = z/max(height,1e-12)+.5
    else:
        raise ValueError(f'不支持的力场形状：{shape}')
    if not inside:
        return 0.
    if force.force_type in (2,3):
        return 1.
    weight = 1.
    if force.flags & 1 and shape != 2:
        weight *= max(0.,1.-radial_fraction)
    if force.flags & 2:
        weight *= max(0.,min(1.,1.-vertical_fraction))
    return weight


def force_acceleration(force, matrix, position, velocity, clip, ms):
    local = matrix.inverted() @ position
    strength = float(animated(force,'strength',clip,ms))*force_weight(force,local,clip,ms)
    axis = (matrix.to_3x3() @ Vector((0.,0.,1.))).normalized()
    if force.force_type == 0:
        return axis*strength
    if force.force_type == 1:
        return (position-matrix.translation).normalized()*strength
    if force.force_type == 2:
        return -velocity*strength
    if force.force_type == 3:
        return axis.cross(position-matrix.translation)*strength if force.shape != 2 else Vector()
    raise ValueError(f'不支持的力场类型：{force.force_type}')


class MatrixTimeline:
    """Replay exported bone tracks without changing the Blender scene frame."""
    def __init__(self, doc, clip, current, ms):
        self.bones = list(doc[doc.model.bones])
        self.clip = clip
        self.time = None
        self.matrices = None
        reference = self.raw(ms)
        self.correction = {i: Matrix(matrix) @ reference[i].inverted()
                           for i,matrix in current.items()}

    def raw(self, ms):
        result = {}
        def bone_matrix(i):
            if i in result:
                return result[i]
            bone = self.bones[i]
            location = Vector(sampling.as_vec(animated(bone,'location',self.clip,ms)))
            scale = Vector(sampling.as_vec(animated(bone,'scale',self.clip,ms)))
            value = animated(bone,'rotation',self.clip,ms)
            quaternion = Quaternion(tuple(value) if isinstance(value,(tuple,list)) else
                                    (value.w,value.x,value.y,value.z))
            local = Matrix.LocRotScale(location,quaternion,scale)
            result[i] = bone_matrix(bone.parent) @ local if bone.parent >= 0 else local
            return result[i]
        for i in range(len(self.bones)):
            bone_matrix(i)
        return result

    def at(self, ms):
        if ms != self.time:
            self.time = ms
            self.matrices = {i:self.correction[i] @ matrix
                             for i,matrix in self.raw(ms).items() if i in self.correction}
        return self.matrices


def endpoint_offsets(doc, ribbon, matrices, clip, ms, up, external=()):
    """Fixed-step replay, with gravity exact when no matched force is present.

    External entries are (doc, clip, current matrices). Force interaction with
    SRIB is explicitly undefined in Art Tools; this path is experimental.
    """
    origin = float(getattr(clip,'start_ms',0.))
    seconds = max(0.,(ms-origin)/1000.)
    endpoints = [(ribbon.bone,Vector())] + [(p.bone,Vector((p.emission_offset.x,
                  p.emission_offset.y,p.emission_offset.z))) for p in doc[ribbon.spline]]
    sources = []
    for source, source_clip, current, same in [(doc,clip,matrices,True),
            *((d,c,m,False) for d,c,m in external)]:
        selected = [f for f in source[source.model.forces] if matches_channels(
            ribbon.local_forces,ribbon.world_forces,f.channels,same)]
        if selected:
            sources.append((selected,source_clip,MatrixTimeline(source,source_clip,current,ms)))
    if not sources or seconds == 0.:
        return [gravity_offset(ribbon,seconds,up) for _ in endpoints]
    steps = math.ceil(seconds*120.)
    if steps>72000:
        raise ValueError('力场重放超过 600 秒，请缩短动画片段')
    timeline = MatrixTimeline(doc,clip,matrices,ms)
    gravity = Vector(up)*float(ribbon.gravity)
    offsets = [Vector() for _ in endpoints]
    velocities = [Vector() for _ in endpoints]
    for step in range(steps):
        start = step/120.
        dt = min(1./120.,seconds-start)
        time = origin+(start+dt*.5)*1000.
        transforms = timeline.at(time)
        sampled_forces = [(f,t.at(time)[f.bone],c) for forces,c,t in sources for f in forces]
        for i,(bone,offset) in enumerate(endpoints):
            velocity = velocities[i]
            position = transforms[bone] @ offset + offsets[i] + velocity*(dt*.5)
            acceleration = gravity.copy()
            vortex = None
            damping = 0.
            for force,transform,source_clip in sampled_forces:
                weight = force_weight(force,transform.inverted() @ position,source_clip,time)
                if force.force_type == 2:
                    damping += max(0.,float(animated(force,'strength',source_clip,time))*weight)
                elif force.force_type==3 and force.shape!=2 and weight>0.:
                    vortex = (force,transform,source_clip)
                else:
                    acceleration += force_acceleration(force,transform,position,velocity,source_clip,time)
            if vortex is not None:
                force,transform,source_clip = vortex
                axis = (transform.to_3x3() @ Vector((0.,0.,1.))).normalized()
                angular_speed = float(animated(force,'strength',source_clip,time))
                # Art Tools says orbit and override. Rotate the endpoint around
                # the axis, so a vortex alone cannot numerically spiral outward.
                current = transforms[bone] @ offset + offsets[i]
                radial = current-transform.translation
                rotated = Quaternion(axis,angular_speed*dt) @ radial
                offsets[i] += rotated-radial
                velocities[i] = axis.cross(rotated)*angular_speed
            elif damping > 1e-8:
                decay = math.exp(-damping*dt)
                integral = -math.expm1(-damping*dt)/damping
                offsets[i] += velocity*integral + acceleration*((dt-integral)/damping)
                velocities[i] = velocity*decay + acceleration*integral
            else:
                offsets[i] += velocity*dt + acceleration*(.5*dt*dt)
                velocities[i] += acceleration*dt
            if not all(math.isfinite(v) and abs(v)<1e12 for v in (*offsets[i],*velocities[i])):
                raise ValueError('样条端点受力发散，请降低力场强度')
    return offsets
