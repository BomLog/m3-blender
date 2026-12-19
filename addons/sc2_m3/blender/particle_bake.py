# -*- coding: utf-8 -*-
"""Bake the M3 particle simulation into real Blender geometry.

The viewport preview draws particles with a GPU overlay, which never reaches a
render.  This module runs the same CPU simulation over a clip and stores the
result as ordinary meshes:

* one mesh per effect material (texture + blend mode), so each keeps its own
  material and UVs
* every particle slot owns two triangles; each frame writes the corners into a
  shape key, and the shape keys are keyed with constant interpolation so exactly
  one frame pose is visible at a time
* a particle keeps its slot for its whole life, so nothing pops between frames
* reference additive particles store colour per slot and sampled frame in a
  packed data texture; the builtin fallback retains its legacy colour bake

Baked objects carry ``sc2_m3_baked_particles`` and never ``sc2_m3_region``, so the
M3 export and all the statistics ignore them.
"""

import math
import os

import bpy
from mathutils import Vector

from ..core import effects as core_effects
from ..core import materials as core_materials
from ..core import anim_compat as core_anim_compat
from ..core import animations as core_animations
from ..core import particle_sim
from . import archive
from . import effects as blender_effects
from . import importer as importer_module
from . import reference_sim
from . import reference_bake
from . import particle_preview
from .animations import CLIP_END_PROP, CLIP_START_PROP
from ..core.particle_sim import TRAIL_TYPES as TRAIL_KINDS
from .particle_preview import QUAD_UVS

BAKED_PROP = 'sc2_m3_baked_particles'
COLLECTION_SUFFIX = 'baked_particles'

FRAME_RATE = 30.0
MAX_SLOTS_PER_GROUP = 800
MIN_SIZE = 0.02

#: how far a card may tilt away from the viewer (0 = flat billboards)
CARD_JITTER = 0.55

QUAD_CORNERS = ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0),
                (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))


def scene_fps():
    scene = bpy.context.scene
    base = scene.render.fps_base or 1.0
    return max(1.0, scene.render.fps / base)


def _clip_frames(armature):
    """Frame range of the assigned clip, in scene frames."""
    frame_rate = scene_fps()
    action = armature.animation_data.action if armature.animation_data else None
    if action is not None:
        start_ms = action.get(CLIP_START_PROP)
        end_ms = action.get(CLIP_END_PROP)
        if start_ms is not None and end_ms:
            first = int(round(start_ms / 1000.0 * frame_rate))
            last = max(first + 1, int(round(end_ms / 1000.0 * frame_rate)))
            return first, last

    scene = bpy.context.scene
    return int(scene.frame_start), int(scene.frame_end)


