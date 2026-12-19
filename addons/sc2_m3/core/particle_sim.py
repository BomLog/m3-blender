# -*- coding: utf-8 -*-
"""CPU particle simulation for M3 ``PAR_`` emitters.

This follows the way the game (and the reference viewer) evaluates particles:
a spawn record stores position, velocity, birth time, lifetime and a three point
size/colour ramp, and the state at time *t* is computed **analytically**:

    k        = max(drag, 0.01) / mass
    terminal = accel / k
    offset   = (v0 - terminal) * (1 - e^(-k t)) / k + terminal * t

so no per-step integration error accumulates and scrubbing to a time shows the
same result as playing there.

Matrices are plain 4x4 row-major nested tuples so this module stays free of
``bpy``/``mathutils``.
"""

import math
import random

from . import anim_sampling

MAX_PARTICLES = 2000

#: M3 particle quads are world sized; the preview draws them smaller
DISPLAY_SCALE = 0.3
MAX_DISPLAY_SIZE = 0.6

#: particle types drawn as a stretched trail instead of a camera facing quad
TRAIL_TYPES = (1, 10)

IDENTITY = ((1.0, 0.0, 0.0, 0.0),
            (0.0, 1.0, 0.0, 0.0),
            (0.0, 0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0, 1.0))


def transform_point(matrix, x, y, z):
    return (matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z + matrix[0][3],
            matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z + matrix[1][3],
            matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z + matrix[2][3])


def transform_direction(matrix, x, y, z):
    return (matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z,
            matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z,
            matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z)


def inverse_affine(matrix):
    """Invert an emitter transform, including nonuniform scale, without bpy."""
    a,b,c=matrix[0][:3];d,e,f=matrix[1][:3];g,h,i=matrix[2][:3]
    determinant=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g)
    if abs(determinant)<1e-12:
        raise ValueError('Local mesh emission requires an invertible emitter transform')
    rows=((e*i-f*h,c*h-b*i,b*f-c*e),
          (f*g-d*i,a*i-c*g,c*d-a*f),
          (d*h-e*g,b*g-a*h,a*e-b*d))
    rows=[tuple(v/determinant for v in row) for row in rows]
    return tuple(row+(-sum(row[j]*matrix[j][3] for j in range(3)),) for row in rows)+((0.,0.,0.,1.),)


def interp3(age, values, mid=0.5, hold=0.0, mode=0):
    """Three point ramp: ``values`` = (start, middle, end), as in the game shader."""
    age = max(0.0, min(1.0, age))
    mid = max(0.0001, min(0.9999, mid))
    start, middle, end = values

    if mode == 2:
        u = 1.0 - age
        return u * u * start + 2.0 * u * age * middle + age * age * end

    if mode in (0, 1):
        if age < mid:
            t = age / mid
            if mode == 1:
                t = t * t * (3.0 - 2.0 * t)
            return start + (middle - start) * t
        t = (age - mid) / (1.0 - mid)
        if mode == 1:
            t = t * t * (3.0 - 2.0 * t)
        return middle + (end - middle) * t

    low = mid - hold
    high = mid + hold
    if mode == 3:
        if age < low:
            return start + (middle - start) * (age / max(low, 0.0001))
        if age < high:
            return middle
        return middle + (end - middle) * ((age - high) / max(1.0 - high, 0.0001))

    return middle


DEG = math.pi / 180.0


def random_unit(rng):
    """Uniform point on the unit sphere (as the game does it)."""
    z = rng.uniform(-1.0, 1.0)
    angle = rng.uniform(0.0, 2.0 * math.pi)
    radius = math.sqrt(max(0.0, 1.0 - z * z))
    return (radius * math.cos(angle), radius * math.sin(angle), z)


def disc_point(rng, radius, inner=0.0):
    if inner > 0.0:
        distance = rng.uniform(min(inner, radius), radius)
    else:
        distance = radius * math.sqrt(rng.random())
    angle = rng.uniform(0.0, 2.0 * math.pi)
    return distance * math.cos(angle), distance * math.sin(angle)


