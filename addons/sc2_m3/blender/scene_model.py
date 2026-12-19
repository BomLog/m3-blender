# -*- coding: utf-8 -*-
"""Turn an ordinary Blender model into an M3: build the base file, then export it.

Nothing here needs an imported ``.m3``: the bones, one region per mesh, the materials
and the attachment points are described from the scene, turned into a document by
``core.model_builder`` and stored as the model's archive, after which the normal
exporter fills in vertices, indices and animation.
"""

import os

import bmesh
import bpy

from ..core import model_builder
from .convert import rot_fix_matrix
from . import archive
from . import materials as blender_materials

REGION_PROP = 'sc2_m3_region'


def region_meshes(armature):
    """Meshes that already carry a region index."""
    return [obj for obj in candidate_meshes(armature) if REGION_PROP in obj]


def mesh_armature(obj):
    parent = obj.parent
    while parent is not None:
        if parent.type == 'ARMATURE':
            return parent
        parent = parent.parent
    return next((mod.object for mod in obj.modifiers
                 if mod.type == 'ARMATURE' and mod.object is not None), None)


def candidate_meshes(armature, selected=()):
    """Meshes that belong to this armature: children, skinned to it, or selected."""
    meshes = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        if obj.get('sc2_m3_baked_particles'):
            continue
        if obj.get('sc2_m3_spline_geometry') or obj.get('sc2_m3_collision_edit') or obj.get('sc2_m3_projected_preview'):
            continue
        if obj.get('sc2_m3_behavior') or obj.get('sc2_m3_node'):
            continue
        if obj.get('sc2_m3_physics_preview') or obj.get('sc2_m3_behavior_preview'):continue
        if obj.get('sc2_m3_volume_kind') or 'sc2_m3_hittest' in obj or 'sc2_m3_volume' in obj:
            continue
        owner = mesh_armature(obj)
        if owner == armature or (owner is None and obj in selected):
            meshes.append(obj)
    return meshes


def _bone_matrices(armature):
    return [(bone.name,
             bone.parent.name if bone.parent is not None else None,
             bone.matrix_local.copy())
            for bone in armature.data.bones]


def _texture_name(material):
    """The diffuse bitmap name to store for a Blender material."""
    if material is None or material.node_tree is None:
        return ''
    for node in material.node_tree.nodes:
        if node.bl_idname != 'ShaderNodeTexImage' or node.image is None:
            continue
        label = (node.label or '').strip().lower()
        if (label.endswith('[diff]') or label in ('diff', 'diffuse')
                or _feeds_base_color(node)):
            path = node.image.filepath or node.image.name
            name = os.path.basename(path.replace('\\\\', '/').replace('/', os.sep))
            return f'Assets/Textures/{name}' if name else ''
    return ''


def _feeds_base_color(node):
    for output in node.outputs:
        for link in output.links:
            if link.to_socket.name == 'Base Color':
                return True
    return False


def _materials_of(meshes):
    unique = []
    seen = set()
    for mesh in meshes:
        for slot in mesh.material_slots:
            material = slot.material
            if material is None or material.name in seen:
                continue
            seen.add(material.name)
            unique.append(material)
    return unique


def _clips_of(armature, context=None):
    """Every action that animates this armature becomes a clip.

    Imported models already carry sc2_m3_clip; ordinary Blender actions are tagged here
    so the animation exporter can match them by name.
    """
    from . import animations as blender_animations

    scene = (context or bpy.context).scene
    rate = scene.render.fps / scene.render.fps_base
    armature[blender_animations.RATE_PROP] = rate
    clips = []
    mapping = {}
    for action, slot in blender_animations.model_actions(armature):
        curves = _curves_of(action, slot)
        declared = (blender_animations.CLIP_PROP in action and
                    blender_animations.CLIP_START_PROP in action and
                    blender_animations.CLIP_END_PROP in action)
        if not any(curve.data_path.startswith(('pose.bones[','["sc2_m3_anim_'))
                   for curve in curves) and not declared:
            continue
        frames = [point.co[0] for curve in curves for point in curve.keyframe_points]
        if not frames and not declared:
            continue
        start, end = (action.frame_range if action.use_frame_range else
                      (min(frames), max(frames)) if frames else (0, 0))
        start_ms = int(action.get(blender_animations.CLIP_START_PROP,
                                 round(float(start) / rate * 1000.0)))
        end_ms = int(action.get(blender_animations.CLIP_END_PROP,
                               round(float(end) / rate * 1000.0)))
        if end_ms <= start_ms:
            end_ms = start_ms + 1000
        # the same properties an imported clip carries, so the clip panel and the
        # Anim Props write-back agree with the SEQS record written here
        from .clip_edit import EXPLICIT_NAME_PROP
        clip_name = action.get(EXPLICIT_NAME_PROP, action.name)
        if clip_name in mapping:
            raise ValueError(f'动画片段名称重复：{clip_name}')
        action[blender_animations.CLIP_PROP] = clip_name
        action[blender_animations.CLIP_START_PROP] = start_ms
        action[blender_animations.CLIP_END_PROP] = end_ms
        action[blender_animations.RATE_PROP] = rate
        action[blender_animations.BLEND_PROP] = int(
            action.get(blender_animations.BLEND_PROP, 100) or 100)
        clips.append({'name': clip_name, 'start_ms': start_ms,
                      'end_ms': end_ms})
        mapping[clip_name] = action.name
    from . import export_settings
    if not clips and export_settings.default_stand(scene):
        start_ms = int(round(float(scene.frame_start) / rate * 1000.0))
        end_ms = int(round(float(scene.frame_end) / rate * 1000.0))
        if end_ms <= start_ms:
            end_ms = start_ms + 1000
        clips.append({'name': 'Stand', 'start_ms': start_ms, 'end_ms': end_ms})
    armature[blender_animations.ACTIONS_PROP] = mapping
    blender_animations.store_action_ids(armature,[bpy.data.actions[name] for name in mapping.values()])
    armature[blender_animations.CLIPS_PROP] = '\n'.join(mapping)
    return clips


