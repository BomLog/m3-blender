# -*- coding: utf-8 -*-
"""Drive the DDS viewer's own particle simulator inside Blender.

The viewer's ``m3_particles`` module is plain Python, so the effect can run
exactly as it does there instead of being approximated: the addon imports
``m3_model``/``m3_particles`` from the viewer folder, parses the archived bytes
and advances the same ``EffectSimulator`` the renderer uses.

The adapter below exposes the small surface the GPU preview needs
(``emitters`` with ``particles`` that answer ``position``/``size``/``color``),
so ``particle_preview.draw`` does not care which backend produced them.
"""

import os
import sys
import math

DEFAULT_VIEWER = ''
ENV_VAR = 'SC2M3_VIEWER_PATH'


def viewer_path():
    return (os.environ.get(ENV_VAR) or DEFAULT_VIEWER).strip()


def available(path=None):
    folder = (path if path is not None else viewer_path()).strip()
    if not folder:
        return False
    return all(os.path.exists(os.path.join(folder, name))
               for name in ('m3_model.py', 'm3_particles.py'))


def enabled(path=None):
    """True when the reference backend should be used.

    ``SC2M3_BACKEND=builtin`` forces our own simulator, which keeps the test
    suite deterministic, while the default prefers the viewer's code.
    """
    if os.environ.get('SC2M3_BACKEND', '').lower() == 'builtin':
        return False
    return available(path)


def _import_viewer(path=None):
    folder = path or viewer_path()
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import m3_model
    import m3_particles
    return m3_model, m3_particles


class ReferenceParticle:
    """One particle of the viewer's simulator, shaped like ours."""

    __slots__ = ('_item', '_system', '_module', '_birth', '_death')

    def __init__(self, item, system, module):
        self._item = item
        self._system = system
        self._module = module
        self._birth = item['birth']
        self._death = item['death']

    # --- data the GPU shader consumes (same fields the viewer packs) --------
    @property
    def birth(self):
        return self._birth

    @property
    def death(self):
        return self._death

    @property
    def spawn(self):
        return self._pos

    @property
    def size_keys(self):
        return self._sizes

    @property
    def flip_keys(self):
        return self._flip

    @property
    def color_keys(self):
        return self._colors

    @property
    def right_axis(self):
        return self._right

    @property
    def up_axis(self):
        return self._up

    @property
    def inv_mass(self):
        return self._inv_mass

    @property
    def pinned_end_scale(self):
        return self._sizes[3] if len(self._sizes) > 3 else 1.0

    def _age(self, now):
        span = max(1e-4, self._death - self._birth)
        return min(1.0, max(0.0, (now - self._birth) / span))

    def position(self, now):
        offset = self._module.physics_offset(
            now - self._birth, self._item['vel'], self._system.acceleration,
            self._system.drag, self._item['inv_mass'])
        base = self._item['pos']
        return (base[0] + offset[0], base[1] + offset[1], base[2] + offset[2])

    def velocity(self, now):
        return self._item['vel']

    def size_raw(self, now):
        """Unclamped size, mirroring our own simulator's API for the bake."""
        system = self._system
        keys = (self._sizes[0], self._sizes[1], self._sizes[2])
        return max(0.0, self._module.interpolate(self._age(now), keys,
                                                 system.mid_times[0],
                                                 system.hold_times[0],
                                                 system.size_interp))

    def size(self, now):
        system = self._system
        value = self._module.interpolate(self._age(now), self._item['sizes'],
                                         system.mid_times[0],
                                         system.hold_times[0],
                                         system.size_interp)
        return max(0.0, value * 0.5)

    def color(self, now):
        system = self._system
        colors = self._item['colors']
        return self._module.bezier_through_mid(
            [colors[2], colors[1], colors[0]], self._age(now))

    def alpha(self, now):
        return self.color(now)[3]

    @property
    def kind(self):
        return int(getattr(self._system, 'instance_type', 0) or 0)

    @property
    def tail(self):
        return float(getattr(self._system, 'tail_length', 0.0) or 0.0)


