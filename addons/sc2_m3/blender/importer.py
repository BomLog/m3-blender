# -*- coding: utf-8 -*-
"""Build Blender data from an M3 document.

Only what v1 promises is built here: the bone hierarchy, the skinned meshes with
their UVs / normals / vertex colours, and one material per draw batch.  Anything
else in the file (materials in full detail, animation, effects) stays archived
and is written back untouched.
"""

import bmesh
import bpy
import mathutils
import os
from pathlib import Path

from ..core import animations as core_animations
from ..core import vertexfmt
from ..core.document import M3Document
from . import archive
from . import attachments as blender_attachments
from . import behaviors as blender_behaviors
from . import effects as blender_effects
from . import materials as blender_materials
from . import references as blender_references
from .convert import (rot_fix_matrix, to_bl_matrix, to_bl_uv, to_bl_vec3, unpack_color,
                      unpack_u8n)

UV_PROPS = ('uv0', 'uv1', 'uv2', 'uv3', 'uv4')

#: name of the custom property that records the M3 bone order
BONE_ORDER_PROP = 'sc2_m3_bone_order'


def bone_order(arm_obj):
    """Bone names in M3 order (Blender's own bone order is hierarchical)."""
    stored = arm_obj.get(BONE_ORDER_PROP)
    if stored is not None:
        return list(stored)
    return [bone.name for bone in arm_obj.data.bones]


def text_of(section):
    if section is None:
        return ''
    return ''.join(chr(c) for c in section if c != 0)


# --------------------------------------------------------------------- bones

def _bone_rest_data(doc):
    """Bind-pose matrices, head positions and bone vectors from the IREF section."""
    model = doc.model
    m3_bones = doc[model.bones]
    irefs = doc[model.bone_rests]
    if len(irefs) < len(m3_bones):
        raise ValueError(f'bone rest section has {len(irefs)} entries for '
                         f'{len(m3_bones)} bones')

    rests, heads, vectors, bind_scales = [], [], [], []
    for iref in irefs[:len(m3_bones)]:
        mat = to_bl_matrix(iref.matrix)
        mat_scale = mat.to_scale()
        for ii in range(3):
            if mat_scale[ii] < 0:
                mat[ii] = -mat[ii]

        rest = mat.inverted() @ rot_fix_matrix
        rests.append(rest)
        heads.append(rest.translation.copy())
        vectors.append(rest.col[1].to_3d().normalized())
        bind_scales.append(mathutils.Vector((
            mathutils.Vector(mat[0][0:3]).length * (-1 if mat_scale[0] < 0 else 1),
            mathutils.Vector(mat[1][0:3]).length * (-1 if mat_scale[1] < 0 else 1),
            mathutils.Vector(mat[2][0:3]).length * (-1 if mat_scale[2] < 0 else 1),
        )))
    return rests, heads, vectors, bind_scales


def _bone_tails(m3_bones, heads, vectors):
    children = [[] for _ in range(len(m3_bones))]
    for index, bone in enumerate(m3_bones):
        if 0 <= bone.parent < len(m3_bones):
            children[bone.parent].append(index)

    tails = []
    for index, (head, vector) in enumerate(zip(heads, vectors)):
        length = 0.1
        for child_index in children[index]:
            to_child = heads[child_index] - head
            if to_child.length >= 0.01 and abs(to_child.angle(vector)) < 0.1:
                length = to_child.length
        offset = length * vector
        tail = head + offset
        while (tail - head).length == 0.0:
            offset *= 2
            tail = head + offset
        tails.append(tail)
    return tails


def _bone_rolls(rests, heads, tails):
    rolls = []
    for rest, head, tail in zip(rests, heads, tails):
        v = (tail - head).normalized()
        target = mathutils.Vector((0.0, 1.0, 0.0))
        axis = target.cross(v)
        if axis.dot(axis) > 0.000001:
            axis.normalize()
            b_matrix = mathutils.Matrix.Rotation(target.angle(v), 3, axis)
        else:
            sign = 1.0 if target.dot(v) > 0 else -1.0
            b_matrix = mathutils.Matrix(((sign, 0, 0), (0, sign, 0), (0, 0, 1)))

        rot_matrix = mathutils.Matrix.Rotation(0, 3, v) @ b_matrix
        rot_matrix = rot_matrix.to_4x4()
        rot_matrix.translation = head
        matrix33 = rot_matrix.to_3x3()

        z_x = matrix33.col[2].angle(rest.col[0].to_3d())
        z_z = matrix33.col[2].angle(rest.col[2].to_3d())
        rolls.append(z_z if z_x > 3.141592653589793 / 2 else -z_z)
    return rolls


