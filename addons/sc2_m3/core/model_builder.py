# -*- coding: utf-8 -*-
"""Build a new M3 document from a description instead of from an existing file.

The addon used to need an imported ``.m3`` because the exporter only ever rewrote the
archive it came from.  This module creates the skeleton of a document - bones, one
region per mesh, materials, attachment points - so any Blender model can become an M3:
the usual exporter then fills in vertices, indices and animation.
"""

from .document import M3Document
from .materials import FLAG_DRAW_GEOMETRY

MODEL_VERSION = 23
VERTEX_FLAGS = 0x0182007D


def _matrix_values(matrix):
    """A 4x4 list of rows (what the M3 structs expect)."""
    return [[float(matrix[row][column]) for column in range(4)]
            for row in range(4)]


def _write_matrix(target, values):
    rows = ('x', 'y', 'z', 'w')
    for row_index, row in enumerate(values):
        row_struct = getattr(target, rows[row_index])
        for column_index, column in enumerate(row):
            setattr(row_struct, rows[column_index], float(column))


def build(name, bones, materials, regions, attachments=(), clips=(), version=MODEL_VERSION):
    """Create a document; ``bones``/``materials``/``regions`` describe the model."""
    doc = M3Document.new(name, version)
    model = doc.model

    model.vertex_flags = VERTEX_FLAGS
    model.skin_bone_count = len(bones)
    model.split_count = 0
    model.hittest_tight.bone = -1

    # boundings are inline in MODL and the exporter rewrites them
    if hasattr(model, 'boundings'):
        for corner in ('min', 'max'):
            vector = getattr(model.boundings, corner, None)
            if vector is not None:
                vector.x = vector.y = vector.z = 0.0
        model.boundings.radius = 0.0

    bone_section = doc.section_for_reference(model, 'bones', version=1)
    rest_section = doc.section_for_reference(model, 'bone_rests', version=0)
    for index, bone in enumerate(bones):
        entry = bone_section.content_add()
        doc.section_for_reference(entry, 'name').content_from_string(
            bone['name'])
        entry.id = index + 1
        entry.parent = int(bone.get('parent', -1))
        entry.bit_set('flags', 'real', True)
        entry.batching.default = entry.batching.null = 1
        entry.rotation.null.w = 1.0
        entry.scale.null.x = entry.scale.null.y = entry.scale.null.z = 1.0
        # the animation defaults the game falls back to: no offset, no rotation,
        # unit scale.  Leaving them at zero made every vertex collapse on import.
        location = entry.location.default
        location.x = location.y = location.z = 0.0
        rotation = entry.rotation.default
        rotation.x = rotation.y = rotation.z = 0.0
        rotation.w = 1.0
        scale = entry.scale.default
        scale.x = scale.y = scale.z = 1.0
        location.x, location.y, location.z = bone.get('location', (0, 0, 0))
        rotation.w, rotation.x, rotation.y, rotation.z = bone.get('rotation', (1, 0, 0, 0))
        scale.x, scale.y, scale.z = bone.get('scale', (1, 1, 1))
        rest = rest_section.content_add()
        _write_matrix(rest.matrix, _matrix_values(bone['matrix']))

    vertices = doc.section_for_reference(model, 'vertices')
    vertices.content = []
    lookup = doc.section_for_reference(model, 'bone_lookup')
    lookup.content = [0] if bones else []

    # one division, one region per mesh, one batch per region
    divisions = doc.section_for_reference(model, 'divisions', version=2)
    division = divisions.content_add()
    division.instances = 1
    faces = doc.section_for_reference(division, 'faces')
    faces.content = []
    region_section = doc.section_for_reference(division, 'regions', version=5)
    batch_section = doc.section_for_reference(division, 'batches', version=1)
    msec_section = doc.section_for_reference(division, 'msec', version=1)
    for index, region in enumerate(regions):
        entry = region_section.content_add()
        entry.id = index
        entry.first_vertex_index = 0
        entry.vertex_count = 0
        entry.first_face_index = 0
        entry.face_count = 0
        entry.first_bone_lookup_index = 0
        entry.bone_lookup_count = 1 if bones else 0
        entry.bone_count = len(bones)
        entry.vertex_lookups_used = 1
        entry.root_bone = 0
        entry.flags = 0
        entry.uv_multiply = float(region.get('uv_multiply', 16.0))
        entry.uv_offset = float(region.get('uv_offset', 0.0))

        batch = batch_section.content_add()
        batch.region_index = index
        batch.bounds_index = index
        batch.color_index = index
        batch.material_reference_index = int(region.get('material', 0))
        batch.bone = -1

        msec = msec_section.content_add()
        msec.node_index = 0
    if not regions:
        # Pure VFX (0-triangle) models still require at least one MSEC entry in SC2 5.0.15.
        msec = msec_section.content_add()
        msec.node_index = 0

    _write_materials(doc, model, materials)
    _write_attachments(doc, model, attachments)
    _write_clips(doc, model, clips)
    return doc