class ReferenceEmitter:
    """Adapter over the viewer's ``ParticleEmitter``."""

    def __init__(self, emitter, module):
        self._emitter = emitter
        self._module = module
        reference = getattr(emitter.system, 'material_ref', 0) or 0
        self.record = {'material': int(reference)}
        self.layers = []
        self.blend = 'ADD'
        self.texture_path = ''
        self.material_name = ''
        self.use_vertex_color = True
        self.model_dir = None
        # identity until the bake pushes the bone matrix for this emitter
        self.matrix = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0),
                       (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))
        self.flat_matrix = None
        self._now = 0.0

    def set_flat_matrix(self, flat):
        if flat is None:
            return
        self.flat_matrix = flat
        # the bake reads emitter.matrix as a 4x4, particles want the flat layout
        self.matrix = [[flat[column * 4 + row] for column in range(4)]
                       for row in range(4)]

    @property
    def sizes(self):
        return (1.0, 1.0, 1.0)

    @property
    def spawn_rate(self):
        rate = getattr(self._emitter.system, 'rate', None)
        value = getattr(rate, 'value', None)
        if isinstance(value, (tuple, list)) and value:
            return float(value[0])
        try:
            return float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0

    @property
    def particles(self):
        now = self._now
        found = []
        for item in getattr(self._emitter, 'items', ()):
            death, packed = item
            if death <= now:
                continue
            found.append(ReferenceParticle(packed, self._emitter.system,
                                           self._module, self.flat_matrix))
        return found

    def set_now(self, now):
        self._now = now


