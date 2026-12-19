# -*- coding: utf-8 -*-
"""Build Blender objects for hit test volumes, attachment volumes, lights and cameras.

Volume placement follows the same rule the animation baking uses: the rest bone
matrix is ``Bind @ rot_fix``, so a piece of content at M3 local matrix ``M`` lands
at ``P @ rot_fix⁻¹ @ M``.  Blender parents bone children at the bone *tail*,
hence the extra ``-length`` offset along the bone's Y axis.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from ..core import references as core_references
from .convert import rot_fix_matrix_transpose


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


def _matrix_from_floats(values):
    if not values:
        return Matrix.Identity(4)
    return Matrix((
        (values[0], values[4], values[8], values[12]),
        (values[1], values[5], values[9], values[13]),
        (values[2], values[6], values[10], values[14]),
        (values[3], values[7], values[11], values[15]),
    ))


def _attach(obj, armature, bone_name, extra):
    obj.parent = armature
    obj.matrix_parent_inverse = Matrix()
    bone = armature.data.bones.get(bone_name) if bone_name else None
    if bone is None:
        obj.matrix_basis = extra
        return

    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    obj.matrix_basis = Matrix.Translation((0.0, -bone.length, 0.0)) @ extra


def _bone_name(bone_names, index):
    if 0 <= index < len(bone_names):
        return bone_names[index]
    return None


# ------------------------------------------------------------------ geometry

def _primitive_bmesh(shape, sizes):
    """A bmesh for a primitive volume; sizes are half-extents / radius / height."""
    mesh = bmesh.new()
    size0, size1, size2 = (max(0.001, abs(value)) for value in sizes)

    if shape == 'SPHERE':
        bmesh.ops.create_uvsphere(mesh, u_segments=16, v_segments=10, radius=size0)
    elif shape == 'CUBE':
        bmesh.ops.create_cube(mesh, size=1.0)
        bmesh.ops.scale(mesh, vec=Vector((size0, size1, size2)), verts=mesh.verts)
    elif shape == 'CYLINDER':
        bmesh.ops.create_cone(mesh, cap_ends=True, segments=16, radius1=size0,
                              radius2=size0, depth=max(0.001, size1))
    elif shape == 'CAPSULE':
        bmesh.ops.create_uvsphere(mesh, u_segments=16, v_segments=12, radius=size0)
        # stretch the sphere into a capsule: offset the upper/lower vertices
        half = max(0.0, size1) * 0.5
        for vertex in mesh.verts:
            if vertex.co.z > 1e-5:
                vertex.co.z += half
            elif vertex.co.z < -1e-5:
                vertex.co.z -= half
    else:  # MESH without data, or unknown: a small cube as a marker
        bmesh.ops.create_cube(mesh, size=size0 * 2.0)

    return mesh


def _volume_mesh(name, record):
    vertices = record['vertices']
    faces = record['faces']

    mesh = bpy.data.meshes.new(name)
    if vertices and faces:
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
    else:
        builder = _primitive_bmesh(record['shape'], record['sizes'])
        builder.to_mesh(mesh)
        builder.free()
        mesh.update()
    return mesh


def _create_volume(context, armature, bone_names, record, collection, color, prefix):
    try:
        mesh = _volume_mesh(record["name"], record)
    except (RuntimeError, ValueError):
        return None

    obj = bpy.data.objects.new(record["name"], mesh)
    obj.display_type = 'WIRE'
    obj.show_name = True
    obj.color = color
    obj.hide_render = True
    collection.objects.link(obj)

    bone_name = _bone_name(bone_names, record['bone'])
    matrix = _matrix_from_floats(record['matrix'])
    if record['bone'] < 0:
        _attach(obj, armature, None, rot_fix_matrix_transpose @ matrix)
    else:
        _attach(obj, armature, bone_name, rot_fix_matrix_transpose @ matrix)
    return obj


# -------------------------------------------------------------------- lights

def _create_light(context, armature, bone_names, record, collection):
    shape = record['shape']
    light_type = {'DIRECTIONAL': 'SUN', 'POINT': 'POINT', 'SPOT': 'SPOT'}.get(shape, 'POINT')
    data = bpy.data.lights.new(record['name'], light_type)

    colour = record['color']
    data.color = (max(0.0, min(1.0, colour[0])),
                  max(0.0, min(1.0, colour[1])),
                  max(0.0, min(1.0, colour[2])))
    # M3 often stores 0 here and drives the intensity from animation; a
    # debug light with no energy would be invisible, so fall back to a visible one
    data.energy = record['intensity'] * 40.0 if record['intensity'] > 0.0 else 25.0

    if light_type != 'SUN':
        distance = record['attenuation_far'] or 10.0
        data.use_custom_distance = True
        data.cutoff_distance = float(distance)
    if light_type == 'SPOT':
        hotspot = record['hotspot'] or math.radians(30.0)
        falloff = record['falloff'] or math.radians(45.0)
        data.spot_size = max(0.01, min(math.pi, float(falloff) if falloff > hotspot
                                       else hotspot))
        data.spot_blend = 0.3

    obj = bpy.data.objects.new(record['name'], data)
    obj.show_in_front = True
    collection.objects.link(obj)

    # Blender lights point down -Z; the M3 light points along the bone
    aim = Matrix.Rotation(math.radians(-90.0), 4, 'X')
    _attach(obj, armature, _bone_name(bone_names, record['bone']), aim)
    return obj


# ------------------------------------------------------------------- cameras

def _create_camera(context, armature, bone_names, record, collection):
    data = bpy.data.cameras.new(record['name'])
    if record['field_of_view']:
        data.angle = max(0.01, min(math.pi - 0.01, float(record['field_of_view'])))
    data.clip_start = max(0.001, float(record['near_clip'] or 0.1))
    data.clip_end = max(data.clip_start + 0.1, float(record['far_clip'] or 100.0))

    obj = bpy.data.objects.new(record['name'], data)
    obj.show_in_front = True
    collection.objects.link(obj)

    aim = Matrix.Rotation(math.radians(-90.0), 4, 'X')
    _attach(obj, armature, _bone_name(bone_names, record['bone']), aim)
    return obj


# --------------------------------------------------------------------- entry

CATEGORY_COLLECTIONS = {
    'hittests': 'hit_tests',
    'volumes': 'attachment_volumes',
    'lights': 'lights',
    'cameras': 'cameras',
}


def create_reference_objects(context, doc, armature, bone_names):
    """Create hit test volumes, attachment volumes, lights and cameras."""
    created = {'hittests': [], 'volumes': [], 'lights': [], 'cameras': []}

    hit_tests = core_references.read_hittests(doc)
    if hit_tests:
        collection = _collection(context, armature, 'hit_tests')
        for index, record in enumerate(hit_tests):
            tight = index == 0 and record['name'] == 'HitTestTight'
            colour = (0.9, 0.2, 0.2, 1.0) if tight else (0.95, 0.6, 0.1, 1.0)
            obj = _create_volume(context, armature, bone_names, record, collection,
                                 colour, 'HitTest')
            if obj is not None:
                obj['sc2_m3_hittest'] = index
                obj['sc2_m3_volume_kind'] = 'tight' if tight else 'fuzzy'
                obj['sc2_m3_volume_size'] = record['sizes']
                obj['sc2_m3_volume_shape'] = core_references.VOLUME_SHAPES.index(record['shape'])
                obj['sc2_m3_volume_new'] = False
                obj['sc2_m3_volume_source'] = -1 if tight else index - int(bool(hit_tests and hit_tests[0]['name'] == 'HitTestTight'))
                armature['sc2_m3_edit_volumes'] = True
                created['hittests'].append(obj)

    volumes = core_references.read_attachment_volumes(doc)
    if volumes:
        collection = _collection(context, armature, 'attachment_volumes')
        for index, record in enumerate(volumes):
            obj = _create_volume(context, armature, bone_names, record, collection,
                                 (0.2, 0.8, 0.9, 1.0), 'Volume')
            if obj is not None:
                obj['sc2_m3_volume'] = index
                obj['sc2_m3_volume_kind'] = 'target'
                obj['sc2_m3_volume_size'] = record['sizes']
                obj['sc2_m3_volume_shape'] = core_references.VOLUME_SHAPES.index(record['shape'])
                obj['sc2_m3_volume_new'] = False
                obj['sc2_m3_volume_source'] = index
                armature['sc2_m3_edit_volumes'] = True
                created['volumes'].append(obj)

    lights = core_references.read_lights(doc)
    if lights:
        collection = _collection(context, armature, 'lights')
        for index, record in enumerate(lights):
            obj = _create_light(context, armature, bone_names, record, collection)
            if obj is not None:
                obj['sc2_m3_light'] = index
                created['lights'].append(obj)

    cameras = core_references.read_cameras(doc)
    if cameras:
        collection = _collection(context, armature, 'cameras')
        for index, record in enumerate(cameras):
            obj = _create_camera(context, armature, bone_names, record, collection)
            if obj is not None:
                obj['sc2_m3_camera'] = index
                created['cameras'].append(obj)

    return created


def objects_of(armature, category):
    key = {'hittests': 'sc2_m3_hittest', 'volumes': 'sc2_m3_volume',
           'lights': 'sc2_m3_light', 'cameras': 'sc2_m3_camera'}[category]
    return [obj for obj in bpy.data.objects if obj.parent == armature and key in obj]


def set_visible(armature, category, visible):
    for obj in objects_of(armature, category):
        obj.hide_viewport = not visible
        obj.hide_render = not visible
        try:
            obj.hide_set(not visible)
        except RuntimeError:
            pass
