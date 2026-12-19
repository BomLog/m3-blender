# -*- coding: utf-8 -*-
"""Real-time particle preview drawn over the viewport.

The simulation lives in ``core/particle_sim.py``; this module feeds it the posed
bone matrices, advances it from a timer and draws the particles with a small
custom point shader (builtin shader names are not stable across versions, so the
GLSL is ours).

State is module level because the draw handler is a plain callback.
"""

import os
import time

import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from ..core import effects as core_effects
from ..core import materials as core_materials
from ..core import anim_sampling
from ..core import animations as core_animations
from ..core import particle_sim
from ..core.document import M3Document
from . import archive
from . import reference_shader
from . import reference_sim
from .convert import rot_fix_matrix_transpose

# Blender 5.x builds shaders from a descriptor: attributes and varyings are
# declared through the descriptor, so the GLSL only contains main().
VERTEX_SHADER = """
void main()
{
    gl_Position = mvp * vec4(pos, 1.0);
    v_color = color;
    v_uv = uv;
    v_uv2 = uv2;
}
"""

FRAGMENT_SHADER = """
void main()
{
    /* flags: x = use vertex colour, y = second layer mode (0 off, 1 add, 2 multiply),
       z = premultiply by alpha (PSMaterial m2.y), w = clamp output (m2.w) */
    vec4 tint = (flags.x > 0.5) ? v_color : vec4(1.0);

    vec4 base = texture(image0, v_uv);
    if (flags.y > 2.5) {
        /* Viewer additive pass: no luminance coverage, no output clamp.
           ADD uses ONE,ONE; ALPHAA alone uses the particle alpha. */
        fragColor = vec4(base.rgb * tint.rgb * flags.z,
                         flags.w > 0.5 ? v_color.a : 1.0);
        return;
    }
    vec3 rgb = base.rgb * tint.rgb;

    if (flags.y > 0.5) {
        vec4 extra = texture(image1, v_uv2);
        if (flags.y < 1.5) {
            rgb += extra.rgb * extra.a;
        } else {
            rgb *= extra.rgb;
        }
    }

    /* Effect textures are authored opaque, so the shape has to come from the
       colour: this is the fade chain of the model shader (result.a * masks),
       with luminance standing in for the missing alpha channel. */
    float luma = max(max(rgb.r, rgb.g), rgb.b);
    float alpha = base.a * luma * tint.a;

    if (flags.z > 0.5) rgb *= alpha;
    if (flags.w > 0.5) rgb = clamp(rgb, 0.0, 1.0);

    fragColor = vec4(rgb, alpha);
}
"""

#: M3 blend mode -> Blender GPU blend state
BLEND_STATES = {
    'OPAQUE': 'NONE',
    'ALPHAB': 'ALPHA',
    'ADD': 'ADDITIVE',
    'ALPHAA': 'ADDITIVE',
    'MOD': 'MULTIPLY',
    'MOD2': 'MULTIPLY',
}

QUAD_UVS = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0),
            (0.0, 0.0), (1.0, 1.0), (0.0, 1.0))

#: a particle smaller than this would vanish at normal zoom
MIN_PIXEL_SIZE = 0.045

#: flipbooks advance one cell at this rate
FLIPBOOK_FPS = 20.0

STATE = {
    'armature': None,
    'simulator': None,
    'handler': None,
    'shader': None,
    'batch': None,
    'last_time': 0.0,
    'last_count': 0,
    'error': '',
    'speed': 1.0,
    'bone_names': [],
    'bone_matrices': {},
}


def built_document(armature):
    """Use current authored effects/curves; untouched imported assets keep their source."""
    raw = archive.load(armature)
    if raw is None:
        return None
    from . import parameter_animation, nodes, track_sets, spline_authoring, effect_transforms
    from . import native_nodes
    if (armature.get('sc2_m3_from_scene') or parameter_animation.bindings(armature) or
            native_nodes.needs_build(armature) or
            track_sets.configured(armature) or
            bool(effect_transforms.helpers(armature)) or
            any(spline_authoring.CONTROLS in child for child in armature.children) or
            any(spline_authoring.SETTINGS in child for child in armature.children) or
            any(child.get(nodes.NODE_PROP) in nodes.SECTION_FIELD for child in armature.children)):
        from . import exporter
        return exporter.build_document(bpy.context,armature)
    from . import clip_edit
    return clip_edit.apply_source_names(M3Document.load_bytes(raw), armature)