def spline_position(rng, points, t_min=0.0, t_max=1.0):
    """Sample a point along a polyline spline in [t_min, t_max] weighted by arc length."""
    if not points:
        return (0.0, 0.0, 0.0)
    if len(points) == 1:
        return tuple(points[0])
    low = max(0.0, min(1.0, float(t_min)))
    high = max(0.0, min(1.0, float(t_max)))
    if high < low:
        low, high = high, low
    lengths = [0.0]
    for a, b in zip(points, points[1:]):
        dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        lengths.append(lengths[-1] + math.sqrt(dx * dx + dy * dy + dz * dz))
    total = lengths[-1]
    if total < 1e-9:
        return tuple(points[0])
    target = rng.uniform(low, high) * total
    for idx in range(len(points) - 1):
        if lengths[idx + 1] >= target or idx == len(points) - 2:
            seg = max(1e-9, lengths[idx + 1] - lengths[idx])
            frac = max(0.0, min(1.0, (target - lengths[idx]) / seg))
            a, b = points[idx], points[idx + 1]
            return (a[0] + (b[0] - a[0]) * frac,
                    a[1] + (b[1] - a[1]) * frac,
                    a[2] + (b[2] - a[2]) * frac)
    return tuple(points[-1])


def area_position(rng, shape, size, size_cutout, radius, radius_cutout, use_cutout=True):
    """Spawn offset inside the emitter's shape (PAR_.emit_shape)."""
    sx, sy, sz = size
    cutout = bool(use_cutout and shape and all(value > 0.0 for value in size_cutout))
    r_cut = radius_cutout if (use_cutout and radius_cutout > 0.0) else 0.0

    if shape == 1:
        if use_cutout and size_cutout[0] > 0.0 and size_cutout[1] > 0.0:
            for _ in range(8):
                pt = ((rng.random() - 0.5) * sx, (rng.random() - 0.5) * sy, 0.0)
                if abs(pt[0]) > size_cutout[0] * 0.5 or abs(pt[1]) > size_cutout[1] * 0.5:
                    return pt
        return ((rng.random() - 0.5) * sx, (rng.random() - 0.5) * sy, 0.0)
    if shape == 2:
        inner = r_cut
        distance = rng.uniform(min(inner, radius), radius) if inner else \
            radius * math.sqrt(rng.random())
        direction = random_unit(rng)
        return (direction[0] * distance, direction[1] * distance,
                direction[2] * distance)
    if shape == 3:
        point = (0.0, 0.0, 0.0)
        for _ in range(8):
            point = ((rng.random() - 0.5) * sx, (rng.random() - 0.5) * sy,
                     (rng.random() - 0.5) * sz)
            if not cutout or any(abs(point[index]) > size_cutout[index] * 0.5
                                 for index in range(3)):
                return point
        return point
    if shape == 4:
        x, y = disc_point(rng, radius, r_cut)
        return (x, y, (rng.random() - 0.5) * sz)
    if shape == 5:
        x, y = disc_point(rng, radius, r_cut)
        return (x, y, 0.0)
    return (0.0, 0.0, 0.0)


def emission_direction(angle_x, angle_y, spread_x, spread_y, rng):
    """Directed emission; angles in degrees, spread in radians."""
    p = rng.uniform(math.pi - spread_x, math.pi + spread_x)
    q = rng.uniform(-spread_y, spread_y)
    sa, ca = math.sin(angle_x * DEG), math.cos(angle_x * DEG)
    sq, cq = math.sin(q), math.cos(q)
    d = p - angle_y * DEG
    sd, cd = math.sin(d), math.cos(d)
    return (cq * sd, cq * sa * cd + sq * ca, sq * sa - cq * ca * cd)



