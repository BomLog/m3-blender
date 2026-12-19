# -*- coding: utf-8 -*-
"""Write Blender geometry back into the archived M3 document.

Only the geometry sections are rebuilt (vertex buffer, faces, regions, bone
lookup table, bounds).  Bones, materials, animation and effects come from the
archived original bytes, so they survive editing untouched.
"""

import os
import struct
import tempfile

import bpy

from ..core import vertexfmt
from ..core.document import M3Document
from ..core.schema import M3FieldInt
from . import archive
from .convert import pack_u8n, to_m3_uv

REGION_PROP = 'sc2_m3_region'
UV_PROPS = ('uv0', 'uv1', 'uv2', 'uv3', 'uv4')


class ExportError(Exception):
    """Raised when the scene cannot be written as M3."""


def _clamp_int16(value):
    return max(-32768, min(32767, int(round(value))))


def _clamp_byte(value):
    return max(0, min(255, int(round(value))))


# ------------------------------------------------------------------ packing

def _pack_vertex(desc, data):
    """Serialise one vertex using the field order of ``desc``."""
    out = bytearray()

    for field in desc.fields.values():
        name = field.name

        if name == 'pos':
            out += struct.pack('<3f', *data['pos'])

        elif name.startswith('weight'):
            out += struct.pack('<B', data['weights'].get(int(name[6:]), 0))

        elif name.startswith('lookup'):
            out += struct.pack('<B', data['lookups'].get(int(name[6:]), 0))

        elif name == 'normal':
            normal = data['normal']
            out += bytes((pack_u8n(normal[0]), pack_u8n(normal[1]), pack_u8n(normal[2])))

        elif name == 'sign':
            out += bytes((data.get('sign', 0) & 0xFF,))

        elif name == 'col':
            red, green, blue, alpha = data['color']
            out += bytes((_clamp_byte(blue * 255.0), _clamp_byte(green * 255.0),
                          _clamp_byte(red * 255.0), _clamp_byte(alpha * 255.0)))

        elif name.startswith('uv'):
            u, v = data['uvs'].get(int(name[2:]), (0.0, 0.0))
            out += struct.pack('<2h', _clamp_int16(u), _clamp_int16(v))

        elif name == 'tan':
            tangent = data['tangent']
            out += bytes((pack_u8n(tangent[0]), pack_u8n(tangent[1]), pack_u8n(tangent[2])))

        elif name == 'unused':
            out += b'\x00'

        else:
            # exotic flag bits: keep the schema default rather than garbage
            if isinstance(field, M3FieldInt) and field.default_value:
                out += field.struct_format.pack(field.default_value)
            else:
                out += bytes(field.size)

    if len(out) != desc.size:
        raise ExportError(f'packed vertex is {len(out)} bytes, expected {desc.size}')
    return bytes(out)


# ----------------------------------------------------------------- gathering

def _bone_indices(arm_obj, doc):
    """Map bone name -> M3 bone index.

    Blender orders ``armature.bones`` by hierarchy, which does not match the M3
    bone indices, so the order recorded at import time is used instead.
    """
    from .importer import bone_order

    m3_bones = doc[doc.model.bones]
    names = bone_order(arm_obj)

    if len(names) != len(m3_bones):
        raise ExportError(f'骨架有 {len(names)} 根骨骼，M3 有 {len(m3_bones)} 根；'
                          f'请使用 M3 骨骼编辑入口同步场景与归档')

    for index, name in enumerate(names):
        if name not in arm_obj.data.bones:
            raise ExportError(f'骨骼 “{name}” 不见了；请恢复原名后使用“重命名 M3 骨骼”同步修改')

    return {name: index for index, name in enumerate(names)}