def _curves_of(action, slot=None):
    """Every f-curve of an action, layered (Blender 5) or legacy."""
    curves = list(getattr(action, 'fcurves', ()) or ())
    if curves:
        return curves
    found = []
    for layer in getattr(action, 'layers', ()):
        for strip in getattr(layer, 'strips', ()):
            bags = getattr(strip, 'channelbags', ())
            for bag in bags:
                if slot is not None and bag.slot_handle != slot.handle:
                    continue
                found.extend(getattr(bag, 'fcurves', ()))
    return found


def spec_from_scene(armature, meshes, export_animation=True):
    """Describe the model the way ``core.model_builder`` wants it."""
    bones = []
    names = [name for name, _parent, _matrix in _bone_matrices(armature)]
    for name, parent, matrix in _bone_matrices(armature):
        # IREF uses row vectors; decoding transposes it before rest reconstruction.
        iref = (rot_fix_matrix @ matrix.inverted()).transposed()
        parent_matrix = armature.data.bones[parent].matrix_local if parent else None
        basis = armature.pose.bones[name].matrix_basis
        local = (matrix @ basis @ rot_fix_matrix.transposed() if parent_matrix is None else
                 rot_fix_matrix @ parent_matrix.inverted() @ matrix @ basis @ rot_fix_matrix.transposed())
        location, rotation, scale = local.decompose()
        bones.append({
            'name': name,
            'parent': names.index(parent) if parent in names else -1,
            'location': tuple(location),
            'rotation': tuple(rotation),
            'scale': tuple(scale),
            'matrix': [[iref[row][column] for column in range(4)]
                       for row in range(4)],
        })

    materials = _materials_of(meshes)
    material_index = {material.name: index
                      for index, material in enumerate(materials)}
    from . import material_authoring
    material_specs = [material_authoring.collect(material) for material in materials]

    regions = []
    for mesh in meshes:
        slot = mesh.material_slots[0].material if mesh.material_slots else None
        regions.append({
            'material': material_index.get(slot.name, 0) if slot else 0,
            'uv_multiply': 16.0,
            'uv_offset': 0.0,
        })

    clips = _clips_of(armature, context=None) if export_animation else []
    attachments = []
    for obj in bpy.data.objects:
        if obj.parent != armature:
            continue
        if 'sc2_m3_attachment' not in obj.keys():
            continue
        bone_name = obj.parent_bone or obj.get('sc2_m3_bone', '')
        if bone_name in names:
            attachments.append({'name': obj.name, 'bone': names.index(bone_name)})

    return {
        'name': armature.name,
        'bones': bones,
        'materials': material_specs,
        'regions': regions,
        'attachments': attachments,
        'clips': clips,
    }


def document_from_scene(armature, selected=(), export_animation=True):
    """Rebuild authored structure so later edits are not limited by the first file."""
    meshes = [obj for obj in candidate_meshes(armature, selected)
              if not obj.get('sc2_m3_split_source') and
              (REGION_PROP in obj or not obj.hide_viewport)]
    if not meshes:
        raise ValueError('没有找到属于这个骨架的网格')
    if not armature.data.bones:
        raise ValueError('骨架里没有骨骼')
    meshes = split_by_material(meshes, armature)

    # the exporter finds regions through this property and the armature's children
    for index, mesh in enumerate(meshes):
        mesh[REGION_PROP] = index
        if mesh.parent != armature:
            matrix = mesh.matrix_world.copy()
            mesh.parent = armature
            mesh.matrix_parent_inverse = armature.matrix_world.inverted()
            mesh.matrix_world = matrix

    spec = spec_from_scene(armature, meshes, export_animation=export_animation)
    doc = model_builder.build(spec['name'], spec['bones'], spec['materials'],
                              spec['regions'], spec['attachments'],
                              spec.get('clips') or ())
    from ..core import vertexfmt
    count = max((len(obj.data.uv_layers) for obj in meshes), default=1)
    if count > 4:
        raise ValueError('普通模型最多支持四套 UV，请先移除多余 UV 层')
    for bit in vertexfmt.UV_BITS[:count]: doc.model.vertex_flags |= bit
    if any(obj.data.color_attributes for obj in meshes) or any(
            (mat.get('sc2_m3_standard') or {}).get('export_vertex_rgba') or (blender_materials.read_flags(mat) & 0x3)
            for mat in _materials_of(meshes)):
        doc.model.vertex_flags |= vertexfmt.FLAG_COLOR
    if count:
        doc.model.vertex_flags |= vertexfmt.FLAG_TANGENT

    # keep the M3 bone order in the same property the importer writes
    order = [entry['name'] for entry in spec['bones']]
    # same format the importer writes: a plain list, which bone_order() reads back
    armature['sc2_m3_bone_order'] = list(order)
    armature['sc2_m3_from_scene'] = True

    # remember which Blender material is which M3 material
    for index, material in enumerate(_materials_of(meshes)):
        material[blender_materials.MATERIAL_INDEX_PROP] = index

    return doc, (len(meshes), len(spec['bones']), len(spec['materials']))


