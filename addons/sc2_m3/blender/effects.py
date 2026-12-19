# -*- coding: utf-8 -*-
"""Visible placeholders for M3 effects: particles, ribbons, projections, forces.

An M3 effect record is just parameters anchored to a bone - there is no geometry
to import.  Each record therefore becomes a small gizmo at its bone so the effect
can be found and positioned in the viewport:

* particle  - a cone along the bone showing the emission direction
* ribbon    - a thin strip along the bone
* projection- a thin box
* force     - a small sphere
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from ..core import effects as core_effects

EFFECT_CATEGORIES = ('particles', 'ribbons', 'projections', 'forces')

EFFECT_PROPS = {
    'particles': 'sc2_m3_particle',
    'ribbons': 'sc2_m3_ribbon',
    'projections': 'sc2_m3_projection',
    'forces': 'sc2_m3_force',
}

EFFECT_COLORS = {
    'particles': (0.95, 0.25, 0.75, 0.55),
    'ribbons': (0.25, 0.85, 0.95, 0.55),
    'projections': (0.35, 0.95, 0.45, 0.55),
    'forces': (1.0, 0.65, 0.15, 0.55),
}

MATERIAL_PREFIX = 'sc2_m3_effect_'


def _collection(context, armature, name):
    parent = bpy.data.collections.get(f'{armature.name}_refs')
    if parent is None:
        parent = bpy.data.collections.new(f'{armature.name}_refs')
        context.scene.collection.children.link(parent)

    child = bpy.data.collections.get(f'{armature.name}_{name}')
    if child is None:
        child = bpy.data.collections.new(f'{armature.name}_{name}')
        parent.children.link(child)
    return child


def _material(category):
    name = MATERIAL_PREFIX + category
    material = bpy.data.materials.get(name)
    if material is not None:
        return material

    colour = EFFECT_COLORS[category]
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    material.surface_render_method = 'BLENDED'
    bsdf = next((node for node in material.node_tree.nodes
                 if node.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
    if bsdf is not None:
        bsdf.inputs['Base Color'].default_value = colour
        bsdf.inputs['Emission Color'].default_value = colour
        bsdf.inputs['Emission Strength'].default_value = 1.2
        bsdf.inputs['Alpha'].default_value = colour[3]
        bsdf.inputs['Roughness'].default_value = 0.8
    material.diffuse_color = colour
    return material


def _attach(obj, armature, bone_name, aim=True):
    obj.parent = armature
    obj.matrix_parent_inverse = Matrix()
    bone = armature.data.bones.get(bone_name) if bone_name else None
    extra = Matrix.Rotation(math.radians(-90.0), 4, 'X') if aim else Matrix()
    if bone is None:
        obj.matrix_basis = extra
        return
    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    obj.matrix_basis = Matrix.Translation((0.0, -bone.length, 0.0)) @ extra


def _cone_mesh(name, length, radius):
    """Cone along +Z so the aim rotation points it down the bone."""
    builder = bmesh.new()
    bmesh.ops.create_cone(builder, cap_ends=True, segments=12, radius1=radius,
                          radius2=0.0, depth=max(0.001, length))
    mesh = bpy.data.meshes.new(name)
    builder.to_mesh(mesh)
    builder.free()
    return mesh


def _box_mesh(name, length, width):
    builder = bmesh.new()
    bmesh.ops.create_cube(builder, size=1.0)
    bmesh.ops.scale(builder, vec=Vector((width, width, length)), verts=builder.verts)
    mesh = bpy.data.meshes.new(name)
    builder.to_mesh(mesh)
    builder.free()
    return mesh


def _sphere_mesh(name, radius):
    builder = bmesh.new()
    bmesh.ops.create_uvsphere(builder, u_segments=12, v_segments=8,
                              radius=max(0.002, radius))
    mesh = bpy.data.meshes.new(name)
    builder.to_mesh(mesh)
    builder.free()
    return mesh


def _clamp(value, low, high):
    return max(low, min(high, value))


EFFECT_MATERIALS_PROP = 'sc2_m3_effect_materials'


def create_effect_objects(context, doc, armature, bone_names):
    """Create a gizmo per effect record. Returns ``{category: [objects]}``."""
    created = {category: [] for category in EFFECT_CATEGORIES}

    # remember which M3 materials the effects use, for the panel
    materials = core_effects.effect_material_info(doc)
    used = []
    for records in (core_effects.read_particles(doc), core_effects.read_ribbons(doc)):
        for record in records:
            material = materials.get(record['material'])
            if material and material['name'] and material['name'] not in used:
                used.append(material['name'])
    armature[EFFECT_MATERIALS_PROP] = '\n'.join(used)

    def bone_name(index):
        if 0 <= index < len(bone_names):
            return bone_names[index]
        return None

    for index,entry in enumerate(doc[doc.model.particle_copies]):
        obj=bpy.data.objects.new('ParticleCopy%02d'%index,None)
        _collection(context,armature,'particles').objects.link(obj)
        _attach(obj,armature,bone_name(entry.bone));obj['sc2_m3_particle_copy']=index;obj['sc2_m3_effect']=True
        created['particles'].append(obj)
    particles = core_effects.read_particles(doc)
    if particles:
        collection = _collection(context, armature, 'particles')
        material = _material('particles')
        for record in particles:
            extent = max(abs(value) for value in record['size']) or 0.1
            length = _clamp(extent * 0.3, 0.06, 0.6)
            mesh = _cone_mesh(record['name'], length, length * 0.35)
            mesh.materials.append(material)
            obj = bpy.data.objects.new(record['name'], mesh)
            _link(obj, collection, armature, bone_name(record['bone']))
            obj['sc2_m3_particle'] = record['index']
            obj['sc2_m3_effect'] = True
            created['particles'].append(obj)

    ribbons = core_effects.read_ribbons(doc)
    if ribbons:
        collection = _collection(context, armature, 'ribbons')
        material = _material('ribbons')
        for record in ribbons:
            travel = abs(record['speed']) * abs(record['lifespan'])
            length = _clamp(travel * 0.05, 0.08, 0.6)
            width = _clamp(abs(record['scale'][1]) or 0.05, 0.01, 0.2)
            mesh = _box_mesh(record['name'], length, width)
            mesh.materials.append(material)
            obj = bpy.data.objects.new(record['name'], mesh)
            _link(obj, collection, armature, bone_name(record['bone']))
            obj['sc2_m3_ribbon'] = record['index']
            obj['sc2_m3_effect'] = True
            created['ribbons'].append(obj)

    projections = core_effects.read_projections(doc)
    if projections:
        collection = _collection(context, armature, 'projections')
        material = _material('projections')
        for record in projections:
            length = _clamp(abs(record['length']) * 0.2 or 0.2, 0.05, 0.6)
            mesh = _box_mesh(record['name'], length, length * 0.6)
            mesh.materials.append(material)
            obj = bpy.data.objects.new(record['name'], mesh)
            _link(obj, collection, armature, bone_name(record['bone']))
            obj['sc2_m3_projection'] = record['index']
            obj['sc2_m3_effect'] = True
            created['projections'].append(obj)

    forces = core_effects.read_forces(doc)
    if forces:
        collection = _collection(context, armature, 'forces')
        material = _material('forces')
        for record in forces:
            mesh = _sphere_mesh(record['name'], 0.06)
            mesh.materials.append(material)
            obj = bpy.data.objects.new(record['name'], mesh)
            _link(obj, collection, armature, bone_name(record['bone']))
            obj['sc2_m3_force'] = record['index']
            obj['sc2_m3_effect'] = True
            created['forces'].append(obj)

    return created


def _link(obj, collection, armature, bone_name):
    collection.objects.link(obj)
    _attach(obj, armature, bone_name)
    obj.show_name = True
    obj.hide_render = True


def objects_of(armature, category):
    key = EFFECT_PROPS[category]
    return [obj for obj in bpy.data.objects if obj.parent == armature and key in obj]


def all_objects(armature):
    objects = []
    for category in EFFECT_CATEGORIES:
        objects.extend(objects_of(armature, category))
    return objects


def set_visible(armature, visible):
    for obj in all_objects(armature):
        obj.hide_viewport = not visible
        obj.hide_render = not visible
        try:
            obj.hide_set(not visible)
        except RuntimeError:
            pass