def _update_matrices(armature, bone_names):
    """Posed bone matrices in M3 space, as plain nested tuples."""
    matrices = {}
    from . import effect_transforms
    helpers = effect_transforms.helpers(armature)
    world = armature.matrix_world
    for index, name in enumerate(bone_names):
        pose_bone = armature.pose.bones.get(name)
        if pose_bone is None:
            if name in helpers:
                matrix = effect_transforms.preview_matrix(helpers[name], armature)
                matrices[index] = tuple(tuple(row) for row in matrix)
            continue
        matrix = world @ pose_bone.matrix @ rot_fix_matrix_transpose
        matrices[index] = tuple(tuple(row) for row in matrix)
    return matrices


def current_clip(doc, armature):
    """The M3 clip that matches the assigned action, else the first one."""
    try:
        clips = core_animations.read_clips(doc)
    except (KeyError, AttributeError):
        return None
    if not clips:
        return None

    action = armature.animation_data.action if armature.animation_data else None
    wanted = action.get('sc2_m3_clip') if action is not None else None
    if wanted:
        for clip in clips:
            if clip.name == wanted:
                return clip
    return clips[0]


def prepare(armature, bone_names, seed=1):
    doc = built_document(armature)
    if doc is None:
        return None
    bone_names = [core_animations.text_of(doc[bone.name]) for bone in doc[doc.model.bones]]
    records = core_effects.read_particle_instances(doc)
    if not records:
        return None

    clip = current_clip(doc, armature)
    from .particle_forces import Environment
    forces=Environment(armature,doc,clip)

    # Prefer the viewer's own simulator: it is plain Python, so the effect runs
    # exactly as it does in the reference renderer instead of being approximated.
    simulator = None
    info = archive.info(armature) or {}
    raw = doc.to_bytes()
    if reference_sim.enabled() and raw and not forces.matched and not any(r.get('emit_shape')==7 for r in records):
        try:
            backend = reference_sim.ReferenceSimulator(armature, raw)
            materials = core_effects.effect_material_info(doc)
            model_dir = (os.path.dirname(info.get('path', '')) or None)
            backend.apply_materials(materials, model_dir)
            matrices = _update_matrices(armature, bone_names)
            flat = {index: [matrix[row][column] for column in range(4)
                            for row in range(4)]
                    for index, matrix in matrices.items()}
            backend.apply_matrices(flat)
            simulator = backend
            STATE['backend'] = 'reference'
        except Exception as error:  # noqa: BLE001 - fall back to our simulator
            STATE['error'] = 'reference simulator unavailable: %s' % error
            simulator = None
    if simulator is None:
        simulator = particle_sim.Simulator(records, seed=seed, clip=clip)
        from .particle_authoring import configure_simulator
        configure_simulator(simulator,armature,doc)
        forces.configure(simulator)
        STATE['backend'] = 'builtin'

    info = archive.info(armature) or {}
    model_dir = os.path.dirname(info.get('path', '')) or None
    materials = core_effects.effect_material_info(doc)
    for emitter in simulator.emitters:
        material = materials.get(emitter.record.get('material', -1)) or {}
        emitter.material_name = material.get('name', '')
        emitter.blend = material.get('blend', 'OPAQUE')
        emitter.layers = material.get('layers', [])[:2]
        emitter.texture_path = emitter.layers[0]['texture'] if emitter.layers else ''
        # a particle always carries its own colour (the colour tracks), so it is
        # always multiplied in; the material flag enables the same for meshes
        emitter.use_vertex_color = (bool(material.get('vertex_color'))
                                    or emitter.record.get('color_init')
                                    != emitter.record.get('color_end'))
        emitter.model_dir = model_dir

    STATE['armature'] = armature
    STATE['bone_names'] = list(bone_names)
    STATE['simulator'] = simulator
    action = armature.animation_data.action if armature.animation_data else None
    STATE['clip_name'] = action.get('sc2_m3_clip') if action else None
    STATE['error'] = ''
    STATE['textures'] = {}
    STATE['model_dir'] = model_dir
    STATE['hidden_gizmos'] = []
    return simulator