def prepare_archive(armature, path, selected=(), export_animation=True):
    """Store the initial structure; scene-authored models rebuild it on export."""
    doc, counts = document_from_scene(armature, selected, export_animation)
    armature['sc2_m3_export_animation'] = export_animation
    archive.store(armature, doc.to_bytes(), path)
    return counts

def ensure_armature(context, meshes, name=None, move_to_zero=None):
    """Create a one bone armature for meshes that have none, and skin them to it.

    This is what makes an imported OBJ usable: the M3 format is a skinned format, so
    even a static prop needs a bone to hang its geometry on.
    """
    import bpy
    from mathutils import Vector
    from . import export_settings

    if move_to_zero is None:
        move_to_zero = export_settings.move_to_zero(context.scene)

    armature_data = bpy.data.armatures.new(f'{(name or "Model")}_armature')
    armature = bpy.data.objects.new(name or 'Model', armature_data)
    context.scene.collection.objects.link(armature)
    if move_to_zero and meshes:
        anchor = meshes[0].matrix_world.translation.copy()
        armature.location = anchor

    context.view_layer.objects.active = armature
    with context.temp_override(object=armature,active_object=armature,
                               selected_objects=[armature],selected_editable_objects=[armature]):
        bpy.ops.object.mode_set(mode='EDIT')
        bone = armature_data.edit_bones.new('Main')
        bone.head = (0.0, 0.0, 0.0)
        bone.tail = (0.0, 0.0, 1.0)
        bpy.ops.object.mode_set(mode='OBJECT')

    for mesh in meshes:
        matrix = mesh.matrix_world.copy()
        mesh.parent = armature
        mesh.matrix_parent_inverse = armature.matrix_world.inverted()
        mesh.matrix_world = matrix
        if 'Main' not in mesh.vertex_groups:
            group = mesh.vertex_groups.new(name='Main')
            group.add([vertex.index for vertex in mesh.data.vertices], 1.0,
                      'REPLACE')
        if not any(modifier.type == 'ARMATURE' for modifier in mesh.modifiers):
            modifier = mesh.modifiers.new('Armature', 'ARMATURE')
            modifier.object = armature
    return armature


def visible_meshes(context):
    """Only explicitly selected meshes can start a new unrigged conversion."""
    selected = [obj for obj in context.selected_objects if obj.type == 'MESH']
    if selected:
        return selected
    return []

def split_by_material(meshes, armature):
    """One object per material: an M3 region carries a single material.

    A mesh that uses several materials is split into copies, each keeping only the
    faces of one slot; the original is hidden so the scene does not show the model
    twice.  Meshes with a single material are returned untouched.
    """
    result = []
    for mesh_obj in meshes:
        used = sorted({polygon.material_index for polygon in mesh_obj.data.polygons})
        if len(used) <= 1 or not mesh_obj.material_slots:
            result.append(mesh_obj)
            continue
        for slot_index in used:
            if slot_index >= len(mesh_obj.material_slots):
                continue
            material = mesh_obj.material_slots[slot_index].material
            part = mesh_obj.copy()
            part.data = mesh_obj.data.copy()
            part.name = f'{mesh_obj.name}_{material.name if material else slot_index}'
            part.data.name = part.name
            for collection in mesh_obj.users_collection:
                collection.objects.link(part)

            mesh = part.data
            bm = bmesh.new()
            bm.from_mesh(mesh)
            unwanted = [face for face in bm.faces if face.material_index != slot_index]
            if unwanted:
                bmesh.ops.delete(bm, geom=unwanted, context='FACES')
            bm.to_mesh(mesh)
            bm.free()

            mesh.materials.clear()
            if material is not None:
                mesh.materials.append(material)
            for polygon in mesh.polygons:
                polygon.material_index = 0

            part.parent = armature
            part.matrix_parent_inverse = armature.matrix_world.inverted()
            part.matrix_world = mesh_obj.matrix_world.copy()
            result.append(part)

        mesh_obj.hide_set(True)
        mesh_obj.hide_viewport = True
        mesh_obj['sc2_m3_split_source'] = True
    return result
