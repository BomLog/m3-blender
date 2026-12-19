# -*- coding: utf-8 -*-
"""The viewer's particle vertex shader, ported to Blender's GPU API.

``m3_shaders.PARTICLE_VERTEX_SHADER`` evaluates particles analytically on the
GPU: birth/velocity/death, the three size and colour ramps, and the atlas cell
that advances with the particle's age.  This module keeps that maths and only
changes the plumbing: Blender takes the per-vertex data through

    vertex_in  (particle records, one duplicate per corner)
    uniforms   (camera axes, ramp mid points, atlas grid, ...)
    sampler    (the effect texture)

so a viewport draw can show exactly what the viewer shows, without baking.
"""

import math
import struct

import bpy
import gpu
from gpu.types import GPUShaderCreateInfo, GPUStageInterfaceInfo, GPUUniformBuf

#: vertex attribute layout, floats per vertex (two triangles per particle)
ATTRIBUTES = (
    ('pos_birth', 'VEC4'),      # xyz spawn position, w birth time
    ('vel_death', 'VEC4'),      # xyz velocity, w death time
    ('size_keys', 'VEC4'),           # start/mid/end size, pinned end scale
    ('rot_keys', 'VEC4'),            # flipbook start/mid/end, random start cell
    ('color0', 'VEC4'),
    ('color1', 'VEC4'),
    ('color2', 'VEC4'),
    ('axis_right', 'VEC4'),          # xyz orientation axis, w inverse mass
    ('axis_up', 'VEC4'),
    ('corner_xy', 'VEC2'),         # -1..1 quad corner
    ('tint_color', 'VEC4'),           # vertex colour of the particle
)

PARAMS_TYPEDEF = """
struct ParticleParams {
    vec4 mid;        /* xyz = size/color/alpha mid, w = time */
    vec4 hold;       /* xyz = size/color/alpha hold, w = scale */
    vec4 cam_right;  /* xyz = camera right, w = drag */
    vec4 cam_up;     /* xyz = camera up, w = tailLength */
    vec4 cam_dir;    /* xyz = camera dir, w = coverage */
    vec4 accel;      /* xyz = accel, w = unused */
    vec4 flip;       /* start, mid, end, midTime */
    vec4 flip_grid;  /* cols, invCols, invRows, rows */
    ivec4 modes;     /* x = sizeInterp, y = colorInterp, z = type, w = fixedTail */
    ivec4 flags;     /* x = flipOn, yzw = unused */
};
"""