def _gather_region(obj, uv_props, skin_count, bone_index_by_name, need_tangent,
                   need_normal, need_color, uv_multiply, uv_offset):
    """Read one mesh object and return (vertices, faces, used_bone_indices)."""
    mesh = obj.data
    mesh.calc_loop_triangles()

    matrix = obj.matrix_local
    basis = matrix.to_3x3()
    try:
        normal_basis = basis.inverted().transposed()
    except ValueError:
        normal_basis = basis

    corner_normals = mesh.corner_normals if need_normal else None
    color_layer = None
    if need_color and len(mesh.color_attributes):
        color_layer = mesh.color_attributes.active_color or mesh.color_attributes[0]

    primary_uv = mesh.uv_layers.get('uv0') or next(
        (layer for layer in mesh.uv_layers if layer.active_render), mesh.uv_layers.active)
    tangents = None
    if need_tangent and len(mesh.uv_layers):
        try:
            mesh.calc_tangents(uvmap=primary_uv.name)
            tangents = mesh.loops
        except RuntimeError:
            tangents = None

    uv_layers = [(index, mesh.uv_layers[prop]) for index, prop in enumerate(uv_props)
                 if prop in mesh.uv_layers]
    if uv_props and not any(index == 0 for index, _layer in uv_layers):
        active_uv = next((layer for layer in mesh.uv_layers if layer.active_render),
                         mesh.uv_layers.active)
        if active_uv is not None:
            uv_layers.insert(0, (0, active_uv))
    used_uvs = {layer.name for _index, layer in uv_layers}
    remaining = iter(layer for layer in mesh.uv_layers if layer.name not in used_uvs)
    for index in range(len(uv_props)):
        if not any(i == index for i, _layer in uv_layers):
            layer = next(remaining, None)
            if layer is not None: uv_layers.append((index, layer))
    uv_layers.sort(key=lambda item: item[0])
    weights_by_vertex = {}
    for vertex in mesh.vertices:
        entries = []
        for group in vertex.groups:
            if not group.weight:
                continue
            name = obj.vertex_groups[group.group].name
            bone_index = bone_index_by_name.get(name)
            if bone_index is not None:
                entries.append((bone_index, group.weight))
        if entries:
            entries.sort(key=lambda item: item[1], reverse=True)
            if len(entries) > skin_count:
                raise ExportError(f'{obj.name}: 顶点 {vertex.index} 有 {len(entries)} 个骨骼权重，'
                                  f'当前 M3 布局最多支持 {skin_count} 个；请先减权')
            entries = entries[:skin_count]
            total = sum(weight for _, weight in entries)
            if total > 0.0:
                entries = [(bone, weight / total) for bone, weight in entries]
        weights_by_vertex[vertex.index] = entries

    vertices = []
    faces = []
    key_to_index = {}
    used_bones = set()

    for triangle in mesh.loop_triangles:
        triangle_indices = []
        for loop_index in triangle.loops:
            loop = mesh.loops[loop_index]
            vertex_index = loop.vertex_index

            position = matrix @ mesh.vertices[vertex_index].co

            normal = (0.0, 0.0, 0.0)
            if corner_normals is not None:
                vector = corner_normals[loop_index].vector
                rotated = (normal_basis @ vector).normalized()
                normal = (rotated.x, rotated.y, rotated.z)

            uvs = {}
            for uv_index, layer in uv_layers:
                uv = layer.data[loop_index].uv
                uvs[uv_index] = to_m3_uv(uv[0], uv[1], uv_multiply, uv_offset)

            color = (1.0, 1.0, 1.0, 1.0)
            if color_layer is not None:
                color_index = vertex_index if color_layer.domain == 'POINT' else loop_index
                color = tuple(color_layer.data[color_index].color)

            tangent = (1.0, 0.0, 0.0)
            sign = 0
            if tangents is not None:
                vector = (basis @ loop.tangent).normalized()
                tangent = (vector.x, vector.y, vector.z)
                # M3 V is flipped relative to Blender, reversing handedness.
                handedness = -loop.bitangent_sign * (-1 if basis.determinant() < 0 else 1)
                sign = 255 if handedness > 0 else 0

            bone_ids = weights_by_vertex.get(vertex_index, [])
            for bone_index, _ in bone_ids:
                used_bones.add(bone_index)

            key = (round(position.x, 6), round(position.y, 6), round(position.z, 6),
                   round(normal[0], 5), round(normal[1], 5), round(normal[2], 5),
                   tuple((index, round(uv[0], 4), round(uv[1], 4)) for index, uv in uvs.items()),
                   tuple(bone_ids), tuple(round(value, 5) for value in color),
                   round(tangent[0], 4), round(tangent[1], 4), round(tangent[2], 4), sign)

            index = key_to_index.get(key)
            if index is None:
                index = len(vertices)
                key_to_index[key] = index
                vertices.append({
                    'pos': (position.x, position.y, position.z),
                    'normal': normal,
                    'uvs': uvs,
                    'color': color,
                    'tangent': tangent,
                    'sign': sign,
                    'weights': {},
                    'lookups': {},
                    'bone_ids': bone_ids,
                })
            triangle_indices.append(index)

        if len(set(triangle_indices)) == 3:
            faces.extend(triangle_indices)

    return vertices, faces, used_bones