class Particle:
    """A spawned particle; every property is a function of the current time."""

    __slots__ = ('px', 'py', 'pz', 'vx', 'vy', 'vz', 'birth', 'life',
                 'sizes', 'colors', 'inv_mass', 'drag', 'accel',
                 'size_mid', 'color_mid', 'alpha_mid',
                 'size_hold', 'color_hold', 'alpha_hold',
                 'kind', 'tail','size_mode','color_mode','rotation_mode','rotations','rotation_mid','rotation_hold','space','noise','motion')

    def __init__(self, position, velocity, birth, life, sizes, colors,
                 inv_mass, drag, accel, size_mid, color_mid, alpha_mid,
                 size_hold, color_hold, alpha_hold, kind=0, tail=1.0):
        self.px, self.py, self.pz = position
        self.vx, self.vy, self.vz = velocity
        self.birth = birth
        self.life = max(0.001, life)
        self.sizes = sizes
        self.colors = colors
        self.inv_mass = inv_mass
        self.drag = drag
        self.accel = accel
        self.size_mid = size_mid
        self.color_mid = color_mid
        self.alpha_mid = alpha_mid
        self.size_hold = size_hold
        self.color_hold = color_hold
        self.alpha_hold = alpha_hold
        self.kind = kind
        self.tail = tail
        self.size_mode=self.color_mode=self.rotation_mode=0
        self.rotations=(0.,0.,0.);self.rotation_mid=.5;self.rotation_hold=0.
        self.space=None
        self.noise=(0.,0.,0.,0.)
        self.motion=None

    @property
    def death(self):
        return min(self.birth + self.life,self.motion.death) if self.motion is not None else self.birth + self.life

    def age(self, now):
        return max(0.0, min(1.0, (now - self.birth) / self.life))

    def _k(self):
        return max(self.drag, 0.01) * self.inv_mass

    def _terminal(self, k):
        return (self.accel[0] / k, self.accel[1] / k, self.accel[2] / k)

    def velocity(self, now):
        if self.motion is not None:
            result=self.motion.sample(now)[1]
            return transform_direction(self.space.matrix,*result) if self.space is not None else tuple(result)
        elapsed = max(0.0, now - self.birth)
        k = self._k()
        terminal = self._terminal(k)
        e = math.exp(-k * elapsed)
        result=(terminal[0] + (self.vx - terminal[0]) * e,
                terminal[1] + (self.vy - terminal[1]) * e,
                terminal[2] + (self.vz - terminal[2]) * e)
        return transform_direction(self.space.matrix,*result) if self.space is not None else result

    def position(self, now):
        elapsed = max(0.0, now - self.birth)
        k = self._k()
        terminal = self._terminal(k)
        e = math.exp(-k * elapsed)
        factor = (1.0 - e) / k
        result=(self.px + (self.vx - terminal[0]) * factor + terminal[0] * elapsed,
                self.py + (self.vy - terminal[1]) * factor + terminal[1] * elapsed,
                self.pz + (self.vz - terminal[2]) * factor + terminal[2] * elapsed)
        if self.motion is not None:result=self.motion.sample(now)[0]
        if self.noise[0]:
            from .effect_noise import offset
            result=tuple(a+b for a,b in zip(result,offset(result,now,self.age(now),*self.noise)))
        return transform_point(self.space.matrix,*result) if self.space is not None else result

    def size_raw(self, now):
        """Half extent in metres, exactly as the game shader computes it."""
        from .particle_curves import ramp
        value = ramp(self.age(now), self.sizes, self.size_mid, self.size_hold,self.size_mode)
        return max(0.0005, value * 0.5)

    def size(self, now):
        return min(self.size_raw(now) * DISPLAY_SCALE * 2.0, MAX_DISPLAY_SIZE)

    def color(self, now):
        from .particle_curves import ramp
        age = self.age(now)
        channels = []
        for index in range(3):
            values = tuple(self.colors[step][index] for step in range(3))
            channels.append(ramp(age, values, self.color_mid, self.color_hold,self.color_mode))
        alphas = tuple(self.colors[step][3] for step in range(3))
        channels.append(ramp(age, alphas, self.alpha_mid, self.alpha_hold,self.color_mode))
        return tuple(channels)

    def rotation(self,now):
        from .particle_curves import ramp
        return ramp(self.age(now),self.rotations,self.rotation_mid,self.rotation_hold,self.rotation_mode)