VERTEX_SHADER = """
/* Physics and ramps follow m3_shaders.PARTICLE_VERTEX_SHADER. */

float interpKey(float age, vec3 v, float mid, float hold, int mode) {
    mid = clamp(mid, 0.0001, 0.9999);
    if (mode == 2) {
        float u = 1.0 - age;
        return u * u * v.x + 2.0 * u * age * v.y + age * age * v.z;
    }
    if (mode == 0 || mode == 1) {
        float t = age < mid ? age / mid : (age - mid) / (1.0 - mid);
        if (mode == 1) t = t * t * (3.0 - 2.0 * t);
        return age < mid ? mix(v.x, v.y, t) : mix(v.y, v.z, t);
    }
    float t0 = mid - hold;
    float t1 = mid + hold;
    if (mode == 3) {
        if (age < t0) return mix(v.x, v.y, age / max(t0, 0.0001));
        if (age < t1) return v.y;
        return mix(v.y, v.z, (age - t1) / max(1.0 - t1, 0.0001));
    }
    return v.y;
}

vec3 physicsOffset(float t, vec3 v0, vec3 accel, float drag, float invMass) {
    float k = max(drag, 0.01) * invMass;
    float e = exp(-k * t);
    vec3 outv;
    for (int i = 0; i < 3; ++i) {
        float terminal = accel[i] / k;
        outv[i] = (v0[i] - terminal) * (1.0 - e) / k + terminal * t;
    }
    return outv;
}

vec3 safeNormalize(vec3 v, vec3 fallback) {
    return length(v) < 0.00001 ? fallback : normalize(v);
}

vec3 rotateAbout(vec3 v, vec3 axis, float angle) {
    float c = cos(angle);
    float s = sin(angle);
    return v * c + cross(axis, v) * s + axis * dot(axis, v) * (1.0 - c);
}

void main() {
    float u_time = u_params.mid.w;
    vec4 u_mid = u_params.mid;
    vec4 u_hold = u_params.hold;
    float u_scale = u_params.hold.w;
    vec3 u_camRight = u_params.cam_right.xyz;
    float u_drag = u_params.cam_right.w;
    vec3 u_camUp = u_params.cam_up.xyz;
    float u_tailLength = u_params.cam_up.w;
    vec3 u_camDir = u_params.cam_dir.xyz;
    vec3 u_accel = u_params.accel.xyz;
    vec4 u_flip = u_params.flip;
    vec4 u_flipGrid = u_params.flip_grid;
    int u_sizeInterp = u_params.modes.x;
    int u_colorInterp = u_params.modes.y;
    int u_type = u_params.modes.z;
    int u_fixedTail = u_params.modes.w;
    int u_flipOn = u_params.flags.x;

    float life = max(vel_death.w - pos_birth.w, 0.0001);
    float age = clamp((u_time - pos_birth.w) / life, 0.0, 1.0);
    float size = interpKey(age, size_keys.xyz, u_mid.x, u_hold.x, u_sizeInterp) * 0.5;
    vec4 colour = vec4(
        interpKey(age, vec3(color0.r, color1.r, color2.r), u_mid.y, u_hold.y, u_colorInterp),
        interpKey(age, vec3(color0.g, color1.g, color2.g), u_mid.y, u_hold.y, u_colorInterp),
        interpKey(age, vec3(color0.b, color1.b, color2.b), u_mid.y, u_hold.y, u_colorInterp),
        interpKey(age, vec3(color0.a, color1.a, color2.a), u_mid.z, u_hold.z, u_colorInterp));

    vec3 offset = physicsOffset(u_time - pos_birth.w, vel_death.xyz, u_accel,
                                u_drag, max(axis_right.w, 0.0001));
    vec3 pos = pos_birth.xyz + offset;
    vec3 velocity = vel_death.xyz;

    vec2 c = corner_xy;
    vec3 right = u_camRight;
    vec3 up = u_camUp;
    float scaled = size * u_scale * size_keys.w;

    if (u_type == 1 || u_type == 10) {
        vec3 dir = safeNormalize(velocity, vec3(0.0, 0.0, 1.0));
        right = safeNormalize(cross(u_camDir, dir), u_camRight);
        float len = u_fixedTail != 0 ? u_tailLength
                                     : max(u_tailLength, length(velocity) * u_tailLength);
        dir *= len;
        pos += (c.x * right + c.y * dir) * scaled;
        if (u_type == 10) pos -= scaled * dir;
    } else if (u_type == 2 || u_type == 3 || u_type == 7 || u_type == 8) {
        vec3 forward = u_type == 3 ? axis_right.xyz : velocity;
        forward = safeNormalize(forward, vec3(0.0, 0.0, 1.0));
        right = safeNormalize(cross(vec3(0.0, 0.0, 1.0), forward), u_camRight);
        up = safeNormalize(cross(forward, right), u_camUp);
        pos += (c.x * right + c.y * up) * scaled;
    } else if (u_type == 5 || u_type == 6) {
        vec3 n = vec3(0.0, 0.0, 1.0);
        vec3 dir = u_type == 5 ? axis_right.xyz : safeNormalize(velocity, vec3(1.0, 0.0, 0.0));
        vec3 proj = dir - dot(dir, n) * n;
        if (dot(proj, proj) < 0.01) proj = vec3(1.0, 0.0, 0.0);
        proj = normalize(proj);
        vec3 r = cross(proj, n);
        if (u_type == 6) {
            proj *= max(u_tailLength, length(velocity) * u_tailLength);
        }
        pos += (c.x * r + c.y * proj) * scaled;
    } else {
        pos += (c.x * right + c.y * up) * scaled;
    }

    /* particle.fx EmitParticleUV */
    vec2 uv = c * vec2(0.5, -0.5) + vec2(0.5);
    vec2 flip = uv;
    if (u_flipOn != 0) {
        float frame;
        float mid = max(u_flip.w, 0.0001);
        if (age <= u_flip.w) {
            frame = u_flip.x + floor((u_flip.y - u_flip.x) * (age / mid) + 0.5);
        } else {
            frame = u_flip.y + floor((u_flip.z - u_flip.y) * ((age - u_flip.w) /
                                                              max(1.0 - u_flip.w, 0.0001)) + 0.5);
        }
        frame += floor(rot_keys.w);
        float cols = max(u_flipGrid.x, 1.0);
        float rows = max(u_flipGrid.w, 1.0);
        frame = mod(frame, cols * rows);
        float cx = mod(frame, cols);
        float cy = floor(frame / cols);
        flip = uv * u_flipGrid.yz + vec2(cx * u_flipGrid.y, cy * u_flipGrid.z);
    }

    v_color = colour * tint_color;
    v_uv = uv;
    v_flip = flip;
    gl_Position = mvp * vec4(pos, 1.0);
}
"""