# --------------------------------------------------------------------- entry

def _section_of(doc, reference):
    """The section a reference points at, even when it holds no entries yet.

    A model built from scratch starts with empty vertex/face sections, and the
    geometry pass fills them in; requiring entries here made those models impossible
    to export.
    """
    index = getattr(reference, 'index', -1)
    if not isinstance(index, int) or index < 0 or index >= len(doc):
        return None
    return doc[index]


def build_document(context, arm_obj):
    """Preview constraints must never become authored bone animation."""
    if arm_obj is None or arm_obj.type!='ARMATURE':raise ExportError('请选择有 M3 归档的骨架')
    constraints=[c for b in (arm_obj.pose.bones if arm_obj.pose else ()) for c in b.constraints
                 if c.name.startswith(('SC2 Physics Preview','SC2 Behavior Preview'))]
    saved=[c.mute for c in constraints]
    try:
        for c in constraints:c.mute=True
        if constraints:context.view_layer.update()
        return _build_document(context,arm_obj)
    finally:
        for c,mute in zip(constraints,saved):c.mute=mute
        if constraints:context.view_layer.update()


def _build_document(context, arm_obj):
    """Build current geometry, animation and authored records for every format."""
    raw = archive.load(arm_obj)
    if raw is None:
        raise ExportError('这个骨架没有归档的 M3 原始数据；请先导入一个 .m3 再导出')

    from . import progress
    progress.begin(f'导出 {arm_obj.name}')
    progress.step(0.05, '读取归档')
    if arm_obj.get('sc2_m3_from_scene'):
        from . import scene_model
        doc, _counts = scene_model.document_from_scene(
            arm_obj, export_animation=bool(arm_obj.get('sc2_m3_export_animation', True)))
        # Resolve the just-created references before the normal editing passes.
        doc = M3Document.load_bytes(doc.to_bytes())
    else:
        doc = M3Document.load_bytes(raw)
        from . import clip_edit
        clip_edit.apply_source_names(doc, arm_obj)
        from .importer import bone_order
        if set(bone_order(arm_obj)) != {bone.name for bone in arm_obj.data.bones}:
            raise ExportError('检测到未同步的骨架结构修改；请先恢复原结构，再使用 M3 新增、重命名或删除未使用骨骼入口')
    model = doc.model
    from . import importer as blender_importer
    divisions = doc[model.divisions]
    # effect models can be animation only: there is nothing to rebuild then
    progress.step(0.25, '重建几何')
    if len(divisions) and divisions[0].regions.entries:
        _rebuild_geometry(doc, model, arm_obj, divisions[0])

    # Every authoring pass needs the complete source skeleton.
    bone_names = [name for name in blender_importer.bone_order(arm_obj)
                  if name in {doc[bone.name].content_to_string()
                              for bone in doc[model.bones]}]

    progress.step(0.45, '写回材质')
    # material names and swapped textures, if the user changed them
    from . import materials as blender_materials
    blender_materials.apply_edits(doc, arm_obj)
    from . import material_authoring
    material_authoring.apply(doc, arm_obj)

    # Anim Props: the SEQS fields the user edited in the clip panel
    from . import anim_props
    from . import animations
    actions = [action for action, _slot in animations.model_actions(arm_obj)]
    anim_props.apply(doc, anim_props.collect(actions))
    anim_props.apply_anim_sets(doc, anim_props.collect_anim_sets(actions))

    # newly created lights and cameras
    from . import nodes
    from . import importer as node_importer
    node_entries = {}
    nodes.apply(doc, arm_obj, bone_names, node_entries)
    from . import native_nodes
    native_nodes.apply(doc,arm_obj,node_entries)
    from . import physics_shapes
    physics_shapes.apply(doc,arm_obj,node_entries)
    from . import particle_authoring
    particle_authoring.apply(doc,arm_obj,node_entries)

    # events: new EVNT records become sdev keys of their clip
    from . import event_edit
    from . import importer as event_importer
    event_edit.apply(doc, arm_obj, bone_names)
    doc.resolve()
    doc.sync_reference_counts()

    # events: rename / delete / de-duplicate the existing records
    event_edit.apply_edits(doc, arm_obj)
    doc.resolve()
    doc.sync_reference_counts()

    progress.step(0.62, '附加点与轨道集')
    # attachment points: the empties are the source of truth
    from . import attachment_edit
    from . import importer as blender_importer
    attachment_edit.apply(doc, arm_obj, bone_names)

    progress.step(0.75, '写回动画')
    # animation: write the action poses back over the existing keys
    from . import anim_export
    from . import importer as blender_importer
    # no try/except here: apply() already returns early for a model without
    # animation, and swallowing errors hid a real export bug for a while
    anim_export.apply(doc, arm_obj, bone_names)
    doc.resolve()
    doc.sync_reference_counts()
    from . import effect_transforms
    effect_transforms.apply(doc, arm_obj, node_entries)
    doc.resolve()
    doc.sync_reference_counts()
    from . import spline_authoring
    spline_authoring.apply(doc, arm_obj, node_entries)
    from . import parameter_animation
    parameter_ids = parameter_animation.apply(doc, arm_obj, node_entries)
    from . import track_sets
    track_sets.apply(doc, arm_obj)
    doc.resolve()
    doc.sync_reference_counts()
    track_sets.apply_membership(doc, arm_obj, parameter_ids)
    from ..core.animation_edit import sync_sts
    sync_sts(doc)
    from . import volume_authoring
    volume_authoring.apply(doc, arm_obj, bone_names)
    from . import behaviour_rig
    behaviour_rig.apply(doc, arm_obj, bone_names)
    native_nodes.prune(doc,arm_obj)
    doc.resolve();doc.sync_reference_counts()
    from . import behavior_authoring
    behavior_authoring.validate(doc)
    sync_sts(doc)

    # Pending scene bindings and animation must exist before deciding a bone is
    # unused. Only the delivery document is compacted, never the scene/archive.
    from . import export_settings as reduction_settings
    if reduction_settings.reduction_enabled():
        arm_obj['sc2_m3_bones_removed'] = reduction_settings.reduce_bones(doc)

    # export options: thin the animation keys when a quality is selected
    from . import export_settings
    tolerance = export_settings.tolerance()
    if tolerance > 0.0:
        export_settings.thin_tracks(doc, tolerance)

    _ensure_sc2_5015_invariants(doc)

    progress.step(0.92, '序列化')
    doc.resolve()
    doc.sync_reference_counts()
    doc.scene_nodes=node_entries
    return doc