def _material(record, texture_path, model_dir, brightness=20.0):
    """A renderable material: base colour, emission and alpha from the texture."""
    # the brightness is part of the identity: reusing a cached material would
    # silently keep the previous bake's strength
    name = "FX_{}_{}".format(record.get('name') or 'effect', int(brightness))
    material = bpy.data.materials.get(name)
    if material is not None:
        return material

    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links

    output = next((node for node in nodes
                   if node.bl_idname == 'ShaderNodeOutputMaterial'), None)
    bsdf = next((node for node in nodes
                 if node.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
    if output is None or bsdf is None:
        return material

    texture = None
    if texture_path:
        resolved = core_materials.resolve_texture(texture_path, model_dir)
        if resolved is not None:
            try:
                image = bpy.data.images.load(str(resolved), check_existing=True)
            except (RuntimeError, ValueError):
                image = None
            if image is not None:
                texture = nodes.new('ShaderNodeTexImage')
                texture.image = image
                texture.location = (-620, 200)

                coordinates = nodes.new('ShaderNodeTexCoord')
                coordinates.location = (-1000, 200)
                mapping = nodes.new('ShaderNodeMapping')
                mapping.location = (-800, 200)
                links.new(coordinates.outputs['UV'], mapping.inputs['Vector'])
                links.new(mapping.outputs['Vector'], texture.inputs['Vector'])
                material['sc2_m3_mapping'] = mapping.name

    blend = record.get('blend', 'OPAQUE')

    if blend in ('ADD', 'ALPHAA'):
        # The game adds these, but EEVEE Next has no additive blend mode: an
        # Add Shader renders as hard grey cards there. Transparency driven by the
        # texture luminance softens the sprite borders in both engines.
        emission = nodes.new('ShaderNodeEmission')
        emission.location = (-300, 240)
        emission.inputs['Strength'].default_value = max(1.0, brightness)
        transparent = nodes.new('ShaderNodeBsdfTransparent')
        transparent.location = (-300, 40)
        mix = nodes.new('ShaderNodeMixShader')
        mix.location = (-80, 160)

        if texture is not None:
            colour = nodes.new('ShaderNodeVertexColor')
            colour.layer_name = 'Col'
            tint = nodes.new('ShaderNodeMixRGB')
            tint.blend_type = 'MULTIPLY'
            tint.inputs[0].default_value = 1.0
            links.new(texture.outputs['Color'], tint.inputs[1])
            links.new(colour.outputs['Color'], tint.inputs[2])
            links.new(tint.outputs['Color'], emission.inputs['Color'])
            luminance = nodes.new('ShaderNodeRGBToBW')
            luminance.location = (-520, -140)
            links.new(texture.outputs['Color'], luminance.inputs['Color'])
            coverage = nodes.new('ShaderNodeMath')
            coverage.operation = 'MULTIPLY'
            coverage.location = (-300, -140)
            coverage.inputs[1].default_value = 0.9
            links.new(luminance.outputs['Val'], coverage.inputs[0])
            links.new(coverage.outputs['Value'], mix.inputs['Fac'])
        else:
            mix.inputs['Fac'].default_value = 0.7

        links.new(transparent.outputs['BSDF'], mix.inputs[1])
        links.new(emission.outputs['Emission'], mix.inputs[2])
        links.new(mix.outputs['Shader'], output.inputs['Surface'])

        nodes.remove(bsdf)
        material.surface_render_method = 'BLENDED'
    else:
        if texture is not None:
            links.new(texture.outputs['Color'], bsdf.inputs['Base Color'])
            links.new(texture.outputs['Color'], bsdf.inputs['Emission Color'])
            links.new(texture.outputs['Alpha'], bsdf.inputs['Alpha'])
            bsdf.inputs['Emission Strength'].default_value = 1.0
        if blend != 'OPAQUE':
            material.surface_render_method = 'BLENDED'

    material.use_transparency_overlap = False
    material.diffuse_color = (1.0, 1.0, 1.0, 0.6)
    return material


def _collection(context, armature):
    name = f'{armature.name}_{COLLECTION_SUFFIX}'
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        context.scene.collection.children.link(collection)
    return collection


def _pseudo(slot, frame, channel):
    """Deterministic 0..1 noise so a bake is reproducible."""
    value = (slot * 1103515245 + frame * 12345 + channel * 2654435761) % (2 ** 31)
    return value / float(2 ** 31)


def _view_point(context):
    """Where the person baking is looking from, if that is known."""
    camera = context.scene.camera
    if camera is not None:
        return camera.matrix_world.translation.copy()

    region_data = getattr(context, 'region_data', None)
    if region_data is not None:
        try:
            return region_data.view_matrix.inverted().translation.copy()
        except (AttributeError, ValueError):
            return None
    return None


def _card_basis(viewer, centre, slot, frame, velocity, kind, tail, size,
                right_axis=None, up_axis=None):
    """Orientation and half extents of one particle card.

    Trail types (1 and 10) stretch along the velocity like the game does;
    everything else is a camera facing quad with a deterministic jitter, so the
    cards do not all end up coplanar.
    """
    half = max(size, MIN_SIZE) * 0.5
    speed = math.sqrt(sum(value * value for value in velocity))

    if kind in TRAIL_KINDS and speed > 1e-5:
        direction = Vector(velocity) / speed
        toward = (Vector(viewer) - centre) if viewer is not None else Vector((0.0, 1.0, 0.0))
        right = toward.cross(direction)
        if right.length < 1e-5:
            right = direction.cross(Vector((0.0, 0.0, 1.0)))
        right.normalize()
        return right, direction, half, half * max(1.0, speed * tail)

    # oriented types: 2/8 face the velocity, 3 uses the emitter X axis,
    # 7 uses the emitter axes as the quad basis (as the game shader does)
    if kind in (2, 8) and speed > 1e-5:
        forward = Vector(velocity).normalized()
        right = Vector((0.0, 0.0, 1.0)).cross(forward)
        if right.length < 1e-5:
            right = Vector((1.0, 0.0, 0.0))
        right.normalize()
        return right, forward.cross(right).normalized(), half, half

    if kind == 3 and right_axis is not None and right_axis.length > 1e-5:
        forward = right_axis.normalized()
        right = Vector((0.0, 0.0, 1.0)).cross(forward)
        if right.length < 1e-5:
            right = Vector((1.0, 0.0, 0.0))
        right.normalize()
        return right, forward.cross(right).normalized(), half, half

    if kind == 7 and right_axis is not None and up_axis is not None:
        right = right_axis.normalized()
        up = up_axis.normalized()
        return right, up, half, half

    right, up = _camera_basis(viewer, centre, slot, frame)
    return right, up, half, half


def _camera_basis(viewer, centre, slot=0, frame=0, jitter=CARD_JITTER,
                  roll=True):
    """Right/up for a card at ``centre``, facing ``viewer`` with a little noise.

    Without the jitter every card is coplanar, which reads as one big wall from
    any other angle.
    """
    if viewer is None:
        forward = Vector((0.0, 1.0, 0.0))
    else:
        forward = viewer - centre
        if forward.length < 1e-6:
            forward = Vector((0.0, 1.0, 0.0))
        forward = forward.normalized()

    if jitter:
        noise = Vector((_pseudo(slot, 0, 1) - 0.5,
                        _pseudo(slot, 0, 2) - 0.5,
                        _pseudo(slot, 0, 3) - 0.5)) * jitter
        forward = (forward + noise).normalized()

    up_hint = Vector((0.0, 0.0, 1.0))
    if abs(forward.dot(up_hint)) > 0.98:
        up_hint = Vector((0.0, 1.0, 0.0))
    right = forward.cross(up_hint).normalized()
    up = right.cross(forward).normalized()

    if roll:
        angle = _pseudo(slot, 0, 4) * math.pi * 2.0
        cos_angle = math.cos(angle)
        sin_angle = math.sin(angle)
        right, up = (right * cos_angle + up * sin_angle,
                     up * cos_angle - right * sin_angle)
    return right, up


def bake_armature(context, armature, step=1, max_particles=600,
                  brightness=1.0, size_scale=1.0, density=1.0,
                  flatten=1.0, duration=3.0, hide_source=True,
                  bake_ribbons=False, ground_align=False, spread=1.0,
                  use_reference=False):
    doc = particle_preview.built_document(armature)
    if doc is None:
        return []

    registers = core_effects.read_particle_instances(doc)
    if not registers:
        if bake_ribbons:
            total = max(2, int(round(max(0.2, duration) * scene_fps())) + 1)
            frames = list(range(0, total, max(1, step)))
            return _bake_splines(context, armature, doc, frames, step)
        return []

    info = archive.info(armature) or {}
    model_dir = os.path.dirname(info['path']) if info.get('path') else None

    materials = core_effects.effect_material_info(doc)
    bone_names = [core_animations.text_of(doc[bone.name]) for bone in doc[doc.model.bones]]
    context.view_layer.update()
    viewer = _view_point(context)
    camera = context.scene.camera
    if camera is not None:
        camera_basis = camera.matrix_world.to_3x3()
    else:
        region = getattr(context, 'region_data', None)
        if region is None:
            region = next((a.spaces.active.region_3d for a in context.screen.areas
                           if a.type == 'VIEW_3D'), None) if context.screen else None
        camera_basis = region.view_matrix.inverted().to_3x3() if region else None
    camera_right = camera_basis.col[0].normalized() if camera_basis else Vector((1, 0, 0))
    camera_up = camera_basis.col[1].normalized() if camera_basis else Vector((0, 0, 1))

    # The viewer keeps simulating particles past the end of the clip (only the
    # animation tracks are clip bound), so bake a duration instead of one clip
    # pass - otherwise everything vanishes at the clip length.
    first, last = _clip_frames(armature)
    fps = scene_fps()
    total = max(2, int(round(max(0.2, duration) * fps)) + 1)
    frames = list(range(0, total, max(1, step)))
    if not frames:
        return []

    clip = particle_preview.current_clip(doc, armature)
    from .particle_forces import Environment
    forces=Environment(armature,doc,clip)
    clips = core_animations.read_clips(doc)
    ribbon_records = core_effects.read_ribbons(doc) if bake_ribbons else []
    if not bake_ribbons:
        ribbon_heads = {}
    ribbon_heads = {index: [] for index in range(len(ribbon_records))}

    # prefer the viewer's own simulator: identical particles, no approximation
    simulator = None
    if use_reference and reference_sim.enabled() and not forces.matched and not any(r.get('emit_shape')==7 for r in registers):
        raw = doc.to_bytes()
        if raw:
            try:
                simulator = reference_sim.ReferenceSimulator(armature, raw)
                materials_info = core_effects.effect_material_info(doc)
                simulator.apply_materials(materials_info, model_dir)
            except Exception:  # noqa: BLE001 - fall back to our simulator
                simulator = None
    if simulator is None:
        simulator = particle_sim.Simulator(registers, seed=1, clip=clip)
        from .particle_authoring import configure_simulator
        configure_simulator(simulator,armature,doc)
        forces.configure(simulator)
    # the density knob has to go through the emitter: an animated emit_rate track
    # would otherwise override a value written into the record
    for emitter in simulator.emitters:
        if hasattr(emitter, 'rate_scale'):
            emitter.rate_scale = max(0.1, density)
        if hasattr(emitter, 'spread'):
            emitter.spread = max(0.05, spread)
    for emitter in simulator.emitters:
        material = dict(materials.get(emitter.record.get('material', -1)) or {})
        if isinstance(simulator, reference_sim.ReferenceSimulator):
            material.update(getattr(emitter, 'reference_settings', {}))
        layers = material.get('layers', [])
        emitter.bake_material = material
        emitter.bake_layer = layers[0] if layers else None
        emitter.bake_texture = layers[0]['texture'] if layers else ''

    groups = {}
    assigned = {}
    current_frame = bpy.context.scene.frame_current
    try:
        for frame in frames:
            source_frame = float(frame)
            if clip is not None:
                span = max(1., clip.end_ms - clip.start_ms)
                elapsed = frame / scene_fps() * 1000.
                elapsed = min(elapsed, span) if clip.flags & 1 else elapsed % span
                source_frame = (clip.start_ms + elapsed) * scene_fps() / 1000.
            bpy.context.scene.frame_set(int(source_frame), subframe=source_frame % 1.)
            bpy.context.view_layer.update()
            for bone_index, matrix in particle_preview._update_matrices(
                    armature, bone_names).items():
                simulator.set_matrix(bone_index, matrix)
            simulator.advance(step / scene_fps())

            matrices = particle_preview._update_matrices(armature, bone_names)
            for index, record in enumerate(ribbon_records):
                matrix = matrices.get(record['bone'])
                if matrix is None:
                    continue
                head = (matrix[0][3], matrix[1][3], matrix[2][3])
                forward = (matrix[0][1], matrix[1][1], matrix[2][1])
                ribbon_heads[index].append((head, forward))

            alive_ids = set()
            for emitter in simulator.emitters:
                if not emitter.particles:
                    continue
                material = getattr(emitter, 'bake_material', None) or {}
                key = (getattr(emitter, 'bake_texture', ''),
                       material.get('blend', 'OPAQUE'), material.get('name', ''))
                group = groups.get(key)
                if group is None:
                    group = groups[key] = {
                        'texture': getattr(emitter, 'bake_texture', ''),
                        'material': material,
                        'layer': getattr(emitter, 'bake_layer', None),
                        'frames': {},
                        'slots': 0,
                        'free': [],
                        'reference': isinstance(simulator, reference_sim.ReferenceSimulator)
                                     and material.get('blend') in ('ADD', 'ALPHAA'),
                    }
                entries = group['frames'].setdefault(frame, [])
                now = simulator.time
                for particle in emitter.particles:
                    identity = getattr(particle, 'identity', id(particle))
                    alive_ids.add(identity)
                    slot = assigned.get(identity)
                    if slot is None or slot[0] != key:
                        slot = (key, group['free'].pop() if group['free']
                                else group['slots'])
                        if slot[1] >= group['slots']:
                            group['slots'] += 1
                        assigned[identity] = slot
                    colour = particle.color(now)
                    alpha = max(0.0, min(1.0, colour[3]))
                    if alpha < 0.01 and not group['reference']:
                        continue
                    position = particle.position(now)
                    if flatten != 1.0:
                        position = (position[0], position[1], position[2] * flatten)
                    velocity = particle.velocity(now)
                    # the reference backend only fills this in for bones the bake
                    # pushed, so an emitter on bone -1 (or a bone missing from the
                    # mapping) must fall back to the identity orientation
                    matrix = getattr(emitter, 'matrix', None)
                    if not matrix:
                        matrix = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0),
                                  (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))
                    right_axis = (matrix[0][0], matrix[1][0], matrix[2][0])
                    up_axis = (matrix[0][1], matrix[1][1], matrix[2][1])
                    # keep most of the size so the cloud stays dense; the alpha
                    # only trims it, otherwise the effect looks like lonely cards
                    shrink = 1.0 if group['reference'] else 0.65 + 0.35 * alpha
                    billboard = None
                    if group['reference'] and particle.kind == 0:
                        right, up, half = particle.billboard(now, camera_right, camera_up)
                        billboard = (tuple(right), tuple(up), half * size_scale)
                    entries.append((slot[1], position[0], position[1], position[2],
                                    max(particle.size_raw(now) * shrink * size_scale,
                                        MIN_SIZE),
                                    colour,
                                    velocity, particle.kind, particle.tail,
                                    right_axis, up_axis, particle.birth, billboard,
                                    particle.rotation(now) if hasattr(particle,'rotation') else 0.))

            for identity in [value for value in assigned if value not in alive_ids]:
                key, slot = assigned.pop(identity)
                groups.get(key, {}).get('free', []).append(slot)
    finally:
        bpy.context.scene.frame_set(current_frame)

    # additive surfaces accumulate only in Cycles, and only the Rendered viewport
    # shading shows them; material preview would keep the cards looking like
    # stickers on the plates
    if hide_source:
        # Only the distortion shells (materials with no colour layer at all) are
        # hidden: they render as opaque plates that bury the effect. The visible
        # layers (dome, shockwave rings, swirls) keep their own materials and
        # their bone driven animation, exactly like the viewer shows them.
        hidden = []
        for obj in blender_effects.all_objects(armature):
            textured = False
            for slot in getattr(obj, 'material_slots', []):
                material = slot.material
                index = material.get('sc2_m3_material') if material else None
                record = materials.get(index)
                if record and record.get('layers'):
                    textured = True
                    break
            if textured:
                continue
            if not obj.hide_viewport:
                hidden.append(obj.name)
            obj.hide_viewport = True
            obj.hide_render = True
        if hidden:
            armature['sc2_m3_hidden_effects'] = hidden

    scene = context.scene
    if scene.render.engine != 'CYCLES':
        scene.render.engine = 'CYCLES'
    if any(group['reference'] for group in groups.values()):
        scene.cycles.transparent_max_bounces = max(64, scene.cycles.transparent_max_bounces)
    # cover exactly the baked range, otherwise playback freezes after the clip
    scene.frame_start = 0
    scene.frame_end = frames[-1]
    scene.frame_set(0)

    collection = _collection(context, armature)
    baked = []
    for group in groups.values():
        slots = min(MAX_SLOTS_PER_GROUP, group['slots'])
        if not slots or not group['frames']:
            continue
        obj = _build_mesh(context, armature, collection, group, slots, frames,
                          model_dir, viewer, clip, brightness, size_scale,
                          flatten, clips)
        if obj is not None:
            baked.append(obj)

    baked.extend(_bake_ribbons(context, armature, collection, doc, ribbon_records,
                               ribbon_heads, frames, materials, model_dir, viewer,
                               clip))
    if bake_ribbons:
        baked.extend(_bake_splines(context, armature, doc, frames, step))
    if baked and ground_align:
        _align_to_ground(context, baked)

    # Reference billboards were built for the current view. Replacing its
    # camera here would make the finished cards appear tilted or edge-on.
    if baked and camera is None and not any(group['reference'] for group in groups.values()):
        frame_scene(context, baked)

    return baked