FRAGMENT_SHADER = """
void main() {
    vec4 texel = texture(image0, v_flip);
    vec4 colour = texel * v_color;
    /* the game adds these layers; alpha keeps it visible in EEVEE too */
    float coverage = clamp(max(max(colour.r, colour.g), colour.b), 0.0, 1.0)
                   * u_params.cam_dir.w;
    fragColor = vec4(colour.rgb * colour.a, colour.a * coverage);
}
"""


def _interface():
    interface = GPUStageInterfaceInfo('sc2_m3_ref_out')
    interface.smooth('VEC4', 'v_color')
    interface.smooth('VEC2', 'v_uv')
    interface.smooth('VEC2', 'v_flip')
    return interface


def _create_info():
    """Bind attributes, outputs, 64B push constant + std140 UBO (Vulkan/OpenGL safe)."""
    info = GPUShaderCreateInfo()
    info.typedef_source(PARAMS_TYPEDEF)
    for index, (name, kind) in enumerate(ATTRIBUTES):
        info.vertex_in(index, kind, name)
    info.vertex_out(_interface())
    info.fragment_out(0, 'VEC4', 'fragColor')
    info.push_constant('MAT4', 'mvp')
    info.uniform_buf(0, 'ParticleParams', 'u_params')
    info.sampler(0, 'FLOAT_2D', 'image0')
    info.vertex_source(VERTEX_SHADER)
    info.fragment_source(FRAGMENT_SHADER)
    return info


def pack_params(
    *,
    time=0.0,
    mid=(0.5, 0.5, 0.5),
    hold=(0.0, 0.0, 0.0),
    cam_right=(1.0, 0.0, 0.0),
    cam_up=(0.0, 1.0, 0.0),
    cam_dir=(0.0, 0.0, -1.0),
    accel=(0.0, 0.0, 0.0),
    drag=0.4,
    scale=1.0,
    tail_length=1.0,
    coverage=0.9,
    size_interp=0,
    color_interp=0,
    particle_type=0,
    fixed_tail=0,
    flip=(0.0, 1.0, 0.0, 0.5),
    flip_grid=(1.0, 1.0, 1.0, 1.0),
    flip_on=0,
):
    """Pack ``ParticleParams`` into std140-aligned 160-byte buffer."""
    return struct.pack(
        '<32f8i',
        float(mid[0]), float(mid[1]), float(mid[2]), float(time),
        float(hold[0]), float(hold[1]), float(hold[2]), float(scale),
        float(cam_right[0]), float(cam_right[1]), float(cam_right[2]), float(drag),
        float(cam_up[0]), float(cam_up[1]), float(cam_up[2]), float(tail_length),
        float(cam_dir[0]), float(cam_dir[1]), float(cam_dir[2]), float(coverage),
        float(accel[0]), float(accel[1]), float(accel[2]), 0.0,
        float(flip[0]), float(flip[1]), float(flip[2]), float(flip[3]),
        float(flip_grid[0]), float(flip_grid[1]), float(flip_grid[2]), float(flip_grid[3]),
        int(size_interp), int(color_interp), int(particle_type), int(fixed_tail),
        int(flip_on), 0, 0, 0,
    )