def _ensure_sc2_5015_invariants(doc):
    """Enforce SC2 5.0.15 runtime invariants that otherwise crash Cutscene Editor."""
    model = doc.model
    # 1. MODL.attachment_points_addon must match ATT_ length whenever ATT_ is non-empty.
    if hasattr(model, 'attachment_points') and hasattr(model, 'attachment_points_addon'):
        atts = doc[model.attachment_points]
        att_count = len(atts)
        if att_count > 0:
            addon_ref = model.attachment_points_addon
            prev = list(doc[addon_ref]) if getattr(addon_ref, 'entries', 0) and 0 < addon_ref.index < len(doc) else []
            if len(prev) != att_count:
                synced = prev[:att_count] + [65535] * max(0, att_count - len(prev))
                doc.section_for_reference(model, 'attachment_points_addon', version=0).content = synced

    # 2. DIV_[0].msec must have >= 1 entry even on 0-triangle pure-VFX models.
    if hasattr(model, 'divisions'):
        divs = doc[model.divisions]
        if len(divs):
            msec_sec = _section_of(doc, divs[0].msec)
            if msec_sec is None:
                msec_sec = doc.section_for_reference(divs[0], 'msec', version=1)
            if len(msec_sec) == 0:
                entry = msec_sec.content_add()
                entry.node_index = 0

    # 3. PAR_[i].index_plus_length = len(material_references) + i.
    if hasattr(model, 'particle_systems') and hasattr(model, 'material_references'):
        mref_count = len(doc[model.material_references])
        for i, par in enumerate(doc[model.particle_systems]):
            if hasattr(par, 'index_plus_length'):
                par.index_plus_length = mref_count + i

    # 4. MAT_ v19/v20 bits 0x4 / 0x08000000 (NormalBlending) dereference normal_blend_mask_factor.
    if hasattr(model, 'materials_standard'):
        from ..core.model_builder import ensure_normal_blend_factors
        for mt in doc[model.materials_standard]:
            ensure_normal_blend_factors(doc, mt)