class Emitter:
    """One M3 particle system, driven by a bone matrix supplied per step."""

    def __init__(self, record, seed=0, clip=None, clip_start_ms=0.0,
                 clip_duration_ms=0.0):
        self.record = record
        self.clip = clip
        self.clip_start_ms = clip_start_ms
        self.clip_duration_ms = clip_duration_ms
        self.refs = record.get('refs') or {}
        self.bone = record.get('bone', -1)
        self.matrix = IDENTITY
        self.particles = []
        self.mesh_sampler=None
        self.spline_points = list(record.get('emit_shape_spline') or ())
        self.spline_bounds_min = float(record.get('spline_bounds_min', 0.0) or 0.0)
        self.spline_bounds_max = float(record.get('spline_bounds_max', 1.0) if record.get('spline_bounds_max') is not None else 1.0)
        self.flags = int(record.get('flags', 0) or 0)
        self.has_flags = 'flags' in record and record.get('flags') is not None
        self.rotation_flags = int(record.get('rotation_flags', 0) or 0)
        self.distance_limit = max(0.0, float(record.get('distance_limit', 0.0) or 0.0))
        self.motion_factory=None
        self.accumulator = 0.0
        #: multiplies the emission rate; the bake uses it as a density knob
        self.rate_scale = 1.0
        #: set by the simulator only when the whole model would emit nothing
        self.use_fallback_rate = False
        self.seed=seed + record.get('index',0)*7919
        self.random = random.Random(self.seed)
        self.started=False

        self.rate = record.get('emit_rate')
        from . import anim_compat
        self.fallback_rate = anim_compat.effective_rate(record, 0.0)
        self.speed = record.get('emit_speed') or 0.0
        self.speed_random = abs(record.get('emit_speed_random') or 0.0)
        self.lifespan = record.get('lifespan') or 1.0
        self.lifespan_random = abs(record.get('lifespan_random') or 0.0)
        self.gravity = record.get('gravity') or 0.0
        self.drag = max(0.0, record.get('drag') or 0.0)
        self.world_space = bool(record.get('world_space'))
        self.kind = int(record.get('particle_type') or 0)
        self.emit_type = int(record.get('emit_type') or 0)
        self.emit_shape = int(record.get('emit_shape') or 0)
        # the game never keeps more than emit_max particles alive per system
        self.emit_max = max(0, int(record.get('emit_max') or 0))
        self.spread = 1.0
        self.shape_size = record.get('emit_shape_size') or (0.0, 0.0, 0.0)
        self.shape_size_cutout = record.get('emit_shape_size_cutout') or (0.0, 0.0, 0.0)
        self.shape_radius = abs(record.get('emit_shape_radius') or 0.0)
        self.shape_radius_cutout = abs(record.get('emit_shape_radius_cutout') or 0.0)
        self.angle_x = record.get('emit_angle_x') or 0.0
        self.angle_y = record.get('emit_angle_y') or 0.0
        self.spread_x = abs(record.get('emit_spread_x') or 0.0)
        self.spread_y = abs(record.get('emit_spread_y') or 0.0)
        self.tail = abs(record.get('instance_tail') or 1.0)

        mass = record.get('mass') or 0.0
        self.inv_mass = 1.0 / mass if abs(mass) > 1e-4 else 1.0

        sizes = record.get('size') or (0.1, 0.1, 0.1)
        self.sizes = (abs(sizes[0]) or 0.1,
                      abs(sizes[1]) or abs(sizes[0]) or 0.1,
                      abs(sizes[2]) or abs(sizes[0]) or 0.1)

        default = (1.0, 1.0, 1.0, 1.0)
        self.colors = (record.get('color_init') or default,
                       record.get('color_mid') or record.get('color_init') or default,
                       record.get('color_end') or default)

        self.size_mid = record.get('size_anim_mid')
        self.color_mid = record.get('color_anim_mid')
        self.alpha_mid = record.get('alpha_anim_mid')
        self.size_mid = 0.5 if self.size_mid is None else self.size_mid
        self.color_mid = 0.5 if self.color_mid is None else self.color_mid
        self.alpha_mid = 0.5 if self.alpha_mid is None else self.alpha_mid
        self.size_hold = record.get('size_hold') or 0.0
        self.color_hold = record.get('color_hold') or 0.0
        self.alpha_hold = record.get('alpha_hold') or 0.0

        angle_x = record.get('emit_angle_x') or 0.0
        angle_y = record.get('emit_angle_y') or 0.0
        direction = (math.sin(angle_x) * math.cos(angle_y),
                     math.cos(angle_x) * math.cos(angle_y),
                     math.sin(angle_y))
        length = math.sqrt(sum(value * value for value in direction)) or 1.0
        self.direction = tuple(value / length for value in direction)

    def _ms(self, now):
        if self.clip is None or self.clip_duration_ms <= 0.0:
            return None
        elapsed = min(now*1000.,self.clip_duration_ms) if getattr(self.clip,'flags',0)&1 else (now * 1000.0) % self.clip_duration_ms
        return self.clip_start_ms + elapsed

    def _sample(self, name, now, fallback):
        reference = self.refs.get(name)
        ms = self._ms(now)
        if reference is None or ms is None:
            return fallback
        value = anim_sampling.reference_value(reference, self.clip, ms)
        if value is None:
            return fallback
        return anim_sampling.as_float(value, fallback)

    def _sample_vec(self, name, now, size, fallback):
        reference = self.refs.get(name)
        ms = self._ms(now)
        if reference is None or ms is None:
            return fallback
        value = anim_sampling.reference_value(reference, self.clip, ms)
        if value is None:
            return fallback
        return anim_sampling.as_vec(value, size)

    def _sample_color(self, name, now, fallback):
        reference = self.refs.get(name)
        ms = self._ms(now)
        if reference is None or ms is None:
            return fallback
        value = anim_sampling.reference_value(reference, self.clip, ms)
        if value is None:
            return fallback
        return anim_sampling.as_rgba(value, fallback)

    @property
    def spawn_rate(self):
        if self.rate is None:
            return 8.0
        return max(0.0, self.rate)

    def _rate_is_tracked(self):
        reference = self.refs.get('emit_rate')
        header = getattr(reference, 'header', None) if reference is not None else None
        anim_id = getattr(header, 'id', None) if header is not None else None
        if anim_id is None or self.clip is None:
            return False
        return anim_id in getattr(self.clip, 'tracks', {})

    def _within_kill_sphere(self, particle, now):
        if self.distance_limit <= 0.0:
            return True
        if self.rotation_flags and not (self.rotation_flags & 0x4):
            return True
        px, py, pz = particle.position(now)
        ox, oy, oz = (self.matrix[0][3], self.matrix[1][3], self.matrix[2][3]) if self.world_space else (0.0, 0.0, 0.0)
        dx, dy, dz = px - ox, py - oy, pz - oz
        return (dx * dx + dy * dy + dz * dz) <= self.distance_limit * self.distance_limit

    def _prepump(self, now, budget):
        """Art Tools §19 Simulate Init (Pre-pump): populate steady-state cloud at t=0."""
        rate = self.spawn_rate
        if self.refs.get('emit_rate') is not None:
            rate = max(0.0, self._sample('emit_rate', now, self.spawn_rate))
        if rate <= 0.0:
            return
        span = min(max(0.05, float(self.lifespan or 1.0)), 5.0)
        step_dt = 1.0 / 30.0
        steps = max(1, int(math.ceil(span / step_dt)))
        t = now - steps * step_dt
        for _ in range(steps):
            t += step_dt
            self.accumulator += rate * self.rate_scale * step_dt
            count = int(self.accumulator)
            self.accumulator -= count
            room = max(0, budget - len(self.particles))
            if self.emit_max:
                room = min(room, max(0, self.emit_max - len(self.particles)))
            for _i in range(min(count, room, MAX_PARTICLES)):
                p = self._spawn(t)
                if p is not None and p.death > now and self._within_kill_sphere(p, now):
                    self.particles.append(p)
        self.particles = [p for p in self.particles if p.death > now and self._within_kill_sphere(p, now)]

    def step(self, now, dt, budget=MAX_PARTICLES):
        if not self.started and (self.flags & 0x4000000):
            self._prepump(now, budget)
        for particle in self.particles:
            if particle.motion is not None and particle.motion.collisions:particle.motion.sample(now)
        self.particles = [particle for particle in self.particles
                          if particle.death > now and self._within_kill_sphere(particle, now)]

        rate = self.spawn_rate
        if self.refs.get('emit_rate') is not None:
            rate = max(0.0, self._sample('emit_rate', now, self.spawn_rate))
            # a rate reference with no track anywhere (and a zero default) means
            # the game drives this emitter, so fill it to capacity instead
            if rate <= 0.0 and self.use_fallback_rate:
                rate = self.fallback_rate
        self.accumulator += rate * self.rate_scale * dt
        count = int(self.accumulator)
        self.accumulator -= count
        times=[now]*min(count,MAX_PARTICLES)+self.burst_times(now-dt,now)
        times.sort();self.started=True
        room = max(0, budget - len(self.particles))
        if self.emit_max:
            # the game caps the alive count per system, which is why its cloud
            # plateaus instead of growing without bound
            room = min(room, max(0, self.emit_max - len(self.particles)))
        # Refresh evaluated geometry once per simulation step, not per spawn.
        if times and room and self.mesh_sampler and hasattr(self.mesh_sampler,'refresh'):
            self.mesh_sampler.refresh()
        for birth in times[:room]:
            particle=self._spawn(birth)
            if particle is not None and particle.motion is not None and particle.motion.collisions:
                particle.motion.sample(now)
            if particle is not None and particle.death>now:self.particles.append(particle)

    def burst_times(self,start,end):
        """Art Tools §19: each changed nonzero Squirt key fires once."""
        ref=self.refs.get('emit_count')
        track=self.clip.tracks.get(ref.header.id) if self.clip and ref else None
        if track is None:
            count=int(getattr(ref,'default',self.record.get('emit_count',0)))
            return [start]*min(MAX_PARTICLES,max(0,count)) if not self.started else []
        events=[];previous=0
        for ms,value in zip(track.frames,track.values):
            count=int(value)
            if self.clip_start_ms<=ms<=self.clip_start_ms+self.clip_duration_ms and count>0 and count!=previous:
                events.append(((ms-self.clip_start_ms)/1000.,min(MAX_PARTICLES,count)))
            previous=count
        duration=self.clip_duration_ms/1000.
        loops=range(max(0,int(start/duration)),int(end/duration)+1) if duration>0 and not getattr(self.clip,'flags',0)&1 else (0,)
        result=[]
        for loop in loops:
            for time,count in events:
                time+=loop*duration
                if start<time<=end+1e-12 or (not self.started and time==start):result.extend([time]*count)
        return result

    def _spawn(self, now):
        rng = self.random
        from .particle_curves import overlay
        def variation(name):
            prefix=name+'_var_'
            return overlay(int(self.record.get(prefix+'shape',0)),
                self._sample(prefix+'amplitude',now,self.record.get(prefix+'amplitude',0.)),
                self._sample(prefix+'frequency',now,self.record.get(prefix+'frequency',0.)),now,rng,self.record.get('index',0))

        lifespan = self._sample('lifespan', now, self.lifespan)
        lifespan_random = abs(self._sample('lifespan_random', now,
                                           self.lifespan_random))
        speed_value = self._sample('emit_speed', now, self.speed)
        speed_random = abs(self._sample('emit_speed_random', now,
                                        self.speed_random))
        life = max(0.01,rng.uniform(lifespan,lifespan_random) if self.record.get('lifespan_randomize') else lifespan)
        speed = (rng.uniform(speed_value,speed_random) if self.record.get('emit_speed_randomize') else speed_value)+variation('speed')

        shape_size = self._sample_vec('emit_shape_size', now, 3, self.shape_size)
        shape_cutout = self._sample_vec('emit_shape_size_cutout', now, 3,
                                        self.shape_size_cutout)
        radius = abs(self._sample('emit_shape_radius', now, self.shape_radius))
        radius_cutout = abs(self._sample('emit_shape_radius_cutout', now,
                                         self.shape_radius_cutout))
        if self.spread != 1.0:
            # concentrating the spawn area is what turns sparse dots into the
            # dense pool the viewer shows
            shape_size = tuple(component * self.spread for component in shape_size)
            shape_cutout = tuple(component * self.spread
                                 for component in shape_cutout)
            radius *= self.spread
            radius_cutout *= self.spread
        use_cutout = bool(self.flags & 0x10) if self.has_flags else True
        if self.emit_shape == 6:
            smin = self._sample('spline_bounds_min', now, self.spline_bounds_min)
            smax = self._sample('spline_bounds_max', now, self.spline_bounds_max)
            offset = spline_position(rng, self.spline_points, smin, smax)
        else:
            offset = area_position(rng, self.emit_shape, shape_size, shape_cutout,
                                   radius, radius_cutout, use_cutout=use_cutout)
        surface=self.mesh_sampler(rng) if self.emit_shape==7 and self.mesh_sampler else None
        if self.emit_shape==7 and surface is None:return None

        angle_x = self._sample('emit_angle_x', now, self.angle_x)+variation('yaw')
        angle_y = self._sample('emit_angle_y', now, self.angle_y)+variation('pitch')
        spread_x = abs(self._sample('emit_spread_x', now, self.spread_x)+variation('spread_x'))
        spread_y = abs(self._sample('emit_spread_y', now, self.spread_y)+variation('spread_y'))

        if self.emit_type == 1:
            direction = random_unit(rng)
            if any(offset):
                length = math.sqrt(sum(value * value for value in offset)) or 1.0
                direction = tuple(value / length for value in offset)
        elif self.emit_type == 2:
            z_dir = -1.0 if offset[2] < 0.0 else (1.0 if offset[2] > 0.0 else rng.choice((-1.0, 1.0)))
            direction = (0.0, 0.0, z_dir)
        elif self.emit_type == 3:
            direction = random_unit(rng)
        elif self.emit_type == 4:
            direction = (0.0, 0.0, 1.0)
        else:
            direction = emission_direction(angle_x, angle_y, spread_x, spread_y,
                                          rng)

        if surface is not None:
            origin,normal=surface
            velocity=tuple(v*speed for v in (normal if self.emit_type==4 else transform_direction(self.matrix,*direction)))
            if not self.world_space:
                inverse=inverse_affine(self.matrix)
                origin=transform_point(inverse,*origin)
                velocity=transform_direction(inverse,*velocity)
        elif not self.world_space:
            origin = offset
            velocity = tuple(value * speed for value in direction)
        else:
            origin = transform_point(self.matrix, *offset)
            velocity = transform_direction(self.matrix, *direction)
            velocity = tuple(value * speed for value in velocity)

        sizes = self._sample_vec('size', now, 3, self.sizes)
        colors = (self._sample_color('color_init', now, self.colors[0]),
                  self._sample_color('color_mid', now, self.colors[1]),
                  self._sample_color('color_end', now, self.colors[2]))
        sizes2=self._sample_vec('size2',now,3,self.record.get('size2',sizes))
        amount=rng.random() if self.record.get('size_randomize') else 0.;offset_size=variation('size')
        sizes=tuple(a+(b-a)*amount+offset_size for a,b in zip(sizes,sizes2))
        tint=rng.random() if self.record.get('color_randomize') else 0.
        alpha=rng.random() if self.record.get('alpha_randomize') else 0.;alpha_offset=variation('alpha')
        colors2=[self._sample_color('color2_'+label,now,self.record.get('color2_'+label,colors[i])) for i,label in enumerate(('init','mid','end'))]
        colors=tuple(tuple(a+(b-a)*(alpha if c==3 else tint)+(alpha_offset if c==3 else 0.) for c,(a,b) in enumerate(zip(first,second))) for first,second in zip(colors,colors2))
        mass=self.record.get('mass',1.)
        if self.record.get('mass_randomize'):mass=rng.uniform(mass,self.record.get('mass2',mass))
        particle=Particle(origin, velocity, now, life, sizes, colors,
                        1/max(.0001,mass) if 'mass' in self.record else self.inv_mass, self.drag, (0.0, 0.0, self.gravity),
                        self.size_mid, self.color_mid, self.alpha_mid,
                        self.size_hold, self.color_hold, self.alpha_hold,
                        self.kind, self.tail)
        particle.size_mode=int(self.record.get('size_smoothing',0));particle.color_mode=int(self.record.get('color_smoothing',0))
        particle.rotation_mode=int(self.record.get('rotation_smoothing',0))
        rotation=self._sample_vec('rotation',now,3,self.record.get('rotation',(0.,0.,0.)))
        rotation2=self._sample_vec('rotation2',now,3,self.record.get('rotation2',rotation))
        amount=rng.random() if self.record.get('rotation_randomize') else 0.;offset_rotation=variation('rotation')
        particle.rotations=tuple(a+(b-a)*amount+offset_rotation for a,b in zip(rotation,rotation2))
        particle.rotation_mid=self.record.get('rotation_anim_mid',.5);particle.rotation_hold=self.record.get('rotation_hold',0.)
        if not self.world_space:particle.space=self
        particle.noise=tuple(float(self.record.get('noise_'+name,0.)) for name in ('amplitude','frequency','cohesion','edge'))
        if self.motion_factory is not None:particle.motion=self.motion_factory(particle,self)
        return particle

    def __len__(self):
        return len(self.particles)