_CACHE = {}


def shader():
    if 'shader' not in _CACHE:
        _CACHE['shader'] = gpu.shader.create_from_info(_create_info())
    return _CACHE['shader']


def uniform_buffer(data):
    ubo = _CACHE.get('ubo')
    if ubo is None:
        ubo = GPUUniformBuf(data)
        _CACHE['ubo'] = ubo
    else:
        ubo.update(data)
    return ubo


def clear():
    _CACHE.clear()


def vertex_count(particles):
    return len(particles) * 6


def build_vertices(particles, now, scale=1.0, tint=(1.0, 1.0, 1.0, 1.0)):
    """Per-attribute vertex buffers for ``particles`` (six corners each).

    Each attribute maps to a list of ``len(particles) * 6`` tuples, matching
    ``gpu_extras.batch.batch_for_shader`` expectations.
    """
    corners = ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0),
               (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    tint4 = (float(tint[0]), float(tint[1]), float(tint[2]), float(tint[3]))
    data = {name: [] for name, _kind in ATTRIBUTES}
    for particle in particles:
        birth = float(getattr(particle, 'birth', 0.0))
        death = float(getattr(particle, 'death', 0.0))
        spawn = particle.spawn
        system = getattr(particle, '_system', None)
        matrix = getattr(particle, '_matrix', None)
        module = getattr(particle, '_module', None)
        local_space = bool(matrix and module and not getattr(system, 'world_space', 0))
        if local_space:
            spawn = module.transform_point(matrix, spawn)
            raw_vel = getattr(particle, '_vel', None)
            velocity = (module.transform_vector(matrix, raw_vel)
                        if raw_vel is not None else particle.velocity(now))
            bone_scale = math.sqrt(max(sum(matrix[i + j] ** 2 for j in range(3))
                                       for i in (0, 4, 8)))
        else:
            raw_vel = getattr(particle, '_vel', None)
            velocity = raw_vel if raw_vel is not None else particle.velocity(now)
            bone_scale = 1.0
        sizes = particle.size_keys
        flip = particle.flip_keys
        colors = particle.color_keys
        right = particle.right_axis
        up = particle.up_axis
        inv_mass = max(1e-4, float(getattr(particle, 'inv_mass', 1.0)))
        pinned = float(getattr(particle, 'pinned_end_scale', 1.0)) * float(scale) * bone_scale
        pos_birth = (float(spawn[0]), float(spawn[1]), float(spawn[2]), birth)
        vel_death = (float(velocity[0]), float(velocity[1]), float(velocity[2]), death)
        size_keys = (float(sizes[0]), float(sizes[1]), float(sizes[2]), pinned)
        rot_keys = (float(flip[0]), float(flip[1]), float(flip[2]), float(flip[3]))
        c0 = (float(colors[0][0]), float(colors[0][1]), float(colors[0][2]), float(colors[0][3]))
        c1 = (float(colors[1][0]), float(colors[1][1]), float(colors[1][2]), float(colors[1][3]))
        c2 = (float(colors[2][0]), float(colors[2][1]), float(colors[2][2]), float(colors[2][3]))
        axis_right = (float(right[0]), float(right[1]), float(right[2]), inv_mass)
        axis_up = (float(up[0]), float(up[1]), float(up[2]), 0.0)
        for corner_x, corner_y in corners:
            data['pos_birth'].append(pos_birth)
            data['vel_death'].append(vel_death)
            data['size_keys'].append(size_keys)
            data['rot_keys'].append(rot_keys)
            data['color0'].append(c0)
            data['color1'].append(c1)
            data['color2'].append(c2)
            data['axis_right'].append(axis_right)
            data['axis_up'].append(axis_up)
            data['corner_xy'].append((corner_x, corner_y))
            data['tint_color'].append(tint4)
    return data


def attribute_format():
    """``GPUVertBuf`` format list: one entry per attribute, floats expanded."""
    sizes = {'VEC4': 4, 'VEC3': 3, 'VEC2': 2, 'FLOAT': 1}
    return [(name, ['F32'] * sizes[kind]) for name, kind in ATTRIBUTES]


# --- CPU evaluation, mirroring the vertex shader ---------------------------

def age_of(particle, now):
    span = max(1e-4, particle.death - particle.birth)
    return min(1.0, max(0.0, (now - particle.birth) / span))


def interp_key(age, values, mid, hold, mode):
    """``interp()`` from the viewer shader, for the three point ramps."""
    mid = min(max(mid, 0.0001), 0.9999)
    if mode == 2:
        u = 1.0 - age
        return u * u * values[0] + 2.0 * u * age * values[1] + age * age * values[2]
    if mode in (0, 1):
        if age < mid:
            t = age / mid
            if mode == 1:
                t = t * t * (3.0 - 2.0 * t)
            return values[0] + (values[1] - values[0]) * t
        t = (age - mid) / max(1.0 - mid, 1e-4)
        if mode == 1:
            t = t * t * (3.0 - 2.0 * t)
        return values[1] + (values[2] - values[1]) * t
    t0 = mid - hold
    t1 = mid + hold
    if mode == 3:
        if age < t0:
            return values[0] + (values[1] - values[0]) * (age / max(t0, 1e-4))
        if age < t1:
            return values[1]
        return values[1] + (values[2] - values[1]) * ((age - t1) / max(1.0 - t1, 1e-4))
    return values[1]


def size_at(particle, age, mid=0.5, hold=0.0, mode=0):
    keys = particle.size_keys
    return interp_key(age, (keys[0], keys[1], keys[2]), mid, hold, mode) * 0.5


def color_at(particle, age, mid=0.5, hold=0.0, mode=0):
    keys = particle.color_keys
    return tuple(interp_key(age, (keys[0][c], keys[1][c], keys[2][c]),
                            mid, hold, mode) for c in range(4))


def position_at(particle, now):
    return particle.position(now)


def flip_cell(particle, age, mid=0.5, cols=1, rows=1):
    """Atlas cell origin ``(u, v)`` for this particle, as the shader computes it."""
    if cols <= 1 and rows <= 1:
        return (0.0, 0.0)
    keys = particle.flip_keys
    start, middle, end, random_start = keys[0], keys[1], keys[2], keys[3]
    point = min(max(mid, 0.0001), 0.9999)
    if age <= point:
        frame = start + math.floor((middle - start) * (age / point) + 0.5)
    else:
        frame = middle + math.floor((end - middle)
                                    * ((age - point) / max(1.0 - point, 0.0001)) + 0.5)
    frame += math.floor(random_start)
    # frame indices can be negative in the data; the game's textures repeat, while
    # Blender's GPU textures clamp, so wrap into the atlas instead
    total = max(1, cols) * max(1, rows)
    index = int(frame) % total
    cell_x = index % max(cols, 1)
    cell_y = index // max(cols, 1)
    return (cell_x / max(cols, 1), cell_y / max(rows, 1))