def write_document(doc, filepath, transaction=None):
    """Replace the target only after serialization and the complete write succeed."""
    data = doc.to_bytes()
    if transaction is not None:
        transaction.write(filepath,data)
        return data
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='wb', dir=os.path.dirname(os.path.abspath(filepath)),
                                         prefix='.sc2_m3_', delete=False) as handle:
            temporary = handle.name
            handle.write(data)
        os.replace(temporary, filepath)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)
    return data


def strip_animations(doc):
    """Remove all sequence and animation collection sections (Art Tools §16.6 Model-only output)."""
    model = doc.model
    for field in ('sequences', 'sequence_transformation_groups',
                  'sequence_transformation_collections', 'sts', 'bone_anim_sets'):
        ref = getattr(model, field, None)
        if ref is None:
            continue
        if getattr(ref, 'entries', 0) and 0 < ref.index < len(doc):
            doc[ref.index].content = []
        ref.entries = 0
        ref.index = 0
    doc.prune_unreferenced()
    return doc


def export_model_only(context, arm_obj, filepath):
    """Export geometry/skeleton/materials/effects only, stripping animations."""
    from .export_transaction import ExportTransaction
    with ExportTransaction() as transaction:
        doc = prepare_document(context, arm_obj, transaction)
        strip_animations(doc)
        return finish_document(context, arm_obj, doc, filepath, transaction)


def export_m3(context, arm_obj, filepath, output_mode=None):
    from .export_transaction import ExportTransaction
    from . import export_settings
    mode = output_mode or export_settings.output_mode(context.scene)
    with ExportTransaction() as transaction:
        doc=prepare_document(context,arm_obj,transaction)
        if mode == 'MODEL':
            strip_animations(doc)
        return finish_document(context,arm_obj,doc,filepath,transaction)


def prepare_document(context,arm_obj,transaction=None):
    doc = build_document(context, arm_obj)
    from . import dds_write
    if dds_write.enabled() and dds_write.convert_materials(arm_obj,transaction):
        doc=build_document(context,arm_obj)
    return doc