def ensure_normal_blend_factors(doc, entry):
    """SC2 5.0.15 MAT_ v19/v20 bits 0x4 / 0x08000000 dereference normal_blend_mask_factor[0..7]."""
    if (hasattr(entry, 'normal_blend_mask_factor')
            and (int(getattr(entry, 'flags', 0)) & 0x08000004)
            and not entry.normal_blend_mask_factor.entries):
        sec = doc.section_for_reference(entry, 'normal_blend_mask_factor', version=0)
        for _ in range(8):
            sec.content_add()


def populate_standard_material(doc, entry, material, index=0):
    doc.section_for_reference(entry, 'name').content_from_string(
        material.get('name') or f'Material{index:02d}')
    entry.flags = int(material.get('flags', FLAG_DRAW_GEOMETRY if entry.desc.version >= 17 else 0))
    entry.blend_mode = int(material.get('blend_mode', 0))
    entry.priority = int(material.get('priority', 0))
    entry.alpha_test_threshold = int(material.get('alpha_test_threshold', 0))
    entry.hdr_emis = float(material.get('hdr_emis', 1.0))
    entry.specularity = float(material.get('specularity', 0.0))
    entry.hdr_spec = float(material.get('hdr_spec', 1.0))
    entry.blend_mode_emis1 = int(material.get('blend_mode_emis1', 2))
    entry.blend_mode_emis2 = int(material.get('blend_mode_emis2', 2))
    if hasattr(entry, 'blend_mode_layer'):
        entry.blend_mode_layer = int(material.get('blend_mode_layer', 2))
    entry.material_class = int(material.get('material_class', 0))
    if hasattr(entry, 'spec_mode'):
        entry.spec_mode = int(material.get('spec_mode', 0))
    depth_blend = float(material.get('depth_blend_falloff', 0.0))
    if hasattr(entry, 'depth_blend_falloff'):
        entry.depth_blend_falloff = depth_blend
    for field, default in (('hdr_envi_const', 1.0), ('hdr_envi_diff', 0.0), ('hdr_envi_spec', 0.0)):
        if hasattr(entry, field):
            setattr(entry, field, float(material.get(field, default)))
    if hasattr(entry, 'parallax_height') and 'parallax_height' in material:
        entry.parallax_height.default = float(material['parallax_height'])
    if 'additional_flags' in material:
        entry.additional_flags = int(material['additional_flags'])
    else:
        entry.additional_flags = (
            (1 if depth_blend != 0.0 else 0)
            | (4 if entry.flags & 1 else 0)
            | (8 if entry.flags & 2 else 0)
        )

    diffuse = material.get('diffuse')
    layers = material.get('layers') or ({'diff': {'path': diffuse}} if diffuse else {})
    rtt_mask = int(material.get('rtt_channels_used', 0))
    for slot, spec in layers.items():
        layer = write_layer(doc, entry, slot, spec)
        vc = int(getattr(layer, 'video_channel', -1))
        if 0 <= vc <= 6:
            rtt_mask |= (1 << vc)
    for field in entry.desc.fields:
        if field.startswith('layer_') and field[6:] not in layers:
            write_layer(doc, entry, field[6:], {'flags': 0})
    if hasattr(entry, 'rtt_channels_used'):
        entry.rtt_channels_used = rtt_mask
    ensure_normal_blend_factors(doc, entry)


def _write_materials(doc, model, materials):
    if not materials:
        return
    references = doc.section_for_reference(model, 'material_references', version=0)
    standard = doc.section_for_reference(model, 'materials_standard', version=20)
    for index, material in enumerate(materials):
        reference = references.content_add()
        reference.type = 1
        reference.material_index = index

        entry = standard.content_add()
        populate_standard_material(doc, entry, material, index)