def _build_mesh(context, armature, collection, group, slots, frames, model_dir,
                viewer, clip=None, brightness=20.0, size_scale=2.5,
                flatten=1.0, clips=None):
    vertex_count = slots * 6
    vertices = [(0.0, 0.0, 0.0)] * vertex_count
    faces = []
    for slot in range(slots):
        base = slot * 6
        faces.append((base, base + 1, base + 2))
        faces.append((base + 3, base + 4, base + 5))

    mesh = bpy.data.meshes.new("FX_{}".format(group['material'].get('name') or 'effect'))
    mesh.from_pydata(vertices, [], faces)
    mesh.update()

    layer = group.get('layer')
    duration_ms = 0.0
    if clip is not None:
        duration_ms = max(1.0, float(clip.end_ms) - float(clip.start_ms))

    uv_layer = mesh.uv_layers.new(name='UVMap')
    flat_uvs = []
    for slot in range(slots):
        # The material Mapping node applies offsets, tiling and atlas selection.
        # Keep the mesh coordinates untransformed to avoid applying them twice.
        uvs = QUAD_UVS
        # mirror some cards so the same bolt graphic does not tile visibly
        flip_u = -1.0 if not group.get('reference') and _pseudo(slot, 0, 5) > 0.5 else 1.0
        flip_v = -1.0 if not group.get('reference') and _pseudo(slot, 0, 6) > 0.5 else 1.0
        for u, v in uvs:
            flipped_u = u if flip_u > 0 else 1.0 - u
            flipped_v = v if flip_v > 0 else 1.0 - v
            flat_uvs.extend([flipped_u, 1.0 - flipped_v])
    uv_layer.data.foreach_set('uv', flat_uvs)

    slot_colours = {}
    for frame_entries in group['frames'].values():
        for entry in frame_entries:
            slot_colours.setdefault(entry[0], entry[5])

    colour_attribute = mesh.color_attributes.new(name='Col', type='BYTE_COLOR',
                                                 domain='CORNER')
    flat_colours = []
    for slot in range(slots):
        colour = slot_colours.get(slot, (1.0, 1.0, 1.0, 1.0))
        flat_colours.extend([colour[0], colour[1], colour[2], 1.0] * 6)
    colour_attribute.data.foreach_set('color', flat_colours)

    material = (reference_bake.material(group, mesh, slots, frames, model_dir, brightness)
                if group.get('reference') else
                _material(group['material'], group['texture'], model_dir, brightness))
    mesh.materials.append(material)
    # both scroll textures (uv_offset tracks) and flipbook atlases animate through
    # the Mapping node, so every layer gets keyframes
    if layer is not None:
        _animate_material_uv(material, layer, clip, frames, duration_ms,
                             frames[0], clips)

    obj = bpy.data.objects.new(mesh.name, mesh)
    collection.objects.link(obj)
    obj.parent = armature
    obj.matrix_parent_inverse = armature.matrix_world.inverted()
    obj[BAKED_PROP] = True
    if group.get('reference'):
        obj.visible_shadow = False
        obj.visible_diffuse = False
        obj.visible_glossy = False

    obj.shape_key_add(name='basis', from_mix=False)
    for frame in frames:
        key = obj.shape_key_add(name=f'f{frame}', from_mix=False)
        coordinates = [(0.0, 0.0, 0.0)] * vertex_count
        for entry in group['frames'].get(frame, []):
            slot_index, x, y, z, size, colour = entry[:6]
            velocity = entry[6] if len(entry) > 6 else (0.0, 0.0, 0.0)
            kind = entry[7] if len(entry) > 7 else 0
            tail = entry[8] if len(entry) > 8 else 1.0
            right_axis = Vector(entry[9]) if len(entry) > 9 else Vector((1.0, 0.0, 0.0))
            up_axis = Vector(entry[10]) if len(entry) > 10 else Vector((0.0, 1.0, 0.0))
            if slot_index >= slots:
                continue
            centre = Vector((x, y, z))
            right, up, half_w, half_l = _card_basis(
                viewer, centre, slot_index, frame, velocity, kind, tail, size,
                right_axis, up_axis)
            if len(entry) > 12 and entry[12] is not None:
                r, u, half_w = entry[12]
                right, up, half_l = Vector(r), Vector(u), half_w
            if len(entry)>13:
                angle=entry[13];c,s=math.cos(angle),math.sin(angle)
                right,up=right*c+up*s,up*c-right*s
            corners = [tuple(centre + right * (cx * half_w)
                             + up * (cy * half_l))
                       for cx, cy in QUAD_CORNERS]
            base = slot_index * 6
            coordinates[base:base + 6] = corners
        key.data.foreach_set('co', [value for point in coordinates for value in point])
        key.value = 0.0

    _animate_shape_keys(obj, frames)
    return obj