def finish_document(context,arm_obj,doc,filepath,transaction=None):
    from . import dds_write
    if transaction is None:
        from .export_transaction import ExportTransaction
        with ExportTransaction() as transaction:
            return finish_document(context,arm_obj,doc,filepath,transaction)
    textures=[]
    from . import animation_sets
    animation_sets.apply(doc,arm_obj)
    if context.scene.get(dds_write.PACKAGE_PROP,False):
        doc.to_bytes()  # Serialization must succeed before dependency writes.
        textures=dds_write.package(doc,arm_obj,os.path.dirname(os.path.abspath(filepath)),transaction)
    data = write_document(doc, filepath,transaction)
    from . import progress, export_settings
    export_settings.commit(filepath,scene=context.scene,textures=textures,transaction=transaction)
    progress.end(f'已导出 {os.path.basename(filepath)}')
    return data


def _update_bounds(doc, model, division, min_corner, max_corner):
    radius = max((max_corner[axis] - min_corner[axis]) for axis in range(3)) * 0.5

    def write_bnds(bnds):
        bnds.min.x, bnds.min.y, bnds.min.z = min_corner
        bnds.max.x, bnds.max.y, bnds.max.z = max_corner
        bnds.radius = radius

    boundings = model.boundings
    if boundings is not None and hasattr(boundings, 'min'):
        write_bnds(boundings)

    msec_section = _section_of(doc, division.msec)
    if msec_section is not None and len(msec_section):
        bounding = msec_section[0].bounding
        write_bnds(bounding.default)
        write_bnds(bounding.null)



def _subdivide_region_data(vertices, faces, chunk_size, subdivide_height):
    """Split a region's triangles into spatial grid chunks (§16.10-12 Subdivide Meshes)."""
    import math
    if not faces or chunk_size <= 0:
        return [(vertices, faces)]
    buckets = {}
    for tri_start in range(0, len(faces), 3):
        i0, i1, i2 = faces[tri_start], faces[tri_start + 1], faces[tri_start + 2]
        p0, p1, p2 = vertices[i0]['pos'], vertices[i1]['pos'], vertices[i2]['pos']
        cx = (p0[0] + p1[0] + p2[0]) / 3.0
        cy = (p0[1] + p1[1] + p2[1]) / 3.0
        cz = (p0[2] + p1[2] + p2[2]) / 3.0
        key = (math.floor(cx / chunk_size), math.floor(cy / chunk_size),
               math.floor(cz / chunk_size) if subdivide_height else 0)
        buckets.setdefault(key, []).append((i0, i1, i2))
    if len(buckets) <= 1:
        return [(vertices, faces)]
    chunks = []
    for key in sorted(buckets):
        remap = {}
        chunk_verts = []
        chunk_faces = []
        for tri in buckets[key]:
            for old_idx in tri:
                new_idx = remap.get(old_idx)
                if new_idx is None:
                    new_idx = len(chunk_verts)
                    remap[old_idx] = new_idx
                    chunk_verts.append(vertices[old_idx])
                chunk_faces.append(new_idx)
        chunks.append((chunk_verts, chunk_faces))
    return chunks