class ReferenceSimulator:
    """Adapter over the viewer's ``EffectSimulator``."""

    def __init__(self, armature, raw, clip_index=None, path=None):
        self._model_module, self._particle_module = _import_viewer(path)
        self._model = self._model_module.parse_m3(raw)
        self._simulator = self._particle_module.EffectSimulator(self._model)
        # The viewer parser omits PARC. Reuse its actual emitter implementation
        # for instances, replacing only the independent bone/rate/burst fields.
        from dataclasses import replace
        from ..core.document import M3Document
        from ..core.effects import read_particle_instances
        for record in read_particle_instances(M3Document.load_bytes(raw)):
            if 'source_index' not in record:continue
            def reference(name):
                ref=record['refs'][name]
                return self._model_module.AnimRef(ref.header.id,ref.header.interpolation,ref.header.flags,(ref.default,),(ref.null,))
            system=replace(self._model.particles[record['source_index']],bone=record['bone'],
                rate=reference('emit_rate'),part_emit=reference('emit_count'))
            self._simulator.particles.append(self._particle_module.ParticleEmitter(system,1000+len(self._simulator.particles)))
        if clip_index is None:
            action = armature.animation_data.action if armature.animation_data else None
            name = action.get('sc2_m3_clip') if action else None
            clip_index = next((i for i, clip in enumerate(self._model.animations)
                               if clip.name == name), 0)
        self._clip = (self._model.animations[clip_index]
                      if self._model.animations else None)
        # The adapter advances explicitly; avoid the viewer's implicit one-step
        # preroll on the first call, which ignores dt for a newly selected clip.
        self._simulator.clip_key = id(self._clip)
        self._time = 0.0
        self._bone_world_at = None
        self._matrices = {}
        self.emitters = []
        self.rebuild_emitters()

    def rebuild_emitters(self):
        self.emitters = [ReferenceEmitter(emitter, self._particle_module)
                         for emitter in getattr(self._simulator, 'particles', ())]

    def preroll(self, seconds=0.0):
        """Run the simulation forward so the effect is already alive on start."""
        steps = max(0, int(round(float(seconds) * 30.0)))
        for _ in range(steps):
            self.advance(1.0 / 30.0)

    def apply_matrices(self, matrices):
        """Hand the bone matrices to the emitters so positions become world space."""
        for emitter in self.emitters:
            bone = int(getattr(emitter._emitter.system, 'bone', -1))
            emitter.set_flat_matrix(matrices.get(bone))

    def apply_materials(self, materials, model_dir=None):
        """Attach our texture/blend info so the preview can draw the cards."""
        for emitter in self.emitters:
            record = materials.get(emitter.record.get('material', -1)) or {}
            emitter.material_name = record.get('name', '')
            emitter.blend = record.get('blend', 'ADD')
            emitter.layers = record.get('layers', [])[:2]
            emitter.texture_path = emitter.layers[0]['texture'] if emitter.layers else ''
            emitter.model_dir = model_dir
            passes = self._model.render_passes(emitter.record['material'])
            if passes:
                source = passes[0][0]
                emitter.reference_settings = dict(
                    hdr_emis=source.emissive_multiplier,
                    vertex_color=bool(source.additional_flags & 4),
                    vertex_alpha=bool(source.additional_flags & 8))

    def reset(self):
        """Restart the simulation (the preview calls this when the clip changes)."""
        self._simulator.reset()
        self._simulator.clip_key = id(self._clip)
        self._time = 0.0
        for emitter in self.emitters:
            emitter.set_now(0.0)

    def set_bone_provider(self, provider):
        self._bone_world_at = provider

    def set_matrix(self, bone_index, matrix):
        """Store a Blender bone matrix in the viewer's flat column-major layout."""
        flat = [matrix[row][column] for column in range(4) for row in range(4)]
        self._matrices[int(bone_index)] = flat
        for emitter in self.emitters:
            bone = int(getattr(emitter._emitter.system, 'bone', -1))
            if bone == int(bone_index):
                emitter.set_flat_matrix(flat)

    def _provider(self, frame):
        if self._bone_world_at is not None:
            return self._bone_world_at(frame)
        count = max(1, len(self._model.bones))
        identity = [1.0, 0.0, 0.0, 0.0,
                    0.0, 1.0, 0.0, 0.0,
                    0.0, 0.0, 1.0, 0.0,
                    0.0, 0.0, 0.0, 1.0]
        return [self._matrices.get(index, identity) for index in range(count)]

    def advance(self, dt):
        provider = self._provider
        frame = self._time * 1000.0 + (self._clip.start_ms if self._clip else 0)
        self._simulator.advance(dt, self._clip, frame, provider)
        self._time += dt
        now = self._time
        for emitter in self.emitters:
            emitter.set_now(now)

    @property
    def time(self):
        return self._time

    @property
    def particle_count(self):
        return sum(len(emitter._emitter) for emitter in self.emitters)

    def positions(self):
        points = []
        colors = []
        sizes = []
        now = self._time
        for emitter in self.emitters:
            for particle in emitter.particles:
                points.append(particle.position(now))
                colors.append(particle.color(now))
                sizes.append(particle.size(now))
        return points, colors, sizes

