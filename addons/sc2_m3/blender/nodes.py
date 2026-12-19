# -*- coding: utf-8 -*-
"""Create new M3 nodes: lights, cameras, forces, projections, particles, ribbons.

Each node is a real Blender object tagged with ``sc2_m3_node``; the exporter appends
a default record for it to the matching section.  The defaults are deliberately
neutral: a new force has no strength, a new particle emits nothing until its values
are edited.
"""

import bpy
import math

NODE_PROP = 'sc2_m3_node'
BONE_PROP = 'sc2_m3_node_bone'
VALUE_PROP = 'sc2_m3_node_values'

ADDED_PROPS = {
    'particle_copy':'sc2_m3_particle_copies_added',
    'light': 'sc2_m3_lights_added',
    'camera': 'sc2_m3_cameras_added',
    'force': 'sc2_m3_forces_added',
    'projection': 'sc2_m3_projections_added',
    'particle': 'sc2_m3_particles_added',
    'ribbon': 'sc2_m3_ribbons_added',
    'physics': 'sc2_m3_physics_added',
    'joint': 'sc2_m3_joints_added',
    'spline_ribbon': 'sc2_m3_spline_ribbons_added',
    'warp':'sc2_m3_warps_added','billboard':'sc2_m3_billboards_added',
    'ik':'sc2_m3_ik_added','shadow_box':'sc2_m3_shadow_boxes_added',
}

SECTION_FIELD = {
    'particle_copy':'particle_copies',
    'light': 'lights',
    'camera': 'cameras',
    'force': 'forces',
    'projection': 'projections',
    'particle': 'particle_systems',
    'ribbon': 'ribbons',
    'physics': 'physics_rigidbodies',
    'joint': 'physics_joints',
    'spline_ribbon': 'ribbons',
    'warp':'warps','billboard':'billboards','ik':'ik_joints','shadow_box':'shadow_boxes',
}

#: version to use when the model has no section of that kind yet
SECTION_VERSION = {
    'particle_copy':0,
    'light': 7,
    'camera': 3,
    'force': 1,
    'projection': 4,
    'particle': 24,
    'ribbon': 9,
    'physics': 4,
    'joint': 0,
    'spline_ribbon': 9,
    'warp':1,'billboard':0,'ik':0,'shadow_box':0,
}

DISPLAY = {
    'force': ('SPHERE', 0.4),
    'projection': ('CUBE', 0.4),
    'particle': ('PLAIN_AXES', 0.3),
    'ribbon': ('CONE', 0.3),
    'physics': ('CUBE', 0.25),
    'joint': ('SPHERE', 0.15),
    'spline_ribbon': ('CONE', 0.3),
}

#: PHSH.shape values, the five shapes the Art Tools can create
SHAPE_NAMES = {0: 'BOX', 1: 'SPHERE', 2: 'CAPSULE', 3: 'CYLINDER', 4: 'CONVEX'}
JOINT_NAMES = {0: 'SPHERICAL', 1: 'REVOLUTE', 2: 'CONE', 3: 'WELD'}


def _collection(context, armature, kind):
    name = f'{armature.name}_{kind}s'
    existing = bpy.data.collections.get(name)
    if existing is not None:
        return existing
    collection = bpy.data.collections.new(name)
    context.scene.collection.children.link(collection)
    return collection


def _place(obj, armature, bone_name):
    bone = armature.data.bones.get(bone_name) if bone_name else None
    obj.parent = armature
    if bone is None:
        return
    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    obj.location = (0.0, -bone.length, 0.0)


#: LITE.shape values
SHAPES = {'OMNI': 1, 'SPOT': 2, 'DIRECTIONAL': 0}
BLENDER_LIGHT_TYPES = {0: 'SUN', 1: 'POINT', 2: 'SPOT'}