def _bake_splines(context, armature, doc, frames, step):
    """Keep the combined bake entry point, but use SRIB endpoint geometry."""
    if not frames or not any(r.spline.entries for r in doc[doc.model.ribbons]):
        return []
    from . import spline_geometry
    objects = spline_geometry.bake(context, armature, frames[0], frames[-1], max(1, step))
    for obj in objects:
        obj.name = 'FX_Ribbon_' + obj.name
        obj[BAKED_PROP] = True
    return objects


def _bake_ribbons(context, armature, collection, doc, records, heads, frames,
                  materials, model_dir, viewer, clip):
    """Ordinary ribbons share history simulation with their live preview."""
    if not records or not frames or not any(not r.spline.entries for r in doc[doc.model.ribbons]):
        return []
    from . import ribbon_geometry
    step=frames[1]-frames[0] if len(frames)>1 else 1
    return ribbon_geometry.bake(context,armature,frames[0],frames[-1],step,doc=doc)


def _align_to_ground(context, objects):
    """Lift the baked effect so its lowest cards touch z = 0.

    The viewer draws these effects standing on the ground plane, while the bone
    space they are baked in can put them a metre below it, which reads as the
    cloud sinking through the floor.
    """
    scene = context.scene
    current = scene.frame_current
    lowest = 1e9
    start, end = int(scene.frame_start), int(scene.frame_end)
    samples = sorted({start + round((end - start) * step / 6.0) for step in range(7)})
    for frame in samples:
        scene.frame_set(int(frame))
        depsgraph = context.evaluated_depsgraph_get()
        for obj in objects:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            if mesh is None:
                continue
            matrix = evaluated.matrix_world
            for vertex in mesh.vertices:
                if vertex.co.length < 1e-6:
                    continue
                lowest = min(lowest, (matrix @ vertex.co).z)
            evaluated.to_mesh_clear()
    scene.frame_set(current)

    if lowest > 1e8 or abs(lowest) < 1e-3:
        return 0.0
    for obj in objects:
        obj.location.z -= lowest
    return -lowest