def _rebuild_geometry(doc, model, arm_obj, division):
    """Rewrite the vertex, index and region data from the scene."""
    from . import export_settings
    regions_section = _section_of(doc, division.regions)
    if regions_section is None:
        return
    region_count = len(regions_section)
    divisions = doc[model.divisions]
    division = divisions[0]

    regions_section = _section_of(doc, division.regions)
    region_count = len(regions_section)

    region_objects = {}
    for child in arm_obj.children:
        if child.type == 'MESH' and REGION_PROP in child:
            region_objects[int(child[REGION_PROP])] = child
    missing = [index for index in range(region_count) if index not in region_objects]
    if missing:
        raise ExportError(f'缺少分区对象：{missing}（不要删除导入生成的网格）')

    # Export Vertex RGBA on any material forces FLAG_COLOR in the exported vertex layout.
    if any((slot.material.get('sc2_m3_standard') or {}).get('export_vertex_rgba')
           for obj in region_objects.values() for slot in obj.material_slots if slot.material):
        model.vertex_flags |= vertexfmt.FLAG_COLOR

    flags = model.vertex_flags
    desc = vertexfmt.vertex_description(flags)
    uv_props = [prop for prop in UV_PROPS if prop in desc.fields]
    need_tangent = 'tan' in desc.fields or 'tanf' in desc.fields
    need_normal = 'normal' in desc.fields or 'normalf' in desc.fields
    need_color = 'col' in desc.fields
    skin_count = (2 if flags & vertexfmt.FLAG_SKIN0 else 0) + \
                 (2 if flags & vertexfmt.FLAG_SKIN1 else 0)
    skin_count = max(1, min(4, skin_count))

    bone_index_by_name = _bone_indices(arm_obj, doc)

    subdivide_on, chunk_size, subdivide_z = export_settings.subdivide_settings()
    separate_on = export_settings.separate_meshes()
    batches_section = _section_of(doc, division.batches)
    msec_section = _section_of(doc, division.msec)

    gathered = []
    for region_index in range(region_count):
        region = regions_section[region_index]
        obj = region_objects[region_index]
        vertices, faces, used_bones = _gather_region(
            obj, uv_props, skin_count, bone_index_by_name, need_tangent,
            need_normal, need_color,
            getattr(region, 'uv_multiply', 16.0), getattr(region, 'uv_offset', 0.0))
        gathered.append((region_index, region, vertices, faces, used_bones))

    # Optional: merge regions sharing identical material/uv/flags when Separate Meshes=False
    can_restructure = (
        batches_section is not None and len(batches_section) == region_count
        and not (getattr(model, 'physics_cloths', None) and model.physics_cloths.entries)
        and all(batches_section[i].region_index == i and batches_section[i].bone == -1 for i in range(region_count))
    )
    if not separate_on and not subdivide_on and can_restructure and region_count > 1:
        merged_groups = []
        key_map = {}
        for region_index, region, vertices, faces, used_bones in gathered:
            batch = batches_section[region_index]
            key = (batch.material_reference_index, batch.flags, batch.priority_plane,
                   getattr(region, 'flags', 0), getattr(region, 'uv_multiply', 16.0),
                   getattr(region, 'uv_offset', 0.0))
            if key not in key_map:
                key_map[key] = len(merged_groups)
                merged_groups.append([region_index, region, batch, list(vertices), list(faces), set(used_bones)])
            else:
                grp = merged_groups[key_map[key]]
                v_off = len(grp[3])
                grp[3].extend(vertices)
                grp[4].extend(idx + v_off for idx in faces)
                grp[5].update(used_bones)
        if len(merged_groups) < region_count:
            new_regions = []
            new_batches = []
            new_msecs = []
            gathered = []
            for new_idx, (old_idx, reg, bat, verts, fcs, bones_set) in enumerate(merged_groups):
                reg_copy = reg.copy()
                reg_copy.id = new_idx
                bat_copy = bat.copy()
                bat_copy.region_index = new_idx
                bat_copy.bounds_index = new_idx
                bat_copy.color_index = new_idx
                new_regions.append(reg_copy)
                new_batches.append(bat_copy)
                if msec_section is not None and old_idx < len(msec_section):
                    new_msecs.append(msec_section[old_idx].copy())
                gathered.append((new_idx, reg_copy, verts, fcs, bones_set))
            regions_section.content = new_regions
            batches_section.content = new_batches
            if msec_section is not None and new_msecs:
                msec_section.content = new_msecs

    # Optional: spatial chunk subdivision (§16.10-12 Subdivide Meshes)
    if subdivide_on and can_restructure:
        expanded_regions = []
        expanded_batches = []
        expanded_msecs = []
        expanded_gathered = []
        did_split = False
        for region_index, region, vertices, faces, used_bones in gathered:
            chunks = _subdivide_region_data(vertices, faces, chunk_size, subdivide_z)
            if len(chunks) > 1:
                did_split = True
            batch = batches_section[region_index]
            for c_verts, c_faces in chunks:
                new_idx = len(expanded_regions)
                reg_copy = region.copy()
                reg_copy.id = new_idx
                bat_copy = batch.copy()
                bat_copy.region_index = new_idx
                bat_copy.bounds_index = new_idx
                bat_copy.color_index = new_idx
                c_bones = {b for v in c_verts for b, _w in v['bone_ids']}
                expanded_regions.append(reg_copy)
                expanded_batches.append(bat_copy)
                if msec_section is not None and region_index < len(msec_section):
                    expanded_msecs.append(msec_section[region_index].copy())
                expanded_gathered.append((new_idx, reg_copy, c_verts, c_faces, c_bones))
        if did_split:
            regions_section.content = expanded_regions
            batches_section.content = expanded_batches
            if msec_section is not None and expanded_msecs:
                msec_section.content = expanded_msecs
            gathered = expanded_gathered

    all_vertices = []
    all_faces = []
    all_lookups = []
    buffer = bytearray()
    min_corner = [float('inf')] * 3
    max_corner = [float('-inf')] * 3

    for _region_index, region, vertices, faces, used_bones in gathered:
        lookup = sorted(used_bones)
        lookup_position = {bone: index for index, bone in enumerate(lookup)}
        first_lookup = len(all_lookups)
        all_lookups.extend(lookup)

        weights_used = 0
        first_vertex = len(all_vertices)
        for vertex in vertices:
            weights = {}
            lookups = {}
            for slot, (bone, weight) in enumerate(vertex['bone_ids'][:skin_count]):
                weights[slot] = _clamp_byte(weight * 255.0)
                lookups[slot] = lookup_position[bone]
                weights_used = max(weights_used, slot + 1)
            vertex['weights'] = weights
            vertex['lookups'] = lookups
            buffer += _pack_vertex(desc, vertex)

            position = vertex['pos']
            for axis in range(3):
                min_corner[axis] = min(min_corner[axis], position[axis])
                max_corner[axis] = max(max_corner[axis], position[axis])

        first_face = len(all_faces)
        # REGN v3+ stores region-local indices; only v2 and older used absolute ones.
        all_faces.extend(faces)
        all_vertices.extend(vertices)

        region.first_vertex_index = first_vertex
        region.vertex_count = len(vertices)
        region.first_face_index = first_face
        region.face_count = len(faces)
        region.first_bone_lookup_index = first_lookup
        region.bone_lookup_count = len(lookup)
        region.vertex_lookups_used = max(1, weights_used) if lookup else 0

    vertices_bytes = len(buffer) // desc.size if desc.size else 0
    if vertices_bytes != len(all_vertices):
        raise ExportError(f'顶点缓冲不一致：{len(buffer)} 字节 / {desc.size} '
                          f'步长 = {vertices_bytes}，实际 {len(all_vertices)} 个顶点')

    vertices_section = _section_of(doc, model.vertices)
    faces_section = _section_of(doc, division.faces)
    lookup_section = _section_of(doc, model.bone_lookup)
    if vertices_section is None or faces_section is None:
        raise ExportError('M3 缺少顶点或索引 section')

    vertices_section.content = list(buffer)
    faces_section.content = list(all_faces)
    if lookup_section is not None:
        lookup_section.content = list(all_lookups)
    if arm_obj.get('sc2_m3_from_scene'):
        used = set(all_lookups)
        for index, bone in enumerate(doc[model.bones]):
            bone.bit_set('flags', 'skinned', index in used)

    if min_corner[0] == float('inf'):
        min_corner = [0.0, 0.0, 0.0]
        max_corner = [0.0, 0.0, 0.0]
    _update_bounds(doc, model, division, min_corner, max_corner)

    return