def write_layer(doc, material, slot, spec):
    field='creepLayer' if slot=='creep' and material.desc.history.name=='CREP' else 'layer_'+slot
    reference = getattr(material, field)
    if reference.entries:
        layer = doc[reference][0]
    else:
        layer = doc.section_for_reference(material, field, version=26).content_add()
        layer.color_multiply.null = layer.color_brightness.null = 1.0
        layer.uv_tiling.null.x = layer.uv_tiling.null.y = 1.0
        layer.uv_w_scale.default = layer.uv_w_scale.null = 1.0
        scale = layer.uv_triplanar_scale.null
        scale.x = scale.y = scale.z = 1.0
    if spec.get('path') and not spec.get('constant'):
        if layer.color_bitmap.index:
            doc[layer.color_bitmap.index].content_from_string(spec['path'])
        else:
            doc.section_for_reference(layer, 'color_bitmap').content_from_string(spec['path'])
    layer.flags = int(spec.get('flags', 0xec))
    layer.color_channels = int(spec.get('channels', 0))
    layer.uv_source = int(spec.get('uv_source', 0))
    if spec.get('constant'):
        for section in doc:
            section.references[:]=[ref for ref in section.references if ref is not layer.color_bitmap]
        layer.color_bitmap.index=layer.color_bitmap.entries=0
        layer.flags |= 0x400
        for channel, value in zip(('r','g','b','a'), spec.get('color',(1,1,1,1))):
            setattr(layer.color_value.default,channel,round(max(0,min(1,value))*255))
    else:
        layer.flags &= ~0x400
    for field, value in (('color_multiply',spec.get('rgb_multiply',1)),
                         ('color_add',spec.get('rgb_add',0)),
                         ('color_brightness',spec.get('alpha',1)),
                         ('uv_flipbook_frame',spec.get('flipbook_frame',0))):
        getattr(layer,field).default = value
    for field, value in (('uv_offset',spec.get('uv_offset',(0,0))),
                         ('uv_tiling',spec.get('uv_tiling',(1,1))),
                         ('uv_angle',spec.get('uv_angle',(0,0,0)))):
        target = getattr(layer,field).default
        for axis, component in zip(('x','y','z'),value): setattr(target,axis,float(component))
    for field, default in (('uv_triplanar_offset',(0,0,0)), ('uv_triplanar_scale',(1,1,1))):
        if hasattr(layer, field) and (field in spec or field == 'uv_triplanar_scale'):
            val = spec.get(field, default)
            target = getattr(layer, field).default
            for axis, component in zip(('x','y','z'), val):
                setattr(target, axis, float(component))
    for field in ('fresnel_translation', 'fresnel_invert_mask'):
        if field in spec and hasattr(layer, field):
            target = getattr(layer, field)
            for axis, component in zip(('x','y','z'), spec[field]):
                setattr(target, axis, float(component))
    for field in ('uv_flipbook_rows','uv_flipbook_cols','fresnel_type','fresnel_exponent',
                  'fresnel_min','fresnel_max_offset','fresnel_yaw','fresnel_pitch',
                  'noise_type','noise_amplitude','noise_frequency',
                  'video_channel','video_frame_rate','video_frame_start',
                  'video_frame_end','video_mode','video_sync_timing'):
        if field in spec and hasattr(layer, field):
            setattr(layer, field, spec[field])
    for field in ('video_play', 'video_restart'):
        if field in spec and hasattr(layer, field):
            getattr(layer, field).default = int(spec[field])
    return layer


def _write_attachments(doc, model, attachments):
    if not attachments:
        return
    section = doc.section_for_reference(model, 'attachment_points', version=1)
    for index, attachment in enumerate(attachments):
        entry = section.content_add()
        entry.unknown00 = -1
        entry.bone = int(attachment.get('bone', 0))
        doc.section_for_reference(entry, 'name').content_from_string(
            attachment.get('name') or f'Ref_{index:02d}')
    if hasattr(model, 'attachment_points_addon'):
        doc.section_for_reference(model, 'attachment_points_addon', version=0).content = [65535] * len(attachments)


def _write_clips(doc, model, clips):
    """One SEQS record and one STC_ collection per clip.

    The transform tracks themselves are created by the animation exporter, which knows
    which bones the actions animate.
    """
    if not clips:
        return
    sequences = doc.section_for_reference(model, 'sequences', version=2)
    groups = doc.section_for_reference(model, 'sequence_transformation_groups',
                                       version=0)
    collections = doc.section_for_reference(
        model, 'sequence_transformation_collections', version=4)

    for index, clip in enumerate(clips):
        group = groups.content_add()
        doc.section_for_reference(group, 'name').content_from_string(clip['name'])
        doc.section_for_reference(group, 'stc_indices').content = [index]
        sequence = sequences.content_add()
        sequence.id = index
        sequence.index = index
        doc.section_for_reference(sequence, 'name').content_from_string(
            clip['name'])
        sequence.anim_ms_start = int(clip.get('start_ms', 0))
        sequence.anim_ms_end = int(clip.get('end_ms', 1000))
        sequence.movement_speed = 0.0
        sequence.flags = int(clip.get('flags', 0))
        sequence.frequency = 0
        sequence.replay_start = 1
        sequence.replay_end = 1
        sequence.ms_blend = 100

        collection = collections.content_add()
        doc.section_for_reference(collection, 'name').content_from_string(
            clip['name'])
        collection.concurrent = 0
        from . import priority as core_priority
        collection.priority = int(clip.get('priority', core_priority.default_priority(clip['name'])))
        collection.sts_index = 0
        collection.sts_index_fb = 0
        collection.ref_count = 0
        doc.section_for_reference(collection, 'anim_ids').content = []
        doc.section_for_reference(collection, 'anim_refs').content = []