def _white_texture():
    if STATE.get('white') is None:
        image = bpy.data.images.new('sc2_m3_white', 1, 1)
        image.pixels = (1.0, 1.0, 1.0, 1.0)
        image.update()
        STATE['white'] = gpu.texture.from_image(image)
    return STATE['white']


def _texture_path(path, raw=False):
    """GPU texture for a texture path, white when it cannot be resolved."""
    if not path:
        return _white_texture()

    cache = STATE.setdefault('textures', {})
    key = (path, raw)
    if key in cache:
        return cache[key]

    texture = None
    resolved = core_materials.resolve_texture(path, STATE.get('model_dir'))
    if resolved is not None:
        try:
            image = bpy.data.images.load(str(resolved), check_existing=not raw)
            if raw:
                image.colorspace_settings.name = 'Non-Color'
            texture = gpu.texture.from_image(image)
        except (RuntimeError, ValueError):
            texture = None

    texture = texture or _white_texture()
    cache[key] = texture
    return texture


def _texture_for(emitter):
    return _texture_path(getattr(emitter, 'texture_path', ''))


def _premultiply(emitter):
    """PSMaterial m2.y: multiply the colour by the fade before blending."""
    blend = str(getattr(emitter, 'blend', '') or '')
    return 1.0 if blend.startswith('ADD') or blend.startswith('MOD') else 0.0


def _clamp_output(emitter):
    """PSMaterial m2.w: unshaded effect layers clamp to 0..1."""
    return 1.0 if getattr(emitter, 'unshaded', True) else 0.0


def _blend_state(emitter):
    return BLEND_STATES.get(getattr(emitter, 'blend', 'OPAQUE'), 'ALPHA')


def animated_layer_values(layer, seconds, clip=None, duration_ms=0.0):
    """Sample the UV offset / flipbook frame of a layer at ``seconds``."""
    offset = layer.get('uv_offset', (0.0, 0.0))
    frame = None

    if clip is not None and duration_ms > 0.0:
        ms = clip.start_ms + (seconds * 1000.0) % duration_ms
        reference = layer.get('uv_offset_ref')
        if reference is not None:
            value = anim_sampling.reference_value(reference, clip, ms)
            if value is not None:
                offset = anim_sampling.as_vec(value, 2)
        reference = layer.get('uv_flipbook_ref')
        if reference is not None:
            value = anim_sampling.reference_value(reference, clip, ms)
            if value is not None:
                frame = int(anim_sampling.as_float(value, 0.0))

    return offset, frame