def add_light(context, armature, bone_name='', shape='OMNI',
              color=(1.0, 0.9, 0.7), intensity=2.0, name='LightNew'):
    """Create a light node that exports as a LITE record."""
    return add(context, armature, 'light', bone_name, name, {
        'shape': SHAPES.get(shape, 1) if isinstance(shape, str) else int(shape),
        'color': color,
        'intensity': intensity})


def add_camera(context, armature, bone_name='', fov=45.0, near=0.1, far=1000.0,
               name='CameraNew'):
    """Create a camera node that exports as a CAM_ record."""
    return add(context, armature, 'camera', bone_name, name,
               {'fov': fov, 'near': near, 'far': far})


def add_target_camera(context, armature, bone_name='', fov=45.0, near=0.1, far=1000.0,
                      name='CameraTargetNew'):
    """Create a camera node paired with a dedicated target empty and Track To constraint."""
    from . import camera_target
    camera = add_camera(context, armature, bone_name, fov=fov, near=near, far=far, name=name)
    target = bpy.data.objects.new(f'{camera.name}_Target', None)
    target.empty_display_type = 'PLAIN_AXES'
    target.empty_display_size = 0.25
    target.show_name = True
    _collection(context, armature, 'camera').objects.link(target)
    target.parent = armature
    target.location = (0.0, 2.0, 0.0)
    camera_target.bind(camera, target)
    return camera, target


def nodes(armature, kind):
    return [obj for obj in bpy.data.objects
            if obj.get(NODE_PROP) == kind
            and obj.parent == armature]