class ReferenceParticle:
    """One packed spawn record of the viewer's simulator, shaped like ours.

    ``m3_particles`` keeps particles as ``struct`` records that its vertex shader
    evaluates; the layout is unpacked here so Blender can evaluate the very same
    particles with the very same maths.
    """

    __slots__ = ('_pos', '_birth', '_vel', '_death', '_sizes', '_flip',
                 '_colors', '_inv_mass', '_right', '_up', '_system', '_module',
                 '_matrix', '_packed', 'identity')

    def __init__(self, packed, system, module, matrix=None):
        self._packed = packed
        self._module = module
        self._system = system
        self._matrix = matrix
        values = module._PARTICLE.unpack(packed)
        self.identity = (id(system), id(packed), values[3])
        self._pos = values[0:3]
        self._birth = values[3]
        self._vel = values[4:7]
        self._death = values[7]
        self._sizes = values[8:12]
        self._flip = values[12:16]
        self._colors = (values[16:20], values[20:24], values[24:28])
        self._right = values[28:31]
        self._inv_mass = values[31] or 1.0
        self._up = values[32:35]

    # --- data the GPU shader consumes (same fields the viewer packs) --------
    @property
    def birth(self):
        return self._birth

    @property
    def death(self):
        return self._death

    @property
    def spawn(self):
        return self._pos

    @property
    def size_keys(self):
        return self._sizes

    @property
    def flip_keys(self):
        return self._flip

    @property
    def color_keys(self):
        return self._colors

    @property
    def right_axis(self):
        return self._right

    @property
    def up_axis(self):
        return self._up

    @property
    def inv_mass(self):
        return self._inv_mass

    @property
    def pinned_end_scale(self):
        return self._sizes[3] if len(self._sizes) > 3 else 1.0

    def _age(self, now):
        span = max(1e-4, self._death - self._birth)
        return min(1.0, max(0.0, (now - self._birth) / span))

    def position(self, now):
        module = self._module
        offset = module.physics_offset(now - self._birth, self._vel,
                                       self._system.acceleration,
                                       self._system.drag, self._inv_mass)
        local = (self._pos[0] + offset[0], self._pos[1] + offset[1],
                 self._pos[2] + offset[2])
        if getattr(self._system, 'world_space', 0):
            return local
        # the packed position is in the emitter's space; the viewer's shader
        # applies toWorld() with the bone matrix (u_emit0..3), so do the same
        matrix = self._matrix
        if not matrix:
            return local
        return module.transform_point(matrix, local)

    def velocity(self, now):
        k = max(self._system.drag, 0.01) * self._inv_mass
        decay = math.exp(-k * (now - self._birth))
        terminal = tuple(a / k for a in self._system.acceleration)
        velocity = tuple((v - a) * decay + a for v, a in zip(self._vel, terminal))
        if not self._system.world_space and self._matrix:
            return self._module.transform_vector(self._matrix, velocity)
        return velocity

    def billboard(self, now, camera_right, camera_up):
        """Type-0 axes and half size, as in PARTICLE_VERTEX_SHADER."""
        angle = self._module.interpolate(self._age(now), self._flip[:3],
            self._system.mid_times[3], self._system.hold_times[3],
            self._system.rotation_interp)
        c, s = math.cos(angle), math.sin(angle)
        right = camera_right * c - camera_up * s
        up = camera_up * c + camera_right * s
        scale = 1.0
        if self._matrix:
            scale = math.sqrt(max(sum(self._matrix[i + j] ** 2 for j in range(3))
                                  for i in (0, 4, 8)))
        return right, up, self.size(now) * scale

    def size_raw(self, now):
        """Unclamped size, mirroring our own simulator's API for the bake."""
        system = self._system
        keys = (self._sizes[0], self._sizes[1], self._sizes[2])
        return max(0.0, self._module.interpolate(self._age(now), keys,
                                                 system.mid_times[0],
                                                 system.hold_times[0],
                                                 system.size_interp))

    def size(self, now):
        system = self._system
        keys = (self._sizes[0], self._sizes[1], self._sizes[2])
        value = self._module.interpolate(self._age(now), keys,
                                         system.mid_times[0],
                                         system.hold_times[0],
                                         system.size_interp)
        return max(0.0, value * 0.5)

    def color(self, now):
        """Colour at ``now`` using the viewer's own curve evaluation."""
        module = self._module
        system = self._system
        age = self._age(now)
        mode = getattr(system, 'color_interp', 0)
        # Spawn records already contain any Bezier control-point correction.
        # Alpha has its own midpoint and hold interval in the viewer shader.
        return tuple(module.interpolate(age, tuple(c[channel] for c in self._colors),
                                        system.mid_times[2 if channel == 3 else 1],
                                        system.hold_times[2 if channel == 3 else 1], mode)
                     for channel in range(4))

    def alpha(self, now):
        return self.color(now)[3]

    @property
    def kind(self):
        return int(getattr(self._system, 'instance_type', 0) or 0)

    @property
    def tail(self):
        return float(getattr(self._system, 'tail_length', 0.0) or 0.0)