def frame_scene(context, objects, margin=1.35):
    """Point a camera at the baked effect so any model is framed automatically.

    Uses a robust centre and radius (median plus a percentile) because stray
    vertices in unused shape keys would otherwise blow the bounding box up and
    push the camera kilometres away.
    """
    from mathutils import Vector
    import statistics

    scene = context.scene
    positions = []

    start_frame, end_frame = int(scene.frame_start), int(scene.frame_end)
    samples = sorted({start_frame + round((end_frame - start_frame) * step / 8.0)
                      for step in range(9)})
    current = scene.frame_current
    for frame in samples:
        scene.frame_set(int(frame))
        depsgraph = context.evaluated_depsgraph_get()
        for obj in objects:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            if mesh is None:
                continue
            matrix = evaluated.matrix_world
            for vertex in mesh.vertices:
                positions.append(matrix @ vertex.co)
            evaluated.to_mesh_clear()
    scene.frame_set(current)

    if not positions:
        return None

    centre = Vector((statistics.median(p.x for p in positions),
                     statistics.median(p.y for p in positions),
                     statistics.median(p.z for p in positions)))
    distances = sorted((p - centre).length for p in positions)
    radius = distances[int(len(distances) * 0.85)]
    radius = max(0.25, min(radius, 60.0)) * margin

    camera = bpy.data.objects.get('SC2M3_EffectCamera')
    if camera is None:
        data = bpy.data.cameras.new('SC2M3_EffectCamera')
        camera = bpy.data.objects.new('SC2M3_EffectCamera', data)
        scene.collection.objects.link(camera)
    camera.data.lens = 50
    camera.data.clip_start = max(0.01, radius * 0.02)
    camera.data.clip_end = radius * 200.0
    distance = radius / math.tan(camera.data.angle * 0.5) * 1.15
    direction = Vector((0.35, -1.0, 0.55)).normalized()
    camera.location = centre + direction * distance
    camera.rotation_euler = (centre - camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = camera
    return camera


def _show_in_rendered_viewport(context):
    """Switch every 3D view to Rendered shading so the effect is visible."""
    window_manager = getattr(context, 'window_manager', None)
    if window_manager is None:
        return
    for window in window_manager.windows:
        for area in window.screen.areas:
            if area.type != 'VIEW_3D':
                continue
            for space in area.spaces:
                if getattr(space, 'type', '') == 'VIEW_3D':
                    space.shading.type = 'RENDERED'
                    area.tag_redraw()


def show_material_preview(context):
    """Solid texture shading cannot display additive particle transparency."""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.shading.type = 'MATERIAL'
                area.tag_redraw()


def _uv_source_clip(layer, clip, clips):
    """The clip that animates this layer's UV offset.

    A layer's scroll track usually lives in a different clip than the one being
    baked (PsiStorm scrolls TendrilStreak5C in "Stand 01", not in "Stand"), so
    fall back to the first clip that actually has it instead of baking static UVs.
    """
    if not layer:
        return clip
    reference = layer.get('uv_offset_ref')
    header = getattr(reference, 'header', None) if reference is not None else None
    anim_id = getattr(header, 'id', None) if header is not None else None
    if anim_id is None:
        return clip
    if clip is not None and anim_id in clip.tracks:
        return clip
    for other in clips or ():
        if anim_id in other.tracks:
            return other
    return clip


def _animate_material_uv(material, layer, clip, frames, duration_ms, start_frame,
                         clips=None):
    """Keyframe a Mapping node so the baked cards animate their UVs.

    Every format quirk (missing tracks, step interpolation, atlas cycling) lives
    in :mod:`sc2_m3.core.anim_compat`; this only writes the keyframes.
    """
    if material is None or not layer:
        return False

    mapping_name = material.get('sc2_m3_mapping')
    if not mapping_name:
        return False
    mapping = material.node_tree.nodes.get(mapping_name)
    if mapping is None:
        return False

    location = mapping.inputs['Location']
    scale = mapping.inputs['Scale']
    reference = layer.get('uv_offset_ref')
    source_clip = core_anim_compat.clip_with_track(reference, clips, clip)
    if (not core_anim_compat.is_flipbook(layer)
            and not core_anim_compat.has_track(reference, source_clip)):
        offset = layer.get('uv_offset', (0.0, 0.0))
        tiling = layer.get('uv_tiling', (1.0, 1.0))
        location.default_value = (*offset, 0.0)
        scale.default_value = (*tiling, 1.0)
        return False
    mode = core_anim_compat.uv_mode(layer, clips, clip)
    animated = False
    previous = None

    for frame in frames:
        seconds = (frame - start_frame) / scene_fps()
        _mode, offset, tiling = core_anim_compat.layer_uv(layer, clips or (),
                                                          seconds, clip)
        value = (offset[0], offset[1], 0.0)
        scale.default_value = (tiling[0], tiling[1], 1.0)
        if previous is not None and value != previous:
            animated = True
        previous = value
        location.default_value = value
        location.keyframe_insert('default_value', frame=frame)

    if not animated:
        return False

    animation = material.node_tree.animation_data
    if animation is None or animation.action is None:
        return False
    action = animation.action
    slot = animation.action_slot
    if not action.layers or not action.layers[0].strips:
        return False
    bag = action.layers[0].strips[0].channelbag(slot)
    if bag is None:
        return False
    constant = mode == core_anim_compat.FLIPBOOK
    for fcurve in bag.fcurves:
        if fcurve.data_path != location.path_from_id('default_value'):
            continue
        for point in fcurve.keyframe_points:
            point.interpolation = 'CONSTANT' if constant else 'LINEAR'
    return True


def _animate_shape_keys(obj, frames):
    """Constant interpolated keys: exactly one frame pose is visible at a time."""
    shape_keys = obj.data.shape_keys
    if shape_keys is None:
        return

    first_frame = frames[0]
    for index, frame in enumerate(frames):
        name = f'f{frame}'
        block = shape_keys.key_blocks.get(name)
        if block is None:
            continue
        path = f'key_blocks["{name}"].value'
        # without an explicit zero at the start, Blender extrapolates the first key
        # backwards and every pose would be active at frame 0 (the mesh then melts
        # into a blend of all frames)
        if frame > first_frame:
            block.value = 0.0
            shape_keys.keyframe_insert(path, frame=first_frame)
        block.value = 1.0
        shape_keys.keyframe_insert(path, frame=frame)
        if index + 1 < len(frames):
            block.value = 0.0
            shape_keys.keyframe_insert(path, frame=frames[index + 1])

    animation_data = shape_keys.animation_data
    action = animation_data.action
    slot = animation_data.action_slot
    if action is None or not action.layers or not action.layers[0].strips:
        return
    bag = action.layers[0].strips[0].channelbag(slot)
    if bag is None:
        return
    for fcurve in bag.fcurves:
        for point in fcurve.keyframe_points:
            point.interpolation = 'CONSTANT'


def baked_objects(armature):
    return [obj for obj in bpy.data.objects
            if obj.parent == armature and obj.get(BAKED_PROP)]


def clear(armature):
    for obj in baked_objects(armature):
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
