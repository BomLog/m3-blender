# -*- coding: utf-8 -*-
"""Turn an imported effect model into plain, editable scene data.

After import an effect is a preview: the particles and ribbons are gizmo shells
parented to bones, and the actual sprites only exist in the viewport draw handler.
This module bakes that preview into ordinary meshes with shape keys and materials,
then hides the gizmos so what is left is a model and an effect you can edit like
any other Blender object.
"""

import bpy

from . import effects, importer, particle_bake


def _gizmo_collections(armature):
    names = [f'{armature.name}_{kind}' for kind in effects.EFFECT_CATEGORIES]
    return [bpy.data.collections[name] for name in names
            if name in bpy.data.collections]


def gizmos(armature):
    """The gizmo objects of this model, in import order."""
    found = []
    for collection in _gizmo_collections(armature):
        found.extend(collection.all_objects)
    return found


def convert(context, armature, duration=3.0, step=1, use_reference=True,
            hide_gizmos=True):
    """Bake the effect and return the editable objects."""
    objects = particle_bake.bake_armature(
        context, armature, step=step, duration=duration,
        use_reference=use_reference, bake_ribbons=True)
    if hide_gizmos:
        for gizmo in gizmos(armature):
            gizmo.hide_viewport = True
            gizmo.hide_render = True
            gizmo.hide_set(True)
    return objects


def is_converted(armature):
    return bool(particle_bake.baked_objects(armature))


def describe(objects):
    """Short summary for the operator report."""
    cards = [obj for obj in objects if not obj.name.startswith('FX_Ribbon')]
    ribbons = [obj for obj in objects if obj.name.startswith('FX_Ribbon')]
    vertices = sum(len(obj.data.vertices) for obj in objects)
    return len(cards), len(ribbons), vertices


def state(armature):
    """What this model already offers as editable data."""
    children = [obj for obj in bpy.data.objects
                if obj.parent is armature or obj is armature]
    meshes = [obj for obj in children if obj.type == 'MESH']
    skinned = [obj for obj in meshes
               if any(modifier.type == 'ARMATURE' for modifier in obj.modifiers)]
    rigid = [obj for obj in meshes if obj not in skinned]
    lights = [obj for obj in children if obj.type == 'LIGHT']
    cameras = [obj for obj in children if obj.type == 'CAMERA']
    empties = [obj for obj in children if obj.type == 'EMPTY']
    actions = [action for action in bpy.data.actions
               if 'sc2_m3_clip' in action]
    return {
        'meshes': len(meshes),
        'skinned': len(skinned),
        'rigid': len(rigid),
        'lights': len(lights),
        'cameras': len(cameras),
        'empties': len(empties),
        'actions': len(actions),
        'baked': len(particle_bake.baked_objects(armature)),
    }


def summary(state):
    return (f"网格 {state['meshes']}（蒙皮 {state['skinned']} / 刚性 {state['rigid']}）"
            f"、灯光 {state['lights']}、相机 {state['cameras']}"
            f"、附加点 {state['empties']}、动作 {state['actions']}"
            f"、已烘焙特效 {state['baked']}")