class Simulator:
    """All emitters of one model."""

    def __init__(self, records, seed=1, clip=None):
        self.clip = clip
        start = float(getattr(clip, 'start_ms', 0.0)) if clip is not None else 0.0
        end = float(getattr(clip, 'end_ms', 0.0)) if clip is not None else 0.0
        duration = max(1.0, end - start) if clip is not None else 0.0
        self.emitters = [Emitter(record, seed, clip, start, duration)
                         for record in records]

        # Emitters left at zero are usually just unused (PsiStorm has two of
        # them), so only saturate when the model as a whole would stay empty -
        # that is the case the game drives through its actor system.
        if self.emitters and not any(
                (emitter.spawn_rate or 0.0) > 0.0 for emitter in self.emitters):
            for emitter in self.emitters:
                emitter.use_fallback_rate = not (emitter.record.get('emit_count') or
                    (clip and emitter.refs.get('emit_count') and emitter.refs['emit_count'].header.id in clip.tracks))
        self.time = 0.0

    def __bool__(self):
        return any(emitter.spawn_rate > 0.0 for emitter in self.emitters)

    def set_matrix(self, bone_index, matrix):
        for emitter in self.emitters:
            if emitter.bone == bone_index:
                emitter.matrix = matrix

    def reset(self):
        for emitter in self.emitters:
            emitter.particles.clear()
            emitter.accumulator = 0.0
            emitter.started=False;emitter.random.seed(emitter.seed)
        self.time = 0.0

    def advance(self, dt, budget=MAX_PARTICLES):
        dt = max(0.0, min(0.1, dt))
        self.time += dt
        for emitter in self.emitters:
            other_count=sum(len(e) for e in self.emitters if e is not emitter)
            emitter.step(self.time, dt, max(0,budget-other_count))

    def preroll(self, seconds=1.0, step=1.0 / 30.0):
        elapsed = 0.0
        while elapsed < seconds:
            self.advance(step)
            elapsed += step

    @property
    def particle_count(self):
        return sum(len(emitter) for emitter in self.emitters)

    def positions(self, now=None):
        """Flat lists for a GPU point batch: positions, colours, sizes."""
        now = self.time if now is None else now
        points = []
        colors = []
        sizes = []
        for emitter in self.emitters:
            for particle in emitter.particles:
                points.append(particle.position(now))
                colors.append(particle.color(now))
                sizes.append(particle.size(now))
        return points, colors, sizes