def create_armature(context, doc, name):
    """Create the armature object and its bones, matching the M3 hierarchy 1:1."""
    scene = context.scene
    m3_bones = doc[doc.model.bones]

    arm_data = bpy.data.armatures.new(name)
    arm_obj = bpy.data.objects.new(name, arm_data)
    scene.collection.objects.link(arm_obj)

    # bones sit inside the hull: draw them through the mesh, otherwise the model
    # looks like it has no skeleton at all
    arm_obj.show_in_front = True
    arm_obj['sc2_m3_skin_bones'] = int(getattr(doc.model, 'skin_bone_count', 0) or 0)
    if hasattr(arm_data, 'show_names'):
        arm_data.show_names = False

    rests, heads, vectors, bind_scales = _bone_rest_data(doc)
    tails = _bone_tails(m3_bones, heads, vectors)
    rolls = _bone_rolls(rests, heads, tails)

    view_layer = context.view_layer
    view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')

    edit_bones = []
    names = []
    for m3_bone in m3_bones:
        wanted = text_of(doc[m3_bone.name]) or 'Bone'
        edit_bone = arm_data.edit_bones.new(wanted)
        edit_bones.append(edit_bone)
        names.append(edit_bone.name)

    for index, m3_bone in enumerate(m3_bones):
        edit_bone = edit_bones[index]
        edit_bone.head = heads[index]
        edit_bone.tail = tails[index]
        edit_bone.roll = rolls[index]
        edit_bone.select_tail = False
        if 0 <= m3_bone.parent < len(edit_bones):
            edit_bone.parent = edit_bones[m3_bone.parent]

    bpy.ops.object.mode_set(mode='OBJECT')

    # Blender reorders bones by hierarchy, so keep the M3 order explicitly:
    # every index into the M3 file (animation ids, bone lookups, weights) uses it.
    arm_obj[BONE_ORDER_PROP] = list(names)
    return arm_obj, names, bind_scales


def _bind_pose_note():
    """Why the pose bones are left at their rest pose.

    Skinning is ``vertex' = pose @ rest^-1 @ vertex``.  With ``matrix_basis``
    left at identity the pose equals the rest pose, so the mesh is drawn exactly
    as stored in the M3 file — which is what a bind-pose import must do.

    M3 also carries a separate "default pose" in ``BONE.location/rotation/scale``.
    Reproducing it (as m3studio did) is only useful once animation is imported;
    for v1 it would move the mesh away from the bind pose, so it is not applied.
    """


# --------------------------------------------------------------------- meshes