def _layer_uvs(layer, seconds=0.0, clip=None, duration_ms=0.0, cell_offset=0):
    """Quad UVs for one layer: offset/tiling, or a flipbook cell."""
    offset, sampled_frame = animated_layer_values(layer, seconds, clip, duration_ms)
    tiling = layer.get('uv_tiling', (1.0, 1.0))
    rows = max(1, int(layer.get('flipbook_rows') or 1))
    cols = max(1, int(layer.get('flipbook_cols') or 1))

    if rows > 1 or cols > 1:
        if sampled_frame is not None:
            frame = sampled_frame % (rows * cols)
        else:
            frame = (int(seconds * FLIPBOOK_FPS) + cell_offset) % (rows * cols)
        cell_u = 1.0 / cols
        cell_v = 1.0 / rows
        base_u = (frame % cols) * cell_u
        base_v = (frame // cols) * cell_v
        return [(base_u + u * cell_u, base_v + v * cell_v) for u, v in QUAD_UVS]

    offset_u, offset_v = offset
    tiling_u, tiling_v = tiling
    return [(offset_u + u * tiling_u, offset_v + v * tiling_v) for u, v in QUAD_UVS]


def _layer_mode(layer):
    """0 = not drawn, 1 = additive, 2 = multiply."""
    if layer is None:
        return 0
    if layer.get('multiply'):
        return 2
    if layer.get('add'):
        return 1
    return 1 if layer.get('slot') in ('emis1', 'emis2') else 0


def _create_info():
    """Shader descriptor: attributes, varyings, push constants and two textures."""
    interface = gpu.types.GPUStageInterfaceInfo('sc2_m3_particles')
    interface.smooth('VEC4', 'v_color')
    interface.smooth('VEC2', 'v_uv')
    interface.smooth('VEC2', 'v_uv2')

    info = gpu.types.GPUShaderCreateInfo()
    info.vertex_in(0, 'VEC3', 'pos')
    info.vertex_in(1, 'VEC4', 'color')
    info.vertex_in(2, 'VEC2', 'uv')
    info.vertex_in(3, 'VEC2', 'uv2')
    info.vertex_out(interface)
    info.fragment_out(0, 'VEC4', 'fragColor')
    info.push_constant('MAT4', 'mvp')
    info.push_constant('VEC4', 'flags')
    info.sampler(0, 'FLOAT_2D', 'image0')
    info.sampler(1, 'FLOAT_2D', 'image1')
    info.vertex_source(VERTEX_SHADER)
    info.fragment_source(FRAGMENT_SHADER)
    return info


def _shader():
    if STATE['shader'] is None:
        STATE['shader'] = gpu.shader.create_from_info(_create_info())
    return STATE['shader']


def _billboards(points, colors, sizes, view_matrix,rotations=None):
    """Two triangles per particle, facing the camera."""
    view = view_matrix.to_3x3()
    right = Vector((view[0][0], view[1][0], view[2][0]))
    up = Vector((view[0][1], view[1][1], view[2][1]))
    half_right = right * 0.5
    half_up = up * 0.5

    corners = ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0),
               (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    positions = []
    vertex_colors = []
    import math
    for i,(point, color, size) in enumerate(zip(points, colors, sizes)):
        # at a typical framing a real-size quad is sub-pixel; keep it visible
        centre = Vector(point)
        size = max(size, MIN_PIXEL_SIZE)
        right_offset = half_right * size
        up_offset = half_up * size
        angle=rotations[i] if rotations else 0.
        if angle:
            c,s=math.cos(angle),math.sin(angle)
            right_offset,up_offset=right_offset*c+up_offset*s,up_offset*c-right_offset*s
        for x, y in corners:
            positions.append(tuple(centre + right_offset * x + up_offset * y))
            vertex_colors.append(color)
    return positions, vertex_colors


def draw(view_matrix=None, projection_matrix=None):
    """POST_VIEW draw callback.

    ``view_matrix``/``projection_matrix`` can be passed in for tests; the viewport
    draw passes nothing and takes them from the active 3D view.
    """
    try:
        armature = STATE['armature']
        simulator = STATE['simulator']
        if armature is None or simulator is None:
            return

        if not simulator.particle_count:
            return

        if view_matrix is None:
            region_data = bpy.context.region_data
            # get_model_view_matrix() already is the world -> camera matrix;
            # inverting it (as this used to) projected everything off screen
            view_matrix = (region_data.view_matrix if region_data is not None
                           else gpu.matrix.get_model_view_matrix())
        if projection_matrix is None:
            projection_matrix = gpu.matrix.get_projection_matrix()

        if STATE.get('backend') == 'reference':
            try:
                _draw_reference_quads(simulator, view_matrix, projection_matrix)
                return
            except Exception as error:  # noqa: BLE001 - fall back to our shader
                STATE['error'] = 'reference draw failed: %s' % error

        shader = _shader()
        shader.uniform_float('mvp', projection_matrix @ view_matrix)

        # one draw call per material state: layers, blend mode and tint flags
        groups = {}
        for emitter in simulator.emitters:
            if not emitter.particles:
                continue
            layers = getattr(emitter, 'layers', [])
            first = layers[0] if layers else None
            second = layers[1] if len(layers) > 1 else None
            mode = _layer_mode(second)
            use_vertex_color = 1.0 if getattr(emitter, 'use_vertex_color', False) else 0.0

            key = (first['texture'] if first else '',
                   second['texture'] if second else '', mode,
                   _blend_state(emitter), use_vertex_color)
            group = groups.get(key)
            if group is None:
                group = groups[key] = {
                    'texture0': _texture_path(first['texture'] if first else ''),
                    'texture1': _texture_path(second['texture'] if second else ''),
                    'uv0': _layer_uvs(first, simulator.time) if first else QUAD_UVS,
                    'uv1': _layer_uvs(second, simulator.time) if second else QUAD_UVS,
                    'flags': (use_vertex_color, float(mode),
                              _premultiply(emitter), _clamp_output(emitter)),
                    'blend': key[3],
                    'points': [], 'colors': [], 'sizes': [],'rotations':[],
                }
            now = simulator.time
            for particle in emitter.particles:
                group['points'].append(particle.position(now))
                group['colors'].append(particle.color(now))
                group['sizes'].append(particle.size(now))
                group['rotations'].append(particle.rotation(now) if hasattr(particle,'rotation') else 0.)

        gpu.state.depth_test_set('NONE')
        try:
            for group in groups.values():
                positions, vertex_colors = _billboards(group['points'],
                                                       group['colors'],
                                                       group['sizes'], view_matrix,group['rotations'])
                vertex_uvs = [uv for _point in group['points'] for uv in group['uv0']]
                vertex_uvs2 = [uv for _point in group['points'] for uv in group['uv1']]
                batch = batch_for_shader(shader, 'TRIS', {
                    'pos': positions,
                    'color': vertex_colors,
                    'uv': vertex_uvs,
                    'uv2': vertex_uvs2,
                })

                gpu.state.blend_set(group['blend'])
                shader.uniform_float('flags', group['flags'])
                shader.uniform_sampler('image0', group['texture0'])
                shader.uniform_sampler('image1', group['texture1'])
                batch.draw(shader)
        finally:
            gpu.state.depth_test_set('LESS_EQUAL')
            gpu.state.blend_set('NONE')
    except Exception as error:  # noqa: BLE001 - a draw callback must never raise
        STATE['error'] = f'{type(error).__name__}: {error}'


def _reference_quads(emitter, now, view_matrix):
    """Tessellate one emitter with the viewer's shader maths.

    The maths mirrors ``m3_shaders.PARTICLE_VERTEX_SHADER``: size and colour come
    from the three point ramps, the atlas cell advances with the particle's age
    (plus its random start cell), and the orientation follows ``u_type``.
    """
    from . import reference_shader as ref

    view = view_matrix.to_3x3()
    right_axis = Vector(view[0])
    up_axis = Vector(view[1])
    camera_dir = -Vector(view[2])

    corners = ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0),
               (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    positions = []
    colors = []
    uvs = []
    flips = []

    system = getattr(getattr(emitter, '_emitter', None), 'system', None)
    mid_times = tuple(getattr(system, 'mid_times', (0.5, 0.5, 0.5, 0.5)))
    hold_times = tuple(getattr(system, 'hold_times', (0.0, 0.0, 0.0, 0.0)))
    size_interp = int(getattr(system, 'size_interp', 0) or 0)
    color_interp = int(getattr(system, 'color_interp', 0) or 0)
    # the atlas lives on the material layer, not on the particle system
    layer = emitter.layers[0] if getattr(emitter, 'layers', None) else {}
    flip_cols = int(layer.get('flipbook_cols') or 1) or 1
    flip_rows = int(layer.get('flipbook_rows') or 1) or 1

    for particle in emitter.particles:
        age = ref.age_of(particle, now)
        size = ref.size_at(particle, age, mid_times[0], hold_times[0],
                           size_interp) * STATE.get('scale', 1.0)
        colour = particle.color(now)
        if size <= 0.0:
            continue
        # u_scale in the viewer's shader only scales the card extent, never the
        # spawn position, so the effect keeps its footprint
        centre = Vector(ref.position_at(particle, now))
        velocity = Vector(particle.velocity(now))
        kind = int(getattr(particle, 'kind', 0) or 0)

        local_right = right_axis
        local_up = up_axis
        if kind == 0:
            local_right, local_up, size = particle.billboard(now, right_axis, up_axis)
            size *= STATE.get('scale', 1.0)
        elif kind in (1, 10):
            direction = velocity.normalized() if velocity.length > 1e-5 \
                else Vector((0.0, 0.0, 1.0))
            local_right = camera_dir.cross(direction)
            local_right = local_right.normalized() if local_right.length > 1e-5 \
                else right_axis
            local_up = direction
        elif kind in (2, 3, 7, 8):
            forward = velocity if kind != 3 else Vector(particle.right_axis)
            forward = forward.normalized() if forward.length > 1e-5 \
                else Vector((0.0, 0.0, 1.0))
            local_right = Vector((0.0, 0.0, 1.0)).cross(forward)
            local_right = local_right.normalized() if local_right.length > 1e-5 \
                else right_axis
            local_up = forward.cross(local_right).normalized()
        elif kind in (5, 6):
            local_right = Vector((1.0, 0.0, 0.0))
            local_up = Vector((0.0, 1.0, 0.0))

        cell_u, cell_v = ref.flip_cell(particle, age, mid_times[3], flip_cols,
                                      flip_rows)
        cell_w = 1.0 / max(1, flip_cols)
        cell_h = 1.0 / max(1, flip_rows)
        for corner_x, corner_y in corners:
            positions.append(tuple(centre
                                   + local_right * (corner_x * size)
                                   + local_up * (corner_y * size)))
            colors.append(tuple(colour))
            # the atlas cell is folded into the UV: the preview shader samples
            # with uv alone, so leaving the cell in uv2 showed a thin slice
            # clamp instead of wrapping: (1.0 % 1.0) would collapse the right
            # edge of a single cell card onto the left one
            u = min(1.0, max(0.0, cell_u + (corner_x + 1.0) * 0.5 * cell_w))
            v = min(1.0, max(0.0, cell_v + (1.0 - (corner_y + 1.0) * 0.5) * cell_h))
            uvs.append((u, v))
            flips.append((0.0, 0.0))
    return positions, colors, uvs, flips


def _draw_reference_quads(simulator, view_matrix, projection_matrix):
    shader = _shader()
    shader.uniform_float('mvp', projection_matrix @ view_matrix)
    now = simulator.time
    for emitter in simulator.emitters:
        quads = _reference_quads(emitter, now, view_matrix)
        positions, colors, uvs, flips = quads
        if not positions:
            continue
        texture = _texture_for_reference(emitter)
        if texture is None:
            continue
        batch = batch_for_shader(shader, 'TRIS', {
            'pos': positions,
            'color': colors,
            'uv': uvs,
            'uv2': flips,
        })
        shader.bind()
        flags = (1.0, 0.0, _premultiply(emitter), _clamp_output(emitter))
        if emitter.blend in ('ADD', 'ALPHAA'):
            settings = getattr(emitter, 'reference_settings', {})
            flags = (float(settings.get('vertex_color', True)), 3.0,
                     settings.get('hdr_emis', 1.0),
                     float(emitter.blend == 'ALPHAA' and settings.get('vertex_alpha', True)))
        try:
            shader.uniform_float('flags', flags)
            shader.uniform_sampler('image0', texture)
            shader.uniform_sampler('image1', _white_texture())
        except (TypeError, ValueError):
            pass
        mode = 'ADDITIVE' if emitter.blend in ('ADD', 'ALPHAA') \
            else 'ALPHA'
        gpu.state.blend_set(mode)
        batch.draw(shader)
        gpu.state.blend_set('NONE')



def _draw_reference(simulator, view_matrix, projection_matrix):
    """Draw with the ported viewer shader (reference backend only)."""
    shader = reference_shader.shader()
    mvp = projection_matrix @ view_matrix
    # view_matrix is world -> camera (row-major), so camera axes in world space are its rows.
    camera_right = (view_matrix[0][0], view_matrix[0][1], view_matrix[0][2])
    camera_up = (view_matrix[1][0], view_matrix[1][1], view_matrix[1][2])
    camera_dir = (-view_matrix[2][0], -view_matrix[2][1], -view_matrix[2][2])
    now = simulator.time
    draw_scale = float(STATE.get('scale', 1.0))

    gpu.state.depth_test_set('NONE')
    try:
        for emitter in simulator.emitters:
            particles = emitter.particles
            if not particles:
                continue
            data = reference_shader.build_vertices(particles, now, scale=draw_scale)
            if not data or not data.get('corner_xy'):
                continue
            texture = _texture_for_reference(emitter)
            if texture is None:
                continue
            batch = _batch_for_reference(shader, data)
            if batch is None:
                continue

            system = getattr(getattr(emitter, '_emitter', None), 'system', None)
            mid_times = tuple(getattr(system, 'mid_times', (0.5, 0.5, 0.5, 0.5)))
            hold_times = tuple(getattr(system, 'hold_times', (0.0, 0.0, 0.0, 0.0)))
            accel = tuple(getattr(system, 'acceleration', (0.0, 0.0, 0.0)))
            if (not getattr(system, 'world_space', 0)
                    and getattr(emitter, 'flat_matrix', None)
                    and getattr(emitter, '_module', None)):
                accel = emitter._module.transform_vector(emitter.flat_matrix, accel)
            drag = float(getattr(system, 'drag', 0.4))
            tail_length = float(getattr(system, 'tail_length', 1.0) or 1.0)
            size_interp = int(getattr(system, 'size_interp', 0) or 0)
            color_interp = int(getattr(system, 'color_interp', 0) or 0)
            particle_type = int(getattr(system, 'instance_type', 0) or 0)
            fixed_tail = int(bool(getattr(system, 'fixed_tail', 0)))
            layer = emitter.layers[0] if getattr(emitter, 'layers', None) else {}
            flip_cols = max(1, int(layer.get('flipbook_cols') or 1))
            flip_rows = max(1, int(layer.get('flipbook_rows') or 1))
            flip_on = int(flip_cols > 1 or flip_rows > 1)
            flip_keys = getattr(particles[0], 'flip_keys', (0.0, 1.0, 0.0, 0.0))

            shader.bind()
            shader.uniform_float('mvp', mvp)
            params = reference_shader.pack_params(
                time=now,
                mid=(mid_times[0], mid_times[1], mid_times[2]),
                hold=(hold_times[0], hold_times[1], hold_times[2]),
                cam_right=camera_right,
                cam_up=camera_up,
                cam_dir=camera_dir,
                accel=accel,
                drag=drag,
                scale=1.0,
                tail_length=tail_length,
                coverage=0.9,
                size_interp=size_interp,
                color_interp=color_interp,
                particle_type=particle_type,
                fixed_tail=fixed_tail,
                flip=(flip_keys[0], flip_keys[1], flip_keys[2], mid_times[3]),
                flip_grid=(float(flip_cols), 1.0 / flip_cols, 1.0 / flip_rows, float(flip_rows)),
                flip_on=flip_on,
            )
            shader.uniform_block('u_params', reference_shader.uniform_buffer(params))
            try:
                shader.uniform_sampler('image0', texture)
            except (TypeError, ValueError):
                pass

            mode = 'ADDITIVE' if emitter.blend in ('ADD', 'ALPHAA') else 'ALPHA'
            gpu.state.blend_set(mode)
            batch.draw(shader)
            gpu.state.blend_set('NONE')
    finally:
        gpu.state.depth_test_set('LESS_EQUAL')
        gpu.state.blend_set('NONE')


def _batch_for_reference(shader, data):
    """Build the triangle batch, dropping attributes the compiler optimised away."""
    remaining = dict(data)
    for _attempt in range(len(data) + 1):
        try:
            return batch_for_shader(shader, 'TRIS', remaining)
        except (TypeError, ValueError, RuntimeError) as error:
            text = str(error)
            marker = "Unknown attribute '"
            if marker not in text:
                STATE['error'] = 'batch failed: %s' % text
                return None
            name = text.split(marker, 1)[1].split("'", 1)[0]
            if name not in remaining:
                STATE['error'] = 'batch failed: %s' % text
                return None
            remaining.pop(name)
    return None


def _texture_for_reference(emitter):
    path = getattr(emitter, 'texture_path', '')
    if not path:
        return _white_texture()
    return _texture_path(path, raw=emitter.blend in ('ADD', 'ALPHAA'))



def refresh_inputs():
    """Rebuild changed inputs atomically; keep the last simulator on bad edits."""
    from .particle_forces import input_signature as signature
    armature=STATE.get('armature')
    if armature is None:return False
    try:
        current=signature(armature)
        if current==STATE.get('input_signature'):return False
        previous=dict(STATE)
        try:
            simulator=prepare(armature,STATE['bone_names'])
            STATE['hidden_gizmos']=previous.get('hidden_gizmos',[])
            STATE['input_signature']=current;STATE['last_time']=0.
            if simulator is None:STATE['simulator']=None
        except Exception:
            STATE.clear();STATE.update(previous)
            raise
        return True
    except Exception as error:
        STATE['error']=str(error)
        return False


def _object_alive(obj):
    if obj is None:
        return False
    try:
        objects = getattr(bpy.data, 'objects', None)
        return objects is not None and objects.get(obj.name) is obj
    except ReferenceError:
        return False


def _tick():
    armature = STATE['armature']
    simulator = STATE['simulator']
    if simulator is None or not _object_alive(armature):
        stop()
        return None
    now=time.monotonic()
    if now-STATE.get('last_edit_check',0.)>.35:
        refresh_inputs()
        STATE['last_edit_check']=now
        simulator=STATE['simulator']
        if simulator is None:return .035

    action = armature.animation_data.action if armature.animation_data else None
    clip_name = action.get('sc2_m3_clip') if action else None
    if clip_name != STATE.get('clip_name'):
        refresh_inputs()
        simulator=STATE['simulator']
        if simulator is None:
            stop()
            return None
        STATE['last_time'] = 0.0

    now = time.monotonic()
    dt = STATE['last_time'] and (now - STATE['last_time']) or (1.0 / 30.0)
    STATE['last_time'] = now
    dt = min(0.1, dt) * STATE['speed']

    matrices = _update_matrices(armature, STATE['bone_names'])
    for bone_index, matrix in matrices.items():
        simulator.set_matrix(bone_index, matrix)

    simulator.advance(dt)
    STATE['last_count'] = simulator.particle_count

    wm = getattr(bpy.context, 'window_manager', None)
    if wm is not None:
        for window in wm.windows:
            screen = getattr(window, 'screen', None)
            if screen is None:
                continue
            for area in screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    return 1.0 / 30.0


def start(context, armature, bone_names, speed=1.0):
    stop()
    simulator = prepare(armature, bone_names)
    if simulator is None:
        return 0

    STATE['speed'] = speed
    STATE['last_time'] = 0.0
    from .particle_forces import input_signature as signature
    STATE['input_signature']=signature(armature)

    # fill the effect before the first frame, otherwise the user stares at nothing
    _apply_matrices(armature, simulator)
    simulator.preroll(1.0)
    STATE['last_count'] = simulator.particle_count

    # the placeholder gizmos only mark where the emitters sit; while simulating
    # they just clutter the view (and hide the particles behind opaque cones)
    _hide_gizmos(armature)

    STATE['handler'] = bpy.types.SpaceView3D.draw_handler_add(
        draw, (), 'WINDOW', 'POST_VIEW')
    bpy.app.timers.register(_tick, first_interval=0.0, persistent=True)
    return simulator.particle_count


def _apply_matrices(armature, simulator):
    for bone_index, matrix in _update_matrices(armature, STATE['bone_names']).items():
        simulator.set_matrix(bone_index, matrix)


def _hide_gizmos(armature):
    """Hide the effect placeholder objects; remembers them for :func:`stop`."""
    from . import effects as blender_effects

    hidden = []
    for obj in blender_effects.all_objects(armature):
        if obj.hide_viewport:
            continue
        obj.hide_viewport = True
        try:
            obj.hide_set(True)
        except RuntimeError:
            pass
        hidden.append(obj)
    STATE['hidden_gizmos'] = hidden
    return len(hidden)


def _restore_gizmos():
    for obj in STATE.get('hidden_gizmos') or ():
        if _object_alive(obj):
            obj.hide_viewport = False
            try:
                obj.hide_set(False)
            except RuntimeError:
                pass
    STATE['hidden_gizmos'] = []


def stop():
    handler = STATE['handler']
    if handler is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(handler, 'WINDOW')
        except (ValueError, RuntimeError):
            pass
        STATE['handler'] = None

    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)

    _restore_gizmos()

    if STATE['simulator'] is not None:
        STATE['simulator'].reset()
    STATE['shader'] = None  # the GPU context may come back different
    reference_shader.clear()
    STATE['textures'] = {}
    STATE['white'] = None
    STATE['armature'] = None
    STATE['simulator'] = None
    STATE['last_time'] = 0.0
    STATE['last_count'] = 0


def is_running():
    return STATE['armature'] is not None


def status():
    return {
        'running': is_running(),
        'count': STATE['last_count'],
        'error': STATE['error'],
    }