def _shadow_box_mesh(label, length, width, height):
    x = max(0.05, float(width)) * 0.5
    y = max(0.05, float(length)) * 0.5
    z = max(0.05, float(height)) * 0.5
    vertices = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z),
                (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
             (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    mesh = bpy.data.meshes.new(label)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    return mesh


def add(context, armature, kind, bone_name='', name=None, values=None):
    """Create the placeholder object for one M3 node."""
    index = len(nodes(armature, kind)) + 1
    if name and bpy.data.objects.get(name) is None:
        label = name
    else:
        label = f'{name or kind.title()}{index:02d}'

    from .node_parameters import defaults
    settings = defaults(kind)
    settings.update(values or {})

    if kind == 'light':
        ltype = BLENDER_LIGHT_TYPES.get(int(settings.get('shape', 1)), 'POINT')
        data = bpy.data.lights.new(label, ltype)
        data.energy = max(0.0, float(settings.get('intensity', 2.0))) * 10.0
        col = settings.get('color', (1.0, 0.9, 0.7))
        if hasattr(col, '__len__') and len(col) >= 3:
            data.color = tuple(float(c) for c in col[:3])
        obj = bpy.data.objects.new(label, data)
    elif kind == 'camera':
        data = bpy.data.cameras.new(label)
        obj = bpy.data.objects.new(label, data)
    elif kind == 'shadow_box':
        mesh = _shadow_box_mesh(
            label,
            settings.get('length', 10.0),
            settings.get('width', 10.0),
            settings.get('height', 10.0),
        )
        obj = bpy.data.objects.new(label, mesh)
        obj.display_type = 'WIRE'
        obj.hide_render = True
        obj.show_name = True
    else:
        obj = bpy.data.objects.new(label, None)
        display, size = DISPLAY.get(kind, ('PLAIN_AXES', 0.3))
        obj.empty_display_type = display
        obj.empty_display_size = size
        obj.show_name = True

    _collection(context, armature, kind).objects.link(obj)
    obj[NODE_PROP] = kind
    obj[BONE_PROP] = bone_name
    obj[VALUE_PROP] = settings
    _place(obj, armature, bone_name)
    return obj


def _float(entry, field, value):
    reference = getattr(entry, field, None)
    if reference is None:
        return
    try:
        reference.default = float(value)
    except (AttributeError, TypeError):
        pass


def _vec3(entry, field, value):
    reference = getattr(entry, field, None)
    if reference is None:
        return
    target = getattr(reference, 'default', None)
    if target is None or not hasattr(target, 'x'):
        return
    target.x, target.y, target.z = float(value[0]), float(value[1]), float(value[2])


def _section(doc, kind):
    model = doc.model
    field = SECTION_FIELD[kind]
    reference = getattr(model, field, None)
    if reference is None:
        return None
    # Ordinary and spline ribbons share RIB_. Reuse a section created earlier
    # in this pass, before resolve() has assigned its reference index/count.
    for section in doc:
        if any(ref is reference for ref in section.references):
            return prepare_section(section,kind)
    if getattr(reference, 'entries', 0):
        return prepare_section(doc[reference],kind)
    return doc.section_for_reference(model, field,
                                     version=SECTION_VERSION.get(kind, 0))


def prepare_section(section,kind):
    # PAR_ upgrades preserve existing Reference object identities so archived
    # tracks and shared sections stay attached after upgrading to v24.
    old_version = section.desc.version
    version = 24 if kind == 'particle' and old_version < 24 else 4 if kind == 'physics' and old_version == 3 else None
    if version is not None:
        desc = section.desc.history.get_version(version)
        for entry in section:
            legacy_flags = {}
            if kind == 'particle' and old_version < 17:
                for key in ('emit_speed_randomize', 'lifespan_randomize', 'mass_randomize', 'world_space'):
                    legacy_flags[key] = bool(getattr(entry, key, 0))
            fresh = desc.instance()
            for key in desc.fields:
                if not hasattr(entry, key):
                    setattr(entry, key, getattr(fresh, key))
            entry.desc = desc
            if kind == 'particle':
                if old_version < 17:
                    for key, flag_val in legacy_flags.items():
                        entry.bit_set('additional_flags', key, flag_val)
                    if hasattr(entry, 'uv_ss_tiling'):
                        entry.uv_ss_tiling.default.x = 1.0
                        entry.uv_ss_tiling.default.y = 1.0
                        entry.uv_ss_tiling.null.x = 1.0
                        entry.uv_ss_tiling.null.y = 1.0
                    if hasattr(entry, 'instance_distance'):
                        entry.instance_distance = 1.0
                if old_version < 23 and hasattr(entry, 'unknown87d57a7a'):
                    entry.unknown87d57a7a = -1
                if old_version < 24 and hasattr(entry, 'world_forces_mass_mult'):
                    entry.world_forces_mass_mult = 1.0
        section.desc = desc
    return section


def _append_light(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.shape = int(values.get('shape', 1))
    entry.bone = bone_index
    entry.flags = 0
    _vec3(entry, 'color', values.get('color', (1.0, 0.9, 0.7)))
    _float(entry, 'intensity', values.get('intensity', 2.0))
    return True


def _append_camera(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.bone = bone_index
    doc.section_for_reference(entry, 'name').content_from_string(obj.name)
    _float(entry, 'field_of_view', math.radians(values.get('fov', 45.0)))
    _float(entry, 'near_clip', values.get('near', 0.1))
    _float(entry, 'far_clip', values.get('far', 1000.0))
    return True


def _append_force(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.force_type = int(values.get('force_type', 1))
    entry.shape = int(values.get('shape', 0))
    entry.bone = bone_index
    entry.flags = 0
    if hasattr(entry, 'channels'):
        entry.channels = int(values.get('channels', 0x200))
    _float(entry, 'strength', values.get('strength', 0.0))
    _float(entry, 'width', values.get('width', 1.0))
    _float(entry, 'height', values.get('height', 1.0))
    _float(entry, 'length', values.get('length', 1.0))
    return True


def _append_projection(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.projection_type = int(values.get('projection_type', 0))
    entry.bone = bone_index
    entry.material_reference_index = int(values.get('material', 0))
    _float(entry, 'field_of_view', math.radians(values.get('fov', 45.0)))
    _float(entry, 'aspect_ratio', values.get('aspect', 1.0))
    _float(entry, 'near', values.get('near', 0.1))
    _float(entry, 'far', values.get('far', 10.0))
    return True


def _append_particle(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.bone = bone_index
    entry.material_reference_index = int(values.get('material', 0))
    _float(entry, 'emit_speed', values.get('emit_speed', 0.0))
    _float(entry, 'lifespan', values.get('lifespan', 1.0))
    _float(entry, 'emit_rate', values.get('emit_rate', 0.0))
    if hasattr(entry, 'uv_ss_tiling'):
        entry.uv_ss_tiling.default.x = 1.0
        entry.uv_ss_tiling.default.y = 1.0
        entry.uv_ss_tiling.null.x = 1.0
        entry.uv_ss_tiling.null.y = 1.0
    if hasattr(entry, 'instance_distance'):
        entry.instance_distance = float(values.get('instance_distance', 1.0))
    if hasattr(entry, 'world_forces_mass_mult'):
        entry.world_forces_mass_mult = float(values.get('world_forces_mass_mult', 1.0))
    if hasattr(entry, 'unknown87d57a7a'):
        entry.unknown87d57a7a = -1
    if hasattr(entry, 'spline_bounds_max'):
        entry.spline_bounds_max.default = float(values.get('spline_bounds_max', 1.0))
    return True


def _append_ribbon(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.bone = bone_index
    entry.material_reference_index = int(values.get('material', 0))
    _float(entry, 'lifespan', values.get('lifespan', 1.0))
    return True


def _append_physics(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    if int(values.get('shape',0)) not in range(5):
        raise ValueError(f'{obj.name}: 请使用基本形状或凸包；原生三角碰撞网格可保留')
    for field, value in (('simulation_type', 1),
                         ('mass', values.get('mass', 100.0)),
                         ('friction', values.get('friction', 0.7)),
                         ('bounce', values.get('bounce', 0.1)),
                         ('damping_linear', 0.001),
                         ('damping_angular', 0.001),
                         ('gravity_factor', 1.0)):
        if hasattr(entry, field):
            setattr(entry, field, value if not isinstance(value, float)
                    else float(value))
    entry.bone = bone_index
    if hasattr(entry, 'physical_material'):
        entry.physical_material = 0

    # the shape lives in PHSH; one section per body keeps the references simple
    shape_section = doc.section_for_reference(entry, 'physics_shape', version=2)
    shape_entry = shape_section.content_add()
    if shape_entry is not None and hasattr(shape_entry, 'shape'):
        shape_entry.shape = int(values.get('shape', 0))
        shape_entry.size0,shape_entry.size1,shape_entry.size2 = tuple(values.get('size',(1,1,1)))
        from .volume_authoring import local_matrix
        from ..core.model_builder import _write_matrix
        _write_matrix(shape_entry.matrix,local_matrix(obj,obj.parent).transposed())
        if shape_entry.shape==4:
            from .physics_authoring import write_geometry
            write_geometry(doc,shape_entry,obj)
    return True


def _append_joint(doc, section, obj, bone_index):
    entry = section.content_add()
    if entry is None:
        return False
    values = obj.get(VALUE_PROP) or {}
    entry.joint_type = int(values.get('joint_type', 0))
    entry.bone1 = int(values.get('bone1', bone_index))
    entry.bone2 = int(values.get('bone2', bone_index))
    entry.limit_bool = int(values.get('limit_bool', 0))
    entry.limit_min = float(values.get('limit_min', -1.0))
    entry.limit_max = float(values.get('limit_max', 1.0))
    entry.limit_angle = float(values.get('limit_angle', 0.0))
    entry.friction_bool = int(values.get('friction_bool', 0))
    if hasattr(entry, 'shape_collision_value'):
        entry.shape_collision_value = int(values.get('shape_collision_value', 0))
    if hasattr(entry, 'break_threshold'):
        entry.break_threshold = float(values.get('break_threshold', 1.0))
    from .physics_authoring import write_joint
    write_joint(doc,entry,obj)
    return True


def _append_spline_ribbon(doc, section, obj, bone_index):
    """A spline ribbon is a RIB_ plus its SRIB control record."""
    deleted = _append_ribbon(doc, section, obj, bone_index)
    if not deleted:
        return False
    entry = section[len(section) - 1]
    values = obj.get(VALUE_PROP) or {}
    spline_section = doc.section_for_reference(entry, 'spline', version=0)
    control = spline_section.content_add()
    if control is not None:
        control.bone = bone_index
        if hasattr(control, 'emission_vector'):
            vector = control.emission_vector
            vector.x, vector.y, vector.z = (0.0, 0.0, 1.0)
        _float(control, 'velocity', values.get('velocity', 4.0))
        _float(control, 'velocity_base_fac', 1.0)
        _float(control, 'velocity_end_fac', 1.0)
        _float(control, 'yaw', 0.0)
        _float(control, 'pitch', 0.0)
    return True


def _append_behavior(doc,section,obj,bone_index):
    from . import behavior_authoring
    return behavior_authoring.append(doc,section,obj,bone_index)


def _append_particle_copy(doc,section,obj,bone_index):
    entry=section.content_add();entry.bone=bone_index
    return True


APPENDERS = {
    'particle_copy':_append_particle_copy,
    'light': _append_light,
    'camera': _append_camera,
    'force': _append_force,
    'projection': _append_projection,
    'particle': _append_particle,
    'ribbon': _append_ribbon,
    'physics': _append_physics,
    'joint': _append_joint,
    'spline_ribbon': _append_spline_ribbon,
    'warp':_append_behavior,'billboard':_append_behavior,'ik':_append_behavior,'shadow_box':_append_behavior,
}


def write_values(entry, values):
    """Write named schema fields, including animated scalar/vector/color defaults."""
    for key,value in values.items():
        if entry.desc.history.name=='PAR_' and entry.desc.version>=17 and key in (
                'emit_speed_randomize','lifespan_randomize','mass_randomize','world_space'):
            entry.bit_set('additional_flags',key,bool(value));continue
        if not hasattr(entry,key) or key in ('bone','bone1','bone2','material_reference_index'):
            continue
        target=getattr(entry,key)
        if hasattr(target,'entries'): continue
        if hasattr(target,'default'):
            if isinstance(target.default,(int,float)):
                target.default=type(target.default)(value)
                continue
            target=target.default
        if isinstance(target,(int,float)):
            setattr(entry,key,type(target)(value))
        elif hasattr(target,'r'):
            for axis,component in zip(('r','g','b','a'),value):
                setattr(target,axis,round(max(0,min(1,component))*255))
        elif hasattr(target,'x') and not hasattr(target.x,'x'):
            for axis,component in zip(('x','y','z','w'),value):
                setattr(target,axis,float(component))
    if entry.desc.history.name=='PAR_':
        for axis in ('col','row'):
            name='uv_flipbook_'+axis+'_fraction'
            if hasattr(entry,name):setattr(entry,name,1/max(1,getattr(entry,'uv_flipbook_'+axis+'s')))


def apply(doc, armature, bone_names, entries=None):
    """Append scene-authored nodes to a fresh source document on each export.

    Imported records remain in the archive; only objects created by this module
    carry NODE_PROP. Never persist export progress on the scene: the next export
    starts from the archive again, including after a failed write.
    """
    index_of = {name: position for position, name in enumerate(bone_names)}
    added = 0
    for kind, appender in APPENDERS.items():
        objects = nodes(armature, kind)
        if not objects:
            continue
        # one section per kind: asking for it per object would create several
        # sections for the same model field and the writer rejects that
        section = _section(doc, kind)
        if section is None:
            continue
        for obj in objects:
            bone_name = obj.get(BONE_PROP, '')
            if bone_name and bone_name not in index_of:
                raise ValueError(f'{obj.name}: 找不到绑定骨骼 {bone_name}')
            bone_index = index_of.get(bone_name, 0)
            if appender(doc, section, obj, bone_index):
                write_values(section[-1], obj.get(VALUE_PROP) or {})
                if entries is not None:entries[obj.name]=section[-1]
                added += 1
    return added