def _read_vertices(doc):
    """Decode the whole vertex buffer with the layout implied by the flags."""
    model = doc.model
    desc = vertexfmt.vertex_description(model.vertex_flags)
    section = doc[model.vertices]
    # a section carries its original bytes, but some files resolve to a plain list
    # of structures (colossus_firebeam), so fall back to re-encoding the content
    raw = getattr(section, 'raw_bytes', None)
    if raw is None:
        content = getattr(section, 'content', section)
        raw = desc.instances_to_bytearray(content)
    if len(raw) % desc.size:
        raise ValueError(f'vertex buffer of {len(raw)} bytes is not a multiple of '
                         f'{desc.size}')
    return desc.instances(buffer=bytes(raw), count=len(raw) // desc.size), desc


def _region_batches(doc, division, region_index):
    return [batch for batch in doc[division.batches] if batch.region_index == region_index]


def create_meshes(context, doc, arm_obj, bone_names, materials, name_hint):
    """One mesh object per region, parented to the armature."""
    model = doc.model
    divisions = doc[model.divisions]
    if not len(divisions):
        return []

    all_vertices, vertex_desc = _read_vertices(doc)
    bone_lookup = doc[model.bone_lookup]
    created = []

    for division in divisions:
        regions = doc[division.regions]
        faces_section = doc[division.faces]

        for region_index, region in enumerate(regions):
            batches = _region_batches(doc, division, region_index)
            if not batches:
                continue

            name = name_hint if len(regions) == 1 else f'{name_hint}_{region_index}'
            obj = _build_region_object(context, doc, region, faces_section, all_vertices,
                                       vertex_desc, bone_lookup, batches, materials,
                                       name, arm_obj, bone_names, region_index)
            if obj is not None:
                created.append(obj)
    return created


def _store_loop_data(mesh, m3_vertices, vertex_desc):
    """Store tangents and the normal's handedness byte as corner attributes.

    M3 keeps a packed tangent (3 x uint8) plus a handedness byte in the normal,
    which is what its shader builds the bitangent from.  Blender has no custom
    tangent input, so these land in ``sc2_m3_tangent`` / ``sc2_m3_bitangent_sign``
    for inspection and Geometry Node use.
    """
    fields = vertex_desc.fields

    has_packed_tangent = 'tan' in fields
    has_float_tangent = 'tanf' in fields
    has_sign = 'sign' in fields
    if not (has_packed_tangent or has_float_tangent or has_sign):
        return

    tangent_attribute = None
    if has_packed_tangent or has_float_tangent:
        tangent_attribute = mesh.attributes.new(name='sc2_m3_tangent',
                                                type='FLOAT_VECTOR', domain='CORNER')

    sign_attribute = None
    if has_sign:
        sign_attribute = mesh.attributes.new(name='sc2_m3_bitangent_sign',
                                             type='FLOAT', domain='CORNER')

    for loop in mesh.loops:
        m3_vertex = m3_vertices[loop.vertex_index]
        if tangent_attribute is not None:
            if has_packed_tangent:
                tangent = m3_vertex.tan
                vector = (unpack_u8n(tangent.x), unpack_u8n(tangent.y),
                          unpack_u8n(tangent.z))
            else:
                tangent = m3_vertex.tanf
                vector = (tangent.x, tangent.y, tangent.z)
            tangent_attribute.data[loop.index].vector = vector

        if sign_attribute is not None:
            sign_attribute.data[loop.index].value = 1.0 if m3_vertex.sign >= 128 else -1.0


def _build_region_object(context, doc, region, faces_section, all_vertices, vertex_desc,
                         bone_lookup, batches, materials, name, arm_obj, bone_names,
                         region_index):
    first = region.first_vertex_index
    count = region.vertex_count
    m3_vertices = all_vertices[first:first + count]
    if not m3_vertices:
        return None

    face_start = region.first_face_index
    face_count = region.face_count
    indices = list(faces_section[face_start:face_start + face_count])
    legacy = region.desc.version <= 2
    if legacy:
        indices = [i - first for i in indices]

    uv_props = [prop for prop in UV_PROPS if prop in vertex_desc.fields]
    has_color = 'col' in vertex_desc.fields
    has_normal = 'normal' in vertex_desc.fields
    lookups_used = region.vertex_lookups_used

    lookup_start = region.first_bone_lookup_index
    lookup_count = region.bone_lookup_count
    local_bones = list(bone_lookup[lookup_start:lookup_start + lookup_count]) \
        if lookup_count else []

    positions = [(v.pos.x, v.pos.y, v.pos.z) for v in m3_vertices]
    faces = []
    for ii in range(0, len(indices) - 2, 3):
        tri = (indices[ii], indices[ii + 1], indices[ii + 2])
        if len(set(tri)) == 3 and all(0 <= i < count for i in tri):
            faces.append(tri)

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(positions, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    context.scene.collection.objects.link(obj)
    obj.parent = arm_obj

    modifier = obj.modifiers.new('Armature', 'ARMATURE')
    modifier.object = arm_obj

    for poly in mesh.polygons:
        poly.use_smooth = True

    # -- vertex groups: index equals the local lookup byte
    groups_used = [False] * len(local_bones)
    groups = []
    for local_index, global_index in enumerate(local_bones):
        bone_name = bone_names[global_index] if global_index < len(bone_names) else \
            f'Bone_{global_index}'
        groups.append(obj.vertex_groups.new(name=bone_name))

    for vertex_index, m3_vertex in enumerate(m3_vertices):
        for ii in range(lookups_used):
            weight = getattr(m3_vertex, 'weight' + str(ii), 0)
            if not weight:
                continue
            lookup = getattr(m3_vertex, 'lookup' + str(ii), 0)
            if lookup >= len(groups):
                continue
            groups_used[lookup] = True
            groups[lookup].add([vertex_index], weight / 255.0, 'REPLACE')

    for index in reversed(range(len(groups))):
        if not groups_used[index]:
            obj.vertex_groups.remove(groups[index])

    # -- UV layers
    uv_multiply = getattr(region, 'uv_multiply', 16.0)
    uv_offset = getattr(region, 'uv_offset', 0.0)
    uv_layers = []
    for prop in uv_props:
        uv_layers.append((prop, mesh.uv_layers.new(name=prop)))

    for poly in mesh.polygons:
        for loop_index in poly.loop_indices:
            vertex_index = mesh.loops[loop_index].vertex_index
            m3_vertex = m3_vertices[vertex_index]
            for prop, layer in uv_layers:
                layer.data[loop_index].uv = to_bl_uv(getattr(m3_vertex, prop),
                                                     uv_multiply, uv_offset)

    # -- vertex colours
    if has_color:
        attribute = mesh.color_attributes.new(name='Col', type='BYTE_COLOR',
                                              domain='CORNER')
        for poly in mesh.polygons:
            for loop_index in poly.loop_indices:
                m3_vertex = m3_vertices[mesh.loops[loop_index].vertex_index]
                attribute.data[loop_index].color = unpack_color(m3_vertex.col)

    # -- custom split normals
    if has_normal:
        loop_normals = []
        for loop in mesh.loops:
            m3_vertex = m3_vertices[loop.vertex_index]
            normal = m3_vertex.normal
            loop_normals.append((unpack_u8n(normal.x), unpack_u8n(normal.y),
                                 unpack_u8n(normal.z)))
        try:
            mesh.normals_split_custom_set(loop_normals)
        except (RuntimeError, ValueError):
            pass  # degenerate normals; keep the computed ones

    # -- tangents and bitangent handedness
    # Blender derives tangents from the UVs, so the M3 ones are kept as ordinary
    # attributes: inspectable in the spreadsheet and usable from Geometry Nodes.
    _store_loop_data(mesh, m3_vertices, vertex_desc)

    # -- materials
    material_indices = []
    for batch in batches:
        material = materials.get(batch.material_reference_index)
        if material is None:
            material = bpy.data.materials.new(f'Material_{batch.material_reference_index}')
        mesh.materials.append(material)
        material_indices.append(len(mesh.materials) - 1)

    for poly in mesh.polygons:
        poly.material_index = material_indices[0] if material_indices else 0

    obj['sc2_m3_region'] = region_index
    return obj


# ------------------------------------------------------------------ materials

def texture_roots():
    """Texture search directories: the managed list first, then the legacy field."""
    from . import texture_paths
    return texture_paths.managed_paths() + texture_paths.legacy_paths()


# --------------------------------------------------------------------- entry

class ImportResult:
    def __init__(self, armature, materials_stats, animations=(), attachments=(),
                 references=None):
        self.armature = armature
        self.materials = materials_stats
        self.animations = list(animations)
        self.attachments = list(attachments)
        self.references = references or {}

    @property
    def mesh_count(self):
        return len([child for child in self.armature.children
                    if child.type == 'MESH' and 'sc2_m3_region' in child])


def _import_stages(context, filepath, import_meshes=True, import_rig=True,
              import_animations=True, push_nla=True, import_effects=True,
              import_collision=True, import_events=True, offset=(0.0, 0.0, 0.0),
              scale=1.0, smooth_angle=0.0, frame_rate=30.0, min_key_gap=0,
              bone_display='OCTAHEDRAL', sequence_spacing=0):
    """Import an M3 file. Returns an :class:`ImportResult`."""
    from . import import_log, progress

    timer = import_log.Timer()
    progress.begin(f'导入 {os.path.basename(filepath)}')
    path = Path(filepath)
    progress.step(0.05, '读取文件')
    raw = path.read_bytes()
    doc = M3Document.load_bytes(raw)
    name_hint = path.stem
    timer.mark('读取文件')
    yield '读取文件'

    from . import animations as blender_animations_rate
    frame_rate = blender_animations_rate.set_frame_rate(frame_rate)
    progress.step(0.2, '创建骨骼')
    arm_obj, bone_names, bind_scales = create_armature(context, doc, name_hint)
    timer.mark('骨骼')
    yield '骨骼'

    progress.step(0.35, '构建材质')
    materials_stats = blender_materials.build_materials(
        doc, path.parent, texture_roots()) if import_meshes else None
    timer.mark('材质')
    yield '材质'

    if materials_stats and materials_stats.materials:
        _animate_uv_scrolls(doc, materials_stats.materials, arm_obj)

    if materials_stats is not None and materials_stats.missing_textures:
        # keep the list so the panel can offer a re-bind instead of a one-off warning
        from . import texture_fix
        records = blender_materials.core_materials.read_materials(doc)
        texture_fix.store_missing(arm_obj, materials_stats.missing_textures,
                                  records)

    progress.step(0.5, '生成网格')
    result_meshes = 0
    if import_meshes and import_rig:
        result_meshes = len(create_meshes(
            context, doc, arm_obj, bone_names,
            materials_stats.materials if materials_stats else {}, name_hint)
            or [])

    timer.mark('网格')
    yield '网格'
    progress.step(0.72, '导入动画')
    yield '动画'
    actions = []
    if import_rig and import_animations:
        from . import animations as blender_animations
        actions, default = blender_animations.import_animations(
            context, doc, arm_obj, bone_names, bind_scales,
            minimum_key_gap=min_key_gap)
        if actions:
            blender_animations.store_clip_index(arm_obj, actions)
            if push_nla:
                blender_animations.push_clips_to_nla(arm_obj, actions,
                                                     spacing=sequence_spacing)
            # keep the panel dropdown in sync with the action that was assigned
            if default is not None and hasattr(arm_obj, 'sc2_m3_clip'):
                clip_name = default[0].get('sc2_m3_clip')
                if clip_name:
                    arm_obj.sc2_m3_clip = clip_name

    progress.step(0.88, '附加点与特效')
    yield '附加点与特效'
    attachment_objects = []
    reference_objects = {}
    if import_rig:
        attachment_objects = blender_attachments.create_attachments(
            context, doc, arm_obj, bone_names)
        if import_collision:
            reference_objects = blender_references.create_reference_objects(
                context, doc, arm_obj, bone_names)
        if import_effects:
            blender_effects.create_effect_objects(context, doc, arm_obj,
                                                  bone_names)
        if import_events:
            blender_behaviors.build(context, arm_obj, doc)
        blender_attachments.group_bones(arm_obj, doc, bone_names)
        blender_attachments.style_bones(arm_obj, doc, bone_names,
                                        display=bone_display)

    if smooth_angle > 0.0 and import_meshes:
        _shade_smooth(context, arm_obj, smooth_angle)

    if any(offset) or abs(scale - 1.0) > 1e-6:
        arm_obj.location = (float(offset[0]), float(offset[1]), float(offset[2]))
        arm_obj.scale = (float(scale), float(scale), float(scale))

    try:
        from . import export_settings
        arm_obj['sc2_m3_unused_bones'] = len(export_settings.unused_bones(doc))
    except Exception:  # noqa: BLE001 - reporting only
        pass

    timer.mark('附加点/特效')
    archive.store(arm_obj, raw, filepath)
    from . import native_nodes
    native_nodes.remember(arm_obj)

    counts = {
        '骨架': f'{len(arm_obj.data.bones)} 根骨骼',
        '网格': f'{result_meshes} 个网格',
        '材质': f'{len(materials_stats.materials) if materials_stats else 0} 个',
        '动画': f'{len(actions)} 个片段',
        '附加点': f'{len(attachment_objects)} 个',
        '命中/附着体积': f'{len(reference_objects)} 个',
    }
    lines = [
        f'文件：{filepath}（{len(raw)} 字节）',
        f'模型名：{text_of(doc[doc.model.model_name]) if doc.model.model_name.entries else ""}',
        '',
    ]
    skipped = []
    if not import_effects:
        skipped.append('特效')
    if not import_collision:
        skipped.append('命中/附着体积')
    if not import_events:
        skipped.append('事件与行为')
    if not import_animations:
        skipped.append('动画')
    for label, value in counts.items():
        lines.append(f'{label}：{value}')
    if skipped:
        lines.append('已跳过：' + '、'.join(skipped))
    lines.append(f'帧率：{frame_rate:g} fps'
                 + (f'，丢弃间隔小于 {min_key_gap} ms 的关键帧' if min_key_gap else ''))
    lines.append(f'骨骼显示：{bone_display}')
    if materials_stats is not None:
        lines.append('')
        lines.append(f'贴图：已加载 {materials_stats.loaded_textures} 张，'
                     f'缺失 {len(materials_stats.missing_textures)} 张')
        for missing_path in materials_stats.missing_textures:
            lines.append(f'  缺失 {missing_path}')
    lines.append('')
    lines.append(timer.summary())
    import_log.write(arm_obj, name_hint, lines)

    progress.end(f'已导入 {os.path.basename(filepath)}')
    return ImportResult(arm_obj, materials_stats, actions, attachment_objects,
                        reference_objects)




def import_m3(context, filepath, **options):
    """Run the import to completion (used by scripts, tests and the UI fallback)."""
    stages = _import_stages(context, filepath, **options)
    while True:
        try:
            next(stages)
        except StopIteration as stop:
            return stop.value


def import_m3_steps(context, filepath, **options):
    """The staged importer, for an operator that wants to show progress/cancel."""
    return _import_stages(context, filepath, **options)


def _shade_smooth(context, armature, angle):
    """Shade the imported meshes smooth with the given angle threshold."""
    for obj in armature.children:
        if obj.type != 'MESH':
            continue
        try:
            for polygon in obj.data.polygons:
                polygon.use_smooth = True
        except (AttributeError, TypeError):
            continue
        try:
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.shade_smooth_by_angle(angle=angle)
        except (AttributeError, RuntimeError, TypeError):
            continue


def _animate_uv_scrolls(doc, materials, armature):
    """Keyframe texture scrolling for materials whose uv_offset track is animated."""
    scene = bpy.context.scene
    fps = scene.render.fps / max(1.0, scene.render.fps_base)
    try:
        clips = core_animations.read_clips(doc)
    except Exception:
        return
    if not clips:
        return

    records = blender_materials.core_materials.read_materials(doc)
    by_index = {record['index']: record for record in records}

    if hasattr(materials, 'values'):
        materials = list(materials.values())
    for material in materials:
        if not hasattr(material, 'get'):
            continue
        index = material.get(blender_materials.MATERIAL_INDEX_PROP)
        record = by_index.get(index)
        if record is None:
            continue
        layers = list(record['layers'].values())
        if not any(layer.get('uv_offset_ref') is not None for layer in layers):
            continue
        mapping = blender_materials.ensure_uv_chain(material)
        if mapping is None:
            continue
        # use the clip that actually carries the scroll track, so the keyframes
        # span its real duration instead of the (often much shorter) first clip
        source = None
        for layer in layers:
            reference = layer.get('uv_offset_ref')
            header = getattr(reference, 'header', None) if reference is not None else None
            anim_id = getattr(header, 'id', None) if header is not None else None
            if anim_id is None:
                continue
            for candidate in clips:
                if anim_id in candidate.tracks:
                    source = candidate
                    break
            if source is not None:
                break
        if source is None:
            continue
        length = max(2, int(round((source.end_ms - source.start_ms) / 1000.0 * fps)))
        frames = list(range(0, length + 1))
        blender_materials.animate_material_uv(material, layers, source, clips,
                                              frames, fps)

def snapshot_data():
    """Names of the datablocks that exist before an import."""
    return {
        'objects': {obj.name for obj in bpy.data.objects},
        'actions': {action.name for action in bpy.data.actions},
        'materials': {material.name for material in bpy.data.materials},
        'meshes': {mesh.name for mesh in bpy.data.meshes},
        'texts': {text.name for text in bpy.data.texts},
    }


def discard_created(snapshot):
    """Remove everything created after ``snapshot_data()`` (cancelled import)."""
    removed = 0
    for key, collection in (('texts', bpy.data.texts),
                            ('objects', bpy.data.objects),
                            ('actions', bpy.data.actions),
                            ('meshes', bpy.data.meshes),
                            ('materials', bpy.data.materials)):
        before = set(snapshot.get(key, set()))
        for item in list(collection):
            if item.name in before:
                continue
            try:
                collection.remove(item)
                removed += 1
            except (RuntimeError, ReferenceError):
                pass
    return removed

